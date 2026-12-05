"""Read-only freshness proof for one explicitly authorized saved Matching.

No parser, score calculation, connector, transaction or writer is called here.
The caller establishes account/record access and current-default eligibility.
Exact current source bytes/text, parser day, runtime contract and both original
snapshots must agree before a historical score may be presented as current.
Source changes are conservatively STALE; a read never recalculates or changes
history, suggestion windows or notifications.
"""

from collections.abc import Mapping
import json
import math
from decimal import Decimal
from ai.matching_policy import public_scoring_metadata

from app.services.matching_input_service import (
    METADATA_KEY, compare_matching_inputs, fingerprint_cv_features,
    fingerprint_jd_features, fingerprint_jd_source,
)
from app.services.matching_metadata_service import (
    capture_cv_context, capture_pipeline_contract,
)
from app.services.cv_summary_service import load_current_saved_summary, verify_saved_summary


_SAVED_MATCHING_SQL = """
    SELECT KQ.MatchingID, KQ.CVID, KQ.ViecLamID,
           KQ.PhanTichCVID, KQ.PhanTichJDID, KQ.GiaiThich, KQ.DiemTong,
           CV.CVID AS CurrentCVID, CV.TenFile, CV.DuongDanFile,
           CV.NoiDungTrichXuat,
           VL.ViecLamID AS CurrentJobID, VL.TieuDe, VL.MoTa, VL.YeuCau,
           VL.KinhNghiemToiThieu, VL.TrinhDoToiThieu,
           PC.PhanTichCVID AS SnapshotPhanTichCVID,
           PC.CVID AS SnapshotCVID, PC.TrangThai AS SnapshotCVStatus,
           PC.KetQuaJSON AS SnapshotCVJSON,
           PJ.PhanTichJDID AS SnapshotPhanTichJDID,
           PJ.ViecLamID AS SnapshotJobID, PJ.TrangThai AS SnapshotJDStatus,
           PJ.KetQuaJSON AS SnapshotJDJSON
    FROM KetQuaMatching KQ WITH (HOLDLOCK)
    LEFT JOIN CV WITH (HOLDLOCK) ON CV.CVID = KQ.CVID
    LEFT JOIN ViecLam VL WITH (HOLDLOCK) ON VL.ViecLamID = KQ.ViecLamID
    LEFT JOIN PhanTichCV PC WITH (HOLDLOCK) ON PC.PhanTichCVID = KQ.PhanTichCVID
    LEFT JOIN PhanTichJD PJ WITH (HOLDLOCK) ON PJ.PhanTichJDID = KQ.PhanTichJDID
    WHERE KQ.MatchingID = ? AND KQ.CVID = ? AND KQ.ViecLamID = ?
"""


def _public_result(status="UNKNOWN", reason="MATCHING_NOT_VERIFIED", **assessment):
    result = {
        "MatchingFreshness": status,
        "MatchingFreshnessReason": reason,
        "MatchingNeedsRecalculation": status != "FRESH",
        "TrangThaiDanhGia": assessment.get("TrangThaiDanhGia", "CHUA_XAC_MINH_DANH_GIA"),
        "CanhBaoDanhGia": assessment.get("CanhBaoDanhGia"),
        "TieuChiChuaDanhGia": assessment.get("TieuChiChuaDanhGia", []),
        **{key: assessment[key] for key in (
            "ScoringPolicy", "IsLegacyScoringPolicy", "ScoringDetails", "ScoreStatus") if key in assessment},
    }
    if status != "FRESH" and "ScoringDetails" in result:
        # Saved percentages must not become a second current-score channel on
        # UNKNOWN/STALE responses, including authorized recruiter 409 payloads.
        result["ScoringDetails"] = {}
    return result


def _json_object(value):
    def pairs(items):
        result = {}
        for key, item in items:
            if key in result:
                raise ValueError("JSON_DUPLICATE_KEY")
            result[key] = item
        return result

    def number(value):
        result = float(value)
        if not math.isfinite(result):
            raise ValueError("JSON_NUMBER_INVALID")
        return result

    def constant(_value):
        raise ValueError("JSON_NUMBER_INVALID")

    encoded = value if type(value) is str else json.dumps(value, allow_nan=False)
    result = json.loads(encoded, object_pairs_hook=pairs, parse_float=number,
                        parse_constant=constant)
    if not isinstance(result, dict):
        raise ValueError("JSON_OBJECT_REQUIRED")
    return result


