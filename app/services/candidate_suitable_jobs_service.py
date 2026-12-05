"""Read-only recent-job Matching for the authenticated candidate's default CV.

The caller owns the connection and read transaction. This service never owns a
connection, calls a writer, commits, logs source data, or changes saved analyses.
Rule parsers/engine are the existing local implementations; calculations without
verified reusable history stay request-local.
"""

from collections import defaultdict, OrderedDict
from contextlib import contextmanager
from copy import deepcopy
from datetime import date, datetime, timedelta
from decimal import Decimal
import math
import json
from threading import Lock
from time import monotonic

from app.services import matching_service as matching
from app.services.cv_summary_service import (
    load_current_saved_summary, verify_saved_summary, CVSummaryError,
)
from app.services.job_expiry_service import business_date
from app.services.matching_input_service import (
    CV_FEATURE_FIELDS, JD_FEATURE_FIELDS, fingerprint_component, fingerprint_jd_source,
)
from app.services.matching_metadata_service import (
    capture_pipeline_contract, capture_cv_context, complete_cv_context,
    build_current_matching_metadata, finalize_matching_metadata,
    matching_pipeline_batch, MatchingPipelineChanged, MatchingPipelineUnavailable,
)
from app.services.matching_selection_service import (
    prepare_current_matching_inputs, assess_matching_history,
)
from app.services.matching_assessment_service import public_assessment_fields
from app.services.jd_requirement_source_service import (
    resolve_job_requirements, ensure_job_requirements, JDRequirementsConflict,
)
from app.services.workplace_location_service import (
    load_province_catalog, get_province, resolve_workplace, workplace_matches,
)


class SuitableJobsError(ValueError):
    """Only safe constant text/state may leave this module."""

    def __init__(self, message, state="UNAVAILABLE", status=503):
        super().__init__(message)
        self.message = message
        self.state = state
        self.status = status


