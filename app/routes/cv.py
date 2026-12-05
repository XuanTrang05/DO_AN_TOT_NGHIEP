import os
from app.storage import cv_root, resolve_files_path
import json
from flask import (
    Blueprint,
    jsonify,
    render_template,
    request,
    send_from_directory
)
from werkzeug.utils import secure_filename
from uuid import uuid4
from app.database import get_connection
from app.utils.datetime_utils import serialize_datetime
from app.services.cv_default_lock_service import lock_candidate_default
from app.services.cv_analysis_source_service import (
    CVSourceSnapshot, CVSourceChanged, CVSourceUnavailable,
)
from app.services.cv_summary_service import (
    CVSummaryError, read_summary_state, public_summary, validate_summary,
    append_summary, verify_summary_source,
)
from ai.pdf_parser import trich_xuat_pdf_chi_tiet
from ai.cv_ai_parser import phan_tich_cv
from app.auth_middleware import (
    yeu_cau_dang_nhap,
    yeu_cau_vai_tro
)

cv_bp = Blueprint("cv", __name__)


@cv_bp.route("/tao-cv-page", methods=["GET"])
def trang_tao_cv():
    # Page shell carries no private data. Every data/file API below checks JWT
    # and candidate role; the browser checks its session before showing form.
    return render_template("cv/tao_cv.html")


def _builder_input(*, saving=False):
    """Bound multipart input before any connection; no client path/URL assets."""
    from app.services.cv_builder_pdf_service import (
        normalize_builder_form, validate_photo, MAX_FORM_BYTES, MAX_PHOTO_BYTES,
        CVBuilderValidationError,
    )
    if request.content_length is None or request.content_length > MAX_PHOTO_BYTES + MAX_FORM_BYTES + 100_000:
        raise CVBuilderValidationError("CV_BUILDER_REQUEST_TOO_LARGE")
    allowed = {"data", "RequestID"} if saving else {"data"}
    if (set(request.form) - allowed or set(request.files) - {"photo"}
            or any(len(request.form.getlist(key)) != 1 for key in request.form)
            or len(request.files.getlist("photo")) > 1):
        raise CVBuilderValidationError("CV_BUILDER_INVALID_FORM")
    raw = request.form.get("data", "")
    if len(raw.encode("utf-8")) > MAX_FORM_BYTES:
        raise CVBuilderValidationError("CV_BUILDER_FORM_TOO_LARGE")
    try:
        form = normalize_builder_form(json.loads(raw))
    except (ValueError, TypeError) as error:
        if isinstance(error, CVBuilderValidationError):
            raise
        raise CVBuilderValidationError("CV_BUILDER_INVALID_FORM") from None
    photo_file = request.files.get("photo")
    photo = validate_photo(photo_file.stream.read(MAX_PHOTO_BYTES + 1)) if photo_file else None
    return form, photo


def _builder_pdf(form, photo):
    from app.services.cv_builder_pdf_service import render_cv_pdf, CVBuilderValidationError
    from pathlib import Path
    from tempfile import TemporaryDirectory
    pdf = render_cv_pdf(form, photo)
    # The actual generated binary must pass the same reader as uploaded PDFs.
    # This is extraction validation only, not a CV AI analysis/snapshot.
    with TemporaryDirectory(prefix="cv-online-extract-") as folder:
        path = Path(folder) / "generated.pdf"
        path.write_bytes(pdf)
        report = trich_xuat_pdf_chi_tiet(str(path))
    if not report.get("complete") or report.get("error") or not report.get("text", "").strip():
        raise CVBuilderValidationError("CV_BUILDER_PDF_UNREADABLE")
    return pdf, report["text"]


@cv_bp.route("/api/cv/tao-truc-tuyen/xem-truoc", methods=["POST"])
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("UngVien")
def xem_truoc_cv_truc_tuyen():
    from flask import send_file
    from io import BytesIO
    from app.services.cv_builder_pdf_service import CVBuilderValidationError
    try:
        form, photo = _builder_input()
        pdf, _text = _builder_pdf(form, photo)
        response = send_file(BytesIO(pdf), mimetype="application/pdf", as_attachment=False,
                             download_name="xem-truoc-cv.pdf")
        response.headers["Cache-Control"] = "private, no-store"
        return response
    except CVBuilderValidationError as error:
        return jsonify(success=False, code=error.code, field=error.field,
                       message="Chưa thể tạo PDF. Hãy kiểm tra thông tin hoặc ảnh đã nhập."), 400
    except Exception:
        return jsonify(success=False, code="CV_BUILDER_PREVIEW_FAILED",
                       message="Chưa thể xem trước PDF. Dữ liệu nhập chưa được lưu."), 500


@cv_bp.route("/api/cv/tao-truc-tuyen", methods=["POST"])
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("UngVien")
def tao_cv_truc_tuyen():
    from app.services import cv_builder_service as builder_service
    from app.services.cv_builder_pdf_service import CVBuilderValidationError
    connection = cursor = None
    created = []
    commit_attempted = commit_confirmed = False
    try:
        form, photo = _builder_input(saving=True)
        token = builder_service.request_token(request.form.get("RequestID"))
        pdf, text = _builder_pdf(form, photo)
        connection = get_connection()
        if connection.autocommit:
            raise builder_service.CVBuilderError("CV_BUILDER_TRANSACTION_REQUIRED")
        cursor = connection.cursor()
        result = builder_service.save_form(cursor, request.user["TaiKhoanID"], form, photo,
                                           pdf, text, token, created)
        response = jsonify(success=True,
            message="CV đã được tạo thành công! CV đã được thêm vào mục quản lí CV", data=result)
        response.headers["Cache-Control"] = "private, no-store"
        if result["Reused"]:
            connection.rollback()  # Release only this request's read/owner lock.
        else:
            commit_attempted = True
            connection.commit()
            commit_confirmed = True
        return response, 200 if result["Reused"] else 201
    except (CVBuilderValidationError, builder_service.CVBuilderError) as error:
        if connection and not commit_attempted:
            try:
                connection.rollback()
            except Exception:
                pass
        if not commit_attempted:
            builder_service.cleanup_created(created)
        code = error.code
        return jsonify(success=False, code=code, field=getattr(error, "field", None),
                       message="Chưa lưu CV. Hãy kiểm tra thông tin, ảnh và trạng thái nguồn."), (
                       409 if code in {"CV_BUILDER_REQUEST_CONFLICT", "CV_BUILDER_SOURCE_INVALID"} else
                       403 if code == "CV_BUILDER_OWNER_NOT_FOUND" else 400)
    except Exception:
        if connection and not commit_attempted:
            try:
                connection.rollback()
            except Exception:
                pass
        if not commit_attempted:
            builder_service.cleanup_created(created)
        unknown = commit_attempted and not commit_confirmed
        return jsonify(success=False, code="CV_BUILDER_COMMIT_UNKNOWN" if unknown else "CV_BUILDER_SAVE_FAILED",
                       message=("Chưa xác nhận được kết quả lưu. Không bấm lưu lại; hãy kiểm tra Quản lý CV trước."
                                if unknown else "Không lưu được CV. Dữ liệu form vẫn được giữ để kiểm tra.")), 500
    finally:
        for resource in (cursor, connection):
            if resource:
                try:
                    resource.close()
                except Exception:
                    pass


