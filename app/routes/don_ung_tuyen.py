import json
import os
from app.storage import cv_root, resolve_files_path

from flask import Blueprint, jsonify, request, render_template, send_file

from app.database import get_connection
from app.utils.datetime_utils import serialize_datetime
from app.services.notification_service import (
    application_notification_link,
    create_notification,
    mark_application_notifications_read,
)
from app.services.job_expiry_service import acquire_job_deadline_lock, business_date, run_job_expiry_sync
from app.services.cv_job_matching_service import calculate_cv_job_matching
from app.services.cv_summary_service import CVSummaryError
from app.services.jd_requirement_source_service import JDRequirementsConflict
from app.services.matching_assessment_service import assess_saved_matching
from app.services.matching_input_service import public_matching_explanation
from app.auth_middleware import (
    yeu_cau_dang_nhap,
    yeu_cau_vai_tro
)
from app.routes.viec_lam import (
    _lay_thong_tin_nha_tuyen_dung,
    _co_quyen_quan_ly_viec_lam,
    _dieu_kien_quan_ly_viec_lam,
)


# =========================================================
# BLUEPRINT
# =========================================================

don_ung_tuyen_bp = Blueprint(
    "don_ung_tuyen",
    __name__
)


@don_ung_tuyen_bp.route("/admin/thong-ke/don-ung-tuyen", methods=["GET"])
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("Admin")
def thong_ke_don_ung_tuyen_admin():
    """Count every application without loading CV data or changing its state."""
    connection = None
    cursor = None
    data = None
    failed = False
    try:
        connection = get_connection()
        connection.autocommit = False
        cursor = connection.cursor()
        # No job/status filter: withdrawn applications and personal jobs count too.
        # One aggregate keeps the total and status breakdown on the same read.
        cursor.execute("""
            SELECT DUT.TrangThai, COUNT_BIG(*) AS SoLuong
            FROM dbo.DonUngTuyen AS DUT
            GROUP BY DUT.TrangThai
            ORDER BY DUT.TrangThai
        """)
        # Verified against MAIN CK_DonUngTuyen_TrangThai. Keep unexpected groups
        # in the total as well, so an added status cannot silently lose records.
        known_states = (
            "TIEP_NHAN", "DA_XEM", "DUYET_HO_SO", "CAN_NHAC",
            "PHU_HOP", "CHUA_PHU_HOP", "RUT_HO_SO",
        )
        counts = dict.fromkeys(known_states, 0)
        for status, total in cursor.fetchall():
            if (not isinstance(status, str) or not status.strip()
                    or type(total) is not int or total < 0):
                raise ValueError("Invalid application statistics")
            counts[status] = counts.get(status, 0) + total
        data = {
            "TongSoDon": sum(counts.values()),
            "TheoTrangThai": [
                {"TrangThai": status, "SoLuong": total}
                for status, total in counts.items()
            ],
        }
    except Exception:
        failed = True
    finally:
        # End the read transaction; do not mark viewed, sync or send notices.
        if connection is not None:
            try:
                connection.rollback()
            except Exception:
                failed = True
        for resource in (cursor, connection):
            if resource is not None:
                try:
                    resource.close()
                except Exception:
                    failed = True
    if failed:
        response = jsonify({
            "success": False,
            "message": "Không thể tải thống kê đơn ứng tuyển. Vui lòng thử lại.",
        })
        response.headers["Cache-Control"] = "no-store"
        return response, 500
    response = jsonify({"success": True, "data": data})
    response.headers["Cache-Control"] = "no-store"
    return response


# =========================================================
# TRANG QUẢN LÝ ỨNG TUYỂN
# =========================================================

@don_ung_tuyen_bp.route(
    "/ung-tuyen-page",
    methods=["GET"]
)
def trang_ung_tuyen():
    return render_template(
        "ung_tuyen/dashboard.html"
    )


# =========================================================
# TRANG QUẢN LÝ HỒ SƠ ỨNG TUYỂN - NHÀ TUYỂN DỤNG
# =========================================================

@don_ung_tuyen_bp.route(
    "/nha-tuyen-dung/ung-vien-page",
    methods=["GET"]
)
def trang_ung_vien_nha_tuyen_dung():
    return render_template(
        "nha_tuyen_dung/ung_vien.html"
    )


# =========================================================
# GET - HỒ SƠ ỨNG TUYỂN VÀO CÁC TIN NHÀ TUYỂN DỤNG ĐƯỢC QUẢN LÝ
#
# Route:
#   GET /nha-tuyen-dung/don-ung-tuyen
#
# Phân quyền:
# - Chỉ tài khoản NhaTuyenDung.
# - Tin cá nhân: chỉ người đăng.
# - Tin công ty: còn membership cùng công ty và là người đăng hoặc quản trị viên.
# =========================================================

@don_ung_tuyen_bp.route(
    "/nha-tuyen-dung/don-ung-tuyen",
    methods=["GET"]
)
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("NhaTuyenDung")
def danh_sach_don_ung_tuyen_nha_tuyen_dung():

    connection = None
    cursor = None

    try:
        tai_khoan_id = request.user["TaiKhoanID"]

        connection = get_connection()
        cursor = connection.cursor()

        thong_tin_ntd, loi = _lay_thong_tin_nha_tuyen_dung(
            cursor, tai_khoan_id
        )
        if loi:
            return loi

        dieu_kien_quyen, tham_so_quyen = _dieu_kien_quan_ly_viec_lam(thong_tin_ntd)
        cursor.execute(
            f"""
            SELECT
                DUT.DonUngTuyenID,

                DUT.ViecLamID,
                VL.TieuDe,
                VL.CongTyID,
                CT.TenCongTy,
                VL.DiaDiem,

                DUT.UngVienID,
                UV.HoTen,
                TKUV.Email AS EmailUngVien,

                DUT.CVID,
                CV.TieuDeCV,

                DUT.PhienBanID,
                DUT.ThuGioiThieu,
                DUT.NgayUngTuyen,
                DUT.TrangThai,
                DUT.NgayCapNhat

            FROM DonUngTuyen DUT

            INNER JOIN ViecLam VL
                ON DUT.ViecLamID = VL.ViecLamID

            LEFT JOIN CongTy CT
                ON VL.CongTyID = CT.CongTyID

            INNER JOIN UngVien UV
                ON DUT.UngVienID = UV.UngVienID

            INNER JOIN TaiKhoan TKUV
                ON UV.TaiKhoanID = TKUV.TaiKhoanID

            INNER JOIN CV
                ON DUT.CVID = CV.CVID
                AND CV.UngVienID = DUT.UngVienID

            WHERE
                {dieu_kien_quyen}

            ORDER BY
                DUT.DonUngTuyenID DESC
            """,
            tham_so_quyen
        )

        columns = [
            column[0]
            for column in cursor.description
        ]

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
            "total": len(data),
            "data": data
        }), 200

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
# HELPER - TÌM FILE CV TRÊN MÁY
# =========================================================

def _tim_file_cv_nha_tuyen_dung(duong_dan_file, ten_file):

    candidates = []
    if duong_dan_file:
        try:
            candidates.append(str(resolve_files_path(str(duong_dan_file).strip())))
        except ValueError:
            pass
    if ten_file and str(ten_file).strip():
        try:
            candidates.append(str(resolve_files_path("files/cv/" + str(ten_file).strip())))
        except ValueError:
            pass

    seen = set()

    for candidate in candidates:

        if not candidate:
            continue

        full_path = os.path.abspath(candidate)

        if full_path in seen:
            continue

        seen.add(full_path)

        if os.path.isfile(full_path):
            return full_path

    return None


# =========================================================
# PUT - ĐÃ ĐỌC THÔNG BÁO SAU KHI NTD MỞ CHI TIẾT ĐƠN THÀNH CÔNG
# =========================================================

@don_ung_tuyen_bp.route(
    "/nha-tuyen-dung/don-ung-tuyen/<int:don_ung_tuyen_id>/thong-bao/da-doc",
    methods=["PUT"]
)
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("NhaTuyenDung")
def danh_dau_thong_bao_don_ung_tuyen_da_doc(don_ung_tuyen_id):
    connection = None
    cursor = None
    da_commit = False

    try:
        tai_khoan_id = request.user["TaiKhoanID"]
        connection = get_connection()
        connection.autocommit = False
        cursor = connection.cursor()
        # Giữ quyền hiện tại và nguồn sở hữu tin ổn định đến khi ghi nhận đã đọc.
        cursor.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE")
        thong_tin_ntd, loi = _lay_thong_tin_nha_tuyen_dung(
            cursor, tai_khoan_id, khoa_membership=True
        )
        if loi:
            return loi

        cursor.execute("""
            SELECT DUT.DonUngTuyenID, VL.NguoiDangID, VL.CongTyID
            FROM DonUngTuyen DUT WITH (HOLDLOCK)
            INNER JOIN ViecLam VL WITH (HOLDLOCK)
                ON DUT.ViecLamID = VL.ViecLamID
            WHERE DUT.DonUngTuyenID = ?
        """, (don_ung_tuyen_id,))
        rows = cursor.fetchmany(2)
        if not rows:
            return jsonify({
                "success": False,
                "message": "Không tìm thấy đơn ứng tuyển."
            }), 404
        if len(rows) != 1:
            return jsonify({
                "success": False,
                "message": "Dữ liệu đơn ứng tuyển không hợp lệ."
            }), 409

        don_row = rows[0]
        if not _co_quyen_quan_ly_viec_lam(
            thong_tin_ntd, don_row[1], don_row[2]
        ):
            return jsonify({
                "success": False,
                "message": "Bạn không có quyền xem đơn ứng tuyển này."
            }), 403

        so_luong = mark_application_notifications_read(
            cursor, tai_khoan_id, don_ung_tuyen_id
        )
        response = jsonify({
            "success": True,
            "DonUngTuyenID": don_ung_tuyen_id,
            "SoLuongDaDoc": so_luong,
        })
        connection.commit()
        da_commit = True
        return response, 200

    except Exception:
        return jsonify({
            "success": False,
            "message": "Không thể cập nhật thông báo của đơn ứng tuyển. Vui lòng thử lại."
        }), 500
    finally:
        if connection and not da_commit:
            try:
                connection.rollback()
            except Exception:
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
# GET - NHÀ TUYỂN DỤNG XEM FILE CV CỦA ĐƠN ỨNG TUYỂN
#
# Chỉ được xem khi:
# - Đúng vai trò NhaTuyenDung.
# - Tin cá nhân: NTD phải là người đăng tin.
# - Tin công ty: còn membership cùng công ty và là người đăng hoặc quản trị viên.
# =========================================================

