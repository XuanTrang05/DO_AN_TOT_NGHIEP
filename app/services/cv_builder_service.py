"""Online CV persistence. No connection, app startup or automatic Parser call.

The caller authorizes the account and owns COMMIT/ROLLBACK. Owner serialization
precedes CV and analysis access. An uncertain COMMIT preserves files and the
request token; it must be reconciled, never automatically submitted again.
"""
import hashlib
import json
import re
from pathlib import Path
from uuid import UUID, uuid4
from app.storage import files_root, resolve_files_path

from app.services.cv_default_lock_service import lock_candidate_default
from app.services.cv_analysis_source_service import _content_proof
from app.services.cv_builder_pdf_service import normalize_builder_form
from app.services.cv_builder_features_service import form_features

ROOT_DIR = Path(__file__).resolve().parents[2]
MODEL_NAME = "cv-online-form"
META_KEY = "_CVOnline"


class CVBuilderError(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def form_digest(form):
    return hashlib.sha256(canonical(form).encode("utf-8")).hexdigest()


def request_token(value):
    try:
        parsed = UUID(value) if type(value) is str else None
        if parsed is None or parsed.version != 4 or str(parsed) != value.lower():
            raise ValueError()
        return str(parsed)
    except (ValueError, AttributeError):
        raise CVBuilderError("CV_BUILDER_INVALID_REQUEST_ID") from None


def _path(relative):
    try:
        return resolve_files_path(relative, project_root=ROOT_DIR, allow_legacy=False)
    except ValueError:
        raise CVBuilderError("CV_BUILDER_SOURCE_INVALID") from None


def verify_form_record(data):
    meta = data.get(META_KEY) if type(data) is dict else None
    if (type(meta) is not dict or meta.get("Version") != 1 or
            meta.get("Kind") != "USER_INPUT_FORM"):
        raise CVBuilderError("CV_BUILDER_SOURCE_INVALID")
    form = normalize_builder_form(meta.get("Form"))
    if form_digest(form) != meta.get("FormSHA256"):
        raise CVBuilderError("CV_BUILDER_SOURCE_INVALID")
    return meta


def _write_new(relative, contents, created):
    path = _path(relative)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Recheck resolved containment after mkdir; never accept a caller path.
    path = _path(relative)
    with path.open("xb") as stream:
        created.append(path)
        stream.write(contents)
        stream.flush()
        import os
        os.fsync(stream.fileno())
    return path


def cleanup_created(created):
    """Only exact files created by this failed, uncommitted operation."""
    for path in reversed(created):
        try:
            path.unlink(missing_ok=True)
        except OSError:
            # The API reports failure; an orphan is safer than deleting a
            # potentially committed or somebody else's source file.
            pass


def result_data(cv_id, title, *, reused=False):
    return {"CVID": int(cv_id), "TieuDeCV": title, "Reused": reused,
            "DownloadURL": f"/api/cv/{int(cv_id)}/tai-xuong",
            "SummaryURL": f"/phan-tich-cv-page?CVID={int(cv_id)}"}


def save_form(cursor, account_id, form, photo, pdf_bytes, extraction_text, token, created):
    """Stage exactly one CV + one USER_INPUT_FORM record; never commit here."""
    token = request_token(token)
    form = normalize_builder_form(form)
    cursor.execute("SELECT UngVienID FROM UngVien WHERE TaiKhoanID = ?", (account_id,))
    owner = cursor.fetchone()
    if not owner or not lock_candidate_default(cursor, int(owner[0])):
        raise CVBuilderError("CV_BUILDER_OWNER_NOT_FOUND")
    uv_id = int(owner[0])
    payload_sha = form_digest({"Form": form, "PhotoSHA256": photo.sha256 if photo else None})
    cursor.execute("""SELECT P.CVID, P.KetQuaJSON, C.TieuDeCV, C.TenFile
        FROM PhanTichCV P INNER JOIN CV C ON P.CVID = C.CVID
        WHERE C.UngVienID = ? AND P.ModelName = ? AND P.TrangThai = N'HOAN_THANH'
        ORDER BY P.PhanTichCVID DESC""", (uv_id, MODEL_NAME))
    for row in cursor.fetchall():
        try:
            data = json.loads(row[1])
            meta = verify_form_record(data)
        except (ValueError, TypeError):
            raise CVBuilderError("CV_BUILDER_SOURCE_INVALID") from None
        if meta.get("RequestID") != token:
            continue
        if meta.get("PayloadSHA256") != payload_sha:
            raise CVBuilderError("CV_BUILDER_REQUEST_CONFLICT")
        proof = data.get("CVSource", {})
        if not row[3] or Path(row[3]).name != row[3]:
            raise CVBuilderError("CV_BUILDER_SOURCE_INVALID")
        try:
            sha, size = _content_proof(_path("files/cv/" + row[3]))
        except (OSError, ValueError):
            raise CVBuilderError("CV_BUILDER_SOURCE_INVALID") from None
        if proof.get("CVID") != int(row[0]) or (sha, size) != (proof.get("SHA256"), proof.get("SizeBytes")):
            raise CVBuilderError("CV_BUILDER_SOURCE_INVALID")
        return result_data(row[0], row[2], reused=True)
    filename = uuid4().hex + ".pdf"
    relative_pdf = "files/cv/" + filename
    file_path = _write_new(relative_pdf, pdf_bytes, created)
    photo_meta = None
    if photo:
        photo_relative = "files/cv_builder/photos/" + uuid4().hex + ".png"
        _write_new(photo_relative, photo.data, created)
        photo_meta = {"RelativePath": photo_relative, "SHA256": photo.sha256,
                      "Mime": photo.mime, "Width": photo.width, "Height": photo.height}
    cursor.execute("""INSERT INTO CV
        (UngVienID, TieuDeCV, DuongDanFile, TenFile, LoaiFile, KichThuocFile,
         LaCVMacDinh, NgayDatMacDinh, TrangThai, TrangThaiTrichXuat,
         NoiDungTrichXuat, NgayTao, NgayCapNhat)
        OUTPUT INSERTED.CVID
        VALUES (?, ?, ?, ?, 'pdf', ?, 0, NULL, N'HOAT_DONG', N'DA_TRICH_XUAT', ?,
                SYSDATETIME(), SYSDATETIME())""",
        (uv_id, form["title"], relative_pdf, filename, len(pdf_bytes), extraction_text))
    row = cursor.fetchone()
    if not row:
        raise CVBuilderError("CV_BUILDER_SAVE_FAILED")
    cv_id = int(row[0])
    proof = {"CVID": cv_id, "Kind": "PDF", "SHA256": hashlib.sha256(pdf_bytes).hexdigest(),
             "SizeBytes": len(pdf_bytes), "Verified": True}
    features = form_features(form)
    features["CVSource"] = proof
    features[META_KEY] = {"Version": 1, "Kind": "USER_INPUT_FORM", "Form": form,
                          "FormSHA256": form_digest(form), "RequestID": token,
                          "PayloadSHA256": payload_sha, "Photo": photo_meta}
    cursor.execute("""INSERT INTO PhanTichCV
        (CVID, ModelName, ModelVersion, TrangThai, TongSoKyNang, SoNamKinhNghiem,
         NoiDungChuanHoa, EmbeddingVector, KetQuaJSON, ThoiGianPhanTich)
        OUTPUT INSERTED.PhanTichCVID
        VALUES (?, ?, ?, N'HOAN_THANH', ?, ?, NULL, NULL, ?, SYSDATETIME())""",
        (cv_id, MODEL_NAME, "v1-user-input", len(features["KyNang"]), features["KinhNghiemNam"],
         canonical(features)))
    if not cursor.fetchone():
        raise CVBuilderError("CV_BUILDER_SAVE_FAILED")
    if _content_proof(file_path) != (proof["SHA256"], proof["SizeBytes"]):
        raise CVBuilderError("CV_BUILDER_SOURCE_INVALID")
    return result_data(cv_id, form["title"])


def read_owned_form(cursor, account_id, cv_id):
    from app.services.cv_summary_service import read_summary_state
    cursor.execute("""SELECT C.CVID, C.UngVienID, C.DuongDanFile, C.TenFile, C.TrangThai, C.TieuDeCV
        FROM CV C INNER JOIN UngVien U ON C.UngVienID = U.UngVienID
        WHERE C.CVID = ? AND U.TaiKhoanID = ?""", (cv_id, account_id))
    row = cursor.fetchone()
    if not row:
        raise CVBuilderError("CV_BUILDER_NOT_FOUND")
    state = read_summary_state(cursor, cv_id, cv_row=row)
    state["cv_title"] = row[5]
    form = state.get("form_record")
    if not form:
        raise CVBuilderError("CV_BUILDER_NOT_FOUND")
    return state, verify_form_record(form)


def download_name(title):
    # Retain Vietnamese while avoiding controls/path separators and invalid OS names.
    safe = re.sub(r'[\x00-\x1f\x7f<>:"/\\|?*]', "_", str(title)).strip(" .")[:180]
    return (safe or "CV") + ".pdf"