@cv_bp.route("/api/cv/<int:cv_id>/tao-truc-tuyen", methods=["GET"])
@cv_bp.route("/api/cv/<int:cv_id>/tai-xuong", methods=["GET"])
@cv_bp.route("/api/cv/<int:cv_id>/anh-tao-cv", methods=["GET"])
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("UngVien")
def doc_cv_truc_tuyen(cv_id):
    import re
    from app.services import cv_builder_service as builder_service
    from flask import send_file
    connection = cursor = None
    try:
        connection = get_connection()
        cursor = connection.cursor()
        state, meta = builder_service.read_owned_form(cursor, request.user["TaiKhoanID"], cv_id)
        if request.path.endswith("/tai-xuong"):
            response = send_file(state["file_path"], mimetype="application/pdf", as_attachment=True,
                                 download_name=builder_service.download_name(state["cv_title"]))
        elif request.path.endswith("/anh-tao-cv"):
            photo = meta.get("Photo")
            if not photo:
                raise builder_service.CVBuilderError("CV_BUILDER_NOT_FOUND")
            relative = photo.get("RelativePath", "")
            if not re.fullmatch(r"files/cv_builder/photos/[0-9a-f]{32}\.png", relative):
                raise builder_service.CVBuilderError("CV_BUILDER_SOURCE_INVALID")
            path = builder_service._path(relative)
            if builder_service._content_proof(path)[0] != photo.get("SHA256"):
                raise builder_service.CVBuilderError("CV_BUILDER_SOURCE_INVALID")
            response = send_file(path, mimetype="image/png")
        else:
            response = jsonify(success=True, data={"CVID": cv_id, "SourceKind": "ONLINE_FORM",
                "Form": meta["Form"], "PhotoURL": f"/api/cv/{cv_id}/anh-tao-cv" if meta.get("Photo") else None,
                "Revision": state["revision"], "SourceToken": state["source_token"]})
        response.headers["Cache-Control"] = "private, no-store"
        return response
    except (builder_service.CVBuilderError, CVSummaryError) as error:
        return jsonify(success=False, code=error.code,
                       message="Không tìm thấy CV đã tạo thuộc tài khoản hoặc nguồn đã thay đổi."), 404
    except Exception:
        return jsonify(success=False, code="CV_BUILDER_READ_FAILED", message="Không đọc được CV đã tạo."), 500
    finally:
        for resource in (cursor, connection):
            if resource:
                try:
                    resource.close()
                except Exception:
                    pass


# =========================================================
# TRANG QUẢN LÝ CV (CHỈ ỨNG VIÊN)
# =========================================================

@cv_bp.route("/cv", methods=["GET"])
def trang_cv():
    return render_template("cv/dashboard.html")

# =========================================================
# TRANG PHÂN TÍCH CV
# =========================================================

@cv_bp.route("/phan-tich-cv-page", methods=["GET"])
def trang_phan_tich_cv():
    return render_template("cv/phan_tich.html")


@cv_bp.route("/api/cv/<int:cv_id>/tom-tat", methods=["GET", "PUT"])
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("UngVien")
def tom_tat_cv_api(cv_id):
    """Read current saved data, or explicitly append an owned correction.

    GET never parses or writes. PUT does not change CV/default/source, profile,
    matching, suggestions or notifications; originals stay append-only.
    """
    connection = cursor = None
    commit_attempted = commit_confirmed = False
    try:
        writing = request.method == "PUT"
        body = request.get_json(silent=True) if writing else None
        if writing and (type(body) is not dict
                        or set(body) != {"CVID", "Revision", "SourceToken", "TomTat"}
                        or type(body.get("CVID")) is not int or body["CVID"] != cv_id
                        or type(body.get("Revision")) is not str
                        or type(body.get("SourceToken")) is not str):
            raise CVSummaryError("CV_SUMMARY_INVALID")
        summary = validate_summary(body["TomTat"]) if writing else None
        connection = get_connection()
        if writing:
            connection.autocommit = False
        cursor = connection.cursor()
        cursor.execute("""SELECT CV.CVID, CV.UngVienID, CV.DuongDanFile,
                                 CV.TenFile, CV.TrangThai
                          FROM CV INNER JOIN UngVien UV ON CV.UngVienID = UV.UngVienID
                          WHERE CV.CVID = ? AND UV.TaiKhoanID = ?""",
                       (cv_id, request.user["TaiKhoanID"]))
        owned = cursor.fetchone()
        if not owned:
            return jsonify({"success": False, "code": "CV_SUMMARY_NOT_FOUND",
                            "message": "Không tìm thấy CV thuộc tài khoản của bạn."}), 404
        if writing:
            if not lock_candidate_default(cursor, owned[1]):
                raise CVSummaryError("CV_SUMMARY_CONFLICT")
            cursor.execute("""SELECT CV.CVID, CV.UngVienID, CV.DuongDanFile,
                                     CV.TenFile, CV.TrangThai
                              FROM CV WITH (UPDLOCK, HOLDLOCK)
                              INNER JOIN UngVien UV ON CV.UngVienID = UV.UngVienID
                              WHERE CV.CVID = ? AND UV.TaiKhoanID = ?""",
                           (cv_id, request.user["TaiKhoanID"]))
            locked = cursor.fetchone()
            if not locked or tuple(locked) != tuple(owned):
                raise CVSummaryError("CV_SUMMARY_CONFLICT")
            owned = locked
        state = read_summary_state(cursor, cv_id, lock=writing, cv_row=owned)
        verify_summary_source(state)
        if writing:
            if body["Revision"] != state["revision"] or body["SourceToken"] != state["source_token"]:
                raise CVSummaryError("CV_SUMMARY_CONFLICT")
            state = append_summary(cursor, state, summary)
            verify_summary_source(state)
            commit_attempted = True
            connection.commit()
            commit_confirmed = True
        response = jsonify({"success": True, "data": public_summary(state)})
        response.headers["Cache-Control"] = "private, no-store"
        return response, 200
    except CVSummaryError as error:
        if connection and request.method == "PUT":
            try:
                connection.rollback()
            except Exception:
                pass
        status = {"CV_SUMMARY_STALE": "STALE", "CV_SUMMARY_NOT_ANALYZED": "NOT_ANALYZED",
                  "CV_SOURCE_UNAVAILABLE": "UNAVAILABLE", "CV_SUMMARY_INVALID_STORED": "UNAVAILABLE"}.get(error.code)
        if request.method == "GET" and status:
            response = jsonify({"success": True, "data": {
                "CVID": cv_id, "Status": status, "KetQua": None, "TomTat": None,
                "Revision": None, "SourceToken": None, "PhanTichCVID": None,
                "ParserPhanTichCVID": None, "DaChinhSua": False,
            }})
            response.headers["Cache-Control"] = "private, no-store"
            return response, 200
        http_status = 400 if error.code == "CV_SUMMARY_INVALID" else 404 if error.code == "CV_SUMMARY_NOT_FOUND" else 409
        return jsonify({"success": False, "code": error.code,
                        "message": "Chưa lưu thay đổi. CV hoặc bản tóm tắt đã thay đổi; hãy tải lại bản đã lưu để kiểm tra."
                        if http_status == 409 else "Dữ liệu tóm tắt không hợp lệ hoặc CV không khả dụng."}), http_status
    except Exception:
        if connection and request.method == "PUT":
            try:
                connection.rollback()
            except Exception:
                pass
        unknown = commit_attempted and not commit_confirmed
        return jsonify({"success": False,
                        "code": "CV_COMMIT_OUTCOME_UNKNOWN" if unknown else "CV_SUMMARY_FAILED",
                        "CommitOutcome": "UNKNOWN" if unknown else "NOT_ATTEMPTED",
                        "message": "Chưa xác định kết quả lưu. Không gửi lại ngay; hãy đọc lại bản đã lưu để đối chiếu."
                        if unknown else "Không thể đọc hoặc lưu tóm tắt CV. Vui lòng thử kiểm tra lại sau."}), 500
    finally:
        for resource in (cursor, connection):
            if resource is not None:
                try:
                    resource.close()
                except Exception:
                    pass