@don_ung_tuyen_bp.route(
    "/nha-tuyen-dung/don-ung-tuyen/<int:don_ung_tuyen_id>/cv",
    methods=["GET"]
)
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("NhaTuyenDung")
def xem_cv_ung_vien_nha_tuyen_dung(don_ung_tuyen_id):

    connection = None
    cursor = None

    try:
        tai_khoan_id = request.user["TaiKhoanID"]

        connection = get_connection()
        cursor = connection.cursor()

        thong_tin_ntd, loi = _lay_thong_tin_nha_tuyen_dung(
            cursor, tai_khoan_id
        )
        if loi:
            return loi

        cursor.execute(
            """
            SELECT TOP 1
                DUT.DonUngTuyenID,
                DUT.CVID,
                CV.TieuDeCV,
                CV.DuongDanFile,
                CV.TenFile,
                CV.LoaiFile,
                UV.HoTen,
                VL.TieuDe,
                VL.CongTyID,
                VL.NguoiDangID

            FROM DonUngTuyen DUT

            INNER JOIN ViecLam VL
                ON DUT.ViecLamID = VL.ViecLamID

            INNER JOIN UngVien UV
                ON DUT.UngVienID = UV.UngVienID

            INNER JOIN CV
                ON DUT.CVID = CV.CVID

            WHERE
                DUT.DonUngTuyenID = ?
            """,
            (don_ung_tuyen_id,)
        )

        row = cursor.fetchone()

        if not row:
            return jsonify({
                "success": False,
                "message":
                    "Không tìm thấy đơn ứng tuyển hoặc "
                    "bạn không có quyền xem CV này."
            }), 404

        if not _co_quyen_quan_ly_viec_lam(thong_tin_ntd, row[9], row[8]):
            return jsonify({
                "success": False,
                "message": "Bạn không có quyền xem CV của đơn ứng tuyển này."
            }), 403

        duong_dan_file = row[3]
        ten_file = row[4]

        file_cv = _tim_file_cv_nha_tuyen_dung(
            duong_dan_file,
            ten_file
        )

        if not file_cv:
            return jsonify({
                "success": False,
                "message":
                    "Không tìm thấy file CV trên máy chủ."
            }), 404

        download_name = (
            str(ten_file).strip()
            if ten_file
            else os.path.basename(file_cv)
        )

        return send_file(
            file_cv,
            as_attachment=False,
            download_name=download_name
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
# GET - NHÀ TUYỂN DỤNG XEM KẾT QUẢ PHÂN TÍCH AI CỦA CV
#
# Không chạy lại AI.
# Lấy lần phân tích mới nhất đã lưu trong bảng PhanTichCV.
# =========================================================

@don_ung_tuyen_bp.route(
    "/nha-tuyen-dung/don-ung-tuyen/<int:don_ung_tuyen_id>/phan-tich-cv",
    methods=["GET"]
)
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("NhaTuyenDung")
def xem_phan_tich_cv_nha_tuyen_dung(don_ung_tuyen_id):

    connection = None
    cursor = None
    da_commit = False

    try:
        tai_khoan_id = request.user["TaiKhoanID"]

        connection = get_connection()
        connection.autocommit = False
        cursor = connection.cursor()

        thong_tin_ntd, loi = _lay_thong_tin_nha_tuyen_dung(
            cursor, tai_khoan_id, khoa_membership=True
        )
        if loi:
            return loi

        # -------------------------------------------------
        # 1. KIỂM TRA QUYỀN VÀ LẤY THÔNG TIN ĐƠN/CV
        # -------------------------------------------------

        cursor.execute(
            """
            SELECT TOP 1
                DUT.DonUngTuyenID,
                DUT.CVID,
                CV.TieuDeCV,
                UV.HoTen,
                TKUV.Email AS EmailUngVien,
                VL.ViecLamID,
                VL.TieuDe AS TieuDeViecLam,
                CV.DuongDanFile,
                DUT.TrangThai,
                VL.CongTyID,
                VL.NguoiDangID

            FROM DonUngTuyen DUT WITH (UPDLOCK, HOLDLOCK)

            INNER JOIN ViecLam VL WITH (HOLDLOCK)
                ON DUT.ViecLamID = VL.ViecLamID

            INNER JOIN UngVien UV
                ON DUT.UngVienID = UV.UngVienID

            INNER JOIN TaiKhoan TKUV
                ON UV.TaiKhoanID = TKUV.TaiKhoanID

            INNER JOIN CV
                ON DUT.CVID = CV.CVID

            WHERE
                DUT.DonUngTuyenID = ?
            """,
            (don_ung_tuyen_id,)
        )

        don_row = cursor.fetchone()

        if not don_row:
            return jsonify({
                "success": False,
                "message":
                    "Không tìm thấy đơn ứng tuyển hoặc "
                    "bạn không có quyền xem kết quả phân tích CV này."
            }), 404

        if not _co_quyen_quan_ly_viec_lam(thong_tin_ntd, don_row[10], don_row[9]):
            return jsonify({
                "success": False,
                "message": "Bạn không có quyền xem phân tích CV của đơn ứng tuyển này."
            }), 403

        cvid = don_row[1]
        tieu_de_cv = don_row[2]
        ho_ten = don_row[3]
        email_ung_vien = don_row[4]
        viec_lam_id = don_row[5]
        tieu_de_viec_lam = don_row[6]
        duong_dan_file = don_row[7]
        trang_thai_hien_tai = str(
            don_row[8] or ""
        ).strip().upper()

        # -------------------------------------------------
        # 2. LẤY LẦN PHÂN TÍCH CV MỚI NHẤT
        # -------------------------------------------------

        cursor.execute(
            """
            SELECT TOP 1
                PhanTichCVID,
                CVID,
                ModelName,
                ModelVersion,
                TrangThai,
                TongSoKyNang,
                SoNamKinhNghiem,
                KetQuaJSON,
                ThoiGianPhanTich

            FROM PhanTichCV

            WHERE CVID = ?

            ORDER BY
                ThoiGianPhanTich DESC,
                PhanTichCVID DESC
            """,
            (cvid,)
        )

        phan_tich_row = cursor.fetchone()

        # Matching cũ vẫn dùng được nếu bản phân tích CV liên quan không còn.
        # Chỉ trả lỗi thiếu phân tích sau khi kiểm tra cả kết quả Matching.
        ket_qua_raw = phan_tich_row[7] if phan_tich_row else None
        ket_qua = {}

        if phan_tich_row:
            try:
                if isinstance(ket_qua_raw, dict):
                    ket_qua = dict(ket_qua_raw)
                elif isinstance(ket_qua_raw, bytes):
                    ket_qua = json.loads(ket_qua_raw.decode("utf-8"))
                elif isinstance(ket_qua_raw, str):
                    ket_qua = json.loads(ket_qua_raw)
                else:
                    raise ValueError("Invalid stored analysis type")

                if not isinstance(ket_qua, dict):
                    raise ValueError("Stored analysis must be an object")
            except (ValueError, TypeError, UnicodeError):
                return jsonify({
                    "success": False,
                    "code": "CV_ANALYSIS_INVALID",
                    "message": "Dữ liệu phân tích CV đã lưu không hợp lệ."
                }), 409

        # -------------------------------------------------
        # 2.1. CAP NHAT RIENG TEN DU AN DE HIEN THI
        #
        # KetQuaJSON trong DB co the la ket qua phan tich cu.
        # Khong chay lai toan bo AI.
        # Chi chay project parser hien tai tren file PDF goc.
        # -------------------------------------------------

        try:

            if phan_tich_row and duong_dan_file:

                file_full_path = str(resolve_files_path(str(duong_dan_file)))

                if os.path.isfile(
                    file_full_path
                ):

                    from ai.project_parser import (
                        extract_project_titles_v4
                    )

                    ket_qua[
                        "DuAnHienThi"
                    ] = extract_project_titles_v4(
                        file_full_path,
                        global_min_score=6
                    )

        except Exception:

            # Neu project parser gap loi:
            # giu nguyen KetQuaJSON cu,
            # khong lam hong API nha tuyen dung.
            print("[PROJECT DISPLAY ERROR] Unable to prepare project display; stored analysis retained.")


        thoi_gian = phan_tich_row[8] if phan_tich_row else None

        if hasattr(thoi_gian, "isoformat"):
            thoi_gian = serialize_datetime(thoi_gian)

        # -------------------------------------------------
        # 3. LẤY KẾT QUẢ MATCHING MỚI NHẤT CỦA
        #    ĐÚNG CV ĐANG DÙNG + ĐÚNG VIỆC LÀM ĐANG ỨNG TUYỂN
        # -------------------------------------------------

        cursor.execute(
            """
            SELECT TOP 1
                MatchingID,
                DiemTong,
                DiemKyNang,
                DiemKinhNghiem,
                DiemHocVan,
                DiemViTri,
                DiemSemantic,
                KyNangPhuHopJSON,
                KyNangThieuJSON,
                GiaiThich,
                ModelName,
                ModelVersion,
                ThoiGianTinh

            FROM KetQuaMatching

            WHERE
                CVID = ?
                AND ViecLamID = ?

            ORDER BY
                ThoiGianTinh DESC,
                MatchingID DESC
            """,
            (
                cvid,
                viec_lam_id
            )
        )

        matching_row = cursor.fetchone()
        if not phan_tich_row and not matching_row:
            return jsonify({
                "success": False,
                "code": "CV_ANALYSIS_NOT_FOUND",
                "message": "CV này chưa có kết quả phân tích AI được lưu."
            }), 404

        matching_data = None

        def parse_json_value(raw_value):

            if raw_value is None:
                return None

            if isinstance(raw_value, dict):
                return raw_value

            if isinstance(raw_value, list):
                return raw_value

            if isinstance(raw_value, bytes):
                try:
                    raw_value = raw_value.decode("utf-8")
                except Exception:
                    return None

            if isinstance(raw_value, str):
                try:
                    return json.loads(raw_value)
                except Exception:
                    return None

            return None

        def to_float_or_none(value):

            if value is None:
                return None

            try:
                return float(value)
            except (
                TypeError,
                ValueError
            ):
                return None

        if matching_row:

            thoi_gian_matching = matching_row[12]

            if hasattr(
                thoi_gian_matching,
                "isoformat"
            ):
                thoi_gian_matching = (
                    serialize_datetime(thoi_gian_matching)
                )

            matching_data = {
                "MatchingID": matching_row[0],
                "DiemTong": to_float_or_none(
                    matching_row[1]
                ),
                "DiemKyNang": to_float_or_none(
                    matching_row[2]
                ),
                "DiemKinhNghiem": to_float_or_none(
                    matching_row[3]
                ),
                "DiemHocVan": to_float_or_none(
                    matching_row[4]
                ),
                "DiemViTri": to_float_or_none(
                    matching_row[5]
                ),
                "DiemSemantic": to_float_or_none(
                    matching_row[6]
                ),
                "KyNangPhuHop": parse_json_value(
                    matching_row[7]
                ),
                "KyNangThieu": parse_json_value(
                    matching_row[8]
                ),
                "GiaiThich": public_matching_explanation(parse_json_value(
                    matching_row[9]
                )),
                "ModelName": matching_row[10],
                "ModelVersion": matching_row[11],
                "ThoiGianTinh": thoi_gian_matching
            }
            assessment = assess_saved_matching(cursor, cvid, viec_lam_id,
                                               matching_data['MatchingID'])
            matching_data.update(assessment)
            if assessment.get('MatchingFreshness') != 'FRESH':
                for key in ('DiemTong', 'DiemKyNang', 'DiemKinhNghiem',
                            'DiemHocVan', 'DiemViTri', 'DiemSemantic'):
                    matching_data[key] = None

        # Dựng/serialize response trước mọi thay đổi nghiệp vụ.
        response = jsonify({
            "success": True,
            "data": {
                "DonUngTuyenID": don_ung_tuyen_id,
                "CVID": cvid,
                "TieuDeCV": tieu_de_cv,

                "HoTen": ho_ten,
                "EmailUngVien": email_ung_vien,

                "ViecLamID": viec_lam_id,
                "TieuDeViecLam": tieu_de_viec_lam,

                "PhanTichCVID": phan_tich_row[0] if phan_tich_row else None,
                "ModelName": phan_tich_row[2] if phan_tich_row else None,
                "ModelVersion": phan_tich_row[3] if phan_tich_row else None,
                "TrangThaiPhanTich": phan_tich_row[4] if phan_tich_row else None,
                "TongSoKyNang": phan_tich_row[5] if phan_tich_row else None,
                "SoNamKinhNghiem": phan_tich_row[6] if phan_tich_row else None,
                "KetQua": ket_qua,
                "ThoiGianPhanTich": thoi_gian,

                "Matching": matching_data
            }
        })

        # -------------------------------------------------
        # 4. GHI DA_XEM SAU KHI DA CHUAN BI RESPONSE HOP LE
        #
        # Chi chuyen:
        # TIEP_NHAN -> DA_XEM
        #
        # Neu CV da o trang thai khac thi khong thay doi.
        # -------------------------------------------------

        if trang_thai_hien_tai == "TIEP_NHAN":

            cursor.execute("""
                UPDATE DonUngTuyen
                SET
                    TrangThai = 'DA_XEM',
                    NgayCapNhat = SYSDATETIME()
                WHERE
                    DonUngTuyenID = ?
                    AND TrangThai = 'TIEP_NHAN'
            """, (
                don_ung_tuyen_id,
            ))

            so_dong_cap_nhat = cursor.rowcount
            if so_dong_cap_nhat not in (0, 1):
                return jsonify({
                    "success": False,
                    "message": "Trạng thái đơn ứng tuyển vừa thay đổi. Vui lòng thử lại."
                }), 409

            if so_dong_cap_nhat == 1:

                cursor.execute("""
                    INSERT INTO LichSuUngTuyen
                    (
                        DonUngTuyenID,
                        TrangThaiCu,
                        TrangThaiMoi,
                        GhiChu,
                        ThoiGian
                    )
                    VALUES
                    (
                        ?,
                        'TIEP_NHAN',
                        'DA_XEM',
                        N'Nhà tuyển dụng đã mở và xem hồ sơ ứng tuyển.',
                        SYSDATETIME()
                    )
                """, (
                    don_ung_tuyen_id,
                ))
                if cursor.rowcount != 1:
                    raise RuntimeError("Không thể ghi lịch sử xem hồ sơ.")

                # -------------------------------------------------
                # TAO THONG BAO CHO UNG VIEN KHI NTD XEM HO SO
                # -------------------------------------------------

                cursor.execute("""
                    INSERT INTO ThongBao
                    (
                        TaiKhoanID,
                        TieuDe,
                        NoiDung,
                        LoaiThongBao,
                        LienKet,
                        DaDoc,
                        NgayTao
                    )
                    SELECT
                        UV.TaiKhoanID,
                        N'Nh\u00e0 tuy\u1ec3n d\u1ee5ng \u0111\u00e3 xem h\u1ed3 s\u01a1 c\u1ee7a b\u1ea1n',
                        N'H\u1ed3 s\u01a1 \u1ee9ng tuy\u1ec3n c\u1ee7a b\u1ea1n cho v\u1ecb tr\u00ed '
                            + VL.TieuDe
                            + N' \u0111\u00e3 \u0111\u01b0\u1ee3c nh\u00e0 tuy\u1ec3n d\u1ee5ng xem.',
                        'TRANG_THAI_UNG_TUYEN',
                        ?,
                        0,
                        SYSDATETIME()
                    FROM DonUngTuyen DUT
                    INNER JOIN UngVien UV
                        ON DUT.UngVienID = UV.UngVienID
                    INNER JOIN ViecLam VL
                        ON DUT.ViecLamID = VL.ViecLamID
                    WHERE DUT.DonUngTuyenID = ?
                """, (
                    "/ung-tuyen-page",
                    don_ung_tuyen_id
                ))

                if cursor.rowcount != 1:
                    raise RuntimeError("Không thể tạo thông báo xem hồ sơ.")

                connection.commit()
                da_commit = True

                trang_thai_hien_tai = "DA_XEM"


        return response, 200

    except Exception:

        return jsonify({
            "success": False,
            "message": "Không thể tải phân tích CV. Vui lòng thử lại."
        }), 500

    finally:
        # Kết thúc mọi nhánh trả sớm/lỗi mà chưa commit, kể cả transaction đọc.
        if connection is not None and not da_commit:
            try:
                connection.rollback()
            except Exception:
                pass

        # Lỗi giải phóng tài nguyên không được biến commit thành response 500.
        if cursor is not None:
            try:
                cursor.close()
            except Exception:
                pass

        if connection is not None:
            try:
                connection.close()
            except Exception:
                pass


# =========================================================
# POST - TÍNH MATCHING CHO ĐƠN THUỘC PHẠM VI QUẢN LÝ CỦA NTD
# =========================================================

@don_ung_tuyen_bp.route(
    "/nha-tuyen-dung/don-ung-tuyen/<int:don_ung_tuyen_id>/tinh-matching",
    methods=["POST"]
)
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("NhaTuyenDung")
def tinh_matching_don_ung_tuyen_nha_tuyen_dung(don_ung_tuyen_id):
    connection = None
    cursor = None
    da_commit = False

    try:
        connection = get_connection()
        connection.autocommit = False
        cursor = connection.cursor()
        # Giữ hồ sơ, membership và phạm vi đơn ổn định đến khi lưu Matching.
        cursor.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE")
        thong_tin_ntd, loi = _lay_thong_tin_nha_tuyen_dung(
            cursor, request.user["TaiKhoanID"]
        )
        if loi:
            return loi

        cursor.execute("""
            SELECT DUT.CVID, DUT.ViecLamID, VL.NguoiDangID, VL.CongTyID
            FROM DonUngTuyen DUT WITH (HOLDLOCK)
            INNER JOIN ViecLam VL WITH (HOLDLOCK)
                ON VL.ViecLamID = DUT.ViecLamID
            WHERE DUT.DonUngTuyenID = ?
        """, (don_ung_tuyen_id,))
        rows = cursor.fetchmany(2)
        if not rows:
            return jsonify({
                "success": False,
                "message": "Không tìm thấy đơn ứng tuyển."
            }), 404
        if len(rows) != 1:
            return jsonify({
                "success": False,
                "message": "Dữ liệu đơn ứng tuyển không hợp lệ."
            }), 409

        don_row = rows[0]
        if not _co_quyen_quan_ly_viec_lam(
            thong_tin_ntd, don_row[2], don_row[3]
        ):
            return jsonify({
                "success": False,
                "message": "Bạn không có quyền tính Matching cho đơn ứng tuyển này."
            }), 403

        cvid, viec_lam_id = don_row[0], don_row[1]
        if cvid is None or viec_lam_id is None:
            return jsonify({
                "success": False,
                "message": "Đơn ứng tuyển chưa có CV hoặc việc làm hợp lệ."
            }), 409

        # Cặp CV/việc làm chỉ lấy từ đơn đã được kiểm tra quyền, không từ JSON.
        data = calculate_cv_job_matching(cvid, viec_lam_id, cursor=cursor)
        if data.get('MatchingNeedsRecalculation'):
            return jsonify({
                'success': False,
                'message': 'Kết quả Matching cần tính lại hoặc chưa xác minh được đầu vào hiện tại.',
                'data': data,
            }), 409
        response = jsonify({
            "success": True,
            "message": "Matching CV - việc làm thành công.",
            "data": data
        })
        connection.commit()
        da_commit = True
        return response, 200

    except JDRequirementsConflict as error:
        return jsonify({
            "success": False,
            "code": error.code,
            "message": error.message,
            "errors": error.errors,
        }), 409
    except Exception:
        return jsonify({
            "success": False,
            "message": "Chưa thể tính mức độ phù hợp cho CV này. Vui lòng thử lại."
        }), 500
    finally:
        if connection and not da_commit:
            try:
                connection.rollback()
            except Exception:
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
# GET - DANH SÁCH ĐƠN ỨNG TUYỂN CỦA ỨNG VIÊN ĐANG ĐĂNG NHẬP
# =========================================================

@don_ung_tuyen_bp.route(
    "/don-ung-tuyen",
    methods=["GET"]
)
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("UngVien")
def danh_sach_don_ung_tuyen():

    connection = None
    cursor = None

    try:
        user = request.user
        tai_khoan_id = user["TaiKhoanID"]

        connection = get_connection()
        cursor = connection.cursor()

        cursor.execute(
            """
            SELECT
                DUT.DonUngTuyenID,

                DUT.ViecLamID,
                VL.TieuDe,
                CT.TenCongTy,
                VL.DiaDiem,

                DUT.UngVienID,
                UV.HoTen,

                DUT.CVID,
                CV.TieuDeCV,

                DUT.PhienBanID,
                DUT.ThuGioiThieu,
                DUT.NgayUngTuyen,
                DUT.TrangThai,
                DUT.NgayCapNhat,

                CASE
                    WHEN EXISTS (
                        SELECT 1
                        FROM ThongBao TB

                        INNER JOIN NhaTuyenDung NTD_NHAC
                            ON VL.NguoiDangID =
                               NTD_NHAC.NhaTuyenDungID

                        WHERE
                            TB.TaiKhoanID =
                                NTD_NHAC.TaiKhoanID

                            AND TB.LoaiThongBao =
                                'NHAC_NHA_TUYEN_DUNG'

                            AND TB.LienKet =
                                CONCAT(
                                    '/nha-tuyen-dung/ung-vien-page?don_ung_tuyen_id=',
                                    DUT.DonUngTuyenID
                                )

                            AND TB.NgayTao >
                                DATEADD(
                                    HOUR,
                                    -24,
                                    SYSDATETIME()
                                )
                    )
                    THEN 1
                    ELSE 0
                END AS DaNhacTrong24Gio

            FROM DonUngTuyen DUT

            INNER JOIN ViecLam VL
                ON DUT.ViecLamID = VL.ViecLamID

            LEFT JOIN CongTy CT
                ON VL.CongTyID = CT.CongTyID

            INNER JOIN UngVien UV
                ON DUT.UngVienID = UV.UngVienID

            INNER JOIN CV
                ON DUT.CVID = CV.CVID

            WHERE UV.TaiKhoanID = ?

            ORDER BY
                DUT.DonUngTuyenID DESC
            """,
            (tai_khoan_id,)
        )

        columns = [
            column[0]
            for column in cursor.description
        ]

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
            "total": len(data),
            "data": data
        }), 200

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
# GET - TÌM VIỆC LÀM ỨNG VIÊN KHÔNG CÓ ĐƠN CÒN HIỆU LỰC
# =========================================================

