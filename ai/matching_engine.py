import re

from ai.cv_ai_parser import text_tim_kiem
from ai.matching_policy import TRONG_SO5 as TRONG_SO, current_scoring_policy


# =========================================================
# 1. TRỌNG SỐ MATCHING
# =========================================================

# Imported from the versioned policy shared by all callers of this engine.


# =========================================================
# 2. NHÓM KỸ NĂNG TƯƠNG ĐƯƠNG
# =========================================================

NHOM_KY_NANG_TUONG_DUONG = [
    {
        "hệ thống nhúng",
        "lập trình nhúng",
        "embedded system",
        "embedded systems",
    },

    {
        "node.js",
        "nodejs",
    },

    {
        "react.js",
        "reactjs",
        "react",
    },

    {
        "vue.js",
        "vuejs",
        "vue",
    },

    {
        "express.js",
        "expressjs",
        "express",
    },
]


# =========================================================
# 3. CHUẨN HÓA TEXT
# =========================================================

def _norm(value):
    return text_tim_kiem(
        str(value or "")
    )


# =========================================================
# 4. KIỂM TRA NHÓM KỸ NĂNG TƯƠNG ĐƯƠNG
# =========================================================

def _cung_nhom_ky_nang(skill_a, skill_b):
    a = _norm(skill_a)
    b = _norm(skill_b)

    if not a or not b:
        return False

    for group in NHOM_KY_NANG_TUONG_DUONG:

        group_norm = {
            _norm(item)
            for item in group
        }

        if a in group_norm and b in group_norm:
            return True

    return False


# =========================================================
# 5. SO KHỚP MỘT KỸ NĂNG
# =========================================================

def ky_nang_phu_hop(cv_skill, jd_skill):

    cv_norm = _norm(cv_skill)
    jd_norm = _norm(jd_skill)

    if not cv_norm or not jd_norm:
        return False

    # Trùng chính xác
    if cv_norm == jd_norm:
        return True

    # Thuộc nhóm tương đương
    if _cung_nhom_ky_nang(
        cv_skill,
        jd_skill
    ):
        return True

    # JD yêu cầu kỹ năng tổng quát,
    # CV có công nghệ cụ thể hơn.
    #
    # Ví dụ:
    # JD: SQL
    # CV: SQL Server
    if len(jd_norm.split()) == 1:
        if jd_norm in cv_norm.split():
            return True

    return False


# =========================================================
# 6. TÌM KỸ NĂNG PHÙ HỢP / THIẾU
# =========================================================

def tim_ky_nang_cv_phu_hop(
    cv_skills,
    jd_skills
):

    phu_hop = []
    thieu = []

    cv_skills = _ky_nang_khong_trung(cv_skills)
    jd_skills = _ky_nang_khong_trung(jd_skills)

    for jd_skill in jd_skills:

        found = False

        for cv_skill in cv_skills:

            if ky_nang_phu_hop(
                cv_skill,
                jd_skill
            ):
                found = True
                break

        if found:
            phu_hop.append(jd_skill)
        else:
            thieu.append(jd_skill)

    return phu_hop, thieu


def _ky_nang_khong_trung(skills):
    """Count exact/established aliases once, preserving the first display name.

    Use equivalence groups, not the broader directional skill matcher: SQL
    and SQL Server are not automatically the same requirement, nor are C,
    C++ and C#.
    """
    result = []
    for skill in skills or []:
        if any(_norm(skill) == _norm(existing)
               or _cung_nhom_ky_nang(skill, existing) for existing in result):
            continue
        result.append(skill)
    return result


# =========================================================
# 7. ĐIỂM KỸ NĂNG
# =========================================================

def tinh_diem_ky_nang(
    cv_skills,
    jd_skills,
    trong_so
):

    jd_skills = _ky_nang_khong_trung(jd_skills)

    # JD không có yêu cầu này
    # => không cộng điểm miễn phí.
    if not jd_skills:
        return 0.0, [], []

    phu_hop, thieu = (
        tim_ky_nang_cv_phu_hop(
            cv_skills,
            jd_skills
        )
    )

    ty_le = (
        len(phu_hop)
        / len(jd_skills)
    )

    diem = (
        ty_le
        * trong_so
    )

    return diem, phu_hop, thieu


# =========================================================
# 8. ĐIỂM KINH NGHIỆM
# =========================================================

def tinh_diem_kinh_nghiem(
    cv_years,
    jd_years
):

    weight = TRONG_SO["KinhNghiem"]

    try:
        cv_years = float(
            cv_years or 0
        )
    except (TypeError, ValueError):
        cv_years = 0.0

    try:
        jd_years = float(
            jd_years or 0
        )
    except (TypeError, ValueError):
        jd_years = 0.0

    # JD không yêu cầu kinh nghiệm
    if jd_years <= 0:
        return 0.0

    if cv_years >= jd_years:
        return float(weight)

    ratio = (
        cv_years
        / jd_years
    )

    return (
        ratio
        * weight
    )