# =========================================================
# API DANH SÁCH CV
# Admin   : xem tất cả
# UngVien : chỉ xem CV của mình
# =========================================================

@cv_bp.route("/api/cv", methods=["GET"])
@yeu_cau_dang_nhap
def danh_sach_cv():
    connection = None
    cursor = None

    try:
        user = request.user
        vai_tro = user["VaiTro"]
        tai_khoan_id = user["TaiKhoanID"]

        connection = get_connection()
        cursor = connection.cursor()

        # -----------------------------
        # ADMIN
        # -----------------------------
        if vai_tro == "Admin":
            cursor.execute("""
                SELECT
                    CV.CVID,
                    CV.UngVienID,
                    UV.HoTen,
                    CV.TieuDeCV,
                    CV.DuongDanFile,
                    CV.TenFile,
                    CV.LoaiFile,
                    CV.KichThuocFile,
                    CV.LaCVMacDinh,
                    CV.TrangThai,
                    CV.TrangThaiTrichXuat,
                    CV.NoiDungTrichXuat,
                    CV.NgayTao,
                    CV.NgayCapNhat
                FROM CV
                INNER JOIN UngVien UV
                    ON CV.UngVienID = UV.UngVienID
                ORDER BY CV.CVID DESC
            """)

        # -----------------------------
        # ỨNG VIÊN
        # -----------------------------
        elif vai_tro == "UngVien":
            cursor.execute("""
                SELECT
                    CV.CVID,
                    CV.UngVienID,
                    UV.HoTen,
                    CV.TieuDeCV,
                    CV.DuongDanFile,
                    CV.TenFile,
                    CV.LoaiFile,
                    CV.KichThuocFile,
                    CV.LaCVMacDinh,
                    CV.TrangThai,
                    CV.TrangThaiTrichXuat,
                    CV.NoiDungTrichXuat,
                    CV.NgayTao,
                    CV.NgayCapNhat
                FROM CV
                INNER JOIN UngVien UV
                    ON CV.UngVienID = UV.UngVienID
                WHERE UV.TaiKhoanID = ?
                ORDER BY CV.CVID DESC
            """, (tai_khoan_id,))

        # -----------------------------
        # NHÀ TUYỂN DỤNG
        # -----------------------------
        else:
            return jsonify({
                "success": False,
                "message": "Bạn không có quyền xem CV"
            }), 403

        columns = [column[0] for column in cursor.description]
        rows = cursor.fetchall()
        data = []

        for row in rows:
            item = {}
            for i, column in enumerate(columns):
                value = row[i]
                if hasattr(value, "isoformat"):
                    value = serialize_datetime(value)
                item[column] = value
            data.append(item)

        return jsonify({
            "success": True,
            "VaiTro": vai_tro,
            "total": len(data),
            "data": data
        })

    except Exception as e:
        return jsonify({
            "success": False,
            "message": str(e)
        }), 500

    finally:
        if cursor:
            cursor.close()
        if connection:
            connection.close()

# =========================================================
# API XEM FILE CV
# Ứng viên chỉ được xem CV thuộc tài khoản của mình
# =========================================================

@cv_bp.route("/api/cv/<int:cv_id>/file", methods=["GET"])
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("UngVien")
def xem_file_cv(cv_id):

    connection = None
    cursor = None

    try:

        user = request.user
        tai_khoan_id = user["TaiKhoanID"]

        connection = get_connection()
        cursor = connection.cursor()

        cursor.execute("""
            SELECT
                CV.TenFile

            FROM CV

            INNER JOIN UngVien UV
                ON CV.UngVienID = UV.UngVienID

            WHERE
                CV.CVID = ?
                AND UV.TaiKhoanID = ?
        """, (
            cv_id,
            tai_khoan_id
        ))

        row = cursor.fetchone()

        if not row:
            return jsonify({
                "success": False,
                "message": "Không tìm thấy CV hoặc CV không thuộc tài khoản của bạn"
            }), 404

        ten_file = row[0]

        if not ten_file:
            return jsonify({
                "success": False,
                "message": "CV chưa có file"
            }), 404

        thu_muc_cv = str(cv_root())

        file_path = os.path.join(
            thu_muc_cv,
            ten_file
        )

        if not os.path.isfile(file_path):
            return jsonify({
                "success": False,
                "message": "Không tìm thấy file CV trên hệ thống"
            }), 404

        return send_from_directory(
            thu_muc_cv,
            ten_file,
            as_attachment=False
        )

    except Exception as e:

        return jsonify({
            "success": False,
            "message": str(e)
        }), 500

    finally:

        if cursor:
            cursor.close()

        if connection:
            connection.close()
# =========================================================
# 1. API TẠO CV MỚI (CHỈ ỨNG VIÊN - TỰ ĐỘNG TRÍCH XUẤT PDF)
# =========================================================
# =========================================================
# API TẠO / TẢI CV MỚI
# CHỈ ỨNG VIÊN
# HỖ TRỢ UPLOAD PDF TỪ TRÌNH DUYỆT
# =========================================================