@don_ung_tuyen_bp.route(
    "/ung-vien/viec-lam-chua-ung-tuyen",
    methods=["GET"]
)
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("UngVien")
def tim_viec_lam_chua_ung_tuyen():

    connection = None
    cursor = None

    try:
        tai_khoan_id = request.user["TaiKhoanID"]
        tu_khoa = (request.args.get("q") or "").strip()
        viec_lam_id = None

        if "viec_lam_id" in request.args:
            try:
                viec_lam_id = int(request.args.get("viec_lam_id"))
                if viec_lam_id <= 0:
                    raise ValueError
            except (TypeError, ValueError):
                return jsonify({
                    "success": False,
                    "message": "ViecLamID không hợp lệ."
                }), 400

        connection = get_connection()
        connection.autocommit = False
        cursor = connection.cursor()
        ngay_nghiep_vu = business_date()

        cursor.execute(
            """
            SELECT TOP 2 UngVienID
            FROM UngVien
            WHERE TaiKhoanID = ?
            """,
            (tai_khoan_id,)
        )
        ho_so_ung_vien = cursor.fetchall()

        if not ho_so_ung_vien:
            return jsonify({
                "success": False,
                "message": "Không tìm thấy hồ sơ ứng viên của tài khoản này."
            }), 404

        if len(ho_so_ung_vien) != 1:
            return jsonify({
                "success": False,
                "message": "Dữ liệu hồ sơ ứng viên không nhất quán."
            }), 409

        ung_vien_id = ho_so_ung_vien[0][0]

        if viec_lam_id is None and not tu_khoa:
            return jsonify({
                "success": True,
                "total": 0,
                "data": []
            }), 200

        if viec_lam_id is not None:
            cursor.execute(
                """
                SELECT TOP 1 DonUngTuyenID
                FROM DonUngTuyen
                WHERE UngVienID = ? AND ViecLamID = ?
                    AND (TrangThai IS NULL OR TrangThai <> 'RUT_HO_SO')
                """,
                (ung_vien_id, viec_lam_id)
            )

            if cursor.fetchone():
                return jsonify({
                    "success": False,
                    "message": "Bạn đang có đơn ứng tuyển cho công việc này."
                }), 409

            dieu_kien_tim = "AND VL.ViecLamID = ?"
            thu_tu = "VL.NgayDang DESC, VL.ViecLamID DESC"
            tham_so = (ngay_nghiep_vu, ung_vien_id, viec_lam_id)
        else:
            # Các ký tự wildcard được tìm như văn bản, không mở rộng phạm vi.
            tu_khoa_like = (
                tu_khoa.replace("~", "~~")
                .replace("%", "~%")
                .replace("_", "~_")
                .replace("[", "~[")
            )
            dieu_kien_tim = "AND VL.TieuDe LIKE ? ESCAPE '~'"
            thu_tu = """
                CASE WHEN VL.TieuDe LIKE ? ESCAPE '~' THEN 0 ELSE 1 END,
                VL.NgayDang DESC,
                VL.ViecLamID DESC
            """
            tham_so = (
                ngay_nghiep_vu,
                ung_vien_id,
                f"%{tu_khoa_like}%",
                f"{tu_khoa_like}%"
            )

        # Chỉ ghép các SQL fragment cố định; toàn bộ input dùng parameter.
        cursor.execute(
            """
            SELECT TOP 10
                VL.ViecLamID,
                VL.TieuDe,
                CT.TenCongTy,
                VL.DiaDiem,
                VL.HanUngTuyen,
                VL.HinhThucLamViec,
                VL.MucLuongHienThi
            FROM ViecLam VL
            LEFT JOIN CongTy CT ON VL.CongTyID = CT.CongTyID
            WHERE VL.TrangThai = N'DANG_TUYEN'
                AND (
                    VL.HanUngTuyen IS NULL
                    OR CAST(VL.HanUngTuyen AS date) >= ?
                )
                AND NOT EXISTS (
                    SELECT 1
                    FROM DonUngTuyen DUT
                    WHERE DUT.UngVienID = ?
                        AND DUT.ViecLamID = VL.ViecLamID
                        AND (DUT.TrangThai IS NULL OR DUT.TrangThai <> 'RUT_HO_SO')
                )
            """ + dieu_kien_tim + " ORDER BY " + thu_tu,
            tham_so
        )

        columns = [column[0] for column in cursor.description]
        data = []

        for row in cursor.fetchall():
            item = {}
            for index, column in enumerate(columns):
                value = row[index]
                item[column] = (
                    serialize_datetime(value)
                    if hasattr(value, "isoformat") else value
                )
            data.append(item)

        if viec_lam_id is not None and not data:
            return jsonify({
                "success": False,
                "message": "Việc làm không tồn tại, đã đóng hoặc đã hết hạn ứng tuyển."
            }), 404

        return jsonify({
            "success": True,
            "total": len(data),
            "data": data
        }), 200

    except Exception:
        return jsonify({
            "success": False,
            "message": "Không thể tìm việc làm. Vui lòng thử lại."
        }), 500

    finally:
        if cursor:
            cursor.close()
        if connection:
            connection.close()