# =========================================================
# 9. ĐIỂM NGÀNH NGHỀ
# =========================================================

def tinh_diem_nganh(
    cv_nganh,
    jd_nganh
):

    weight = TRONG_SO["NganhNghe"]

    # JD không xác định ngành
    if not jd_nganh:
        return 0.0

    if not cv_nganh:
        return 0.0

    if (
        _norm(cv_nganh)
        == _norm(jd_nganh)
    ):
        return float(weight)

    return 0.0


# =========================================================
# 10. BẬC HỌC VẤN
# =========================================================

def _bac_hoc_van(value):

    norm = _norm(value)

    if not norm:
        return 0

    if any(
        x in norm
        for x in [
            "thac si",
            "master",
        ]
    ):
        return 3

    if any(
        x in norm
        for x in [
            "dai hoc",
            "cu nhan",
            "bachelor",
            "university",
        ]
    ):
        return 2

    if any(
        x in norm
        for x in [
            "cao dang",
            "college",
        ]
    ):
        return 1

    return 0


def _hoc_van_to_text(value):

    if value is None:
        return ""

    if isinstance(value, dict):

        return " ".join(
            str(item or "")
            for item in value.values()
        )

    if isinstance(
        value,
        (list, tuple, set)
    ):

        return " ".join(
            _hoc_van_to_text(item)
            for item in value
        )

    return str(value)


# =========================================================
# 11. ĐIỂM HỌC VẤN
# =========================================================

def tinh_diem_hoc_van(
    cv_hoc_van,
    jd_hoc_van,
    *,
    requires_graduation=False
):

    weight = TRONG_SO["HocVan"]

    # JD không yêu cầu học vấn
    if not jd_hoc_van:
        return 0.0

    jd_rank = _bac_hoc_van(
        jd_hoc_van
    )

    cv_text = _hoc_van_to_text(
        cv_hoc_van
    )

    cv_rank = _bac_hoc_van(
        cv_text
    )

    if requires_graduation:
        # An institution name alone establishes no completed qualification.
        # Preserve explicit degree claims, unless qualified as ongoing/negated.
        status = (cv_hoc_van.get("TrangThaiTotNghiep")
                  if isinstance(cv_hoc_van, dict) else None)
        if status in {"DANG_HOC", "CHUA_TOT_NGHIEP"}:
            return 0.0
        if status != "DA_TOT_NGHIEP":
            degree = (cv_hoc_van.get("TrinhDo")
                      if isinstance(cv_hoc_van, dict) else cv_hoc_van)
            evidence = _norm(degree)
            if (re.search(r'\b(?:pursuing|student|in progress|expected|'
                          r'chua tot nghiep|not (?:yet )?graduated|sinh vien|dang hoc)\b',
                          _norm(cv_text))
                    or not re.search(r'\b(?:bachelor|master|phd|doctorate|'
                                     r'cu nhan|thac si|tien si|bang dai hoc|'
                                     r'college diploma|associate degree)\b', evidence)):
                return 0.0
            # Use the actual claimed qualification, not a higher-ranked school
            # name, major, or unrelated value in the education mapping.
            cv_rank = _bac_hoc_van(degree)

    # Không xác định được bậc JD
    if jd_rank <= 0:
        return 0.0

    if cv_rank >= jd_rank:
        return float(weight)

    return 0.0


# =========================================================
# 12. ĐIỂM CHỨNG CHỈ
# =========================================================

def tinh_diem_chung_chi(
    cv_certificates,
    jd_certificates
):

    weight = TRONG_SO["ChungChi"]

    jd_certificates = (
        jd_certificates or []
    )

    cv_certificates = (
        cv_certificates or []
    )

    # JD không yêu cầu chứng chỉ
    if not jd_certificates:
        return 0.0, [], []

    cv_norms = {
        _norm(item)
        for item in cv_certificates
    }

    phu_hop = []
    thieu = []

    for cert in jd_certificates:

        if _norm(cert) in cv_norms:
            phu_hop.append(cert)
        else:
            thieu.append(cert)

    diem = (
        len(phu_hop)
        / len(jd_certificates)
        * weight
    )

    return diem, phu_hop, thieu


# =========================================================
# 13. TÍNH TỔNG TRỌNG SỐ THỰC SỰ ÁP DỤNG
# =========================================================

