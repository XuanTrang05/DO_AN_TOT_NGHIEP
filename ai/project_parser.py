from pathlib import Path
import os
import re
import unicodedata
import logging

import pdfplumber


# =========================================================
# SILENCE_PDFMINER_WARNINGS
# =========================================================

logging.getLogger(
    "pdfminer"
).setLevel(
    logging.ERROR
)

logging.getLogger(
    "pdfminer.pdffont"
).setLevel(
    logging.ERROR
)



# =========================================================
# V26 PROJECT PARSER
#
# Muc tieu:
# - Parser du an tong quat.
# - KHONG phu thuoc vao cv_ai_parser.py.
# - KHONG hard-code ten CV.
# - KHONG hard-code ten du an.
# - Ho tro PDF 1 cot, 2 cot, nhieu trang.
# =========================================================


def normalize_text(value):
    """
    Chuan hoa chuoi de so sanh rule.
    Khong dung chuoi nay de hien thi ra UI.
    """

    value = str(value or "")

    value = value.replace(
        "\x00",
        ""
    )

    value = unicodedata.normalize(
        "NFD",
        value
    )

    value = "".join(
        ch
        for ch in value
        if unicodedata.category(ch) != "Mn"
    )

    # NFD khong tach ky tu D co gach:
    #
    # \u0110 = chu D hoa co gach
    # \u0111 = chu d thuong co gach
    #
    # Dung Unicode escape de source code
    # khong phu thuoc encoding cua PowerShell.
    value = (
        value
        .replace("\u0110", "D")
        .replace("\u0111", "d")
    )

    value = value.lower()

    value = re.sub(
        r"\s+",
        " ",
        value
    )

    return value.strip()


def clean_display_text(value):
    """
    Chuan hoa nhe chuoi de hien thi.
    Van giu dau tieng Viet.
    """

    value = str(value or "")

    value = value.replace(
        "\x00",
        ""
    )

    value = re.sub(
        r"\s+",
        " ",
        value
    )

    return value.strip()


def _split_row_into_segments(
    row_words,
    page_width
):
    """
    Mot hang PDF co the chua 2 hoac nhieu cot.

    Tach thanh cac segment neu khoang cach ngang
    giua hai word lon bat thuong.
    """

    if not row_words:
        return []

    row_words = sorted(
        row_words,
        key=lambda item: float(
            item.get(
                "x0",
                0
            )
        )
    )

    # Nguong theo kich thuoc trang.
    # A4 thuong ~595pt -> threshold ~33pt.
    # Khoang cach giua cac word trong cung mot cau
    # thuong rat nho.
    #
    # Khoang 20-28pt tro len thuong la dau hieu
    # chuyen sang cot khac trong CV.
    #
    # Dung nguong dong theo chieu rong trang,
    # khong phu thuoc mot CV cu the.
    gap_threshold = max(
        20.0,
        min(
            28.0,
            float(page_width or 595) * 0.045
        )
    )

    segments = []
    current = [
        row_words[0]
    ]

    previous_x1 = float(
        row_words[0].get(
            "x1",
            row_words[0].get(
                "x0",
                0
            )
        )
    )

    for word in row_words[1:]:

        x0 = float(
            word.get(
                "x0",
                0
            )
        )

        x1 = float(
            word.get(
                "x1",
                x0
            )
        )

        gap = (
            x0 - previous_x1
        )

        if gap >= gap_threshold:

            segments.append(
                current
            )

            current = [
                word
            ]

        else:

            current.append(
                word
            )

        previous_x1 = max(
            previous_x1,
            x1
        )

    if current:
        segments.append(
            current
        )

    return segments


def _group_words_to_lines(
    words,
    page_number,
    page_width=None
):
    """
    Gom word thanh hang theo Y,
    sau do tach cac cot bang khoang cach X.
    """

    rows = {}

    for word in words:

        try:
            top = float(
                word["top"]
            )
        except Exception:
            continue

        top_key = round(
            top / 2
        ) * 2

        rows.setdefault(
            top_key,
            []
        ).append(
            word
        )

    lines = []

    for top in sorted(
        rows
    ):

        segments = (
            _split_row_into_segments(
                rows[top],
                page_width
            )
        )

        for segment_words in segments:

            if not segment_words:
                continue

            text = " ".join(
                str(
                    item.get(
                        "text",
                        ""
                    )
                )
                for item in segment_words
            )

            text = clean_display_text(
                text
            )

            if not text:
                continue

            x0_values = [
                float(
                    item.get(
                        "x0",
                        0
                    )
                )
                for item in segment_words
            ]

            x1_values = [
                float(
                    item.get(
                        "x1",
                        item.get(
                            "x0",
                            0
                        )
                    )
                )
                for item in segment_words
            ]

            lines.append(
                {
                    "page": page_number,
                    "top": float(
                        top
                    ),
                    "x0": min(
                        x0_values
                    ),
                    "x1": max(
                        x1_values
                    ),
                    "text": text,
                    "norm": normalize_text(
                        text
                    ),
                    "words": segment_words,
                }
            )

    # Neu cung top thi giu thu tu trai -> phai.
    lines.sort(
        key=lambda item: (
            item["top"],
            item["x0"],
        )
    )

    return lines


def extract_pdf_lines(
    file_path
):
    """
    Doc PDF va tra ve danh sach dong co toa do.

    CV co nhieu cot se duoc tach thanh
    cac line segment doc lap.
    """

    if not file_path:
        return []

    file_path = str(
        file_path
    )

    if not os.path.isfile(
        file_path
    ):
        return []

    all_lines = []

    try:

        with pdfplumber.open(
            file_path
        ) as pdf:

            for page_index, page in enumerate(
                pdf.pages,
                1
            ):

                words = page.extract_words(
                    x_tolerance=2,
                    y_tolerance=2,
                    keep_blank_chars=False,
                    use_text_flow=False,
                ) or []

                page_lines = (
                    _group_words_to_lines(
                        words,
                        page_index,
                        page_width=page.width
                    )
                )

                all_lines.extend(
                    page_lines
                )

    except Exception:
        return []

    return all_lines


def has_text_layer(
    file_path
):
    """
    Kiem tra PDF co text layer hay khong.
    Sau nay neu False moi tinh den OCR.
    """

    lines = extract_pdf_lines(
        file_path
    )

    useful_chars = sum(
        len(
            re.sub(
                r"\s+",
                "",
                line.get(
                    "text",
                    ""
                )
            )
        )
        for line in lines
    )

    return useful_chars >= 30


def parse_projects(
    text=None,
    file_path=None
):
    """
    Ham public sau nay cv_ai_parser.py se goi.

    Hien tai chua trich project.
    V26 se duoc xay tung lop:
    1. project section
    2. project record
    3. title candidate
    4. scoring
    """

    return []


__all__ = [
    "parse_projects",
    "extract_pdf_lines",
    "has_text_layer",
    "classify_project_section_heading",
    "find_project_section_headings",
    "extract_project_sections",
    "split_project_section_records",
    "extract_project_records",
]


# =========================================================
# V26_SECTION_DETECTION
#
# Nhan dien heading lien quan:
# - Du an / Do an
# - Project / Projects
# - Bai tap lon
# - Nghien cuu khoa hoc
# - De tai nghien cuu
#
# KHONG hard-code ten CV.
# KHONG hard-code ten du an.
# =========================================================


def _v26_strip_heading_text(
    value
):
    n = normalize_text(
        value
    )

    n = re.sub(
        r"^[\s:|?\-??_/\\]+",
        "",
        n
    )

    n = re.sub(
        r"[\s:|?\-??_/\\]+$",
        "",
        n
    )

    n = re.sub(
        r"\s+",
        " ",
        n
    )

    return n.strip()


def _v26_contains_date(
    value
):
    """
    Dung de phan biet:

        Du an
        -> section heading

    voi:

        Do an Dien tu | 2/2025 - 4/2025
        -> metadata cua mot project
    """

    n = normalize_text(
        value
    )

    patterns = (
        r"\b(?:19|20)\d{2}\b",

        r"\b(?:0?[1-9]|1[0-2])"
        r"\s*/\s*"
        r"(?:19|20)\d{2}\b",
    )

    return any(
        re.search(
            pattern,
            n
        )
        for pattern in patterns
    )


def classify_project_section_heading(
    value
):
    """
    Tra ve:

        PROJECT
        RESEARCH
        PROJECT_RESEARCH
        None
    """

    raw = clean_display_text(
        value
    )

    if not raw:
        return None

    # Bullet thuong la noi dung record,
    # khong phai heading section.
    if raw.lstrip().startswith(
        (
            "?",
            "-",
            "?",
            "?",
        )
    ):
        return None

    # Neu co ngay/thang thi thuong la metadata
    # cua mot project cu the.
    if _v26_contains_date(
        raw
    ):
        return None

    # =====================================================
    # MOT HEADING CO THE CO NHAN PHU SAU DAU |
    #
    # VD:
    # Do an & Bai tap lon tieu bieu | Thanh vien thuc hien
    #
    # Ta kiem tra ca dong day du va phan ben trai.
    # =====================================================

    candidates = [
        raw
    ]

    if "|" in raw:

        left_part = raw.split(
            "|",
            1
        )[0].strip()

        if left_part:
            candidates.append(
                left_part
            )

    for candidate in candidates:

        n = _v26_strip_heading_text(
            candidate
        )

        if not n:
            continue

        words = n.split()

        # Heading section thuong ngan.
        if len(words) > 14:
            continue

        # =================================================
        # PROJECT
        # =================================================

        project_exact = {
            "du an",
            "do an",

            "cac du an",
            "cac do an",

            "du an ca nhan",
            "do an ca nhan",

            "du an hoc tap",
            "do an hoc tap",

            "du an noi bat",
            "do an noi bat",

            "du an tieu bieu",
            "do an tieu bieu",

            "du an da lam",
            "do an da lam",

            "du an thuc te",
            "do an thuc te",

            "du an tai dai hoc",
            "do an tai dai hoc",

            "du an mon hoc",
            "do an mon hoc",

            "bai tap lon",
            "bai tap lon tieu bieu",

            "du an mon hoc, bai tap lon",
            "do an mon hoc, bai tap lon",

            "du an mon hoc bai tap lon",
            "do an mon hoc bai tap lon",

            "project",
            "projects",

            "project experience",

            "personal project",
            "personal projects",

            "academic project",
            "academic projects",

            "selected project",
            "selected projects",

            "featured projects",

            "project highlights",

            "capstone project",
            "capstone projects",
        }

        if n in project_exact:
            return "PROJECT"

        project_patterns = (
            r"^(?:du|do) an"
            r"\s*(?:&|va|/)\s*"
            r"bai tap lon"
            r"(?:\s+(?:tieu bieu|noi bat))?$",

            r"^(?:cac\s+)?(?:du|do) an\s+"
            r"(?:ca nhan|hoc tap|noi bat|tieu bieu|"
            r"da lam|thuc te|mon hoc|tai dai hoc)$",

            r"^(?:personal|academic|selected|featured|capstone)"
            r"\s+projects?$",

            r"^projects?\s+"
            r"(?:experience|portfolio|highlights?|"
            r"selected|academic|personal)$",
        )

        for pattern in project_patterns:

            if re.fullmatch(
                pattern,
                n
            ):
                return "PROJECT"

        # =================================================
        # RESEARCH / NCKH
        # =================================================

        research_exact = {
            "nghien cuu khoa hoc",

            "sinh vien nghien cuu khoa hoc",
            "sinh vien nghien cuu",

            "hoat dong nghien cuu khoa hoc",

            "de tai nghien cuu",
            "de tai nghien cuu khoa hoc",

            "cac de tai nghien cuu",
            "mot so de tai nghien cuu",

            "de tai noi bat",
            "de tai tieu bieu",

            "mot so de tai noi bat",
            "mot so de tai tieu bieu",

            "scientific research",

            "student research",

            "research project",
            "research projects",

            "research experience",
            "research activities",
        }

        if n in research_exact:
            return "RESEARCH"

        # Cho phep cac dang heading co tien to hop ly.
        #
        # VD:
        # Hoat dong / Nghien cuu khoa hoc
        #
        # KHONG chap nhan:
        # Giai nhi nghien cuu khoa hoc cap khoa
        research_patterns = (
            r"^(?:hoat dong\s*(?:/|&|va)?\s*)?"
            r"nghien cuu khoa hoc$",

            r"^sinh vien\s+nghien cuu khoa hoc$",

            r"^(?:scientific|student)\s+research$",
        )

        for pattern in research_patterns:

            if re.fullmatch(
                pattern,
                n
            ):
                return "RESEARCH"

        # =================================================
        # PROJECT + RESEARCH
        # =================================================

        has_project = bool(
            re.search(
                r"(?:\bprojects?\b|\bdu an\b|\bdo an\b)",
                n
            )
        )

        has_research = bool(
            re.search(
                r"(?:\bresearch\b|\bnghien cuu\b)",
                n
            )
        )

        if (
            has_project
            and has_research
            and len(words) <= 10
        ):
            return "PROJECT_RESEARCH"

    return None


def find_project_section_headings(
    file_path
):
    """
    Tim tat ca heading section lien quan
    den Du an / Do an / Project / NCKH.
    """

    lines = extract_pdf_lines(
        file_path
    )

    results = []

    for line in lines:

        section_type = (
            classify_project_section_heading(
                line.get(
                    "text",
                    ""
                )
            )
        )

        if not section_type:
            continue

        item = dict(
            line
        )

        item[
            "section_type"
        ] = section_type

        results.append(
            item
        )

    return results



# =========================================================
# V26_SECTION_EXTRACTOR
#
# Lay noi dung nam trong cac section:
# - PROJECT
# - RESEARCH
# - PROJECT_RESEARCH
#
# Ho tro:
# - 1 cot
# - 2 cot
# - nhieu trang
# - section tiep tuc sang trang sau
#
# Chua chon ten project.
# =========================================================


def classify_general_resume_heading(
    value
):
    """
    Nhan dien cac section CV thong thuong de biet
    khi nao project section ket thuc.

    Tra ve ten section hoac None.
    """

    raw = clean_display_text(
        value
    )

    if not raw:
        return None

    # Bullet la content, khong phai heading.
    if raw.lstrip().startswith(
        (
            "?",
            "-",
            "?",
            "?",
        )
    ):
        return None

    n = _v26_strip_heading_text(
        raw
    )

    if not n:
        return None

    words = n.split()

    if len(words) > 10:
        return None

    exact = {

        # Work
        "kinh nghiem",
        "kinh nghiem lam viec",
        "kinh nghiem cong viec",
        "work experience",
        "working experience",
        "professional experience",
        "employment history",
        "experience",

        # Education
        "hoc van",
        "trinh do hoc van",
        "education",
        "academic background",

        # Skills
        "ky nang",
        "ky nang chuyen mon",
        "ky nang mem",
        "technical skills",
        "professional skills",
        "skills",

        # Certificate
        "chung chi",
        "chung nhan",
        "certification",
        "certifications",
        "certificate",
        "certificates",

        # Languages
        "ngoai ngu",
        "ngon ngu",
        "language",
        "languages",

        # Awards
        "giai thuong",
        "thanh tich",
        "awards",
        "award",
        "achievements",
        "achievement",

        # Activities
        "hoat dong",
        "hoat dong ngoai khoa",
        "extracurricular activities",
        "activities",

        # Interests
        "so thich",
        "interests",
        "hobbies",

        # References
        "nguoi gioi thieu",
        "references",
        "reference",

        # Profile
        "gioi thieu",
        "gioi thieu ban than",
        "thong tin ca nhan",
        "personal information",
        "personal info",
        "profile",
        "about me",

        # Objective
        "muc tieu nghe nghiep",
        "muc tieu",
        "career objective",
        "objective",

        # Contact
        "lien he",
        "thong tin lien he",
        "contact",
        "contact information",
    }

    if n in exact:
        return n

    return None


def _v26_same_column(
    line,
    anchor_x
):
    """
    Kiem tra mot line co thuoc cung cot voi heading hay khong.

    Day la heuristic layout tong quat,
    khong phu thuoc file CV cu the.
    """

    try:
        x0 = float(
            line.get(
                "x0",
                0
            )
        )

        anchor_x = float(
            anchor_x
        )

    except Exception:
        return True

    # Heading o cot phai/main content.
    # Loai sidebar ben trai.
    if anchor_x >= 160:

        return (
            x0 >= anchor_x - 25
        )

    # Heading nam ben trai.
    # Cho phep content cung cot rong,
    # nhung tranh hut cot phai cach qua xa.
    return (
        x0 <= anchor_x + 250
    )


def _v26_line_position(
    line
):
    """
    Khoa sap xep theo:
        page -> top -> x0
    """

    return (
        int(
            line.get(
                "page",
                0
            )
        ),
        float(
            line.get(
                "top",
                0
            )
        ),
        float(
            line.get(
                "x0",
                0
            )
        ),
    )


def _v26_is_after(
    line,
    reference
):
    """
    line co nam sau reference trong tai lieu hay khong.
    """

    line_page = int(
        line.get(
            "page",
            0
        )
    )

    ref_page = int(
        reference.get(
            "page",
            0
        )
    )

    if line_page > ref_page:
        return True

    if line_page < ref_page:
        return False

    line_top = float(
        line.get(
            "top",
            0
        )
    )

    ref_top = float(
        reference.get(
            "top",
            0
        )
    )

    if line_top > ref_top + 1:
        return True

    if line_top < ref_top - 1:
        return False

    return (
        float(
            line.get(
                "x0",
                0
            )
        )
        >
        float(
            reference.get(
                "x0",
                0
            )
        )
    )


def extract_project_sections(
    file_path
):
    """
    Tra ve danh sach section.

    Moi section co dang:

    {
        "section_type": "PROJECT",
        "heading": "...",
        "page": 1,
        "x0": ...,
        "lines": [
            {...},
            {...}
        ]
    }
    """

    lines = extract_pdf_lines(
        file_path
    )

    if not lines:
        return []

    lines = sorted(
        lines,
        key=_v26_line_position
    )

    headings = (
        find_project_section_headings(
            file_path
        )
    )

    if not headings:
        return []

    headings = sorted(
        headings,
        key=_v26_line_position
    )

    sections = []

    for heading_index, heading in enumerate(
        headings
    ):

        anchor_x = float(
            heading.get(
                "x0",
                0
            )
        )

        section_lines = []

        # Heading project/research tiep theo.
        next_project_heading = None

        if (
            heading_index + 1
            < len(headings)
        ):
            next_project_heading = (
                headings[
                    heading_index + 1
                ]
            )

        for line in lines:

            # Chi xet cac dong sau heading.
            if not _v26_is_after(
                line,
                heading
            ):
                continue

            # =============================================
            # GAP NEXT PROJECT / RESEARCH SECTION
            # =============================================

            if (
                next_project_heading
                is not None
                and not _v26_is_after(
                    next_project_heading,
                    line
                )
            ):
                break

            # =============================================
            # CHI LAY CUNG COT
            # =============================================

            if not _v26_same_column(
                line,
                anchor_x
            ):
                continue

            text = clean_display_text(
                line.get(
                    "text",
                    ""
                )
            )

            if not text:
                continue

            # =============================================
            # NEU GAP LAI MOT PROJECT HEADING
            # THI KHONG DUA VAO CONTENT
            # =============================================

            project_heading_type = (
                classify_project_section_heading(
                    text
                )
            )

            if project_heading_type:
                break

            # =============================================
            # GAP SECTION CV KHAC -> STOP
            # =============================================

            general_heading = (
                classify_general_resume_heading(
                    text
                )
            )

            if general_heading:
                break

            section_lines.append(
                line
            )

        sections.append(
            {
                "section_type": heading.get(
                    "section_type"
                ),
                "heading": heading.get(
                    "text",
                    ""
                ),
                "page": heading.get(
                    "page"
                ),
                "top": heading.get(
                    "top"
                ),
                "x0": anchor_x,
                "lines": section_lines,
            }
        )

    return sections



# =========================================================

# =========================================================
# V26_PROJECT_RECORD_SPLITTER
#
# Clean version.
#
# Pipeline:
# section -> project records
#
# This layer DOES NOT choose the final project title.
# =========================================================


_V26_BULLET = "\u2022"
_V26_ENDASH = "\u2013"
_V26_EMDASH = "\u2014"
_V26_COPYRIGHT = "\u00a9"

_V26_LIST_MARKERS = (
    _V26_BULLET,
    "-",
    _V26_ENDASH,
    _V26_EMDASH,
)


def _v26_remove_leading_list_marker(
    value
):
    raw = clean_display_text(
        value
    )

    while True:

        old = raw

        raw = raw.lstrip()

        for marker in _V26_LIST_MARKERS:

            if raw.startswith(
                marker
            ):

                raw = raw[
                    len(marker):
                ].lstrip()

                break

        if raw == old:
            break

    return raw


def _v26_is_footer_line(
    value
):
    raw = clean_display_text(
        value
    )

    if not raw:
        return True

    n = normalize_text(
        raw
    )

    if "topcv.vn" in n:
        return True

    if "copyright" in n:
        return True

    if raw.startswith(
        _V26_COPYRIGHT
    ):
        return True

    return False


def _v26_is_isolated_bullet(
    value
):
    raw = clean_display_text(
        value
    )

    return raw in _V26_LIST_MARKERS


# =========================================================
# V26_REFINEMENT_V3_HELPERS
# =========================================================


def _v26_is_symbol_only_line(
    value
):
    raw = clean_display_text(
        value
    )

    if not raw:
        return True

    return not any(
        ch.isalnum()
        for ch in raw
    )


def _v26_is_project_instance_header(
    value
):
    raw = clean_display_text(
        value
    )

    if not raw:
        return False

    n = normalize_text(
        raw
    )

    # CV template co the chen icon/font symbol
    # truoc header:
    #
    #   [icon] NGUOI THUC HIEN DU AN CHINH
    #
    # Loai bo moi ky tu khong phai chu/so
    # o dau chuoi truoc khi so sanh.
    n = re.sub(
        r"^[^a-z0-9]+",
        "",
        n
    ).strip()

    prefixes = (
        "nguoi thuc hien du an chinh",
        "nguoi thuc hien du an",
        "project owner",
        "main project member",
        "main project contributor",
    )

    return any(
        n.startswith(prefix)
        for prefix in prefixes
    )


def _v26_parenthetical_role(
    value
):
    raw = clean_display_text(
        value
    )

    roles = {
        "truong nhom",
        "nhom truong",
        "ca nhan",
        "du an ca nhan",
        "project ca nhan",
        "leader",
        "team leader",
        "member",
        "team member",
        "personal project",
    }

    for item in re.findall(
        r"\(([^()]*)\)",
        raw
    ):

        if normalize_text(
            item
        ).strip() in roles:
            return True

    return False


def _v26_has_inline_role_or_time(
    value
):
    raw = clean_display_text(
        value
    )

    if _v26_parenthetical_role(
        raw
    ):
        return True

    n = normalize_text(
        raw
    )

    if (
        "hien tai" in n
        or "present" in n
        or "current" in n
    ):
        return True

    patterns = (
        r"\b\d{4}\s*(?:-|\u2013|\u2014)\s*\d{4}\b",

        r"\b(?:0?[1-9]|1[0-2])/\d{4}"
        r"\s*(?:-|\u2013|\u2014)\s*"
        r"(?:0?[1-9]|1[0-2])/\d{4}\b",
    )

    return any(
        re.search(
            pattern,
            n
        )
        for pattern in patterns
    )


def _v26_starts_lowercase(
    value
):
    raw = clean_display_text(
        value
    )

    for ch in raw:

        if ch.isalpha():

            return (
                ch == ch.lower()
                and ch != ch.upper()
            )

    return False


def _v26_inline_colon_project_title(
    value
):
    """
    Xu ly dang:

        TEN DU AN: mo ta...
    """

    raw = clean_display_text(
        value
    )

    if not raw:
        return ""

    if raw.lstrip().startswith(
        _V26_LIST_MARKERS
    ):
        return ""

    if ":" not in raw:
        return ""

    before = raw.split(
        ":",
        1
    )[0].strip()

    if not before:
        return ""

    if _v26_content_label(
        before + ":"
    ):
        return ""

    if _v26_is_probable_role_line(
        before
    ):
        return ""

    words = normalize_text(
        before
    ).split()

    if not (
        2 <= len(words) <= 14
    ):
        return ""

    letters = [
        ch
        for ch in before
        if ch.isalpha()
    ]

    if len(letters) < 5:
        return ""

    upper_count = sum(
        1
        for ch in letters
        if (
            ch == ch.upper()
            and ch != ch.lower()
        )
    )

    ratio = (
        upper_count
        / len(letters)
    )

    if ratio < 0.65:
        return ""

    return _v26_clean_project_title(
        before
    )


def _v26_record_starts_with_top_level_bullet(
    record,
    section
):
    for line in record.get(
        "lines",
        []
    ):

        raw = clean_display_text(
            line.get(
                "text",
                ""
            )
        )

        if not raw:
            continue

        if _v26_is_isolated_bullet(
            raw
        ):
            continue

        return _v26_is_top_level_record_bullet(
            line,
            section
        )

    return False


def _v26_is_date_only_line(
    value
):
    n = normalize_text(
        value
    ).strip()

    if not n:
        return False

    dash = r"(?:-|\u2013|\u2014)"

    patterns = (
        rf"^(?:0?[1-9]|1[0-2])/\d{{4}}\s*{dash}\s*"
        rf"(?:0?[1-9]|1[0-2])/\d{{4}}$",

        rf"^\d{{4}}\s*{dash}\s*\d{{4}}$",

        rf"^(?:0?[1-9]|1[0-2])/\d{{4}}\s*{dash}\s*"
        rf"(?:hien tai|present|current)$",

        rf"^\d{{4}}\s*{dash}\s*"
        rf"(?:hien tai|present|current)$",

        rf"^t\s*(?:0?[1-9]|1[0-2])"
        rf"\s*{dash}\s*"
        rf"t\s*(?:0?[1-9]|1[0-2])/\d{{4}}$",

        rf"^t\s*(?:0?[1-9]|1[0-2])/\d{{4}}"
        rf"\s*{dash}\s*"
        rf"t\s*(?:0?[1-9]|1[0-2])/\d{{4}}$",
    )

    return any(
        re.fullmatch(
            pattern,
            n
        )
        for pattern in patterns
    )

def _v26_content_label(
    value
):
    raw = (
        _v26_remove_leading_list_marker(
            value
        )
    )

    n = normalize_text(
        raw
    )

    labels = (
        "muc tieu",
        "giai phap",

        "noi dung",
        "noi dung thuc hien",
        "noi dung ton tai",

        "ket qua",
        "ket qua dat duoc",

        "mo ta",
        "description",

        "cong nghe",
        "cong nghe su dung",
        "su dung",

        "technology",
        "technologies",
        "tech stack",
        "stack",

        "vai tro",
        "role",
        "position",

        "nhiem vu",
        "responsibility",
        "responsibilities",

        "cong viec dam nhiem",

        "ky nang",
        "ky nang/cong nghe ung dung",

        "phan cung & pcb",
        "lap trinh & giao thuc",
        "thiet ke & mo phong",

        "thanh vien",
        "team size",

        "link",
        "github",
    )

    for label in labels:

        if (
            n == label
            or n.startswith(
                label + ":"
            )
        ):
            return label

    if re.match(
        r"^(?:b|buoc|step)\s*\d+\s*:",
        n
    ):
        return "step"

    return None

def _v26_explicit_title_prefix(
    value
):
    raw = (
        _v26_remove_leading_list_marker(
            value
        )
    )

    n = normalize_text(
        raw
    )

    patterns = (
        # De tai: ...
        # De tai nghien cuu khoa hoc: ...
        r"^de tai"
        r"(?:\s+nghien cuu khoa hoc)?"
        r"\s*:\s*\S",

        # Ten du an:
        # Ten do an:
        # Ten de tai:
        # Ten project:
        r"^ten\s+"
        r"(?:du an|do an|de tai|project)"
        r"\s*:\s*\S",

        # Project name:
        r"^project\s+name\s*:\s*\S",

        # Project:
        r"^project\s*:\s*\S",

        # Du an IoT: ...
        # Do an dien tu: ...
        r"^(?:du an|do an)"
        r"(?:\s+[^:]{1,40})?"
        r"\s*:\s*\S",
    )

    return any(
        re.match(
            pattern,
            n
        )
        for pattern in patterns
    )


def _v26_project_metadata_line(
    value
):
    raw = clean_display_text(
        value
    )

    if not raw:
        return False

    if raw.lstrip().startswith(
        _V26_LIST_MARKERS
    ):
        return False

    n = normalize_text(
        raw
    )

    if _v26_is_project_instance_header(
        raw
    ):
        return True

    if n.startswith(
        "bai tap lon mon "
    ):
        return True

    if n.startswith(
        (
            "do an mon ",
            "du an mon ",
        )
    ):
        return True

    if (
        n.startswith(
            (
                "do an ",
                "du an ",
            )
        )
        and _v26_contains_date(
            raw
        )
    ):
        return True

    return False

def _v26_is_probable_role_line(
    value
):
    n = normalize_text(
        value
    ).strip(
        " .,:;|"
    )

    roles = {
        "lap trinh vien",
        "developer",
        "software developer",
        "frontend developer",
        "backend developer",
        "fullstack developer",
        "full stack developer",

        "team member",
        "member",
        "thanh vien",

        "leader",
        "team leader",
        "truong nhom",

        "researcher",
        "student researcher",

        "intern",
        "internship",
        "thuc tap sinh",
    }

    return n in roles


def _v26_is_probable_institution_line(
    value
):
    n = normalize_text(
        value
    )

    patterns = (
        r"^(?:truong\s+)?dai hoc\b",
        r"^university\b",
        r"^college\b",
        r"^hoc vien\b",
    )

    return any(
        re.search(
            pattern,
            n
        )
        for pattern in patterns
    )


def _v26_title_candidate_shape(
    value
):
    raw = clean_display_text(
        value
    )

    if not raw:
        return False

    if _v26_is_isolated_bullet(
        raw
    ):
        return False

    if _v26_is_footer_line(
        raw
    ):
        return False

    if _v26_is_date_only_line(
        raw
    ):
        return False

    if _v26_content_label(
        raw
    ):
        return False

    if _v26_is_probable_role_line(
        raw
    ):
        return False

    if _v26_is_probable_institution_line(
        raw
    ):
        return False

    if raw.lstrip().startswith(
        _V26_LIST_MARKERS
    ):
        return False

    n = normalize_text(
        raw
    )

    if re.match(
        r"^(?:b|buoc|step)\s*\d+\s*:",
        n
    ):
        return False

    word_count = len(
        n.split()
    )

    return (
        1 <= word_count <= 40
    )