# =========================================================
# POST - ỨNG VIÊN NỘP ĐƠN ỨNG TUYỂN
# =========================================================

@don_ung_tuyen_bp.route(
    "/don-ung-tuyen",
    methods=["POST"]
)
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("UngVien")
def tao_don_ung_tuyen():

    connection = None
    cursor = None
    dang_tao_don = False

    try:
        user = request.user
        tai_khoan_id = user["TaiKhoanID"]

        data = request.get_json() or {}

        viec_lam_id = data.get("ViecLamID")
        cvid = data.get("CVID")

        thu_gioi_thieu = (
            data.get("ThuGioiThieu")
            or None
        )

        # -------------------------------------------------
        # 1. KIỂM TRA DỮ LIỆU ĐẦU VÀO
        # -------------------------------------------------

        if not viec_lam_id:
            return jsonify({
                "success": False,
                "message": "Vui lòng chọn việc làm cần ứng tuyển."
            }), 400

        if not cvid:
            return jsonify({
                "success": False,
                "message": "Vui lòng chọn CV để ứng tuyển."
            }), 400

        try:
            viec_lam_id = int(viec_lam_id)
            cvid = int(cvid)
        except (TypeError, ValueError):
            return jsonify({
                "success": False,
                "message": "ViecLamID hoặc CVID không hợp lệ."
            }), 400

        connection = get_connection()
        connection.autocommit = False
        cursor = connection.cursor()
        ngay_nghiep_vu = run_job_expiry_sync(connection, cursor)
        acquire_job_deadline_lock(cursor)

        # -------------------------------------------------
        # 2. LẤY ỨNG VIÊN TỪ TÀI KHOẢN ĐANG ĐĂNG NHẬP
        # -------------------------------------------------

        cursor.execute(
            """
            SELECT TOP 2
                UngVienID,
                HoTen
            FROM UngVien
            WHERE TaiKhoanID = ?
            """,
            (tai_khoan_id,)
        )

        ho_so_ung_vien = cursor.fetchall()

        if not ho_so_ung_vien:
            return jsonify({
                "success": False,
                "message": "Không tìm thấy hồ sơ ứng viên của tài khoản này."
            }), 404

        if len(ho_so_ung_vien) != 1:
            return jsonify({
                "success": False,
                "message": "Dữ liệu hồ sơ ứng viên không nhất quán."
            }), 409

        ung_vien = ho_so_ung_vien[0]
        ung_vien_id = ung_vien[0]
        ho_ten = ung_vien[1]

        # -------------------------------------------------
        # 3. KIỂM TRA CV THUỘC ĐÚNG ỨNG VIÊN
        # -------------------------------------------------

        cursor.execute(
            """
            SELECT
                CV.CVID,
                CV.TieuDeCV
            FROM CV
            INNER JOIN UngVien UV
                ON CV.UngVienID = UV.UngVienID
            WHERE
                CV.CVID = ?
                AND UV.TaiKhoanID = ?
            """,
            (
                cvid,
                tai_khoan_id
            )
        )

        cv_row = cursor.fetchone()

        if not cv_row:
            return jsonify({
                "success": False,
                "message": "CV không tồn tại hoặc không thuộc tài khoản của bạn."
            }), 403

        tieu_de_cv = cv_row[1]

        # -------------------------------------------------
        # 4. KHÔNG CHO TẠO TRÙNG ĐƠN CÒN HIỆU LỰC
        # Chỉ RUT_HO_SO cho phép tạo lần nộp mới. NULL/trạng thái chưa biết
        # tiếp tục chặn an toàn; không sửa hoặc dùng lại đơn lịch sử đã rút.
        # -------------------------------------------------

        cursor.execute(
            """
            SELECT TOP 1
                DonUngTuyenID,
                TrangThai
            FROM DonUngTuyen WITH (UPDLOCK, HOLDLOCK)
            WHERE
                UngVienID = ?
                AND ViecLamID = ?
                AND (TrangThai IS NULL OR TrangThai <> 'RUT_HO_SO')
            ORDER BY DonUngTuyenID DESC
            """,
            (
                ung_vien_id,
                viec_lam_id
            )
        )

        don_da_co = cursor.fetchone()

        if don_da_co:
            return jsonify({
                "success": False,
                "message": "Bạn đang có đơn ứng tuyển cho công việc này.",
                "DonUngTuyenID": don_da_co[0],
                "TrangThai": don_da_co[1]
            }), 409

        # -------------------------------------------------
        # 5. KIỂM TRA VIỆC LÀM CÒN ĐANG TUYỂN
        # -------------------------------------------------

        cursor.execute(
            """
            SELECT
                VL.ViecLamID,
                VL.TieuDe,
                CT.TenCongTy,
                VL.NguoiDangID,
                NTD.TaiKhoanID AS TaiKhoanNguoiDangID
            FROM ViecLam VL WITH (HOLDLOCK)
            LEFT JOIN CongTy CT
                ON VL.CongTyID = CT.CongTyID
            LEFT JOIN NhaTuyenDung NTD
                ON VL.NguoiDangID = NTD.NhaTuyenDungID
            WHERE
                VL.ViecLamID = ?
                AND VL.TrangThai = N'DANG_TUYEN'
                AND (
                    VL.HanUngTuyen IS NULL
                    OR CAST(VL.HanUngTuyen AS date) >= ?
                )
            """,
            (viec_lam_id, ngay_nghiep_vu)
        )

        viec_lam = cursor.fetchone()

        if not viec_lam:
            return jsonify({
                "success": False,
                "message": "Việc làm không tồn tại, đã đóng hoặc đã hết hạn ứng tuyển."
            }), 404

        tieu_de_viec_lam = viec_lam[1]
        ten_cong_ty = viec_lam[2]
        tai_khoan_nguoi_dang_id = viec_lam[4]

        if viec_lam[3] is None or tai_khoan_nguoi_dang_id is None:
            return jsonify({
                "success": False,
                "message": "Không xác định được tài khoản người đăng tin tuyển dụng."
            }), 409

        # -------------------------------------------------
        # 6. TẠO ĐƠN ỨNG TUYỂN
        #
        # PhienBanID được phép NULL theo cấu trúc DB hiện tại.
        # TrangThai không truyền vào để SQL Server tự dùng
        # DEFAULT = 'TIEP_NHAN'.
        # -------------------------------------------------

        dang_tao_don = True
        cursor.execute(
            """
            INSERT INTO DonUngTuyen
            (
                ViecLamID,
                UngVienID,
                CVID,
                PhienBanID,
                ThuGioiThieu,
                NgayUngTuyen,
                TrangThai
            )
            OUTPUT INSERTED.DonUngTuyenID
            VALUES
            (
                ?,
                ?,
                ?,
                NULL,
                ?,
                SYSDATETIME(),
                'TIEP_NHAN'
            )
            """,
            (
                viec_lam_id,
                ung_vien_id,
                cvid,
                thu_gioi_thieu
            )
        )

        don_ung_tuyen_id = cursor.fetchone()[0]
        dang_tao_don = False


            # -------------------------------------------------
            # 7. GHI LỊCH SỬ: ỨNG VIÊN NỘP HỒ SƠ
            # -------------------------------------------------

        cursor.execute("""
            INSERT INTO LichSuUngTuyen
            (
                DonUngTuyenID,
                TrangThaiCu,
                TrangThaiMoi,
                GhiChu,
                ThoiGian
            )
            VALUES
            (
                ?,
                NULL,
                'TIEP_NHAN',
                N'Ứng viên nộp hồ sơ ứng tuyển.',
                SYSDATETIME()
            )
        """, (
            don_ung_tuyen_id,
        ))

        create_notification(
            cursor,
            tai_khoan_nguoi_dang_id,
            "Có ứng viên mới ứng tuyển",
            f"{ho_ten} vừa ứng tuyển vào vị trí {tieu_de_viec_lam}.",
            "UNG_VIEN_MOI_UNG_TUYEN",
            application_notification_link(don_ung_tuyen_id)
        )

        connection.commit()

        # Kết thúc connection nghiệp vụ trước khi service mở transaction AI riêng.
        try:
            cursor.close()
        except Exception:
            pass
        cursor = None
        try:
            connection.close()
        except Exception:
            pass
        connection = None

        # Đơn, lịch sử và thông báo đã commit. AI dùng transaction riêng;
        # lỗi Matching không được làm mất kết quả ứng tuyển thành công.
        try:
            matching_data = calculate_cv_job_matching(cvid, viec_lam_id)
            matching_response = {
                "TrangThai": matching_data["TrangThai"],
                "MatchingID": matching_data["MatchingID"],
                "DiemTong": matching_data["DiemTong"]
            }
        except JDRequirementsConflict as error:
            matching_response = {
                "TrangThai": "CAN_XAC_NHAN_YEU_CAU",
                "Code": error.code,
                "message": "Hồ sơ đã được gửi. Yêu cầu tuyển dụng cần được nhà tuyển dụng xác nhận lại trước khi tính Matching."
            }
        except CVSummaryError as error:
            matching_response = {
                "TrangThai": "CAN_PHAN_TICH_CV",
                "Code": error.code,
                "message": "Hồ sơ đã được gửi. Hãy phân tích và kiểm tra CV đã chọn để có kết quả phù hợp hiện tại."
            }
        except Exception:
            matching_response = {
                "TrangThai": "LOI",
                "message": "Chưa thể tính mức độ phù hợp cho CV này. Bạn có thể thử lại sau."
            }

        return jsonify({
            "success": True,
            "message": "Ứng tuyển thành công.",
            "Matching": matching_response,
            "data": {
                "DonUngTuyenID": don_ung_tuyen_id,
                "ViecLamID": viec_lam_id,
                "TieuDe": tieu_de_viec_lam,
                "TenCongTy": ten_cong_ty,
                "UngVienID": ung_vien_id,
                "HoTen": ho_ten,
                "CVID": cvid,
                "TieuDeCV": tieu_de_cv,
                "PhienBanID": None,
                "ThuGioiThieu": thu_gioi_thieu,
                "TrangThai": "TIEP_NHAN"
            }
        }), 201

    except Exception as e:

        if connection:
            try:
                connection.rollback()
            except Exception:
                pass

        # The filtered UNIQUE key is the final protection against another
        # writer racing the locked check. Only translate an INSERT failure
        # for this application; never disclose SQL text or constraint details.
        duplicate_key = any(
            (isinstance(detail, int) and detail in (2601, 2627))
            or (isinstance(detail, str) and any(
                marker in detail for marker in ("(2601)", "(2627)")
            ))
            for detail in getattr(e, "args", ())
        )
        if dang_tao_don and duplicate_key:
            return jsonify({
                "success": False,
                "message": "Bạn đang có đơn ứng tuyển cho công việc này. Vui lòng tải lại trạng thái."
            }), 409

        return jsonify({
            "success": False,
            "message": "Không thể gửi hồ sơ. Vui lòng kiểm tra lại trạng thái ứng tuyển trước khi thử lại."
        }), 500

    finally:

        if cursor:
            cursor.close()

        if connection:
            connection.close()
