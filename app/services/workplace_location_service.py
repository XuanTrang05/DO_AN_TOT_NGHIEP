"""Conservative workplace evidence, independent of AI, SQL and company data.

The versioned catalog describes a dated administrative snapshot. A historical
area is never inferred from its larger post-merger province. No source text is
returned or logged; unresolved evidence remains unresolved.
"""
from copy import deepcopy
from functools import lru_cache
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import unicodedata


_CATALOG_PATH = Path(__file__).resolve().parents[2] / "static/data/vietnam_provinces.json"
_SOURCES = {"STRUCTURED", "EXPLICIT_TEXT", "LABELED_TEXT", "UNKNOWN"}


def _fold(value):
    return "".join(char for char in unicodedata.normalize("NFD", value)
                   if unicodedata.category(char) != "Mn").replace("đ", "d").replace("Đ", "D").lower()


def _words(value):
    return re.sub(r"[^a-z0-9]+", " ", _fold(value)).strip()


@lru_cache(maxsize=1)
def _catalog():
    try:
        data = json.loads(_CATALOG_PATH.read_text(encoding="utf-8"))
        current, historical, legacy = (data[field] for field in
                                      ("provinces", "historical_provinces", "legacy_provinces"))
        if (not isinstance(data.get("catalog_version"), str)
                or not data["catalog_version"] or len(current) != 34
                or len(historical) != 29 or len(legacy) != 63
                or data.get("effective_from") != "2025-07-01"):
            raise ValueError("INVALID_CATALOG")
        picker = {entry["key"]: entry for entry in (*current, *historical)}
        old = {entry["key"]: entry for entry in legacy}
        if len(picker) != 63 or len(old) != 63:
            raise ValueError("INVALID_CATALOG")
        aliases = {}
        for entry in (*current, *historical):
            if not isinstance(entry["name"], str) or not entry["name"].strip():
                raise ValueError("INVALID_CATALOG")
            for name in (entry["name"], *entry["aliases"]):
                normalized = _words(name)
                previous = aliases.setdefault(normalized, entry["key"])
                if not normalized or previous != entry["key"]:
                    raise ValueError("AMBIGUOUS_CATALOG_ALIAS")
            if entry["kind"] == "CURRENT":
                if not entry["legacy_keys"] or any(key not in old for key in entry["legacy_keys"]):
                    raise ValueError("INVALID_CATALOG_RELATION")
            elif entry.get("current_key") not in picker:
                raise ValueError("INVALID_CATALOG_RELATION")
        return data, picker, old, aliases
    except Exception:
        raise ValueError("WORKPLACE_CATALOG_UNAVAILABLE") from None


def load_province_catalog():
    """Return a defensive copy; callers cannot mutate the authoritative index."""
    return deepcopy(_catalog()[0])


def get_province(key):
    if type(key) is not str or len(key) > 32:
        return None
    entry = _catalog()[1].get(key)
    return deepcopy(entry) if entry is not None else None