def _v26_is_left_aligned_with_section(
    line,
    section,
    tolerance=12.0
):
    try:

        line_x = float(
            line.get(
                "x0",
                0
            )
        )

        section_x = float(
            section.get(
                "x0",
                0
            )
        )

    except Exception:
        return True

    return (
        abs(
            line_x - section_x
        )
        <= tolerance
    )


def _v26_is_top_level_record_bullet(
    line,
    section
):
    raw = clean_display_text(
        line.get(
            "text",
            ""
        )
    )

    if not raw.startswith(
        _V26_BULLET
    ):
        return False

    if ":" not in raw:
        return False

    # Muc tieu / Giai phap / Ket qua...
    # are content, not project boundaries.
    if _v26_content_label(
        raw
    ):
        return False

    if not _v26_is_left_aligned_with_section(
        line,
        section,
        tolerance=20.0
    ):
        return False

    before_colon = raw.split(
        ":",
        1
    )[0]

    before_colon = (
        _v26_remove_leading_list_marker(
            before_colon
        )
    )

    prefix_words = len(
        normalize_text(
            before_colon
        ).split()
    )

    return (
        1 <= prefix_words <= 8
    )


def _v26_record_has_description(
    record
):
    for line in record.get(
        "lines",
        []
    ):

        raw = clean_display_text(
            line.get(
                "text",
                ""
            )
        )

        if not raw:
            continue

        if raw.startswith(
            _V26_BULLET
        ):
            return True

        if _v26_content_label(
            raw
        ):
            return True

    return False


def _v26_record_has_explicit_title(
    record
):
    return any(
        _v26_explicit_title_prefix(
            line.get(
                "text",
                ""
            )
        )
        for line in record.get(
            "lines",
            []
        )
    )


def _v26_new_record(
    section
):
    return {
        "section_type": section.get(
            "section_type"
        ),
        "section_heading": section.get(
            "heading"
        ),
        "section_page": section.get(
            "page"
        ),
        "lines": [],
    }


def _v26_next_meaningful_lines(
    lines,
    index,
    limit=2
):
    result = []

    for pos in range(
        index + 1,
        len(lines)
    ):

        line = lines[pos]

        raw = clean_display_text(
            line.get(
                "text",
                ""
            )
        )

        if not raw:
            continue

        if _v26_is_footer_line(
            raw
        ):
            continue

        if _v26_is_isolated_bullet(
            raw
        ):
            continue

        result.append(
            line
        )

        if len(result) >= limit:
            break

    return result


def _v26_plain_title_starts_record(
    lines,
    index,
    current,
    section
):
    if current is None:
        return False

    if not current.get(
        "lines"
    ):
        return False

    if not _v26_record_has_description(
        current
    ):
        return False

    line = lines[index]

    raw = clean_display_text(
        line.get(
            "text",
            ""
        )
    )

    if not _v26_title_candidate_shape(
        raw
    ):
        return False

    if not _v26_is_left_aligned_with_section(
        line,
        section,
        tolerance=12.0
    ):
        return False

    if _v26_has_inline_role_or_time(
        raw
    ):
        return True

    lookahead = _v26_next_meaningful_lines(
        lines,
        index,
        limit=2
    )

    if not lookahead:
        return False

    first = clean_display_text(
        lookahead[0].get(
            "text",
            ""
        )
    )

    if _v26_is_probable_role_line(
        first
    ):
        return True

    if _v26_explicit_title_prefix(
        first
    ):
        return True

    if len(lookahead) >= 2:

        second = clean_display_text(
            lookahead[1].get(
                "text",
                ""
            )
        )

        if (
            _v26_title_candidate_shape(
                first
            )
            and _v26_is_left_aligned_with_section(
                lookahead[0],
                section,
                tolerance=12.0
            )
            and _v26_is_probable_role_line(
                second
            )
        ):
            return True

    return False

def split_project_section_records(
    section
):
    lines = list(
        section.get(
            "lines",
            []
        )
    )

    records = []

    current = None

    for index, line in enumerate(
        lines
    ):

        raw = clean_display_text(
            line.get(
                "text",
                ""
            )
        )

        if not raw:
            continue

        if _v26_is_footer_line(
            raw
        ):
            continue

        if _v26_is_isolated_bullet(
            raw
        ):
            continue

        explicit_title = (
            _v26_explicit_title_prefix(
                raw
            )
        )

        metadata = (
            _v26_project_metadata_line(
                raw
            )
        )

        top_level_bullet = (
            _v26_is_top_level_record_bullet(
                line,
                section
            )
        )

        inline_colon_title = (
            _v26_inline_colon_project_title(
                raw
            )
        )

        plain_boundary = (
            _v26_plain_title_starts_record(
                lines,
                index,
                current,
                section
            )
        )

        start_new = False

        if metadata:

            if (
                current is not None
                and current["lines"]
            ):
                start_new = True

        elif explicit_title:

            if (
                top_level_bullet
                and current is not None
                and current["lines"]
                and _v26_record_starts_with_top_level_bullet(
                    current,
                    section
                )
            ):
                start_new = True

            elif (
                current is not None
                and current["lines"]
                and _v26_record_has_explicit_title(
                    current
                )
            ):
                start_new = True

        elif top_level_bullet:

            if (
                current is not None
                and current["lines"]
                and _v26_record_starts_with_top_level_bullet(
                    current,
                    section
                )
            ):
                start_new = True

        elif inline_colon_title:

            if (
                current is not None
                and current["lines"]
            ):
                start_new = True

        elif plain_boundary:

            start_new = True

        if start_new:

            records.append(
                current
            )

            current = None

        if current is None:

            current = _v26_new_record(
                section
            )

        current[
            "lines"
        ].append(
            line
        )

    if (
        current is not None
        and current["lines"]
    ):
        records.append(
            current
        )

    return records

def extract_project_records(
    file_path
):
    """
    PDF -> project/research sections -> project records.

    Intermediate API.
    Does not choose final project names yet.
    """

    sections = extract_project_sections(
        file_path
    )

    records = []

    for section in sections:

        records.extend(
            split_project_section_records(
                section
            )
        )

    return records



# =========================================================
# V26_PROJECT_TITLE_EXTRACTOR
#
# Record -> ONLY project title
#
# UI chi su dung ket qua cua layer nay.
# =========================================================


def _v26_clean_project_title(
    value
):
    title = clean_display_text(
        value
    )

    if not title:
        return ""

    title = re.sub(
        r"\b\d{4}\s*"
        r"(?:-|\u2013|\u2014)"
        r"\s*\d{4}\b",
        " ",
        title
    )

    title = re.sub(
        r"\b(?:0?[1-9]|1[0-2])/\d{4}"
        r"\s*(?:-|\u2013|\u2014)\s*"
        r"(?:0?[1-9]|1[0-2])/\d{4}\b",
        " ",
        title
    )

    title = re.sub(
        r"\b(?:0?[1-9]|1[0-2])/\d{4}"
        r"\s*(?:-|\u2013|\u2014)\s*"
        r"(?:Hi\u1ec7n t\u1ea1i|Present|Current)\b",
        " ",
        title,
        flags=re.IGNORECASE
    )

    title = re.sub(
        r"\bT\s*(?:0?[1-9]|1[0-2])"
        r"\s*(?:-|\u2013|\u2014)\s*"
        r"T\s*(?:0?[1-9]|1[0-2])/\d{4}\b",
        " ",
        title,
        flags=re.IGNORECASE
    )

    def remove_role_parentheses(
        match
    ):
        inner = match.group(1)

        roles = {
            "truong nhom",
            "nhom truong",
            "ca nhan",
            "du an ca nhan",
            "project ca nhan",
            "leader",
            "team leader",
            "member",
            "team member",
            "personal project",
        }

        if normalize_text(
            inner
        ).strip() in roles:
            return " "

        return match.group(0)

    title = re.sub(
        r"\(([^()]*)\)",
        remove_role_parentheses,
        title
    )

    title = re.sub(
        r"\s+",
        " ",
        title
    )

    title = title.strip(
        " \t\r\n|;:-/"
    )

    title = re.sub(
        r"(?<=\w)\(",
        " (",
        title
    )

    return title.strip()

def _v26_record_joined_text(
    record
):
    parts = []

    for line in record.get(
        "lines",
        []
    ):

        raw = clean_display_text(
            line.get(
                "text",
                ""
            )
        )

        if raw:
            parts.append(
                raw
            )

    return re.sub(
        r"\s+",
        " ",
        " ".join(
            parts
        )
    ).strip()


def _v26_title_from_quotes(
    record
):
    """
    Strong evidence.

    Example structure:
        ... "Project title" ...
    """

    text = _v26_record_joined_text(
        record
    )

    if not text:
        return ""

    quote_pattern = (
        r'["\u201c\u201d]'
        r'([^"\u201c\u201d]{3,220})'
        r'["\u201c\u201d]'
    )

    matches = re.findall(
        quote_pattern,
        text
    )

    for value in matches:

        title = _v26_clean_project_title(
            value
        )

        word_count = len(
            normalize_text(
                title
            ).split()
        )

        if (
            title
            and 2 <= word_count <= 35
        ):
            return title

    return ""


def _v26_title_from_explicit_prefix(
    record
):
    """
    Strong evidence:

        De tai: ABC
        De tai nghien cuu khoa hoc: ABC
        Project: ABC
        Project name: ABC
        Du an IoT: ABC
    """

    for line in record.get(
        "lines",
        []
    ):

        raw = (
            _v26_remove_leading_list_marker(
                line.get(
                    "text",
                    ""
                )
            )
        )

        if not raw:
            continue

        if not _v26_explicit_title_prefix(
            raw
        ):
            continue

        if ":" not in raw:
            continue

        title = raw.split(
            ":",
            1
        )[1]

        title = _v26_clean_project_title(
            title
        )

        if title:
            return title

    return ""


def _v26_title_from_plain_record_header(
    record
):
    parts = []

    previous_title_line = None

    saw_project_metadata = False

    for line in record.get(
        "lines",
        []
    ):

        raw = clean_display_text(
            line.get(
                "text",
                ""
            )
        )

        if not raw:
            continue

        if _v26_is_symbol_only_line(
            raw
        ):
            continue

        if _v26_is_footer_line(
            raw
        ):
            continue

        if _v26_is_isolated_bullet(
            raw
        ):
            continue

        if _v26_project_metadata_line(
            raw
        ):
            saw_project_metadata = True
            continue

        if _v26_is_date_only_line(
            raw
        ):
            continue

        if _v26_is_probable_role_line(
            raw
        ):
            if parts:
                break

            continue

        if _v26_content_label(
            raw
        ):
            if parts:
                break

            continue

        if raw.lstrip().startswith(
            _V26_LIST_MARKERS
        ):
            if parts:
                break

            continue

        if _v26_explicit_title_prefix(
            raw
        ):
            continue

        inline_title = (
            _v26_inline_colon_project_title(
                raw
            )
        )

        if inline_title:

            if not parts:
                return inline_title

            break

        if not _v26_title_candidate_shape(
            raw
        ):

            if parts:
                break

            continue

        cleaned = _v26_clean_project_title(
            raw
        )

        if not cleaned:
            continue

        if not parts:

            parts.append(
                cleaned
            )

            previous_title_line = line

            continue

        if (
            line.get("page")
            != previous_title_line.get("page")
        ):
            break

        gap = (
            float(
                line.get(
                    "top",
                    0
                )
            )
            -
            float(
                previous_title_line.get(
                    "top",
                    0
                )
            )
        )

        if gap > 28:
            break

        if saw_project_metadata:

            parts.append(
                cleaned
            )

            previous_title_line = line

            if len(parts) >= 3:
                break

            continue

        if _v26_starts_lowercase(
            raw
        ):

            parts.append(
                cleaned
            )

            previous_title_line = line

            if len(parts) >= 3:
                break

            continue

        break

    if not parts:
        return ""

    return _v26_clean_project_title(
        " ".join(
            parts
        )
    )

def extract_title_from_project_record(
    record
):
    title = _v26_title_from_quotes(
        record
    )

    if title:
        return title

    title = _v26_title_from_explicit_prefix(
        record
    )

    if title:
        return title

    for line in record.get(
        "lines",
        []
    ):

        title = _v26_inline_colon_project_title(
            line.get(
                "text",
                ""
            )
        )

        if title:
            return title

    title = _v26_title_from_plain_record_header(
        record
    )

    if title:
        return title

    return ""

def extract_project_titles(
    file_path
):
    """
    PUBLIC OUTPUT:

        [
            "Project A",
            "Project B",
            "Project C"
        ]

    No description.
    No role.
    No technology.
    No date.
    """

    records = extract_project_records(
        file_path
    )

    titles = []

    seen = set()

    for record in records:

        title = (
            extract_title_from_project_record(
                record
            )
        )

        if not title:
            continue

        key = normalize_text(
            title
        )

        if not key:
            continue

        if key in seen:
            continue

        seen.add(
            key
        )

        titles.append(
            title
        )

    return titles

# =========================================================
# V4_GLOBAL_PROJECT_SCANNER
# =========================================================
#
# Muc tieu:
# - Tu doc CV moi.
# - Khong dua vao ten file.
# - Khong gan san ten du an.
# - Tim title candidate dua tren:
#       + heading
#       + layout
#       + date
#       + role
#       + bullet
#       + description
#       + explicit prefix
#
# V4 hien tai CHUA thay the V3.
# =========================================================


def _v4_strip_leading_marker(
    value
):
    raw = clean_display_text(
        value
    )

    if not raw:
        return ""

    # Icon cua font PDF / private-use unicode
    raw = re.sub(
        r"^[\ue000-\uf8ff]+\s*",
        "",
        raw
    )

    # Bullet
    raw = re.sub(
        r"^[\u2022\u25aa\u25cf\u25e6\u25a0"
        r"\u2013\u2014\-]+\s*",
        "",
        raw
    )

    return raw.strip()


def _v4_strip_number_prefix(
    value
):
    raw = _v4_strip_leading_marker(
        value
    )

    raw = re.sub(
        r"^\s*\d{1,2}\s*[\.\)\:\-]\s*",
        "",
        raw
    )

    return raw.strip()


def _v4_word_count(
    value
):
    return len(
        re.findall(
            r"\w+",
            normalize_text(
                value
            ),
            flags=re.UNICODE
        )
    )


def _v4_upper_ratio(
    value
):
    letters = [
        ch
        for ch in value
        if ch.isalpha()
    ]

    if not letters:
        return 0.0

    uppercase = sum(
        1
        for ch in letters
        if (
            ch == ch.upper()
            and ch != ch.lower()
        )
    )

    return (
        uppercase
        / len(letters)
    )


def _v4_is_project_heading(
    value
):
    raw = _v4_strip_number_prefix(
        value
    )

    n = normalize_text(
        raw
    ).strip(
        " :|-"
    )

    if not n:
        return False

    exact = {
        "du an",
        "cac du an",
        "du an tieu bieu",
        "du an ca nhan",
        "du an hoc tap",
        "du an noi bat",

        "do an",
        "do an mon hoc",
        "do an tieu bieu",

        "bai tap lon",
        "do an va bai tap lon",
        "do an & bai tap lon",

        "nghien cuu khoa hoc",
        "du an nghien cuu",
        "nckh",

        "project",
        "projects",
        "project experience",
        "project experiences",
        "personal project",
        "personal projects",
        "academic project",
        "academic projects",
        "selected project",
        "selected projects",
        "featured projects",
    }

    if n in exact:
        return True

    # Cac heading ket hop thuong gap.
    if (
        "du an hoc tap" in n
        and _v4_word_count(
            raw
        ) <= 10
    ):
        return True

    if (
        "do an" in n
        and "bai tap lon" in n
        and _v4_word_count(
            raw
        ) <= 12
    ):
        return True

    if (
        "project" in n
        and any(
            word in n
            for word in (
                "experience",
                "academic",
                "personal",
                "selected",
                "featured",
            )
        )
        and _v4_word_count(
            raw
        ) <= 8
    ):
        return True

    return False


def _v4_explicit_project_title(
    value
):
    """
    Lay title trong cac dang tong quat:

        Du an: ABC
        Do an: ABC
        De tai: ABC
        Project: ABC
        Project Title: ABC
        NCKH: ABC
    """

    raw = _v4_strip_number_prefix(
        value
    )

    if not raw:
        return ""

    n = normalize_text(
        raw
    )

    pattern = (
        r"^(?:"
        r"du an"
        r"|do an"
        r"|de tai"
        r"|project(?:\s+(?:name|title))?"
        r"|bai tap lon"
        r"|nghien cuu khoa hoc"
        r"|nckh"
        r")"
        r"\s*(?:\:|\-|\u2013|\u2014)\s*"
        r"(.+)$"
    )

    match = re.match(
        pattern,
        n
    )

    if not match:
        return ""

    start = match.start(
        1
    )

    candidate = raw[
        start:
    ].strip()

    if not candidate:
        return ""

    return _v26_clean_project_title(
        candidate
    )


def _v4_is_bad_candidate(
    value
):
    raw = _v4_strip_number_prefix(
        value
    )

    if not raw:
        return True

    n = normalize_text(
        raw
    )

    if _v26_is_date_only_line(
        raw
    ):
        return True

    if _v26_is_probable_role_line(
        raw
    ):
        return True

    if _v26_content_label(
        raw
    ):
        return True

    if _v26_project_metadata_line(
        raw
    ):
        return True

    if _v4_is_project_heading(
        raw
    ):
        return True

    if _v26_is_symbol_only_line(
        raw
    ):
        return True

    # Email / URL ro rang
    if re.search(
        r"(?:https?://|www\.|@\w)",
        raw,
        flags=re.IGNORECASE
    ):
        return True

    # Dien thoai
    digits = re.sub(
        r"\D",
        "",
        raw
    )

    if (
        len(digits) >= 9
        and len(digits) >= len(raw) * 0.5
    ):
        return True

    # Qua ngan
    words = _v4_word_count(
        raw
    )

    if words < 2:
        return True

    # Qua dai -> thuong la paragraph mo ta
    if (
        words > 30
        or len(raw) > 220
    ):
        return True

    return False


def _v4_general_heading(
    value
):
    """
    Heading CV khac de biet khi nao da roi khoi
    khu vuc du an.
    """

    raw = _v4_strip_number_prefix(
        value
    )

    if not raw:
        return False

    if _v4_is_project_heading(
        raw
    ):
        return False

    try:
        result = classify_general_resume_heading(
            raw
        )

        return bool(
            result
        )

    except Exception:
        return False


def _v4_near_project_heading(
    lines,
    index,
    max_back=14
):
    """
    Tim heading du an gan candidate.

    Neu gap heading CV khac truoc khi gap project heading
    thi dung.
    """

    current_page = lines[
        index
    ].get(
        "page"
    )

    lower = max(
        0,
        index - max_back
    )

    for j in range(
        index - 1,
        lower - 1,
        -1
    ):

        line = lines[j]

        page = line.get(
            "page"
        )

        if (
            current_page is not None
            and page is not None
            and current_page - page > 1
        ):
            break

        raw = line.get(
            "text",
            ""
        )

        if _v4_is_project_heading(
            raw
        ):
            return True

        if _v4_general_heading(
            raw
        ):
            break

    return False


def _v4_previous_meaningful_line(
    lines,
    index
):
    for j in range(
        index - 1,
        max(
            -1,
            index - 4
        ),
        -1
    ):

        raw = clean_display_text(
            lines[j].get(
                "text",
                ""
            )
        )

        if not raw:
            continue

        if _v26_is_symbol_only_line(
            raw
        ):
            continue

        return lines[j]

    return None


def _v4_next_meaningful_line(
    lines,
    index
):
    for j in range(
        index + 1,
        min(
            len(lines),
            index + 5
        )
    ):

        raw = clean_display_text(
            lines[j].get(
                "text",
                ""
            )
        )

        if not raw:
            continue

        if _v26_is_symbol_only_line(
            raw
        ):
            continue

        return lines[j]

    return None


def _v4_following_supports_title(
    lines,
    index
):
    nxt = _v4_next_meaningful_line(
        lines,
        index
    )

    if not nxt:
        return False

    raw = clean_display_text(
        nxt.get(
            "text",
            ""
        )
    )

    if _v26_is_date_only_line(
        raw
    ):
        return True

    if _v26_is_probable_role_line(
        raw
    ):
        return True

    if _v26_content_label(
        raw
    ):
        return True

    if raw.lstrip().startswith(
        _V26_LIST_MARKERS
    ):
        return True

    n = normalize_text(
        raw
    )

    support_prefixes = (
        "mo ta",
        "vai tro",
        "cong nghe",
        "nhiem vu",
        "cong viec",
        "responsibil",
        "description",
        "technology",
        "tech stack",
    )

    return any(
        n.startswith(
            prefix
        )
        for prefix in support_prefixes
    )


def _v4_previous_supports_title(
    lines,
    index
):
    prev = _v4_previous_meaningful_line(
        lines,
        index
    )

    if not prev:
        return False

    raw = clean_display_text(
        prev.get(
            "text",
            ""
        )
    )

    if _v26_is_date_only_line(
        raw
    ):
        return True

    if _v26_is_probable_role_line(
        raw
    ):
        return True

    if _v26_is_project_instance_header(
        raw
    ):
        return True

    return False


def _v4_is_numbered_line(
    value
):
    raw = _v4_strip_leading_marker(
        value
    )

    return bool(
        re.match(
            r"^\s*\d{1,2}\s*[\.\)\:\-]\s*\S",
            raw
        )
    )


def _v4_same_title_alignment(
    first,
    second
):
    if (
        first.get("page")
        != second.get("page")
    ):
        return False

    x1 = float(
        first.get(
            "x0",
            0
        )
        or 0
    )

    x2 = float(
        second.get(
            "x0",
            0
        )
        or 0
    )

    if abs(
        x1 - x2
    ) > 18:
        return False

    top1 = float(
        first.get(
            "top",
            0
        )
        or 0
    )

    top2 = float(
        second.get(
            "top",
            0
        )
        or 0
    )

    gap = top2 - top1

    return (
        0
        < gap
        <= 30
    )


def _v4_join_wrapped_title(
    lines,
    index,
    title
):
    """
    Ghep title xuong dong trong cac truong hop co
    bang chung tuong doi manh.

    Khong ghep paragraph mo ta mot cach tu do.
    """

    parts = [
        title
    ]

    current_line = lines[
        index
    ]

    current_raw = _v4_strip_number_prefix(
        current_line.get(
            "text",
            ""
        )
    )

    current_upper = _v4_upper_ratio(
        current_raw
    )

    for step in (
        1,
        2,
    ):

        j = index + step

        if j >= len(
            lines
        ):
            break

        nxt = lines[j]

        raw = _v4_strip_number_prefix(
            nxt.get(
                "text",
                ""
            )
        )

        if not raw:
            break

        if not _v4_same_title_alignment(
            current_line,
            nxt
        ):
            break

        if _v4_is_bad_candidate(
            raw
        ):
            break

        if _v4_explicit_project_title(
            raw
        ):
            break

        if _v4_is_project_heading(
            raw
        ):
            break

        starts_lower = (
            _v26_starts_lowercase(
                raw
            )
        )

        next_upper = (
            _v4_upper_ratio(
                raw
            )
        )

        # Bang chung cho title bi wrap:
        #
        # 1. dong tiep theo bat dau chu thuong
        # 2. ca hai dong deu viet hoa manh
        #
        should_join = (
            starts_lower
            or (
                current_upper >= 0.60
                and next_upper >= 0.60
            )
        )

        if not should_join:
            break

        parts.append(
            raw
        )

        current_line = nxt
        current_upper = next_upper

    return _v26_clean_project_title(
        " ".join(
            parts
        )
    )


def _v4_candidate_score(
    lines,
    index
):
    line = lines[
        index
    ]

    original = clean_display_text(
        line.get(
            "text",
            ""
        )
    )

    explicit = _v4_explicit_project_title(
        original
    )

    if explicit:
        return {
            "title": explicit,
            "score": 10,
            "evidence": [
                "explicit-prefix"
            ],
        }

    raw = _v4_strip_number_prefix(
        original
    )

    if _v4_is_bad_candidate(
        raw
    ):
        return None

    score = 0
    evidence = []

    near_heading = (
        _v4_near_project_heading(
            lines,
            index
        )
    )

    if near_heading:
        score += 4
        evidence.append(
            "near-project-heading"
        )

    if _v4_previous_supports_title(
        lines,
        index
    ):
        score += 3
        evidence.append(
            "previous-date-role-header"
        )

    if _v4_following_supports_title(
        lines,
        index
    ):
        score += 2
        evidence.append(
            "next-role-description"
        )

    if _v4_is_numbered_line(
        original
    ):
        score += 2
        evidence.append(
            "numbered-item"
        )

    upper_ratio = _v4_upper_ratio(
        raw
    )

    if upper_ratio >= 0.70:
        score += 1
        evidence.append(
            "uppercase-title-shape"
        )

    words = _v4_word_count(
        raw
    )

    if 3 <= words <= 18:
        score += 1
        evidence.append(
            "reasonable-title-length"
        )

    # Dinh dang rat giong sentence mo ta.
    if (
        words >= 18
        and raw.endswith(
            "."
        )
    ):
        score -= 2
        evidence.append(
            "long-sentence-penalty"
        )

    # Chu thuong o dau ma khong co bang chung manh
    # thuong la continuation cua paragraph.
    if (
        _v26_starts_lowercase(
            raw
        )
        and not near_heading
    ):
        score -= 2
        evidence.append(
            "lowercase-penalty"
        )

    title = _v4_join_wrapped_title(
        lines,
        index,
        raw
    )

    if not title:
        return None

    return {
        "title": title,
        "score": score,
        "evidence": evidence,
    }


def extract_global_project_candidates(
    file_path,
    min_score=4
):
    """
    Quet toan bo PDF va tra ve candidate.

    KHONG biet truoc ten CV.
    KHONG biet truoc ten du an.
    """

    lines = extract_pdf_lines(
        file_path
    )

    candidates = []

    seen = set()

    for index in range(
        len(lines)
    ):

        result = _v4_candidate_score(
            lines,
            index
        )

        if not result:
            continue

        if result[
            "score"
        ] < min_score:
            continue

        title = result[
            "title"
        ]

        key = normalize_text(
            title
        )

        key = re.sub(
            r"\W+",
            " ",
            key
        ).strip()

        if not key:
            continue

        if key in seen:
            continue

        seen.add(
            key
        )

        line = lines[
            index
        ]

        candidates.append(
            {
                "title": title,
                "score": result[
                    "score"
                ],
                "evidence": result[
                    "evidence"
                ],
                "page": line.get(
                    "page"
                ),
                "top": line.get(
                    "top"
                ),
                "source_text": line.get(
                    "text",
                    ""
                ),
            }
        )

    return candidates


def extract_global_project_titles(
    file_path,
    min_score=6
):
    """
    Ban conservative cua Global Scanner.
    """

    candidates = (
        extract_global_project_candidates(
            file_path,
            min_score=min_score
        )
    )

    return [
        item["title"]
        for item in candidates
    ]


def extract_project_titles_v4(
    file_path,
    global_min_score=6
):
    """
    V4 thu nghiem.

    1. Lay V3 hien tai.
    2. Global Scanner tu doc PDF.
    3. Hop nhat va loai trung.

    CHUA duoc noi vao production.
    """

    base_titles = (
        extract_project_titles(
            file_path
        )
    )

    global_titles = (
        extract_global_project_titles(
            file_path,
            min_score=global_min_score
        )
    )

    result = []
    seen = set()

    for title in (
        list(base_titles)
        + list(global_titles)
    ):

        clean = _v26_clean_project_title(
            title
        )

        if not clean:
            continue

        key = normalize_text(
            clean
        )

        key = re.sub(
            r"\W+",
            " ",
            key
        ).strip()

        if not key:
            continue

        if key in seen:
            continue

        seen.add(
            key
        )

        result.append(
            clean
        )

    return result

# =========================================================
# V4_1_CONTEXT_GATE
# =========================================================
#
# Khong hard-code:
# - ten CV
# - ten ung vien
# - ten du an
#
# Chi dung cau truc CV tong quat.
# =========================================================


def _v41_strip_date_prefix(
    value
):
    raw = clean_display_text(
        value
    )

    if not raw:
        return ""

    patterns = (
        # 09/2025 - 11/2025
        r"^\s*(?:0?[1-9]|1[0-2])/\d{4}"
        r"\s*(?:-|\u2013|\u2014)\s*"
        r"(?:0?[1-9]|1[0-2])/\d{4}\s*",

        # T6/2024 - T8/2024
        r"^\s*T\s*(?:0?[1-9]|1[0-2])/\d{4}"
        r"\s*(?:-|\u2013|\u2014)\s*"
        r"T\s*(?:0?[1-9]|1[0-2])/\d{4}\s*",

        # 2024 - 2025
        r"^\s*\d{4}"
        r"\s*(?:-|\u2013|\u2014)\s*"
        r"\d{4}\s*",

        # 2022 - Hi?n t?i / Nay
        r"^\s*\d{4}"
        r"\s*(?:-|\u2013|\u2014)\s*"
        r"(?:Hi?n t?i|Nay|Present|Current)\s*",
    )

    result = raw

    for pattern in patterns:

        new_value = re.sub(
            pattern,
            "",
            result,
            count=1,
            flags=re.IGNORECASE
        )

        if new_value != result:
            return new_value.strip()

    return result.strip()


def _v41_strong_nonproject_heading(
    value
):
    raw = _v4_strip_number_prefix(
        value
    )

    n = normalize_text(
        raw
    ).strip(
        " :|-"
    )

    headings = {
        "muc tieu nghe nghiep",
        "muc tieu",
        "thong tin ca nhan",

        "hoc van",
        "education",

        "kinh nghiem",
        "kinh nghiem lam viec",
        "work experience",
        "experience",

        "ky nang",
        "skills",
        "skill",

        "chung chi",
        "certificates",
        "certifications",

        "ngoai ngu",
        "languages",

        "so thich",
        "interests",
        "hobbies",

        "danh hieu va giai thuong",
        "giai thuong",
        "awards",
        "achievements",

        "lien he",
        "contact",
    }

    return n in headings