_CV_SQL = """
    SELECT UV.UngVienID, CV.CVID, CV.TieuDeCV, CV.TenFile,
           CV.DuongDanFile, CV.NoiDungTrichXuat, CV.TrangThai
    FROM UngVien UV WITH (HOLDLOCK)
    LEFT JOIN CV WITH (HOLDLOCK)
      ON CV.UngVienID = UV.UngVienID AND CV.LaCVMacDinh = 1
    WHERE UV.TaiKhoanID = ?
"""
_LOCATION_SQL = """
    SELECT DiaDiemID, Tinh_ThanhPho, QuanHuyen
    FROM DiaDiem WITH (HOLDLOCK)
    WHERE DiaDiemID = ?
"""
_PROVINCE_LOCATIONS_SQL = """
    SELECT DiaDiemID, Tinh_ThanhPho, QuanHuyen
    FROM DiaDiem WITH (HOLDLOCK)
    WHERE Tinh_ThanhPho COLLATE Latin1_General_100_BIN2 = ? COLLATE Latin1_General_100_BIN2
      AND DATALENGTH(Tinh_ThanhPho) = DATALENGTH(?)
    ORDER BY DiaDiemID
"""
_JOB_FIELDS = (
    "ViecLamID", "NguoiDangID", "TieuDe", "MoTa", "YeuCau", "QuyenLoi",
    "DiaDiem", "DiaDiemID", "HinhThucLamViec", "MucLuongMin", "MucLuongMax",
    "MucLuongHienThi", "KinhNghiemToiThieu", "TrinhDoToiThieu",
    "SoLuongTuyen", "NgayDang", "HanUngTuyen", "TrangThai", "CongTyID",
    "TenCongTy", "TrangThaiXacMinh", "TenNguoiDang", "NganhNgheID", "TenNganh",
)
_ELIGIBLE_SQL = """
    VL.TrangThai = 'DANG_TUYEN'
    AND (VL.HanUngTuyen IS NULL OR CAST(VL.HanUngTuyen AS date) >= ?)
    AND VL.NgayDang >= DATEADD(DAY, -7, ?) AND VL.NgayDang <= ?
    AND VL.DiaDiemID = ?
"""
_UNLINKED_JOBS_SQL = """
    SELECT COUNT_BIG(*) AS UnlinkedLocationJobCount
    FROM ViecLam VL WITH (HOLDLOCK)
    WHERE VL.TrangThai = 'DANG_TUYEN'
      AND (VL.HanUngTuyen IS NULL OR CAST(VL.HanUngTuyen AS date) >= ?)
      AND VL.NgayDang >= DATEADD(DAY, -7, ?) AND VL.NgayDang <= ?
      AND VL.DiaDiemID IS NULL
"""
_JOBS_SQL = """
    SELECT VL.ViecLamID, VL.NguoiDangID, VL.TieuDe, VL.MoTa, VL.YeuCau,
           VL.QuyenLoi, VL.DiaDiem, VL.DiaDiemID, VL.HinhThucLamViec, VL.MucLuongMin,
           VL.MucLuongMax, VL.MucLuongHienThi, VL.KinhNghiemToiThieu,
           VL.TrinhDoToiThieu, VL.SoLuongTuyen, VL.NgayDang,
           VL.HanUngTuyen, VL.TrangThai, VL.CongTyID, CT.TenCongTy,
           CT.TrangThaiXacMinh, NTD.HoTen AS TenNguoiDang,
           NN.NganhNgheID, NN.TenNganh
    FROM ViecLam VL WITH (HOLDLOCK)
    LEFT JOIN CongTy CT WITH (HOLDLOCK) ON CT.CongTyID = VL.CongTyID
    LEFT JOIN NhaTuyenDung NTD WITH (HOLDLOCK) ON NTD.NhaTuyenDungID = VL.NguoiDangID
    LEFT JOIN NganhNghe NN WITH (HOLDLOCK) ON NN.NganhNgheID = VL.NganhNgheID
    WHERE """ + _ELIGIBLE_SQL + """
    ORDER BY VL.NgayDang DESC, VL.ViecLamID DESC
"""
_HISTORY_FIELDS = (
    "MatchingID", "CVID", "ViecLamID", "PhanTichCVID", "PhanTichJDID",
    "DiemTong", "DiemKyNang", "DiemKinhNghiem", "DiemHocVan", "GiaiThich",
    "SnapshotPhanTichCVID", "SnapshotCVID", "SnapshotCVStatus", "SnapshotCVJSON",
    "SnapshotPhanTichJDID", "SnapshotViecLamID", "SnapshotJDStatus", "SnapshotJDJSON",
)
_HISTORY_SQL = """
    SELECT KQ.MatchingID, KQ.CVID, KQ.ViecLamID, KQ.PhanTichCVID,
           KQ.PhanTichJDID, KQ.DiemTong, KQ.DiemKyNang,
           KQ.DiemKinhNghiem, KQ.DiemHocVan, KQ.GiaiThich,
           PC.PhanTichCVID AS SnapshotPhanTichCVID,
           PC.CVID AS SnapshotCVID, PC.TrangThai AS SnapshotCVStatus,
           PC.KetQuaJSON AS SnapshotCVJSON,
           PJ.PhanTichJDID AS SnapshotPhanTichJDID,
           PJ.ViecLamID AS SnapshotViecLamID, PJ.TrangThai AS SnapshotJDStatus,
           PJ.KetQuaJSON AS SnapshotJDJSON
    FROM KetQuaMatching KQ WITH (HOLDLOCK)
    INNER JOIN ViecLam VL WITH (HOLDLOCK) ON VL.ViecLamID = KQ.ViecLamID
    LEFT JOIN PhanTichCV PC WITH (HOLDLOCK) ON PC.PhanTichCVID = KQ.PhanTichCVID
    LEFT JOIN PhanTichJD PJ WITH (HOLDLOCK) ON PJ.PhanTichJDID = KQ.PhanTichJDID
    WHERE KQ.CVID = ? AND """ + _ELIGIBLE_SQL + """
    ORDER BY KQ.MatchingID DESC
"""
_NATIONAL_JOB_FIELDS = _JOB_FIELDS + ("WorkplaceLocationID", "WorkplaceProvince", "WorkplaceDistrict")
_RECENT_JOBS_SQL = _JOBS_SQL.replace(
    "NN.NganhNgheID, NN.TenNganh", """NN.NganhNgheID, NN.TenNganh,
           DD.DiaDiemID AS WorkplaceLocationID, DD.Tinh_ThanhPho AS WorkplaceProvince,
           DD.QuanHuyen AS WorkplaceDistrict"""
).replace("    WHERE ", "    LEFT JOIN DiaDiem DD WITH (HOLDLOCK) ON DD.DiaDiemID = VL.DiaDiemID\n    WHERE ", 1
).replace("    AND VL.DiaDiemID = ?", "")
_RECENT_HISTORY_SQL = _HISTORY_SQL.replace("    AND VL.DiaDiemID = ?", "")