def _assessment_fields(explanation):
    """Missing legacy fields are UNKNOWN, never evidence of full assessment."""
    fields = ("TrangThaiDanhGia", "CanhBaoDanhGia", "TieuChiChuaDanhGia")
    if not all(key in explanation for key in fields):
        return {}
    state = explanation["TrangThaiDanhGia"]
    criteria = explanation["TieuChiChuaDanhGia"]
    if not isinstance(criteria, list):
        return {}
    sanitized = []
    for item in criteria:
        if not isinstance(item, Mapping) or not all(
                type(item.get(key)) is str and item[key].strip()
                for key in ("TieuChi", "LyDo", "YeuCau")):
            return {}
        sanitized.append({key: item[key] for key in ("TieuChi", "LyDo", "YeuCau")})
    if state == "CHUA_DANH_GIA_DAY_DU" and sanitized:
        return {"TrangThaiDanhGia": state, "CanhBaoDanhGia": "Chưa đánh giá đầy đủ",
                "TieuChiChuaDanhGia": sanitized}
    if (state == "DA_DANH_GIA_CAC_TIEU_CHI_NHAN_DIEN" and not sanitized
            and explanation["CanhBaoDanhGia"] is None):
        return {"TrangThaiDanhGia": state, "CanhBaoDanhGia": None,
                "TieuChiChuaDanhGia": []}
    return {}


def public_assessment_fields(explanation):
    """Expose assessment evidence without treating missing legacy keys as full."""
    defaults = {"TrangThaiDanhGia": "CHUA_XAC_MINH_DANH_GIA",
                "CanhBaoDanhGia": None, "TieuChiChuaDanhGia": []}
    try:
        parsed = _json_object(explanation)
        defaults.update(_assessment_fields(parsed))
        defaults.update(public_scoring_metadata(parsed))
    except Exception:
        pass
    return defaults


def _current_source(record, cursor):
    summary = load_current_saved_summary(cursor, record["CVID"], lock=True)
    if summary is None:
        raise ValueError("CV_SUMMARY_UNAVAILABLE")
    return summary["source_payload"], "SAVED_SUMMARY", summary