def _v41_project_trigger(
    value
):
    raw = _v41_strip_date_prefix(
        value
    )

    if not raw:
        return False

    if _v4_is_project_heading(
        raw
    ):
        return True

    if _v26_project_metadata_line(
        raw
    ):
        return True

    n = normalize_text(
        raw
    )

    triggers = (
        "nghien cuu khoa hoc",
        "hoi nghi nghien cuu khoa hoc",
        "de tai nghien cuu",
        "scientific research",
        "research project",
    )

    if any(
        item in n
        for item in triggers
    ):
        return True

    if n.startswith(
        (
            "do an mon ",
            "du an mon ",
            "bai tap lon ",
            "project ",
        )
    ):
        return True

    return False


def _v41_context_before(
    lines,
    index,
    max_back=20
):
    """
    Tra ve bang chung section nam truoc candidate.

    Khong coi HOAT DONG la section ket thuc,
    vi nhieu CV dat project/NCKH trong HOAT DONG.
    """

    lower = max(
        0,
        index - max_back
    )

    for j in range(
        index - 1,
        lower - 1,
        -1
    ):

        raw = clean_display_text(
            lines[j].get(
                "text",
                ""
            )
        )

        if not raw:
            continue

        if _v4_is_project_heading(
            raw
        ):
            return "project-heading"

        if _v41_project_trigger(
            raw
        ):
            return "project-trigger"

        if _v41_strong_nonproject_heading(
            raw
        ):
            break

    return ""


def _v41_inline_metadata_title(
    value
):
    """
    Vi du tong quat:

        03/2026 - 06/2026
        Do an Vien thong | Ten du an

    => Ten du an
    """

    raw = _v41_strip_date_prefix(
        value
    )

    if not raw:
        return ""

    if "|" not in raw:
        return ""

    left, right = raw.split(
        "|",
        1
    )

    left_n = normalize_text(
        left
    )

    markers = (
        "do an",
        "du an",
        "project",
        "bai tap lon",
        "nghien cuu",
        "nckh",
    )

    if not any(
        marker in left_n
        for marker in markers
    ):
        return ""

    right = clean_display_text(
        right
    )

    if not right:
        return ""

    return _v26_clean_project_title(
        right
    )


def _v41_role_prefixed_title(
    value
):
    """
    Vi du:

        Truong nhom thiet ke He thong ...
        Thanh vien xay dung Robot ...

    Loai role, khong coi role la ten project.
    """

    raw = _v41_strip_date_prefix(
        value
    )

    pattern = (
        r"^\s*(?:"
        r"Tr??ng nh?m"
        r"|Nh?m tr??ng"
        r"|Th?nh vi?n"
        r"|Leader"
        r"|Team Leader"
        r"|Project Leader"
        r")"
        r"\s+"
        r"(?:(?:thi?t k?|x?y d?ng|ph?t tri?n|th?c hi?n)"
        r"\s+)?"
        r"(.+)$"
    )

    match = re.match(
        pattern,
        raw,
        flags=re.IGNORECASE
    )

    if not match:
        return ""

    candidate = clean_display_text(
        match.group(1)
    )

    if not candidate:
        return ""

    return candidate


def _v41_project_shape_score(
    value
):
    """
    Chi nhan cac hinh dang title du an pho bien.

    Day KHONG phai danh sach ten project.
    """

    raw = clean_display_text(
        value
    )

    n = normalize_text(
        raw
    ).strip()

    if not n:
        return 0

    # Strong noun: rat thuong la ten san pham/he thong.
    strong_starts = (
        "he thong ",
        "robot ",
        "smart ",
        "system ",
        "machine ",
        "website ",
        "web app ",
        "mobile app ",
        "ung dung ",
        "mo hinh ",
        "mach ",
        "anten ",
        "bo chuyen doi ",
        "may do ",
    )

    if n.startswith(
        strong_starts
    ):
        return 3

    # Action title.
    action_starts = (
        "thiet ke ",
        "xay dung ",
        "mo phong ",
        "nghien cuu ",
        "phat trien ",
        "che tao ",
        "trien khai ",
        "design ",
        "develop ",
        "build ",
        "simulation ",
    )

    if n.startswith(
        action_starts
    ):
        return 2

    return 0


def _v41_is_bullet_line(
    value
):
    raw = clean_display_text(
        value
    )

    return bool(
        re.match(
            r"^\s*[\u2022\u25aa\u25cf\u25e6\u25a0\-]",
            raw
        )
    )


def _v41_following_title_support(
    lines,
    index
):
    """
    Date cua project tiep theo KHONG duoc tinh la
    bang chung cho title hien tai.
    """

    nxt = _v4_next_meaningful_line(
        lines,
        index
    )

    if not nxt:
        return 0

    raw = clean_display_text(
        nxt.get(
            "text",
            ""
        )
    )

    if _v26_is_probable_role_line(
        raw
    ):
        return 3

    if _v26_content_label(
        raw
    ):
        return 2

    return 0


def _v41_join_wrapped_title(
    lines,
    index,
    title
):
    """
    Ghep title bi xuong dong.

    Chi ghep khi dong tiep theo co layout gan nhau
    va co dau hieu continuation ro.
    """

    result = [
        clean_display_text(
            title
        )
    ]

    current = lines[
        index
    ]

    for step in (
        1,
        2,
    ):

        j = index + step

        if j >= len(
            lines
        ):
            break

        nxt = lines[j]

        raw = clean_display_text(
            nxt.get(
                "text",
                ""
            )
        )

        if not raw:
            break

        if _v41_strong_nonproject_heading(
            raw
        ):
            break

        if _v4_is_project_heading(
            raw
        ):
            break

        if _v26_is_date_only_line(
            raw
        ):
            break

        if _v26_content_label(
            raw
        ):
            break

        if _v26_is_probable_role_line(
            raw
        ):
            break

        if _v41_is_bullet_line(
            raw
        ):
            break

        if not _v4_same_title_alignment(
            current,
            nxt
        ):
            break

        # Dong wrap thuong:
        # - bat dau chu thuong
        # - hoac title dang VIET HOA tiep tuc.
        continuation = (
            _v26_starts_lowercase(
                raw
            )
            or (
                _v4_upper_ratio(
                    result[-1]
                ) >= 0.60
                and _v4_upper_ratio(
                    raw
                ) >= 0.60
            )
        )

        if not continuation:
            break

        result.append(
            raw
        )

        current = nxt

    return _v26_clean_project_title(
        " ".join(
            result
        )
    )


def _v4_candidate_score(
    lines,
    index
):
    """
    V4.1 scoring.

    Ham nay override scorer V4 cu.
    """

    line = lines[
        index
    ]

    original = clean_display_text(
        line.get(
            "text",
            ""
        )
    )

    if not original:
        return None

    # -----------------------------------------------------
    # 1. Prefix ro rang: Du an:, De tai:, Project:
    # -----------------------------------------------------

    explicit = _v4_explicit_project_title(
        original
    )

    if explicit:

        return {
            "title": explicit,
            "score": 10,
            "evidence": [
                "explicit-project-prefix"
            ],
        }


    # -----------------------------------------------------
    # 2. Do an ... | Ten project
    # -----------------------------------------------------

    inline = _v41_inline_metadata_title(
        original
    )

    if inline:

        return {
            "title": inline,
            "score": 10,
            "evidence": [
                "project-metadata-inline-title"
            ],
        }


    # -----------------------------------------------------
    # 3. Role + project title
    # -----------------------------------------------------

    role_title = _v41_role_prefixed_title(
        original
    )

    if (
        role_title
        and _v41_project_shape_score(
            role_title
        ) > 0
    ):

        role_title = _v41_join_wrapped_title(
            lines,
            index,
            role_title
        )

        return {
            "title": role_title,
            "score": 9,
            "evidence": [
                "role-prefixed-project-title"
            ],
        }


    # -----------------------------------------------------
    # 4. Candidate thuong
    # -----------------------------------------------------

    without_date = _v41_strip_date_prefix(
        original
    )

    date_was_removed = (
        without_date
        != original
    )

    raw = _v4_strip_number_prefix(
        without_date
    )

    if not raw:
        return None

    if _v41_strong_nonproject_heading(
        raw
    ):
        return None

    if _v4_is_project_heading(
        raw
    ):
        return None

    if _v41_project_trigger(
        raw
    ):
        # Trigger la context, khong phai title.
        return None

    if _v4_is_bad_candidate(
        raw
    ):
        return None


    score = 0
    evidence = []


    # -----------------------------------------------------
    # Date + title tren cung mot dong
    # -----------------------------------------------------

    if date_was_removed:

        score += 3

        evidence.append(
            "leading-date"
        )


    # -----------------------------------------------------
    # Context project truoc do
    # -----------------------------------------------------

    context = _v41_context_before(
        lines,
        index
    )

    if context == "project-heading":

        score += 3

        evidence.append(
            "inside-project-section"
        )

    elif context == "project-trigger":

        score += 3

        evidence.append(
            "after-project-research-trigger"
        )


    # -----------------------------------------------------
    # Shape cua ten project
    # -----------------------------------------------------

    shape_score = (
        _v41_project_shape_score(
            raw
        )
    )

    if shape_score:

        score += shape_score

        evidence.append(
            "project-title-shape"
        )


    # -----------------------------------------------------
    # Role / Mo ta ngay sau title
    # -----------------------------------------------------

    following_score = (
        _v41_following_title_support(
            lines,
            index
        )
    )

    if following_score:

        score += following_score

        evidence.append(
            "following-role-or-metadata"
        )


    # -----------------------------------------------------
    # Bullet trong project section
    # -----------------------------------------------------

    if (
        context
        and _v41_is_bullet_line(
            original
        )
        and shape_score
    ):

        score += 1

        evidence.append(
            "project-section-bullet"
        )


    # -----------------------------------------------------
    # Title shape
    # -----------------------------------------------------

    words = _v4_word_count(
        raw
    )

    if 3 <= words <= 18:

        score += 1

        evidence.append(
            "reasonable-title-length"
        )

    if _v4_upper_ratio(
        raw
    ) >= 0.70:

        score += 1

        evidence.append(
            "uppercase-title-shape"
        )


    # -----------------------------------------------------
    # Description penalties
    # -----------------------------------------------------

    n = normalize_text(
        raw
    )

    description_starts = (
        "su dung ",
        "tich hop ",
        "lap trinh ",
        "gui du lieu ",
        "thiet lap ",
        "dam bao ",
        "tham gia ",
        "ho tro ",
        "truc tiep ",
        "ap dung ",
    )

    if n.startswith(
        description_starts
    ):

        score -= 3

        evidence.append(
            "description-start-penalty"
        )


    if (
        words > 24
        or len(raw) > 190
    ):

        score -= 2

        evidence.append(
            "long-description-penalty"
        )


    if score < 1:
        return None


    title = _v41_join_wrapped_title(
        lines,
        index,
        raw
    )

    if not title:
        return None


    return {
        "title": title,
        "score": score,
        "evidence": evidence,
    }

# =========================================================
# V4_2_RECORD_AWARENESS
# =========================================================
#
# Muc tieu:
# - Ghe?p title nhieu dong sau date.
# - Nhan role + title.
# - Khong coi bullet mo ta la project moi.
# - Khong dung ten CV / ten project co dinh.
# =========================================================


def _v42_profile_or_organization_line(
    value
):
    raw = clean_display_text(
        value
    )

    n = normalize_text(
        raw
    ).strip(
        " :|-"
    )

    if not n:
        return True

    prefixes = (
        "truong dai hoc ",
        "dai hoc ",
        "university ",

        "gpa",
        "toeic",
        "ielts",

        "chuyen nganh",
        "nganh hoc",

        "cong ty ",
        "cong ty tnhh ",
        "tong cong ty ",

        "ngay sinh",
        "dia chi",
        "address",

        "thuc tap sinh",
        "nhan vien ",
    )

    return n.startswith(
        prefixes
    )


def _v41_role_prefixed_title(
    value
):
    """
    Nhan cac dang tong quat:

        Truong nhom thiet ke He thong ...
        Thanh vien xay dung He thong ...
        Leader - Smart ...
    """

    raw = _v4_strip_number_prefix(
        _v41_strip_date_prefix(
            value
        )
    )

    if not raw:
        return ""

    pattern = (
        r"^\s*(?:"
        r"Tr??ng\s+nh?m"
        r"|Truong\s+nhom"
        r"|Nh?m\s+tr??ng"
        r"|Nhom\s+truong"
        r"|Th?nh\s+vi?n"
        r"|Thanh\s+vien"
        r"|Leader"
        r"|Team\s+Leader"
        r"|Project\s+Leader"
        r")"
        r"\s*(?:\:|\-|\u2013|\u2014)?\s*"
        r"(?:(?:"
        r"thi?t\s+k?"
        r"|thiet\s+ke"
        r"|x?y\s+d?ng"
        r"|xay\s+dung"
        r"|ph?t\s+tri?n"
        r"|phat\s+trien"
        r"|th?c\s+hi?n"
        r"|thuc\s+hien"
        r")\s+)?"
        r"(.+)$"
    )

    match = re.match(
        pattern,
        raw,
        flags=re.IGNORECASE
    )

    if not match:
        return ""

    candidate = clean_display_text(
        match.group(1)
    )

    if not candidate:
        return ""

    return candidate


def _v42_alignment_for_wrapped_title(
    first,
    second,
    allow_date_indent=False
):
    if (
        first.get("page")
        != second.get("page")
    ):
        return False

    top1 = float(
        first.get(
            "top",
            0
        )
        or 0
    )

    top2 = float(
        second.get(
            "top",
            0
        )
        or 0
    )

    gap = top2 - top1

    if not (
        0 < gap <= 30
    ):
        return False

    x1 = float(
        first.get(
            "x0",
            0
        )
        or 0
    )

    x2 = float(
        second.get(
            "x0",
            0
        )
        or 0
    )

    if abs(
        x2 - x1
    ) <= 20:
        return True

    # Vi du:
    #
    # 09/2025 - 10/2025 TITLE DONG 1
    #                   TITLE DONG 2
    #
    # Dong 2 thut vao vi dong 1 co date o phia truoc.
    if allow_date_indent:

        shift = x2 - x1

        if (
            0
            < shift
            <= 165
        ):
            return True

    return False


def _v41_join_wrapped_title(
    lines,
    index,
    title
):
    result = [
        clean_display_text(
            title
        )
    ]

    current = lines[
        index
    ]

    original = clean_display_text(
        current.get(
            "text",
            ""
        )
    )

    date_removed = (
        _v41_strip_date_prefix(
            original
        )
        != original
    )

    for step in (
        1,
        2,
    ):

        j = index + step

        if j >= len(
            lines
        ):
            break

        nxt = lines[j]

        raw = clean_display_text(
            nxt.get(
                "text",
                ""
            )
        )

        if not raw:
            break

        if _v41_strong_nonproject_heading(
            raw
        ):
            break

        if _v4_is_project_heading(
            raw
        ):
            break

        if _v26_is_date_only_line(
            raw
        ):
            break

        if _v26_content_label(
            raw
        ):
            break

        if _v26_is_probable_role_line(
            raw
        ):
            break

        if _v41_is_bullet_line(
            raw
        ):
            break

        if not _v42_alignment_for_wrapped_title(
            current,
            nxt,
            allow_date_indent=(
                date_removed
                and step == 1
            )
        ):
            break

        current_upper = (
            _v4_upper_ratio(
                result[-1]
            )
        )

        next_upper = (
            _v4_upper_ratio(
                raw
            )
        )

        continuation = (
            _v26_starts_lowercase(
                raw
            )
            or (
                current_upper >= 0.60
                and next_upper >= 0.60
            )
        )

        if not continuation:
            break

        result.append(
            raw
        )

        current = nxt

        date_removed = False

    return _v26_clean_project_title(
        " ".join(
            result
        )
    )


def _v42_parent_project_before(
    lines,
    index,
    max_back=8
):
    """
    Kiem tra candidate co nam ben trong mot project
    da bat dau truoc do hay khong.

    Dung de phan biet:

        Project title
        Role
        - bullet mo ta
        - bullet mo ta

    voi:

        BAI TAP LON
        - Project A
        - Project B
        - Project C
    """

    lower = max(
        0,
        index - max_back
    )

    for j in range(
        index - 1,
        lower - 1,
        -1
    ):

        raw = clean_display_text(
            lines[j].get(
                "text",
                ""
            )
        )

        if not raw:
            continue

        if _v4_is_project_heading(
            raw
        ):
            return False

        if _v41_strong_nonproject_heading(
            raw
        ):
            return False

        if _v41_project_trigger(
            raw
        ):
            # Day la moc bat dau record/section moi.
            return False

        if _v26_is_probable_role_line(
            raw
        ):
            return True

        if _v4_explicit_project_title(
            raw
        ):
            return True

        if _v41_inline_metadata_title(
            raw
        ):
            return True

        if _v41_role_prefixed_title(
            raw
        ):
            return True

        # Bullet truoc do trong danh sach BAI TAP LON
        # khong duoc coi la parent project.
        if _v41_is_bullet_line(
            raw
        ):
            continue

        stripped = _v4_strip_number_prefix(
            _v41_strip_date_prefix(
                raw
            )
        )

        if (
            stripped
            and _v41_project_shape_score(
                stripped
            ) > 0
        ):
            return True

    return False


def _v42_description_like_start(
    value
):
    n = normalize_text(
        value
    )

    prefixes = (
        "su dung ",
        "tich hop ",
        "lap trinh ",
        "gui du lieu ",
        "thiet lap ",
        "cau hinh ",
        "dam bao ",
        "ap dung ",
        "ho tro ",
        "tham gia ",
        "truc tiep ",
        "phat trien giao dien ",
    )

    return n.startswith(
        prefixes
    )


def _v4_candidate_score(
    lines,
    index
):
    """
    V4.2 scorer.
    """

    line = lines[
        index
    ]

    original = clean_display_text(
        line.get(
            "text",
            ""
        )
    )

    if not original:
        return None


    # =====================================================
    # 1. Explicit title
    # =====================================================

    explicit = _v4_explicit_project_title(
        original
    )

    if explicit:

        return {
            "title": explicit,
            "score": 10,
            "evidence": [
                "explicit-project-prefix"
            ],
        }


    # =====================================================
    # 2. Metadata | Title
    # =====================================================

    inline = _v41_inline_metadata_title(
        original
    )

    if inline:

        return {
            "title": inline,
            "score": 10,
            "evidence": [
                "project-metadata-inline-title"
            ],
        }


    # =====================================================
    # 3. Role + Title
    # =====================================================

    role_title = _v41_role_prefixed_title(
        original
    )

    if (
        role_title
        and _v41_project_shape_score(
            role_title
        ) > 0
    ):

        joined = _v41_join_wrapped_title(
            lines,
            index,
            role_title
        )

        return {
            "title": joined,
            "score": 10,
            "evidence": [
                "role-prefixed-project-title"
            ],
        }


    # =====================================================
    # 4. Normal candidate
    # =====================================================

    without_date = _v41_strip_date_prefix(
        original
    )

    date_was_removed = (
        without_date
        != original
    )

    raw = _v4_strip_number_prefix(
        without_date
    )

    if not raw:
        return None


    if _v41_strong_nonproject_heading(
        raw
    ):
        return None


    if _v42_profile_or_organization_line(
        raw
    ):
        return None


    if _v4_is_project_heading(
        raw
    ):
        return None


    if _v41_project_trigger(
        raw
    ):
        return None


    if _v4_is_bad_candidate(
        raw
    ):
        return None


    context = _v41_context_before(
        lines,
        index
    )

    shape_score = (
        _v41_project_shape_score(
            raw
        )
    )

    following_score = (
        _v41_following_title_support(
            lines,
            index
        )
    )

    bullet = _v41_is_bullet_line(
        original
    )

    inside_parent_project = (
        _v42_parent_project_before(
            lines,
            index
        )
    )


    # =====================================================
    # Strong evidence gate
    # =====================================================
    #
    # Chi "gan project heading" KHONG du de bien mot dong
    # thanh ten du an.
    # =====================================================

    strong_evidence = (
        date_was_removed
        or shape_score > 0
        or following_score > 0
    )

    if not strong_evidence:
        return None


    score = 0
    evidence = []


    if date_was_removed:

        score += 3

        evidence.append(
            "leading-date"
        )


    if context == "project-heading":

        score += 3

        evidence.append(
            "inside-project-section"
        )

    elif context == "project-trigger":

        score += 3

        evidence.append(
            "after-project-trigger"
        )


    if shape_score:

        score += shape_score

        evidence.append(
            "project-title-shape"
        )


    if following_score:

        score += following_score

        evidence.append(
            "following-role-or-metadata"
        )


    words = _v4_word_count(
        raw
    )

    if 3 <= words <= 18:

        score += 1

        evidence.append(
            "reasonable-title-length"
        )


    if _v4_upper_ratio(
        raw
    ) >= 0.70:

        score += 1

        evidence.append(
            "uppercase-title-shape"
        )


    # =====================================================
    # Bullet title trong section BAI TAP LON
    # =====================================================

    if (
        bullet
        and context == "project-heading"
        and shape_score > 0
        and not inside_parent_project
    ):

        score += 1

        evidence.append(
            "top-level-project-bullet"
        )


    # =====================================================
    # Nested bullet = mo ta cua project dang mo
    # =====================================================

    if (
        bullet
        and inside_parent_project
    ):

        score -= 6

        evidence.append(
            "nested-description-bullet-penalty"
        )


    # =====================================================
    # Non-bullet action line trong project dang mo
    # =====================================================
    #
    # Vi du:
    #
    #   He thong ABC
    #   Xay dung he thong thu thap...
    #
    # Dong 2 la description, khong phai project moi.
    # =====================================================

    if (
        inside_parent_project
        and not bullet
        and not date_was_removed
        and following_score == 0
        and shape_score > 0
    ):

        score -= 4

        evidence.append(
            "inside-existing-project-penalty"
        )


    if _v42_description_like_start(
        raw
    ):

        score -= 3

        evidence.append(
            "description-start-penalty"
        )


    if (
        words > 24
        or len(raw) > 190
    ):

        score -= 2

        evidence.append(
            "long-description-penalty"
        )


    if score < 1:
        return None


    title = _v41_join_wrapped_title(
        lines,
        index,
        raw
    )

    if not title:
        return None


    return {
        "title": title,
        "score": score,
        "evidence": evidence,
    }

# =========================================================
# V4_3_PROJECT_BOUNDARY
# =========================================================
#
# Muc tieu:
# - Nhan project moi sau block mo ta.
# - Nhan project moi sau date.
# - Giu record project qua nhieu bullet / qua trang.
# - Nhan role + project title on dinh hon.
# - Loc ten truong / to chuc.
#
# KHONG hard-code ten CV hay ten project.
# =========================================================


def _v43_has_role_prefix(
    value
):
    raw = _v4_strip_number_prefix(
        _v41_strip_date_prefix(
            value
        )
    )

    n = normalize_text(
        raw
    ).strip()

    roles = (
        "truong nhom",
        "nhom truong",
        "thanh vien",
        "leader",
        "team leader",
        "project leader",
    )

    return any(
        n == role
        or n.startswith(
            role + " "
        )
        for role in roles
    )


def _v42_profile_or_organization_line(
    value
):
    raw = _v4_strip_number_prefix(
        _v41_strip_date_prefix(
            value
        )
    )

    n = normalize_text(
        raw
    ).strip(
        " :|-"
    )

    if not n:
        return True

    # Loai so thu tu / lan thu dung truoc ten to chuc.
    #
    # Vi du tong quat:
    #   39 TRUONG DAI HOC ...
    n = re.sub(
        r"^\d{1,3}\s+",
        "",
        n
    )

    prefixes = (
        "truong dai hoc ",
        "dai hoc ",
        "university ",

        "hoc vien ",
        "college ",

        "gpa",
        "toeic",
        "ielts",

        "chuyen nganh",
        "nganh hoc",

        "cong ty ",
        "cong ty tnhh ",
        "tong cong ty ",
        "tap doan ",

        "ngay sinh",
        "dia chi",
        "address",

        "thuc tap sinh",
        "nhan vien ",
    )

    return n.startswith(
        prefixes
    )


def _v41_role_prefixed_title(
    value
):
    """
    Tach role khoi title bang normalized text,
    khong phu thuoc dau tieng Viet.

    Vi du tong quat:

        Truong nhom thiet ke He thong ABC
        Thanh vien xay dung Smart System
    """

    raw = _v4_strip_number_prefix(
        _v41_strip_date_prefix(
            value
        )
    )

    raw = raw.strip(
        " \t:|-??"
    )

    if not raw:
        return ""

    n = normalize_text(
        raw
    ).strip()

    role_defs = (
        (
            "project leader",
            2
        ),
        (
            "team leader",
            2
        ),
        (
            "truong nhom",
            2
        ),
        (
            "nhom truong",
            2
        ),
        (
            "thanh vien",
            2
        ),
        (
            "leader",
            1
        ),
    )

    role_word_count = 0

    for role, word_count in role_defs:

        if (
            n == role
            or n.startswith(
                role + " "
            )
        ):
            role_word_count = word_count
            break

    if role_word_count == 0:
        return ""

    tokens = raw.split()

    if len(tokens) <= role_word_count:
        return ""

    rest = " ".join(
        tokens[
            role_word_count:
        ]
    ).strip(
        " \t:|-??"
    )

    rest_n = normalize_text(
        rest
    )

    action_defs = (
        (
            "thiet ke",
            2
        ),
        (
            "xay dung",
            2
        ),
        (
            "phat trien",
            2
        ),
        (
            "thuc hien",
            2
        ),
        (
            "nghien cuu",
            2
        ),
        (
            "design",
            1
        ),
        (
            "develop",
            1
        ),
        (
            "build",
            1
        ),
    )

    for action, word_count in action_defs:

        if rest_n.startswith(
            action + " "
        ):

            action_tokens = rest.split()

            rest = " ".join(
                action_tokens[
                    word_count:
                ]
            ).strip()

            break

    return clean_display_text(
        rest
    )


def _v43_previous_date_boundary(
    lines,
    index,
    max_back=4
):
    """
    Neu ngay thang nam ngay truoc title thi day
    la dau hieu manh cua mot project record moi.
    """

    lower = max(
        0,
        index - max_back
    )

    for j in range(
        index - 1,
        lower - 1,
        -1
    ):

        raw = clean_display_text(
            lines[j].get(
                "text",
                ""
            )
        )

        if not raw:
            continue

        if _v26_is_symbol_only_line(
            raw
        ):
            continue

        if _v26_is_date_only_line(
            raw
        ):
            return True

        # Gap qua mot dong noi dung khac thi dung.
        break

    return False


def _v43_after_description_block(
    lines,
    index,
    max_back=6
):
    """
    Phat hien dang:

        PROJECT A
        role
        - description
        - description

        PROJECT B

    PROJECT B la record moi.

    Dua vao indentation/layout thay vi ten project.
    """

    current = lines[
        index
    ]

    current_raw = clean_display_text(
        current.get(
            "text",
            ""
        )
    )

    if not current_raw:
        return False

    if _v41_is_bullet_line(
        current_raw
    ):
        return False

    current_x = float(
        current.get(
            "x0",
            0
        )
        or 0
    )

    lower = max(
        0,
        index - max_back
    )

    saw_description = False

    for j in range(
        index - 1,
        lower - 1,
        -1
    ):

        prev = lines[j]

        raw = clean_display_text(
            prev.get(
                "text",
                ""
            )
        )

        if not raw:
            continue

        if _v4_is_project_heading(
            raw
        ):
            break

        if _v26_is_date_only_line(
            raw
        ):
            break

        if _v41_project_trigger(
            raw
        ):
            break

        prev_x = float(
            prev.get(
                "x0",
                0
            )
            or 0
        )

        if _v41_is_bullet_line(
            raw
        ):

            if prev_x >= (
                current_x + 4
            ):
                saw_description = True

            continue

        # Continuation cua bullet thuong thut vao hon title.
        if prev_x >= (
            current_x + 8
        ):
            saw_description = True
            continue

        if saw_description:
            break

    return saw_description


def _v41_join_wrapped_title(
    lines,
    index,
    title
):
    """
    V4.3:
    ho tro wrap sau date va sau role.
    """

    result = [
        clean_display_text(
            title
        )
    ]

    current = lines[
        index
    ]

    original = clean_display_text(
        current.get(
            "text",
            ""
        )
    )

    date_source = (
        _v41_strip_date_prefix(
            original
        )
        != original
    )

    role_source = (
        _v43_has_role_prefix(
            original
        )
    )

    for step in (
        1,
        2,
    ):

        j = index + step

        if j >= len(
            lines
        ):
            break

        nxt = lines[j]

        raw = clean_display_text(
            nxt.get(
                "text",
                ""
            )
        )

        if not raw:
            break

        if _v41_strong_nonproject_heading(
            raw
        ):
            break

        if _v4_is_project_heading(
            raw
        ):
            break

        if _v26_is_date_only_line(
            raw
        ):
            break

        if _v26_content_label(
            raw
        ):
            break

        if _v26_is_probable_role_line(
            raw
        ):
            break

        if _v41_is_bullet_line(
            raw
        ):
            break

        same_alignment = (
            _v42_alignment_for_wrapped_title(
                current,
                nxt,
                allow_date_indent=(
                    date_source
                    and step == 1
                )
            )
        )

        # Role title trong CV 2 cot co the wrap
        # voi x0 thay doi nhieu hon binh thuong.
        if (
            not same_alignment
            and role_source
            and step == 1
            and current.get("page")
            == nxt.get("page")
        ):

            top1 = float(
                current.get(
                    "top",
                    0
                )
                or 0
            )

            top2 = float(
                nxt.get(
                    "top",
                    0
                )
                or 0
            )

            x1 = float(
                current.get(
                    "x0",
                    0
                )
                or 0
            )

            x2 = float(
                nxt.get(
                    "x0",
                    0
                )
                or 0
            )

            same_alignment = (
                0 < (
                    top2 - top1
                ) <= 30
                and abs(
                    x2 - x1
                ) <= 165
            )

        if not same_alignment:
            break

        current_upper = (
            _v4_upper_ratio(
                result[-1]
            )
        )

        next_upper = (
            _v4_upper_ratio(
                raw
            )
        )

        continuation = (
            _v26_starts_lowercase(
                raw
            )
            or (
                current_upper >= 0.60
                and next_upper >= 0.60
            )
        )

        if not continuation:
            break

        result.append(
            raw
        )

        current = nxt

        date_source = False
        role_source = False

    return _v26_clean_project_title(
        " ".join(
            result
        )
    )


