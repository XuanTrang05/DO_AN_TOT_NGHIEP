"""Explicit verified history selection; no AI, writes or suggestion lifecycle.

The authorized suitable-candidate sync POST uses this selector. Callers must
prepare genuinely current CV/JD inputs under their existing locks/transaction;
never fill current features or parser dates from a historical Matching. This
service does not establish account permissions or candidate eligibility.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
import json
import math

from app.services.matching_input_service import (
    METADATA_KEY, MatchingInputError, compare_matching_inputs,
    fingerprint_cv_features, fingerprint_jd_features,
)
from app.services.matching_metadata_service import (
    build_current_matching_metadata, capture_pipeline_contract,
    finalize_matching_metadata,
)


_INPUT_SEAL = object()
_HISTORY_COLUMNS = (
    "MatchingID", "CVID", "ViecLamID", "PhanTichCVID", "PhanTichJDID",
    "DiemTong", "DiemKyNang", "DiemKinhNghiem", "DiemHocVan", "GiaiThich",
    "SnapshotPhanTichCVID", "SnapshotCVID", "SnapshotCVStatus", "SnapshotCVJSON",
    "SnapshotPhanTichJDID", "SnapshotViecLamID", "SnapshotJDStatus", "SnapshotJDJSON",
)
_HISTORY_SQL = """
    SELECT KQ.MatchingID, KQ.CVID, KQ.ViecLamID,
           KQ.PhanTichCVID, KQ.PhanTichJDID,
           KQ.DiemTong, KQ.DiemKyNang, KQ.DiemKinhNghiem, KQ.DiemHocVan,
           KQ.GiaiThich,
           PC.PhanTichCVID AS SnapshotPhanTichCVID,
           PC.CVID AS SnapshotCVID, PC.TrangThai AS SnapshotCVStatus,
           PC.KetQuaJSON AS SnapshotCVJSON,
           PJ.PhanTichJDID AS SnapshotPhanTichJDID,
           PJ.ViecLamID AS SnapshotViecLamID, PJ.TrangThai AS SnapshotJDStatus,
           PJ.KetQuaJSON AS SnapshotJDJSON
    FROM KetQuaMatching KQ WITH (UPDLOCK, HOLDLOCK)
    LEFT JOIN PhanTichCV PC ON PC.PhanTichCVID = KQ.PhanTichCVID
    LEFT JOIN PhanTichJD PJ ON PJ.PhanTichJDID = KQ.PhanTichJDID
    WHERE KQ.CVID = ? AND KQ.ViecLamID = ?
    ORDER BY KQ.MatchingID DESC
