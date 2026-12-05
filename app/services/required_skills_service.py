"""Lớp giải thích kỹ năng bắt buộc, độc lập với điểm Matching đã lưu.

Chỉ SELECT qua cursor của caller; không mở connection, chạy parser, ghi dữ
liệu hoặc thay đổi tiêu chí gợi ý. Caller phải kiểm tra quyền CV/việc làm
trước khi truyền các ID vào service.
"""

import json
import re
import unicodedata
from functools import lru_cache


_OPTIONAL_CLAUSE = re.compile(
    r"\b(?:uu tien|khuyen khich|loi the|nice to have|preferred|prefer|"
    r"optional|advantage|khong bat buoc|khong yeu cau|khong can|khong doi hoi|not required|"
    r"not mandatory|not necessary)\b"
)
_REQUIRED_HEADING = re.compile(r"\b(?:bat buoc|yeu cau|must have|required skills)\b")
_NO_MANDATORY_REQUIREMENTS = re.compile(
    r"(?:khong(?: co)? yeu cau(?: ve)? ky nang(?: bat buoc| cu the)?|"
    r"khong co ky nang bat buoc|khong bat buoc ky nang|"
    r"no (?:required|mandatory) skills)[.!]?"
)
_ALTERNATIVE_REQUIREMENTS = re.compile(r"\b(?:hoac|or)\b")


def _normalize(value):
    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    text = text.replace("đ", "d")
    text = "".join(
        char for char in unicodedata.normalize("NFD", text)
        if not unicodedata.combining(char)
    )
    return re.sub(r"\s+", " ", text).strip()


def _unique_names(values):
    result = []
    seen = set()
    for value in values or ():
        if not isinstance(value, str) or not value.strip():
            continue
        value = value.strip()
        normalized = _normalize(value)
        if normalized not in seen:
            result.append(value)
            seen.add(normalized)
    return result


def _symbol_variant(left, right):
    """Không ghép một tên ngôn ngữ với biến thể +/# của cùng tên đó."""
    left, right = _normalize(left), _normalize(right)
    left_base, right_base = left.rstrip("+#"), right.rstrip("+#")
    return left != right and left_base == right_base


def _equivalent(left, right, alias_groups):
    left, right = _normalize(left), _normalize(right)
    if not left or not right or _symbol_variant(left, right):
        return False
    if left == right:
        return True
    return any(left in group and right in group for group in alias_groups)


def _normalized_groups(alias_groups):
    groups = []
    for group in alias_groups or ():
        merged = {
            _normalize(value) for value in group
            if isinstance(value, str) and value.strip()
        }
        separate = []
        for previous in groups:
            if merged & previous:
                merged |= previous
            else:
                separate.append(previous)
        # Một nhóm mới có thể nối hai nhóm cũ; lặp cho đến khi ổn định.
        while any(merged & previous for previous in separate):
            remaining = []
            for previous in separate:
                if merged & previous:
                    merged |= previous
                else:
                    remaining.append(previous)
            separate = remaining
        if merged:
            separate.append(merged)
        groups = separate
    return groups


@lru_cache(maxsize=8192)
def _skill_pattern(normalized_skill):
    # +/# là thành phần của tên công nghệ, không phải ranh giới từ. Cách
    # này áp dụng chung cho tên kỹ năng, không chỉ một bộ dữ liệu thử.
    return re.compile(r"(?<![\w+#])" + re.escape(normalized_skill) + r"(?![\w+#])")


def _extract_skills(text, vocabulary, alias_groups):
    groups = _normalized_groups(alias_groups)
    normalized_text = _normalize(text)
    matches = []
    for name in _unique_names(vocabulary):
        variants = [name]
        normalized = _normalize(name)
        for group in groups:
            if normalized in group:
                variants.extend(
                    alias for alias in sorted(group)
                    if not _symbol_variant(alias, name)
                )
        spans = {
            match.span() for variant in variants
            for match in _skill_pattern(_normalize(variant)).finditer(normalized_text)
        }
        if spans:
            matches.append((name, spans))
    independent_matches = []
    for name, spans in matches:
        # Không biến một tên công nghệ dài thành nhiều yêu cầu do các tên
        # ngắn nằm bên trong nó. Nếu tên ngắn xuất hiện riêng, vẫn giữ lại.
        independent_spans = [
            (start, end) for start, end in spans
            if not any(
                long_start <= start and end <= long_end
                and long_end - long_start > end - start
                for other_name, other_spans in matches if other_name != name
                for long_start, long_end in other_spans
            )
        ]
        if independent_spans:
            independent_matches.append((name, min(independent_spans)))
    independent_matches.sort(key=lambda item: item[1])
    result = []
    for name, _span in independent_matches:
        if not any(
            _equivalent(name, existing, groups) for existing in result
        ):
            result.append(name)
    return result