def _v42_parent_project_before(
    lines,
    index,
    max_back=40
):
    """
    V4.3 project-record state.

    - Date moi => record moi.
    - Sau description block => record moi.
    - Neu da co explicit/metadata project truoc do,
      cac bullet sau thuoc project do ke ca qua trang.
    """

    current = lines[
        index
    ]

    current_raw = clean_display_text(
        current.get(
            "text",
            ""
        )
    )

    stripped_current = (
        _v4_strip_number_prefix(
            _v41_strip_date_prefix(
                current_raw
            )
        )
    )

    current_shape = (
        _v41_project_shape_score(
            stripped_current
        )
    )

    current_is_bullet = (
        _v41_is_bullet_line(
            current_raw
        )
    )


    # -----------------------------------------------------
    # Moc ngay truoc title => project moi.
    # -----------------------------------------------------

    if _v43_previous_date_boundary(
        lines,
        index
    ):
        return False


    # -----------------------------------------------------
    # Project title moi sau block mo ta.
    # -----------------------------------------------------

    if (
        not current_is_bullet
        and current_shape > 0
        and _v43_after_description_block(
            lines,
            index
        )
    ):
        return False


    lower = max(
        0,
        index - max_back
    )

    for j in range(
        index - 1,
        lower - 1,
        -1
    ):

        raw = clean_display_text(
            lines[j].get(
                "text",
                ""
            )
        )

        if not raw:
            continue


        if _v4_is_project_heading(
            raw
        ):
            return False


        if _v41_strong_nonproject_heading(
            raw
        ):
            return False


        if _v26_is_date_only_line(
            raw
        ):
            return False


        if _v41_project_trigger(
            raw
        ):
            return False


        # Top-level bullet list nhu:
        #
        # BAI TAP LON
        # - Project A
        # - Project B
        #
        # Khong coi bullet truoc la parent project.
        if _v41_is_bullet_line(
            raw
        ):
            continue


        if _v4_explicit_project_title(
            raw
        ):
            return True


        if _v41_inline_metadata_title(
            raw
        ):
            return True


        role_title = (
            _v41_role_prefixed_title(
                raw
            )
        )

        if (
            role_title
            and _v41_project_shape_score(
                role_title
            ) > 0
        ):
            return True


        stripped = (
            _v4_strip_number_prefix(
                _v41_strip_date_prefix(
                    raw
                )
            )
        )

        if (
            stripped
            and _v41_project_shape_score(
                stripped
            ) > 0
        ):
            return True


    return False

# =========================================================
# V4_4_SAME_COLUMN_WRAP
# =========================================================
#
# Xu ly CV 2 cot:
#
# Cot trai                       Cot phai
# -------------------------      ----------------------------
# Ky nang                        Truong nhom ... su dung 1
# bullet khac                    camera
#
# Khi tim continuation cua title, co the bo qua line thuoc
# cot khac va tim line tiep theo cung cot.
#
# KHONG hard-code CV / project.
# =========================================================


def _v44_next_same_column_line(
    lines,
    index,
    current_line,
    max_scan=5,
    max_vertical_gap=32
):
    current_page = current_line.get(
        "page"
    )

    current_top = float(
        current_line.get(
            "top",
            0
        )
        or 0
    )

    current_x0 = float(
        current_line.get(
            "x0",
            0
        )
        or 0
    )

    current_x1 = float(
        current_line.get(
            "x1",
            current_x0
        )
        or current_x0
    )

    upper = min(
        len(lines),
        index + 1 + max_scan
    )

    for j in range(
        index + 1,
        upper
    ):

        candidate = lines[j]

        if (
            candidate.get("page")
            != current_page
        ):
            break

        raw = clean_display_text(
            candidate.get(
                "text",
                ""
            )
        )

        if not raw:
            continue

        top = float(
            candidate.get(
                "top",
                0
            )
            or 0
        )

        vertical_gap = (
            top - current_top
        )

        if vertical_gap < -2:
            continue

        if vertical_gap > max_vertical_gap:
            break

        x0 = float(
            candidate.get(
                "x0",
                0
            )
            or 0
        )

        x1 = float(
            candidate.get(
                "x1",
                x0
            )
            or x0
        )

        # -------------------------------------------------
        # Line nam hoan toan o cot khac.
        #
        # Vi du cot trai ket thuc x=150,
        # cot phai bat dau x=280.
        #
        # Bo qua, KHONG dung search.
        # -------------------------------------------------

        completely_left = (
            x1
            < current_x0 - 20
        )

        completely_right = (
            x0
            > current_x1 + 80
        )

        if (
            completely_left
            or completely_right
        ):
            continue


        # -------------------------------------------------
        # Cung cot neu x0 gan nhau.
        # -------------------------------------------------

        if abs(
            x0 - current_x0
        ) <= 35:

            return (
                j,
                candidate
            )


        # -------------------------------------------------
        # Cho phep continuation thut vao nhe.
        # -------------------------------------------------

        if (
            current_x0 - 10
            <= x0
            <= current_x0 + 165
        ):

            return (
                j,
                candidate
            )

    return (
        None,
        None
    )


def _v41_join_wrapped_title(
    lines,
    index,
    title
):
    """
    V4.4:
    Tim continuation theo CUNG COT,
    khong chi theo thu tu line trong PDF.
    """

    result = [
        clean_display_text(
            title
        )
    ]

    current_index = index

    current = lines[
        index
    ]

    original = clean_display_text(
        current.get(
            "text",
            ""
        )
    )

    date_source = (
        _v41_strip_date_prefix(
            original
        )
        != original
    )

    role_source = (
        _v43_has_role_prefix(
            original
        )
    )

    for _ in range(
        2
    ):

        next_index, nxt = (
            _v44_next_same_column_line(
                lines,
                current_index,
                current,
                max_scan=6,
                max_vertical_gap=32
            )
        )

        if nxt is None:
            break

        raw = clean_display_text(
            nxt.get(
                "text",
                ""
            )
        )

        if not raw:
            break


        # -------------------------------------------------
        # Cac boundary that su o cung cot.
        # -------------------------------------------------

        if _v41_strong_nonproject_heading(
            raw
        ):
            break

        if _v4_is_project_heading(
            raw
        ):
            break

        if _v26_is_date_only_line(
            raw
        ):
            break

        if _v26_content_label(
            raw
        ):
            break

        if _v26_is_probable_role_line(
            raw
        ):
            break

        if _v41_is_bullet_line(
            raw
        ):
            break


        # -------------------------------------------------
        # Xet continuation.
        # -------------------------------------------------

        current_upper = (
            _v4_upper_ratio(
                result[-1]
            )
        )

        next_upper = (
            _v4_upper_ratio(
                raw
            )
        )

        starts_lower = (
            _v26_starts_lowercase(
                raw
            )
        )

        continuation = (
            starts_lower
            or (
                current_upper >= 0.60
                and next_upper >= 0.60
            )
        )


        # -------------------------------------------------
        # Sau role/date, continuation 1-2 tu cung cot
        # van co the la phan con lai cua title:
        #
        # "... su dung 1"
        # "camera"
        # -------------------------------------------------

        if (
            not continuation
            and (
                date_source
                or role_source
            )
            and _v4_word_count(
                raw
            ) <= 6
        ):

            continuation = True


        if not continuation:
            break


        result.append(
            raw
        )

        current = nxt
        current_index = next_index

        date_source = False
        role_source = False


    return _v26_clean_project_title(
        " ".join(
            result
        )
    )

# =========================================================
# V4_5_PRECISION_FILTER
# =========================================================
#
# Nguyen tac:
#
# 1. V3 title tot -> giu.
# 2. V3 title bi cat -> cho Global nang cap ban day du.
# 3. Neu V3 da tot:
#       Global chi duoc bo sung khi evidence RAT MANH.
# 4. Neu V3 rong / title V3 bi loai:
#       Global tro thanh fallback.
# 5. Loai:
#       - heading
#       - role
#       - skill
#       - tech stack
#       - description
#       - ket qua project
#       - continuation fragment
#
# KHONG su dung ten file CV.
# KHONG su dung ten project co dinh.
# =========================================================


def _v45_first_alpha_lower(
    value
):
    for ch in clean_display_text(
        value
    ):

        if ch.isalpha():

            return (
                ch == ch.lower()
                and ch != ch.upper()
            )

    return False


def _v45_project_anchor(
    value
):
    n = normalize_text(
        value
    ).strip()

    if not n:
        return False

    noun_starts = (
        "he thong ",
        "robot ",
        "smart ",
        "system ",
        "machine ",
        "website ",
        "web app ",
        "mobile app ",
        "mo hinh ",
        "mach ",
        "anten ",
        "bo chuyen doi ",
        "may ",
        "thiet bi ",
        "mang ",
        "dong ho ",
        "loa ",
        "cua ",
        "quan ly ",
        "quan li ",
        "stm32 embedded framework",
    )

    action_starts = (
        "thiet ke ",
        "xay dung ",
        "nghien cuu ",
        "phat trien ",
        "mo phong ",
        "che tao ",
        "trien khai ",
        "lam may ",
        "ung dung ",
    )

    if n.startswith(
        noun_starts
        + action_starts
    ):
        return True

    internal_anchors = (
        " he thong ",
        " robot ",
        " mach ",
        " anten ",
    )

    return any(
        anchor in n
        for anchor in internal_anchors
    )


def _v45_generic_non_title(
    value
):
    raw = clean_display_text(
        value
    )

    if not raw:
        return True

    n = normalize_text(
        raw
    ).strip(
        " \t\r\n.,:;|-"
    )

    words = _v4_word_count(
        raw
    )

    if words < 2:
        return True


    # -----------------------------------------------------
    # Cac helper da co
    # -----------------------------------------------------

    if _v26_is_date_only_line(
        raw
    ):
        return True

    if _v26_is_probable_role_line(
        raw
    ):
        return True

    if _v26_content_label(
        raw
    ):
        return True

    if _v41_strong_nonproject_heading(
        raw
    ):
        return True

    if _v4_is_project_heading(
        raw
    ):
        return True


    # -----------------------------------------------------
    # So thu tu / text hong
    # -----------------------------------------------------

    if re.match(
        r"^(?:t\s*\d+|\d+)\b",
        n
    ):
        return True


    # -----------------------------------------------------
    # Label tong quat, khong phai title project
    # -----------------------------------------------------

    generic_starts = (
        "linh vuc ",
        "thanh vien ",
        "vai tro ",
        "ky nang ",
        "cong nghe ",
        "hoc van ",
        "chuyen nganh ",
    )

    if n.startswith(
        generic_starts
    ):
        return True


    # -----------------------------------------------------
    # "Do an Vien thong", "Do an Dien tu"...
    # la label neu qua ngan va khong co doi tuong project.
    # -----------------------------------------------------

    if (
        n.startswith(
            (
                "do an ",
                "du an ",
            )
        )
        and words <= 5
        and not _v45_project_anchor(
            raw
        )
    ):
        return True


    if n.startswith(
        "bai tap lon"
    ):
        return True


    # -----------------------------------------------------
    # Field / course ngan
    # -----------------------------------------------------

    if (
        n.startswith(
            "dien tu "
        )
        and words <= 6
    ):
        return True


    if (
        n.startswith(
            "thiet ke phan cung va lap trinh"
        )
        and words <= 9
    ):
        return True


    # -----------------------------------------------------
    # Tech category
    # -----------------------------------------------------

    if n.startswith(
        "he thong nhung:"
    ):
        return True


    # -----------------------------------------------------
    # Tech stack ngan:
    #
    # Arduino, ESP32, MQTT, HTTP
    # -----------------------------------------------------

    if (
        raw.count(",") >= 2
        and words <= 10
        and not _v45_project_anchor(
            raw
        )
    ):
        return True


    # -----------------------------------------------------
    # Continuation fragment.
    #
    # Cho phep cac title bi lowercase do PDF:
    #   he thong ...
    #   ung dung ...
    # -----------------------------------------------------

    if _v45_first_alpha_lower(
        raw
    ):

        allowed_lower = (
            "he thong ",
            "ung dung ",
            "mo phong ",
            "smart ",
            "robot ",
            "quan ly ",
            "quan li ",
        )

        if not n.startswith(
            allowed_lower
        ):
            return True


    return False


def _v45_description_or_result(
    value
):
    n = normalize_text(
        value
    ).strip()

    if not n:
        return True

    description_starts = (
        "su dung ",
        "tich hop ",
        "lap trinh ",

        "phat trien driver ",
        "xay dung linker ",
        "debug firmware ",

        "xu ly anh ",

        "lam viec nhom",
        "tu duy ",
        "can than ",

        "qua wi-fi",
        "arduino,",
        "iot,",
        "max30102,",
        "hivemq ",
    )

    if n.startswith(
        description_starts
    ):
        return True


    result_patterns = (
        "hoat dong on dinh",
        "phan loai duoc",
        "ket qua dat duoc",
        "chinh xac 100%",
    )

    if any(
        item in n
        for item in result_patterns
    ):
        return True


    return False


def _v45_trim_title(
    value
):
    raw = _v26_clean_project_title(
        value
    )

    if not raw:
        return ""


    # -----------------------------------------------------
    # Project title + ". Xay dung ..."
    #
    # Chi lay phan truoc dau cham neu phan sau
    # co hinh dang mo ta moi.
    # -----------------------------------------------------

    match = re.search(
        r"\.(?=\s*(?:"
        r"X?y d?ng"
        r"|S? d?ng"
        r"|Ph?t tri?n"
        r"|L?p tr?nh"
        r"|Nghi?n c?u"
        r"|Thi?t k?"
        r")\b)",
        raw,
        flags=re.IGNORECASE
    )

    if match:

        prefix = raw[
            :match.start()
        ].strip()

        if (
            _v4_word_count(
                prefix
            ) >= 4
            and _v45_project_anchor(
                prefix
            )
        ):

            raw = prefix


    # -----------------------------------------------------
    # VIET HOA TITLE + "Su dung ..."
    #
    # Vi du layout bi merge:
    #
    # HE THONG ABC Su dung ESP32 de...
    # -----------------------------------------------------

    match = re.search(
        r"\s+(?:S? d?ng|S? dung|Using)\s+",
        raw,
        flags=re.IGNORECASE
    )

    if match:

        prefix = raw[
            :match.start()
        ].strip(
            " \t,.;|"
        )

        if (
            _v4_word_count(
                prefix
            ) >= 4
            and _v4_upper_ratio(
                prefix
            ) >= 0.60
            and _v45_project_anchor(
                prefix
            )
        ):

            raw = prefix


    raw = raw.strip(
        " \t\r\n,;|"
    )


    # -----------------------------------------------------
    # Chuan hoa chu cai dau cho title bi lowercase do
    # role prefix bi cat.
    # -----------------------------------------------------

    n = normalize_text(
        raw
    )

    capitalization_starts = (
        "he thong ",
        "ung dung ",
        "mo phong ",
        "quan ly ",
        "quan li ",
    )

    if (
        _v45_first_alpha_lower(
            raw
        )
        and n.startswith(
            capitalization_starts
        )
    ):

        chars = list(
            raw
        )

        for i, ch in enumerate(
            chars
        ):

            if ch.isalpha():

                chars[i] = ch.upper()

                break

        raw = "".join(
            chars
        )


    return raw.strip()


def _v45_quality_title(
    value
):
    title = _v45_trim_title(
        value
    )

    if not title:
        return False

    if _v45_generic_non_title(
        title
    ):
        return False

    if _v45_description_or_result(
        title
    ):
        return False

    return True


def _v45_key(
    value
):
    key = normalize_text(
        value
    )

    key = re.sub(
        r"\W+",
        " ",
        key
    ).strip()

    return key


def _v45_prefix_relation(
    first,
    second
):
    a = _v45_key(
        first
    )

    b = _v45_key(
        second
    )

    if not a or not b:
        return False

    if not (
        a.startswith(b)
        or b.startswith(a)
    ):
        return False

    short_len = min(
        len(a),
        len(b)
    )

    long_len = max(
        len(a),
        len(b)
    )

    if long_len == 0:
        return False

    # Tranh gop hai project chi vo tinh co prefix ngan.
    return (
        short_len
        / long_len
        >= 0.65
    )


def _v45_global_strong(
    candidate,
    global_min_score=6
):
    title = _v45_trim_title(
        candidate.get(
            "title",
            ""
        )
    )

    if not _v45_quality_title(
        title
    ):
        return False

    evidence = set(
        candidate.get(
            "evidence",
            []
        )
    )

    score = int(
        candidate.get(
            "score",
            0
        )
        or 0
    )


    # Evidence truc tiep rat manh.
    if evidence.intersection(
        {
            "explicit-project-prefix",
            "project-metadata-inline-title",
            "role-prefixed-project-title",
        }
    ):
        return True


    # Candidate moi duoc them vao mot CV da co V3
    # phai co score rat cao.
    if (
        score >= max(
            9,
            global_min_score + 3
        )
        and "project-title-shape"
        in evidence
    ):
        return True


    return False


def _v45_global_fallback(
    candidate,
    global_min_score=6
):
    title = _v45_trim_title(
        candidate.get(
            "title",
            ""
        )
    )

    if not _v45_quality_title(
        title
    ):
        return False

    evidence = set(
        candidate.get(
            "evidence",
            []
        )
    )

    score = int(
        candidate.get(
            "score",
            0
        )
        or 0
    )


    if evidence.intersection(
        {
            "explicit-project-prefix",
            "project-metadata-inline-title",
            "role-prefixed-project-title",
        }
    ):
        return True


    if (
        score >= global_min_score
        and "project-title-shape"
        in evidence
    ):
        return True


    # Cho phep mot candidate score thap hon 1 diem
    # neu ngay sau no la role / metadata.
    if (
        score
        >= max(
            5,
            global_min_score - 1
        )
        and "project-title-shape"
        in evidence
        and "following-role-or-metadata"
        in evidence
    ):
        return True


    return False


def _v45_upgrade_existing(
    result,
    candidate_title,
    candidate_score
):
    """
    Neu Global la ban day du hon cua title V3 bi cat:

        "Thiet ke ... led 7"
            ->
        "Thiet ke ... led 7 doan + IC ..."

    thi thay bang ban dai hon.

    KHONG dung substring o giua cau.
    Chi dung prefix relation.
    """

    if candidate_score < 5:
        return False

    candidate = _v45_trim_title(
        candidate_title
    )

    if not _v45_quality_title(
        candidate
    ):
        return False

    candidate_key = (
        _v45_key(
            candidate
        )
    )

    for i, old in enumerate(
        result
    ):

        if not _v45_prefix_relation(
            old,
            candidate
        ):
            continue

        old_key = _v45_key(
            old
        )

        if len(
            candidate_key
        ) > len(
            old_key
        ):

            result[i] = candidate

        return True

    return False


def _v45_add_unique(
    result,
    value
):
    title = _v45_trim_title(
        value
    )

    if not _v45_quality_title(
        title
    ):
        return


    # Exact / prefix duplicate.
    for i, old in enumerate(
        result
    ):

        if _v45_key(
            old
        ) == _v45_key(
            title
        ):

            return

        if _v45_prefix_relation(
            old,
            title
        ):

            if len(
                _v45_key(
                    title
                )
            ) > len(
                _v45_key(
                    old
                )
            ):

                result[i] = title

            return


    result.append(
        title
    )


def extract_project_titles_v4(
    file_path,
    global_min_score=6
):
    """
    V4.5 FINAL MERGE.

    Day van la ban THU NGHIEM.
    CHUA noi vao DuAnHienThi production.
    """

    # =====================================================
    # A. V3
    # =====================================================

    v3_titles = extract_project_titles(
        file_path
    )

    result = []

    for title in v3_titles:

        clean = _v45_trim_title(
            title
        )

        if not _v45_quality_title(
            clean
        ):
            continue

        _v45_add_unique(
            result,
            clean
        )


    has_trusted_v3 = bool(
        result
    )


    # =====================================================
    # B. Global candidates
    # =====================================================

    candidates = (
        extract_global_project_candidates(
            file_path,
            min_score=4
        )
    )


    # =====================================================
    # C. Truoc het: Global co the nang cap title V3 bi cat.
    # =====================================================

    for candidate in candidates:

        title = candidate.get(
            "title",
            ""
        )

        score = int(
            candidate.get(
                "score",
                0
            )
            or 0
        )

        _v45_upgrade_existing(
            result,
            title,
            score
        )


    # =====================================================
    # D. Bo sung candidate moi.
    # =====================================================

    for candidate in candidates:

        title = candidate.get(
            "title",
            ""
        )

        # Candidate da trung / prefix voi result thi bo qua.
        if any(
            _v45_prefix_relation(
                old,
                title
            )
            for old in result
        ):
            continue


        if has_trusted_v3:

            accepted = (
                _v45_global_strong(
                    candidate,
                    global_min_score=global_min_score
                )
            )

        else:

            accepted = (
                _v45_global_fallback(
                    candidate,
                    global_min_score=global_min_score
                )
            )


        if not accepted:
            continue


        _v45_add_unique(
            result,
            title
        )


    # =====================================================
    # E. Final quality pass
    # =====================================================

    final = []

    for title in result:

        clean = _v45_trim_title(
            title
        )

        if not _v45_quality_title(
            clean
        ):
            continue

        _v45_add_unique(
            final,
            clean
        )


    return final

# =========================================================
# V4_6_LAYOUT_RECOVERY
# =========================================================
#
# Muc tieu:
#
# - Doc project theo layout cot cua PDF.
# - Ho tro date nam o cot rieng.
# - Ho tro project title nam truoc bullet description.
# - Ho tro danh sach project bang bullet.
# - Ho tro title bi cat nhieu dong.
# - Ho tro:
#
#       TITLE S? d?ng ESP32 ...
#
#   -> chi lay TITLE.
#
# KHONG hard-code ten CV.
# KHONG hard-code ten project.
# =========================================================


# Giu lai ban V4.5.
_extract_project_titles_v45 = (
    extract_project_titles_v4
)


def _v46_is_date_fragment(
    value
):
    n = normalize_text(
        value
    ).strip(
        " \t:|()"
    )

    if not n:
        return False

    patterns = (
        r"^t\s*\d{1,2}$",
        r"^\d{4}$",
        r"^\d{1,2}/\d{4}$",
        r"^\d{1,2}/\d{1,2}/\d{4}$",
        r"^\d{1,2}/\d{4}\s*[-??]\s*\d{1,2}/\d{4}$",
        r"^\d{4}\s*[-??]\s*(?:\d{4}|nay|hien tai)$",
        r"^t\s*\d{1,2}\s*[-??]\s*t\s*\d{1,2}$",
        r"^(?:nay|hien tai)$",
    )

    return any(
        re.match(
            pattern,
            n,
            flags=re.IGNORECASE
        )
        for pattern in patterns
    )


def _v46_project_heading(
    value
):
    raw = clean_display_text(
        value
    )

    if not raw:
        return False

    try:

        result = (
            classify_project_section_heading(
                raw
            )
        )

        if result:
            return True

    except Exception:
        pass

    n = normalize_text(
        raw
    ).strip()

    prefixes = (
        "du an",
        "projects",
        "project",
        "do an & bai tap lon",
        "do an va bai tap lon",
    )

    return n.startswith(
        prefixes
    )


def _v46_general_heading(
    value
):
    raw = clean_display_text(
        value
    )

    if not raw:
        return False

    if _v46_project_heading(
        raw
    ):
        return False

    try:

        return bool(
            classify_general_resume_heading(
                raw
            )
        )

    except Exception:
        return False


def _v46_layout_segments(
    file_path
):
    """
    Tao segment theo tung hang va khoang cach ngang.

    Muc dich:
    tach 2 cot CV truoc khi tim project.
    """

    import pdfplumber

    result = []

    with pdfplumber.open(
        file_path
    ) as pdf:

        for page_no, page in enumerate(
            pdf.pages,
            1
        ):

            words = page.extract_words(
                x_tolerance=1,
                y_tolerance=3,
                keep_blank_chars=False,
            ) or []

            words = sorted(
                words,
                key=lambda w: (
                    float(
                        w.get(
                            "top",
                            0
                        )
                    ),
                    float(
                        w.get(
                            "x0",
                            0
                        )
                    ),
                )
            )


            rows = []

            for word in words:

                placed = False

                top = float(
                    word.get(
                        "top",
                        0
                    )
                )

                for row in rows:

                    row_top = float(
                        row[0].get(
                            "top",
                            0
                        )
                    )

                    if abs(
                        top - row_top
                    ) <= 2.8:

                        row.append(
                            word
                        )

                        placed = True

                        break

                if not placed:

                    rows.append(
                        [
                            word
                        ]
                    )


            rows.sort(
                key=lambda row:
                    float(
                        row[0].get(
                            "top",
                            0
                        )
                    )
            )


            gap_threshold = max(
                20.0,
                min(
                    30.0,
                    float(
                        page.width
                    ) * 0.045
                )
            )


            for row_no, row in enumerate(
                rows
            ):

                row = sorted(
                    row,
                    key=lambda w:
                        float(
                            w.get(
                                "x0",
                                0
                            )
                        )
                )

                segments = []
                current = []

                for word in row:

                    if not current:

                        current = [
                            word
                        ]

                        continue

                    prev = current[-1]

                    gap = (
                        float(
                            word.get(
                                "x0",
                                0
                            )
                        )
                        -
                        float(
                            prev.get(
                                "x1",
                                0
                            )
                        )
                    )

                    if gap > gap_threshold:

                        segments.append(
                            current
                        )

                        current = [
                            word
                        ]

                    else:

                        current.append(
                            word
                        )


                if current:

                    segments.append(
                        current
                    )


                for segment in segments:

                    text = " ".join(
                        str(
                            w.get(
                                "text",
                                ""
                            )
                        )
                        for w in segment
                    )

                    text = clean_display_text(
                        text
                    )

                    if not text:
                        continue

                    result.append(
                        {
                            "page": page_no,
                            "row": row_no,
                            "top": float(
                                segment[0].get(
                                    "top",
                                    0
                                )
                            ),
                            "x0": float(
                                segment[0].get(
                                    "x0",
                                    0
                                )
                            ),
                            "x1": float(
                                segment[-1].get(
                                    "x1",
                                    0
                                )
                            ),
                            "text": text,
                        }
                    )


    return result


def _v46_heading_inline_title(
    value
):
    """
    Vi du:

        DU AN - BAI TAP LON: Nghien cuu, xay
    """

    raw = clean_display_text(
        value
    )

    n = normalize_text(
        raw
    )

    if not n.startswith(
        "du an"
    ):
        return ""

    match = re.search(
        r"(?:"
        r"D?\s*?n"
        r"|Du\s*an"
        r")"
        r"\s*(?:[-??]\s*)?"
        r"(?:"
        r"B?i\s*t?p\s*l?n"
        r"|Bai\s*tap\s*lon"
        r")?"
        r"\s*:\s*(.+)$",
        raw,
        flags=re.IGNORECASE
    )

    if not match:
        return ""

    title = clean_display_text(
        match.group(1)
    )

    if (
        not title
        or _v4_word_count(
            title
        ) < 2
    ):
        return ""

    return title


def _v46_split_title_description(
    value
):
    """
    Vi du:

        HE THONG ABC Su dung ESP32 ...

    -> HE THONG ABC
    """

    raw = clean_display_text(
        value
    )

    if not raw:
        return ""

    # Bo "DU AN" neu no la prefix cua ten.
    raw = re.sub(
        r"^\s*(?:D?\s*?n|Du\s*an)\s+",
        "",
        raw,
        flags=re.IGNORECASE
    ).strip()


    # Tach description bat dau bang "Su dung / Dung".
    match = re.search(
        r"\s+(?:"
        r"S?\s+d?ng"
        r"|Su\s+dung"
        r"|D?ng"
        r"|Dung"
        r"|Using"
        r")\s+",
        raw,
        flags=re.IGNORECASE
    )

    if match:

        prefix = raw[
            :match.start()
        ].strip(
            " \t,.;|"
        )

        if (
            _v4_word_count(
                prefix
            ) >= 3
            and (
                _v4_upper_ratio(
                    prefix
                ) >= 0.55
                or _v45_project_anchor(
                    prefix
                )
            )
        ):

            raw = prefix


    return _v26_clean_project_title(
        raw
    )


def _v46_same_title_column(
    first,
    second
):
    x1 = float(
        first.get(
            "x0",
            0
        )
    )

    x2 = float(
        second.get(
            "x0",
            0
        )
    )

    return abs(
        x1 - x2
    ) <= 38


def _v46_join_title_lines(
    items,
    index,
    initial_title
):
    """
    Ghe?p continuation cung cot.

    Co the bo qua fragment date o cot ben trai.
    """

    result = [
        clean_display_text(
            initial_title
        )
    ]

    base = items[
        index
    ]

    last = base

    scanned = 0

    for j in range(
        index + 1,
        min(
            len(items),
            index + 8
        )
    ):

        item = items[j]

        scanned += 1

        if scanned > 7:
            break


        # Khong nhay qua hon 1 trang.
        if (
            int(
                item.get(
                    "page",
                    0
                )
            )
            >
            int(
                base.get(
                    "page",
                    0
                )
            ) + 1
        ):
            break


        raw = clean_display_text(
            item.get(
                "text",
                ""
            )
        )

        if not raw:
            continue


        if _v46_project_heading(
            raw
        ):
            break


        if _v46_general_heading(
            raw
        ):
            break


        if _v46_is_date_fragment(
            raw
        ):
            continue


        if not _v46_same_title_column(
            base,
            item
        ):
            continue


        if _v41_is_bullet_line(
            raw
        ):
            break


        if _v26_is_probable_role_line(
            raw
        ):
            break


        vertical_ok = True

        if (
            item.get("page")
            == last.get("page")
        ):

            vertical_gap = (
                float(
                    item.get(
                        "top",
                        0
                    )
                )
                -
                float(
                    last.get(
                        "top",
                        0
                    )
                )
            )

            vertical_ok = (
                0
                <
                vertical_gap
                <= 45
            )

        if not vertical_ok:
            break


        candidate = _v46_split_title_description(
            raw
        )

        if not candidate:
            break


        n = normalize_text(
            candidate
        )


        # Description bat dau -> dung.
        if n.startswith(
            (
                "su dung ",
                "dung ",
                "lap trinh ",
                "tich hop ",
                "phat trien ",
                "cong viec",
                "ket qua",
            )
        ):
            break


        first_lower = (
            _v45_first_alpha_lower(
                candidate
            )
        )

        short_upper = (
            _v4_word_count(
                candidate
            ) <= 5
            and _v4_upper_ratio(
                candidate
            ) >= 0.60
        )

        continuation = (
            first_lower
            or short_upper
        )


        if not continuation:
            break


        result.append(
            candidate
        )

        last = item


    return _v26_clean_project_title(
        " ".join(
            result
        )
    )