def tinh_tong_trong_so_ap_dung(
    jd_data
):

    total = 0.0

    if jd_data.get(
        "KyNangBatBuoc"
    ):
        total += TRONG_SO[
            "KyNangBatBuoc"
        ]

    try:
        jd_years = float(
            jd_data.get(
                "KinhNghiemToiThieu",
                0
            ) or 0
        )
    except (TypeError, ValueError):
        jd_years = 0.0

    if jd_years > 0:
        total += TRONG_SO[
            "KinhNghiem"
        ]

    if jd_data.get(
        "NganhNghe"
    ):
        total += TRONG_SO[
            "NganhNghe"
        ]

    if jd_data.get(
        "HocVan"
    ):
        total += TRONG_SO[
            "HocVan"
        ]

    if jd_data.get(
        "ChungChi"
    ):
        total += TRONG_SO[
            "ChungChi"
        ]

    return total


# =========================================================
# 14. MATCHING CV - JD
# =========================================================

def _tieu_chi_chua_danh_gia(declared, cv_certificates, missing_certificates,
                           cv_education, jd_education, requires_graduation):
    """Explain known assessment limits without changing any numeric score."""
    result = []
    if isinstance(declared, list):
        for item in declared:
            if isinstance(item, dict) and all(
                    isinstance(item.get(key), str) and item[key].strip()
                    for key in ('TieuChi', 'LyDo', 'YeuCau')):
                result.append({key: item[key] for key in ('TieuChi', 'LyDo', 'YeuCau')})
    # These names are related, but equivalence is not established. In
    # particular, do not award generic VMware points for a different track.
    cv_names = {_norm(value) for value in (cv_certificates or [])}
    itil = {_norm('ITIL Foundation'), _norm('ITIL Foundation Certified')}
    vmware = _norm('VMware Certified Professional')
    for title in missing_certificates:
        required = _norm(title)
        ambiguous = ((required in itil and bool(cv_names & itil)) or any(
            (required == vmware and name.startswith(vmware + ' '))
            or (name == vmware and required.startswith(vmware + ' '))
            for name in cv_names))
        if ambiguous:
            result.append({'TieuChi': 'ChungChi',
                           'LyDo': 'CHUA_XAC_MINH_TUONG_DUONG_CHUNG_CHI',
                           'YeuCau': str(title)})
    if (requires_graduation and isinstance(cv_education, dict) and cv_education
            and not cv_education.get('TrangThaiTotNghiep')
            and not cv_education.get('TrinhDo')):
        result.append({'TieuChi': 'HocVan', 'LyDo': 'CHUA_CO_BANG_CHUNG_TOT_NGHIEP',
                       'YeuCau': str(jd_education or '')})
    unique = []
    for item in result:
        if item not in unique:
            unique.append(item)
    return unique


def _chi_tiet_chinh_sach(cv_data, jd_data, contributions):
    """Explain absence separately from a measured zero; do not alter scoring."""
    try:
        experience_applies = float(jd_data.get("KinhNghiemToiThieu") or 0) > 0
    except (TypeError, ValueError):
        experience_applies = False
    applicability = {
        "KyNangBatBuoc": bool(jd_data.get("KyNangBatBuoc")),
        "KinhNghiem": experience_applies,
        "NganhNghe": bool(jd_data.get("NganhNghe")),
        "HocVan": bool(jd_data.get("HocVan")),
        "ChungChi": bool(jd_data.get("ChungChi")),
    }
    cv_keys = {"KyNangBatBuoc": "KyNang", "KinhNghiem": "KinhNghiemNam",
               "NganhNghe": "NganhPhuHopNhat", "HocVan": "HocVan",
               "ChungChi": "ChungChi"}
    details = {}
    for criterion, weight in TRONG_SO.items():
        value = cv_data.get(cv_keys[criterion])
        missing = value is None or value == ""
        if criterion in {"HocVan", "NganhNghe"} and not value:
            missing = True
        if not applicability[criterion]:
            status, reason, percent = ("NOT_APPLICABLE",
                                      "JD_REQUIREMENT_NOT_APPLICABLE", None)
        elif missing:
            status, reason, percent = ("CV_DATA_MISSING",
                                      "CV_INFORMATION_MISSING", None)
        else:
            status, reason = "SCORED", "CRITERION_SCORED"
            percent = contributions[criterion] / weight * 100
        details[criterion] = {
            "Percent": percent, "Weight": weight,
            "RawContribution": contributions[criterion],
            "Status": status, "Reason": reason,
        }
    return details