def _national_history_sql(job_ids):
    if (not isinstance(job_ids, tuple) or not 0 < len(job_ids) <= 2000
            or any(not _id(value) for value in job_ids)
            or len(set(job_ids)) != len(job_ids)):
        raise SuitableJobsError("Không thể xác minh phạm vi việc làm đã chọn.")
    predicate = " AND KQ.ViecLamID IN (" + ", ".join("?" for _ in job_ids) + ")\n"
    return _RECENT_HISTORY_SQL.replace("    ORDER BY", predicate + "    ORDER BY", 1)


def _id(value):
    return type(value) is int and 0 < value <= 2147483647


def _rows(cursor, sql, params, expected):
    cursor.execute(sql, params)
    columns = tuple(column[0] for column in cursor.description)
    values = cursor.fetchall()
    if (len(columns) != len(set(columns)) or set(columns) != set(expected)
            or any(len(row) != len(columns) for row in values)):
        raise SuitableJobsError("Không thể xác minh dữ liệu việc làm phù hợp.")
    return [dict(zip(columns, row)) for row in values]


def _default_cv(cursor, account_id):
    expected = ("UngVienID", "CVID", "TieuDeCV", "TenFile", "DuongDanFile",
                "NoiDungTrichXuat", "TrangThai")
    rows = _rows(cursor, _CV_SQL, (account_id,), expected)
    if not rows:
        raise SuitableJobsError("Không tìm thấy hồ sơ ứng viên.", "PROFILE_UNAVAILABLE", 404)
    if len(rows) != 1 or not _id(rows[0]["UngVienID"]):
        raise SuitableJobsError("Không thể xác định duy nhất CV mặc định.", "DEFAULT_CV_AMBIGUOUS", 409)
    row = rows[0]
    if row["CVID"] is not None and not _id(row["CVID"]):
        raise SuitableJobsError("Không thể xác minh CV mặc định.", "CV_ANALYSIS_UNAVAILABLE", 409)
    return row


def _payload(state, cv_id=None, data=None, message=None, unavailable=0, issues=None):
    data = [] if data is None else data
    result = {"success": True, "State": state, "DefaultCVID": cv_id,
              "total": len(data), "data": data}
    if message:
        result["message"] = message
    if unavailable:
        result["AnalysisUnavailableCount"] = unavailable
    if issues:
        # Public job IDs and constant stage codes only; no exception text,
        # fingerprints, filesystem paths or private CV/snapshot content.
        result["AnalysisIssues"] = issues
    return result


def _recent(job, now, today):
    posted = job.get("NgayDang")
    deadline = job.get("HanUngTuyen")
    if isinstance(deadline, datetime):
        deadline = deadline.date()
    return (job.get("TrangThai") == "DANG_TUYEN"
            and isinstance(posted, datetime) and posted.tzinfo is None
            and now - timedelta(days=7) <= posted <= now
            and (deadline is None or type(deadline) is date and deadline >= today))


def _eligible(job, now, today, location_ids):
    return (_recent(job, now, today) and _id(job.get("DiaDiemID"))
            and job["DiaDiemID"] in location_ids)


def _scoped_sql(sql, location_ids):
    """Bind only verified workplace IDs; never interpolate names or user SQL."""
    if (not isinstance(location_ids, tuple) or not 0 < len(location_ids) <= 1000
            or any(not _id(value) for value in location_ids)
            or len(set(location_ids)) != len(location_ids)
            or sql.count("VL.DiaDiemID = ?") != 1):
        raise SuitableJobsError("Không thể xác minh phạm vi địa điểm làm việc.")
    if len(location_ids) == 1:
        return sql
    predicate = "VL.DiaDiemID IN (" + ", ".join("?" for _ in location_ids) + ")"
    return sql.replace("VL.DiaDiemID = ?", predicate, 1)