def _v46_near_date_before(
    items,
    index
):
    current = items[
        index
    ]

    for j in range(
        max(
            0,
            index - 4
        ),
        index
    ):

        item = items[j]

        raw = clean_display_text(
            item.get(
                "text",
                ""
            )
        )

        if not _v46_is_date_fragment(
            raw
        ):
            continue


        same_page = (
            item.get("page")
            == current.get("page")
        )

        if not same_page:

            # Date cuoi trang -> title dau trang sau.
            if (
                int(
                    current.get(
                        "page",
                        0
                    )
                )
                ==
                int(
                    item.get(
                        "page",
                        0
                    )
                ) + 1
            ):
                return True

            continue


        top_gap = abs(
            float(
                current.get(
                    "top",
                    0
                )
            )
            -
            float(
                item.get(
                    "top",
                    0
                )
            )
        )

        if top_gap <= 45:
            return True


    return False


def _v46_date_after(
    items,
    index
):
    current = items[
        index
    ]

    for j in range(
        index + 1,
        min(
            len(items),
            index + 4
        )
    ):

        item = items[j]

        if (
            item.get("page")
            != current.get("page")
        ):
            break

        raw = clean_display_text(
            item.get(
                "text",
                ""
            )
        )

        if not raw:
            continue

        if _v46_is_date_fragment(
            raw
        ):

            if (
                abs(
                    float(
                        item.get(
                            "x0",
                            0
                        )
                    )
                    -
                    float(
                        current.get(
                            "x0",
                            0
                        )
                    )
                )
                <= 60
            ):
                return True

        break


    return False


def _v46_followed_by_bullet(
    items,
    index
):
    current = items[
        index
    ]

    for j in range(
        index + 1,
        min(
            len(items),
            index + 4
        )
    ):

        item = items[j]

        if (
            item.get("page")
            != current.get("page")
        ):
            break

        raw = clean_display_text(
            item.get(
                "text",
                ""
            )
        )

        if not raw:
            continue


        if _v46_is_date_fragment(
            raw
        ):
            continue


        if _v41_is_bullet_line(
            raw
        ):
            return True


        break


    return False


def _v46_related_titles(
    first,
    second
):
    """
    So sanh 2 title theo token de thay description
    bang title ngan, co cau truc tot hon.
    """

    stop = {
        "va",
        "voi",
        "de",
        "theo",
        "bang",
        "cho",
        "cua",
        "trong",
        "su",
        "dung",
        "thiet",
        "ke",
        "xay",
        "dung",
        "he",
        "thong",
    }

    def tokens(value):

        text = _v45_key(
            value
        )

        return {
            token
            for token in text.split()
            if (
                len(token) > 1
                and token not in stop
            )
        }


    a = tokens(
        first
    )

    b = tokens(
        second
    )

    if not a or not b:
        return False

    common = len(
        a.intersection(
            b
        )
    )

    coverage = (
        common
        /
        min(
            len(a),
            len(b)
        )
    )

    return coverage >= 0.55


def _v46_extract_layout_titles(
    file_path
):
    items = _v46_layout_segments(
        file_path
    )

    recovered = []

    headings = [
        i
        for i, item in enumerate(
            items
        )
        if _v46_project_heading(
            item.get(
                "text",
                ""
            )
        )
    ]


    for heading_index in headings:

        heading = items[
            heading_index
        ]

        heading_x = float(
            heading.get(
                "x0",
                0
            )
        )

        heading_page = int(
            heading.get(
                "page",
                0
            )
        )


        # =================================================
        # Inline title ngay trong project heading.
        # =================================================

        inline = _v46_heading_inline_title(
            heading.get(
                "text",
                ""
            )
        )

        if inline:

            inline = _v46_join_title_lines(
                items,
                heading_index,
                inline
            )

            inline = _v46_split_title_description(
                inline
            )

            if _v45_quality_title(
                inline
            ):

                _v45_add_unique(
                    recovered,
                    inline
                )


        # =================================================
        # Lay section.
        # =================================================

        section = []

        for j in range(
            heading_index + 1,
            len(items)
        ):

            item = items[j]

            page_no = int(
                item.get(
                    "page",
                    0
                )
            )

            if page_no > heading_page + 2:
                break


            raw = clean_display_text(
                item.get(
                    "text",
                    ""
                )
            )

            if not raw:
                continue


            x0 = float(
                item.get(
                    "x0",
                    0
                )
            )


            # Heading moi cung cot -> ket thuc project section.
            if (
                _v46_general_heading(
                    raw
                )
                and abs(
                    x0 - heading_x
                ) <= 95
            ):
                break


            # Bo qua cot nam hoan toan ben trai.
            if x0 < heading_x - 50:
                continue


            # Tranh keo qua cot qua xa.
            if x0 > heading_x + 330:
                continue


            section.append(
                item
            )


        if not section:
            continue


        parent_open = False
        bullet_catalog = False


        for i, item in enumerate(
            section
        ):

            raw = clean_display_text(
                item.get(
                    "text",
                    ""
                )
            )

            if not raw:
                continue


            if _v46_is_date_fragment(
                raw
            ):

                parent_open = False

                continue


            if _v46_project_heading(
                raw
            ):
                continue


            if _v46_general_heading(
                raw
            ):
                continue


            bullet = _v41_is_bullet_line(
                raw
            )

            clean = _v4_strip_number_prefix(
                raw
            )

            clean = _v46_split_title_description(
                clean
            )

            if not clean:
                continue


            if _v45_generic_non_title(
                clean
            ):
                continue


            # ---------------------------------------------
            # Bullet catalog:
            #
            #  ? He thong A
            #  ? He thong B
            #  ? Thiet ke C
            # ---------------------------------------------

            if bullet:

                if parent_open:
                    continue

                if (
                    _v45_project_anchor(
                        clean
                    )
                    and _v45_quality_title(
                        clean
                    )
                ):

                    bullet_catalog = True

                    _v45_add_unique(
                        recovered,
                        clean
                    )

                continue


            # ---------------------------------------------
            # Neu dang la bullet catalog, non-bullet
            # description khong duoc tu dong thanh title.
            # ---------------------------------------------

            near_date = (
                _v46_near_date_before(
                    section,
                    i
                )
            )

            date_after = (
                _v46_date_after(
                    section,
                    i
                )
            )

            next_bullet = (
                _v46_followed_by_bullet(
                    section,
                    i
                )
            )

            anchor = (
                _v45_project_anchor(
                    clean
                )
            )

            strong_upper = (
                _v4_upper_ratio(
                    clean
                ) >= 0.65
                and _v4_word_count(
                    clean
                ) >= 3
            )


            structural = (
                near_date
                or date_after
                or next_bullet
            )


            if not (
                structural
                or (
                    anchor
                    and strong_upper
                )
            ):
                continue


            title = _v46_join_title_lines(
                section,
                i,
                clean
            )

            title = _v46_split_title_description(
                title
            )


            if not _v45_quality_title(
                title
            ):
                continue


            _v45_add_unique(
                recovered,
                title
            )


            # Non-bullet title + bullet mo ta:
            # record dang mo.
            if next_bullet:

                parent_open = True

                bullet_catalog = False


    return recovered


def extract_project_titles_v4(
    file_path,
    global_min_score=6
):
    """
    V4.6:
    V4.5 precision + layout recovery.
    """

    base = _extract_project_titles_v45(
        file_path,
        global_min_score=global_min_score
    )

    layout = _v46_extract_layout_titles(
        file_path
    )

    result = list(
        base
    )


    for recovered in layout:

        replaced = False

        for i, old in enumerate(
            result
        ):

            # Prefix/truncation.
            if _v45_prefix_relation(
                old,
                recovered
            ):

                if len(
                    _v45_key(
                        recovered
                    )
                ) > len(
                    _v45_key(
                        old
                    )
                ):

                    result[i] = recovered

                replaced = True

                break


            # Description va project title co noi dung trung
            # nhung recovered ngan va co cau truc hon.
            if _v46_related_titles(
                old,
                recovered
            ):

                if (
                    _v4_word_count(
                        recovered
                    )
                    <
                    _v4_word_count(
                        old
                    )
                ):

                    result[i] = recovered

                    replaced = True

                    break


        if not replaced:

            _v45_add_unique(
                result,
                recovered
            )


    final = []

    for title in result:

        clean = _v46_split_title_description(
            title
        )

        clean = _v45_trim_title(
            clean
        )

        if not _v45_quality_title(
            clean
        ):
            continue

        _v45_add_unique(
            final,
            clean
        )


    return final

# =========================================================
# V4_7_RECORD_LAYOUT
# =========================================================
#
# Sua 4 dang layout:
#
# 1. Heading + title xuong dong:
#
#    DU AN - BAI TAP LON: Nghien cuu, xay
#                        dung he thong ...
#
# 2. "DU AN <TEN PROJECT>" la record, KHONG phai section.
#
# 3. Title nhieu dong:
#
#    HE THONG ... NHA     Su dung ESP32...
#    KINH                 MQ-135...
#
# 4. Project title + bullet description:
#    giu project, bo cac bullet mo ta.
#
# KHONG hard-code filename.
# KHONG hard-code ten project.
# =========================================================


def _v47_project_record_prefix(
    value
):
    raw = clean_display_text(
        value
    )

    n = normalize_text(
        raw
    ).strip()

    match = re.match(
        r"^du an\s+(.+)$",
        n
    )

    if not match:
        return False

    rest = match.group(
        1
    ).strip(
        " :-??"
    )

    if not rest:
        return False

    # Cac section heading tong quat.
    generic = (
        "noi bat",
        "tieu bieu",
        "hoc tap",
        "ca nhan",
        "da thuc hien",
        "bai tap lon",
        "va bai tap lon",
    )

    if rest.startswith(
        generic
    ):
        return False

    if _v4_word_count(
        rest
    ) < 2:
        return False

    return True


def _v47_strip_project_record_prefix(
    value
):
    raw = clean_display_text(
        value
    )

    raw = re.sub(
        r"^\s*(?:D?\s*?n|Du\s*an)\s+",
        "",
        raw,
        flags=re.IGNORECASE
    )

    return clean_display_text(
        raw
    )


def _v46_project_heading(
    value
):
    raw = clean_display_text(
        value
    )

    if not raw:
        return False


    # ---------------------------------------------
    # "DU AN THUNG RAC THONG MINH"
    # la project record, khong phai heading.
    # ---------------------------------------------

    if _v47_project_record_prefix(
        raw
    ):
        return False


    try:

        result = (
            classify_project_section_heading(
                raw
            )
        )

        if result:
            return True

    except Exception:
        pass


    n = normalize_text(
        raw
    ).strip(
        " :-??"
    )


    exact_or_generic = (
        "du an",
        "projects",
        "project",
        "du an noi bat",
        "du an tieu bieu",
        "do an & bai tap lon",
        "do an va bai tap lon",
    )

    if n in exact_or_generic:
        return True


    # Heading co inline title:
    #
    # DU AN - BAI TAP LON: Nghien cuu...
    #
    if re.match(
        r"^du an\s*[-??]\s*bai tap lon\s*:",
        n
    ):
        return True


    return False


def _v47_has_unclosed_parenthesis(
    value
):
    raw = clean_display_text(
        value
    )

    return (
        raw.count("(")
        >
        raw.count(")")
    )


def _v46_join_title_lines(
    items,
    index,
    initial_title
):
    """
    V4.7 title continuation.

    Quan trong:
    normalize_text("d?ng") == "dung"
    normalize_text("d?ng") == "dung"

    Nen KHONG duoc dung normalized "dung "
    de ket luan dong mo ta.
    """

    result = [
        clean_display_text(
            initial_title
        )
    ]

    base = items[
        index
    ]

    last = base


    for j in range(
        index + 1,
        min(
            len(items),
            index + 10
        )
    ):

        item = items[j]


        if (
            int(
                item.get(
                    "page",
                    0
                )
            )
            >
            int(
                base.get(
                    "page",
                    0
                )
            ) + 1
        ):
            break


        raw = clean_display_text(
            item.get(
                "text",
                ""
            )
        )

        if not raw:
            continue


        if _v46_project_heading(
            raw
        ):
            break


        if _v46_general_heading(
            raw
        ):
            break


        if _v46_is_date_fragment(
            raw
        ):
            continue


        # Khac cot -> bo qua, tiep tuc tim.
        if not _v46_same_title_column(
            base,
            item
        ):
            continue


        if _v41_is_bullet_line(
            raw
        ):
            break


        if _v26_is_probable_role_line(
            raw
        ):
            break


        if (
            item.get("page")
            == last.get("page")
        ):

            vertical_gap = (
                float(
                    item.get(
                        "top",
                        0
                    )
                )
                -
                float(
                    last.get(
                        "top",
                        0
                    )
                )
            )

            if not (
                0
                <
                vertical_gap
                <= 48
            ):
                break


        candidate = (
            _v46_split_title_description(
                raw
            )
        )

        if not candidate:
            break


        n = normalize_text(
            candidate
        )


        # Mo ta ro rang.
        #
        # KHONG them "dung " o day:
        # no se nham "d?ng".
        if n.startswith(
            (
                "su dung ",
                "lap trinh ",
                "tich hop ",
                "cong viec",
                "ket qua",
            )
        ):
            break


        first_lower = (
            _v45_first_alpha_lower(
                candidate
            )
        )

        short_upper = (
            _v4_word_count(
                candidate
            ) <= 5
            and _v4_upper_ratio(
                candidate
            ) >= 0.60
        )

        unclosed_parenthesis = (
            _v47_has_unclosed_parenthesis(
                " ".join(
                    result
                )
            )
        )


        continuation = (
            first_lower
            or short_upper
            or unclosed_parenthesis
        )


        if not continuation:
            break


        result.append(
            candidate
        )

        last = item


    return _v26_clean_project_title(
        " ".join(
            result
        )
    )


def _v46_followed_by_bullet(
    items,
    index
):
    """
    Tim bullet sau title, cho phep bo qua:
    - continuation cua title
    - segment cot khac
    """

    current = items[
        index
    ]

    current_page = int(
        current.get(
            "page",
            0
        )
    )

    current_x = float(
        current.get(
            "x0",
            0
        )
    )


    for j in range(
        index + 1,
        min(
            len(items),
            index + 9
        )
    ):

        item = items[j]

        page_no = int(
            item.get(
                "page",
                0
            )
        )

        if page_no > current_page + 1:
            break


        raw = clean_display_text(
            item.get(
                "text",
                ""
            )
        )

        if not raw:
            continue


        if _v46_is_date_fragment(
            raw
        ):
            break


        if _v46_general_heading(
            raw
        ):
            break


        if _v46_project_heading(
            raw
        ):
            break


        x0 = float(
            item.get(
                "x0",
                0
            )
        )


        # Segment cot khac.
        if abs(
            x0 - current_x
        ) > 90:
            continue


        if _v41_is_bullet_line(
            raw
        ):
            return True


        # Continuation ngan cua title -> bo qua.
        if (
            _v4_word_count(
                raw
            ) <= 5
            and (
                _v45_first_alpha_lower(
                    raw
                )
                or _v4_upper_ratio(
                    raw
                ) >= 0.55
            )
        ):
            continue


        # Neu la noi dung thuong thi van cho phep
        # scan them vai segment do PDF co the tach cot.
        continue


    return False


def _v47_bullet_projects_ahead(
    items,
    index,
    max_scan=14
):
    """
    Dem cac bullet co hinh dang project sau mot dong.

    Dung de nhan:
        dong mo ta linh vuc
        + danh sach project bang bullet.
    """

    current = items[
        index
    ]

    current_x = float(
        current.get(
            "x0",
            0
        )
    )

    count = 0


    for j in range(
        index + 1,
        min(
            len(items),
            index + 1 + max_scan
        )
    ):

        item = items[j]

        raw = clean_display_text(
            item.get(
                "text",
                ""
            )
        )

        if not raw:
            continue


        if _v46_general_heading(
            raw
        ):
            break


        x0 = float(
            item.get(
                "x0",
                0
            )
        )


        if abs(
            x0 - current_x
        ) > 90:
            continue


        if not _v41_is_bullet_line(
            raw
        ):
            continue


        clean = _v4_strip_number_prefix(
            raw
        )

        clean = _v46_split_title_description(
            clean
        )


        if (
            _v45_quality_title(
                clean
            )
            and _v45_project_anchor(
                clean
            )
        ):

            count += 1


    return count


def _v47_catalog_summary_like(
    value,
    items,
    index
):
    """
    Vi du tong quat:

        Phat trien ung dung A,
        he thong B,
        thiet ke C,
        truyen thong D

        ? Project 1
        ? Project 2
        ? Project 3

    Dong dau la mo ta pham vi,
    khong phai ten project.
    """

    raw = clean_display_text(
        value
    )

    if raw.count(",") < 2:
        return False

    if _v4_word_count(
        raw
    ) < 8:
        return False

    if _v4_upper_ratio(
        raw
    ) >= 0.60:
        return False

    return (
        _v47_bullet_projects_ahead(
            items,
            index
        )
        >= 2
    )


def _v46_extract_layout_titles(
    file_path
):
    items = _v46_layout_segments(
        file_path
    )

    recovered = []


    headings = [
        i
        for i, item in enumerate(
            items
        )
        if _v46_project_heading(
            item.get(
                "text",
                ""
            )
        )
    ]


    for heading_index in headings:

        heading = items[
            heading_index
        ]

        heading_x = float(
            heading.get(
                "x0",
                0
            )
        )

        heading_page = int(
            heading.get(
                "page",
                0
            )
        )


        # =================================================
        # Inline title trong heading.
        # =================================================

        inline = _v46_heading_inline_title(
            heading.get(
                "text",
                ""
            )
        )

        if inline:

            inline = _v46_join_title_lines(
                items,
                heading_index,
                inline
            )

            inline = _v46_split_title_description(
                inline
            )

            if _v45_quality_title(
                inline
            ):

                _v45_add_unique(
                    recovered,
                    inline
                )


        # =================================================
        # Lay section project.
        # =================================================

        section = []


        for j in range(
            heading_index + 1,
            len(items)
        ):

            item = items[j]

            page_no = int(
                item.get(
                    "page",
                    0
                )
            )

            if page_no > heading_page + 2:
                break


            raw = clean_display_text(
                item.get(
                    "text",
                    ""
                )
            )

            if not raw:
                continue


            x0 = float(
                item.get(
                    "x0",
                    0
                )
            )


            record_prefixed = (
                _v47_project_record_prefix(
                    raw
                )
            )


            if (
                not record_prefixed
                and _v46_general_heading(
                    raw
                )
                and abs(
                    x0 - heading_x
                ) <= 95
            ):
                break


            if x0 < heading_x - 50:
                continue


            if x0 > heading_x + 330:
                continue


            section.append(
                item
            )


        if not section:
            continue


        parent_open = False


        for i, item in enumerate(
            section
        ):

            raw = clean_display_text(
                item.get(
                    "text",
                    ""
                )
            )

            if not raw:
                continue


            if _v46_is_date_fragment(
                raw
            ):

                parent_open = False

                continue


            record_prefixed = (
                _v47_project_record_prefix(
                    raw
                )
            )


            if (
                _v46_project_heading(
                    raw
                )
                and not record_prefixed
            ):
                continue


            if (
                _v46_general_heading(
                    raw
                )
                and not record_prefixed
            ):
                continue


            bullet = _v41_is_bullet_line(
                raw
            )


            clean = _v4_strip_number_prefix(
                raw
            )


            if record_prefixed:

                clean = (
                    _v47_strip_project_record_prefix(
                        clean
                    )
                )


            clean = _v46_split_title_description(
                clean
            )


            if not clean:
                continue


            if _v45_generic_non_title(
                clean
            ):
                continue


            # =================================================
            # Bullet.
            # =================================================

            if bullet:

                # Project dang mo:
                # bullet nay la description.
                if parent_open:
                    continue


                if (
                    _v45_project_anchor(
                        clean
                    )
                    and _v45_quality_title(
                        clean
                    )
                ):

                    _v45_add_unique(
                        recovered,
                        clean
                    )

                continue


            # =================================================
            # Non-bullet.
            # =================================================

            near_date = (
                _v46_near_date_before(
                    section,
                    i
                )
            )

            date_after = (
                _v46_date_after(
                    section,
                    i
                )
            )

            next_bullet = (
                _v46_followed_by_bullet(
                    section,
                    i
                )
            )


            # Project cu dang mo:
            # cac dong thuong sau title la description,
            # tru khi co moc project moi.
            if (
                parent_open
                and not (
                    near_date
                    or date_after
                    or record_prefixed
                )
            ):
                continue


            # Dong tom tat linh vuc truoc bullet catalog.
            if (
                not record_prefixed
                and _v47_catalog_summary_like(
                    clean,
                    section,
                    i
                )
            ):
                continue


            anchor = (
                _v45_project_anchor(
                    clean
                )
            )

            strong_upper = (
                _v4_upper_ratio(
                    clean
                ) >= 0.65
                and _v4_word_count(
                    clean
                ) >= 3
            )


            structural = (
                near_date
                or date_after
                or next_bullet
                or record_prefixed
            )


            if not (
                structural
                or (
                    anchor
                    and strong_upper
                )
            ):
                continue


            title = _v46_join_title_lines(
                section,
                i,
                clean
            )

            title = _v46_split_title_description(
                title
            )


            if not _v45_quality_title(
                title
            ):
                continue


            _v45_add_unique(
                recovered,
                title
            )


            if next_bullet:

                parent_open = True


    return recovered

# =========================================================
# V4_8_INLINE_DESCRIPTION_SPLIT
# =========================================================
#
# Xu ly dang:
#
#   DU AN THUNG RAC THONG MINH Su dung ESP32...
#
#       ->
#
#   THUNG RAC THONG MINH
#
#
# Va:
#
#   HE THONG ... TRONG NHA Su dung ESP32...
#   KINH                    MQ-135...
#
#       ->
#
#   HE THONG ... TRONG NHA KINH
#
#
# Dong bat dau bang ma linh kien + hanh dong mo ta:
#
#   MQ-135 hien thi ...
#
# khong duoc coi la project.
#
# KHONG hard-code ten CV / ten project.
# =========================================================


_extract_project_titles_v47 = (
    extract_project_titles_v4
)


def _v46_split_title_description(
    value
):
    raw = clean_display_text(
        value
    )

    if not raw:
        return ""


    # =====================================================
    # 1. Project prefix
    # =====================================================

    had_project_prefix = bool(
        re.match(
            r"^\s*(?:"
            r"D?\s*?n"
            r"|Du\s*an"
            r")\s+",
            raw,
            flags=re.IGNORECASE
        )
    )


    raw = re.sub(
        r"^\s*(?:"
        r"D?\s*?n"
        r"|Du\s*an"
        r")\s+",
        "",
        raw,
        flags=re.IGNORECASE
    ).strip()


    # =====================================================
    # 2. Title + inline description
    # =====================================================
    #
    # Vi du:
    #
    # HE THONG ABC Su dung ESP32 de...
    #
    # Quan trong:
    # neu title co prefix DU AN thi khong can
    # phai co project_anchor nua.
    # =====================================================

    match = re.search(
        r"\s+(?:"
        r"S?\s+d?ng"
        r"|Su\s+dung"
        r"|Using"
        r")\s+",
        raw,
        flags=re.IGNORECASE
    )


    if match:

        prefix = raw[
            :match.start()
        ].strip(
            " \t,.;:|"
        )

        if (
            _v4_word_count(
                prefix
            ) >= 3
            and (
                had_project_prefix
                or _v4_upper_ratio(
                    prefix
                ) >= 0.55
                or _v45_project_anchor(
                    prefix
                )
            )
        ):

            raw = prefix


    return _v26_clean_project_title(
        raw
    )


def _v48_component_description_like(
    value
):
    """
    Loai description bat dau bang ma linh kien:

        MQ-135 hien thi ...
        HC-SR04 ket noi ...
        MAX30102 gui ...

    Nhung van giu ten project nhu:

        STM32 Embedded Framework

    vi khong co dong tu mo ta.
    """

    raw = clean_display_text(
        value
    )

    if not raw:
        return True


    if _v45_project_anchor(
        raw
    ):
        return False


    n = normalize_text(
        raw
    ).strip()


    first = n.split(
        None,
        1
    )[0] if n else ""


    component_token = bool(
        re.match(
            r"^[a-z]{1,10}"
            r"(?:[-_]?[a-z]*)?"
            r"\d{2,}"
            r"[a-z0-9_-]*$",
            first,
            flags=re.IGNORECASE
        )
    )


    if not component_token:
        return False


    description_signals = (
        " hien thi ",
        " su dung ",
        " ket noi ",
        " gui ",
        " truyen ",
        " doc du lieu ",
        " do duoc ",
        " lay du lieu ",
        " giao tiep ",
        " dieu khien ",
    )


    padded = (
        " "
        + n
        + " "
    )


    return any(
        signal in padded
        for signal in description_signals
    )


def extract_project_titles_v4(
    file_path,
    global_min_score=6
):
    """
    V4.8:
    V4.7 + inline-description cleanup.
    """

    titles = _extract_project_titles_v47(
        file_path,
        global_min_score=global_min_score
    )

    final = []


    for title in titles:

        clean = _v46_split_title_description(
            title
        )

        clean = _v45_trim_title(
            clean
        )


        if not clean:
            continue


        if _v48_component_description_like(
            clean
        ):
            continue


        if not _v45_quality_title(
            clean
        ):
            continue


        _v45_add_unique(
            final,
            clean
        )


    return final

# =========================================================
# V4_9_ADAPTIVE_COLUMNS
# =========================================================
#
# Muc tieu:
#
# PDF 2 cot co the co gutter rat hep.
#
# Neu chi dung gap threshold co dinh, mot hang nhu:
#
#     [TITLE COLUMN] [DESCRIPTION COLUMN]
#
# co the bi noi thanh mot chuoi.
#
# V4.9 tu dong:
#
# 1. Tim cac horizontal gap manh tren tung trang.
# 2. Uu tien gap nam sau date/date-range.
# 3. Gom cac vi tri x lap lai thanh column anchor.
# 4. Dung column anchor de tach nhung hang co gutter hep.
#
# KHONG hard-code filename.
# KHONG hard-code ten project.
# KHONG hard-code toa do cua mot CV cu the.
# =========================================================


def _v49_cluster_column_anchors(
    candidates,
    tolerance=14.0
):
    """
    candidates:
        [
            (x_position, weight),
            ...
        ]

    Tra ve cac column anchor tu layout.
    """

    if not candidates:
        return []


    candidates = sorted(
        candidates,
        key=lambda item:
            float(
                item[0]
            )
    )


    clusters = []


    for x_value, weight in candidates:

        x_value = float(
            x_value
        )

        weight = float(
            weight
        )


        matched = None


        for cluster in clusters:

            if abs(
                x_value
                - cluster["center"]
            ) <= tolerance:

                matched = cluster

                break


        if matched is None:

            clusters.append(
                {
                    "sum_x": (
                        x_value
                        * weight
                    ),
                    "weight": weight,
                    "count": 1,
                    "center": x_value,
                }
            )

            continue


        matched["sum_x"] += (
            x_value
            * weight
        )

        matched["weight"] += weight

        matched["count"] += 1

        matched["center"] = (
            matched["sum_x"]
            /
            matched["weight"]
        )


    result = []


    for cluster in clusters:

        # Mot date-row la bang chung manh.
        #
        # Hoac cung mot boundary lap lai
        # tren it nhat 2 row.
        if (
            cluster["weight"] >= 3
            or cluster["count"] >= 2
        ):

            result.append(
                cluster["center"]
            )


    return sorted(
        result
    )


def _v49_detect_page_column_anchors(
    rows,
    page_width
):
    """
    Hoc ranh gioi cot tu chinh PDF.

    Khong biet truoc cot nam o x nao.
    """

    candidates = []


    strong_gap = max(
        34.0,
        float(
            page_width
        ) * 0.055
    )


    for row in rows:

        ordered = sorted(
            row,
            key=lambda word:
                float(
                    word.get(
                        "x0",
                        0
                    )
                )
        )


        if len(
            ordered
        ) < 2:

            continue


        for i in range(
            len(ordered) - 1
        ):

            left_word = ordered[i]

            right_word = ordered[
                i + 1
            ]


            gap = (
                float(
                    right_word.get(
                        "x0",
                        0
                    )
                )
                -
                float(
                    left_word.get(
                        "x1",
                        0
                    )
                )
            )


            if gap < strong_gap:
                continue


            anchor = float(
                right_word.get(
                    "x0",
                    0
                )
            )


            # Bo qua boundary qua gan mep trang.
            if not (
                float(
                    page_width
                ) * 0.18
                <= anchor
                <= float(
                    page_width
                ) * 0.90
            ):
                continue


            left_text = " ".join(
                str(
                    word.get(
                        "text",
                        ""
                    )
                )
                for word in ordered[
                    :i + 1
                ]
            )

            left_text = (
                clean_display_text(
                    left_text
                )
            )


            # Date/date-range la bang chung rat manh
            # rang ben phai la mot cot noi dung rieng.
            if _v46_is_date_fragment(
                left_text
            ):

                weight = 3.0

            else:

                weight = 1.0


            candidates.append(
                (
                    anchor,
                    weight
                )
            )


    return (
        _v49_cluster_column_anchors(
            candidates
        )
    )