# =========================================================
# PUT - CHỈNH SỬA ĐƠN ỨNG TUYỂN
# Chỉ cho phép ứng viên chỉnh sửa khi trạng thái = DA_NOP
# =========================================================

@don_ung_tuyen_bp.route(
    "/don-ung-tuyen/<int:don_ung_tuyen_id>",
    methods=["PUT"]
)
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("UngVien")
def cap_nhat_don_ung_tuyen(don_ung_tuyen_id):

    connection = None
    cursor = None

    try:
        user = request.user
        tai_khoan_id = user["TaiKhoanID"]

        data = request.get_json(silent=True) or {}

        cvid = data.get("CVID")
        thu_gioi_thieu = data.get("ThuGioiThieu")

        # -------------------------------------------------
        # 1. KIỂM TRA CVID
        # -------------------------------------------------
        if cvid is None:
            return jsonify({
                "success": False,
                "message": "Thiếu CVID"
            }), 400

        try:
            cvid = int(cvid)
        except (TypeError, ValueError):
            return jsonify({
                "success": False,
                "message": "CVID phải là số nguyên"
            }), 400

        if isinstance(thu_gioi_thieu, str):
            thu_gioi_thieu = thu_gioi_thieu.strip()

            if not thu_gioi_thieu:
                thu_gioi_thieu = None

        # -------------------------------------------------
        # 2. KẾT NỐI DATABASE
        # -------------------------------------------------
        connection = get_connection()
        cursor = connection.cursor()

        # -------------------------------------------------
        # 3. KIỂM TRA ĐƠN THUỘC ỨNG VIÊN ĐANG ĐĂNG NHẬP
        # -------------------------------------------------
        cursor.execute("""
            SELECT
                DUT.DonUngTuyenID,
                DUT.UngVienID,
                DUT.TrangThai
            FROM DonUngTuyen DUT

            INNER JOIN UngVien UV
                ON DUT.UngVienID = UV.UngVienID

            WHERE
                DUT.DonUngTuyenID = ?
                AND UV.TaiKhoanID = ?
        """, (
            don_ung_tuyen_id,
            tai_khoan_id
        ))

        don_row = cursor.fetchone()

        if not don_row:
            return jsonify({
                "success": False,
                "message":
                    "Không tìm thấy đơn ứng tuyển hoặc "
                    "bạn không có quyền chỉnh sửa"
            }), 404

        ung_vien_id = don_row[1]
        trang_thai = don_row[2]

        # -------------------------------------------------
        # 4. CHỈ CHO SỬA KHI ĐƠN VỪA NỘP
        # -------------------------------------------------
        if trang_thai != "TIEP_NHAN":
            return jsonify({
                "success": False,
                "message":
                    "Đơn đã được xử lý nên không thể chỉnh sửa."
            }), 409

        # -------------------------------------------------
        # 5. KIỂM TRA CV MỚI THUỘC ĐÚNG ỨNG VIÊN
        # -------------------------------------------------
        cursor.execute("""
            SELECT CVID
            FROM CV
            WHERE
                CVID = ?
                AND UngVienID = ?
        """, (
            cvid,
            ung_vien_id
        ))

        cv_row = cursor.fetchone()

        if not cv_row:
            return jsonify({
                "success": False,
                "message":
                    "CV không tồn tại hoặc không thuộc tài khoản của bạn."
            }), 403

        # -------------------------------------------------
        # 6. CẬP NHẬT ĐƠN
        # -------------------------------------------------
        cursor.execute("""
            UPDATE DonUngTuyen
            SET
                CVID = ?,
                PhienBanID = NULL,
                ThuGioiThieu = ?,
                NgayCapNhat = SYSDATETIME()
            WHERE DonUngTuyenID = ?
        """, (
            cvid,
            thu_gioi_thieu,
            don_ung_tuyen_id
        ))

        connection.commit()

        return jsonify({
            "success": True,
            "message": "Cập nhật đơn ứng tuyển thành công.",
            "data": {
                "DonUngTuyenID": don_ung_tuyen_id,
                "CVID": cvid,
                "ThuGioiThieu": thu_gioi_thieu,
                "TrangThai": "TIEP_NHAN"
            }
        }), 200

    except Exception as e:

        if connection:
            connection.rollback()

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
# PUT - RÚT ĐƠN ỨNG TUYỂN
# Không xóa dữ liệu, chỉ đổi TIEP_NHAN -> RUT_HO_SO
# Đồng thời ghi lịch sử ứng tuyển
# =========================================================

