"""Validate a CV form and render a local, selectable-text PDF.

No app/SQL/parser imports, file writes, remote assets or subprocesses. The caller
owns persistence and authentication. Input values remain user-provided facts;
this module does not infer qualifications, dates, proficiency or graduation.
"""

from dataclasses import dataclass
from datetime import date
from io import BytesIO
import hashlib
import json
from pathlib import Path
import re
import unicodedata
import warnings


FORM_VERSION = 1
MAX_FORM_BYTES = 120_000
MAX_ITEMS = 40
MAX_PHOTO_BYTES = 3 * 1024 * 1024
MAX_PHOTO_DIMENSION = 4096
MAX_PHOTO_PIXELS = 12_000_000
MAX_PAGES = 40


class CVBuilderValidationError(ValueError):
    """Safe public error code/field; never echo a person's submitted content."""

    def __init__(self, code, field=None):
        self.code, self.field = code, field
        super().__init__(code)


@dataclass(frozen=True)
class ValidatedPhoto:
    data: bytes
    mime: str
    width: int
    height: int
    sha256: str


_FIELDS = {
    "skills": ("name", "description", "level"),
    "education": ("school", "degree", "major", "start", "end", "gpa", "gpa_scale", "status"),
    "experience": ("company", "position", "start", "end", "current", "description", "achievements", "type"),
    "projects": ("name", "role", "start", "end", "description", "technologies", "url"),
    "certificates": ("name", "issuer", "issued", "expires", "status"),
    "languages": ("name", "level", "description"),
}
_LONG_FIELDS = {"description", "achievements", "technologies"}
_DATE_FIELDS = {"start", "end", "issued", "expires"}
_EDUCATION_STATUS = {
    "DA_TOT_NGHIEP": "Đã tốt nghiệp",
    "DANG_HOC": "Đang học",
    "CHUA_TOT_NGHIEP": "Chưa tốt nghiệp",
}
_CERTIFICATE_STATUS = {
    "DA_CO": "Đã có",
    "DANG_HOC": "Đang học",
    "DANG_THI": "Đang thi",
    "HET_HAN": "Hết hạn",
}


def _text(value, field, maximum=500, required=False):
    if value is None:
        value = ""
    if (type(value) is not str or len(value) > maximum
            or any(ord(char) < 32 and char not in "\n\t\r" for char in value)):
        raise CVBuilderValidationError("CV_BUILDER_INVALID_FIELD", field)
    value = unicodedata.normalize("NFC", value.replace("\r\n", "\n").replace("\r", "\n")).strip()
    if required and not value:
        raise CVBuilderValidationError("CV_BUILDER_REQUIRED", field)
    return value


def _date(value, field):
    """Preserve YYYY, MM/YYYY or DD/MM/YYYY without inventing precision."""
    if not value:
        return value
    parts = value.split("/")
    if not (re.fullmatch(r"\d{4}", value)
            or re.fullmatch(r"\d{2}/\d{4}", value)
            or re.fullmatch(r"\d{2}/\d{2}/\d{4}", value)):
        raise CVBuilderValidationError("CV_BUILDER_INVALID_DATE", field)
    year = int(parts[-1])
    try:
        if not 1900 <= year <= 2200:
            raise ValueError()
        date(year, int(parts[-2]) if len(parts) >= 2 else 1,
             int(parts[0]) if len(parts) == 3 else 1)
    except ValueError as exc:
        raise CVBuilderValidationError("CV_BUILDER_INVALID_DATE", field) from exc
    return value


def _date_bounds(value):
    # Bounds only detect impossible order. They are never persisted as dates.
    from calendar import monthrange
    parts = [int(part) for part in value.split("/")]
    year = parts[-1]
    if len(parts) == 1:
        return date(year, 1, 1), date(year, 12, 31)
    month = parts[-2]
    if len(parts) == 2:
        return date(year, month, 1), date(year, month, monthrange(year, month)[1])
    actual = date(year, month, parts[0])
    return actual, actual