def _v49_split_row_by_columns(
    row,
    page_width,
    column_anchors
):
    """
    Tach row dua tren:
    - normal word gap
    - adaptive column anchor
    """

    ordered = sorted(
        row,
        key=lambda word:
            float(
                word.get(
                    "x0",
                    0
                )
            )
    )


    if not ordered:
        return []


    normal_gap = max(
        20.0,
        min(
            30.0,
            float(
                page_width
            ) * 0.045
        )
    )


    min_column_gutter = max(
        7.0,
        float(
            page_width
        ) * 0.012
    )


    anchor_tolerance = max(
        12.0,
        float(
            page_width
        ) * 0.03
    )


    segments = []

    current = []


    for word in ordered:

        if not current:

            current = [
                word
            ]

            continue


        prev = current[
            -1
        ]


        gap = (
            float(
                word.get(
                    "x0",
                    0
                )
            )
            -
            float(
                prev.get(
                    "x1",
                    0
                )
            )
        )


        normal_split = (
            gap > normal_gap
        )


        adaptive_split = False


        for anchor in column_anchors:

            word_x0 = float(
                word.get(
                    "x0",
                    0
                )
            )

            prev_x1 = float(
                prev.get(
                    "x1",
                    0
                )
            )


            # Word bat dau gan column anchor,
            # word truoc nam ro rang ben trai,
            # va van co gutter thuc su.
            if (
                abs(
                    word_x0
                    - float(
                        anchor
                    )
                )
                <= anchor_tolerance
                and gap
                >= min_column_gutter
                and prev_x1
                <= (
                    float(
                        anchor
                    )
                    - min_column_gutter
                )
            ):

                adaptive_split = True

                break


        if (
            normal_split
            or adaptive_split
        ):

            segments.append(
                current
            )

            current = [
                word
            ]

        else:

            current.append(
                word
            )


    if current:

        segments.append(
            current
        )


    return segments


def _v46_layout_segments(
    file_path
):
    """
    V4.9 override.

    Layout extraction tu hoc column boundary
    tren tung page.
    """

    import pdfplumber


    result = []


    with pdfplumber.open(
        file_path
    ) as pdf:


        for page_no, page in enumerate(
            pdf.pages,
            1
        ):


            words = page.extract_words(
                x_tolerance=1,
                y_tolerance=3,
                keep_blank_chars=False,
            ) or []


            words = sorted(
                words,
                key=lambda word: (
                    float(
                        word.get(
                            "top",
                            0
                        )
                    ),
                    float(
                        word.get(
                            "x0",
                            0
                        )
                    ),
                )
            )


            # =============================================
            # A. Gom word thanh physical row.
            # =============================================

            rows = []


            for word in words:

                word_top = float(
                    word.get(
                        "top",
                        0
                    )
                )

                placed = False


                for row in rows:

                    row_top = float(
                        row[0].get(
                            "top",
                            0
                        )
                    )


                    if abs(
                        word_top
                        - row_top
                    ) <= 2.8:

                        row.append(
                            word
                        )

                        placed = True

                        break


                if not placed:

                    rows.append(
                        [
                            word
                        ]
                    )


            rows.sort(
                key=lambda row:
                    float(
                        row[0].get(
                            "top",
                            0
                        )
                    )
            )


            # =============================================
            # B. Hoc column anchor tu trang hien tai.
            # =============================================

            column_anchors = (
                _v49_detect_page_column_anchors(
                    rows,
                    page.width
                )
            )


            # =============================================
            # C. Tach tung row.
            # =============================================

            for row_no, row in enumerate(
                rows
            ):


                segments = (
                    _v49_split_row_by_columns(
                        row,
                        page.width,
                        column_anchors
                    )
                )


                for segment in segments:

                    if not segment:
                        continue


                    text = " ".join(
                        str(
                            word.get(
                                "text",
                                ""
                            )
                        )
                        for word in segment
                    )


                    text = (
                        clean_display_text(
                            text
                        )
                    )


                    if not text:
                        continue


                    result.append(
                        {
                            "page": page_no,
                            "row": row_no,

                            "top": float(
                                segment[0].get(
                                    "top",
                                    0
                                )
                            ),

                            "x0": float(
                                segment[0].get(
                                    "x0",
                                    0
                                )
                            ),

                            "x1": float(
                                segment[-1].get(
                                    "x1",
                                    0
                                )
                            ),

                            "text": text,
                        }
                    )


    return result

# =========================================================
# V5_0_RECORD_EVIDENCE_GATE
# =========================================================
#
# Nguyen tac:
#
# V4.5 = precision base.
# V4.9 = layout recovery.
#
# Layout recovery CHI duoc:
#
# 1. Sua/nang cap title V4.5 bi cat / bi dinh description.
# 2. Them project moi khi co record evidence manh:
#
#    - date gan title
#    - role + date truoc title
#    - do an / bai tap lon + date truoc title
#    - explicit Du an / De tai
#    - bullet catalog la danh sach project doc lap
#
# KHONG hard-code:
# - filename
# - ten ung vien
# - ten project
# =========================================================


_extract_project_titles_v49 = (
    extract_project_titles_v4
)


def _v50_has_date_anywhere(
    value
):
    raw = clean_display_text(
        value
    )

    n = normalize_text(
        raw
    )

    patterns = (
        r"\b\d{1,2}/\d{4}\b",
        r"\b\d{1,2}/\d{1,2}/\d{4}\b",

        r"\bt\s*\d{1,2}\s*/\s*\d{4}\b",

        r"\b20\d{2}\s*[-??]\s*20\d{2}\b",

        r"\b20\d{2}\s*[-??]\s*"
        r"(?:nay|hien tai|present|current)\b",

        r"\b\d{1,2}/\d{4}\s*[-??]\s*"
        r"\d{1,2}/\d{4}\b",
    )

    return any(
        re.search(
            pattern,
            n,
            flags=re.IGNORECASE
        )
        for pattern in patterns
    )


def _v50_strip_dates(
    value
):
    raw = clean_display_text(
        value
    )

    patterns = (
        r"\b\d{1,2}/\d{4}\s*[-??]\s*"
        r"\d{1,2}/\d{4}\b",

        r"\b20\d{2}\s*[-??]\s*"
        r"(?:20\d{2}|Nay|Hi?n t?i|Present|Current)\b",

        r"\bT\s*\d{1,2}\s*/\s*\d{4}\s*"
        r"[-??]\s*T\s*\d{1,2}\s*/\s*\d{4}\b",

        r"\b\d{1,2}/\d{4}\b",
        r"\b\d{1,2}/\d{1,2}/\d{4}\b",
    )

    result = raw

    for pattern in patterns:

        result = re.sub(
            pattern,
            " ",
            result,
            flags=re.IGNORECASE
        )

    result = re.sub(
        r"\s+",
        " ",
        result
    )

    return result.strip(
        " \t|/-??"
    )


def _v50_canonical_key(
    value
):
    raw = clean_display_text(
        value
    )

    n = normalize_text(
        raw
    ).strip()


    # Prefix chi dung de SO SANH duplicate.
    # Khong thay doi display title.
    patterns = (
        r"^de tai nghien cuu khoa hoc\s*:\s*",
        r"^de tai\s*:\s*",

        r"^du an\s+[^:]{1,35}\s*:\s*",
        r"^du an\s*:\s*",

        r"^project\s*:\s*",
    )

    for pattern in patterns:

        n = re.sub(
            pattern,
            "",
            n,
            flags=re.IGNORECASE
        )


    n = re.sub(
        r"\W+",
        " ",
        n
    ).strip()

    return n


def _v50_similar_title(
    first,
    second
):
    a = _v50_canonical_key(
        first
    )

    b = _v50_canonical_key(
        second
    )

    if not a or not b:
        return False


    if a == b:
        return True


    if (
        a.startswith(b)
        or b.startswith(a)
    ):

        short_len = min(
            len(a),
            len(b)
        )

        long_len = max(
            len(a),
            len(b)
        )

        if (
            long_len > 0
            and short_len / long_len >= 0.58
        ):
            return True


    try:

        return _v46_related_titles(
            first,
            second
        )

    except Exception:

        return False


def _v50_record_header_line(
    value
):
    """
    Header record, khong phai title.

    Vi du tong quat:

        Team leader 09/2025 - 10/2025
        Thanh vien 03/2025 - 05/2025
        Do an Dien tu 02/2025 - 04/2025
        Bai tap lon mon ... 09/2025 - 11/2025
    """

    raw = clean_display_text(
        value
    )

    if not raw:
        return False


    if not _v50_has_date_anywhere(
        raw
    ):
        return False


    no_date = _v50_strip_dates(
        raw
    )

    n = normalize_text(
        no_date
    ).strip(
        " :|/-"
    )


    # Neu ban than co hinh dang ten project
    # thi KHONG coi la header.
    if (
        _v45_project_anchor(
            no_date
        )
        and _v4_word_count(
            no_date
        ) >= 4
    ):
        return False


    markers = (
        "team member",
        "team leader",
        "project leader",

        "thanh vien",
        "truong nhom",
        "nhom truong",

        "nguoi thuc hien du an",
        "nguoi thuc hien du an chinh",

        "do an",
        "bai tap lon",
        "bai tap lon mon",
        "do an mon",
    )


    return any(
        n.startswith(
            marker
        )
        for marker in markers
    )


def _v50_explicit_project_title(
    value
):
    raw = clean_display_text(
        value
    )

    if not raw:
        return ""


    # Thu helper cu truoc.
    try:

        title = _v4_explicit_project_title(
            raw
        )

        if title:

            return _v45_trim_title(
                title
            )

    except Exception:
        pass


    patterns = (
        r"^\s*??\s*t?i\s*"
        r"(?:nghi?n\s*c?u\s*khoa\s*h?c\s*)?"
        r":\s*(.+)$",

        r"^\s*De\s*tai\s*"
        r"(?:nghien\s*cuu\s*khoa\s*hoc\s*)?"
        r":\s*(.+)$",
    )


    for pattern in patterns:

        match = re.match(
            pattern,
            raw,
            flags=re.IGNORECASE
        )

        if match:

            return _v45_trim_title(
                match.group(1)
            )


    if _v47_project_record_prefix(
        raw
    ):

        return _v45_trim_title(
            _v47_strip_project_record_prefix(
                raw
            )
        )


    return ""


def _v50_obvious_non_title(
    value
):
    raw = clean_display_text(
        value
    )

    if not raw:
        return True


    if _v45_generic_non_title(
        raw
    ):
        return True


    if _v45_description_or_result(
        raw
    ):
        return True


    n = normalize_text(
        raw
    ).strip()


    # Role/header.
    role_phrases = (
        "nguoi thuc hien du an",
        "nguoi thuc hien du an chinh",
        "thanh vien thuc hien",
        "team member",
        "team leader",
    )

    if any(
        n.startswith(
            item
        )
        for item in role_phrases
    ):
        return True


    # Label noi dung.
    content_prefixes = (
        "mo ta ",
        "muc tieu ",
        "giai phap ",
        "noi dung ",
        "cong viec ",
        "cong viec dam nhiem",
        "ket qua ",
        "ky nang cong nghe",
        "su dung ",
    )

    if n.startswith(
        content_prefixes
    ):
        return True


    return False


def _v50_previous_record_header(
    items,
    index,
    max_back=7
):
    current = items[
        index
    ]

    current_page = int(
        current.get(
            "page",
            0
        )
    )

    current_top = float(
        current.get(
            "top",
            0
        )
    )


    for j in range(
        index - 1,
        max(
            -1,
            index - max_back - 1
        ),
        -1
    ):

        item = items[j]

        page_no = int(
            item.get(
                "page",
                0
            )
        )


        if page_no < current_page - 1:
            break


        raw = clean_display_text(
            item.get(
                "text",
                ""
            )
        )

        if not raw:
            continue


        if _v50_record_header_line(
            raw
        ):
            return True


        # Neu cung page nhung da qua xa theo truc doc
        # thi dung.
        if page_no == current_page:

            top = float(
                item.get(
                    "top",
                    0
                )
            )

            if (
                current_top
                - top
                > 75
            ):
                break


        # Gap qua mot title/project record khac.
        if _v50_explicit_project_title(
            raw
        ):
            break


        if (
            _v50_has_date_anywhere(
                raw
            )
            and _v45_project_anchor(
                _v50_strip_dates(
                    raw
                )
            )
        ):
            break


    return False


def _v50_catalog_bullet(
    items,
    index
):
    """
    Bullet catalog doc lap:

        ? Project A
        ? Project B
        ? Project C

    Khong chap nhan bullet dang description:
        ? Cong nghe: ...
        ? Phat trien ... "Project A"; ...
    """

    item = items[
        index
    ]

    raw = clean_display_text(
        item.get(
            "text",
            ""
        )
    )

    if not _v41_is_bullet_line(
        raw
    ):
        return False


    clean = _v4_strip_number_prefix(
        raw
    )

    clean = _v46_split_title_description(
        clean
    )


    if not _v45_quality_title(
        clean
    ):
        return False


    if not _v45_project_anchor(
        clean
    ):
        return False


    word_count = _v4_word_count(
        clean
    )

    if not (
        3
        <= word_count
        <= 18
    ):
        return False


    # Bullet co label/description phuc tap.
    if any(
        char in raw
        for char in (
            ":",
            "\"",
            "?",
            "?",
            ";",
        )
    ):
        return False


    count = 0


    for j in range(
        max(
            0,
            index - 8
        ),
        min(
            len(items),
            index + 9
        )
    ):

        other = items[j]

        other_raw = clean_display_text(
            other.get(
                "text",
                ""
            )
        )


        if not _v41_is_bullet_line(
            other_raw
        ):
            continue


        other_clean = _v4_strip_number_prefix(
            other_raw
        )

        other_clean = _v46_split_title_description(
            other_clean
        )


        if not _v45_quality_title(
            other_clean
        ):
            continue


        if not _v45_project_anchor(
            other_clean
        ):
            continue


        if not (
            3
            <= _v4_word_count(
                other_clean
            )
            <= 18
        ):
            continue


        if any(
            char in other_raw
            for char in (
                ":",
                "\"",
                "?",
                "?",
                ";",
            )
        ):
            continue


        count += 1


    return count >= 2


def _v50_title_matches_item(
    title,
    raw
):
    raw_clean = _v46_split_title_description(
        raw
    )

    if _v50_similar_title(
        title,
        raw_clean
    ):
        return True


    # Truong hop raw chua description dai,
    # title chi la phan dau.
    title_key = _v50_canonical_key(
        title
    )

    raw_key = _v50_canonical_key(
        raw_clean
    )

    if (
        title_key
        and raw_key
        and raw_key.startswith(
            title_key
        )
    ):
        return True


    return False


def _v50_strong_record_support(
    file_path,
    title
):
    """
    Kiem tra title moi do layout recovery bo sung
    co bang chung record that hay khong.
    """

    if _v50_obvious_non_title(
        title
    ):
        return False


    items = _v46_layout_segments(
        file_path
    )


    for i, item in enumerate(
        items
    ):

        raw = clean_display_text(
            item.get(
                "text",
                ""
            )
        )

        if not raw:
            continue


        if not _v50_title_matches_item(
            title,
            raw
        ):
            continue


        # =============================================
        # 1. Explicit Du an / De tai
        # =============================================

        explicit = _v50_explicit_project_title(
            raw
        )

        if (
            explicit
            and _v50_similar_title(
                title,
                explicit
            )
        ):
            return True


        # =============================================
        # 2. Title va date nam cung segment
        # =============================================

        if (
            _v50_has_date_anywhere(
                raw
            )
            and _v45_project_anchor(
                _v50_strip_dates(
                    raw
                )
            )
        ):
            return True


        # =============================================
        # 3. Date segment gan title
        # =============================================

        try:

            if (
                _v46_near_date_before(
                    items,
                    i
                )
                or _v46_date_after(
                    items,
                    i
                )
            ):
                return True

        except Exception:
            pass


        # =============================================
        # 4. Role/project-label + date truoc title
        # =============================================

        if _v50_previous_record_header(
            items,
            i
        ):
            return True


        # =============================================
        # 5. Bullet catalog doc lap
        # =============================================

        if _v50_catalog_bullet(
            items,
            i
        ):
            return True


    return False


def _v50_better_replacement(
    old,
    new
):
    """
    New co the:
    - day du hon old bi cat
    - ngan hon old bi dinh description
    """

    if _v50_obvious_non_title(
        new
    ):
        return False


    if not _v50_similar_title(
        old,
        new
    ):
        return False


    old_words = _v4_word_count(
        old
    )

    new_words = _v4_word_count(
        new
    )


    # Old dinh description dai.
    old_n = normalize_text(
        old
    )

    description_markers = (
        " su dung ",
        " xay dung mo hinh ",
        " lap trinh ",
        " hien thi ",
        " gui du lieu ",
    )


    if (
        any(
            marker in (
                " "
                + old_n
                + " "
            )
            for marker
            in description_markers
        )
        and new_words < old_words
    ):
        return True


    # Old bi cat, new la ban day du hon.
    if (
        _v45_prefix_relation(
            old,
            new
        )
        and new_words > old_words
    ):
        return True


    # New ngan hon nhung co anchor ro rang.
    if (
        new_words < old_words
        and _v45_project_anchor(
            new
        )
    ):
        return True


    return False


def _v50_add_canonical_unique(
    result,
    value
):
    title = _v45_trim_title(
        value
    )

    if not title:
        return


    if _v50_obvious_non_title(
        title
    ):
        return


    key = _v50_canonical_key(
        title
    )


    for old in result:

        if _v50_canonical_key(
            old
        ) == key:

            return


    result.append(
        title
    )


def extract_project_titles_v4(
    file_path,
    global_min_score=6
):
    """
    V5.0 FINAL EXPERIMENTAL MERGE.

    V4.5:
        precision base

    V4.9:
        recovery candidate source

    Recovery candidate moi phai qua
    Record Evidence Gate.
    """

    # =====================================================
    # A. Precision base
    # =====================================================

    base = _extract_project_titles_v45(
        file_path,
        global_min_score=global_min_score
    )


    # =====================================================
    # B. Layout-rich result
    # =====================================================

    rich = _extract_project_titles_v49(
        file_path,
        global_min_score=global_min_score
    )


    result = []


    for title in base:

        clean = _v45_trim_title(
            title
        )

        if not _v50_obvious_non_title(
            clean
        ):

            _v50_add_canonical_unique(
                result,
                clean
            )


    has_precision_base = bool(
        result
    )


    # =====================================================
    # C. Truoc tien: dung rich de SUA base.
    # =====================================================

    for candidate in rich:

        candidate = _v45_trim_title(
            candidate
        )

        if _v50_obvious_non_title(
            candidate
        ):
            continue


        for i, old in enumerate(
            result
        ):

            if not _v50_similar_title(
                old,
                candidate
            ):
                continue


            if _v50_better_replacement(
                old,
                candidate
            ):

                result[i] = candidate

            break


    # =====================================================
    # D. Them title recovery.
    # =====================================================

    for candidate in rich:

        candidate = _v45_trim_title(
            candidate
        )


        if _v50_obvious_non_title(
            candidate
        ):
            continue


        # Duplicate / related voi title da co.
        if any(
            _v50_similar_title(
                old,
                candidate
            )
            for old in result
        ):
            continue


        # -------------------------------------------------
        # Neu V4.5 khong co gi:
        #
        # V4.9 la fallback, nhung van phai qua
        # quality filter.
        #
        # Vi du: CV layout rat kho ma V3/V4.5 bo sot.
        # -------------------------------------------------

        if not has_precision_base:

            if _v45_quality_title(
                candidate
            ):

                _v50_add_canonical_unique(
                    result,
                    candidate
                )

            continue


        # -------------------------------------------------
        # Neu da co precision base:
        #
        # title moi BAT BUOC co record evidence manh.
        # -------------------------------------------------

        if not _v50_strong_record_support(
            file_path,
            candidate
        ):
            continue


        _v50_add_canonical_unique(
            result,
            candidate
        )


    # =====================================================
    # E. Final dedupe
    # =====================================================

    final = []


    for title in result:

        clean = _v45_trim_title(
            title
        )

        if _v50_obvious_non_title(
            clean
        ):
            continue


        _v50_add_canonical_unique(
            final,
            clean
        )


    return final

# =========================================================
# V5_0_1_SAFE_EXPLICIT_PREFIX
# =========================================================
#
# Bo regex Unicode trong _v50_explicit_project_title.
#
# Tu doc prefix tong quat:
#
#   De tai:
#   De tai nghien cuu khoa hoc:
#   Du an:
#   Do an:
#   Project:
#
# Sau normalize.
#
# KHONG hard-code ten project.
# KHONG hard-code filename.
# =========================================================


def _v501_after_separator(
    raw
):
    """
    Lay noi dung sau separator dau tien.

    Vi du tong quat:
        LABEL: title
        LABEL - title
        LABEL | title
    """

    positions = []

    for sep in (
        ":",
        "|",
        "?",
        "?",
    ):

        pos = raw.find(
            sep
        )

        if pos >= 0:

            positions.append(
                (
                    pos,
                    len(sep)
                )
            )


    # Hyphen '-' chi coi la separator
    # neu co khoang trang quanh no,
    # tranh pha ten nhu IoT-Based.
    pos = raw.find(
        " - "
    )

    if pos >= 0:

        positions.append(
            (
                pos + 1,
                1
            )
        )


    if not positions:
        return ""


    pos, size = min(
        positions,
        key=lambda item:
            item[0]
    )


    return clean_display_text(
        raw[
            pos + size:
        ]
    ).strip(
        " \t:|-??"
    )


def _v50_explicit_project_title(
    value
):
    """
    Phat hien title co label ro rang
    ma khong dung regex Unicode.
    """

    raw = clean_display_text(
        value
    )

    if not raw:
        return ""


    normalized = normalize_text(
        raw
    ).strip()


    # =====================================================
    # 1. Label + separator
    # =====================================================

    generic_prefixes = (
        "de tai nghien cuu khoa hoc",
        "de tai",
        "ten de tai",

        "du an",
        "ten du an",

        "do an",
        "ten do an",

        "project",
        "project name",
    )


    for prefix in generic_prefixes:

        if not normalized.startswith(
            prefix
        ):
            continue


        remainder = normalized[
            len(prefix):
        ].lstrip()


        # Chi coi la explicit label
        # neu sau prefix la separator.
        #
        # Vi du:
        #
        #   Du an: ...
        #   De tai - ...
        #
        # Con:
        #
        #   Du an he thong ...
        #
        # se xu ly o project-record-prefix
        # ben duoi.
        if (
            remainder.startswith(":")
            or remainder.startswith("|")
            or remainder.startswith("-")
            or remainder.startswith("?")
            or remainder.startswith("?")
        ):

            title = _v501_after_separator(
                raw
            )

            if title:

                return _v45_trim_title(
                    title
                )


    # =====================================================
    # 2. Dang:
    #
    #       Du an <TEN PROJECT>
    #
    # Khong co dau ':'
    #
    # Dung rule tong quat cua V4.7.
    # =====================================================

    try:

        if _v47_project_record_prefix(
            raw
        ):

            title = (
                _v47_strip_project_record_prefix(
                    raw
                )
            )

            title = _v45_trim_title(
                title
            )

            if title:

                return title

    except Exception:
        pass


    # =====================================================
    # 3. Fallback helper V4
    # =====================================================

    try:

        title = _v4_explicit_project_title(
            raw
        )

        if title:

            return _v45_trim_title(
                title
            )

    except Exception:
        pass


    return ""

# =========================================================
# V5_0_2_FIRST_TITLE_AFTER_BOUNDARY
# =========================================================
#
# Nguyen tac:
#
# Moi project record thuong co cau truc:
#
#     [date / role / metadata]
#     [PROJECT TITLE]
#     [description]
#     [description]
#
# Description co the rat giong title.
#
# Vi vay:
# title recovery chi hop le neu la title dau tien
# sau record boundary.
#
# KHONG hard-code:
# - filename
# - ten ung vien
# - ten project
# =========================================================


def _v502_clean_layout_text(
    value
):
    raw = clean_display_text(
        value
    )

    if not raw:
        return ""


    try:

        raw = _v4_strip_number_prefix(
            raw
        )

    except Exception:
        pass


    try:

        raw = _v46_split_title_description(
            raw
        )

    except Exception:
        pass


    return _v45_trim_title(
        raw
    )


def _v502_record_boundary(
    value
):
    """
    Ranh gioi bat dau mot record moi.
    """

    raw = clean_display_text(
        value
    )

    if not raw:
        return False


    # Date / date range.
    if _v50_has_date_anywhere(
        raw
    ):
        return True


    # Role + date / Do an + date...
    if _v50_record_header_line(
        raw
    ):
        return True


    return False


def _v502_plausible_title_line(
    value
):
    """
    Mot line co hinh dang title du an.

    Chi dung de xac dinh:
    "da co title nao trong record nay chua?"

    Khong phai ham extract title cuoi cung.
    """

    raw = clean_display_text(
        value
    )

    if not raw:
        return False


    if _v502_record_boundary(
        raw
    ):
        return False


    try:

        if _v46_project_heading(
            raw
        ):
            return False

    except Exception:
        pass


    try:

        if _v46_general_heading(
            raw
        ):
            return False

    except Exception:
        pass


    if _v50_record_header_line(
        raw
    ):
        return False


    clean = _v502_clean_layout_text(
        raw
    )

    if not clean:
        return False


    if _v50_obvious_non_title(
        clean
    ):
        return False


    explicit = _v50_explicit_project_title(
        raw
    )

    if explicit:
        return True


    if not _v45_quality_title(
        clean
    ):
        return False


    # Project-shaped text.
    if _v45_project_anchor(
        clean
    ):
        return True


    # Title viet hoa ro rang.
    if (
        _v4_upper_ratio(
            clean
        ) >= 0.68
        and 2
        <= _v4_word_count(
            clean
        )
        <= 18
    ):
        return True


    return False


def _v502_is_first_title_after_boundary(
    items,
    index,
    max_back=12
):
    """
    Candidate chi hop le neu tu candidate quet nguoc:

    - gap record boundary truoc
    - va CHUA gap title nao khac.

    Neu gap title truoc khi gap boundary:
        candidate la noi dung cua record hien tai.
    """

    if not (
        0
        <= index
        < len(items)
    ):
        return False


    current = items[
        index
    ]

    current_page = int(
        current.get(
            "page",
            0
        )
    )

    current_top = float(
        current.get(
            "top",
            0
        )
    )


    checked = 0


    for j in range(
        index - 1,
        -1,
        -1
    ):

        if checked >= max_back:
            break


        item = items[j]

        page_no = int(
            item.get(
                "page",
                0
            )
        )


        # Khong quet qua qua nhieu trang.
        if page_no < current_page - 1:
            break


        raw = clean_display_text(
            item.get(
                "text",
                ""
            )
        )

        if not raw:
            continue


        checked += 1


        # =============================================
        # 1. Gap boundary truoc khi gap title.
        # Candidate la title dau tien.
        # =============================================

        if _v502_record_boundary(
            raw
        ):
            return True


        # =============================================
        # 2. Neu gap title truoc boundary:
        # candidate nam trong content cua project do.
        # =============================================

        if _v502_plausible_title_line(
            raw
        ):
            return False


        # =============================================
        # 3. Gap heading section.
        #
        # Khong du bang chung record de them title moi.
        # =============================================

        try:

            if (
                _v46_project_heading(
                    raw
                )
                or _v46_general_heading(
                    raw
                )
            ):
                return False

        except Exception:
            pass


        # =============================================
        # 4. Khoang cach doc qua xa tren cung page.
        # =============================================

        if page_no == current_page:

            previous_top = float(
                item.get(
                    "top",
                    0
                )
            )

            if (
                current_top
                - previous_top
                > 105
            ):
                break


    return False


def _v502_same_segment_date_title(
    value
):
    """
    Truong hop title va date nam chung mot segment.
    """

    raw = clean_display_text(
        value
    )

    if not raw:
        return False


    if not _v50_has_date_anywhere(
        raw
    ):
        return False


    without_date = _v50_strip_dates(
        raw
    )


    if not without_date:
        return False


    if _v50_obvious_non_title(
        without_date
    ):
        return False


    return (
        _v45_quality_title(
            without_date
        )
        and (
            _v45_project_anchor(
                without_date
            )
            or _v4_upper_ratio(
                without_date
            ) >= 0.68
        )
    )


def _v50_strong_record_support(
    file_path,
    title
):
    """
    V5.0.2 override.

    Bo rule:
        "gan date thi auto chap nhan"

    Thay bang:
        "title dau tien sau record boundary".
    """

    if _v50_obvious_non_title(
        title
    ):
        return False


    items = _v46_layout_segments(
        file_path
    )


    for i, item in enumerate(
        items
    ):

        raw = clean_display_text(
            item.get(
                "text",
                ""
            )
        )

        if not raw:
            continue


        if not _v50_title_matches_item(
            title,
            raw
        ):
            continue


        # =============================================
        # A. Explicit project title.
        # =============================================

        explicit = _v50_explicit_project_title(
            raw
        )

        if (
            explicit
            and _v50_similar_title(
                title,
                explicit
            )
        ):
            return True


        # =============================================
        # B. Title + date cung segment.
        # =============================================

        if _v502_same_segment_date_title(
            raw
        ):
            return True


        # =============================================
        # C. Bullet catalog doc lap.
        # =============================================

        if _v50_catalog_bullet(
            items,
            i
        ):
            return True


        # =============================================
        # D. Title dau tien sau record boundary.
        # =============================================

        if _v502_is_first_title_after_boundary(
            items,
            i
        ):
            return True


    return False

# =========================================================
# V5_0_3_ROW_AWARE_RECORD_GATE
# =========================================================
#
# Sua loi:
#
#     TITLE                  DATE
#     description
#
# Trong layout list co the thanh:
#
#     TITLE
#     DATE
#     description
#
# Neu quet tung segment:
# description gap DATE truoc TITLE -> nham la record moi.
#
# V5.0.3 quet THEO PHYSICAL ROW:
#
# - trong row truoc:
#       TITLE duoc kiem tra TRUOC DATE
#
# - neu da co title cung cot:
#       candidate sau do la content
#
# - neu gap date-row ma chua gap title:
#       day moi la record boundary
#
# KHONG hard-code filename / project.
# =========================================================