"""


@dataclass(frozen=True, repr=False)
class _CurrentMatchingInputs:
    cvid: int
    viec_lam_id: int
    _metadata_json: str = field(repr=False)
    seal: object = field(repr=False)

    @property
    def metadata(self):
        # A caller cannot mutate the sealed proof through a nested dictionary.
        return json.loads(self._metadata_json)


@dataclass(frozen=True)
class MatchingAssessment:
    matching_id: int | None
    status: str
    reason: str
    phan_tich_cv_id: int | None = None
    phan_tich_jd_id: int | None = None


@dataclass(frozen=True)
class MatchingSelection:
    status: str
    reason: str
    matching_id: int | None = None
    phan_tich_cv_id: int | None = None
    phan_tich_jd_id: int | None = None
    assessments: tuple = ()

    @property
    def requires_refresh(self):
        """A conclusion for a future authorized POST, never a refresh action."""
        return self.status != "FRESH"


def _valid_id(value):
    return type(value) is int and 0 < value <= 2147483647


def prepare_current_matching_inputs(*, cv, job, cv_features, jd_features,
                                    cv_context, pipeline_context):
    """Seal runtime-verified current inputs read by the authorized caller.

    cv/job are the caller's actual database records, not client ownership claims.
    Context must be from a fresh parse of that CV; metadata is neither accepted
    from a request nor manufactured from old snapshots. No parser is run here.
    Keep this capture request-local and revalidate sources/eligibility before any
    future write; it is not a persistent cache or a replacement for SQL locks.
    """
    if (not isinstance(cv, Mapping) or not isinstance(job, Mapping)
            or not _valid_id(cv.get("CVID")) or not _valid_id(job.get("ViecLamID"))):
        return None
    metadata = build_current_matching_metadata(
        job=job, cv_features=cv_features, jd_features=jd_features,
        cv_context=cv_context, pipeline_context=pipeline_context,
    )
    metadata = finalize_matching_metadata(
        metadata, cv_features=cv_features, jd_features=jd_features,
        pipeline_context=pipeline_context,
    )
    if metadata is None:
        return None
    if compare_matching_inputs({METADATA_KEY: metadata}, metadata).status != "FRESH":
        return None
    return _CurrentMatchingInputs(cv["CVID"], job["ViecLamID"],
                                  json.dumps(metadata, ensure_ascii=False, allow_nan=False),
                                  _INPUT_SEAL)


def _current_metadata(current_inputs, cvid, viec_lam_id):
    if not _valid_id(cvid) or not _valid_id(viec_lam_id):
        return None, "SCOPE_INVALID"
    if (not isinstance(current_inputs, _CurrentMatchingInputs)
            or current_inputs.seal is not _INPUT_SEAL):
        return None, "CURRENT_INPUTS_UNVERIFIED"
    if current_inputs.cvid != cvid or current_inputs.viec_lam_id != viec_lam_id:
        return None, "CURRENT_INPUT_SCOPE_MISMATCH"
    metadata = current_inputs.metadata
    if compare_matching_inputs({METADATA_KEY: metadata}, metadata).status != "FRESH":
        return None, "CURRENT_METADATA_INVALID"
    pipeline = capture_pipeline_contract()
    if pipeline is None or pipeline.contract != metadata["Pipeline"]:
        return None, "CURRENT_PIPELINE_UNVERIFIED"
    return metadata, None


class _UnverifiedHistory(ValueError):
    """Only constant reason codes, never raw JSON/values/exceptions."""


def _json_pairs(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise _UnverifiedHistory("SNAPSHOT_JSON_INVALID")
        value[key] = item
    return value


def _json_number(value):
    number = float(value)
    if not math.isfinite(number):
        raise _UnverifiedHistory("SNAPSHOT_JSON_INVALID")
    return number


def _json_constant(_value):
    raise _UnverifiedHistory("SNAPSHOT_JSON_INVALID")


def _json_object(value):
    try:
        text = value if type(value) is str else json.dumps(value, allow_nan=False)
        parsed = json.loads(text, object_pairs_hook=_json_pairs,
                            parse_float=_json_number, parse_constant=_json_constant)
        if not isinstance(parsed, dict):
            raise _UnverifiedHistory("SNAPSHOT_JSON_INVALID")
        return parsed
    except (TypeError, ValueError, OverflowError, RecursionError, UnicodeError):
        raise _UnverifiedHistory("SNAPSHOT_JSON_INVALID") from None


def _score_valid(value, *, nullable=False):
    if value is None:
        return nullable
    return (not isinstance(value, bool) and isinstance(value, (int, float, Decimal))
            and math.isfinite(float(value)) and 0 <= value <= 100)


def _assess_record(record, cvid, viec_lam_id, current_metadata):
    matching_id = cv_snapshot_id = jd_snapshot_id = None
    try:
        if not isinstance(record, Mapping):
            raise _UnverifiedHistory("HISTORY_RECORD_INVALID")
        matching_id = record.get("MatchingID")
        cv_snapshot_id = record.get("PhanTichCVID")
        jd_snapshot_id = record.get("PhanTichJDID")
        if not all(_valid_id(value) for value in (matching_id, cv_snapshot_id, jd_snapshot_id)):
            raise _UnverifiedHistory("MATCHING_REFERENCE_INVALID")
        if (not _valid_id(record.get("CVID")) or not _valid_id(record.get("ViecLamID"))
                or record["CVID"] != cvid or record["ViecLamID"] != viec_lam_id):
            raise _UnverifiedHistory("MATCHING_SCOPE_MISMATCH")
        if (not _valid_id(record.get("SnapshotPhanTichCVID"))
                or not _valid_id(record.get("SnapshotPhanTichJDID"))):
            raise _UnverifiedHistory("SNAPSHOT_MISSING")
        if (record["SnapshotPhanTichCVID"] != cv_snapshot_id
                or record["SnapshotPhanTichJDID"] != jd_snapshot_id
                or not _valid_id(record.get("SnapshotCVID"))
                or not _valid_id(record.get("SnapshotViecLamID"))
                or record["SnapshotCVID"] != cvid
                or record["SnapshotViecLamID"] != viec_lam_id):
            raise _UnverifiedHistory("SNAPSHOT_RELATION_MISMATCH")
        if (record.get("SnapshotCVStatus") != "HOAN_THANH"
                or record.get("SnapshotJDStatus") != "HOAN_THANH"):
            raise _UnverifiedHistory("SNAPSHOT_NOT_COMPLETE")
        if (not _score_valid(record.get("DiemTong"))
                or any(not _score_valid(record.get(key), nullable=True)
                       for key in ("DiemKyNang", "DiemKinhNghiem", "DiemHocVan"))):
            raise _UnverifiedHistory("MATCHING_SCORE_INVALID")

        cv_snapshot = _json_object(record.get("SnapshotCVJSON"))
        jd_snapshot = _json_object(record.get("SnapshotJDJSON"))
        explanation = _json_object(record.get("GiaiThich"))
        freshness = compare_matching_inputs(explanation, current_metadata)
        if freshness.status == "UNKNOWN" and freshness.reason != "PIPELINE_INCOMPATIBLE":
            raise _UnverifiedHistory(freshness.reason)
        # Never trust a valid-looking metadata block attached to other/mutated
        # snapshot content. Compare only the exact snapshots referenced by KQ.
        stored = explanation[METADATA_KEY]
        if (fingerprint_cv_features(cv_snapshot) != stored["CV"]["FeaturesSHA256"]
                or fingerprint_jd_features(jd_snapshot) != stored["JD"]["FeaturesSHA256"]):
            raise _UnverifiedHistory("SNAPSHOT_FEATURES_MISMATCH")
        # A saved-summary revision is the source selected by the user, including
        # edits that leave scoring fields unchanged (name/languages). Never
        # present a result from the previous revision as the current summary's
        # result. Keep the existing feature-equivalence policy for raw sources.
        if (freshness.status == "FRESH"
                and "SAVED_SUMMARY" in (stored["CV"]["SourceKind"],
                                         current_metadata["CV"]["SourceKind"])
                and (stored["CV"]["SourceKind"] != current_metadata["CV"]["SourceKind"]
                     or stored["CV"]["SourceSHA256"] != current_metadata["CV"]["SourceSHA256"])):
            return MatchingAssessment(matching_id, "STALE", "SAVED_SUMMARY_REVISION_CHANGED",
                                      cv_snapshot_id, jd_snapshot_id)
        return MatchingAssessment(matching_id, freshness.status, freshness.reason,
                                  cv_snapshot_id, jd_snapshot_id)
    except _UnverifiedHistory as error:
        reason = str(error)
    except (MatchingInputError, TypeError, ValueError, KeyError, OverflowError, RecursionError):
        reason = "HISTORY_DATA_INVALID"
    return MatchingAssessment(
        matching_id if _valid_id(matching_id) else None, "UNKNOWN", reason,
        cv_snapshot_id if _valid_id(cv_snapshot_id) else None,
        jd_snapshot_id if _valid_id(jd_snapshot_id) else None,
    )


def assess_matching_history(records, cvid, viec_lam_id, *, current_inputs):
    """Choose only after verification; largest ID breaks ties among FRESH rows.

    STALE requires positively verified changed inputs. Missing metadata, wrong
    relations and incompatible pipelines remain UNKNOWN, even if features look
    equal. Neither conclusion changes a saved Matching or triggers calculation.
    """
    metadata, error = _current_metadata(current_inputs, cvid, viec_lam_id)
    if error is not None:
        return MatchingSelection("UNKNOWN", error)
    assessments = tuple(_assess_record(record, cvid, viec_lam_id, metadata)
                        for record in records)
    if not assessments:
        return MatchingSelection("UNKNOWN", "NO_HISTORY")
    ids = [item.matching_id for item in assessments if item.matching_id is not None]
    if len(ids) != len(set(ids)):
        return MatchingSelection("UNKNOWN", "DUPLICATE_MATCHING_ROWS",
                                 assessments=assessments)
    # Refuse publication if the runtime changed while inspecting history.
    _, error = _current_metadata(current_inputs, cvid, viec_lam_id)
    if error is not None:
        return MatchingSelection("UNKNOWN", error, assessments=assessments)
    fresh = [item for item in assessments if item.status == "FRESH"]
    if fresh:
        selected = max(fresh, key=lambda item: item.matching_id)
        return MatchingSelection("FRESH", "VERIFIED_HISTORY_SELECTED", selected.matching_id,
                                 selected.phan_tich_cv_id, selected.phan_tich_jd_id, assessments)
    if all(item.status == "STALE" for item in assessments):
        return MatchingSelection("STALE", "ALL_VERIFIED_MATCHING_STALE",
                                 assessments=assessments)
    return MatchingSelection("UNKNOWN", "UNVERIFIED_HISTORY", assessments=assessments)


def select_verified_matching(cursor, cvid, viec_lam_id, *, current_inputs):
    """SELECT-only adapter; caller owns authorization, cursor and transaction.

    The caller explicitly decides whether a verified, scoped refresh is safe.
    SQL errors propagate to the caller; they are not a reason to calculate AI.
    """
    _, error = _current_metadata(current_inputs, cvid, viec_lam_id)
    if error is not None:
        return MatchingSelection("UNKNOWN", error)
    cursor.execute(_HISTORY_SQL, (cvid, viec_lam_id))
    columns = [column[0] for column in cursor.description]
    if len(set(columns)) != len(columns) or set(columns) != set(_HISTORY_COLUMNS):
        return MatchingSelection("UNKNOWN", "HISTORY_PROJECTION_INVALID")
    rows = cursor.fetchall()
    if any(len(row) != len(columns) for row in rows):
        return MatchingSelection("UNKNOWN", "HISTORY_PROJECTION_INVALID")
    return assess_matching_history([dict(zip(columns, row)) for row in rows],
                                   cvid, viec_lam_id, current_inputs=current_inputs)