@cv_bp.route("/api/cv", methods=["POST"])
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("UngVien")
def tao_cv():

    connection = None
    cursor = None
    file_da_luu = None
    commit_attempted = False
    commit_confirmed = False

    try:

        # -------------------------------------------------
        # 1. NGƯỜI DÙNG ĐANG ĐĂNG NHẬP
        # -------------------------------------------------

        user = request.user

        tai_khoan_id = user["TaiKhoanID"]


        # -------------------------------------------------
        # 2. KẾT NỐI DATABASE
        # -------------------------------------------------

        connection = get_connection()
        cursor = connection.cursor()


        # -------------------------------------------------
        # 3. TÌM ỨNG VIÊN THEO TÀI KHOẢN
        # -------------------------------------------------

        cursor.execute("""
            SELECT UngVienID
            FROM UngVien
            WHERE TaiKhoanID = ?
        """, (
            tai_khoan_id,
        ))

        ung_vien_row = cursor.fetchone()

        if not ung_vien_row:

            return jsonify({
                "success": False,
                "message": "Không tìm thấy hồ sơ ứng viên"
            }), 404


        ung_vien_id = ung_vien_row[0]


        # -------------------------------------------------
        # 4. NHẬN FILE PDF TỪ TRÌNH DUYỆT
        # -------------------------------------------------

        file_cv = request.files.get("file")

        if not file_cv:

            return jsonify({
                "success": False,
                "message": "Vui lòng chọn file CV"
            }), 400


        if not file_cv.filename:

            return jsonify({
                "success": False,
                "message": "Tên file không hợp lệ"
            }), 400


        # -------------------------------------------------
        # 5. CHỈ CHẤP NHẬN PDF
        # -------------------------------------------------

        ten_file_goc = file_cv.filename

        duoi_file = os.path.splitext(
            ten_file_goc
        )[1].lower()

        if duoi_file != ".pdf":

            return jsonify({
                "success": False,
                "message": "Hiện tại hệ thống chỉ hỗ trợ file PDF"
            }), 400


        # -------------------------------------------------
        # 6. NHẬN THÔNG TIN FORM
        # -------------------------------------------------

        tieu_de_cv = (
            request.form.get("TieuDeCV", "")
            .strip()
        )

        if not tieu_de_cv:

            return jsonify({
                "success": False,
                "message": "Vui lòng nhập tiêu đề CV"
            }), 400


        la_cv_mac_dinh_raw = (
            request.form.get(
                "LaCVMacDinh",
                "0"
            )
            .strip()
            .lower()
        )

        la_cv_mac_dinh = (
            1
            if la_cv_mac_dinh_raw
            in [
                "1",
                "true",
                "yes",
                "on"
            ]
            else 0
        )


        # -------------------------------------------------
        # 7. TẠO THƯ MỤC files/cv
        # -------------------------------------------------

        thu_muc_cv = str(cv_root())

        os.makedirs(
            thu_muc_cv,
            exist_ok=True
        )


        # -------------------------------------------------
        # 8. TẠO TÊN FILE AN TOÀN + KHÔNG TRÙNG
        # -------------------------------------------------

        ten_file_an_toan = secure_filename(
            ten_file_goc
        )

        if not ten_file_an_toan:
            ten_file_an_toan = "cv.pdf"


        ten_file_luu = (
            uuid4().hex +
            "_" +
            ten_file_an_toan
        )


        file_da_luu = os.path.join(
            thu_muc_cv,
            ten_file_luu
        )


        # -------------------------------------------------
        # 9. LƯU FILE VÀO files/cv
        # -------------------------------------------------

        file_cv.save(
            file_da_luu
        )


        kich_thuoc_file = os.path.getsize(
            file_da_luu
        )


        # Giới hạn 10 MB
        if kich_thuoc_file > 10 * 1024 * 1024:

            os.remove(file_da_luu)
            file_da_luu = None

            return jsonify({
                "success": False,
                "message": "File CV không được lớn hơn 10 MB"
            }), 400


        # -------------------------------------------------
        # 10. ĐƯỜNG DẪN LƯU DATABASE
        # -------------------------------------------------

        duong_dan_file = (
            "files/cv/" +
            ten_file_luu
        )

        loai_file = "pdf"


        # -------------------------------------------------
        # 11. TRÍCH XUẤT NỘI DUNG PDF
        # -------------------------------------------------

        pdf_report = trich_xuat_pdf_chi_tiet(file_da_luu)
        noi_dung_text = pdf_report.get("text")
        err_pdf = pdf_report.get("error")
        pdf_extraction = {
            "Complete": pdf_report.get("complete") is True,
            "PageCount": pdf_report.get("page_count", 0),
            "Warnings": pdf_report.get("warnings", []),
            "Pages": [{"Page": page.get("page_number"),
                       "Status": page.get("status"),
                       "Layout": page.get("layout"),
                       "Warnings": page.get("warnings", [])}
                      for page in pdf_report.get("pages", [])],
        }


        # A saved file is not a successfully read CV. In particular, the PDF
        # extractor rejects scan/mixed documents instead of returning partial
        # content. Never reset the previous default or persist an unreadable CV.
        if (not pdf_extraction["Complete"] or err_pdf or not noi_dung_text
                or not str(noi_dung_text).strip()):
            os.remove(file_da_luu)
            file_da_luu = None
            connection.rollback()
            return jsonify({
                "success": False,
                "code": "CV_PDF_UNREADABLE",
                "message": err_pdf or "PDF không có nội dung văn bản đọc được. "
                    "Vui lòng tải PDF có lớp văn bản; chưa hỗ trợ PDF scan/ảnh.",
                "PDFExtraction": pdf_extraction,
            }), 400

        if noi_dung_text:

            noi_dung_text = (
                noi_dung_text
                .replace("\x00", "")
            )

            trang_thai_tx = (
                "DA_TRICH_XUAT"
            )

        else:

            noi_dung_text = ""

            trang_thai_tx = (
                "CHUA_XU_LY"
            )


        # -------------------------------------------------
        # 12. NẾU CHỌN CV MẶC ĐỊNH
        # -------------------------------------------------

        # Serialize after PDF extraction, before every CV write. Internal
        # Matching publication uses the same owner-row lock and rechecks its
        # exact default-CV cycle before saving a result.
        if not lock_candidate_default(cursor, ung_vien_id):
            raise RuntimeError("Không còn hồ sơ ứng viên để lưu CV.")

        if la_cv_mac_dinh == 1:

            cursor.execute("""
                UPDATE CV
                SET LaCVMacDinh = 0,
                    NgayDatMacDinh = NULL
                WHERE UngVienID = ?
            """, (
                ung_vien_id,
            ))


        # -------------------------------------------------
        # 13. THÊM CV VÀO DATABASE
        # -------------------------------------------------

        cursor.execute("""
            INSERT INTO CV (
                UngVienID,
                TieuDeCV,
                DuongDanFile,
                TenFile,
                LoaiFile,
                KichThuocFile,
                LaCVMacDinh,
                NgayDatMacDinh,
                TrangThai,
                TrangThaiTrichXuat,
                NoiDungTrichXuat,
                NgayTao,
                NgayCapNhat
            )

            VALUES (
                ?,
                ?,
                ?,
                ?,
                ?,
                ?,
                ?,
                CASE WHEN ? = 1 THEN SYSDATETIME() ELSE NULL END,
                N'HOAT_DONG',
                ?,
                ?,
                GETDATE(),
                GETDATE()
            )
        """, (
            ung_vien_id,
            tieu_de_cv,
            duong_dan_file,
            ten_file_luu,
            loai_file,
            kich_thuoc_file,
            la_cv_mac_dinh,
            la_cv_mac_dinh,
            trang_thai_tx,
            noi_dung_text
        ))

        if cursor.rowcount != 1:
            raise RuntimeError("Không thể lưu chính xác một CV.")

        commit_attempted = True
        connection.commit()
        commit_confirmed = True


        # -------------------------------------------------
        # 14. KẾT QUẢ
        # -------------------------------------------------

        return jsonify({

            "success": True,

            "message":
                "Tải CV lên thành công",

            "data": {
                "TieuDeCV":
                    tieu_de_cv,

                "TenFile":
                    ten_file_luu,

                "DuongDanFile":
                    duong_dan_file,

                "KichThuocFile":
                    kich_thuoc_file,

                "LaCVMacDinh":
                    bool(
                        la_cv_mac_dinh
                    ),

                "TrangThaiTrichXuat":
                    trang_thai_tx,

                "PDFExtraction": pdf_extraction,
            }

        }), 201


    except Exception:

        rollback_confirmed = connection is None

        if connection:

            try:
                connection.rollback()
                rollback_confirmed = True
            except Exception:
                pass


        # A failed COMMIT acknowledgement cannot prove the insert was absent.
        # Keep the source file so a potentially committed CV never references a
        # deleted PDF. A later read-only reconciliation must decide its outcome.
        if (
            not commit_attempted
            and rollback_confirmed
            and
            file_da_luu
            and
            os.path.isfile(file_da_luu)
        ):

            try:
                os.remove(file_da_luu)
            except Exception:
                pass


        return jsonify({

            "success": False,
            "code": ("CV_COMMIT_OUTCOME_UNKNOWN" if commit_attempted and not commit_confirmed
                     else "CV_UPLOAD_FAILED"),
            "CommitOutcome": ("UNKNOWN" if commit_attempted and not commit_confirmed
                              else "CONFIRMED" if commit_confirmed
                              else "NOT_ATTEMPTED"),
            "message": ("Chưa xác định được kết quả lưu CV. Không tải lại ngay; "
                        "hãy kiểm tra danh sách CV hoặc liên hệ quản trị viên."
                        if commit_attempted and not commit_confirmed
                        else "Không thể lưu CV. Vui lòng kiểm tra lại sau.")

        }), 500


    finally:

        if cursor:

            try:
                cursor.close()
            except Exception:
                pass


        if connection:

            try:
                connection.close()
            except Exception:
                pass
