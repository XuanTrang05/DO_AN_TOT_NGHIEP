"""Presentation of an already-authorized saved Matching; never score or write.

Contacts belong to the exact PhanTichCV snapshot referenced by the result.
Missing SQL percentages stay missing; raw weighted contributions are evidence,
not replacement percentages. Callers retain authorization and freshness checks.
"""

import json
import math
import re
import unicodedata
from decimal import Decimal

from ai.matching_policy import public_scoring_metadata


_UNSET = object()


_SNAPSHOT_SQL = """
    SELECT C.TieuDeCV, PC.KetQuaJSON AS DisplayCVSnapshot,
           PJ.KetQuaJSON AS DisplayJDSnapshot, KQ.GiaiThich AS DisplayExplanation,
           VL.TieuDe, VL.MoTa, VL.YeuCau
    FROM KetQuaMatching KQ
    INNER JOIN CV C ON C.CVID = KQ.CVID
    INNER JOIN ViecLam VL ON VL.ViecLamID = KQ.ViecLamID
    LEFT JOIN PhanTichCV PC
      ON PC.PhanTichCVID = KQ.PhanTichCVID AND PC.CVID = KQ.CVID
     AND PC.TrangThai = N'HOAN_THANH'
    LEFT JOIN PhanTichJD PJ
      ON PJ.PhanTichJDID = KQ.PhanTichJDID AND PJ.ViecLamID = KQ.ViecLamID
     AND PJ.TrangThai = N'HOAN_THANH'
    WHERE KQ.MatchingID = ? AND KQ.CVID = ? AND KQ.ViecLamID = ?
"""


def _object(value):
    try:
        result = json.loads(value) if isinstance(value, str) else value
    except (TypeError, ValueError):
        return None
    return result if type(result) is dict else None


def _text(value):
    # Do not substitute profile/default-CV/filename data or stringify objects.
    return value.strip() if type(value) is str and value.strip() else None


def _number(value):
    if (isinstance(value, bool) or not isinstance(value, (int, float, Decimal))
            or not math.isfinite(float(value))):
        return None
    return float(value)


def public_matching_score(value):
    """pyodbc Decimal becomes JSON number; zero remains a valid score."""
    number = _number(value)
    return number if number is not None and 0 <= number <= 100 else None


def _source_requirement(text, key):
    """Conservative display warning; never infer a degree or score from prose.

    Current prose is considered only after the caller's existing FRESH proof
    verifies its exact source hash against this Matching. Negative clauses do
    not become requirements, and never erase a positive independent clause.
    """
    if type(text) is not str:
        return False
    normalized = ''.join(char for char in unicodedata.normalize('NFD', text.casefold())
                         if unicodedata.category(char) != 'Mn').replace('đ', 'd')
    for clause in re.split(r'[\n;.!?]+', normalized):
        if key == 'KinhNghiem':
            if re.search(r'\b(?:khong|chua)\s+(?:yeu cau|can|doi hoi)\b|kinh nghiem\s+khong\s+(?:yeu cau|bat buoc)|\b(?:no|without)\s+(?:prior\s+)?experience\b|experience\s+(?:is\s+)?not\s+(?:required|needed)', clause):
                continue
            if (re.search(r'\bkinh nghiem\b|\bexperience\b', clause)
                    and re.search(r'\d+(?:[,.]\d+)?\s*(?:thang|nam|months?|years?)\b', clause)):
                return True
        elif key == 'HocVan':
            if re.search(r'\bkhong\s+(?:yeu cau|can|bat buoc)\b|tot nghiep\s+khong\s+(?:bat buoc|yeu cau)|\bno\s+(?:degree|diploma)\b|(?:degree|graduation)\s+(?:is\s+)?not\s+(?:required|needed)', clause):
                continue
            if re.search(r"\btot nghiep\b|\bbachelor(?:'s)?\b|\bmaster(?:'s)?\s+degree\b|\b(?:degree|diploma)\s+(?:is\s+)?required\b", clause):
                return True
    return False