def normalize_builder_form(value):
    """Return a bounded, canonical v1 form; reject unknown/internal fields."""
    if type(value) is not dict:
        raise CVBuilderValidationError("CV_BUILDER_INVALID_FORM")
    allowed = {"version", "title", "personal", "industry", *_FIELDS}
    version = value.get("version", FORM_VERSION)
    if set(value) - allowed or type(version) is not int or version != FORM_VERSION:
        raise CVBuilderValidationError("CV_BUILDER_INVALID_FORM")
    try:
        encoded = json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (ValueError, TypeError, UnicodeError) as exc:
        raise CVBuilderValidationError("CV_BUILDER_INVALID_FORM") from exc
    if len(encoded) > MAX_FORM_BYTES:
        raise CVBuilderValidationError("CV_BUILDER_FORM_TOO_LARGE")
    personal = value.get("personal")
    if type(personal) is not dict or set(personal) - {"full_name", "email", "phone"}:
        raise CVBuilderValidationError("CV_BUILDER_INVALID_FIELD", "personal")
    result = {
        "version": FORM_VERSION,
        "title": _text(value.get("title"), "title", 255, required=True),
        "personal": {
            "full_name": _text(personal.get("full_name"), "personal.full_name", 200, required=True),
            "email": _text(personal.get("email"), "personal.email", 254),
            "phone": _text(personal.get("phone"), "personal.phone", 32),
        },
        "industry": _text(value.get("industry"), "industry", 200),
    }
    email = result["personal"]["email"]
    if email and (not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email) or any(c in email for c in "<>\"")):
        raise CVBuilderValidationError("CV_BUILDER_INVALID_EMAIL", "personal.email")
    phone = result["personal"]["phone"]
    if phone and (not re.fullmatch(r"\+?[0-9][0-9 ()\-.]{5,30}", phone)
                  or not 7 <= len(re.sub(r"\D", "", phone)) <= 15):
        raise CVBuilderValidationError("CV_BUILDER_INVALID_PHONE", "personal.phone")
    for section, fields in _FIELDS.items():
        entries = value.get(section, [])
        section_limit = 30 if section in {"education", "languages"} else MAX_ITEMS
        if type(entries) is not list or len(entries) > section_limit:
            raise CVBuilderValidationError("CV_BUILDER_INVALID_FIELD", section)
        result[section] = []
        for index, entry in enumerate(entries):
            prefix = f"{section}.{index}"
            if type(entry) is not dict or set(entry) - set(fields):
                raise CVBuilderValidationError("CV_BUILDER_INVALID_FIELD", prefix)
            item = {}
            for field in fields:
                raw = entry.get(field)
                if field == "current":
                    if raw is not None and type(raw) is not bool:
                        raise CVBuilderValidationError("CV_BUILDER_INVALID_FIELD", prefix + ".current")
                    item[field] = bool(raw)
                else:
                    limit = 8000 if field in _LONG_FIELDS else 100 if field in {"gpa", "gpa_scale"} else 500
                    text = _text(raw, prefix + "." + field, limit)
                    item[field] = _date(text, prefix + "." + field) if field in _DATE_FIELDS else text
            if not any(v for v in item.values()):
                continue  # A completely blank form repeater is not a CV fact.
            identity = {"skills": "name", "languages": "name", "certificates": "name",
                        "projects": "name"}.get(section)
            if identity and not item[identity]:
                raise CVBuilderValidationError("CV_BUILDER_REQUIRED", prefix + "." + identity)
            if section == "experience" and item["current"] and item["end"]:
                raise CVBuilderValidationError("CV_BUILDER_CONFLICTING_DATE", prefix + ".end")
            statuses = _EDUCATION_STATUS if section == "education" else (
                _CERTIFICATE_STATUS if section == "certificates" else None)
            if statuses is not None and item["status"] and item["status"] not in statuses:
                raise CVBuilderValidationError("CV_BUILDER_INVALID_FIELD", prefix + ".status")
            for begin, end in (("start", "end"), ("issued", "expires")):
                if item.get(begin) and item.get(end):
                    if _date_bounds(item[begin])[0] > _date_bounds(item[end])[1]:
                        raise CVBuilderValidationError("CV_BUILDER_REVERSED_DATE", prefix + "." + end)
            if item.get("url") and not re.fullmatch(r"https?://[^\s<>\"\x00-\x1f]+", item["url"], re.I):
                raise CVBuilderValidationError("CV_BUILDER_INVALID_URL", prefix + ".url")
            result[section].append(item)
    return result


