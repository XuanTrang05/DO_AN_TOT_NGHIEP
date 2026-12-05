import json
import os
import copy
import hashlib
import math
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from app.storage import cv_root, resolve_files_path

from ai.pdf_parser import trich_xuat_text_tu_pdf
from ai.cv_ai_parser import phan_tich_cv
from ai.jd_parser import phan_tich_jd
from ai.matching_engine import tinh_matching, TRONG_SO
from ai.matching_policy import public_scoring_metadata
from app.services.matching_input_service import METADATA_KEY, fingerprint_cv_features
from app.services.cv_summary_service import (
    load_current_saved_summary, verify_saved_summary, verify_summary_source,
)
from app.services.cv_default_lock_service import lock_candidate_default
from app.services.jd_requirement_source_service import resolve_job_requirements, ensure_job_requirements
from app.services.matching_metadata_service import (
    capture_pipeline_contract, capture_cv_context, complete_cv_context,
    build_current_matching_metadata, finalize_matching_metadata,
)


CV_MODEL_NAME = "cv-rule-parser"
CV_MODEL_VERSION = "v25-clean"
JD_MODEL_NAME = "jd-rule-parser"
JD_MODEL_VERSION = "v1"
MATCHING_MODEL_NAME = "rule-based-matching"
MATCHING_MODEL_VERSION = "v2-five-criteria"
ROOT_DIR = Path(__file__).resolve().parents[2]


def to_json(data):
    return json.dumps(data, ensure_ascii=False, default=str)


def tim_duong_dan_cv(ten_file, duong_dan_db):
    candidates = []
    if ten_file:
        try:
            candidates.append(resolve_files_path("files/cv/" + str(ten_file), project_root=ROOT_DIR))
        except ValueError:
            pass
    if duong_dan_db:
        path_text = str(duong_dan_db).strip()
        try:
            candidates.append(resolve_files_path(path_text, project_root=ROOT_DIR))
        except ValueError:
            pass
    for path in candidates:
        if path.exists():
            return path
    return None


def phan_tram_diem(diem_tho, trong_so, co_ap_dung):
    if not co_ap_dung:
        return None
    if trong_so <= 0:
        return None
    return round(float(diem_tho) / float(trong_so) * 100, 2)


def tinh_diem_ky_nang_phan_tram(matching_result, jd_data):
    # New results score required skills only; preferred JD text is not promoted.
    detail = public_scoring_metadata(matching_result)["ScoringDetails"].get("KyNangBatBuoc")
    if detail is not None:
        return detail["Percent"]
    required = jd_data.get("KyNangBatBuoc") or []
    if not required:
        return None
    matched = matching_result.get("KyNangBatBuocPhuHop", []) or []
    return round(len(matched) / len(required) * 100, 2)


def new_matching_scoring_metadata(matching):
    """Never publish a new result with unknown or legacy scoring metadata."""
    metadata = public_scoring_metadata(matching)
    if (not metadata["ScoringPolicy"] or metadata["ScoringPolicy"]["Version"] != 2
            or set(metadata["ScoringDetails"]) != set(TRONG_SO)
            or metadata["ScoreStatus"] not in {"SCORED", "NO_APPLICABLE_CRITERIA"}):
        raise RuntimeError("MATCHING_SCORING_POLICY_UNVERIFIED")
    return metadata


@dataclass(frozen=True, repr=False)
class PreparedMatchingInputs:
    """Request-local parser outputs; never expose source text or proof in repr."""

    cv: dict = field(repr=False)
    job: dict = field(repr=False)
    cv_features: dict = field(repr=False)
    jd_features: dict = field(repr=False)
    cv_context: object = field(repr=False)
    source_context: object = field(repr=False)
    pipeline_context: object = field(repr=False)
    metadata: object = field(repr=False)
    file_cv: object = field(repr=False)
    text_cv: str = field(repr=False)
    saved_summary: object = field(repr=False, default=None)


_PREPARED_SCORE_SEAL = object()


@dataclass(frozen=True, repr=False)
class PreparedMatchingScore:
    """Process-local scoring proof, never a durable task or a public response."""

    result: dict = field(repr=False)
    proof: str = field(repr=False)
    seal: object = field(repr=False)