# =========================================================
# 2. API CẬP NHẬT CV (CHỈ ỨNG VIÊN CHỦ SỞ HỮU)
# =========================================================

@cv_bp.route("/api/cv/<int:cv_id>", methods=["PUT"])
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("UngVien")
def cap_nhat_cv(cv_id):
    connection = None
    cursor = None

    try:
        user = request.user
        tai_khoan_id = user["TaiKhoanID"]
        data = request.get_json() or {}

        tieu_de_cv = data.get("TieuDeCV")
        la_cv_mac_dinh = data.get("LaCVMacDinh")  # True/False/None

        connection = get_connection()
        cursor = connection.cursor()

        # Resolve the authenticated owner first, then serialize all CV changes
        # before reading the default flag used to decide whether to start a
        # new cycle. Reading that flag before the lock permits stale decisions.
        cursor.execute("""
            SELECT UngVienID
            FROM UngVien
            WHERE TaiKhoanID = ?
        """, (tai_khoan_id,))
        owner_row = cursor.fetchone()
        if not owner_row or not lock_candidate_default(cursor, owner_row[0]):
            return jsonify({
                "success": False,
                "message": "Không tìm thấy CV hoặc bạn không có quyền chỉnh sửa"
            }), 403

        # Kiểm tra xem CV này có thuộc về chính Ứng viên này không
        cursor.execute("""
            SELECT CV.CVID, CV.UngVienID, CV.LaCVMacDinh
            FROM CV
            INNER JOIN UngVien UV ON CV.UngVienID = UV.UngVienID
            WHERE CV.CVID = ? AND UV.TaiKhoanID = ?
        """, (cv_id, tai_khoan_id))

        cv_row = cursor.fetchone()
        if not cv_row or cv_row[1] != owner_row[0]:
            return jsonify({
                "success": False,
                "message": "Không tìm thấy CV hoặc bạn không có quyền chỉnh sửa"
            }), 403

        ung_vien_id = cv_row[1]

        # Chỉ ghi mốc mới khi chuyển từ CV không mặc định sang mặc định.
        if (la_cv_mac_dinh is True or la_cv_mac_dinh == 1) and cv_row[2] == 0:
            cursor.execute("""
                UPDATE CV
                SET LaCVMacDinh = 0,
                    NgayDatMacDinh = NULL
                WHERE UngVienID = ? AND CVID <> ?
            """, (ung_vien_id, cv_id))
            cursor.execute("""
                UPDATE CV 
                SET LaCVMacDinh = 1,
                    NgayDatMacDinh = SYSDATETIME(),
                    TieuDeCV = COALESCE(?, TieuDeCV),
                    NgayCapNhat = GETDATE()
                WHERE CVID = ?
            """, (tieu_de_cv, cv_id))
        else:
            # Sửa tiêu đề hoặc chọn lại CV đang mặc định không gia hạn mốc này.
            cursor.execute("""
                UPDATE CV 
                SET TieuDeCV = COALESCE(?, TieuDeCV),
                    NgayCapNhat = GETDATE()
                WHERE CVID = ?
            """, (tieu_de_cv, cv_id))

        if cursor.rowcount != 1:
            raise RuntimeError("Không thể cập nhật chính xác một CV.")

        connection.commit()

        return jsonify({
            "success": True,
            "message": "Cập nhật CV thành công"
        }), 200

    except Exception as e:
        if connection:
            connection.rollback()
        return jsonify({"success": False, "message": str(e)}), 500

    finally:
        if cursor:
            cursor.close()
        if connection:
            connection.close()

# =========================================================
# API PHÂN TÍCH CV BẰNG AI
# Ứng viên chỉ được phân tích CV của chính mình
# =========================================================