def validate_photo(value):
    """Decode actual JPEG/PNG pixels, bound resources and remove metadata."""
    if value is None:
        return None
    if type(value) is not bytes or not value or len(value) > MAX_PHOTO_BYTES:
        raise CVBuilderValidationError("CV_BUILDER_INVALID_PHOTO")
    from PIL import Image, ImageOps, UnidentifiedImageError
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(value)) as source:
                if source.format not in {"JPEG", "PNG"} or getattr(source, "n_frames", 1) != 1:
                    raise CVBuilderValidationError("CV_BUILDER_INVALID_PHOTO")
                width, height = source.size
                if (min(width, height) < 16 or max(width, height) > MAX_PHOTO_DIMENSION
                        or width * height > MAX_PHOTO_PIXELS):
                    raise CVBuilderValidationError("CV_BUILDER_PHOTO_DIMENSIONS")
                source.verify()
            with Image.open(BytesIO(value)) as source:
                image = ImageOps.exif_transpose(source).convert("RGB")
                image.thumbnail((900, 900))
                # A new image carries no EXIF, comment, GPS or other metadata.
                clean = Image.new("RGB", image.size, (255, 255, 255))
                clean.paste(image)
                stream = BytesIO()
                clean.save(stream, format="PNG", optimize=True)
                data = stream.getvalue()
                return ValidatedPhoto(data, "image/png", clean.width, clean.height,
                                      hashlib.sha256(data).hexdigest())
    except CVBuilderValidationError:
        raise
    except (OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombError,
            Image.DecompressionBombWarning) as exc:
        raise CVBuilderValidationError("CV_BUILDER_INVALID_PHOTO") from exc