@don_ung_tuyen_bp.route(
    "/don-ung-tuyen/<int:don_ung_tuyen_id>/rut-don",
    methods=["PUT"]
)
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("UngVien")
def rut_don_ung_tuyen(don_ung_tuyen_id):

    connection = None
    cursor = None
    da_commit = False

    try:
        tai_khoan_id = request.user["TaiKhoanID"]

        connection = get_connection()
        connection.autocommit = False
        cursor = connection.cursor()

        # -------------------------------------------------
        # 1. KIỂM TRA ĐƠN CÓ THUỘC ỨNG VIÊN HIỆN TẠI KHÔNG
        # -------------------------------------------------

        cursor.execute("""
            SELECT
                DUT.DonUngTuyenID,
                DUT.TrangThai
            FROM DonUngTuyen DUT

            INNER JOIN UngVien UV
                ON DUT.UngVienID = UV.UngVienID

            WHERE
                DUT.DonUngTuyenID = ?
                AND UV.TaiKhoanID = ?
        """, (
            don_ung_tuyen_id,
            tai_khoan_id
        ))

        row = cursor.fetchone()

        if not row:
            return jsonify({
                "success": False,
                "message":
                    "Không tìm thấy đơn ứng tuyển hoặc "
                    "bạn không có quyền rút đơn."
            }), 404

        trang_thai = row[1]

        # -------------------------------------------------
        # 2. CHỈ CHO RÚT KHI ĐANG Ở TRẠNG THÁI TIEP_NHAN
        # -------------------------------------------------

        if trang_thai != "TIEP_NHAN":
            return jsonify({
                "success": False,
                "message":
                    "Chỉ có thể rút đơn khi hồ sơ "
                    "đang ở trạng thái Đã nộp."
            }), 409

        # -------------------------------------------------
        # 3. CẬP NHẬT TRẠNG THÁI ĐƠN
        # -------------------------------------------------

        cursor.execute("""
            UPDATE DonUngTuyen
            SET
                TrangThai = 'RUT_HO_SO',
                NgayCapNhat = SYSDATETIME()
            WHERE
                DonUngTuyenID = ?
                AND TrangThai = 'TIEP_NHAN'
        """, (
            don_ung_tuyen_id,
        ))

        if cursor.rowcount != 1:
            return jsonify({
                "success": False,
                "message": "Trạng thái đơn đã thay đổi. Vui lòng tải lại dữ liệu."
            }), 409

        # -------------------------------------------------
        # 4. GHI LỊCH SỬ ỨNG TUYỂN
        # -------------------------------------------------

        cursor.execute("""
            INSERT INTO LichSuUngTuyen
            (
                DonUngTuyenID,
                TrangThaiCu,
                TrangThaiMoi,
                GhiChu,
                ThoiGian
            )
            VALUES
            (
                ?,
                'TIEP_NHAN',
                'RUT_HO_SO',
                N'Ứng viên rút hồ sơ ứng tuyển.',
                SYSDATETIME()
            )
        """, (
            don_ung_tuyen_id,
        ))

        # -------------------------------------------------
        # 5. COMMIT
        # -------------------------------------------------

        connection.commit()
        da_commit = True

        return jsonify({
            "success": True,
            "message": "Rút đơn ứng tuyển thành công.",
            "data": {
                "DonUngTuyenID": don_ung_tuyen_id,
                "TrangThai": "RUT_HO_SO"
            }
        }), 200

    except Exception:
        return jsonify({
            "success": False,
            "message": "Không thể rút hồ sơ. Vui lòng kiểm tra lại trạng thái đơn trước khi thử lại."
        }), 500

    finally:

        if connection and not da_commit:
            try:
                connection.rollback()
            except Exception:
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
# PUT - NHÀ TUYỂN DỤNG CẬP NHẬT TRẠNG THÁI ĐƠN ỨNG TUYỂN
#
# Route:
#   PUT /don-ung-tuyen/<DonUngTuyenID>/trang-thai
#
# JSON:
#   {
#       "TrangThaiMoi": "DANG_XEM_XET",
#       "GhiChu": "Nhà tuyển dụng bắt đầu xem hồ sơ."
#   }
#
# Phân quyền:
# - Chỉ tài khoản NhaTuyenDung.
# - Tin cá nhân thuộc người đăng; tin công ty cần membership và quyền quản lý hiện tại.
#
# Luồng hợp lệ:
# DA_NOP
#   -> DANG_XEM_XET
#   -> TU_CHOI
#
# DANG_XEM_XET
#   -> MOI_PHONG_VAN
#   -> TU_CHOI
#
# MOI_PHONG_VAN
#   -> DA_PHONG_VAN
#   -> TU_CHOI
#
# DA_PHONG_VAN
#   -> DAT
#   -> TU_CHOI
#
# DAT / TU_CHOI / RUT_HO_SO là trạng thái kết thúc.
# =========================================================