def assess_saved_matching(cursor, cvid, job_id, matching_id, *, cache=None):
    """Return public, hash-free status; database errors fail closed as UNKNOWN.

    The caller must own a non-autocommit read transaction. HOLDLOCK preserves
    the exact DB sources/snapshots until that caller releases its transaction;
    it does not acquire update locks or permit a writer/commit here.

    ``cache`` is an optional caller-owned request-local dictionary. It is kept
    for a stable adapter contract; source proofs are deliberately revalidated
    per pair, so no stat/mtime cache can conceal changed PDF bytes. No score or
    historical snapshot is mutated, no retry or refresh is initiated.
    """
    if not all(type(value) is int and value > 0 for value in (cvid, job_id, matching_id)):
        return _public_result(reason="MATCHING_SCOPE_INVALID")
    try:
        if getattr(getattr(cursor, "connection", None), "autocommit", None) is not False:
            return _public_result(reason="MATCHING_READ_TRANSACTION_REQUIRED")
        cursor.execute(_SAVED_MATCHING_SQL, (matching_id, cvid, job_id))
        columns = [column[0] for column in cursor.description]
        rows = cursor.fetchall()
        if len(rows) != 1 or len(set(columns)) != len(columns):
            return _public_result(reason="MATCHING_RECORD_UNAVAILABLE")
        record = dict(zip(columns, rows[0]))
        score = record["DiemTong"]
        if (isinstance(score, bool) or not isinstance(score, (int, float, Decimal))
                or not math.isfinite(float(score)) or not 0 <= float(score) <= 100):
            return _public_result(reason="MATCHING_SCORE_INVALID")
        identities = (
            (record["MatchingID"], matching_id), (record["CVID"], cvid),
            (record["ViecLamID"], job_id), (record["CurrentCVID"], cvid),
            (record["CurrentJobID"], job_id), (record["SnapshotCVID"], cvid),
            (record["SnapshotJobID"], job_id),
            (record["PhanTichCVID"], record["SnapshotPhanTichCVID"]),
            (record["PhanTichJDID"], record["SnapshotPhanTichJDID"]),
        )
        if any(type(actual) is not int or actual <= 0 or actual != expected
               for actual, expected in identities):
            return _public_result(reason="MATCHING_SNAPSHOT_RELATION_INVALID")
        if (record["SnapshotCVStatus"] != "HOAN_THANH"
                or record["SnapshotJDStatus"] != "HOAN_THANH"):
            return _public_result(reason="MATCHING_SNAPSHOT_NOT_COMPLETE")
        explanation = _json_object(record["GiaiThich"])
        assessment = {**_assessment_fields(explanation), **public_scoring_metadata(explanation)}
        metadata = explanation.get(METADATA_KEY)
        # Validation only. This self-comparison does not establish freshness:
        # independent source/runtime/snapshot proofs below are all mandatory.
        valid = compare_matching_inputs(explanation, metadata)
        if valid.status != "FRESH":
            return _public_result(reason="MATCHING_METADATA_UNVERIFIED", **assessment)
        cv_snapshot = _json_object(record["SnapshotCVJSON"])
        jd_snapshot = _json_object(record["SnapshotJDJSON"])
        if (fingerprint_cv_features(cv_snapshot) != metadata["CV"]["FeaturesSHA256"]
                or fingerprint_jd_features(jd_snapshot) != metadata["JD"]["FeaturesSHA256"]):
            return _public_result(reason="MATCHING_SNAPSHOT_FINGERPRINT_INVALID", **assessment)
        pipeline = capture_pipeline_contract()
        if pipeline is None or pipeline.contract != metadata["Pipeline"]:
            return _public_result(reason="MATCHING_PIPELINE_CHANGED_OR_UNVERIFIED", **assessment)
        source, source_kind, summary = _current_source(record, cursor)
        cv_context = capture_cv_context(source, source_kind=source_kind)
        if cv_context is None:
            return _public_result(reason="MATCHING_CV_SOURCE_UNVERIFIED", **assessment)
        job = {key: record[key] for key in (
            "TieuDe", "MoTa", "YeuCau", "KinhNghiemToiThieu", "TrinhDoToiThieu")}
        if (source_kind != metadata["CV"]["SourceKind"]
                or cv_context.source_hash != metadata["CV"]["SourceSHA256"]
                or fingerprint_jd_source(job) != metadata["JD"]["SourceSHA256"]):
            return _public_result("STALE", "MATCHING_SOURCE_OR_PARSER_DAY_CHANGED", **assessment)
        # A concurrent source/runtime change cannot turn an old snapshot into a
        # current score. No PDF extraction or NLP is needed for this recheck.
        source_after, kind_after, summary_after = _current_source(record, cursor)
        cv_after = capture_cv_context(source_after, source_kind=kind_after)
        pipeline_after = capture_pipeline_contract()
        if (cv_after is None or kind_after != source_kind
                or cv_after.source_hash != cv_context.source_hash
                or not verify_saved_summary(cursor, cvid, summary, lock=True)
                or summary_after["revision"] != summary["revision"]
                or pipeline_after is None or pipeline_after.contract != pipeline.contract):
            return _public_result(reason="MATCHING_SOURCE_CHANGED_DURING_READ", **assessment)
        cursor.execute(_SAVED_MATCHING_SQL, (matching_id, cvid, job_id))
        if ([column[0] for column in cursor.description] != columns
                or cursor.fetchall() != rows):
            return _public_result(reason="MATCHING_DATABASE_SOURCE_CHANGED_DURING_READ", **assessment)
        return _public_result("FRESH", "MATCHING_EXACT_SOURCE_RUNTIME_AND_SNAPSHOTS_VERIFIED",
                              **assessment)
    except Exception:
        # No SQL, paths, CV contents or connection details leave this boundary.
        return _public_result(reason="MATCHING_READ_PROOF_UNAVAILABLE")