def _five_criterion_fields(result, metadata):
    """Display the saved v2 breakdown; never derive percentages from SQL/raw."""
    fields = {}
    for public_key, stored_key in (("KyNang", "KyNangBatBuoc"),
                                   ("KinhNghiem", "KinhNghiem"),
                                   ("NganhNghe", "NganhNghe"),
                                   ("HocVan", "HocVan"),
                                   ("ChungChi", "ChungChi")):
        weight = metadata["ScoringPolicy"]["Weights"][stored_key]
        detail = metadata["ScoringDetails"].get(stored_key)
        item = {"Percent": None, "Weight": weight, "RawContribution": None,
                "Status": "COMPONENT_UNVERIFIED", "Reason": "SAVED_COMPONENT_DETAILS_MISSING",
                "Message": "Kết quả đã lưu thiếu chi tiết tiêu chí; không tự tính lại khi xem."}
        if detail:
            item.update(detail)
            item["Message"] = {
                "SCORED": "Điểm tiêu chí trên thang 100%, trước khi áp dụng trọng số.",
                "CV_DATA_MISSING": "CV chưa có thông tin để đánh giá tiêu chí này; không đồng nghĩa không đáp ứng.",
                "NOT_APPLICABLE": "JD không yêu cầu tiêu chí này; loại khỏi cả điểm đóng góp và tổng trọng số áp dụng.",
            }[detail["Status"]]
        if result.get("MatchingFreshness") != "FRESH":
            item.update(Percent=None, Status="UNVERIFIED", Reason="MATCHING_NOT_CURRENT",
                        Message="Kết quả cũ hoặc chưa xác minh đầu vào hiện tại; cần kiểm tra trước khi dùng điểm.")
        fields[public_key] = item
    return fields