# =========================================================
# POST - UNG VIEN NHAC NHA TUYEN DUNG XEM HO SO
#
# Dieu kien:
# - Chi ung vien so huu don.
# - Don van o TIEP_NHAN.
# - Da du 3 ngay ke tu NgayUngTuyen.
# - Toi da 1 lan / 24 gio / don ung tuyen.
# =========================================================

@don_ung_tuyen_bp.route(
    "/don-ung-tuyen/<int:don_ung_tuyen_id>/nhac-nha-tuyen-dung",
    methods=["POST"]
)
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("UngVien")
def nhac_nha_tuyen_dung(don_ung_tuyen_id):

    connection = None
    cursor = None

    try:
        tai_khoan_id = request.user["TaiKhoanID"]

        connection = get_connection()
        cursor = connection.cursor()

        # 1. Lay don thuoc dung ung vien
        #    va dung nha tuyen dung da dang tin.
        cursor.execute("""
            SELECT TOP 1
                DUT.DonUngTuyenID,
                DUT.TrangThai,
                DUT.NgayUngTuyen,

                UV.HoTen,

                VL.ViecLamID,
                VL.TieuDe,

                NTD.NhaTuyenDungID,
                NTD.TaiKhoanID,

                CASE
                    WHEN SYSDATETIME() >=
                         DATEADD(DAY, 3, DUT.NgayUngTuyen)
                    THEN 1
                    ELSE 0
                END AS DuDieuKienNhac

            FROM DonUngTuyen DUT

            INNER JOIN UngVien UV
                ON DUT.UngVienID = UV.UngVienID

            INNER JOIN ViecLam VL
                ON DUT.ViecLamID = VL.ViecLamID

            INNER JOIN NhaTuyenDung NTD
                ON VL.NguoiDangID = NTD.NhaTuyenDungID

            WHERE
                DUT.DonUngTuyenID = ?
                AND UV.TaiKhoanID = ?
        """, (
            don_ung_tuyen_id,
            tai_khoan_id
        ))

        row = cursor.fetchone()

        if not row:
            return jsonify({
                "success": False,
                "message":
                    "Kh\u00f4ng t\u00ecm th\u1ea5y \u0111\u01a1n \u1ee9ng tuy\u1ec3n ho\u1eb7c "
                    "\u0111\u01a1n kh\u00f4ng thu\u1ed9c t\u00e0i kho\u1ea3n c\u1ee7a b\u1ea1n."
            }), 404

        trang_thai = str(
            row[1] or ""
        ).strip().upper()

        ngay_ung_tuyen = row[2]
        ho_ten_ung_vien = row[3]

        viec_lam_id = row[4]
        tieu_de_viec_lam = row[5]

        nha_tuyen_dung_id = row[6]
        tai_khoan_nha_tuyen_dung_id = row[7]

        du_dieu_kien_nhac = bool(row[8])

        # 2. NTD chua xem ho so.
        if trang_thai != "TIEP_NHAN":
            return jsonify({
                "success": False,
                "message":
                    "H\u1ed3 s\u01a1 \u0111\u00e3 \u0111\u01b0\u1ee3c nh\u00e0 tuy\u1ec3n d\u1ee5ng xem "
                    "ho\u1eb7c \u0111\u00e3 \u0111\u01b0\u1ee3c x\u1eed l\u00fd n\u00ean kh\u00f4ng th\u1ec3 nh\u1eafc."
            }), 409

        # 3. Phai du 3 ngay.
        if not du_dieu_kien_nhac:
            return jsonify({
                "success": False,
                "message":
                    "B\u1ea1n ch\u1ec9 c\u00f3 th\u1ec3 nh\u1eafc nh\u00e0 tuy\u1ec3n d\u1ee5ng "
                    "sau 3 ng\u00e0y k\u1ec3 t\u1eeb khi n\u1ed9p h\u1ed3 s\u01a1."
            }), 409

        lien_ket = (
            "/nha-tuyen-dung/ung-vien-page"
            f"?don_ung_tuyen_id={don_ung_tuyen_id}"
        )

        # 4. Chong spam: 1 lan / 24 gio / don.
        cursor.execute("""
            SELECT TOP 1
                ThongBaoID,
                NgayTao
            FROM ThongBao
            WHERE
                TaiKhoanID = ?
                AND LoaiThongBao = 'NHAC_NHA_TUYEN_DUNG'
                AND LienKet = ?
                AND NgayTao >
                    DATEADD(HOUR, -24, SYSDATETIME())
            ORDER BY NgayTao DESC
        """, (
            tai_khoan_nha_tuyen_dung_id,
            lien_ket
        ))

        nhac_gan_nhat = cursor.fetchone()

        if nhac_gan_nhat:
            return jsonify({
                "success": False,
                "message":
                    "B\u1ea1n \u0111\u00e3 nh\u1eafc nh\u00e0 tuy\u1ec3n d\u1ee5ng trong "
                    "24 gi\u1edd g\u1ea7n \u0111\u00e2y. Vui l\u00f2ng th\u1eed l\u1ea1i sau."
            }), 429

        # 5. Tao thong bao.
        tieu_de = "Nh\u1eafc xem h\u1ed3 s\u01a1 \u1ee9ng tuy\u1ec3n"

        noi_dung = (
            f'C\u00f3 l\u1eddi nh\u1eafc c\u1ee7a \u1ee9ng vi\u00ean "{ho_ten_ung_vien}" '
            f'v\u1ec1 h\u1ed3 s\u01a1 \u1ee9ng tuy\u1ec3n cho b\u00e0i \u0111\u0103ng tuy\u1ec3n d\u1ee5ng '
            f'"{tieu_de_viec_lam}". '
            f'H\u1ed3 s\u01a1 \u0111\u00e3 \u0111\u01b0\u1ee3c g\u1eedi h\u01a1n 3 ng\u00e0y '
            f'v\u00e0 \u0111ang ch\u1edd \u0111\u01b0\u1ee3c xem.'
        )

        cursor.execute("""
            INSERT INTO ThongBao
            (
                TaiKhoanID,
                TieuDe,
                NoiDung,
                LoaiThongBao,
                LienKet,
                DaDoc,
                NgayTao
            )
            OUTPUT INSERTED.ThongBaoID
            VALUES
            (
                ?,
                ?,
                ?,
                'NHAC_NHA_TUYEN_DUNG',
                ?,
                0,
                SYSDATETIME()
            )
        """, (
            tai_khoan_nha_tuyen_dung_id,
            tieu_de,
            noi_dung,
            lien_ket
        ))

        thong_bao_id = cursor.fetchone()[0]

        connection.commit()

        return jsonify({
            "success": True,
            "message":
                "\u0110\u00e3 g\u1eedi l\u1eddi nh\u1eafc t\u1edbi nh\u00e0 tuy\u1ec3n d\u1ee5ng.",
            "data": {
                "ThongBaoID": thong_bao_id,
                "DonUngTuyenID": don_ung_tuyen_id,
                "ViecLamID": viec_lam_id,
                "NhaTuyenDungID": nha_tuyen_dung_id,
                "LienKet": lien_ket
            }
        }), 201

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
            cursor.close()

        if connection:
            connection.close()