class _FeatureCache:
    """Bounded, process-local parsed features; no source text, scores or SQL.

    Entries are published only after the batch's final provenance validation.
    Never substitute this cache for ownership, current-source or date checks.
    """

    def __init__(self, maxsize=256, ttl=120):
        self._entries = OrderedDict()
        self._lock = Lock()
        self._maxsize, self._ttl = maxsize, ttl

    def get(self, key):
        if key is None:
            return None
        with self._lock:
            entry = self._entries.pop(key, None)
            if entry is None or monotonic() - entry[0] >= self._ttl:
                return None
            self._entries[key] = entry
            return deepcopy(entry[1])

    def put(self, key, features):
        if key is None:
            return
        with self._lock:
            self._entries.pop(key, None)
            self._entries[key] = (monotonic(), deepcopy(features))
            while len(self._entries) > self._maxsize:
                self._entries.popitem(last=False)


_FEATURE_CACHE = _FeatureCache()
# Same-account requests must not amplify parser CPU after browser fetch aborts.
# Stripes bound lock memory; unrelated stripes never wait for each other's AI.
_ANALYSIS_LOCKS = tuple(Lock() for _ in range(128))


@contextmanager
def _analysis_batch(account_id):
    lock = _ANALYSIS_LOCKS[account_id % len(_ANALYSIS_LOCKS)]
    if not lock.acquire(timeout=10):
        raise SuitableJobsError("Hệ thống đang xử lý CV của bạn. Vui lòng thử lại.")
    staged = []
    try:
        with matching_pipeline_batch():
            yield staged
        for key, features in staged:
            _FEATURE_CACHE.put(key, features)
    finally:
        lock.release()


def _cv_cache_key(account_id, cv, source_context, pipeline):
    try:
        if not _id(account_id) or not _id(cv["CVID"]):
            return None
        if (source_context is None or pipeline is None
                or not isinstance(pipeline.contract, dict) or not pipeline.contract):
            return None
        content = {
            "account": account_id, "cv": cv["CVID"],
            "kind": source_context.source_kind, "day": source_context.analysis_day,
            "source": source_context.source_hash, "pipeline": pipeline.contract,
        }
        return fingerprint_component({"key": json.dumps(content, ensure_ascii=False,
            allow_nan=False, separators=(",", ":")).encode("utf-8")},
            version="candidate-cv-features-v1")
    except (AttributeError, TypeError, ValueError, KeyError):
        return None


def _jd_cache_key(account_id, cv_id, job, pipeline):
    try:
        if (not _id(account_id) or not _id(cv_id) or pipeline is None
                or not isinstance(pipeline.contract, dict) or not pipeline.contract):
            return None
        content = {
            "account": account_id, "cv": cv_id,
            "source": fingerprint_jd_source(job), "pipeline": pipeline.contract,
        }
        return fingerprint_component({"key": json.dumps(content, ensure_ascii=False,
            allow_nan=False, separators=(",", ":")).encode("utf-8")},
            version="candidate-jd-features-v1")
    except (AttributeError, TypeError, ValueError, KeyError):
        return None


def _prepare_cv(cv, account_id=None, staged=None, *, cursor=None, summary=None):
    # Read the same saved result as the chosen-CV Matching path. The default
    # identity still comes exclusively from the protected SQL account scope.
    if summary is None:
        summary = load_current_saved_summary(cursor, cv["CVID"], lock=True)
    if summary is None:
        raise ValueError("CV_SUMMARY_UNAVAILABLE")
    pipeline = capture_pipeline_contract()
    source_context = capture_cv_context(summary["source_payload"], source_kind="SAVED_SUMMARY")
    if source_context is None or pipeline is None:
        raise ValueError("CV_CONTEXT_UNAVAILABLE")
    key = _cv_cache_key(account_id, cv, source_context, pipeline)
    features = _FEATURE_CACHE.get(key)
    if features is not None:
        context = complete_cv_context(source_context, features)
        if context is None:
            raise ValueError("CV_CONTEXT_UNAVAILABLE")
        return features, source_context, context, pipeline
    features = deepcopy(summary["features"])
    if not isinstance(features, dict) or not features:
        raise ValueError("CV_ANALYSIS_UNAVAILABLE")
    # Keep only exact scorer inputs, retaining missing keys/NULL/order/duplicates.
    features = {field: deepcopy(features[field]) for field in CV_FEATURE_FIELDS
                if field in features}
    context = complete_cv_context(source_context, features)
    if context is None or pipeline is None:
        raise ValueError("CV_CONTEXT_UNAVAILABLE")
    if key is not None and staged is not None:
        staged.append((key, deepcopy(features)))
    return features, source_context, context, pipeline


