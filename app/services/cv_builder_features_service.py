"""Project explicit online-form data into the existing Matching contract.

This is user input, not a Parser snapshot or an assessment of Parser accuracy.
Only the existing pure skill/date rules are reused; scoring is unchanged.
"""
import copy
import re
from datetime import date


def _period(record):
    start, end = record.get("start"), record.get("end")
    if record.get("current"):
        end = "Hiện tại"
    return f"{start} - {end}" if start and end else ""


def form_features(form, *, as_of_date=None):
    from ai.cv_ai_parser import tinh_kinh_nghiem_lam_viec, tim_ky_nang
    from app.services.cv_summary_service import apply_summary

    reference = as_of_date or date.today()
    dated = [_period(record) for record in form["experience"]]
    complete_dates = bool(dated) and all(dated)
    # No project dates or free prose are fed into work-duration calculation.
    work_dates = "KINH NGHIỆM LÀM VIỆC\n" + "\n".join(
        "Nhân viên\n" + value for value in dated if value)
    years = tinh_kinh_nghiem_lam_viec(work_dates, as_of_date=reference) if complete_dates else None
    skills = []
    # A named skill is an explicit claim. Negated statements are not claims.
    negation = re.compile(r"\b(?:không|chưa|not|no|without|learning|đang học)\b", re.I)
    for item in form["skills"]:
        if not negation.search(item["name"]):
            skills.append(item["name"])
    descriptions = "\n".join(item.get(key, "") for section in ("skills", "experience", "projects")
                             for item in form[section]
                             for key in ("description", "technologies", "achievements"))
    extracted = tim_ky_nang(descriptions)
    if isinstance(extracted, dict):
        extracted = extracted.get("KyNang", [])
    if isinstance(extracted, list):
        skills.extend(value for value in extracted if isinstance(value, str))
    unfinished = re.compile(r"\b(?:in progress|preparing|studying|planned|đang học|đang thi|dự kiến)\b", re.I)
    certificates = [item["name"] for item in form["certificates"]
                    if item["status"] in ("", "DA_CO") and not negation.search(item["name"])
                    and not unfinished.search(item["name"])]
    education = [{"Truong": item["school"] or None, "TrinhDo": item["degree"] or None,
                  "ChuyenNganh": item["major"] or None, "GPA": item["gpa"] or None,
                  "ThangDiem": item["gpa_scale"] or None, "ThoiGian": _period(item) or
                  (item["start"] or item["end"] or None),
                  "TrangThaiTotNghiep": item["status"] or None, "XepLoai": None}
                 for item in form["education"]]
    projection = {"HoTen": form["personal"]["full_name"],
                  "NganhPhuHopNhat": form["industry"] or None,
                  "KinhNghiemNam": years, "HocVanChiTiet": education,
                  "KyNang": list(dict.fromkeys(skills)), "ChungChi": certificates,
                  "NgoaiNgu": [{"Ten": item["name"], "TrinhDo": item["level"] or None}
                               for item in form["languages"]]}
    result = apply_summary({}, projection)
    year_only = any(re.fullmatch(r"\d{4}", item["start"] or "") or
                    re.fullmatch(r"\d{4}", item["end"] or "") for item in form["experience"])
    result.update({"Email": form["personal"]["email"] or None,
                   "SoDienThoai": form["personal"]["phone"] or None,
                   "SourceKind": "ONLINE_FORM", "UserSummaryEdited": False,
                   "IndustryEvidenceStatus": "USER_INPUT" if form["industry"] else "INSUFFICIENT",
                   "KinhNghiemDanhGia": {
                       "DurationEvidenceStatus": "DATE_PERIODS" if complete_dates else
                                                 "INSUFFICIENT_DATES" if dated else "NOT_FOUND",
                       "Method": "YEAR_DIFFERENCE_AND_MONTH_UNION", "HasWorkHistory": bool(dated),
                       "SourcePeriods": [period for period in dated if period],
                       "DatePrecision": "YEAR_OR_MIXED" if year_only else "MONTH_OR_DAY",
                       "ActualDurationUnknown": year_only or not complete_dates,
                       "ReferenceDate": reference.isoformat(),
                       "Warnings": (["Khoảng chỉ ghi năm tính theo hiệu hai năm; số tháng thực tế chưa xác định."]
                                    if year_only else []) +
                                   (["Chưa đủ mốc thời gian để tính tổng kinh nghiệm."]
                                    if dated and not complete_dates else [])},
                   "KinhNghiemChiTiet": copy.deepcopy(form["experience"]),
                   "DuAn": copy.deepcopy(form["projects"])})
    return result