class _PlainText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.ignored = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.ignored += 1
        if tag in ("br", "p", "div", "li", "section", "tr"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.ignored = max(0, self.ignored - 1)
        if tag in ("p", "div", "li", "section", "tr"):
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.ignored:
            self.parts.append(data)


def _plain(value, limit):
    if not isinstance(value, str) or len(value) > limit:
        return None
    parser = _PlainText()
    parser.feed(value)
    parser.close()
    return "".join(parser.parts)


_UNSAFE_CLAUSE = re.compile(
    r"\b(?:tru so|dia chi cong ty|dia chi doanh nghiep|headquarters?|registered office|"
    r"khong lam viec|khong tai|khong o|ngoai tru|khong bao gom|not in|except|remote|tu xa|"
    r"lam viec tai nha|toan quoc)\b")
_STREET_PREFIX = re.compile(r"\b(?:duong|pho|ngo|ngach|phuong|xa|quan|huyen|thi tran|thi xa|"
                            r"cong ty|truong|dai hoc|university|street)\s*$")
_LABEL = re.compile(r"^\s*(?:(?:[-*•]|\d+[.)])\s*)?(?:dia diem lam viec|noi lam viec|"
                    r"lam viec tai)\b\s*(?:[:\-–—]\s*)?(.*)$")
_SECTION = re.compile(r"^\s*(?:mo ta|yeu cau|quyen loi|kinh nghiem|hoc van|thu nhap|"
                      r"muc luong|lien he|tru so|dia chi|ky nang)\b.*[:\-]")


def _references(value):
    """Read province mentions only in an already-proven workplace fragment.

    Require a province at a component's end, a full province list or an explicit
    administrative prefix; reject street names, negation, remote and HQ clauses.
    This is intentionally not an arbitrary full-JD keyword search.
    """
    aliases = _catalog()[3]
    found = set()
    for clause in re.split(r"[;\n|]+", value):
        text = _words(clause)
        if not text or _UNSAFE_CLAUSE.search(text):
            continue
        # A dedicated workplace field may repeat its own label. Strip only
        # that recognized leading label so every province in a list is kept.
        # Check unsafe/remote/HQ evidence above BEFORE removing any prefix.
        label = _LABEL.match(_fold(clause))
        if label:
            text = _words(label.group(1))
            if not text:
                continue
        candidates = []
        occupied = []
        for alias in sorted(aliases, key=len, reverse=True):
            for match in re.finditer(r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])", text):
                start, end = match.span()
                if any(start < right and end > left for left, right in occupied):
                    continue
                if _STREET_PREFIX.search(text[:start]):
                    continue
                candidates.append((start, end, aliases[alias]))
                occupied.append((start, end))
        remainder = text
        for start, end, key in sorted(candidates, reverse=True):
            remainder = remainder[:start] + " " * (end - start) + remainder[end:]
        is_list = not re.sub(r"\b(?:va|hoac|and|or|tai|tinh|thanh pho|tp|viet nam|vn|cu)\b", "", remainder).strip()
        for start, end, key in candidates:
            tail = text[end:].strip()
            admin_prefix = re.search(r"\b(?:tinh|thanh pho|tp)\s*$", text[:start])
            at_end = not tail or tail in ("viet nam", "vn", "cu")
            if is_list or admin_prefix or at_end:
                found.add(key)
    return tuple(sorted(found))


def _unknown(reason):
    return {"province_keys": (), "source": "UNKNOWN", "reason": reason}


def resolve_workplace(job):
    """Use structured workplace, its dedicated text, then labeled JD sections."""
    if not isinstance(job, dict):
        return _unknown("INVALID_JOB")
    location_id = job.get("DiaDiemID")
    if location_id is not None:
        if (type(location_id) is not int or not 0 < location_id <= 2147483647
                or type(job.get("WorkplaceLocationID")) is not int
                or job["WorkplaceLocationID"] != location_id):
            return _unknown("STRUCTURED_RELATION_INVALID")
        province = job.get("WorkplaceProvince")
        key = (_catalog()[3].get(_words(province))
               if isinstance(province, str) and len(province) <= 255 else None)
        keys = (key,) if key is not None else ()
        if len(keys) != 1:
            return _unknown("STRUCTURED_PROVINCE_UNRESOLVED")
        return {"province_keys": keys, "source": "STRUCTURED", "reason": "VERIFIED"}
    field = job.get("DiaDiem")
    if isinstance(field, str) and field.strip():
        plain = _plain(field, 2048)
        keys = _references(plain) if plain is not None else ()
        if keys:
            return {"province_keys": keys, "source": "EXPLICIT_TEXT", "reason": "VERIFIED"}
        return _unknown("WORKPLACE_TEXT_UNRESOLVED")
    if field is not None and not isinstance(field, str):
        return _unknown("WORKPLACE_TEXT_INVALID")
    keys = set()
    for name in ("MoTa", "YeuCau"):
        text = _plain(job.get(name) or "", 32768)
        if text is None:
            continue
        lines = text.splitlines()
        for position, line in enumerate(lines):
            match = _LABEL.match(_fold(line))
            if not match:
                continue
            fragment = match.group(1).strip()
            if not fragment:
                for following in lines[position + 1:position + 4]:
                    if not following.strip():
                        continue
                    if _SECTION.match(_fold(following)) or ":" in following:
                        break
                    fragment = following
                    break
            if len(fragment) <= 1024:
                keys.update(_references(fragment))
    if keys:
        return {"province_keys": tuple(sorted(keys)), "source": "LABELED_TEXT", "reason": "VERIFIED"}
    return _unknown("NO_WORKPLACE_EVIDENCE")


def workplace_matches(resolution, province_key):
    target = get_province(province_key)
    if (target is None or not isinstance(resolution, dict)
            or resolution.get("source") not in _SOURCES - {"UNKNOWN"}):
        return False
    evidence = resolution.get("province_keys", ())
    if province_key in evidence:
        return True
    if target["kind"] == "CURRENT":
        # Full-area merger membership is one-way. Never infer the old area
        # from a source naming only the larger new province.
        return any(key in target["legacy_keys"] for key in evidence)
    return False