def _jd_features(job):
    # Use the same evidence and conflict gate as the explicit Matching writer.
    parts = []
    if job["TieuDe"]:
        parts.append(str(job["TieuDe"]))
    if job["MoTa"]:
        parts.append("MÔ TẢ CÔNG VIỆC:\n" + str(job["MoTa"]))
    if job["YeuCau"]:
        parts.append("YÊU CẦU:\n" + str(job["YeuCau"]))
    if not parts:
        raise ValueError("JD_SOURCE_UNAVAILABLE")
    features = matching.phan_tich_jd("\n\n".join(parts))
    if not isinstance(features, dict) or not features:
        raise ValueError("JD_ANALYSIS_UNAVAILABLE")
    return ensure_job_requirements(resolve_job_requirements(job, features))


def _cached_jd_features(job, account_id, cv_id, pipeline, staged):
    key = _jd_cache_key(account_id, cv_id, job, pipeline)
    features = _FEATURE_CACHE.get(key)
    if features is None:
        parsed = _jd_features(job)
        features = {field: deepcopy(parsed[field]) for field in JD_FEATURE_FIELDS
                    if field in parsed}
        if key is not None:
            staged.append((key, deepcopy(features)))
    return features


def _score(value):
    if (isinstance(value, bool) or not isinstance(value, (int, float, Decimal))
            or not math.isfinite(float(value)) or not 0 <= value <= 100):
        raise ValueError("MATCHING_SCORE_INVALID")
    return float(value)


def _context_valid(source_context, cv_features, pipeline, job, jd_features, expected):
    context = complete_cv_context(source_context, cv_features)
    metadata = build_current_matching_metadata(
        job=job, cv_features=cv_features, jd_features=jd_features,
        cv_context=context, pipeline_context=pipeline,
    )
    metadata = finalize_matching_metadata(
        metadata, cv_features=cv_features, jd_features=jd_features,
        pipeline_context=pipeline,
    )
    return metadata is not None and metadata == expected


def _national_scope(cursor, province_key):
    clock = _rows(cursor, "SELECT GETDATE() AS SqlNow", (), ("SqlNow",))
    if (len(clock) != 1 or not isinstance(clock[0]["SqlNow"], datetime)
            or clock[0]["SqlNow"].tzinfo is not None):
        raise SuitableJobsError("Không thể xác minh thời điểm đăng tuyển.")
    now, today = clock[0]["SqlNow"], business_date()
    params = (today, now, now)
    recent = _rows(cursor, _RECENT_JOBS_SQL, params, _NATIONAL_JOB_FIELDS)
    ids = [job["ViecLamID"] for job in recent]
    if any(not _id(value) for value in ids) or len(set(ids)) != len(ids):
        raise SuitableJobsError("Không thể xác minh dữ liệu việc làm phù hợp.")
    jobs, resolutions, unresolved = [], {}, 0
    for job in recent:
        # Defensive validation occurs before even the bounded workplace parser.
        if not _recent(job, now, today):
            continue
        resolution = resolve_workplace(job)
        if resolution["source"] == "UNKNOWN":
            unresolved += 1
        elif workplace_matches(resolution, province_key):
            jobs.append(job)
            resolutions[job["ViecLamID"]] = resolution["source"]
    return jobs, params, resolutions, unresolved