def _v503_same_physical_row(
    first,
    second,
    tolerance=3.5
):
    try:
        return (
            int(first.get("page", 0))
            ==
            int(second.get("page", 0))
            and
            abs(
                float(first.get("top", 0))
                -
                float(second.get("top", 0))
            )
            <= tolerance
        )

    except Exception:
        return False


def _v503_same_record_column(
    first,
    second
):
    """
    Kiem tra 2 segment co cung cot noi dung hay khong.

    Dung layout tu PDF,
    khong dung noi dung project.
    """

    try:
        first_x0 = float(
            first.get(
                "x0",
                0
            )
        )

        first_x1 = float(
            first.get(
                "x1",
                first_x0
            )
        )

        second_x0 = float(
            second.get(
                "x0",
                0
            )
        )

        second_x1 = float(
            second.get(
                "x1",
                second_x0
            )
        )

    except Exception:
        return False


    # Cung left edge gan nhau.
    if abs(
        first_x0
        -
        second_x0
    ) <= 90:

        return True


    # Hoac horizontal ranges overlap ro rang.
    overlap = (
        min(
            first_x1,
            second_x1
        )
        -
        max(
            first_x0,
            second_x0
        )
    )


    return overlap >= 18


def _v503_same_row_has_date(
    items,
    index
):
    current = items[
        index
    ]


    for j, other in enumerate(
        items
    ):

        if j == index:
            continue


        if not _v503_same_physical_row(
            current,
            other
        ):
            continue


        raw = clean_display_text(
            other.get(
                "text",
                ""
            )
        )


        if (
            raw
            and _v50_has_date_anywhere(
                raw
            )
        ):
            return True


    return False


def _v503_previous_record_signal(
    items,
    index,
    max_rows=14
):
    """
    Ket qua:

        "TITLE"
            Da co title cua record truoc candidate.
            Candidate = content.

        "BOUNDARY"
            Gap date/header record truoc khi gap title.
            Candidate co the la title.

        "SECTION"
            Da cham section heading.

        ""
            Khong du bang chung.
    """

    if not (
        0
        <= index
        < len(items)
    ):
        return ""


    current = items[
        index
    ]

    current_page = int(
        current.get(
            "page",
            0
        )
    )

    current_top = float(
        current.get(
            "top",
            0
        )
    )


    j = index - 1

    row_count = 0


    while (
        j >= 0
        and row_count < max_rows
    ):

        anchor = items[j]

        row_page = int(
            anchor.get(
                "page",
                0
            )
        )

        row_top = float(
            anchor.get(
                "top",
                0
            )
        )


        # Khong quet qua hon 1 page.
        if row_page < current_page - 1:
            break


        # =============================================
        # Gom TOAN BO segment cung physical row.
        # =============================================

        row_items = []


        while j >= 0:

            candidate = items[j]

            if (
                int(
                    candidate.get(
                        "page",
                        0
                    )
                )
                != row_page
            ):
                break


            if abs(
                float(
                    candidate.get(
                        "top",
                        0
                    )
                )
                -
                row_top
            ) > 3.5:
                break


            row_items.append(
                candidate
            )

            j -= 1


        row_count += 1


        # =============================================
        # A. QUAN TRONG:
        #
        # Kiem tra TITLE cua row TRUOC DATE.
        #
        # Neu row:
        #
        #     TITLE      DATE
        #
        # thi description phia duoi phai thay TITLE
        # truoc khi date co co hoi tro thanh boundary.
        # =============================================

        for row_item in row_items:

            if not _v503_same_record_column(
                current,
                row_item
            ):
                continue


            raw = clean_display_text(
                row_item.get(
                    "text",
                    ""
                )
            )

            if not raw:
                continue


            if _v502_plausible_title_line(
                raw
            ):
                return "TITLE"


        # =============================================
        # B. Neu row chua co title cung cot,
        # moi xet DATE / record boundary.
        # =============================================

        for row_item in row_items:

            raw = clean_display_text(
                row_item.get(
                    "text",
                    ""
                )
            )

            if not raw:
                continue


            if (
                _v50_has_date_anywhere(
                    raw
                )
                or _v50_record_header_line(
                    raw
                )
            ):
                return "BOUNDARY"


        # =============================================
        # C. Section heading.
        # =============================================

        for row_item in row_items:

            raw = clean_display_text(
                row_item.get(
                    "text",
                    ""
                )
            )

            if not raw:
                continue


            try:

                if _v46_project_heading(
                    raw
                ):
                    return "SECTION"

            except Exception:
                pass


        # =============================================
        # D. Khoang cach qua xa tren cung page.
        # =============================================

        if row_page == current_page:

            if (
                current_top
                -
                row_top
                > 125
            ):
                break


    return ""


def _v50_strong_record_support(
    file_path,
    title
):
    """
    V5.0.3 override.

    Recovery title chi duoc chap nhan khi co
    record evidence theo physical row.
    """

    if _v50_obvious_non_title(
        title
    ):
        return False


    items = _v46_layout_segments(
        file_path
    )


    for i, item in enumerate(
        items
    ):

        raw = clean_display_text(
            item.get(
                "text",
                ""
            )
        )

        if not raw:
            continue


        if not _v50_title_matches_item(
            title,
            raw
        ):
            continue


        # =============================================
        # 1. Explicit:
        #
        #    Du an: ...
        #    De tai: ...
        # =============================================

        explicit = _v50_explicit_project_title(
            raw
        )

        if (
            explicit
            and _v50_similar_title(
                title,
                explicit
            )
        ):
            return True


        # =============================================
        # 2. Date nam ngay trong segment.
        # =============================================

        if _v502_same_segment_date_title(
            raw
        ):
            return True


        # =============================================
        # 3. TITLE va DATE la hai segment
        #    tren cung physical row.
        # =============================================

        if _v503_same_row_has_date(
            items,
            i
        ):
            return True


        # =============================================
        # 4. Danh sach bullet project doc lap.
        # =============================================

        if _v50_catalog_bullet(
            items,
            i
        ):
            return True


        # =============================================
        # 5. Quet cac physical row truoc.
        # =============================================

        signal = (
            _v503_previous_record_signal(
                items,
                i
            )
        )


        if signal == "BOUNDARY":
            return True


        if signal == "TITLE":
            # Da co title cua record.
            # Candidate hien tai la content.
            continue


    return False

# =========================================================
# V5_0_4_STRICT_MATCH_AND_BULLET_CONTEXT
# =========================================================
#
# Sua 2 loi:
#
# 1. Candidate dai khong duoc match nham mot heading
#    hoac mot fragment khong lien quan.
#
# 2. Bullet nam BEN TRONG mot project record
#    khong duoc coi la bullet-project catalog.
#
# KHONG hard-code filename / candidate / project.
# =========================================================


def _v504_match_key(
    value
):
    raw = clean_display_text(
        value
    )

    if not raw:
        return ""


    try:
        raw = _v4_strip_number_prefix(
            raw
        )
    except Exception:
        pass


    try:
        if _v47_project_record_prefix(
            raw
        ):
            raw = _v47_strip_project_record_prefix(
                raw
            )
    except Exception:
        pass


    try:
        raw = _v46_split_title_description(
            raw
        )
    except Exception:
        pass


    raw = clean_display_text(
        raw
    )


    n = normalize_text(
        raw
    ).lower()


    n = re.sub(
        r"[^a-z0-9+#.]+",
        " ",
        n
    )


    return re.sub(
        r"\s+",
        " ",
        n
    ).strip()


def _v504_word_count_key(
    value
):
    key = _v504_match_key(
        value
    )

    if not key:
        return 0

    return len(
        key.split()
    )


def _v504_generic_heading_only(
    value
):
    raw = clean_display_text(
        value
    )

    if not raw:
        return True


    n = normalize_text(
        raw
    ).lower().strip(
        " :|-??"
    )


    generic = {
        "du an",
        "do an",
        "project",
        "projects",
        "de tai",
        "du an noi bat",
        "do an noi bat",
        "project experience",
    }


    return n in generic


def _v50_title_matches_item(
    title,
    raw
):
    """
    V5.0.4 override.

    Chi match:
    - exact normalized title
    - hoac fragment that su la prefix cua title.

    Khong dung semantic/related-title overlap o day.
    """

    if _v504_generic_heading_only(
        raw
    ):
        return False


    title_key = _v504_match_key(
        title
    )

    raw_key = _v504_match_key(
        raw
    )


    if not title_key or not raw_key:
        return False


    if title_key == raw_key:
        return True


    title_words = title_key.split()
    raw_words = raw_key.split()


    # =============================================
    # Wrapped title:
    #
    # Candidate day du co the duoc ghep tu:
    #
    #     dong 1
    #     dong 2
    #
    # Cho phep prefix relation,
    # nhung fragment phai co du noi dung.
    # =============================================

    if title_key.startswith(
        raw_key + " "
    ):

        ratio = (
            len(raw_key)
            /
            max(
                1,
                len(title_key)
            )
        )

        return (
            len(raw_words) >= 3
            and ratio >= 0.42
        )


    if raw_key.startswith(
        title_key + " "
    ):

        ratio = (
            len(title_key)
            /
            max(
                1,
                len(raw_key)
            )
        )

        return (
            len(title_words) >= 3
            and ratio >= 0.55
        )


    return False


def _v504_catalog_bullet_allowed(
    items,
    index
):
    """
    Bullet catalog chi hop le neu bullet KHONG nam
    trong content cua mot project title truoc do.
    """

    try:

        if not _v50_catalog_bullet(
            items,
            index
        ):
            return False

    except Exception:
        return False


    try:

        signal = _v503_previous_record_signal(
            items,
            index
        )

    except Exception:
        signal = ""


    # Da co title trong record:
    #
    #     TITLE
    #       ? mo ta
    #       ? cong nghe
    #
    # => bullet la content.
    if signal == "TITLE":
        return False


    return True


def _v50_strong_record_support(
    file_path,
    title
):
    """
    V5.0.4 override.

    Evidence priority:

    1. explicit title
    2. title + date cung segment
    3. title + date cung physical row
    4. record state
    5. bullet catalog CHI khi ngoai project record
    """

    if _v50_obvious_non_title(
        title
    ):
        return False


    items = _v46_layout_segments(
        file_path
    )


    for i, item in enumerate(
        items
    ):

        raw = clean_display_text(
            item.get(
                "text",
                ""
            )
        )

        if not raw:
            continue


        # =============================================
        # STRICT matching.
        # =============================================

        if not _v50_title_matches_item(
            title,
            raw
        ):
            continue


        # =============================================
        # 1. Explicit project title.
        # =============================================

        explicit = _v50_explicit_project_title(
            raw
        )

        if explicit:

            if _v50_similar_title(
                title,
                explicit
            ):
                return True


        # =============================================
        # 2. Date nam trong cung segment.
        # =============================================

        if _v502_same_segment_date_title(
            raw
        ):
            return True


        # =============================================
        # 3. Title va date cung physical row.
        # =============================================

        if _v503_same_row_has_date(
            items,
            i
        ):
            return True


        # =============================================
        # 4. Record state.
        # =============================================

        signal = _v503_previous_record_signal(
            items,
            i
        )


        # Neu da co title cua record truoc candidate,
        # candidate hien tai la content.
        if signal == "TITLE":
            continue


        # =============================================
        # 5. Bullet catalog doc lap.
        # =============================================

        if _v504_catalog_bullet_allowed(
            items,
            i
        ):
            return True


        # =============================================
        # 6. Candidate dau tien sau record boundary.
        # =============================================

        if signal == "BOUNDARY":
            return True


    return False

# =========================================================
# V5_0_5_FIRST_TITLE_IN_ROLE_RECORD
# =========================================================
#
# Cau truc CV thuong gap:
#
#   Team member / Team leader / Thanh vien ... + DATE
#   PROJECT TITLE
#   description
#   description
#
# Moi role-date record chi co MOT title dau tien.
#
# KHONG hard-code:
# - filename
# - candidate
# - project title
# =========================================================


def _v505_title_like_line(
    value
):
    """
    Nhan dien rong mot line co the la title.

    Ham nay KHONG quyet dinh final title.
    Chi dung de tim line noi dung dau tien
    sau role/date header.
    """

    raw = clean_display_text(
        value
    )

    if not raw:
        return False


    if _v50_has_date_anywhere(
        raw
    ):
        return False


    if _v50_record_header_line(
        raw
    ):
        return False


    try:
        if (
            _v46_project_heading(
                raw
            )
            or _v46_general_heading(
                raw
            )
        ):
            return False
    except Exception:
        pass


    clean = _v502_clean_layout_text(
        raw
    )

    if not clean:
        return False


    if _v50_obvious_non_title(
        clean
    ):
        return False


    if not _v45_quality_title(
        clean
    ):
        return False


    word_count = _v4_word_count(
        clean
    )

    if not (
        2 <= word_count <= 22
    ):
        return False


    # Project-shaped title.
    if _v45_project_anchor(
        clean
    ):
        return True


    # Viet hoa ro rang.
    if _v4_upper_ratio(
        clean
    ) >= 0.55:
        return True


    # Fallback tong quat:
    # line ngan/vua, bat dau bang chu hoa,
    # khong phai description ro rang.
    first_alpha = ""

    for char in clean:

        if char.isalpha():
            first_alpha = char
            break


    if (
        first_alpha
        and first_alpha.isupper()
        and word_count <= 15
    ):
        return True


    return False


def _v505_find_role_date_header(
    items,
    index,
    max_back=16,
    max_vertical_distance=150
):
    """
    Tim role/date header gan candidate nhat.
    """

    if not (
        0 <= index < len(items)
    ):
        return None


    current = items[index]

    current_page = int(
        current.get(
            "page",
            0
        )
    )

    current_top = float(
        current.get(
            "top",
            0
        )
    )


    checked = 0


    for j in range(
        index - 1,
        -1,
        -1
    ):

        if checked >= max_back:
            break


        item = items[j]

        page_no = int(
            item.get(
                "page",
                0
            )
        )


        if page_no != current_page:
            break


        top = float(
            item.get(
                "top",
                0
            )
        )


        if (
            current_top
            - top
            > max_vertical_distance
        ):
            break


        raw = clean_display_text(
            item.get(
                "text",
                ""
            )
        )

        if not raw:
            continue


        checked += 1


        if _v50_record_header_line(
            raw
        ):
            return j


    return None


def _v505_first_title_after_role_header(
    items,
    header_index,
    target_index
):
    """
    Tim title-like line dau tien sau role/date header
    trong cung cot voi target.
    """

    if (
        header_index is None
        or not (
            0 <= target_index < len(items)
        )
    ):
        return None


    target = items[
        target_index
    ]


    for j in range(
        header_index + 1,
        target_index + 1
    ):

        item = items[j]

        raw = clean_display_text(
            item.get(
                "text",
                ""
            )
        )

        if not raw:
            continue


        # Gap role/date header moi:
        # record cu da ket thuc.
        if _v50_record_header_line(
            raw
        ):
            return None


        if not _v503_same_record_column(
            target,
            item
        ):
            continue


        if _v505_title_like_line(
            raw
        ):
            return j


    return None


def _v505_role_record_decision(
    items,
    index,
    title
):
    """
    Return:
        True  -> candidate la title dau tien cua role record.
        False -> role record da co title truoc candidate.
        None  -> candidate khong nam trong role/date record.
    """

    header_index = (
        _v505_find_role_date_header(
            items,
            index
        )
    )


    if header_index is None:
        return None


    first_index = (
        _v505_first_title_after_role_header(
            items,
            header_index,
            index
        )
    )


    if first_index is None:
        return None


    first_raw = clean_display_text(
        items[first_index].get(
            "text",
            ""
        )
    )


    # Candidate hien tai co chinh la title dau tien
    # hoac la ban ghep day du cua title dau tien?
    if _v50_title_matches_item(
        title,
        first_raw
    ):
        return True


    # Da co mot title khac xuat hien truoc candidate.
    return False


def _v50_strong_record_support(
    file_path,
    title
):
    """
    V5.0.5 override.
    """

    if _v50_obvious_non_title(
        title
    ):
        return False


    items = _v46_layout_segments(
        file_path
    )


    for i, item in enumerate(
        items
    ):

        raw = clean_display_text(
            item.get(
                "text",
                ""
            )
        )

        if not raw:
            continue


        if not _v50_title_matches_item(
            title,
            raw
        ):
            continue


        # =============================================
        # 0. ROLE + DATE RECORD
        #
        # Neu candidate nam trong record kieu:
        #
        #   Team member + date
        #   title
        #   description
        #
        # thi chi title dau tien duoc chap nhan.
        # =============================================

        role_decision = (
            _v505_role_record_decision(
                items,
                i,
                title
            )
        )


        if role_decision is True:
            return True


        if role_decision is False:
            continue


        # =============================================
        # 1. Explicit title.
        # =============================================

        explicit = _v50_explicit_project_title(
            raw
        )

        if (
            explicit
            and _v50_similar_title(
                title,
                explicit
            )
        ):
            return True


        # =============================================
        # 2. Date cung segment.
        # =============================================

        if _v502_same_segment_date_title(
            raw
        ):
            return True


        # =============================================
        # 3. Date cung physical row.
        # =============================================

        if _v503_same_row_has_date(
            items,
            i
        ):
            return True


        # =============================================
        # 4. Record state.
        # =============================================

        signal = (
            _v503_previous_record_signal(
                items,
                i
            )
        )


        if signal == "TITLE":
            continue


        # =============================================
        # 5. Independent project bullet catalog.
        # =============================================

        if _v504_catalog_bullet_allowed(
            items,
            i
        ):
            return True


        # =============================================
        # 6. First candidate after boundary.
        # =============================================

        if signal == "BOUNDARY":
            return True


    return False

# =========================================================
# V5_0_6_SAME_ROW_ROLE_DATE
# =========================================================
#
# Xu ly layout:
#
#   Team member                    09/2025 - 10/2025
#
# PDF co the tach thanh:
#
#   segment A = Team member
#   segment B = 09/2025 - 10/2025
#
# Neu 2 segment cung physical row:
#       => mot ROLE-DATE RECORD HEADER
#
# Sau header:
#
#   TITLE
#   description
#   description
#
# chi TITLE dau tien duoc chap nhan.
#
# KHONG hard-code filename / project title.
# =========================================================


def _v506_role_only_line(
    value
):
    """
    Nhan dien mot segment chi chua vai tro,
    khong co ngay.
    """

    raw = clean_display_text(
        value
    )

    if not raw:
        return False


    if _v50_has_date_anywhere(
        raw
    ):
        return False


    n = normalize_text(
        raw
    ).lower().strip(
        " :|/-??"
    )


    # Role vocabulary tong quat.
    role_prefixes = (
        "team member",
        "team leader",

        "project member",
        "project leader",
        "project manager",

        "group member",
        "group leader",

        "thanh vien",
        "thanh vien nhom",

        "truong nhom",
        "nhom truong",

        "nguoi thuc hien",
        "nguoi thuc hien du an",
        "nguoi thuc hien du an chinh",

        "chu nhiem de tai",
    )


    for role in role_prefixes:

        if (
            n == role
            or n.startswith(
                role + " "
            )
        ):
            return True


    return False


def _v506_same_row_role_date_header(
    items,
    index
):
    """
    True neu physical row cua item co:
        - role segment
        - date segment

    Hoac mot segment da chua role + date.
    """

    if not (
        0 <= index < len(items)
    ):
        return False


    anchor = items[
        index
    ]

    role_found = False
    date_found = False


    for item in items:

        if not _v503_same_physical_row(
            anchor,
            item
        ):
            continue


        raw = clean_display_text(
            item.get(
                "text",
                ""
            )
        )

        if not raw:
            continue


        if _v50_has_date_anywhere(
            raw
        ):
            date_found = True


        if (
            _v506_role_only_line(
                raw
            )
            or _v50_record_header_line(
                raw
            )
        ):
            role_found = True


    return (
        role_found
        and date_found
    )


def _v505_find_role_date_header(
    items,
    index,
    max_back=24,
    max_vertical_distance=180
):
    """
    V5.0.6 override.

    Tim role-date header theo PHYSICAL ROW,
    khong yeu cau role va date cung segment.
    """

    if not (
        0 <= index < len(items)
    ):
        return None


    current = items[
        index
    ]

    current_page = int(
        current.get(
            "page",
            0
        )
    )

    current_top = float(
        current.get(
            "top",
            0
        )
    )


    j = index - 1
    checked_rows = 0


    while (
        j >= 0
        and checked_rows < max_back
    ):

        anchor = items[
            j
        ]

        page_no = int(
            anchor.get(
                "page",
                0
            )
        )

        top = float(
            anchor.get(
                "top",
                0
            )
        )


        if page_no != current_page:
            break


        if (
            current_top
            - top
            > max_vertical_distance
        ):
            break


        # Tim dau physical row.
        row_start = j


        while (
            row_start - 1 >= 0
            and _v503_same_physical_row(
                items[row_start],
                items[row_start - 1]
            )
        ):

            row_start -= 1


        # Tim cuoi physical row.
        row_end = j


        while (
            row_end + 1 < len(items)
            and row_end + 1 < index
            and _v503_same_physical_row(
                items[row_end],
                items[row_end + 1]
            )
        ):

            row_end += 1


        checked_rows += 1


        # =============================================
        # A. Role + date tach thanh nhieu segment.
        # =============================================

        row_is_header = False


        for k in range(
            row_start,
            row_end + 1
        ):

            if _v506_same_row_role_date_header(
                items,
                k
            ):

                row_is_header = True

                break


        if row_is_header:
            return row_start


        # =============================================
        # B. Fallback:
        # role + date nam cung mot segment.
        # =============================================

        for k in range(
            row_start,
            row_end + 1
        ):

            raw = clean_display_text(
                items[k].get(
                    "text",
                    ""
                )
            )

            if (
                raw
                and _v50_record_header_line(
                    raw
                )
            ):

                return row_start


        j = row_start - 1


    return None


def _v505_first_title_after_role_header(
    items,
    header_index,
    target_index
):
    """
    V5.0.6 override.

    Lay title-like line DAU TIEN sau
    physical role-date header.

    Neu gap role-date header moi:
        dung record cu.
    """

    if (
        header_index is None
        or not (
            0 <= header_index < len(items)
        )
        or not (
            0 <= target_index < len(items)
        )
    ):
        return None


    target = items[
        target_index
    ]

    header = items[
        header_index
    ]


    # =============================================
    # Bo qua TOAN BO physical header row.
    # =============================================

    j = header_index


    while (
        j + 1 < len(items)
        and _v503_same_physical_row(
            header,
            items[j + 1]
        )
    ):

        j += 1


    j += 1


    while (
        j <= target_index
        and j < len(items)
    ):

        item = items[j]

        raw = clean_display_text(
            item.get(
                "text",
                ""
            )
        )


        if not raw:

            j += 1
            continue


        # =============================================
        # Gap role-date header tiep theo
        # => record truoc ket thuc.
        # =============================================

        if _v506_same_row_role_date_header(
            items,
            j
        ):

            return None


        if _v50_record_header_line(
            raw
        ):

            return None


        # =============================================
        # Chi xet noi dung cung project column.
        # =============================================

        if not _v503_same_record_column(
            target,
            item
        ):

            j += 1
            continue


        # =============================================
        # Title-like line dau tien.
        # =============================================

        if _v505_title_like_line(
            raw
        ):

            return j


        j += 1


    return None

# =========================================================
# V5_0_7_SAME_ROW_DATE_TITLE_RECOVERY
# =========================================================
#
# Layout tong quat:
#
#   TITLE                         DATE
#
# hoac:
#
#   DATE                          TITLE
#
# pdfplumber co the tach thanh 2 segment.
#
# Ta tu dong:
#   - tim date segment trong project section
#   - tim segment title-like GAN NHAT tren cung physical row
#   - loai role / heading / description
#
# KHONG hard-code filename / project title.
# =========================================================


_extract_project_titles_v506 = (
    extract_project_titles_v4
)


def _v507_horizontal_gap(
    first,
    second
):
    try:

        a0 = float(first.get("x0", 0))
        a1 = float(first.get("x1", a0))

        b0 = float(second.get("x0", 0))
        b1 = float(second.get("x1", b0))

    except Exception:

        return 999999.0


    # first nam ben trai second
    if a1 <= b0:
        return b0 - a1

    # second nam ben trai first
    if b1 <= a0:
        return a0 - b1

    # overlap
    return 0.0


def _v507_title_candidate(
    value
):
    raw = clean_display_text(
        value
    )

    if not raw:
        return ""


    # Section heading / role / date khong phai title.
    try:

        if (
            _v46_project_heading(raw)
            or _v46_general_heading(raw)
        ):
            return ""

    except Exception:
        pass


    if _v50_has_date_anywhere(
        raw
    ):
        return ""


    if _v506_role_only_line(
        raw
    ):
        return ""


    if _v50_record_header_line(
        raw
    ):
        return ""


    clean = _v502_clean_layout_text(
        raw
    )

    if not clean:
        return ""


    if _v50_obvious_non_title(
        clean
    ):
        return ""


    if not _v45_quality_title(
        clean
    ):
        return ""


    word_count = _v4_word_count(
        clean
    )


    if not (
        2 <= word_count <= 24
    ):
        return ""


    # Project-shaped.
    if _v45_project_anchor(
        clean
    ):
        return clean


    # Viet hoa / title-like ro rang.
    if _v4_upper_ratio(
        clean
    ) >= 0.55:
        return clean


    # Fallback cho title tu nhien:
    # bat dau bang chu hoa, do dai vua phai.
    first_alpha = ""

    for char in clean:

        if char.isalpha():
            first_alpha = char
            break


    if (
        first_alpha
        and first_alpha.isupper()
        and word_count <= 16
    ):
        return clean


    return ""


def _v507_project_section_mask(
    items
):
    """
    Danh dau item nao dang nam trong project section.
    """

    mask = [
        False
        for _ in items
    ]


    active = False


    for i, item in enumerate(
        items
    ):

        raw = clean_display_text(
            item.get(
                "text",
                ""
            )
        )

        if not raw:
            continue


        try:

            if _v46_project_heading(
                raw
            ):

                active = True
                mask[i] = True
                continue

        except Exception:
            pass


        if active:

            try:

                if (
                    _v46_general_heading(
                        raw
                    )
                    and not _v46_project_heading(
                        raw
                    )
                ):

                    active = False

                    continue

            except Exception:
                pass


        mask[i] = active


    return mask


def _v507_same_row_date_titles(
    file_path
):
    """
    Recovery title tu pattern:

        TITLE  +  DATE

    tren cung physical row.
    """

    items = _v46_layout_segments(
        file_path
    )

    section_mask = (
        _v507_project_section_mask(
            items
        )
    )

    result = []


    for date_index, date_item in enumerate(
        items
    ):

        if not section_mask[
            date_index
        ]:
            continue


        date_text = clean_display_text(
            date_item.get(
                "text",
                ""
            )
        )


        if not _v50_has_date_anywhere(
            date_text
        ):
            continue


        same_row_candidates = []


        for i, item in enumerate(
            items
        ):

            if i == date_index:
                continue


            if not section_mask[i]:
                continue


            if not _v503_same_physical_row(
                date_item,
                item
            ):
                continue


            clean = _v507_title_candidate(
                item.get(
                    "text",
                    ""
                )
            )


            if not clean:
                continue


            gap = _v507_horizontal_gap(
                date_item,
                item
            )


            same_row_candidates.append(
                (
                    gap,
                    i,
                    clean
                )
            )


        if not same_row_candidates:
            continue


        # Segment gan date nhat la ung vien manh nhat.
        same_row_candidates.sort(
            key=lambda row: (
                row[0],
                row[1]
            )
        )


        gap, _, title = (
            same_row_candidates[0]
        )


        # Qua xa thi khong coi la cung record.
        if gap > 190:
            continue


        if any(
            _v50_similar_title(
                old,
                title
            )
            for old in result
        ):
            continue


        result.append(
            title
        )


    return result


def extract_project_titles_v4(
    file_path,
    global_min_score=6
):
    """
    V5.0.7:
    V5.0.6 precision result
    + strong same-row DATE/TITLE recovery.
    """

    result = list(
        _extract_project_titles_v506(
            file_path,
            global_min_score=global_min_score
        )
    )


    recovered = (
        _v507_same_row_date_titles(
            file_path
        )
    )


    for candidate in recovered:

        if _v50_obvious_non_title(
            candidate
        ):
            continue


        if not _v45_quality_title(
            candidate
        ):
            continue


        if any(
            _v50_similar_title(
                old,
                candidate
            )
            for old in result
        ):
            continue


        _v50_add_canonical_unique(
            result,
            candidate
        )


    return result

# =========================================================
# V5_0_8_COMPLETE_TITLE_AND_SOURCE_ORDER
# =========================================================
#
# 1. Cho phep project title dai hon khi TITLE + DATE
#    nam cung physical row.
#
# 2. Ghe?p title bi wrap:
#
#       Thiet ke ... Cisco
#       Wireless Lan Controller (WLC)
#
# 3. Khong recovery mot sentence co DATE nhu project
#    neu no nam sat ngay sau mot project TITLE+DATE
#    va co hinh dang description.
#
# 4. Sap xep final title theo page/top/x0 goc.
#
# KHONG hard-code filename / candidate / project title.
# =========================================================


_extract_project_titles_v507 = (
    extract_project_titles_v4
)


def _v508_title_case_ratio(
    value
):
    raw = clean_display_text(
        value
    )

    if not raw:
        return 0.0


    words = raw.split()

    total = 0
    upper_start = 0


    for word in words:

        first_alpha = ""

        for char in word:

            if char.isalpha():
                first_alpha = char
                break


        if not first_alpha:
            continue


        total += 1


        if first_alpha.isupper():
            upper_start += 1


    if not total:
        return 0.0


    return (
        upper_start
        /
        total
    )