def _fonts():
    candidates = (
        (Path("C:/Windows/Fonts/arial.ttf"), Path("C:/Windows/Fonts/arialbd.ttf")),
        (Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
         Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")),
        (Path(__file__).resolve().parents[2] / "static/fonts/DejaVuSans.ttf",
         Path(__file__).resolve().parents[2] / "static/fonts/DejaVuSans-Bold.ttf"),
    )
    for regular, bold in candidates:
        if regular.is_file() and bold.is_file():
            return str(regular), str(bold)
    raise CVBuilderValidationError("CV_BUILDER_FONT_UNAVAILABLE")


def _period(item, begin="start", end="end"):
    left = item.get(begin) or ""
    right = "Hiện tại" if item.get("current") else item.get(end) or ""
    if left and right:
        return left + " – " + right
    if left:
        return "Bắt đầu: " + left
    if right:
        return "Kết thúc: " + right
    return ""


def render_cv_pdf(value, photo=None):
    """Generate one-column A4 PDF bytes. All text remains selectable.

    Plain text is inserted without interpreting HTML, URLs or filenames. Long
    paragraphs split using actual embedded-font widths, then paginate by line.
    """
    form = normalize_builder_form(value)
    if photo is not None and not isinstance(photo, ValidatedPhoto):
        # Never accept a path, URL, unchecked stream or user-provided metadata.
        photo = validate_photo(photo)
    import pymupdf
    regular, bold = _fonts()
    fonts = {False: pymupdf.Font(fontfile=regular), True: pymupdf.Font(fontfile=bold)}
    document = pymupdf.open()
    page = None
    cursor = 0.0
    margin, bottom = 46.0, 792.0
    width = 595.0 - margin * 2
    ink, accent = (0.13, 0.17, 0.22), (0.1, 0.29, 0.39)

    def new_page():
        nonlocal page, cursor
        if len(document) >= MAX_PAGES:
            raise CVBuilderValidationError("CV_BUILDER_TOO_MANY_PAGES")
        page = document.new_page(width=595, height=842)
        cursor = 52.0

    def ensure(height):
        if page is None or cursor + height > bottom:
            new_page()

    def lines_for(text, size, strong=False, available=None):
        available = width if available is None else available
        font = fonts[strong]
        for character in text:
            if not character.isspace() and not font.has_glyph(ord(character)):
                raise CVBuilderValidationError("CV_BUILDER_UNSUPPORTED_CHARACTER")
        output = []
        for paragraph in text.expandtabs(4).split("\n"):
            if not paragraph.strip():
                output.append("")
                continue
            line = ""
            for word in paragraph.split():
                trial = (line + " " + word).strip()
                if font.text_length(trial, fontsize=size) <= available:
                    line = trial
                    continue
                if line:
                    output.append(line)
                    line = ""
                # Break a very long token, without dropping any characters.
                for char in word:
                    if line and font.text_length(line + char, fontsize=size) > available:
                        output.append(line)
                        line = ""
                    line += char
            if line:
                output.append(line)
        return output

    def text(value, *, size=10.5, strong=False, color=ink, available=None, gap=3):
        nonlocal cursor
        if not value:
            return
        for line in lines_for(value, size, strong, available):
            ensure(size * 1.45)
            if line:
                # TextWriter's Unicode font mapping preserves accents in both
                # PDF viewers and text readers. insert_text with an embedded
                # Arial resource may emit ambiguous Latin-1 ToUnicode entries.
                writer = pymupdf.TextWriter(page.rect)
                writer.append((margin, cursor), line, fontsize=size, font=fonts[strong])
                writer.write_text(page, color=color)
            cursor += size * 1.45
        cursor += gap

    def section(title):
        nonlocal cursor
        ensure(62)
        cursor += 11
        text(title, size=12, strong=True, color=accent, gap=6)

    try:
        new_page()
        available = width - 90 if photo else width
        photo_top = cursor - 15
        text(form["personal"]["full_name"], size=21, strong=True, color=accent, available=available, gap=4)
        contact = [form["personal"][key] for key in ("email", "phone") if form["personal"][key]]
        if contact:
            text(" | ".join(contact), available=available)
        if form["industry"]:
            text(form["industry"], size=12, available=available)
        if photo:
            image_rect = pymupdf.Rect(595 - margin - 70, photo_top, 595 - margin, photo_top + 84)
            page.insert_image(image_rect, stream=photo.data, keep_proportion=True)
            cursor = max(cursor, photo_top + 94)

        if form["skills"]:
            section("KỸ NĂNG")
            for item in form["skills"]:
                text(item["name"], strong=True, gap=0)
                if item["level"]:
                    text("Mức độ đã khai: " + item["level"], gap=1)
                text(item["description"])
        if form["education"]:
            section("HỌC VẤN")
            for item in form["education"]:
                text(item["school"], strong=True, gap=1)
                for key, label in (("degree", "Trình độ"), ("major", "Chuyên ngành")):
                    if item[key]:
                        text(label + ": " + item[key], gap=1)
                text(_period(item), gap=1)
                if item["gpa"]:
                    text("GPA: " + item["gpa"] + ("/" + item["gpa_scale"] if item["gpa_scale"] else ""), gap=1)
                elif item["gpa_scale"]:
                    text("Thang GPA: " + item["gpa_scale"], gap=1)
                text(_EDUCATION_STATUS.get(item["status"], ""), gap=6)
        if form["experience"]:
            section("KINH NGHIỆM LÀM VIỆC")
            for item in form["experience"]:
                text(item["company"], strong=True, gap=1)
                text(item["position"], strong=True, gap=1)
                text(_period(item), gap=1)
                if item["type"]:
                    text("Loại kinh nghiệm: " + item["type"], gap=1)
                text(item["description"], gap=1)
                if item["achievements"]:
                    text("Thành tích: " + item["achievements"], gap=5)
        if form["projects"]:
            section("DỰ ÁN")
            for item in form["projects"]:
                text(item["name"], strong=True, gap=1)
                if item["role"]:
                    text("Vai trò: " + item["role"], gap=1)
                text(_period(item), gap=1)
                text(item["description"], gap=1)
                if item["technologies"]:
                    text("Công nghệ: " + item["technologies"], gap=1)
                text(item["url"], gap=5)
        if form["certificates"]:
            section("CHỨNG CHỈ")
            for item in form["certificates"]:
                text(item["name"], strong=True, gap=1)
                if item["issuer"]:
                    text("Đơn vị cấp: " + item["issuer"], gap=1)
                if item["issued"]:
                    text("Ngày cấp: " + item["issued"], gap=1)
                if item["expires"]:
                    text("Hết hạn: " + item["expires"], gap=1)
                text(_CERTIFICATE_STATUS.get(item["status"], ""), gap=5)
        if form["languages"]:
            section("NGOẠI NGỮ")
            for item in form["languages"]:
                text(item["name"] + (": " + item["level"] if item["level"] else ""))
                text(item["description"])
        document.set_metadata({"title": form["title"], "creator": "Hệ thống tuyển dụng - Tạo CV", "author": ""})
        return document.tobytes(garbage=4, deflate=True)
    finally:
        document.close()