def matching_result_display(result, cv_snapshot=None, jd_snapshot=None,
                            explanation=None, *, title=None, job_source=None,
                            stored_score=_UNSET):
    """Build additive fields without changing a saved score or snapshot."""
    cv = _object(cv_snapshot)
    jd = _object(jd_snapshot)
    explanation = _object(explanation) or {}
    raw = _object(explanation.get("ChiTietDiem")) or {}
    metadata = public_scoring_metadata(explanation)
    policy = metadata["ScoringPolicy"]
    contact = {
        "CVID": result.get("CVID"), "PhanTichCVID": result.get("PhanTichCVID"),
        "TieuDeCV": _text(title) or _text(result.get("TieuDeCV")),
        "Source": "MATCHING_CV_SNAPSHOT" if cv is not None else None,
        **{key: _text(cv.get(key)) if cv is not None else None
           for key in ("HoTen", "SoDienThoai", "Email")},
    }
    saved_score = result.get("DiemTong") if stored_score is _UNSET else stored_score
    public = {"ThongTinUngVien": contact, **metadata,
              # This is an explicitly historical value, never the current score.
              # The caller supplies the original stored number before freshness masks it.
              "HistoricalScore": public_matching_score(saved_score)
              if metadata["IsLegacyScoringPolicy"] else None}
    if policy and policy["Version"] == 2:
        public["DiemThanhPhan"] = _five_criterion_fields(result, metadata)
        if result.get("MatchingFreshness") != "FRESH":
            # A second copy of saved percentages must not bypass the caller's
            # freshness mask. Policy identity still explains the saved format.
            public["ScoringDetails"] = {}
        return public
    fields = {}
    for key, weight in (("KinhNghiem", 25), ("HocVan", 5), ("KyNang", 50)):
        score = public_matching_score(result.get("Diem" + key))
        contribution = _number(raw.get(key))
        if key == "KyNang":
            parts = [_number(raw.get(part)) for part in ("KyNangBatBuoc", "KyNangUuTien")]
            contribution = sum(parts) if all(part is not None for part in parts) else None
            if jd is not None:
                weight = (40 if jd.get("KyNangBatBuoc") else 0) + (10 if jd.get("KyNangUuTien") else 0)
        if contribution is not None and not 0 <= contribution <= weight:
            contribution = None
        status, reason = "LEGACY_COMPONENT_MISSING", "LEGACY_COMPONENT_SCORE_NOT_SAVED"
        message = "Kết quả đã lưu chưa có điểm thành phần này; không tự tính lại khi xem."
        if policy is None:
            score, status, reason = None, "POLICY_UNVERIFIED", "SCORING_POLICY_UNKNOWN"
            message = "Chưa xác minh được chính sách chấm điểm của kết quả đã lưu; không diễn giải bằng trọng số hiện tại."
            contribution, weight = None, None
        elif result.get("MatchingFreshness") != "FRESH":
            score, status, reason = None, "UNVERIFIED", "MATCHING_NOT_CURRENT"
            message = "Kết quả cũ hoặc chưa xác minh đầu vào hiện tại; cần kiểm tra trước khi dùng điểm."
        elif score is not None:
            status, reason = "SCORED", "SAVED_COMPONENT_SCORE"
            message = "Điểm tiêu chí trên thang 100%, trước khi áp dụng trọng số."
            if cv is not None and key == "KinhNghiem" and cv.get("KinhNghiemNam") is None:
                reason = "CV_EXPERIENCE_NOT_FOUND"
                message = "CV chưa có thông tin kinh nghiệm xác định; đây là điểm đã lưu của engine."
            elif cv is not None and key == "HocVan" and not cv.get("HocVan"):
                reason = "CV_EDUCATION_NOT_FOUND"
                message = "CV chưa có thông tin học vấn; đây là điểm đã lưu của engine."
        elif _source_requirement(job_source, key):
            status, reason = "REQUIREMENT_UNASSESSED", "JD_REQUIREMENT_NOT_ASSESSED"
            message = "Yêu cầu có trong JD nhưng kết quả đã lưu chưa đánh giá tiêu chí này; cần kiểm tra lại."
        elif jd is None:
            reason = "SNAPSHOT_UNAVAILABLE"
            message = "Chưa có snapshot yêu cầu công việc hợp lệ để giải thích điểm bị thiếu."
        else:
            required = None
            if key == "KinhNghiem":
                requirement = jd.get("KinhNghiemToiThieu")
                number = _number(requirement)
                required = ((number > 0) if number is not None else
                            (False if requirement is None and "KinhNghiemToiThieu" in jd else None))
            elif key == "HocVan":
                required = bool(jd["HocVan"]) if "HocVan" in jd else None
            elif key == "KyNang":
                if "KyNangBatBuoc" in jd and "KyNangUuTien" in jd:
                    required = bool(jd["KyNangBatBuoc"] or jd["KyNangUuTien"])
            if required is None:
                reason = "SNAPSHOT_UNAVAILABLE"
                message = "Snapshot thiếu hoặc không xác định được yêu cầu tiêu chí; chưa đủ bằng chứng để kết luận không yêu cầu."
            if required is False:
                status = "NOT_APPLICABLE"
                reason = {"KinhNghiem": "JD_EXPERIENCE_NOT_REQUIRED",
                          "HocVan": "JD_EDUCATION_NOT_REQUIRED",
                          "KyNang": "JD_SKILLS_NOT_REQUIRED"}[key]
                message = {"KinhNghiem": "Snapshot chưa ghi nhận yêu cầu kinh nghiệm tối thiểu lớn hơn 0; tiêu chí không được áp dụng vào tổng điểm đã lưu.",
                           "HocVan": "Snapshot chưa ghi nhận yêu cầu học vấn; tiêu chí không được áp dụng vào tổng điểm đã lưu.",
                           "KyNang": "Snapshot chưa ghi nhận yêu cầu kỹ năng; tiêu chí không được áp dụng vào tổng điểm đã lưu."}[key]
        fields[key] = {"Percent": score, "Status": status, "Reason": reason,
                       "Message": message, "RawContribution": contribution, "Weight": weight}
    public["DiemThanhPhan"] = fields
    return public


def load_saved_matching_display(cursor, result, *, stored_score=_UNSET):
    """SELECT the linked snapshots after caller checks access to this result.

    Source errors do not fabricate contact data or scores. The caller's existing
    freshness proof still controls whether a historical score is current.
    """
    scope = tuple(result.get(key) for key in ("MatchingID", "CVID", "ViecLamID"))
    if not all(type(value) is int and value > 0 for value in scope):
        return matching_result_display(result, stored_score=stored_score)
    cursor.execute(_SNAPSHOT_SQL, scope)
    rows = cursor.fetchall()
    if len(rows) != 1:
        return matching_result_display(result, stored_score=stored_score)
    title, cv, jd, explanation, job_title, description, requirements = rows[0]
    job_source = '\n'.join(value for value in (job_title, description, requirements) if type(value) is str)
    return matching_result_display(result, cv, jd, explanation, title=title,
                                   job_source=job_source, stored_score=stored_score)