@cv_bp.route(
    "/api/cv/<int:cv_id>/phan-tich",
    methods=["POST"]
)
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("UngVien")
def phan_tich_cv_api(cv_id):

    connection = None
    cursor = None
    source_snapshot = None
    commit_attempted = False
    commit_confirmed = False

    try:

        user = request.user
        tai_khoan_id = user["TaiKhoanID"]

        connection = get_connection()
        cursor = connection.cursor()

        # ---------------------------------------------
        # 1. KIỂM TRA CV THUỘC ỨNG VIÊN
        # ---------------------------------------------

        cursor.execute("""
            SELECT
                CV.CVID,
                CV.DuongDanFile,
                CV.TenFile,
                CV.NoiDungTrichXuat,
                CV.UngVienID,
                CV.TrangThai

            FROM CV

            INNER JOIN UngVien UV
                ON CV.UngVienID = UV.UngVienID

            WHERE
                CV.CVID = ?
                AND UV.TaiKhoanID = ?
        """, (
            cv_id,
            tai_khoan_id
        ))

        row = cursor.fetchone()

        if not row:

            return jsonify({
                "success": False,
                "message":
                    "Không tìm thấy CV hoặc "
                    "CV không thuộc tài khoản của bạn"
            }), 404


        duong_dan_file = row[1]
        ten_file = row[2]
        noi_dung_text = row[3]


        # ---------------------------------------------
        # 2. TÌM FILE PDF
        # ---------------------------------------------

        file_path = None

        if ten_file:

            file_path = os.path.join(str(cv_root()), ten_file)


        if (
            not file_path
            or not os.path.isfile(file_path)
        ):

            if duong_dan_file:

                try:
                    file_path = str(resolve_files_path(str(duong_dan_file)))
                except ValueError:
                    file_path = None


        # ---------------------------------------------
        # 3. PHÂN TÍCH TƯỜNG MINH PHẢI ĐỌC ĐÚNG PDF NGUỒN HIỆN TẠI
        # ---------------------------------------------

        # The stored extraction can have been produced by an older extractor,
        # contain partial pages or refer to an older file. It is not independent
        # evidence that the current PDF is readable. Viewing historical results
        # remains separate; this POST must not publish a new completed snapshot
        # from an unavailable/unreadable source.
        if not file_path or not os.path.isfile(file_path):
            return jsonify({
                "success": False,
                "code": "CV_SOURCE_UNAVAILABLE",
                "message": "Không tìm thấy file PDF nguồn của CV. "
                    "Không thể tạo phân tích mới từ văn bản đã lưu chưa xác minh."
            }), 404

        noi_dung_da_luu = (noi_dung_text or "").replace("\x00", "")
        # The extractor and coordinate-based auxiliary parsers must all read
        # the same bytes, even when the original file changes mid-request.
        source_snapshot = CVSourceSnapshot(file_path, cv_id)
        pdf_report = trich_xuat_pdf_chi_tiet(source_snapshot.path)
        noi_dung_text = pdf_report.get("text")
        err_pdf = pdf_report.get("error")
        pdf_extraction = {
            "Complete": pdf_report.get("complete") is True,
            "PageCount": pdf_report.get("page_count", 0),
            "Warnings": pdf_report.get("warnings", []),
            "Pages": [{"Page": page.get("page_number"),
                       "Status": page.get("status"),
                       "Layout": page.get("layout"),
                       "Warnings": page.get("warnings", [])}
                      for page in pdf_report.get("pages", [])],
        }

        if (not pdf_extraction["Complete"] or err_pdf or not noi_dung_text
                or not str(noi_dung_text).strip()):
            return jsonify({
                "success": False,
                "code": "CV_PDF_UNREADABLE",
                "message": err_pdf or "PDF không có nội dung văn bản đọc được. "
                    "Vui lòng tải PDF có lớp văn bản; chưa hỗ trợ PDF scan/ảnh.",
                "PDFExtraction": pdf_extraction,
            }), 400

        noi_dung_text = noi_dung_text.replace("\x00", "")

        # ---------------------------------------------
        # 4. GỌI CV PARSER V25-CLEAN
        # ---------------------------------------------

        ket_qua = phan_tich_cv(
            noi_dung_text,
            file_path=source_snapshot.path,
        )
        # Persist/return page quality without retaining raw page text twice.
        # Layout warnings mean the text layer was read, not that order is proven.
        ket_qua["PDFExtraction"] = pdf_extraction

        # Prepare outside the owner lock, then serialize briefly with the
        # existing CV update/delete/default routes before publishing. Any owned
        # CV may be analyzed: becoming non-default is not itself an error.
        source_snapshot.verify_current()
        if not lock_candidate_default(cursor, row[4]):
            raise CVSourceChanged()
        cursor.execute("""
            SELECT CV.CVID, CV.DuongDanFile, CV.TenFile,
                   CV.NoiDungTrichXuat, CV.UngVienID, CV.TrangThai
            FROM CV WITH (UPDLOCK, HOLDLOCK)
            INNER JOIN UngVien UV ON CV.UngVienID = UV.UngVienID
            WHERE CV.CVID = ? AND UV.TaiKhoanID = ?
        """, (cv_id, tai_khoan_id))
        current = cursor.fetchone()
        if (not current or any(current[index] != row[index]
                               for index in (0, 1, 2, 4, 5))):
            raise CVSourceChanged()
        source_snapshot.verify_current()
        ket_qua["CVSource"] = source_snapshot.metadata()
        noi_dung_da_luu = (current[3] or "").replace("\x00", "")
        # No DML occurs before parsing and source checks have succeeded. A
        # snapshot failure still rolls both writes back in this transaction.
        if noi_dung_text != noi_dung_da_luu:
            cursor.execute("""
                UPDATE CV
                SET NoiDungTrichXuat = ?,
                    TrangThaiTrichXuat = N'DA_TRICH_XUAT',
                    NgayCapNhat = GETDATE()
                WHERE CVID = ?
            """, (noi_dung_text, cv_id))
            if cursor.rowcount != 1:
                raise CVSourceChanged()


        # ---------------------------------------------
        # 5. LƯU PhanTichCV
        # ---------------------------------------------

        cursor.execute("""
            INSERT INTO PhanTichCV
            (
                CVID,
                ModelName,
                ModelVersion,
                TrangThai,
                TongSoKyNang,
                SoNamKinhNghiem,
                NoiDungChuanHoa,
                EmbeddingVector,
                KetQuaJSON,
                ThoiGianPhanTich
            )

            OUTPUT
                INSERTED.PhanTichCVID

            VALUES
            (
                ?,
                ?,
                ?,
                ?,
                ?,
                ?,
                ?,
                ?,
                ?,
                SYSDATETIME()
            )
        """, (
            cv_id,
            "cv-rule-parser",
            "v25-clean-project-research",
            "HOAN_THANH",
            len(
                ket_qua.get(
                    "KyNang",
                    []
                )
            ),
            ket_qua.get(
                "KinhNghiemNam",
                0
            ),
            None,
            None,
            json.dumps(
                ket_qua,
                ensure_ascii=False,
                default=str
            )
        ))


        phan_tich_cv_id = (
            cursor.fetchone()[0]
        )


        source_snapshot.verify_current()
        commit_attempted = True
        connection.commit()
        commit_confirmed = True


        # ---------------------------------------------
        # 6. RESPONSE
        # ---------------------------------------------

        return jsonify({
            "success": True,
            "message":
                "Phân tích CV bằng AI thành công",
            "data": {
                "PhanTichCVID":
                    phan_tich_cv_id,

                "CVID":
                    cv_id,

                "ModelName":
                    "cv-rule-parser",

                "ModelVersion":
                    "v25-clean-project-research",

                "KetQua":
                    ket_qua
            }
        }), 201


    except (CVSourceChanged, CVSourceUnavailable) as source_error:

        if connection:
            try:
                connection.rollback()
            except Exception:
                pass
        unavailable = isinstance(source_error, CVSourceUnavailable)
        return jsonify({
            "success": False,
            "code": "CV_SOURCE_UNAVAILABLE" if unavailable else "CV_SOURCE_CHANGED",
            "message": ("Không còn file PDF nguồn; chưa lưu phân tích mới."
                        if unavailable else
                        "CV nguồn đã thay đổi trong khi phân tích; chưa lưu kết quả. "
                        "Vui lòng kiểm tra lại phiên bản CV."),
        }), 404 if unavailable else 409

    except Exception:

        if connection:

            try:
                connection.rollback()
            except Exception:
                pass


        return jsonify({
            "success": False,
            "code": ("CV_COMMIT_OUTCOME_UNKNOWN" if commit_attempted and not commit_confirmed
                     else "CV_ANALYSIS_FAILED"),
            "CommitOutcome": ("UNKNOWN" if commit_attempted and not commit_confirmed
                              else "CONFIRMED" if commit_confirmed
                              else "NOT_ATTEMPTED"),
            "message": ("Chưa xác định được kết quả lưu phân tích. Không phân tích lại ngay; "
                        "hãy kiểm tra kết quả đã lưu hoặc liên hệ quản trị viên."
                        if commit_attempted and not commit_confirmed
                        else "Không thể phân tích CV. Vui lòng kiểm tra lại sau.")
        }), 500


    finally:

        if source_snapshot is not None:
            try:
                source_snapshot.close()
            except Exception:
                # Connection/SQL-lock cleanup must still run if filesystem
                # cleanup itself fails; no original PDF is ever deleted here.
                pass

        if cursor:

            try:
                cursor.close()
            except Exception:
                pass


        if connection:

            try:
                connection.close()
            except Exception:
                pass