def get_candidate_suitable_jobs(cursor, account_id, location_id=None, location_scope="DIA_DIEM", *, province_key=None):
    """Return recent active jobs scoring >=60, without any DML or commit.

    Ownership comes only from the JWT-account ID passed by the protected route.
    HOLDLOCK stabilizes database sources until the caller ends its transaction;
    source bytes/parser context are also rechecked before publication. No cycle
    columns or employer suggestion windows are used.
    """
    if not _id(account_id):
        raise SuitableJobsError("Phiên đăng nhập không hợp lệ.", "UNAUTHORIZED", 401)
    national = province_key is not None
    province = None
    if national:
        if location_id is not None or location_scope != "DIA_DIEM":
            raise SuitableJobsError("Phạm vi địa điểm không hợp lệ.", "LOCATION_INVALID", 400)
        try:
            province = get_province(province_key)
        except Exception:
            raise SuitableJobsError("Danh mục tỉnh/thành phố chưa khả dụng. Vui lòng thử lại.") from None
        if province is None:
            raise SuitableJobsError("Vui lòng chọn tỉnh/thành phố hợp lệ từ danh mục.", "LOCATION_INVALID", 400)
    elif location_id is None:
        raise SuitableJobsError("Vui lòng chọn địa điểm làm việc.", "LOCATION_REQUIRED", 400)
    elif not _id(location_id):
        raise SuitableJobsError("Địa điểm làm việc không hợp lệ.", "LOCATION_INVALID", 400)
    if type(location_scope) is not str or location_scope not in ("DIA_DIEM", "TINH_THANH"):
        raise SuitableJobsError("Phạm vi địa điểm làm việc không hợp lệ.", "LOCATION_INVALID", 400)

    location_ids = (location_id,)
    unlinked_count = None
    resolutions, unresolved = {}, 0

    def payload(*args, **kwargs):
        result = _payload(*args, **kwargs)
        if national:
            result.update(ProvinceKey=province_key, ProvinceName=province["name"],
                          ProvinceCatalogVersion=load_province_catalog()["catalog_version"],
                          UnresolvedLocationJobCount=unresolved)
        else:
            result["DiaDiemID"] = location_id
            result["PhamViDiaDiem"] = location_scope
            result["PhamViDiaDiemIDs"] = list(location_ids)
            if unlinked_count is not None:
                result["UnlinkedLocationJobCount"] = unlinked_count
        return result

    try:
        if national:
            jobs, params, resolutions, unresolved = _national_scope(cursor, province_key)
            if not jobs:
                return payload("EMPTY", message="Chưa có việc làm phù hợp tại khu vực đã chọn trong 7 ngày gần đây.")
        else:
            locations = _rows(cursor, _LOCATION_SQL, (location_id,),
                              ("DiaDiemID", "Tinh_ThanhPho", "QuanHuyen"))
            if (len(locations) != 1 or not _id(locations[0]["DiaDiemID"])
                    or locations[0]["DiaDiemID"] != location_id
                    or not any(isinstance(locations[0][key], str) and locations[0][key].strip()
                               for key in ("Tinh_ThanhPho", "QuanHuyen"))):
                raise SuitableJobsError("Địa điểm đã chọn không tồn tại hoặc không còn khả dụng.",
                                        "LOCATION_INVALID", 400)
            if location_scope == "TINH_THANH":
                province = locations[0]["Tinh_ThanhPho"]
                if not isinstance(province, str) or not province.strip():
                    raise SuitableJobsError("Địa điểm đã chọn chưa có thông tin tỉnh/thành phố hợp lệ.",
                                            "LOCATION_INVALID", 400)
                # The province name is read from the selected existing row, never
                # supplied by the client or inferred from a company's address.
                members = _rows(cursor, _PROVINCE_LOCATIONS_SQL, (province, province),
                                ("DiaDiemID", "Tinh_ThanhPho", "QuanHuyen"))
                location_ids = tuple(row["DiaDiemID"] for row in members)
                if (not 0 < len(location_ids) <= 1000
                        or any(not _id(value) for value in location_ids)
                        or len(set(location_ids)) != len(location_ids)
                        or location_id not in location_ids
                        or any(row["Tinh_ThanhPho"] != province for row in members)):
                    raise SuitableJobsError("Không thể xác minh các địa điểm thuộc tỉnh/thành phố đã chọn.")
            clock = _rows(cursor, "SELECT GETDATE() AS SqlNow", (), ("SqlNow",))
            if (len(clock) != 1 or not isinstance(clock[0]["SqlNow"], datetime)
                    or clock[0]["SqlNow"].tzinfo is not None):
                raise SuitableJobsError("Không thể xác minh thời điểm đăng tuyển.")
            now, today = clock[0]["SqlNow"], business_date()
            # The exact district is one ID; province scope is the verified set of
            # existing IDs sharing its structured, exact stored province name.
            params = (today, now, now, *location_ids)
            jobs = _rows(cursor, _scoped_sql(_JOBS_SQL, location_ids), params, _JOB_FIELDS)
            ids = [job["ViecLamID"] for job in jobs]
            if any(not _id(value) for value in ids) or len(ids) != len(set(ids)):
                raise SuitableJobsError("Không thể xác minh dữ liệu việc làm phù hợp.")
            jobs = [job for job in jobs if _eligible(job, now, today, location_ids)]
            if not jobs:
                counts = _rows(cursor, _UNLINKED_JOBS_SQL, (today, now, now),
                               ("UnlinkedLocationJobCount",))
                if (len(counts) != 1 or type(counts[0]["UnlinkedLocationJobCount"]) is not int
                        or counts[0]["UnlinkedLocationJobCount"] < 0):
                    raise SuitableJobsError("Không thể xác minh dữ liệu địa điểm của tin tuyển dụng.")
                unlinked_count = counts[0]["UnlinkedLocationJobCount"]
                return payload("EMPTY", message="Chưa có việc làm còn tuyển trong 7 ngày gần đây có địa điểm đã liên kết thuộc phạm vi bạn chọn.")
        # Only eligible jobs justify loading/parsing the candidate's source CV.
        cv = _default_cv(cursor, account_id)
        cv_id = cv["CVID"]
        if cv_id is None:
            return payload("NO_DEFAULT_CV", message="Vui lòng đặt một CV mặc định để xem việc làm phù hợp.")
        if cv["TrangThai"] != "HOAT_DONG":
            return payload("CV_ANALYSIS_UNAVAILABLE", cv_id,
                           message="CV mặc định chưa khả dụng. Vui lòng kiểm tra lại CV.")
        # Reuse one request-local contract, with full validation at both
        # boundaries before any payload can leave this read-only transaction.
        with _analysis_batch(account_id) as staged:
            try:
                summary = load_current_saved_summary(cursor, cv_id, lock=True)
                cv_features, source_context, cv_context, pipeline = _prepare_cv(
                    cv, account_id, staged, cursor=cursor, summary=summary)
            except Exception:
                return payload("CV_ANALYSIS_UNAVAILABLE", cv_id,
                                message="Chưa có bản phân tích CV mặc định còn hiệu lực. Vui lòng mở CV, phân tích và lưu thông tin trước khi xem việc làm phù hợp.")

            if national:
                selected_ids = tuple(job["ViecLamID"] for job in jobs)
                history = []
                for offset in range(0, len(selected_ids), 2000):
                    batch_ids = selected_ids[offset:offset + 2000]
                    history.extend(_rows(cursor, _national_history_sql(batch_ids),
                                         (cv_id, *params, *batch_ids), _HISTORY_FIELDS))
            else:
                history = _rows(cursor, _scoped_sql(_HISTORY_SQL, location_ids),
                                (cv_id, *params), _HISTORY_FIELDS)
            by_job = defaultdict(list)
            eligible_ids = {job["ViecLamID"] for job in jobs}
            for record in history:
                if record["CVID"] != cv_id or record["ViecLamID"] not in eligible_ids:
                    raise SuitableJobsError("Không thể xác minh phạm vi kết quả Matching.")
                by_job[record["ViecLamID"]].append(record)

            result, unavailable, checks, issues = [], 0, [], []
            for job in jobs:
                stage = "JD_ANALYSIS"
                try:
                    jd_features = _cached_jd_features(job, account_id, cv_id, pipeline, staged)
                    stage = "INPUT_VERIFICATION"
                    current = prepare_current_matching_inputs(
                        cv=cv, job=job, cv_features=cv_features, jd_features=jd_features,
                        cv_context=cv_context, pipeline_context=pipeline,
                    )
                    if current is None:
                        raise ValueError("MATCHING_CONTEXT_UNAVAILABLE")
                    stage = "HISTORY_VERIFICATION"
                    selected = assess_matching_history(
                        by_job[job["ViecLamID"]], cv_id, job["ViecLamID"],
                        current_inputs=current,
                    )
                    matching_id = None
                    assessment = {}
                    if selected.status == "FRESH":
                        matches = [row for row in by_job[job["ViecLamID"]]
                                   if row["MatchingID"] == selected.matching_id]
                        if len(matches) != 1:
                            raise ValueError("MATCHING_REFERENCE_INVALID")
                        score = _score(matches[0]["DiemTong"])
                        matching_id = selected.matching_id
                        assessment = public_assessment_fields(matches[0]['GiaiThich'])
                    elif selected.status in ("STALE", "UNKNOWN"):
                        # Pure current engine; never calculate_cv_job_matching(),
                        # resolve_current_matching(), or tinh_va_luu_matching().
                        stage = "CURRENT_SCORING"
                        computed = matching.tinh_matching(cv_features, jd_features)
                        score = _score(computed["DiemPhuHop"])
                        assessment = public_assessment_fields(computed)
                    else:
                        raise ValueError("MATCHING_CONTEXT_UNAVAILABLE")
                    stage = "SOURCE_VERIFICATION"
                    if not _context_valid(source_context, cv_features, pipeline, job,
                                          jd_features, current.metadata):
                        raise ValueError("MATCHING_INPUTS_CHANGED")
                    checks.append((job, jd_features, current.metadata))
                    if score >= 60:
                        item = {key: job[key] for key in _JOB_FIELDS}
                        item.update(DiemPhuHop=score, MatchingID=matching_id)
                        item.update(assessment)
                        item.update(MatchingFreshness='FRESH', MatchingNeedsRecalculation=False)
                        if national:
                            item.update(MatchedProvinceKey=province_key,
                                        WorkplaceLocationSource=resolutions[job["ViecLamID"]])
                        result.append(item)
                except JDRequirementsConflict:
                    unavailable += 1
                    issues.append({"ViecLamID": job["ViecLamID"], "Stage": "JD_SOURCE_CONFIRMATION",
                                   "Code": "JD_REQUIREMENTS_CONFIRMATION_REQUIRED"})
                except Exception:
                    unavailable += 1
                    issues.append({"ViecLamID": job["ViecLamID"], "Stage": stage,
                                   "Code": "ANALYSIS_UNAVAILABLE"})

            # A different current default must never receive the old CV's scores.
            if _default_cv(cursor, account_id) != cv:
                raise SuitableJobsError("CV mặc định vừa thay đổi. Vui lòng tải lại.", "INPUTS_CHANGED", 409)
            if not verify_saved_summary(cursor, cv_id, summary, lock=True):
                raise SuitableJobsError("Thông tin CV vừa thay đổi. Vui lòng tải lại.", "INPUTS_CHANGED", 409)
            if any(not _context_valid(source_context, cv_features, pipeline, job, jd, metadata)
                   for job, jd, metadata in checks):
                raise SuitableJobsError("Đầu vào Matching vừa thay đổi. Vui lòng tải lại.", "INPUTS_CHANGED", 409)
            result.sort(key=lambda item: (item["DiemPhuHop"], item["NgayDang"], item["ViecLamID"]), reverse=True)
            for item in result:
                for key, value in tuple(item.items()):
                    if isinstance(value, (datetime, date)):
                        item[key] = value.isoformat()
            state = "PARTIAL" if unavailable else "READY" if result else "EMPTY"
            message = ("Một số công việc chưa thể xác minh điểm phù hợp. Vui lòng thử lại."
                       if unavailable else None if result
                       else "Chưa có việc làm phù hợp trong 7 ngày gần đây")
            if any(item["Code"] == "JD_REQUIREMENTS_CONFIRMATION_REQUIRED" for item in issues):
                message = "Một số tin có yêu cầu mâu thuẫn cần nhà tuyển dụng xác nhận; chưa tính điểm cho những tin đó."
            return payload(state, cv_id, result, message, unavailable, issues)
    except MatchingPipelineChanged:
        raise SuitableJobsError("Đầu vào Matching vừa thay đổi. Vui lòng tải lại.", "INPUTS_CHANGED", 409) from None
    except MatchingPipelineUnavailable:
        raise SuitableJobsError("Chưa thể xác minh đầu vào Matching. Vui lòng thử lại.") from None
    except SuitableJobsError:
        raise
    except Exception:
        raise SuitableJobsError("Không thể tải việc làm phù hợp. Vui lòng thử lại.") from None