@don_ung_tuyen_bp.route(
    "/don-ung-tuyen/<int:don_ung_tuyen_id>/trang-thai",
    methods=["PUT"]
)
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("NhaTuyenDung")
def cap_nhat_trang_thai_don_ung_tuyen(don_ung_tuyen_id):

    connection = None
    cursor = None

    try:
        tai_khoan_id = request.user["TaiKhoanID"]

        data = request.get_json(silent=True) or {}

        trang_thai_moi = str(
            data.get("TrangThaiMoi") or ""
        ).strip().upper()

        ghi_chu = data.get("GhiChu")

        if isinstance(ghi_chu, str):
            ghi_chu = ghi_chu.strip()

            if not ghi_chu:
                ghi_chu = None

        # -------------------------------------------------
        # 1. KIỂM TRA DỮ LIỆU ĐẦU VÀO
        # -------------------------------------------------

        if not trang_thai_moi:
            return jsonify({
                "success": False,
                "message": "Thiếu TrangThaiMoi."
            }), 400

        if ghi_chu and len(ghi_chu) > 500:
            return jsonify({
                "success": False,
                "message":
                    "Ghi chú không được vượt quá 500 ký tự."
            }), 400

        # Chỉ các trạng thái do nhà tuyển dụng điều khiển.
        trang_thai_nha_tuyen_dung = {
            "DUYET_HO_SO",
            "CAN_NHAC",
            "PHU_HOP",
            "CHUA_PHU_HOP"
        }

        if trang_thai_moi not in trang_thai_nha_tuyen_dung:
            return jsonify({
                "success": False,
                "message":
                    "Trạng thái mới không hợp lệ đối với nhà tuyển dụng."
            }), 400

        # -------------------------------------------------
        # 2. KẾT NỐI DATABASE
        # -------------------------------------------------

        connection = get_connection()
        cursor = connection.cursor()

        thong_tin_ntd, loi = _lay_thong_tin_nha_tuyen_dung(
            cursor, tai_khoan_id
        )
        if loi:
            return loi

        # -------------------------------------------------
        # 3. KIỂM TRA QUYỀN XỬ LÝ ĐƠN
        #
        # Tin cá nhân thuộc người đăng; tin công ty vẫn yêu cầu membership
        # cùng công ty và quyền người đăng/quản trị viên hiện tại.
        # -------------------------------------------------

        cursor.execute("""
            SELECT TOP 1
                DUT.DonUngTuyenID,
                DUT.TrangThai,

                DUT.ViecLamID,
                VL.TieuDe,
                VL.CongTyID,

                DUT.UngVienID,
                UV.HoTen,

                NTD.NhaTuyenDungID,
                NTD.HoTen AS HoTenNhaTuyenDung,

                NTDCT.LaQuanTriVien,
                VL.NguoiDangID

            FROM DonUngTuyen DUT

            INNER JOIN ViecLam VL
                ON DUT.ViecLamID = VL.ViecLamID

            INNER JOIN UngVien UV
                ON DUT.UngVienID = UV.UngVienID

            INNER JOIN NhaTuyenDung NTD
                ON NTD.NhaTuyenDungID = ?

            LEFT JOIN NhaTuyenDung_CongTy NTDCT
                ON NTDCT.NhaTuyenDungID = NTD.NhaTuyenDungID

            WHERE
                DUT.DonUngTuyenID = ?
        """, (
            thong_tin_ntd["NhaTuyenDungID"],
            don_ung_tuyen_id
        ))

        row = cursor.fetchone()

        if not row:
            return jsonify({
                "success": False,
                "message":
                    "Không tìm thấy đơn ứng tuyển hoặc "
                    "bạn không có quyền xử lý đơn này."
            }), 404

        if not _co_quyen_quan_ly_viec_lam(thong_tin_ntd, row[10], row[4]):
            return jsonify({
                "success": False,
                "message": "Bạn không có quyền xử lý đơn ứng tuyển này."
            }), 403

        trang_thai_cu = str(
            row[1] or ""
        ).strip().upper()

        viec_lam_id = row[2]
        tieu_de_viec_lam = row[3]
        cong_ty_id = row[4]

        ung_vien_id = row[5]
        ho_ten_ung_vien = row[6]

        nha_tuyen_dung_id = row[7]
        ho_ten_nha_tuyen_dung = row[8]

        # -------------------------------------------------
        # 4. KIỂM TRA LUỒNG CHUYỂN TRẠNG THÁI
        # -------------------------------------------------

        chuyen_trang_thai_hop_le = {

            # TIEP_NHAN chi duoc he thong tu dong
            # chuyen sang DA_XEM khi NTD mo CV.
            "TIEP_NHAN": set(),

            "DA_XEM": {
                "DUYET_HO_SO",
                "CHUA_PHU_HOP"
            },

            "DUYET_HO_SO": {
                "CAN_NHAC",
                "CHUA_PHU_HOP"
            },

            "CAN_NHAC": {
                "PHU_HOP",
                "CHUA_PHU_HOP"
            },

            "PHU_HOP": set(),
            "CHUA_PHU_HOP": set(),
            "RUT_HO_SO": set()
        }

        if trang_thai_cu not in chuyen_trang_thai_hop_le:
            return jsonify({
                "success": False,
                "message":
                    "Trạng thái hiện tại của đơn không hợp lệ."
            }), 409

        if trang_thai_moi == trang_thai_cu:
            return jsonify({
                "success": False,
                "message":
                    "Trạng thái mới trùng với trạng thái hiện tại."
            }), 409

        if (
            trang_thai_moi
            not in chuyen_trang_thai_hop_le[trang_thai_cu]
        ):
            return jsonify({
                "success": False,
                "message":
                    "Không thể chuyển trạng thái từ "
                    f"{trang_thai_cu} sang {trang_thai_moi}."
            }), 409

        # -------------------------------------------------
        # 5. TẠO GHI CHÚ MẶC ĐỊNH NẾU KHÔNG TRUYỀN
        # -------------------------------------------------

        if not ghi_chu:

            ghi_chu_mac_dinh = {
                "DUYET_HO_SO":
                    "Ho so da qua buoc xem ban dau va dang duoc danh gia chuyen mon.",

                "CAN_NHAC":
                    "Ho so dang duoc nha tuyen dung can nhac cho vong tiep theo.",

                "PHU_HOP":
                    "Nha tuyen dung danh gia ho so phu hop voi vi tri.",

                "CHUA_PHU_HOP":
                    "Nha tuyen dung danh gia ho so chua phu hop voi vi tri."
            }

            ghi_chu = ghi_chu_mac_dinh.get(
                trang_thai_moi
            )

        # -------------------------------------------------
        # 6. CẬP NHẬT ĐƠN ỨNG TUYỂN
        # -------------------------------------------------

        cursor.execute("""
            UPDATE DonUngTuyen
            SET
                TrangThai = ?,
                NgayCapNhat = SYSDATETIME()
            WHERE
                DonUngTuyenID = ?
                AND TrangThai = ?
        """, (
            trang_thai_moi,
            don_ung_tuyen_id,
            trang_thai_cu
        ))

        if cursor.rowcount != 1:
            connection.rollback()

            return jsonify({
                "success": False,
                "message":
                    "Trạng thái đơn đã thay đổi. "
                    "Vui lòng tải lại dữ liệu và thử lại."
            }), 409

        # -------------------------------------------------
        # 7. GHI LỊCH SỬ TRẠNG THÁI
        # -------------------------------------------------

        cursor.execute("""
            INSERT INTO LichSuUngTuyen
            (
                DonUngTuyenID,
                TrangThaiCu,
                TrangThaiMoi,
                GhiChu,
                ThoiGian
            )
            VALUES
            (
                ?,
                ?,
                ?,
                ?,
                SYSDATETIME()
            )
        """, (
            don_ung_tuyen_id,
            trang_thai_cu,
            trang_thai_moi,
            ghi_chu
        ))

        # -------------------------------------------------
        # 8. COMMIT CÙNG TRANSACTION
        # -------------------------------------------------

        # -------------------------------------------------
        # 8. TAO THONG BAO CHO UNG VIEN
        # KHI TRANG THAI THAY DOI
        # -------------------------------------------------

        thong_bao_theo_trang_thai = {

            "DUYET_HO_SO": (
                "H\u1ed3 s\u01a1 c\u1ee7a b\u1ea1n \u0111\u00e3 \u0111\u01b0\u1ee3c duy\u1ec7t",
                "H\u1ed3 s\u01a1 \u1ee9ng tuy\u1ec3n c\u1ee7a b\u1ea1n cho v\u1ecb tr\u00ed "
                f"{tieu_de_viec_lam} "
                "\u0111\u00e3 \u0111\u01b0\u1ee3c nh\u00e0 tuy\u1ec3n d\u1ee5ng duy\u1ec7t "
                "v\u00e0 \u0111ang \u0111\u01b0\u1ee3c \u0111\u00e1nh gi\u00e1 \u1edf b\u01b0\u1edbc ti\u1ebfp theo."
            ),

            "CAN_NHAC": (
                "H\u1ed3 s\u01a1 c\u1ee7a b\u1ea1n \u0111ang \u0111\u01b0\u1ee3c c\u00e2n nh\u1eafc",
                "H\u1ed3 s\u01a1 \u1ee9ng tuy\u1ec3n c\u1ee7a b\u1ea1n cho v\u1ecb tr\u00ed "
                f"{tieu_de_viec_lam} "
                "\u0111ang \u0111\u01b0\u1ee3c nh\u00e0 tuy\u1ec3n d\u1ee5ng c\u00e2n nh\u1eafc "
                "cho b\u01b0\u1edbc ti\u1ebfp theo."
            ),

            "PHU_HOP": (
                "H\u1ed3 s\u01a1 c\u1ee7a b\u1ea1n \u0111\u01b0\u1ee3c \u0111\u00e1nh gi\u00e1 ph\u00f9 h\u1ee3p",
                "Nh\u00e0 tuy\u1ec3n d\u1ee5ng \u0111\u00e1nh gi\u00e1 h\u1ed3 s\u01a1 c\u1ee7a b\u1ea1n "
                "ph\u00f9 h\u1ee3p v\u1edbi v\u1ecb tr\u00ed "
                f"{tieu_de_viec_lam}."
            ),

            "CHUA_PHU_HOP": (
                "H\u1ed3 s\u01a1 c\u1ee7a b\u1ea1n ch\u01b0a ph\u00f9 h\u1ee3p",
                "H\u1ed3 s\u01a1 \u1ee9ng tuy\u1ec3n c\u1ee7a b\u1ea1n cho v\u1ecb tr\u00ed "
                f"{tieu_de_viec_lam} "
                "hi\u1ec7n ch\u01b0a ph\u00f9 h\u1ee3p v\u1edbi y\u00eau c\u1ea7u tuy\u1ec3n d\u1ee5ng."
            )
        }

        thong_bao = thong_bao_theo_trang_thai.get(
            trang_thai_moi
        )

        if thong_bao:

            tieu_de_thong_bao = thong_bao[0]
            noi_dung_thong_bao = thong_bao[1]

            cursor.execute("""
                INSERT INTO ThongBao
                (
                    TaiKhoanID,
                    TieuDe,
                    NoiDung,
                    LoaiThongBao,
                    LienKet,
                    DaDoc,
                    NgayTao
                )
                SELECT
                    UV.TaiKhoanID,
                    ?,
                    ?,
                    'TRANG_THAI_UNG_TUYEN',
                    ?,
                    0,
                    SYSDATETIME()
                FROM DonUngTuyen DUT
                INNER JOIN UngVien UV
                    ON DUT.UngVienID = UV.UngVienID
                WHERE DUT.DonUngTuyenID = ?
            """, (
                tieu_de_thong_bao,
                noi_dung_thong_bao,
                "/ung-tuyen-page",
                don_ung_tuyen_id
            ))

        connection.commit()

        return jsonify({
            "success": True,
            "message":
                "Cập nhật trạng thái đơn ứng tuyển thành công.",
            "data": {
                "DonUngTuyenID": don_ung_tuyen_id,

                "ViecLamID": viec_lam_id,
                "TieuDe": tieu_de_viec_lam,
                "CongTyID": cong_ty_id,

                "UngVienID": ung_vien_id,
                "HoTenUngVien": ho_ten_ung_vien,

                "NhaTuyenDungID": nha_tuyen_dung_id,
                "HoTenNhaTuyenDung":
                    ho_ten_nha_tuyen_dung,

                "TrangThaiCu": trang_thai_cu,
                "TrangThaiMoi": trang_thai_moi,
                "GhiChu": ghi_chu
            }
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
            cursor.close()

        if connection:
            connection.close()
