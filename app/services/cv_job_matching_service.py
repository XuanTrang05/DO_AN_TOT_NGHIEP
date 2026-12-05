"""Điều phối Matching CV–JD bằng thuật toán dùng chung hiện có.

Service không xử lý HTTP, quyền truy cập hoặc thông báo ứng viên phù hợp.
Caller phải kiểm tra quyền với CV/đơn ứng tuyển trước khi gọi.
"""

import json

from app.database import get_connection
from app.services.matching_service import tinh_va_luu_matching, lock_matching_summary_inputs
from app.services.matching_selection_service import select_verified_matching
from app.services.matching_assessment_service import assess_saved_matching
from app.services.matching_result_display_service import load_saved_matching_display


def select_verified_cv_job_matching(cursor, cvid, viec_lam_id, *, current_inputs):
    """Explicit SELECT-only verification, not yet used by the live POST policy.

    Caller supplies current runtime-verified inputs and checks permissions. A
    refresh-needed conclusion never calculates AI or updates a suggestion here.
    """
    return select_verified_matching(cursor, cvid, viec_lam_id,
                                    current_inputs=current_inputs)


def _json_object(value):
    """Đọc dữ liệu hiển thị đã lưu; không chạy lại parser để dựng response."""
    if isinstance(value, dict):
        return value
    if not value:
        return {}
    try:
        data = json.loads(value)
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _optional_score(value):
    return float(value) if value is not None else None


def _latest_matching(cursor, cvid, viec_lam_id):
    # HOLDLOCK giữ khóa phạm vi tới cuối transaction, kể cả khi cặp chưa có
    # kết quả. UPDLOCK tránh hai caller cùng đọc thiếu rồi cùng INSERT.
    cursor.execute("""
        SELECT TOP 1
            KQ.MatchingID, KQ.CVID, KQ.ViecLamID,
            KQ.PhanTichCVID, KQ.PhanTichJDID,
            KQ.DiemTong, KQ.DiemKyNang, KQ.DiemKinhNghiem, KQ.DiemHocVan,
            KQ.KyNangPhuHopJSON, KQ.KyNangThieuJSON, KQ.GiaiThich,
            PC.KetQuaJSON AS KetQuaCVJSON,
            PJ.KetQuaJSON AS KetQuaJDJSON
        FROM KetQuaMatching KQ WITH (UPDLOCK, HOLDLOCK)
        LEFT JOIN PhanTichCV PC ON PC.PhanTichCVID = KQ.PhanTichCVID
        LEFT JOIN PhanTichJD PJ ON PJ.PhanTichJDID = KQ.PhanTichJDID
        WHERE KQ.CVID = ? AND KQ.ViecLamID = ?
        ORDER BY KQ.ThoiGianTinh DESC, KQ.MatchingID DESC
    """, (cvid, viec_lam_id))
    row = cursor.fetchone()
    if row is None:
        return None

    explanation = _json_object(row[11])
    cv_data = _json_object(row[12])
    jd_data = _json_object(row[13])
    total_score = _optional_score(row[5])
    return {
        "MatchingID": row[0],
        "CVID": row[1],
        "ViecLamID": row[2],
        "PhanTichCVID": row[3],
        "PhanTichJDID": row[4],
        "HoTen": cv_data.get("HoTen"),
        "ChucDanh": jd_data.get("ChucDanh"),
        "DiemPhuHop": total_score,
        "DiemTong": total_score,
        "DiemKyNang": _optional_score(row[6]),
        "DiemKinhNghiem": _optional_score(row[7]),
        "DiemHocVan": _optional_score(row[8]),
        "NganhCV": explanation.get("NganhCV"),
        "NganhJD": explanation.get("NganhJD"),
        "KyNangPhuHop": _json_object(row[9]),
        "KyNangThieu": _json_object(row[10]),
        "KinhNghiemCV": explanation.get("KinhNghiemCV"),
        "KinhNghiemYeuCau": explanation.get("KinhNghiemYeuCau"),
        "TrangThai": "DA_CO",
    }


def _calculate_with_cursor(cursor, cvid, viec_lam_id):
    # This is the explicit write entrypoint, including a chosen application CV.
    # Acquire editor-compatible locks before any historical analysis HOLDLOCK.
    lock_matching_summary_inputs(cursor, cvid)
    existing = _latest_matching(cursor, cvid, viec_lam_id)
    if existing is not None:
        verified = _verified_result(cursor, cvid, viec_lam_id, existing)
        if verified.get("MatchingFreshness") == "FRESH":
            return verified

    # An explicit calculation appends a new result from the current saved CV
    # summary. Old Matching rows and the analyses they reference stay intact.
    result = tinh_va_luu_matching(cursor, cvid, viec_lam_id)
    result["DiemTong"] = result["DiemPhuHop"]
    result["TrangThai"] = "THANH_CONG"
    return _verified_result(cursor, cvid, viec_lam_id, result)


def _verified_result(cursor, cvid, viec_lam_id, result):
    """Attach SELECT-only proof; an unverified score is never a current score."""
    public = dict(result)
    assessment = assess_saved_matching(cursor, cvid, viec_lam_id,
                                       result.get('MatchingID'))
    public.update(assessment)
    if assessment.get('MatchingFreshness') != 'FRESH':
        for key in ('DiemTong', 'DiemPhuHop', 'DiemKyNang', 'DiemKinhNghiem',
                    'DiemHocVan', 'DiemViTri', 'DiemSemantic'):
            if key in public:
                public[key] = None
        public['TrangThai'] = 'CAN_TINH_LAI'
    public.update(load_saved_matching_display(cursor, public, stored_score=result.get("DiemTong")))
    return public


def calculate_cv_job_matching(cvid, viec_lam_id, *, cursor=None):
    """Lấy kết quả mới nhất hoặc tính/lưu Matching cho đúng cặp CV–việc làm.

    Có cursor: caller sở hữu transaction và chịu trách nhiệm commit/rollback;
    service không đóng cursor/connection hay thay đổi isolation của caller.

    Không có cursor: mở connection/transaction riêng, commit khi thành công,
    rollback khi lỗi. Luồng auto Matching sau ứng tuyển dùng cách này để lỗi
    AI không ảnh hưởng transaction đơn ứng tuyển đã commit.
    """
    if cursor is not None:
        return _calculate_with_cursor(cursor, cvid, viec_lam_id)

    connection = None
    owned_cursor = None
    try:
        connection = get_connection()
        connection.autocommit = False
        owned_cursor = connection.cursor()
        result = _calculate_with_cursor(owned_cursor, cvid, viec_lam_id)
        connection.commit()
        return result
    except Exception:
        if connection is not None:
            try:
                connection.rollback()
            except Exception:
                pass
        raise
    finally:
        if owned_cursor is not None:
            try:
                owned_cursor.close()
            except Exception:
                pass
        if connection is not None:
            try:
                connection.close()
            except Exception:
                pass