# =========================================================
# API XÓA CV
# - Ứng viên chỉ được xóa CV của mình
# - Admin được phép xóa
# - Không xóa CV đã dùng để ứng tuyển
# - Xóa dữ liệu AI phụ thuộc trước khi xóa CV
# - Xóa luôn file PDF vật lý
# =========================================================

@cv_bp.route("/api/cv/<int:cv_id>", methods=["DELETE"])
@yeu_cau_dang_nhap
def xoa_cv(cv_id):

    connection = None
    cursor = None

    try:

        # -------------------------------------------------
        # 1. NGƯỜI DÙNG HIỆN TẠI
        # -------------------------------------------------

        user = request.user

        vai_tro = user["VaiTro"]
        tai_khoan_id = user["TaiKhoanID"]


        # -------------------------------------------------
        # 2. KẾT NỐI DATABASE
        # -------------------------------------------------

        connection = get_connection()
        cursor = connection.cursor()


        # -------------------------------------------------
        # 3. LẤY CV + KIỂM TRA QUYỀN SỞ HỮU
        # -------------------------------------------------

        # Only discover the owner here; do not acquire a CV update lock before
        # the stable candidate-row lock shared with default switches/Matching.
        if vai_tro == "Admin":
            cursor.execute("""
                SELECT UngVienID
                FROM CV
                WHERE CVID = ?
            """, (cv_id,))
        elif vai_tro == "UngVien":
            cursor.execute("""
                SELECT UngVienID
                FROM UngVien
                WHERE TaiKhoanID = ?
            """, (tai_khoan_id,))
        else:
            return jsonify({
                "success": False,
                "message": "Bạn không có quyền xóa CV"
            }), 403

        owner_row = cursor.fetchone()
        if not owner_row or not lock_candidate_default(cursor, owner_row[0]):
            return jsonify({
                "success": False,
                "message": "Không tìm thấy CV hoặc CV không thuộc tài khoản của bạn"
            }), 404

        # Re-read all mutable CV fields and ownership after taking that lock.
        if vai_tro == "Admin":

            cursor.execute("""
                SELECT
                    CV.CVID,
                    CV.UngVienID,
                    CV.DuongDanFile,
                    CV.TenFile,
                    CV.LaCVMacDinh

                FROM CV

                WHERE CV.CVID = ?
            """, (
                cv_id,
            ))

        elif vai_tro == "UngVien":

            cursor.execute("""
                SELECT
                    CV.CVID,
                    CV.UngVienID,
                    CV.DuongDanFile,
                    CV.TenFile,
                    CV.LaCVMacDinh

                FROM CV

                INNER JOIN UngVien UV
                    ON CV.UngVienID = UV.UngVienID

                WHERE
                    CV.CVID = ?
                    AND UV.TaiKhoanID = ?
            """, (
                cv_id,
                tai_khoan_id
            ))

        else:

            return jsonify({
                "success": False,
                "message": "Bạn không có quyền xóa CV"
            }), 403


        cv_row = cursor.fetchone()


        if not cv_row or cv_row[1] != owner_row[0]:

            return jsonify({
                "success": False,
                "message":
                    "Không tìm thấy CV hoặc "
                    "CV không thuộc tài khoản của bạn"
            }), 404


        ung_vien_id = cv_row[1]
        duong_dan_file = cv_row[2]
        ten_file = cv_row[3]
        la_cv_mac_dinh = bool(cv_row[4])


        # -------------------------------------------------
        # 4. KIỂM TRA CV ĐÃ DÙNG ĐỂ ỨNG TUYỂN CHƯA
        #
        # DonUngTuyen có thể tham chiếu:
        # - trực tiếp CVID
        # - hoặc PhienBanID của CV
        # -------------------------------------------------

        cursor.execute("""
            SELECT COUNT(*)

            FROM DonUngTuyen DU

            LEFT JOIN CV_PhienBan PB
                ON DU.PhienBanID = PB.PhienBanID

            WHERE
                DU.CVID = ?
                OR PB.CVID = ?
        """, (
            cv_id,
            cv_id
        ))


        so_don_ung_tuyen = cursor.fetchone()[0]


        if so_don_ung_tuyen > 0:

            return jsonify({
                "success": False,
                "message":
                    "CV này đã được dùng để ứng tuyển nên "
                    "không thể xóa. Hệ thống cần giữ lại "
                    "lịch sử ứng tuyển."
            }), 409


        # -------------------------------------------------
        # 5. XÓA LỊCH SỬ GỢI Ý
        #
        # LichSuGoiY
        #     -> GoiYViecLam
        #     -> KetQuaMatching
        #     -> CV
        # -------------------------------------------------

        cursor.execute("""
            DELETE FROM LichSuGoiY

            WHERE GoiYID IN (

                SELECT GY.GoiYID

                FROM GoiYViecLam GY

                INNER JOIN KetQuaMatching KQ
                    ON GY.MatchingID = KQ.MatchingID

                WHERE
                    KQ.CVID = ?

                    OR KQ.PhanTichCVID IN (
                        SELECT PhanTichCVID
                        FROM PhanTichCV
                        WHERE CVID = ?
                    )
            )
        """, (
            cv_id,
            cv_id
        ))


        # -------------------------------------------------
        # 6. XÓA GỢI Ý VIỆC LÀM LIÊN QUAN
        # -------------------------------------------------

        cursor.execute("""
            DELETE FROM GoiYViecLam

            WHERE MatchingID IN (

                SELECT MatchingID

                FROM KetQuaMatching

                WHERE
                    CVID = ?

                    OR PhanTichCVID IN (
                        SELECT PhanTichCVID
                        FROM PhanTichCV
                        WHERE CVID = ?
                    )
            )
        """, (
            cv_id,
            cv_id
        ))


        # -------------------------------------------------
        # 7. XÓA PHẢN HỒI MATCHING
        # -------------------------------------------------

        cursor.execute("""
            DELETE FROM PhanHoiMatching

            WHERE MatchingID IN (

                SELECT MatchingID

                FROM KetQuaMatching

                WHERE
                    CVID = ?

                    OR PhanTichCVID IN (
                        SELECT PhanTichCVID
                        FROM PhanTichCV
                        WHERE CVID = ?
                    )
            )
        """, (
            cv_id,
            cv_id
        ))


        # -------------------------------------------------
        # 8. XÓA KẾT QUẢ MATCHING
        # -------------------------------------------------

        cursor.execute("""
            DELETE FROM KetQuaMatching

            WHERE
                CVID = ?

                OR PhanTichCVID IN (
                    SELECT PhanTichCVID
                    FROM PhanTichCV
                    WHERE CVID = ?
                )
        """, (
            cv_id,
            cv_id
        ))


        # -------------------------------------------------
        # 9. XÓA KẾT QUẢ PHÂN TÍCH CV
        # -------------------------------------------------

        cursor.execute("""
            DELETE FROM PhanTichCV
            WHERE CVID = ?
        """, (
            cv_id,
        ))


        # -------------------------------------------------
        # 10. XÓA KỸ NĂNG GẮN VỚI CV
        # -------------------------------------------------

        cursor.execute("""
            DELETE FROM CV_KyNang
            WHERE CVID = ?
        """, (
            cv_id,
        ))


        # -------------------------------------------------
        # 11. XÓA CHỨNG CHỈ GẮN VỚI CV
        # -------------------------------------------------

        cursor.execute("""
            DELETE FROM CV_ChungChi
            WHERE CVID = ?
        """, (
            cv_id,
        ))


        # -------------------------------------------------
        # 12. XÓA CÁC PHIÊN BẢN CV
        #
        # Đã kiểm tra DonUngTuyen ở trên nên lúc này
        # không còn bản ghi ứng tuyển giữ PhienBanID.
        # -------------------------------------------------

        cursor.execute("""
            DELETE FROM CV_PhienBan
            WHERE CVID = ?
        """, (
            cv_id,
        ))


        # -------------------------------------------------
        # 13. KIỂM TRA FILE CÓ ĐƯỢC CV KHÁC DÙNG KHÔNG
        # -------------------------------------------------

        cursor.execute("""
            SELECT COUNT(*)

            FROM CV

            WHERE
                CVID <> ?
                AND (
                    TenFile = ?
                    OR DuongDanFile = ?
                )
        """, (
            cv_id,
            ten_file,
            duong_dan_file
        ))


        file_dang_duoc_dung = cursor.fetchone()[0] > 0


        # -------------------------------------------------
        # 14. XÓA CV
        # -------------------------------------------------

        cursor.execute("""
            DELETE FROM CV
            WHERE CVID = ?
        """, (
            cv_id,
        ))

        if cursor.rowcount != 1:
            raise RuntimeError("Không thể xóa chính xác một CV.")

        # -------------------------------------------------
        # 15. NẾU CV VỪA XÓA LÀ CV MẶC ĐỊNH
        #     -> chọn CV hoạt động mới nhất còn lại
        # -------------------------------------------------

        if la_cv_mac_dinh:

            cursor.execute("""
                UPDATE CV WITH (UPDLOCK, HOLDLOCK)
                SET LaCVMacDinh = 0,
                    NgayDatMacDinh = NULL
                WHERE UngVienID = ?
            """, (
                ung_vien_id,
            ))


            cursor.execute("""
                SELECT TOP 1 CVID

                FROM CV WITH (UPDLOCK, HOLDLOCK)

                WHERE
                    UngVienID = ?
                    AND TrangThai = N'HOAT_DONG'

                ORDER BY
                    NgayCapNhat DESC,
                    CVID DESC
            """, (
                ung_vien_id,
            ))


            cv_mac_dinh_moi = cursor.fetchone()


            if cv_mac_dinh_moi:

                cursor.execute("""
                    UPDATE CV

                    SET
                        LaCVMacDinh = 1,
                        NgayDatMacDinh = SYSDATETIME(),
                        NgayCapNhat = GETDATE()

                    WHERE CVID = ?
                        AND UngVienID = ?
                        AND TrangThai = N'HOAT_DONG'
                        AND LaCVMacDinh = 0
                """, (
                    cv_mac_dinh_moi[0],
                    ung_vien_id,
                ))

                if cursor.rowcount != 1:
                    raise RuntimeError("Không thể cập nhật CV mặc định thay thế.")


        # -------------------------------------------------
        # 16. COMMIT DATABASE
        # -------------------------------------------------

        connection.commit()


        # -------------------------------------------------
        # 17. XÓA FILE PDF VẬT LÝ
        # -------------------------------------------------

        canh_bao_file = None


        if not file_dang_duoc_dung:

            try:

                thu_muc_cv = str(cv_root())


                file_path = None


                if ten_file:

                    file_path = os.path.abspath(
                        os.path.join(
                            thu_muc_cv,
                            os.path.basename(
                                str(ten_file)
                            )
                        )
                    )


                elif duong_dan_file:

                    file_path = str(resolve_files_path(str(duong_dan_file)))


                if (
                    file_path
                    and
                    os.path.commonpath([
                        thu_muc_cv,
                        file_path
                    ]) == thu_muc_cv
                    and
                    os.path.isfile(file_path)
                ):

                    os.remove(file_path)


            except Exception as file_error:

                canh_bao_file = (
                    "CV đã được xóa khỏi cơ sở dữ liệu "
                    "nhưng không xóa được file PDF: "
                    + str(file_error)
                )


        # -------------------------------------------------
        # 18. RESPONSE
        # -------------------------------------------------

        if canh_bao_file:

            return jsonify({
                "success": True,
                "message": canh_bao_file
            }), 200


        return jsonify({
            "success": True,
            "message": "Xóa CV thành công"
        }), 200


    except Exception as e:

        if connection:

            try:
                connection.rollback()
            except Exception:
                pass


        return jsonify({
            "success": False,
            "message": str(e)
        }), 500


    finally:

        if cursor:

            try:
                cursor.close()
            except Exception:
                pass


        if connection:

            try:
                connection.close()
            except Exception:
                pass
   
