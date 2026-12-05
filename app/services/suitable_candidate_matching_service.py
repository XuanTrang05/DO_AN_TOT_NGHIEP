"""Verified Matching reuse/refresh for the authorized candidate-sync POST only.

No connection or transaction is owned here. The caller must hold job, profile,
membership, CV/default-cycle and suggestion locks and recheck before commit.
GET handlers and other Matching entrypoints retain their existing policy.
"""

from decimal import Decimal
import math

from app.services.matching_service import (
    prepare_matching_inputs, tinh_va_luu_matching, verify_prepared_matching_inputs,
    verify_prepared_matching_score,
)
from app.services.matching_selection_service import (
    prepare_current_matching_inputs, select_verified_matching,
)


class MatchingRefreshError(ValueError):
    """Only constant, non-sensitive error messages are raised to the caller."""


def _valid_score(value):
    return (not isinstance(value, bool) and isinstance(value, (int, float, Decimal))
            and math.isfinite(float(value)) and 0 <= value <= 100)


def _read_verified_result(cursor, cvid, viec_lam_id, selection, *, reused):
    cursor.execute("""
        SELECT MatchingID, CVID, ViecLamID, PhanTichCVID, PhanTichJDID, DiemTong
        FROM KetQuaMatching WITH (UPDLOCK, HOLDLOCK)
        WHERE MatchingID = ? AND CVID = ? AND ViecLamID = ?
    """, (selection.matching_id, cvid, viec_lam_id))
    rows = cursor.fetchall()
    if (len(rows) != 1 or len(rows[0]) != 6
            or rows[0][0] != selection.matching_id
            or rows[0][1] != cvid or rows[0][2] != viec_lam_id
            or rows[0][3] != selection.phan_tich_cv_id
            or rows[0][4] != selection.phan_tich_jd_id
            or not _valid_score(rows[0][5])):
        raise MatchingRefreshError("Kết quả Matching hiện tại không hợp lệ.")
    return {"MatchingID": rows[0][0], "DiemPhuHop": rows[0][5], "Reused": reused}


def resolve_current_matching(cursor, cvid, viec_lam_id, *, prepared=None,
                             prepared_score=None, allow_inline_scoring=True):
    """Use proven FRESH history or insert one controlled, verifiable new result.

    Preparing features freshly invokes the existing rule parsers, not the score
    engine. Unknown history never becomes current merely because it is newest.
    Missing source/runtime evidence stops before any Matching writes.
    """
    supplied_inputs = prepared is not None
    if prepared_score is not None and not supplied_inputs:
        raise MatchingRefreshError("MATCHING_PREPARED_SCORE_REQUIRES_INPUTS")
    if prepared is None:
        prepared = prepare_matching_inputs(cursor, cvid, viec_lam_id)
    if prepared_score is not None and not verify_prepared_matching_score(
            prepared, prepared_score):
        raise MatchingRefreshError("MATCHING_PREPARED_SCORE_UNVERIFIABLE")
    current_inputs = prepare_current_matching_inputs(
        cv=prepared.cv, job=prepared.job,
        cv_features=prepared.cv_features, jd_features=prepared.jd_features,
        cv_context=prepared.cv_context, pipeline_context=prepared.pipeline_context,
    )
    if (current_inputs is None
            or not verify_prepared_matching_inputs(prepared, cvid, viec_lam_id, cursor=cursor)):
        raise MatchingRefreshError("Không xác minh được đầu vào Matching hiện tại.")

    selected = select_verified_matching(
        cursor, cvid, viec_lam_id, current_inputs=current_inputs,
    )
    if selected.status == "FRESH":
        result = _read_verified_result(cursor, cvid, viec_lam_id, selected, reused=True)
        if (not verify_prepared_matching_inputs(prepared, cvid, viec_lam_id, cursor=cursor)
                or (prepared_score is not None
                    and not verify_prepared_matching_score(prepared, prepared_score))):
            raise MatchingRefreshError("Đầu vào Matching vừa thay đổi. Vui lòng thử lại.")
        return result

    # STALE and UNKNOWN history remain unchanged. Re-evaluate only the eligible
    # CV pair supplied by the POST, using the exact current parse already sealed.
    if selected.status not in ("STALE", "UNKNOWN"):
        raise MatchingRefreshError("Không xác minh được trạng thái Matching hiện tại.")
    if not verify_prepared_matching_inputs(prepared, cvid, viec_lam_id, cursor=cursor):
        raise MatchingRefreshError("Đầu vào Matching vừa thay đổi. Vui lòng thử lại.")
    if not allow_inline_scoring and prepared_score is None:
        raise MatchingRefreshError("MATCHING_PREPARED_SCORE_REQUIRED")
    score_arguments = ({"prepared_score": prepared_score}
                       if prepared_score is not None else {})
    created = tinh_va_luu_matching(cursor, cvid, viec_lam_id, prepared=prepared,
                                  **score_arguments)
    if (not isinstance(created, dict)
            or type(created.get("MatchingID")) is not int
            or not _valid_score(created.get("DiemPhuHop"))):
        raise MatchingRefreshError("Không xác minh được kết quả Matching mới.")
    confirmed = select_verified_matching(
        cursor, cvid, viec_lam_id, current_inputs=current_inputs,
    )
    if (confirmed.status != "FRESH"
            or confirmed.matching_id != created["MatchingID"]
            or not verify_prepared_matching_inputs(prepared, cvid, viec_lam_id, cursor=cursor)):
        raise MatchingRefreshError("Không xác minh được kết quả Matching mới.")
    result = _read_verified_result(cursor, cvid, viec_lam_id, confirmed, reused=False)
    if supplied_inputs and (
            not verify_prepared_matching_inputs(prepared, cvid, viec_lam_id, cursor=cursor)
            or (prepared_score is not None
                and not verify_prepared_matching_score(prepared, prepared_score))):
        raise MatchingRefreshError("MATCHING_PREPARED_INPUT_CHANGED")
    # SQL Server DECIMAL and the engine's rounded float must be compared as
    # exact decimal values, not by float's binary expansion (97.13 differs).
    # No tolerance or rounding may conceal a genuinely changed stored score.
    if Decimal(str(result["DiemPhuHop"])) != Decimal(str(created["DiemPhuHop"])):
        raise MatchingRefreshError("Điểm Matching mới không nhất quán.")
    return result