def extract_required_skills(requirements, *, vocabulary, alias_groups=()):
    """Chỉ đọc trường YeuCau; không sử dụng tiêu đề/mô tả hoặc JSON JD tổng hợp.

    Trả (danh sách, đã xác định được yêu cầu hay chưa). Văn bản không rỗng
    nhưng không nhận diện được kỹ năng giữ trạng thái chưa đủ dữ liệu.
    Dòng/mệnh đề có từ ưu tiên hoặc phủ định không được coi là bắt buộc.
    """
    if requirements is None or (isinstance(requirements, str) and not requirements.strip()):
        return [], True
    if not isinstance(requirements, str):
        return [], False
    required = []
    recognized = False
    ambiguous = False
    optional_section = False
    explicit_none = False
    for clause in re.split(r"[\r\n;]+", requirements):
        normalized = _normalize(clause)
        if _NO_MANDATORY_REQUIREMENTS.fullmatch(normalized):
            explicit_none = True
            recognized = True
            continue
        found = _extract_skills(clause, vocabulary, alias_groups)
        recognized = recognized or bool(found)
        optional = _OPTIONAL_CLAUSE.search(normalized)
        if not optional and _REQUIRED_HEADING.search(normalized):
            optional_section = False
        if not found and normalized.endswith(":"):
            if optional:
                optional_section = True
            elif _REQUIRED_HEADING.search(normalized):
                optional_section = False
        if optional:
            # Không kết luận "không có yêu cầu" cho mệnh đề trộn lẫn
            # yêu cầu/ưu tiên. Khi không xác định được phạm vi, giữ trung
            # tính thay vì báo thiếu hoặc đạt sai.
            before = _extract_skills(normalized[:optional.start()], vocabulary, alias_groups)
            after = _extract_skills(normalized[optional.end():], vocabulary, alias_groups)
            prefix = normalized[:optional.start()]
            ambiguous = ambiguous or bool(before and (after or "," in prefix or "(" in prefix))
        elif not optional_section:
            if len(found) > 1 and _ALTERNATIVE_REQUIREMENTS.search(normalized):
                ambiguous = True
            required.extend(found)
    groups = _normalized_groups(alias_groups)
    result = []
    for skill in required:
        if not any(_equivalent(skill, existing, groups) for existing in result):
            result.append(skill)
    if explicit_none and result:
        ambiguous = True
    return result, recognized and not ambiguous


def assess_required_skills(
    required_skills, cv_skills, *, requirements_known=True, cv_known=True,
    requirement_source="YEU_CAU", cv_source=None, alias_groups=(),
):
    """So khớp chính xác/tên tương đương; không dùng substring hoặc điểm số."""
    groups = _normalized_groups(alias_groups)
    required = []
    for skill in _unique_names(required_skills):
        if not any(_equivalent(skill, previous, groups) for previous in required):
            required.append(skill)
    result = {
        "KyNangBatBuoc": required,
        "KyNangBatBuocDaDapUng": [],
        "KyNangBatBuocConThieu": [],
        "TongKyNangBatBuoc": len(required) if requirements_known else None,
        "SoKyNangDaDapUng": None,
        "SoKyNangConThieu": None,
        "DaDapUngDayDuKyNangBatBuoc": None,
        "TrangThai": "CHUA_DU_DU_LIEU",
        "NguonKyNangBatBuoc": requirement_source,
        "NguonKyNangCV": cv_source,
    }
    if not requirements_known:
        return result
    if not required:
        result.update({
            "TrangThai": "KHONG_CO_YEU_CAU_BAT_BUOC",
            "SoKyNangDaDapUng": 0,
            "SoKyNangConThieu": 0,
        })
        return result
    if not cv_known:
        return result
    known_cv_skills = _unique_names(cv_skills)
    matched = [
        skill for skill in required
        if any(_equivalent(skill, cv_skill, groups) for cv_skill in known_cv_skills)
    ]
    missing = [skill for skill in required if skill not in matched]
    result.update({
        "KyNangBatBuocDaDapUng": matched,
        "KyNangBatBuocConThieu": missing,
        "SoKyNangDaDapUng": len(matched),
        "SoKyNangConThieu": len(missing),
        "DaDapUngDayDuKyNangBatBuoc": not missing,
        "TrangThai": "THIEU_KY_NANG" if missing else "DAP_UNG_DAY_DU",
    })
    return result


def unavailable_required_skill_assessment():
    """Kết quả trung tính khi caller không thể tải dữ liệu giải thích."""
    return assess_required_skills(
        [], [], requirements_known=False, cv_known=False,
        requirement_source="KHONG_XAC_DINH",
    )