def _v508_short_title_continuation(
    value
):
    """
    Line ngan co hinh dang phan tiep cua title.
    """

    raw = clean_display_text(
        value
    )

    if not raw:
        return False


    if _v50_has_date_anywhere(
        raw
    ):
        return False


    if _v506_role_only_line(
        raw
    ):
        return False


    if _v50_record_header_line(
        raw
    ):
        return False


    try:

        if (
            _v46_project_heading(
                raw
            )
            or _v46_general_heading(
                raw
            )
        ):
            return False

    except Exception:
        pass


    try:

        if _v41_is_bullet_line(
            raw
        ):
            return False

    except Exception:
        pass


    clean = _v502_clean_layout_text(
        raw
    )

    if not clean:
        return False


    word_count = _v4_word_count(
        clean
    )


    if not (
        1 <= word_count <= 7
    ):
        return False


    # Sentence mo ta thong thuong thuong ket thuc
    # bang dau cham.
    if raw.rstrip().endswith(
        (
            ".",
            ";",
        )
    ):
        return False


    title_case = (
        _v508_title_case_ratio(
            clean
        )
    )


    upper_ratio = (
        _v4_upper_ratio(
            clean
        )
    )


    acronym = bool(
        re.search(
            r"\([A-Z0-9+#.-]{2,}\)",
            raw
        )
    )


    return (
        title_case >= 0.60
        or upper_ratio >= 0.45
        or acronym
    )


def _v508_join_title_continuation(
    items,
    index,
    initial_title
):
    """
    Ghe?p toi da 2 short continuation lines
    ngay sau title.
    """

    if not (
        0 <= index < len(items)
    ):
        return initial_title


    base_item = items[
        index
    ]

    base_page = int(
        base_item.get(
            "page",
            0
        )
    )

    base_top = float(
        base_item.get(
            "top",
            0
        )
    )

    base_x0 = float(
        base_item.get(
            "x0",
            0
        )
    )


    title = clean_display_text(
        initial_title
    )


    joined = 0


    for j in range(
        index + 1,
        min(
            len(items),
            index + 10
        )
    ):

        item = items[j]


        if int(
            item.get(
                "page",
                0
            )
        ) != base_page:
            break


        top = float(
            item.get(
                "top",
                0
            )
        )


        # Cung row voi title/date:
        # bo qua, vi day co the la date segment.
        if abs(
            top
            -
            base_top
        ) <= 3.5:
            continue


        if (
            top
            -
            base_top
            > 34
        ):
            break


        x0 = float(
            item.get(
                "x0",
                0
            )
        )


        # Continuation phai bat dau gan cung cot title.
        if abs(
            x0
            -
            base_x0
        ) > 55:
            continue


        raw = clean_display_text(
            item.get(
                "text",
                ""
            )
        )


        if not _v508_short_title_continuation(
            raw
        ):
            continue


        clean = _v502_clean_layout_text(
            raw
        )


        title = clean_display_text(
            title
            + " "
            + clean
        )


        joined += 1


        if joined >= 2:
            break


    return _v45_trim_title(
        title
    )


def _v508_previous_dated_title_nearby(
    items,
    index,
    max_vertical_distance=42
):
    """
    Candidate co nam ngay sau mot title khac
    cung co date tren cung row hay khong.
    """

    if not (
        0 <= index < len(items)
    ):
        return False


    current = items[
        index
    ]

    page = int(
        current.get(
            "page",
            0
        )
    )

    top = float(
        current.get(
            "top",
            0
        )
    )


    for j in range(
        index - 1,
        -1,
        -1
    ):

        item = items[j]


        if int(
            item.get(
                "page",
                0
            )
        ) != page:
            break


        previous_top = float(
            item.get(
                "top",
                0
            )
        )


        distance = (
            top
            -
            previous_top
        )


        if distance < 0:
            continue


        if distance > max_vertical_distance:
            break


        # Bo qua cac segment cua chinh row hien tai.
        if _v503_same_physical_row(
            current,
            item
        ):
            continue


        if not _v503_same_record_column(
            current,
            item
        ):
            continue


        raw = clean_display_text(
            item.get(
                "text",
                ""
            )
        )


        if not raw:
            continue


        candidate = _v507_title_candidate(
            raw
        )


        if not candidate:
            continue


        if _v503_same_row_has_date(
            items,
            j
        ):
            return True


    return False


def _v508_dated_description_like(
    items,
    index
):
    """
    Weak-but-useful structural negative:

    Neu mot sentence co dau cham/semicolon,
    nam ngay sat sau mot TITLE+DATE cung cot,
    thi khong dung no lam project recovery.
    """

    raw = clean_display_text(
        items[index].get(
            "text",
            ""
        )
    )


    if not raw:
        return False


    if not raw.rstrip().endswith(
        (
            ".",
            ";",
        )
    ):
        return False


    return (
        _v508_previous_dated_title_nearby(
            items,
            index
        )
    )


def _v507_title_candidate(
    value
):
    """
    V5.0.8 override.

    Same-row DATE la evidence manh,
    nen cho phep title dai hon V5.0.7.
    """

    raw = clean_display_text(
        value
    )

    if not raw:
        return ""


    try:

        if (
            _v46_project_heading(
                raw
            )
            or _v46_general_heading(
                raw
            )
        ):
            return ""

    except Exception:
        pass


    if _v50_has_date_anywhere(
        raw
    ):
        return ""


    if _v506_role_only_line(
        raw
    ):
        return ""


    if _v50_record_header_line(
        raw
    ):
        return ""


    clean = _v502_clean_layout_text(
        raw
    )


    if not clean:
        return ""


    if _v50_obvious_non_title(
        clean
    ):
        return ""


    if not _v45_quality_title(
        clean
    ):
        return ""


    word_count = _v4_word_count(
        clean
    )


    # Tang 24 -> 36 de khong mat
    # project title dai.
    if not (
        2 <= word_count <= 36
    ):
        return ""


    if _v45_project_anchor(
        clean
    ):
        return clean


    if _v4_upper_ratio(
        clean
    ) >= 0.55:
        return clean


    first_alpha = ""

    for char in clean:

        if char.isalpha():
            first_alpha = char
            break


    if (
        first_alpha
        and first_alpha.isupper()
        and word_count <= 18
    ):
        return clean


    return ""


def _v507_same_row_date_titles(
    file_path
):
    """
    V5.0.8 override:
    same-row DATE/TITLE recovery
    + title continuation
    + dated-description guard.
    """

    items = _v46_layout_segments(
        file_path
    )

    section_mask = (
        _v507_project_section_mask(
            items
        )
    )


    result = []


    for date_index, date_item in enumerate(
        items
    ):

        if not section_mask[
            date_index
        ]:
            continue


        date_text = clean_display_text(
            date_item.get(
                "text",
                ""
            )
        )


        if not _v50_has_date_anywhere(
            date_text
        ):
            continue


        candidates = []


        for i, item in enumerate(
            items
        ):

            if i == date_index:
                continue


            if not section_mask[i]:
                continue


            if not _v503_same_physical_row(
                date_item,
                item
            ):
                continue


            clean = _v507_title_candidate(
                item.get(
                    "text",
                    ""
                )
            )


            if not clean:
                continue


            gap = _v507_horizontal_gap(
                date_item,
                item
            )


            candidates.append(
                (
                    gap,
                    i,
                    clean
                )
            )


        if not candidates:
            continue


        candidates.sort(
            key=lambda row: (
                row[0],
                row[1]
            )
        )


        gap, candidate_index, title = (
            candidates[0]
        )


        if gap > 190:
            continue


        # Description co date phu nam ngay duoi
        # mot project record truoc.
        if _v508_dated_description_like(
            items,
            candidate_index
        ):
            continue


        title = (
            _v508_join_title_continuation(
                items,
                candidate_index,
                title
            )
        )


        if not title:
            continue


        if any(
            _v50_similar_title(
                old,
                title
            )
            for old in result
        ):
            continue


        result.append(
            title
        )


    return result


def _v508_prefer_complete_title(
    old,
    new
):
    old_key = _v504_match_key(
        old
    )

    new_key = _v504_match_key(
        new
    )


    if not old_key or not new_key:
        return False


    if old_key == new_key:
        return False


    # New la ban day du cua old.
    if new_key.startswith(
        old_key + " "
    ):

        return (
            _v4_word_count(
                new
            )
            >
            _v4_word_count(
                old
            )
        )


    try:

        if (
            _v45_prefix_relation(
                old,
                new
            )
            and
            _v4_word_count(
                new
            )
            >
            _v4_word_count(
                old
            )
        ):
            return True

    except Exception:
        pass


    return False


def _v508_title_position(
    items,
    title
):
    """
    Tim vi tri goc cua title trong PDF
    de sap xep ket qua theo source order.
    """

    best = None


    title_key = _v504_match_key(
        title
    )


    for i, item in enumerate(
        items
    ):

        raw = clean_display_text(
            item.get(
                "text",
                ""
            )
        )

        if not raw:
            continue


        matched = False


        try:

            matched = _v50_title_matches_item(
                title,
                raw
            )

        except Exception:
            matched = False


        if not matched:

            raw_key = _v504_match_key(
                raw
            )


            if (
                title_key
                and raw_key
                and len(
                    raw_key.split()
                ) >= 3
                and (
                    title_key.startswith(
                        raw_key + " "
                    )
                    or raw_key.startswith(
                        title_key + " "
                    )
                )
            ):
                matched = True


        if not matched:
            continue


        position = (
            int(
                item.get(
                    "page",
                    9999
                )
            ),
            float(
                item.get(
                    "top",
                    999999
                )
            ),
            float(
                item.get(
                    "x0",
                    999999
                )
            ),
            i,
        )


        if (
            best is None
            or position < best
        ):
            best = position


    return best


def _v508_sort_by_source(
    file_path,
    titles
):
    items = _v46_layout_segments(
        file_path
    )


    sortable = []


    for order, title in enumerate(
        titles
    ):

        position = _v508_title_position(
            items,
            title
        )


        if position is None:

            position = (
                9999,
                999999.0,
                999999.0,
                order,
            )


        sortable.append(
            (
                position,
                order,
                title
            )
        )


    sortable.sort(
        key=lambda row: (
            row[0],
            row[1]
        )
    )


    return [
        row[2]
        for row in sortable
    ]


def extract_project_titles_v4(
    file_path,
    global_min_score=6
):
    """
    V5.0.8 final experimental result.
    """

    # V5.0.7 precision pipeline.
    result = list(
        _extract_project_titles_v507(
            file_path,
            global_min_score=global_min_score
        )
    )


    # Lay lai recovery V5.0.8
    # de co the UPGRADE title bi cat.
    recovered = (
        _v507_same_row_date_titles(
            file_path
        )
    )


    for candidate in recovered:

        candidate = _v45_trim_title(
            candidate
        )


        if not candidate:
            continue


        replaced = False


        for i, old in enumerate(
            result
        ):

            if not _v50_similar_title(
                old,
                candidate
            ):
                continue


            if _v508_prefer_complete_title(
                old,
                candidate
            ):

                result[i] = candidate


            replaced = True
            break


        if replaced:
            continue


        if _v50_obvious_non_title(
            candidate
        ):
            continue


        if not _v45_quality_title(
            candidate
        ):
            continue


        _v50_add_canonical_unique(
            result,
            candidate
        )


    # Final dedupe.
    final = []


    for title in result:

        if any(
            _v50_similar_title(
                old,
                title
            )
            for old in final
        ):
            continue


        final.append(
            title
        )


    # Thu tu xuat hien trong PDF.
    return _v508_sort_by_source(
        file_path,
        final
    )

# =========================================================
# V5_0_9_STRICT_PROJECT_IDENTITY
# =========================================================
#
# Fix:
#
# 1. Hoan thien ca title da co tu BASE,
#    khong chi title tu recovery.
#
# 2. Continuation co the dai hon 7 tu.
#
# 3. Khong dung semantic "similar title"
#    de dedupe cac project khac nhau.
#
#    Vi du:
#       Robot 5-DOF
#       Robot 6-DOF
#
#    la HAI project khac nhau.
#
# 4. Loai dated-description da duoc
#    structural guard xac nhan.
#
# KHONG hard-code filename / title.
# =========================================================


_extract_project_titles_v508 = (
    extract_project_titles_v4
)


def _v508_short_title_continuation(
    value
):
    """
    V5.0.9 override.

    Continuation title co the dai hon 7 tu,
    nhung van phai co hinh dang title.
    """

    raw = clean_display_text(
        value
    )

    if not raw:
        return False


    if _v50_has_date_anywhere(
        raw
    ):
        return False


    if _v506_role_only_line(
        raw
    ):
        return False


    if _v50_record_header_line(
        raw
    ):
        return False


    try:

        if (
            _v46_project_heading(raw)
            or _v46_general_heading(raw)
        ):
            return False

    except Exception:
        pass


    try:

        if _v41_is_bullet_line(
            raw
        ):
            return False

    except Exception:
        pass


    clean = _v502_clean_layout_text(
        raw
    )

    if not clean:
        return False


    word_count = _v4_word_count(
        clean
    )


    # Tang tu 7 -> 12.
    if not (
        1 <= word_count <= 12
    ):
        return False


    # Description sentence.
    if raw.rstrip().endswith(
        (
            ".",
            ";",
        )
    ):
        return False


    title_case = (
        _v508_title_case_ratio(
            clean
        )
    )

    upper_ratio = (
        _v4_upper_ratio(
            clean
        )
    )


    acronym = bool(
        re.search(
            r"\([A-Z0-9+#.\-]{2,}\)",
            raw
        )
    )


    return (
        title_case >= 0.60
        or upper_ratio >= 0.45
        or acronym
    )


def _v509_strict_project_key(
    value
):
    """
    Canonical key chi dung cho identity/dedupe.
    """

    return _v504_match_key(
        clean_display_text(
            value
        )
    )


def _v509_strict_same_project(
    first,
    second
):
    """
    Hai title chi duoc xem la cung project khi:

    - canonical key giong het nhau; HOAC
    - mot title la prefix ro rang cua title kia
      (truong hop title bi cat / continuation).

    KHONG dung semantic similarity.
    """

    a = _v509_strict_project_key(
        first
    )

    b = _v509_strict_project_key(
        second
    )


    if not a or not b:
        return False


    if a == b:
        return True


    a_words = a.split()
    b_words = b.split()


    # Prefix chi co y nghia neu phan ngan
    # da du dai de khong match nham.
    if len(a_words) >= 4:

        if b.startswith(
            a + " "
        ):

            ratio = (
                len(a_words)
                /
                max(
                    1,
                    len(b_words)
                )
            )

            if ratio >= 0.45:
                return True


    if len(b_words) >= 4:

        if a.startswith(
            b + " "
        ):

            ratio = (
                len(b_words)
                /
                max(
                    1,
                    len(a_words)
                )
            )

            if ratio >= 0.45:
                return True


    return False


def _v509_choose_complete_title(
    first,
    second
):
    """
    Neu cung project, giu ban day du hon.
    """

    if not _v509_strict_same_project(
        first,
        second
    ):
        return first


    if _v4_word_count(
        second
    ) > _v4_word_count(
        first
    ):
        return second


    return first


def _v509_item_index_for_title(
    items,
    title
):
    position = _v508_title_position(
        items,
        title
    )


    if position is None:
        return None


    try:
        index = int(
            position[3]
        )

    except Exception:
        return None


    if not (
        0 <= index < len(items)
    ):
        return None


    return index


def _v509_complete_existing_titles(
    file_path,
    titles
):
    """
    Hoan thien title DA CO tu base/recovery.
    """

    items = _v46_layout_segments(
        file_path
    )

    result = []


    for title in titles:

        index = _v509_item_index_for_title(
            items,
            title
        )


        if index is None:

            result.append(
                title
            )

            continue


        completed = (
            _v508_join_title_continuation(
                items,
                index,
                title
            )
        )


        if (
            completed
            and _v509_strict_same_project(
                title,
                completed
            )
        ):

            result.append(
                _v509_choose_complete_title(
                    title,
                    completed
                )
            )

        else:

            result.append(
                title
            )


    return result


def _v509_remove_dated_descriptions(
    file_path,
    titles
):
    """
    Ap dung structural description guard
    cho ca title da nam trong BASE result.
    """

    items = _v46_layout_segments(
        file_path
    )

    result = []


    for title in titles:

        index = _v509_item_index_for_title(
            items,
            title
        )


        if (
            index is not None
            and _v508_dated_description_like(
                items,
                index
            )
        ):

            continue


        result.append(
            title
        )


    return result


def _v509_add_or_upgrade(
    result,
    candidate
):
    """
    Merge theo STRICT identity.
    """

    candidate = _v45_trim_title(
        candidate
    )


    if not candidate:
        return


    for i, old in enumerate(
        result
    ):

        if not _v509_strict_same_project(
            old,
            candidate
        ):
            continue


        result[i] = (
            _v509_choose_complete_title(
                old,
                candidate
            )
        )

        return


    result.append(
        candidate
    )


def _v509_strict_dedupe(
    titles
):
    result = []


    for title in titles:

        found = False


        for i, old in enumerate(
            result
        ):

            if not _v509_strict_same_project(
                old,
                title
            ):
                continue


            result[i] = (
                _v509_choose_complete_title(
                    old,
                    title
                )
            )

            found = True
            break


        if not found:

            result.append(
                title
            )


    return result


def extract_project_titles_v4(
    file_path,
    global_min_score=6
):
    """
    V5.0.9
    """

    # ---------------------------------------------
    # A. Lay precision result tu V5.0.7.
    #
    # Khong dung FINAL loose-dedupe cua V5.0.8
    # lam nen tang, vi no co the lam mat
    # cac project rieng biet.
    # ---------------------------------------------

    result = list(
        _extract_project_titles_v507(
            file_path,
            global_min_score=global_min_score
        )
    )


    # ---------------------------------------------
    # B. Loai description co structural evidence.
    # ---------------------------------------------

    result = (
        _v509_remove_dated_descriptions(
            file_path,
            result
        )
    )


    # ---------------------------------------------
    # C. Hoan thien title tu BASE.
    # ---------------------------------------------

    result = (
        _v509_complete_existing_titles(
            file_path,
            result
        )
    )


    # ---------------------------------------------
    # D. Same-row DATE recovery V5.0.8/9.
    # ---------------------------------------------

    recovered = (
        _v507_same_row_date_titles(
            file_path
        )
    )


    for candidate in recovered:

        if _v50_obvious_non_title(
            candidate
        ):
            continue


        if not _v45_quality_title(
            candidate
        ):
            continue


        _v509_add_or_upgrade(
            result,
            candidate
        )


    # ---------------------------------------------
    # E. Strict dedupe.
    # ---------------------------------------------

    result = (
        _v509_strict_dedupe(
            result
        )
    )


    # ---------------------------------------------
    # F. Source order.
    # ---------------------------------------------

    return _v508_sort_by_source(
        file_path,
        result
    )

# =========================================================
# V5_0_10_NON_DUPLICATE_CONTINUATION
# =========================================================
#
# Fix title da hoan chinh trong BASE nhung khi map
# ve layout lai tim thay continuation cua chinh no.
#
# Vi du tong quat:
#
#   BASE:
#       ABC DEF GHI
#
#   layout:
#       ABC DEF
#       GHI
#
# Khong duoc bien thanh:
#       ABC DEF GHI GHI
#
# Ho tro ca partial word overlap.
# KHONG hard-code title / filename.
# =========================================================


def _v510_norm_words(
    value
):
    raw = clean_display_text(
        value
    )

    if not raw:
        return []


    normalized = normalize_text(
        raw
    ).lower()


    return re.findall(
        r"[a-z0-9]+",
        normalized
    )


def _v510_merge_continuation(
    base_title,
    continuation
):
    """
    Noi continuation vao title nhung loai phan
    overlap giua suffix(base) va prefix(continuation).
    """

    base = clean_display_text(
        base_title
    )

    cont = _v502_clean_layout_text(
        continuation
    )


    if not base:
        return cont


    if not cont:
        return base


    base_words = _v510_norm_words(
        base
    )

    cont_words = _v510_norm_words(
        cont
    )


    if not base_words or not cont_words:

        return clean_display_text(
            base + " " + cont
        )


    # Tim overlap lon nhat:
    #
    # suffix(base) == prefix(cont)
    #
    max_overlap = min(
        len(base_words),
        len(cont_words)
    )

    overlap = 0


    for size in range(
        max_overlap,
        0,
        -1
    ):

        if (
            base_words[-size:]
            ==
            cont_words[:size]
        ):

            overlap = size
            break


    # Toan bo continuation da co o cuoi title.
    if overlap >= len(
        cont_words
    ):

        return base


    # Khong overlap.
    if overlap == 0:

        return clean_display_text(
            base + " " + cont
        )


    # Co partial overlap.
    #
    # Dung token hien thi goc de giu dau / viet hoa.
    display_words = cont.split()


    if overlap >= len(
        display_words
    ):

        return base


    remainder = " ".join(
        display_words[
            overlap:
        ]
    ).strip()


    if not remainder:

        return base


    return clean_display_text(
        base
        + " "
        + remainder
    )


def _v508_join_title_continuation(
    items,
    index,
    initial_title
):
    """
    V5.0.10 override.

    Ghe?p continuation nhung khong lap lai
    suffix da co trong title hien tai.
    """

    if not (
        0 <= index < len(items)
    ):
        return initial_title


    base_item = items[
        index
    ]

    base_page = int(
        base_item.get(
            "page",
            0
        )
    )

    base_top = float(
        base_item.get(
            "top",
            0
        )
    )

    base_x0 = float(
        base_item.get(
            "x0",
            0
        )
    )


    title = clean_display_text(
        initial_title
    )


    joined = 0


    for j in range(
        index + 1,
        min(
            len(items),
            index + 10
        )
    ):

        item = items[j]


        if int(
            item.get(
                "page",
                0
            )
        ) != base_page:
            break


        top = float(
            item.get(
                "top",
                0
            )
        )


        # Segment cung physical row voi title.
        if abs(
            top
            -
            base_top
        ) <= 3.5:

            continue


        if (
            top
            -
            base_top
            > 34
        ):

            break


        x0 = float(
            item.get(
                "x0",
                0
            )
        )


        if abs(
            x0
            -
            base_x0
        ) > 55:

            continue


        raw = clean_display_text(
            item.get(
                "text",
                ""
            )
        )


        if not _v508_short_title_continuation(
            raw
        ):

            continue


        old_title = title


        title = _v510_merge_continuation(
            title,
            raw
        )


        # Chi tinh la mot lan join neu title
        # thuc su duoc them noi dung moi.
        if (
            _v509_strict_project_key(
                title
            )
            !=
            _v509_strict_project_key(
                old_title
            )
        ):

            joined += 1


        if joined >= 2:
            break


    return _v45_trim_title(
        title
    )

# =========================================================
# V5_0_11_LABEL_AWARE_IDENTITY_AND_DATE_NOISE
# =========================================================
#
# Fix 1:
#
#   "Du an Iot: ABC"
#   "ABC"
#
# => cung mot project.
#
# Nhung:
#
#   "Du an ABC"
#
# khong co dau ":" thi KHONG tu dong cat.
#
#
# Fix 2:
#
# Khong ghep cac fragment thoi gian nhu:
#
#   T 4
#   Thang 4
#   Q 2
#
# vao project title.
#
# KHONG hard-code filename / project title.
# =========================================================


# Giu lai version V5.0.10 truoc khi override.
_v508_short_title_continuation_v510 = (
    _v508_short_title_continuation
)


def _v511_strip_project_label_prefix(
    value
):
    """
    Loai label tong quat nam TRUOC dau ":".

    Vi du:
        Du an IoT: ABC
        Project name: ABC
        Do an mon hoc: ABC

    Chi cat khi phan ben trai co hinh dang LABEL.
    """

    raw = clean_display_text(
        value
    )

    if not raw:
        return ""


    if ":" not in raw:
        return raw


    left, right = raw.split(
        ":",
        1
    )


    right = clean_display_text(
        right
    )


    if not right:
        return raw


    left_norm = normalize_text(
        left
    ).lower().strip()


    left_norm = re.sub(
        r"\s+",
        " ",
        left_norm
    )


    words = re.findall(
        r"[a-z0-9]+",
        left_norm
    )


    # Label phai ngan.
    if not (
        1 <= len(words) <= 6
    ):
        return raw


    label_prefixes = (
        "du an",
        "ten du an",
        "do an",
        "ten do an",
        "project",
        "project name",
        "project title",
    )


    is_label = any(
        left_norm == prefix
        or left_norm.startswith(
            prefix + " "
        )
        for prefix in label_prefixes
    )


    if not is_label:
        return raw


    return right


def _v511_layout_noise_continuation(
    value
):
    """
    Nhan dien cac fragment thoi gian ngan
    bi tach khoi layout PDF.

    Vi du tong quat:
        T 4
        T4
        Thang 4
        Month 4
        Q 2
        Quy 2
    """

    raw = clean_display_text(
        value
    )

    if not raw:
        return False


    n = normalize_text(
        raw
    ).lower().strip()


    # Bo dau gach / ky hieu o dau.
    n = re.sub(
        r"^[\s\-??:|]+",
        "",
        n
    )


    n = re.sub(
        r"\s+",
        " ",
        n
    ).strip()


    if not n:
        return False


    patterns = (
        r"(?:t|thang|month)\s*\.?\s*\d{1,2}",
        r"(?:q|quy|quarter)\s*\.?\s*\d{1,2}",
    )


    return any(
        re.fullmatch(
            pattern,
            n
        )
        is not None
        for pattern in patterns
    )


def _v508_short_title_continuation(
    value
):
    """
    V5.0.11 override.

    Bao ve logic continuation V5.0.10,
    chi chan fragment thoi gian/layout noise.
    """

    if _v511_layout_noise_continuation(
        value
    ):
        return False


    return (
        _v508_short_title_continuation_v510(
            value
        )
    )


def _v509_strict_project_key(
    value
):
    """
    V5.0.11 override.

    Identity bo qua project-label prefix
    truoc dau ":".
    """

    cleaned = (
        _v511_strip_project_label_prefix(
            value
        )
    )


    return _v504_match_key(
        cleaned
    )


def _v509_choose_complete_title(
    first,
    second
):
    """
    V5.0.11 override.

    Neu hai title la cung project:
    - bo label prefix
    - giu ban noi dung day du hon.
    """

    first_clean = (
        _v511_strip_project_label_prefix(
            first
        )
    )

    second_clean = (
        _v511_strip_project_label_prefix(
            second
        )
    )


    if not _v509_strict_same_project(
        first_clean,
        second_clean
    ):
        return first_clean


    first_count = _v4_word_count(
        first_clean
    )

    second_count = _v4_word_count(
        second_clean
    )


    if second_count > first_count:
        return second_clean


    return first_clean


def _v509_strict_dedupe(
    titles
):
    """
    V5.0.11 override.

    Dedupe sau khi da loai generic project-label.
    """

    result = []


    for title in titles:

        title = (
            _v511_strip_project_label_prefix(
                title
            )
        )


        if not title:
            continue


        found = False


        for i, old in enumerate(
            result
        ):

            if not _v509_strict_same_project(
                old,
                title
            ):
                continue


            result[i] = (
                _v509_choose_complete_title(
                    old,
                    title
                )
            )

            found = True
            break


        if not found:

            result.append(
                title
            )


    return result


def _v508_title_position(
    items,
    title
):
    """
    V5.0.11 override.

    Khi sap xep theo source order,
    cung bo project-label de title da clean
    van tim duoc vi tri trong PDF.
    """

    title_display = (
        _v511_strip_project_label_prefix(
            title
        )
    )

    title_key = _v504_match_key(
        title_display
    )


    best = None


    for i, item in enumerate(
        items
    ):

        raw = clean_display_text(
            item.get(
                "text",
                ""
            )
        )

        if not raw:
            continue


        raw_display = (
            _v511_strip_project_label_prefix(
                raw
            )
        )


        matched = False


        try:

            matched = (
                _v50_title_matches_item(
                    title_display,
                    raw_display
                )
            )

        except Exception:

            matched = False


        if not matched:

            raw_key = _v504_match_key(
                raw_display
            )


            if (
                title_key
                and raw_key
            ):

                if title_key == raw_key:

                    matched = True

                elif (
                    len(
                        raw_key.split()
                    ) >= 3
                    and title_key.startswith(
                        raw_key + " "
                    )
                ):

                    matched = True

                elif (
                    len(
                        title_key.split()
                    ) >= 3
                    and raw_key.startswith(
                        title_key + " "
                    )
                ):

                    matched = True


        if not matched:
            continue


        position = (
            int(
                item.get(
                    "page",
                    9999
                )
            ),
            float(
                item.get(
                    "top",
                    999999
                )
            ),
            float(
                item.get(
                    "x0",
                    999999
                )
            ),
            i,
        )


        if (
            best is None
            or position < best
        ):
            best = position


    return best

# =========================================================
# V5_0_12_TIME_FRAGMENT_TOKEN_GUARD
# =========================================================
#
# Fix robust cho cac fragment layout:
#
#   ? T 4
#   - T4
#   T 4
#   Thang 4
#   Q 2
#   Quy 2
#
# Khong phu thuoc ky tu dash / spacing cu the.
# =========================================================


def _v511_layout_noise_continuation(
    value
):
    """
    V5.0.12 override.

    Token-based thay vi regex full-string.
    """

    raw = clean_display_text(
        value
    )

    if not raw:
        return False


    n = normalize_text(
        raw
    ).lower()


    # Bien moi ky tu khong phai chu/so
    # thanh space.
    n = re.sub(
        r"[^a-z0-9]+",
        " ",
        n
    )


    n = re.sub(
        r"\s+",
        " ",
        n
    ).strip()


    if not n:
        return False


    tokens = n.split()


    # ---------------------------------------------
    # T 4 / T4
    # ---------------------------------------------

    if len(tokens) == 2:

        if (
            tokens[0] in {
                "t",
                "thang",
                "month",
                "q",
                "quy",
                "quarter",
            }
            and tokens[1].isdigit()
        ):

            number = int(
                tokens[1]
            )

            if tokens[0] in {
                "t",
                "thang",
                "month",
            }:

                return (
                    1 <= number <= 12
                )


            if tokens[0] in {
                "q",
                "quy",
                "quarter",
            }:

                return (
                    1 <= number <= 4
                )


    # ---------------------------------------------
    # T4 / Q2
    # ---------------------------------------------

    if len(tokens) == 1:

        token = tokens[0]


        m = re.fullmatch(
            r"t(\d{1,2})",
            token
        )

        if m:

            number = int(
                m.group(1)
            )

            return (
                1 <= number <= 12
            )


        m = re.fullmatch(
            r"q(\d)",
            token
        )

        if m:

            number = int(
                m.group(1)
            )

            return (
                1 <= number <= 4
            )


    return False