def _prepared_proof_value(value):
    """Typed encoding: never equate Decimal, string, bool, integer or float."""
    if value is None or type(value) in (bool, int, str):
        return [type(value).__name__, value]
    if type(value) is float and math.isfinite(value):
        return ["float", value.hex()]
    if isinstance(value, Decimal) and value.is_finite():
        return ["Decimal", str(value)]
    if type(value) in (list, tuple):
        return [type(value).__name__, [_prepared_proof_value(item) for item in value]]
    if type(value) is dict and all(type(key) is str for key in value):
        return ["dict", [[key, _prepared_proof_value(value[key])]
                         for key in sorted(value)]]
    raise ValueError("MATCHING_PREPARED_PROOF_UNSUPPORTED")


def _prepared_score_proof(prepared, result):
    # Bind exact parser outputs and metadata, including list order, duplicates,
    # null and zero. The digest stays in memory and is never written to logs.
    payload = {
        "CV": prepared.cv, "Job": prepared.job,
        "CVFeatures": prepared.cv_features, "JDFeatures": prepared.jd_features,
        "Metadata": prepared.metadata, "Text": prepared.text_cv,
        "File": str(prepared.file_cv) if prepared.file_cv is not None else None,
        "Summary": prepared.saved_summary, "Result": result,
    }
    encoded = json.dumps(_prepared_proof_value(payload), ensure_ascii=False,
                         allow_nan=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _valid_prepared_score_result(result):
    if not isinstance(result, dict):
        return False
    numeric = ("DiemPhuHop", "TongDiemTho", "TongTrongSoApDung")
    for key in numeric:
        value = result.get(key)
        if (type(value) not in (int, float) or not math.isfinite(value)
                or value < 0):
            return False
    if result["DiemPhuHop"] > 100:
        return False
    details = result.get("ChiTietDiem")
    if not isinstance(details, dict):
        return False
    for key in ("KinhNghiem", "HocVan"):
        value = details.get(key)
        if type(value) not in (int, float) or not math.isfinite(value):
            return False
    for key in ("KyNangBatBuocPhuHop", "KyNangBatBuocThieu",
                "KyNangUuTienPhuHop", "KyNangUuTienThieu"):
        if not isinstance(result.get(key), list):
            return False
    return all(key in result for key in (
        "NganhCV", "NganhJD", "KinhNghiemCV", "KinhNghiemYeuCau"))


def prepare_matching_score(prepared):
    """Run the unchanged engine before acquiring publication transaction locks.

    There is no SQL, connector, commit or retry here. Publication must still
    compare the captured database sources and recheck eligibility under locks.
    Unverifiable parser day, file bytes or implementation evidence fail closed.
    """
    if (not isinstance(prepared, PreparedMatchingInputs)
            or not verify_prepared_matching_inputs(
                prepared, prepared.cv.get("CVID"), prepared.job.get("ViecLamID"))):
        raise RuntimeError("MATCHING_PREPARED_INPUT_UNVERIFIABLE")
    before = _prepared_score_proof(prepared, None)
    result = tinh_matching(prepared.cv_features, prepared.jd_features)
    if (not _valid_prepared_score_result(result)
            or before != _prepared_score_proof(prepared, None)
            or not verify_prepared_matching_inputs(
                prepared, prepared.cv.get("CVID"), prepared.job.get("ViecLamID"))):
        raise RuntimeError("MATCHING_PREPARED_SCORE_UNVERIFIABLE")
    result = copy.deepcopy(result)
    return PreparedMatchingScore(
        result, _prepared_score_proof(prepared, result), _PREPARED_SCORE_SEAL)


def verify_prepared_matching_score(prepared, prepared_score):
    """Pure, fail-closed mutation check; source/runtime checks are separate."""
    try:
        return (isinstance(prepared, PreparedMatchingInputs)
                and isinstance(prepared_score, PreparedMatchingScore)
                and prepared_score.seal is _PREPARED_SCORE_SEAL
                and _valid_prepared_score_result(prepared_score.result)
                and prepared_score.proof == _prepared_score_proof(
                    prepared, prepared_score.result))
    except (TypeError, ValueError, KeyError, AttributeError, RecursionError):
        return False


def lock_matching_summary_inputs(cursor, cvid, expected_owner=None):
    """Follow the CV editor's owner -> CV -> analysis lock order.

    Only the caller's transaction owns these locks. Choosing a CV for Matching
    does not change its default flag, cycle anchor or ownership.
    """
    if expected_owner is None:
        cursor.execute("SELECT UngVienID FROM CV WHERE CVID = ?", (cvid,))
        owner = cursor.fetchone()
        if owner is None:
            raise RuntimeError("CV_SUMMARY_UNAVAILABLE")
        expected_owner = owner[0]
    if not lock_candidate_default(cursor, expected_owner):
        raise RuntimeError("CV_SUMMARY_OWNER_UNAVAILABLE")
    cursor.execute("""SELECT CVID, UngVienID FROM CV WITH (UPDLOCK, HOLDLOCK)
                      WHERE CVID = ? AND UngVienID = ?""", (cvid, expected_owner))
    row = cursor.fetchone()
    if row is None or tuple(row) != (cvid, expected_owner):
        raise RuntimeError("CV_SUMMARY_SCOPE_CHANGED")


def prepare_matching_inputs(cursor, cvid, viec_lam_id):
    """Read the current saved CV summary and parse the JD without any DML.

    The authorized POST owns locks and eligibility. Preparing current features
    does not compute a score, insert snapshots or update CV extraction metadata.
    """
    cursor.execute("""
        SELECT CVID, UngVienID, TieuDeCV, DuongDanFile, TenFile, NoiDungTrichXuat
        FROM CV
        WHERE CVID = ?
    """, (cvid,))
    cv_row = cursor.fetchone()
    if cv_row is None:
        raise RuntimeError("Không tìm thấy CV để tính Matching.")
    (cvid, ung_vien_id, tieu_de_cv, duong_dan_file,
     ten_file, noi_dung_trich_xuat) = cv_row
    lock_matching_summary_inputs(cursor, cvid, ung_vien_id)

    # Matching consumes the reviewed saved result. An absent/stale analysis is
    # actionable by the owner; never silently reparse the PDF over saved edits.
    saved_summary = load_current_saved_summary(cursor, cvid, lock=True)
    if saved_summary is None:
        raise RuntimeError("CV_SUMMARY_UNAVAILABLE")
    cv_data = copy.deepcopy(saved_summary["features"])
    file_cv, text_cv = None, ""
    pipeline_context = capture_pipeline_contract()
    cv_context = capture_cv_context(saved_summary["source_payload"], source_kind="SAVED_SUMMARY")
    source_context = cv_context
    cv_context = complete_cv_context(source_context, cv_data)
    if cv_context is None or pipeline_context is None:
        raise RuntimeError("CV_SUMMARY_CONTEXT_UNAVAILABLE")

    cursor.execute("""
        SELECT ViecLamID, TieuDe, MoTa, YeuCau,
               KinhNghiemToiThieu, TrinhDoToiThieu
        FROM ViecLam
        WHERE ViecLamID = ?
    """, viec_lam_id)
    jd_row = cursor.fetchone()
    if not jd_row:
        raise RuntimeError(f"Không tìm thấy ViecLamID = {viec_lam_id}")
    (viec_lam_id, tieu_de, mo_ta, yeu_cau,
     kinh_nghiem_db, trinh_do_db) = jd_row

    jd_parts = []
    if tieu_de:
        jd_parts.append(str(tieu_de))
    if mo_ta:
        jd_parts.append("MÔ TẢ CÔNG VIỆC:\n" + str(mo_ta))
    if yeu_cau:
        jd_parts.append("YÊU CẦU:\n" + str(yeu_cau))
    jd_text = "\n\n".join(jd_parts)
    jd_data = phan_tich_jd(jd_text)
    job = {"ViecLamID": viec_lam_id, "TieuDe": tieu_de, "MoTa": mo_ta,
           "YeuCau": yeu_cau, "KinhNghiemToiThieu": kinh_nghiem_db,
           "TrinhDoToiThieu": trinh_do_db}
    # A structured zero is valid, but cannot silently erase a contradictory
    # explicit requirement. Reject unresolved inputs before scoring/snapshots.
    jd_data = ensure_job_requirements(resolve_job_requirements(job, jd_data))
    metadata = build_current_matching_metadata(
        job=job,
        cv_features=cv_data, jd_features=jd_data,
        cv_context=cv_context, pipeline_context=pipeline_context,
    )
    if metadata is None:
        raise RuntimeError("CV_SUMMARY_CONTEXT_UNAVAILABLE")
    return PreparedMatchingInputs(
        cv={"CVID": cvid, "UngVienID": ung_vien_id, "TieuDeCV": tieu_de_cv},
        job=job, cv_features=cv_data, jd_features=jd_data,
        cv_context=cv_context, source_context=source_context,
        pipeline_context=pipeline_context, metadata=metadata,
        file_cv=file_cv, text_cv=text_cv,
        saved_summary=copy.deepcopy(saved_summary),
    )


def verify_prepared_matching_inputs(prepared, cvid, viec_lam_id, *, cursor=None):
    """Recheck bytes, the actual parser day, features and runtime contract.

    Re-completing the original unsealed context checks the file immediately
    before reuse/persistence. Never manufacture context from historical dates.
    """
    if (not isinstance(prepared, PreparedMatchingInputs)
            or prepared.cv.get("CVID") != cvid
            or prepared.job.get("ViecLamID") != viec_lam_id
            or prepared.metadata is None or not isinstance(prepared.saved_summary, dict)):
        return False
    if cursor is not None:
        try:
            current = verify_saved_summary(cursor, cvid, prepared.saved_summary, lock=True)
            if (not current
                    or fingerprint_cv_features(current["features"])
                    != fingerprint_cv_features(prepared.cv_features)):
                return False
        except Exception:
            return False
    else:
        try:
            verify_summary_source(prepared.saved_summary)
        except Exception:
            return False
    context = complete_cv_context(prepared.source_context, prepared.cv_features)
    metadata = build_current_matching_metadata(
        job=prepared.job, cv_features=prepared.cv_features,
        jd_features=prepared.jd_features, cv_context=context,
        pipeline_context=prepared.pipeline_context,
    )
    metadata = finalize_matching_metadata(
        metadata, cv_features=prepared.cv_features, jd_features=prepared.jd_features,
        pipeline_context=prepared.pipeline_context,
    )
    return metadata is not None and metadata == prepared.metadata


def tinh_va_luu_matching(cursor, cvid, viec_lam_id, *, prepared=None,
                        prepared_score=None):
    """Dùng thuật toán hiện tại; caller kiểm tra quyền và commit/rollback.

    Callers persist only current saved CV features and the unchanged score.
    The scoped refresh caller may reuse the exact inputs verified once.
    """
    if prepared_score is not None and prepared is None:
        raise RuntimeError("MATCHING_PREPARED_SCORE_REQUIRES_INPUTS")
    if prepared is None:
        prepared = prepare_matching_inputs(cursor, cvid, viec_lam_id)
    if not verify_prepared_matching_inputs(prepared, cvid, viec_lam_id, cursor=cursor):
        raise RuntimeError("Không xác minh được đầu vào Matching hiện tại.")
    if prepared_score is not None and not verify_prepared_matching_score(
            prepared, prepared_score):
        raise RuntimeError("MATCHING_PREPARED_SCORE_UNVERIFIABLE")
    cv_data, jd_data = prepared.cv_features, prepared.jd_features
    metadata = prepared.metadata
    pipeline_context = prepared.pipeline_context
    if prepared.file_cv:
        cursor.execute("""
            UPDATE CV
            SET NoiDungTrichXuat = ?, TrangThaiTrichXuat = ?,
                NgayCapNhat = SYSDATETIME()
            WHERE CVID = ?
        """, prepared.text_cv, "DA_TRICH_XUAT", cvid)

    cursor.execute("""
        INSERT INTO PhanTichCV (
            CVID, ModelName, ModelVersion, TrangThai, TongSoKyNang,
            SoNamKinhNghiem, NoiDungChuanHoa, EmbeddingVector,
            KetQuaJSON, ThoiGianPhanTich
        )
        OUTPUT INSERTED.PhanTichCVID
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, SYSDATETIME())
    """, cvid, "cv-saved-summary-matching", "v1", "HOAN_THANH",
        len(cv_data.get("KyNang", [])), cv_data.get("KinhNghiemNam", 0),
        None, None, to_json(cv_data))
    phan_tich_cv_id = cursor.fetchone()[0]
    cursor.execute("""
        INSERT INTO PhanTichJD (
            ViecLamID, ModelName, ModelVersion, TrangThai,
            EmbeddingVector, KetQuaJSON, ThoiGianPhanTich
        )
        OUTPUT INSERTED.PhanTichJDID
        VALUES (?, ?, ?, ?, ?, ?, SYSDATETIME())
    """, viec_lam_id, JD_MODEL_NAME, JD_MODEL_VERSION,
        "HOAN_THANH", None, to_json(jd_data))
    phan_tich_jd_id = cursor.fetchone()[0]
    matching = (copy.deepcopy(prepared_score.result) if prepared_score is not None
                else tinh_matching(cv_data, jd_data))
    scoring = new_matching_scoring_metadata(matching)
    metadata = finalize_matching_metadata(
        metadata, cv_features=cv_data, jd_features=jd_data,
        pipeline_context=pipeline_context,
    )
    if (metadata is None
            or not verify_prepared_matching_inputs(prepared, cvid, viec_lam_id, cursor=cursor)
            or (prepared_score is not None
                and not verify_prepared_matching_score(prepared, prepared_score))):
        raise RuntimeError("MATCHING_PREPARED_SCORE_CHANGED_BEFORE_PUBLICATION")
    diem_ky_nang = tinh_diem_ky_nang_phan_tram(matching, jd_data)
    diem_kinh_nghiem = scoring["ScoringDetails"]["KinhNghiem"]["Percent"]
    diem_hoc_van = scoring["ScoringDetails"]["HocVan"]["Percent"]
    diem_vi_tri = None
    diem_semantic = None

    ky_nang_phu_hop = {
        "BatBuoc": matching["KyNangBatBuocPhuHop"],
    }
    ky_nang_thieu = {
        "BatBuoc": matching["KyNangBatBuocThieu"],
    }
    giai_thich = {
        **scoring,
        "ChiTietDiem": matching["ChiTietDiem"],
        "TongDiemTho": matching["TongDiemTho"],
        "TongTrongSoApDung": matching["TongTrongSoApDung"],
        "NganhCV": matching["NganhCV"],
        "NganhJD": matching["NganhJD"],
        "KinhNghiemCV": matching["KinhNghiemCV"],
        "KinhNghiemYeuCau": matching["KinhNghiemYeuCau"],
    }
    if metadata is not None:
        giai_thich[METADATA_KEY] = metadata
    # Additive assessment metadata for newly calculated results only. Existing
    # stored scores/snapshots and the legacy reuse path remain untouched.
    assessment = {key: copy.deepcopy(matching[key]) for key in (
        'TrangThaiDanhGia', 'CanhBaoDanhGia', 'TieuChiChuaDanhGia') if key in matching}
    giai_thich.update(assessment)
    cursor.execute("""
        INSERT INTO KetQuaMatching (
            CVID, ViecLamID, PhanTichCVID, PhanTichJDID, ModelName, ModelVersion,
            DiemTong, DiemKyNang, DiemKinhNghiem, DiemHocVan, DiemViTri,
            DiemSemantic, KyNangPhuHopJSON, KyNangThieuJSON, GiaiThich, ThoiGianTinh
        )
        OUTPUT INSERTED.MatchingID
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, SYSDATETIME())
    """, cvid, viec_lam_id, phan_tich_cv_id, phan_tich_jd_id,
        MATCHING_MODEL_NAME, MATCHING_MODEL_VERSION, matching["DiemPhuHop"],
        diem_ky_nang, diem_kinh_nghiem, diem_hoc_van, diem_vi_tri, diem_semantic,
        to_json(ky_nang_phu_hop), to_json(ky_nang_thieu), to_json(giai_thich))
    matching_id = cursor.fetchone()[0]

    return {
        "MatchingID": matching_id,
        **scoring,
        **assessment,
        "CVID": cvid,
        "ViecLamID": viec_lam_id,
        "PhanTichCVID": phan_tich_cv_id,
        "PhanTichJDID": phan_tich_jd_id,
        "HoTen": cv_data.get("HoTen"),
        "ChucDanh": jd_data.get("ChucDanh"),
        "DiemPhuHop": matching["DiemPhuHop"],
        "DiemKyNang": diem_ky_nang,
        "DiemKinhNghiem": diem_kinh_nghiem,
        "DiemHocVan": diem_hoc_van,
        "NganhCV": matching["NganhCV"],
        "NganhJD": matching["NganhJD"],
        "KyNangPhuHop": ky_nang_phu_hop,
        "KyNangThieu": ky_nang_thieu,
        "KinhNghiemCV": matching["KinhNghiemCV"],
        "KinhNghiemYeuCau": matching["KinhNghiemYeuCau"],
    }