def tinh_matching(
    cv_data,
    jd_data
):

    cv_skills = cv_data.get(
        "KyNang",
        []
    )

    jd_required = jd_data.get(
        "KyNangBatBuoc",
        []
    )

    # -----------------------------------------------------
    # Kỹ năng bắt buộc
    # -----------------------------------------------------

    (
        diem_required,
        required_match,
        required_missing
    ) = tinh_diem_ky_nang(
        cv_skills,
        jd_required,
        TRONG_SO[
            "KyNangBatBuoc"
        ]
    )

    # -----------------------------------------------------
    # Kinh nghiệm
    # -----------------------------------------------------

    diem_exp = (
        tinh_diem_kinh_nghiem(
            cv_data.get(
                "KinhNghiemNam",
                0
            ),
            jd_data.get(
                "KinhNghiemToiThieu",
                0
            )
        )
    )

    # -----------------------------------------------------
    # Ngành nghề
    # -----------------------------------------------------

    diem_nganh = (
        tinh_diem_nganh(
            cv_data.get(
                "NganhPhuHopNhat"
            ),
            jd_data.get(
                "NganhNghe"
            )
        )
    )

    # -----------------------------------------------------
    # Học vấn
    # -----------------------------------------------------

    diem_hoc_van = (
        tinh_diem_hoc_van(
            cv_data.get(
                "HocVan"
            ),
            jd_data.get(
                "HocVan"
            ),
            requires_graduation=jd_data.get("YeuCauTotNghiep", False)
        )
    )

    # -----------------------------------------------------
    # Chứng chỉ
    # -----------------------------------------------------

    (
        diem_cert,
        cert_match,
        cert_missing
    ) = tinh_diem_chung_chi(
        cv_data.get(
            "ChungChi"
        ),
        jd_data.get(
            "ChungChi"
        )
    )

    # -----------------------------------------------------
    # Tổng điểm thô
    # -----------------------------------------------------

    tong_diem_tho = (
        diem_required
        + diem_exp
        + diem_nganh
        + diem_hoc_van
        + diem_cert
    )

    # -----------------------------------------------------
    # Tổng trọng số thực sự áp dụng
    # -----------------------------------------------------

    tong_trong_so = (
        tinh_tong_trong_so_ap_dung(
            jd_data
        )
    )

    # -----------------------------------------------------
    # Chuẩn hóa về thang 100
    # -----------------------------------------------------

    if tong_trong_so > 0:

        diem_phu_hop = (
            tong_diem_tho
            / tong_trong_so
            * 100
        )

    else:
        diem_phu_hop = 0.0

    diem_phu_hop = round(
        min(
            100.0,
            diem_phu_hop
        ),
        1
    )

    # -----------------------------------------------------
    # Kết quả
    # -----------------------------------------------------

    unassessed = _tieu_chi_chua_danh_gia(
        jd_data.get('TieuChiChuaDanhGia', []), cv_data.get('ChungChi'),
        cert_missing, cv_data.get('HocVan'), jd_data.get('HocVan'),
        jd_data.get('YeuCauTotNghiep', False))

    return {
        "ScoringPolicy": current_scoring_policy(),
        "ScoreStatus": ("SCORED" if tong_trong_so > 0
                        else "NO_APPLICABLE_CRITERIA"),
        "ScoringDetails": _chi_tiet_chinh_sach(cv_data, jd_data, {
            "KyNangBatBuoc": diem_required, "KinhNghiem": diem_exp,
            "NganhNghe": diem_nganh, "HocVan": diem_hoc_van,
            "ChungChi": diem_cert,
        }),
        "TrangThaiDanhGia": ('CHUA_DANH_GIA_DAY_DU' if unassessed
                             else 'DA_DANH_GIA_CAC_TIEU_CHI_NHAN_DIEN'),
        "CanhBaoDanhGia": 'Chưa đánh giá đầy đủ' if unassessed else None,
        "TieuChiChuaDanhGia": unassessed,
        "DiemPhuHop":
            diem_phu_hop,

        "TongDiemTho":
            round(
                tong_diem_tho,
                1
            ),

        "TongTrongSoApDung":
            round(
                tong_trong_so,
                1
            ),

        "ChiTietDiem": {
            "KyNangBatBuoc":
                round(
                    diem_required,
                    1
                ),

            "KinhNghiem":
                round(
                    diem_exp,
                    1
                ),

            "NganhNghe":
                round(
                    diem_nganh,
                    1
                ),

            "HocVan":
                round(
                    diem_hoc_van,
                    1
                ),

            "ChungChi":
                round(
                    diem_cert,
                    1
                ),
        },

        "KyNangBatBuocPhuHop":
            required_match,

        "KyNangBatBuocThieu":
            required_missing,

        "KyNangUuTienPhuHop":
            [],

        "KyNangUuTienThieu":
            [],

        "ChungChiPhuHop":
            cert_match,

        "ChungChiThieu":
            cert_missing,

        "KinhNghiemCV":
            cv_data.get(
                "KinhNghiemNam",
                0
            ),

        "KinhNghiemYeuCau":
            jd_data.get(
                "KinhNghiemToiThieu",
                0
            ),

        "NganhCV":
            cv_data.get(
                "NganhPhuHopNhat"
            ),

        "NganhJD":
            jd_data.get(
                "NganhNghe"
            ),
    }