def _read_cv_skills(raw_json, extracted_text, vocabulary, alias_groups):
    try:
        parsed = json.loads(raw_json) if isinstance(raw_json, str) else raw_json
    except (TypeError, ValueError, UnicodeError):
        parsed = None
    if isinstance(parsed, dict):
        skills = parsed.get("KyNang")
        if isinstance(skills, list) and all(isinstance(skill, str) for skill in skills):
            # [] là dữ liệu phân tích hợp lệ không nhận diện kỹ năng nào,
            # không đồng nghĩa với thiếu bản phân tích.
            return _unique_names(skills), True, "PHAN_TICH_CV"
    if isinstance(extracted_text, str) and extracted_text.strip():
        return (
            _extract_skills(extracted_text, vocabulary, alias_groups),
            True,
            "NOI_DUNG_TRICH_XUAT",
        )
    return [], False, None


def get_required_skill_assessments(cursor, viec_lam_id, cv_ids):
    """Enrich nhiều CV của một tin bằng SELECT theo lô, không có N+1.

    Không nhận hoặc xử lý quyền từ client. Các CVID phải được caller lấy
    từ danh sách/hồ sơ đã qua kiểm tra quyền và điều kiện gợi ý hiện có.
    """
    ids = list(dict.fromkeys(cv_ids))
    if not ids:
        return {}

    # Chỉ tái sử dụng dữ liệu từ điển; không gọi parser hay Matching engine.
    # Route hiện tại đã import các module này cho nghiệp vụ Matching.
    from ai.cv_ai_parser import KY_NANG
    from ai.matching_engine import NHOM_KY_NANG_TUONG_DUONG

    cursor.execute("SELECT YeuCau FROM ViecLam WHERE ViecLamID = ?", (viec_lam_id,))
    job = cursor.fetchone()
    if job is None:
        return {cvid: unavailable_required_skill_assessment() for cvid in ids}
    cursor.execute("""
        SELECT KN.TenKyNang, VLK.BatBuoc
        FROM ViecLam_KyNang VLK
        INNER JOIN KyNang KN ON KN.KyNangID = VLK.KyNangID
        WHERE VLK.ViecLamID = ?
        ORDER BY VLK.KyNangID
    """, (viec_lam_id,))
    structured = cursor.fetchall()
    cursor.execute("""
        SELECT KN.TenKyNang, TDN.TuDongNghia
        FROM KyNang KN
        LEFT JOIN KyNang_TuDongNghia TDN ON TDN.KyNangID = KN.KyNangID
        ORDER BY KN.KyNangID, TDN.TuDongNghiaID
    """)
    dictionary_rows = cursor.fetchall()
    vocabulary = _unique_names([row[0] for row in dictionary_rows] + list(KY_NANG))
    alias_groups = list(NHOM_KY_NANG_TUONG_DUONG)
    for canonical, alias in dictionary_rows:
        if isinstance(canonical, str) and isinstance(alias, str) and alias.strip():
            if not _symbol_variant(canonical, alias):
                alias_groups.append({canonical, alias})

    if structured:
        required = [row[0] for row in structured if row[1] == 1]
        requirements_known = all(
            isinstance(row[0], str) and bool(row[0].strip()) and row[1] in (0, 1)
            for row in structured
        )
        requirement_source = "VIEC_LAM_KY_NANG"
    else:
        required, requirements_known = extract_required_skills(
            job[0], vocabulary=vocabulary, alias_groups=alias_groups,
        )
        requirement_source = "YEU_CAU"

    result = {}
    # SQL Server giới hạn 2100 parameters; số query tăng theo lô lớn, không
    # theo từng CV. Hai endpoint hiện tại thường chỉ cần một lô.
    for offset in range(0, len(ids), 1000):
        batch = ids[offset:offset + 1000]
        placeholders = ", ".join("?" for _ in batch)
        cursor.execute("""
            SELECT CV.CVID, CV.NoiDungTrichXuat, PTCV.KetQuaJSON
            FROM CV
            OUTER APPLY (
                SELECT TOP 1 P.KetQuaJSON
                FROM PhanTichCV P
                WHERE P.CVID = CV.CVID
                ORDER BY P.ThoiGianPhanTich DESC, P.PhanTichCVID DESC
            ) PTCV
            WHERE CV.CVID IN (""" + placeholders + ")", tuple(batch))
        for cvid, extracted_text, raw_json in cursor.fetchall():
            cv_skills, cv_known, cv_source = _read_cv_skills(
                raw_json, extracted_text, vocabulary, alias_groups,
            )
            result[cvid] = assess_required_skills(
                required, cv_skills, requirements_known=requirements_known,
                cv_known=cv_known, requirement_source=requirement_source,
                cv_source=cv_source, alias_groups=alias_groups,
            )
    for cvid in ids:
        if cvid not in result:
            result[cvid] = assess_required_skills(
                required, [], requirements_known=requirements_known,
                cv_known=False, requirement_source=requirement_source,
            )
    return result
