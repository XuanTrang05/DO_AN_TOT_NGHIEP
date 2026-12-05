import os
import re
import stat
from datetime import date
from pathlib import Path, PureWindowsPath
from app.storage import files_root as private_files_root
from uuid import uuid4

from pyodbc import Error, IntegrityError
from flask import Blueprint, current_app, jsonify, request, render_template, send_file
from werkzeug.exceptions import BadRequest, RequestEntityTooLarge
from app.auth_middleware import yeu_cau_dang_nhap, yeu_cau_vai_tro
from app.database import get_connection
from app.utils.datetime_utils import serialize_datetime, to_utc_iso
from app.services.notification_service import create_notification

cong_ty_bp = Blueprint("cong_ty", __name__)


@cong_ty_bp.route("/nha-tuyen-dung/cong-ty-page", methods=["GET"])
def trang_thong_tin_cong_ty_nha_tuyen_dung():
    return render_template("nha_tuyen_dung/cong_ty.html")


@cong_ty_bp.route("/nha-tuyen-dung/thanh-vien-page", methods=["GET"])
def trang_thanh_vien_cong_ty_nha_tuyen_dung():
    return render_template("nha_tuyen_dung/thanh_vien.html")


@cong_ty_bp.route("/nha-tuyen-dung/yeu-cau-tham-gia-page", methods=["GET"])
def trang_yeu_cau_tham_gia_cong_ty_nha_tuyen_dung():
    return render_template("nha_tuyen_dung/yeu_cau_tham_gia.html")


@cong_ty_bp.route("/nha-tuyen-dung/onboarding-page", methods=["GET"])
def trang_onboarding_nha_tuyen_dung():
    return render_template("nha_tuyen_dung/onboarding.html")


@cong_ty_bp.route("/nha-tuyen-dung/cong-ty-hien-tai", methods=["GET"])
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("NhaTuyenDung")
def cong_ty_hien_tai_cua_nha_tuyen_dung():
    connection = cursor = None
    try:
        tai_khoan_id = request.user.get("TaiKhoanID")
        if type(tai_khoan_id) is not int or tai_khoan_id <= 0:
            return jsonify({
                "success": False,
                "message": "Thông tin tài khoản trong Access Token không hợp lệ."
            }), 401

        connection = get_connection()
        cursor = connection.cursor()
        cursor.execute("""
            SELECT NhaTuyenDungID
            FROM NhaTuyenDung
            WHERE TaiKhoanID = ?
        """, (tai_khoan_id,))
        nha_tuyen_dung_rows = cursor.fetchmany(2)
        if not nha_tuyen_dung_rows:
            return jsonify({
                "success": False,
                "message": "Không tìm thấy hồ sơ Nhà tuyển dụng của tài khoản này."
            }), 404
        if len(nha_tuyen_dung_rows) > 1:
            return jsonify({
                "success": False,
                "message": "Dữ liệu bất thường: tài khoản có nhiều hồ sơ Nhà tuyển dụng."
            }), 409

        nha_tuyen_dung_id = nha_tuyen_dung_rows[0][0]
        if type(nha_tuyen_dung_id) is not int or nha_tuyen_dung_id <= 0:
            return jsonify({
                "success": False,
                "message": "Dữ liệu hồ sơ Nhà tuyển dụng không hợp lệ."
            }), 409

        # LEFT JOIN giữ lại membership lỗi để báo 409; không bỏ qua liên kết mồ côi.
        # Phạm vi chỉ lấy từ tài khoản JWT, không đọc company ID do client gửi.
        cursor.execute("""
            SELECT NTDCT.CongTyID AS CongTyLienKetID, NTDCT.LaQuanTriVien,
                   CT.CongTyID, CT.TenCongTy, CT.MaSoThue, CT.Logo,
                   CT.MoTa, CT.DiaChi, CT.Website, CT.Email, CT.SoDienThoai,
                   CT.LinhVuc, CT.QuyMo, CT.NamThanhLap, CT.TrangThaiXacMinh,
                   CT.NgayTao, CT.NgayCapNhat
            FROM NhaTuyenDung_CongTy NTDCT
            LEFT JOIN CongTy CT ON CT.CongTyID = NTDCT.CongTyID
            WHERE NTDCT.NhaTuyenDungID = ?
        """, (nha_tuyen_dung_id,))
        columns = [column[0] for column in cursor.description]
        membership_rows = cursor.fetchmany(2)
        if not membership_rows:
            return jsonify({
                "success": False,
                "message": "Nhà tuyển dụng chưa thuộc công ty."
            }), 403
        if len(membership_rows) > 1:
            return jsonify({
                "success": False,
                "message": "Dữ liệu bất thường: Nhà tuyển dụng có nhiều liên kết công ty."
            }), 409

        data = dict(zip(columns, membership_rows[0]))
        cong_ty_lien_ket_id = data.pop("CongTyLienKetID")
        if (
            type(cong_ty_lien_ket_id) is not int or cong_ty_lien_ket_id <= 0
            or data["CongTyID"] != cong_ty_lien_ket_id
        ):
            return jsonify({
                "success": False,
                "message": "Dữ liệu bất thường: liên kết công ty không hợp lệ."
            }), 409
        la_quan_tri_vien = data["LaQuanTriVien"]
        if type(la_quan_tri_vien) not in (bool, int) or la_quan_tri_vien not in (0, 1):
            return jsonify({
                "success": False,
                "message": "Dữ liệu bất thường: quyền thành viên công ty không hợp lệ."
            }), 409

        data["NhaTuyenDungID"] = nha_tuyen_dung_id
        data["LaQuanTriVien"] = bool(la_quan_tri_vien)
        for key, value in data.items():
            if hasattr(value, "isoformat"):
                data[key] = serialize_datetime(value)
        return jsonify({"success": True, "data": data}), 200
    except Exception:
        return jsonify({
            "success": False,
            "message": "Không thể lấy thông tin công ty. Vui lòng thử lại."
        }), 500
    finally:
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


@cong_ty_bp.route("/cong-ty", methods=["GET"])
def danh_sach_cong_ty():
    connection = None

    try:
        connection = get_connection()
        cursor = connection.cursor()

        cursor.execute("""
            SELECT
                CongTyID,
                TenCongTy,
                MaSoThue,
                Logo,
                MoTa,
                DiaChi,
                DiaDiemID,
                Website,
                Email,
                SoDienThoai,
                LinhVuc,
                QuyMo,
                NamThanhLap,
                TrangThaiXacMinh,
                NgayTao,
                NgayCapNhat
            FROM CongTy
            ORDER BY CongTyID
        """)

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

        cursor.close()
        connection.close()

        return jsonify({
            "success": True,
            "total": len(data),
            "data": data
        })

    except Exception as e:

        if connection:
            connection.close()

        return jsonify({
            "success": False,
            "message": str(e)
        }), 500


@cong_ty_bp.route("/cong-ty/tim-kiem", methods=["GET"])
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("NhaTuyenDung")
def tim_kiem_cong_ty_theo_ma_so_thue():
    connection = None
    cursor = None

    try:
        tai_khoan_id = request.user.get("TaiKhoanID")
        if type(tai_khoan_id) is not int or tai_khoan_id <= 0:
            return jsonify({
                "success": False,
                "message": "Thông tin tài khoản trong Access Token không hợp lệ."
            }), 401

        ma_so_thue = request.args.get("ma_so_thue", "").strip()
        if not ma_so_thue:
            return jsonify({
                "success": False,
                "message": "Mã số thuế không được để trống."
            }), 400

        connection = get_connection()
        cursor = connection.cursor()
        cursor.execute("""
            SELECT
                CongTyID,
                TenCongTy,
                MaSoThue,
                TrangThaiXacMinh,
                DiaChi,
                Website
            FROM CongTy
            WHERE MaSoThue = ?
        """, (ma_so_thue,))
        rows = cursor.fetchmany(2)

        if len(rows) > 1:
            return jsonify({
                "success": False,
                "message": "Dữ liệu bất thường: có nhiều công ty cùng mã số thuế."
            }), 409

        if not rows:
            return jsonify({
                "success": True,
                "found": False,
                "data": None
            }), 200

        cong_ty = rows[0]
        return jsonify({
            "success": True,
            "found": True,
            "data": {
                "CongTyID": cong_ty.CongTyID,
                "TenCongTy": cong_ty.TenCongTy,
                "MaSoThue": cong_ty.MaSoThue,
                "TrangThaiXacMinh": cong_ty.TrangThaiXacMinh,
                "DiaChi": cong_ty.DiaChi,
                "Website": cong_ty.Website
            }
        }), 200

    except Exception:
        return jsonify({
            "success": False,
            "message": "Không thể tìm kiếm công ty. Vui lòng thử lại."
        }), 500

    finally:
        if cursor:
            cursor.close()
        if connection:
            connection.close()


@cong_ty_bp.route("/cong-ty/<int:cong_ty_id>/yeu-cau-tham-gia", methods=["POST"])
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("NhaTuyenDung")
def gui_yeu_cau_tham_gia_cong_ty(cong_ty_id):
    connection = None
    cursor = None

    try:
        tai_khoan_id = request.user.get("TaiKhoanID")
        if type(tai_khoan_id) is not int or tai_khoan_id <= 0:
            return jsonify({
                "success": False,
                "message": "Thông tin tài khoản trong Access Token không hợp lệ."
            }), 401

        # Không có body là hợp lệ; body được gửi phải là JSON object.
        data = request.get_json(silent=True) if request.get_data() else {}
        if not isinstance(data, dict):
            return jsonify({
                "success": False,
                "message": "Dữ liệu gửi yêu cầu phải là một đối tượng JSON hợp lệ."
            }), 400

        loi_nhan = data.get("LoiNhan")
        if loi_nhan is not None and not isinstance(loi_nhan, str):
            return jsonify({
                "success": False,
                "message": "Lời nhắn phải là chuỗi ký tự hoặc null."
            }), 400

        if loi_nhan is not None:
            loi_nhan = loi_nhan.strip() or None
        try:
            do_dai_loi_nhan = len((loi_nhan or "").encode("utf-16-le")) // 2
        except UnicodeEncodeError:
            return jsonify({
                "success": False,
                "message": "Lời nhắn chứa ký tự không hợp lệ."
            }), 400

        if do_dai_loi_nhan > 500:
            return jsonify({
                "success": False,
                "message": "Lời nhắn không được vượt quá 500 đơn vị UTF-16."
            }), 400

        connection = get_connection()
        connection.autocommit = False
        cursor = connection.cursor()

        # Giữ khóa đến cuối transaction để các kiểm tra không bị thay đổi giữa chừng.
        cursor.execute("""
            SELECT NhaTuyenDungID, HoTen
            FROM NhaTuyenDung WITH (UPDLOCK, HOLDLOCK)
            WHERE TaiKhoanID = ?
        """, (tai_khoan_id,))
        nha_tuyen_dung_rows = cursor.fetchmany(2)

        if not nha_tuyen_dung_rows:
            connection.rollback()
            return jsonify({
                "success": False,
                "message": "Không tìm thấy hồ sơ Nhà tuyển dụng của tài khoản này"
            }), 404

        if len(nha_tuyen_dung_rows) > 1:
            connection.rollback()
            return jsonify({
                "success": False,
                "message": "Dữ liệu bất thường: tài khoản có nhiều hồ sơ Nhà tuyển dụng"
            }), 409

        nha_tuyen_dung_id = nha_tuyen_dung_rows[0].NhaTuyenDungID
        if nha_tuyen_dung_id is None:
            connection.rollback()
            return jsonify({
                "success": False,
                "message": "Dữ liệu hồ sơ Nhà tuyển dụng không hợp lệ"
            }), 409

        # Không JOIN công ty: mọi membership, kể cả liên kết lỗi, đều phải chặn.
        cursor.execute("""
            SELECT CongTyID
            FROM NhaTuyenDung_CongTy WITH (UPDLOCK, HOLDLOCK)
            WHERE NhaTuyenDungID = ?
        """, (nha_tuyen_dung_id,))
        if cursor.fetchmany(2):
            connection.rollback()
            return jsonify({
                "success": False,
                "message": "Nhà tuyển dụng đã thuộc công ty, không thể gửi yêu cầu tham gia mới."
            }), 409

        cursor.execute("""
            SELECT CongTyID, TrangThaiXacMinh, TenCongTy
            FROM CongTy WITH (HOLDLOCK)
            WHERE CongTyID = ?
        """, (cong_ty_id,))
        cong_ty_rows = cursor.fetchmany(2)

        if not cong_ty_rows:
            connection.rollback()
            return jsonify({
                "success": False,
                "message": "Không tìm thấy công ty."
            }), 404

        if len(cong_ty_rows) > 1:
            connection.rollback()
            return jsonify({
                "success": False,
                "message": "Dữ liệu công ty không hợp lệ."
            }), 409

        if cong_ty_rows[0].TrangThaiXacMinh != "DA_XAC_MINH":
            connection.rollback()
            return jsonify({
                "success": False,
                "message": "Chỉ được gửi yêu cầu tham gia công ty đã xác minh."
            }), 409

        cursor.execute("""
            SELECT YeuCauThamGiaID
            FROM YeuCauThamGiaCongTy WITH (UPDLOCK, HOLDLOCK)
            WHERE NhaTuyenDungID = ? AND TrangThai = 'CHO_DUYET'
        """, (nha_tuyen_dung_id,))
        tham_gia_rows = cursor.fetchmany(2)

        if len(tham_gia_rows) > 1:
            connection.rollback()
            return jsonify({
                "success": False,
                "message": "Dữ liệu bất thường: Nhà tuyển dụng có nhiều yêu cầu tham gia đang chờ duyệt"
            }), 409

        if tham_gia_rows:
            connection.rollback()
            return jsonify({
                "success": False,
                "message": "Nhà tuyển dụng đã có yêu cầu tham gia công ty đang chờ duyệt."
            }), 409

        cursor.execute("""
            SELECT YeuCauXacMinhID
            FROM YeuCauXacMinhDoanhNghiep WITH (UPDLOCK, HOLDLOCK)
            WHERE NhaTuyenDungID = ? AND TrangThai = 'CHO_DUYET'
        """, (nha_tuyen_dung_id,))
        if cursor.fetchmany(2):
            connection.rollback()
            return jsonify({
                "success": False,
                "message": "Nhà tuyển dụng đang chờ xác minh doanh nghiệp, không thể đồng thời gửi yêu cầu tham gia công ty."
            }), 409

        cursor.execute("""
            INSERT INTO YeuCauThamGiaCongTy (NhaTuyenDungID, CongTyID, LoiNhan)
            OUTPUT INSERTED.YeuCauThamGiaID
            VALUES (?, ?, ?)
        """, (nha_tuyen_dung_id, cong_ty_id, loi_nhan))
        yeu_cau_tham_gia_id = int(cursor.fetchone()[0])

        # Chỉ các quản trị viên hiện tại của đúng công ty nhận yêu cầu mới.
        # DISTINCT tránh gửi hai lần cho cùng tài khoản khi liên kết bị trùng.
        cursor.execute("""
            SELECT DISTINCT NTD.TaiKhoanID
            FROM NhaTuyenDung_CongTy NTDCT WITH (HOLDLOCK)
            JOIN NhaTuyenDung NTD WITH (HOLDLOCK)
                ON NTD.NhaTuyenDungID = NTDCT.NhaTuyenDungID
            WHERE NTDCT.CongTyID = ? AND NTDCT.LaQuanTriVien = 1
        """, (cong_ty_id,))
        admin_tai_khoan_rows = cursor.fetchall()
        for admin_tai_khoan in admin_tai_khoan_rows:
            create_notification(
                cursor,
                admin_tai_khoan.TaiKhoanID,
                "Có yêu cầu tham gia công ty mới",
                f"{nha_tuyen_dung_rows[0].HoTen} đã gửi yêu cầu tham gia "
                f"{cong_ty_rows[0].TenCongTy}.",
                "YEU_CAU_THAM_GIA_MOI",
                "/nha-tuyen-dung/yeu-cau-tham-gia-page"
            )

        connection.commit()

        return jsonify({
            "success": True,
            "message": "Đã gửi yêu cầu tham gia công ty.",
            "data": {
                "YeuCauThamGiaID": yeu_cau_tham_gia_id,
                "NhaTuyenDungID": nha_tuyen_dung_id,
                "CongTyID": cong_ty_id,
                "TrangThai": "CHO_DUYET"
            }
        }), 201

    except Exception as exc:
        if connection:
            try:
                connection.rollback()
            except Exception:
                pass

        # SQLSTATE 23000 còn gồm lỗi FK/CHECK; chỉ nhận diện native code unique.
        if isinstance(exc, IntegrityError) and any(
            re.search(r"\b(?:2601|2627)\b", str(arg)) for arg in exc.args
        ):
            return jsonify({
                "success": False,
                "message": "Nhà tuyển dụng đã có yêu cầu tham gia công ty đang chờ duyệt."
            }), 409

        return jsonify({
            "success": False,
            "message": "Không thể gửi yêu cầu tham gia công ty. Vui lòng thử lại."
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


@cong_ty_bp.route("/cong-ty/yeu-cau-tham-gia", methods=["GET"])
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("NhaTuyenDung")
def danh_sach_yeu_cau_tham_gia_cong_ty():
    connection = None
    cursor = None

    try:
        tai_khoan_id = request.user.get("TaiKhoanID")
        if type(tai_khoan_id) is not int or tai_khoan_id <= 0:
            return jsonify({
                "success": False,
                "message": "Thông tin tài khoản trong Access Token không hợp lệ."
            }), 401

        connection = get_connection()
        cursor = connection.cursor()

        cursor.execute("""
            SELECT NhaTuyenDungID
            FROM NhaTuyenDung
            WHERE TaiKhoanID = ?
        """, (tai_khoan_id,))
        nha_tuyen_dung_rows = cursor.fetchmany(2)

        if not nha_tuyen_dung_rows:
            return jsonify({
                "success": False,
                "message": "Không tìm thấy hồ sơ Nhà tuyển dụng của tài khoản này"
            }), 404

        if len(nha_tuyen_dung_rows) > 1:
            return jsonify({
                "success": False,
                "message": "Dữ liệu bất thường: tài khoản có nhiều hồ sơ Nhà tuyển dụng"
            }), 409

        nha_tuyen_dung_id = nha_tuyen_dung_rows[0].NhaTuyenDungID
        if nha_tuyen_dung_id is None:
            return jsonify({
                "success": False,
                "message": "Dữ liệu hồ sơ Nhà tuyển dụng không hợp lệ"
            }), 409

        # Đếm mọi membership trước khi kiểm tra quyền; LEFT JOIN không che liên kết lỗi.
        cursor.execute("""
            SELECT
                NTDCT.CongTyID,
                NTDCT.LaQuanTriVien,
                CT.CongTyID AS CongTyTonTaiID,
                CT.TenCongTy
            FROM NhaTuyenDung_CongTy NTDCT
            LEFT JOIN CongTy CT ON NTDCT.CongTyID = CT.CongTyID
            WHERE NTDCT.NhaTuyenDungID = ?
        """, (nha_tuyen_dung_id,))
        membership_rows = cursor.fetchmany(2)

        if not membership_rows:
            return jsonify({
                "success": False,
                "message": "Nhà tuyển dụng chưa thuộc công ty."
            }), 403

        if len(membership_rows) > 1:
            return jsonify({
                "success": False,
                "message": "Dữ liệu bất thường: Nhà tuyển dụng có nhiều liên kết công ty"
            }), 409

        membership = membership_rows[0]
        if membership.LaQuanTriVien != 1:
            return jsonify({
                "success": False,
                "message": "Chỉ quản trị viên công ty được xem yêu cầu tham gia."
            }), 403

        if membership.CongTyTonTaiID is None:
            return jsonify({
                "success": False,
                "message": "Dữ liệu bất thường: liên kết công ty không hợp lệ"
            }), 409

        # Phạm vi luôn lấy từ membership, không đọc CongTyID từ query hoặc body.
        cong_ty_id = membership.CongTyID
        cursor.execute("""
            SELECT
                YC.YeuCauThamGiaID,
                YC.NhaTuyenDungID,
                NTD.HoTen,
                TK.Email,
                NTD.SoDienThoai,
                NTD.ChucVu,
                YC.LoiNhan,
                YC.NgayGui,
                NTD.NhaTuyenDungID AS HoSoTonTaiID,
                TK.TaiKhoanID AS TaiKhoanTonTaiID
            FROM YeuCauThamGiaCongTy YC
            LEFT JOIN NhaTuyenDung NTD ON YC.NhaTuyenDungID = NTD.NhaTuyenDungID
            LEFT JOIN TaiKhoan TK ON NTD.TaiKhoanID = TK.TaiKhoanID
            WHERE YC.CongTyID = ? AND YC.TrangThai = 'CHO_DUYET'
            ORDER BY YC.NgayGui ASC, YC.YeuCauThamGiaID ASC
        """, (cong_ty_id,))
        rows = cursor.fetchall()

        data = []
        for row in rows:
            if row.HoSoTonTaiID is None or row.TaiKhoanTonTaiID is None:
                return jsonify({
                    "success": False,
                    "message": "Dữ liệu bất thường: yêu cầu tham gia có hồ sơ Nhà tuyển dụng hoặc tài khoản không tồn tại."
                }), 409

            data.append({
                "YeuCauThamGiaID": row.YeuCauThamGiaID,
                "NhaTuyenDungID": row.NhaTuyenDungID,
                "HoTen": row.HoTen,
                "Email": row.Email,
                "SoDienThoai": row.SoDienThoai,
                "ChucVu": row.ChucVu,
                "LoiNhan": row.LoiNhan,
                "NgayGui": to_utc_iso(row.NgayGui)
            })

        return jsonify({
            "success": True,
            "CongTyID": cong_ty_id,
            "TenCongTy": membership.TenCongTy,
            "total": len(data),
            "data": data
        }), 200

    except Exception:
        return jsonify({
            "success": False,
            "message": "Không thể lấy danh sách yêu cầu tham gia công ty. Vui lòng thử lại."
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


def _xu_ly_yeu_cau_tham_gia_cong_ty(yeu_cau_id, duyet):
    connection = None
    cursor = None
    da_commit = False

    try:
        tai_khoan_id = request.user.get("TaiKhoanID")
        if type(tai_khoan_id) is not int or tai_khoan_id <= 0:
            return jsonify({
                "success": False,
                "message": "Thông tin tài khoản trong Access Token không hợp lệ."
            }), 401

        ly_do_tu_choi = None
        if not duyet:
            data = request.get_json(silent=True) if request.get_data() else {}
            if not isinstance(data, dict):
                return jsonify({
                    "success": False,
                    "message": "Dữ liệu từ chối phải là một đối tượng JSON hợp lệ."
                }), 400

            ly_do_tu_choi = data.get("LyDoTuChoi")
            if ly_do_tu_choi is not None and not isinstance(ly_do_tu_choi, str):
                return jsonify({
                    "success": False,
                    "message": "Lý do từ chối phải là chuỗi ký tự hoặc null."
                }), 400

            if ly_do_tu_choi is not None:
                ly_do_tu_choi = ly_do_tu_choi.strip() or None
            try:
                do_dai_ly_do = len((ly_do_tu_choi or "").encode("utf-16-le")) // 2
            except UnicodeEncodeError:
                return jsonify({
                    "success": False,
                    "message": "Lý do từ chối chứa ký tự không hợp lệ."
                }), 400

            if do_dai_ly_do > 1000:
                return jsonify({
                    "success": False,
                    "message": "Lý do từ chối không được vượt quá 1000 đơn vị UTF-16."
                }), 400

        connection = get_connection()
        connection.autocommit = False
        cursor = connection.cursor()

        # Giữ hồ sơ và quyền của người xử lý đến cuối transaction.
        cursor.execute("""
            SELECT NhaTuyenDungID
            FROM NhaTuyenDung WITH (HOLDLOCK)
            WHERE TaiKhoanID = ?
        """, (tai_khoan_id,))
        nguoi_xu_ly_rows = cursor.fetchmany(2)

        if not nguoi_xu_ly_rows:
            return jsonify({
                "success": False,
                "message": "Không tìm thấy hồ sơ Nhà tuyển dụng của tài khoản này"
            }), 404

        if len(nguoi_xu_ly_rows) > 1:
            return jsonify({
                "success": False,
                "message": "Dữ liệu bất thường: tài khoản có nhiều hồ sơ Nhà tuyển dụng"
            }), 409

        nguoi_xu_ly_id = nguoi_xu_ly_rows[0].NhaTuyenDungID
        if nguoi_xu_ly_id is None:
            return jsonify({
                "success": False,
                "message": "Dữ liệu hồ sơ Nhà tuyển dụng không hợp lệ"
            }), 409

        cursor.execute("""
            SELECT
                NTDCT.CongTyID,
                NTDCT.LaQuanTriVien,
                CT.CongTyID AS CongTyTonTaiID,
                CT.TrangThaiXacMinh
            FROM NhaTuyenDung_CongTy NTDCT WITH (HOLDLOCK)
            LEFT JOIN CongTy CT WITH (HOLDLOCK) ON NTDCT.CongTyID = CT.CongTyID
            WHERE NTDCT.NhaTuyenDungID = ?
        """, (nguoi_xu_ly_id,))
        membership_rows = cursor.fetchmany(2)

        if not membership_rows:
            return jsonify({
                "success": False,
                "message": "Nhà tuyển dụng chưa thuộc công ty."
            }), 403

        if len(membership_rows) > 1:
            return jsonify({
                "success": False,
                "message": "Dữ liệu bất thường: Nhà tuyển dụng có nhiều liên kết công ty"
            }), 409

        membership = membership_rows[0]
        if membership.LaQuanTriVien != 1:
            return jsonify({
                "success": False,
                "message": "Chỉ quản trị viên công ty được xử lý yêu cầu tham gia."
            }), 403

        if membership.CongTyTonTaiID is None:
            return jsonify({
                "success": False,
                "message": "Dữ liệu bất thường: liên kết công ty không hợp lệ"
            }), 409

        cong_ty_id = membership.CongTyID
        # Cùng một 404 cho ID không tồn tại và yêu cầu thuộc công ty khác.
        cursor.execute("""
            SELECT YeuCauThamGiaID, NhaTuyenDungID, CongTyID, TrangThai
            FROM YeuCauThamGiaCongTy
            WHERE YeuCauThamGiaID = ? AND CongTyID = ?
        """, (yeu_cau_id, cong_ty_id))
        yeu_cau_rows = cursor.fetchmany(2)

        if not yeu_cau_rows:
            return jsonify({
                "success": False,
                "message": "Không tìm thấy yêu cầu tham gia công ty."
            }), 404

        if len(yeu_cau_rows) > 1:
            return jsonify({
                "success": False,
                "message": "Dữ liệu yêu cầu tham gia không hợp lệ."
            }), 409

        yeu_cau_ban_dau = yeu_cau_rows[0]
        if yeu_cau_ban_dau.TrangThai != "CHO_DUYET":
            return jsonify({
                "success": False,
                "message": "Yêu cầu tham gia đã được xử lý hoặc không còn chờ duyệt."
            }), 409

        nha_tuyen_dung_id = yeu_cau_ban_dau.NhaTuyenDungID
        if duyet:
            if membership.TrangThaiXacMinh != "DA_XAC_MINH":
                return jsonify({
                    "success": False,
                    "message": "Chỉ được duyệt yêu cầu tham gia công ty đã xác minh."
                }), 409

            # Cùng thứ tự với API gửi yêu cầu: hồ sơ -> membership -> yêu cầu.
            # Chưa giữ khóa UPDATE trên yêu cầu khi chờ khóa hồ sơ người xin tham gia.
            cursor.execute("""
                SELECT NhaTuyenDungID
                FROM NhaTuyenDung WITH (UPDLOCK, HOLDLOCK)
                WHERE NhaTuyenDungID = ?
            """, (nha_tuyen_dung_id,))
            nguoi_tham_gia_rows = cursor.fetchmany(2)
            if len(nguoi_tham_gia_rows) != 1:
                return jsonify({
                    "success": False,
                    "message": "Hồ sơ Nhà tuyển dụng xin tham gia không tồn tại hoặc không hợp lệ."
                }), 409

            cursor.execute("""
                SELECT CongTyID
                FROM NhaTuyenDung_CongTy WITH (UPDLOCK, HOLDLOCK)
                WHERE NhaTuyenDungID = ?
            """, (nha_tuyen_dung_id,))
            if cursor.fetchmany(2):
                return jsonify({
                    "success": False,
                    "message": "Nhà tuyển dụng xin tham gia đã thuộc một công ty."
                }), 409

        # Khóa yêu cầu rồi kiểm tra lại sau các lần đọc phía trên.
        cursor.execute("""
            SELECT YeuCauThamGiaID, NhaTuyenDungID, CongTyID, TrangThai
            FROM YeuCauThamGiaCongTy WITH (UPDLOCK, HOLDLOCK)
            WHERE YeuCauThamGiaID = ? AND CongTyID = ?
        """, (yeu_cau_id, cong_ty_id))
        yeu_cau_rows = cursor.fetchmany(2)

        if not yeu_cau_rows:
            return jsonify({
                "success": False,
                "message": "Không tìm thấy yêu cầu tham gia công ty."
            }), 404

        if len(yeu_cau_rows) > 1:
            return jsonify({
                "success": False,
                "message": "Dữ liệu yêu cầu tham gia không hợp lệ."
            }), 409

        yeu_cau = yeu_cau_rows[0]
        if yeu_cau.TrangThai != "CHO_DUYET":
            return jsonify({
                "success": False,
                "message": "Yêu cầu tham gia đã được xử lý hoặc không còn chờ duyệt."
            }), 409

        if yeu_cau.NhaTuyenDungID != nha_tuyen_dung_id:
            return jsonify({
                "success": False,
                "message": "Yêu cầu tham gia đã thay đổi, vui lòng tải lại."
            }), 409

        if duyet:
            cursor.execute("""
                INSERT INTO NhaTuyenDung_CongTy (NhaTuyenDungID, CongTyID, LaQuanTriVien)
                VALUES (?, ?, 0)
            """, (nha_tuyen_dung_id, cong_ty_id))

            cursor.execute("""
                UPDATE YeuCauThamGiaCongTy
                SET TrangThai = 'DA_DUYET',
                    NguoiXuLyID = ?,
                    NgayXuLy = SYSUTCDATETIME(),
                    LyDoTuChoi = NULL
                OUTPUT INSERTED.YeuCauThamGiaID
                WHERE YeuCauThamGiaID = ? AND CongTyID = ?
                    AND NhaTuyenDungID = ? AND TrangThai = 'CHO_DUYET'
            """, (nguoi_xu_ly_id, yeu_cau_id, cong_ty_id, nha_tuyen_dung_id))
        else:
            cursor.execute("""
                UPDATE YeuCauThamGiaCongTy
                SET TrangThai = 'TU_CHOI',
                    NguoiXuLyID = ?,
                    NgayXuLy = SYSUTCDATETIME(),
                    LyDoTuChoi = ?
                OUTPUT INSERTED.YeuCauThamGiaID
                WHERE YeuCauThamGiaID = ? AND CongTyID = ?
                    AND NhaTuyenDungID = ? AND TrangThai = 'CHO_DUYET'
            """, (nguoi_xu_ly_id, ly_do_tu_choi, yeu_cau_id, cong_ty_id, nha_tuyen_dung_id))

        if len(cursor.fetchmany(2)) != 1:
            return jsonify({
                "success": False,
                "message": "Yêu cầu tham gia đã thay đổi hoặc đã được xử lý."
            }), 409

        # Kết quả thuộc tài khoản gửi yêu cầu, không thuộc admin xử lý.
        cursor.execute("""
            SELECT NTD.TaiKhoanID, CT.TenCongTy
            FROM NhaTuyenDung NTD WITH (HOLDLOCK)
            CROSS JOIN CongTy CT WITH (HOLDLOCK)
            WHERE NTD.NhaTuyenDungID = ? AND CT.CongTyID = ?
        """, (nha_tuyen_dung_id, cong_ty_id))
        nguoi_nhan_rows = cursor.fetchmany(2)
        if len(nguoi_nhan_rows) != 1:
            return jsonify({
                "success": False,
                "message": "Dữ liệu người gửi yêu cầu tham gia không hợp lệ."
            }), 409

        nguoi_nhan = nguoi_nhan_rows[0]
        create_notification(
            cursor,
            nguoi_nhan.TaiKhoanID,
            (
                "Yêu cầu tham gia công ty đã được duyệt"
                if duyet else "Yêu cầu tham gia công ty bị từ chối"
            ),
            f"Yêu cầu tham gia {nguoi_nhan.TenCongTy} của bạn "
            + ("đã được duyệt." if duyet else "đã bị từ chối."),
            "YEU_CAU_THAM_GIA_DA_DUYET" if duyet else "YEU_CAU_THAM_GIA_TU_CHOI",
            "/nha-tuyen-dung/dashboard" if duyet else "/nha-tuyen-dung/onboarding-page"
        )

        data = {
            "YeuCauThamGiaID": yeu_cau_id,
            "NhaTuyenDungID": nha_tuyen_dung_id,
            "CongTyID": cong_ty_id,
            "TrangThai": "DA_DUYET" if duyet else "TU_CHOI"
        }
        if duyet:
            data["LaQuanTriVien"] = False

        response = jsonify({
            "success": True,
            "message": (
                "Đã duyệt yêu cầu tham gia công ty."
                if duyet else "Đã từ chối yêu cầu tham gia công ty."
            ),
            "data": data
        })
        connection.commit()
        da_commit = True
        return response, 200

    except Exception as exc:
        if isinstance(exc, IntegrityError) and any(
            re.search(r"\b(?:2601|2627)\b", str(arg)) for arg in exc.args
        ):
            return jsonify({
                "success": False,
                "message": "Dữ liệu xung đột: Nhà tuyển dụng đã có liên kết công ty."
            }), 409

        return jsonify({
            "success": False,
            "message": "Không thể xử lý yêu cầu tham gia công ty. Vui lòng thử lại."
        }), 500

    finally:
        # Mọi nhánh từ chối/lỗi đều rollback trước khi trả response cho caller.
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


@cong_ty_bp.route("/cong-ty/yeu-cau-tham-gia/<int:yeu_cau_id>/duyet", methods=["POST"])
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("NhaTuyenDung")
def duyet_yeu_cau_tham_gia_cong_ty(yeu_cau_id):
    return _xu_ly_yeu_cau_tham_gia_cong_ty(yeu_cau_id, duyet=True)


@cong_ty_bp.route("/cong-ty/yeu-cau-tham-gia/<int:yeu_cau_id>/tu-choi", methods=["POST"])
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("NhaTuyenDung")
def tu_choi_yeu_cau_tham_gia_cong_ty(yeu_cau_id):
    return _xu_ly_yeu_cau_tham_gia_cong_ty(yeu_cau_id, duyet=False)


@cong_ty_bp.route("/cong-ty/thanh-vien", methods=["GET"])
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("NhaTuyenDung")
def danh_sach_thanh_vien_cong_ty():
    connection = None
    cursor = None

    try:
        tai_khoan_id = request.user.get("TaiKhoanID")
        if type(tai_khoan_id) is not int or tai_khoan_id <= 0:
            return jsonify({
                "success": False,
                "message": "Thông tin tài khoản trong Access Token không hợp lệ."
            }), 401

        connection = get_connection()
        cursor = connection.cursor()

        cursor.execute("""
            SELECT NhaTuyenDungID
            FROM NhaTuyenDung
            WHERE TaiKhoanID = ?
        """, (tai_khoan_id,))
        nha_tuyen_dung_rows = cursor.fetchmany(2)

        if not nha_tuyen_dung_rows:
            return jsonify({
                "success": False,
                "message": "Không tìm thấy hồ sơ Nhà tuyển dụng của tài khoản này"
            }), 404

        if len(nha_tuyen_dung_rows) > 1:
            return jsonify({
                "success": False,
                "message": "Dữ liệu bất thường: tài khoản có nhiều hồ sơ Nhà tuyển dụng"
            }), 409

        nha_tuyen_dung_id = nha_tuyen_dung_rows[0].NhaTuyenDungID
        if nha_tuyen_dung_id is None:
            return jsonify({
                "success": False,
                "message": "Dữ liệu hồ sơ Nhà tuyển dụng không hợp lệ"
            }), 409

        # Đếm mọi membership trước khi kiểm tra quyền, không che liên kết công ty lỗi.
        cursor.execute("""
            SELECT
                NTDCT.CongTyID,
                NTDCT.LaQuanTriVien,
                CT.CongTyID AS CongTyTonTaiID,
                CT.TenCongTy
            FROM NhaTuyenDung_CongTy NTDCT
            LEFT JOIN CongTy CT ON NTDCT.CongTyID = CT.CongTyID
            WHERE NTDCT.NhaTuyenDungID = ?
        """, (nha_tuyen_dung_id,))
        membership_rows = cursor.fetchmany(2)

        if not membership_rows:
            return jsonify({
                "success": False,
                "message": "Nhà tuyển dụng chưa thuộc công ty."
            }), 403

        if len(membership_rows) > 1:
            return jsonify({
                "success": False,
                "message": "Dữ liệu bất thường: Nhà tuyển dụng có nhiều liên kết công ty"
            }), 409

        membership = membership_rows[0]
        if membership.LaQuanTriVien != 1:
            return jsonify({
                "success": False,
                "message": "Chỉ quản trị viên công ty được xem danh sách thành viên."
            }), 403

        if membership.CongTyTonTaiID is None:
            return jsonify({
                "success": False,
                "message": "Dữ liệu bất thường: liên kết công ty không hợp lệ"
            }), 409

        # Company ID chỉ lấy từ membership của người đang đăng nhập.
        cong_ty_id = membership.CongTyID
        cursor.execute("""
            SELECT
                NTDCT.NhaTuyenDungID,
                NTD.TaiKhoanID,
                NTD.HoTen,
                TK.Email,
                NTD.SoDienThoai,
                NTD.ChucVu,
                NTDCT.LaQuanTriVien,
                NTDCT.NgayThamGia,
                NTD.NhaTuyenDungID AS HoSoTonTaiID,
                TK.TaiKhoanID AS TaiKhoanTonTaiID
            FROM NhaTuyenDung_CongTy NTDCT
            LEFT JOIN NhaTuyenDung NTD ON NTDCT.NhaTuyenDungID = NTD.NhaTuyenDungID
            LEFT JOIN TaiKhoan TK ON NTD.TaiKhoanID = TK.TaiKhoanID
            WHERE NTDCT.CongTyID = ?
            ORDER BY NTDCT.LaQuanTriVien DESC, NTDCT.NgayThamGia ASC, NTDCT.NhaTuyenDungID ASC
        """, (cong_ty_id,))
        rows = cursor.fetchall()

        data = []
        for row in rows:
            if row.HoSoTonTaiID is None or row.TaiKhoanTonTaiID is None:
                return jsonify({
                    "success": False,
                    "message": "Dữ liệu bất thường: thành viên có hồ sơ Nhà tuyển dụng hoặc tài khoản không tồn tại."
                }), 409

            data.append({
                "NhaTuyenDungID": row.NhaTuyenDungID,
                "TaiKhoanID": row.TaiKhoanID,
                "HoTen": row.HoTen,
                "Email": row.Email,
                "SoDienThoai": row.SoDienThoai,
                "ChucVu": row.ChucVu,
                "LaQuanTriVien": row.LaQuanTriVien == 1,
                "NgayThamGia": serialize_datetime(row.NgayThamGia)
            })

        return jsonify({
            "success": True,
            "CongTyID": cong_ty_id,
            "TenCongTy": membership.TenCongTy,
            "total": len(data),
            "data": data
        }), 200

    except Exception:
        return jsonify({
            "success": False,
            "message": "Không thể lấy danh sách thành viên công ty. Vui lòng thử lại."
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


@cong_ty_bp.route("/cong-ty/thanh-vien/<int:nha_tuyen_dung_id>/nang-quyen", methods=["POST"])
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("NhaTuyenDung")
def nang_quyen_thanh_vien_cong_ty(nha_tuyen_dung_id):
    connection = None
    cursor = None
    da_commit = False

    try:
        tai_khoan_id = request.user.get("TaiKhoanID")
        if type(tai_khoan_id) is not int or tai_khoan_id <= 0:
            return jsonify({
                "success": False,
                "message": "Thông tin tài khoản trong Access Token không hợp lệ."
            }), 401

        connection = get_connection()
        connection.autocommit = False
        cursor = connection.cursor()

        # Giữ danh tính và quyền quản trị của người gọi đến cuối transaction.
        cursor.execute("""
            SELECT NhaTuyenDungID
            FROM NhaTuyenDung WITH (HOLDLOCK)
            WHERE TaiKhoanID = ?
        """, (tai_khoan_id,))
        nguoi_xu_ly_rows = cursor.fetchmany(2)

        if not nguoi_xu_ly_rows:
            return jsonify({
                "success": False,
                "message": "Không tìm thấy hồ sơ Nhà tuyển dụng của tài khoản này"
            }), 404

        if len(nguoi_xu_ly_rows) > 1:
            return jsonify({
                "success": False,
                "message": "Dữ liệu bất thường: tài khoản có nhiều hồ sơ Nhà tuyển dụng"
            }), 409

        nguoi_xu_ly_id = nguoi_xu_ly_rows[0].NhaTuyenDungID
        if nguoi_xu_ly_id is None:
            return jsonify({
                "success": False,
                "message": "Dữ liệu hồ sơ Nhà tuyển dụng không hợp lệ"
            }), 409

        cursor.execute("""
            SELECT
                NTDCT.CongTyID,
                NTDCT.LaQuanTriVien,
                CT.CongTyID AS CongTyTonTaiID
            FROM NhaTuyenDung_CongTy NTDCT WITH (HOLDLOCK)
            LEFT JOIN CongTy CT WITH (HOLDLOCK) ON NTDCT.CongTyID = CT.CongTyID
            WHERE NTDCT.NhaTuyenDungID = ?
        """, (nguoi_xu_ly_id,))
        membership_rows = cursor.fetchmany(2)

        if not membership_rows:
            return jsonify({
                "success": False,
                "message": "Nhà tuyển dụng chưa thuộc công ty."
            }), 403

        if len(membership_rows) > 1:
            return jsonify({
                "success": False,
                "message": "Dữ liệu bất thường: Nhà tuyển dụng có nhiều liên kết công ty"
            }), 409

        membership = membership_rows[0]
        if membership.LaQuanTriVien != 1:
            return jsonify({
                "success": False,
                "message": "Chỉ quản trị viên công ty được nâng quyền thành viên."
            }), 403

        if membership.CongTyTonTaiID is None:
            return jsonify({
                "success": False,
                "message": "Dữ liệu bất thường: liên kết công ty không hợp lệ"
            }), 409

        cong_ty_id = membership.CongTyID
        # Khóa hồ sơ trước membership, cùng thứ tự với các API onboarding hiện có.
        cursor.execute("""
            SELECT NhaTuyenDungID
            FROM NhaTuyenDung WITH (UPDLOCK, HOLDLOCK)
            WHERE NhaTuyenDungID = ?
        """, (nha_tuyen_dung_id,))
        target_rows = cursor.fetchmany(2)

        if not target_rows:
            return jsonify({
                "success": False,
                "message": "Không tìm thấy thành viên trong công ty của bạn."
            }), 404

        if len(target_rows) > 1:
            return jsonify({
                "success": False,
                "message": "Dữ liệu hồ sơ thành viên không hợp lệ."
            }), 409

        # Đọc mọi membership của target trước khi kiểm tra cùng công ty.
        cursor.execute("""
            SELECT CongTyID, LaQuanTriVien
            FROM NhaTuyenDung_CongTy WITH (UPDLOCK, HOLDLOCK)
            WHERE NhaTuyenDungID = ?
        """, (nha_tuyen_dung_id,))
        target_membership_rows = cursor.fetchmany(2)

        if not target_membership_rows:
            return jsonify({
                "success": False,
                "message": "Không tìm thấy thành viên trong công ty của bạn."
            }), 404

        if len(target_membership_rows) > 1:
            return jsonify({
                "success": False,
                "message": "Dữ liệu bất thường: thành viên có nhiều liên kết công ty."
            }), 409

        target_membership = target_membership_rows[0]
        if target_membership.CongTyID != cong_ty_id:
            return jsonify({
                "success": False,
                "message": "Không tìm thấy thành viên trong công ty của bạn."
            }), 404

        if target_membership.LaQuanTriVien == 1:
            return jsonify({
                "success": False,
                "message": "Thành viên đã là quản trị viên công ty."
            }), 409

        if target_membership.LaQuanTriVien != 0:
            return jsonify({
                "success": False,
                "message": "Dữ liệu quyền của thành viên không hợp lệ."
            }), 409

        cursor.execute("""
            UPDATE NhaTuyenDung_CongTy
            SET LaQuanTriVien = 1
            OUTPUT INSERTED.NhaTuyenDungID
            WHERE NhaTuyenDungID = ? AND CongTyID = ? AND LaQuanTriVien = 0
        """, (nha_tuyen_dung_id, cong_ty_id))

        if len(cursor.fetchmany(2)) != 1:
            return jsonify({
                "success": False,
                "message": "Thông tin thành viên đã thay đổi, không thể nâng quyền."
            }), 409

        cursor.execute("""
            SELECT NTD.TaiKhoanID, CT.TenCongTy
            FROM NhaTuyenDung NTD WITH (HOLDLOCK)
            CROSS JOIN CongTy CT WITH (HOLDLOCK)
            WHERE NTD.NhaTuyenDungID = ? AND CT.CongTyID = ?
        """, (nha_tuyen_dung_id, cong_ty_id))
        nguoi_nhan_rows = cursor.fetchmany(2)
        if len(nguoi_nhan_rows) != 1:
            return jsonify({
                "success": False,
                "message": "Dữ liệu hồ sơ thành viên không hợp lệ."
            }), 409

        create_notification(
            cursor,
            nguoi_nhan_rows[0].TaiKhoanID,
            "Bạn đã được cấp quyền quản trị viên",
            "Bạn đã được cấp quyền Quản trị viên công ty "
            f"{nguoi_nhan_rows[0].TenCongTy}.",
            "NANG_QUYEN_QUAN_TRI",
            "/nha-tuyen-dung/cong-ty-page"
        )

        response = jsonify({
            "success": True,
            "message": "Đã cấp quyền quản trị viên công ty.",
            "data": {
                "NhaTuyenDungID": nha_tuyen_dung_id,
                "CongTyID": cong_ty_id,
                "LaQuanTriVien": True
            }
        })
        connection.commit()
        da_commit = True
        return response, 200

    except Exception:
        return jsonify({
            "success": False,
            "message": "Không thể nâng quyền thành viên công ty. Vui lòng thử lại."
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


@cong_ty_bp.route("/cong-ty/thanh-vien/<int:nha_tuyen_dung_id>/ha-quyen", methods=["POST"])
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("NhaTuyenDung")
def ha_quyen_thanh_vien_cong_ty(nha_tuyen_dung_id):
    connection = None
    cursor = None
    da_commit = False

    try:
        tai_khoan_id = request.user.get("TaiKhoanID")
        if type(tai_khoan_id) is not int or tai_khoan_id <= 0:
            return jsonify({
                "success": False,
                "message": "Thông tin tài khoản trong Access Token không hợp lệ."
            }), 401

        connection = get_connection()
        connection.autocommit = False
        cursor = connection.cursor()

        def lay_quyen_nguoi_goi(giu_khoa):
            if giu_khoa:
                cursor.execute("""
                    SELECT NhaTuyenDungID
                    FROM NhaTuyenDung WITH (HOLDLOCK)
                    WHERE TaiKhoanID = ?
                """, (tai_khoan_id,))
            else:
                cursor.execute("""
                    SELECT NhaTuyenDungID
                    FROM NhaTuyenDung
                    WHERE TaiKhoanID = ?
                """, (tai_khoan_id,))
            nguoi_goi_rows = cursor.fetchmany(2)

            if not nguoi_goi_rows:
                return None, (jsonify({
                    "success": False,
                    "message": "Không tìm thấy hồ sơ Nhà tuyển dụng của tài khoản này"
                }), 404)

            if len(nguoi_goi_rows) > 1:
                return None, (jsonify({
                    "success": False,
                    "message": "Dữ liệu bất thường: tài khoản có nhiều hồ sơ Nhà tuyển dụng"
                }), 409)

            nguoi_goi_id = nguoi_goi_rows[0].NhaTuyenDungID
            if nguoi_goi_id is None:
                return None, (jsonify({
                    "success": False,
                    "message": "Dữ liệu hồ sơ Nhà tuyển dụng không hợp lệ"
                }), 409)

            if giu_khoa:
                cursor.execute("""
                    SELECT
                        NTDCT.CongTyID,
                        NTDCT.LaQuanTriVien,
                        CT.CongTyID AS CongTyTonTaiID
                    FROM NhaTuyenDung_CongTy NTDCT WITH (UPDLOCK, HOLDLOCK)
                    LEFT JOIN CongTy CT WITH (HOLDLOCK) ON NTDCT.CongTyID = CT.CongTyID
                    WHERE NTDCT.NhaTuyenDungID = ?
                """, (nguoi_goi_id,))
            else:
                cursor.execute("""
                    SELECT
                        NTDCT.CongTyID,
                        NTDCT.LaQuanTriVien,
                        CT.CongTyID AS CongTyTonTaiID
                    FROM NhaTuyenDung_CongTy NTDCT
                    LEFT JOIN CongTy CT ON NTDCT.CongTyID = CT.CongTyID
                    WHERE NTDCT.NhaTuyenDungID = ?
                """, (nguoi_goi_id,))
            membership_rows = cursor.fetchmany(2)

            if not membership_rows:
                return None, (jsonify({
                    "success": False,
                    "message": "Nhà tuyển dụng chưa thuộc công ty."
                }), 403)

            if len(membership_rows) > 1:
                return None, (jsonify({
                    "success": False,
                    "message": "Dữ liệu bất thường: Nhà tuyển dụng có nhiều liên kết công ty"
                }), 409)

            membership = membership_rows[0]
            if membership.LaQuanTriVien != 1:
                return None, (jsonify({
                    "success": False,
                    "message": "Chỉ quản trị viên công ty được hạ quyền quản trị viên."
                }), 403)

            if membership.CongTyTonTaiID is None:
                return None, (jsonify({
                    "success": False,
                    "message": "Dữ liệu bất thường: liên kết công ty không hợp lệ"
                }), 409)

            return {
                "NhaTuyenDungID": nguoi_goi_id,
                "CongTyID": membership.CongTyID
            }, None

        # Chỉ xác định công ty ở lần đọc đầu; chưa giữ khóa quyền caller khi chờ tập admin.
        nguoi_goi_ban_dau, loi = lay_quyen_nguoi_goi(False)
        if loi:
            return loi
        cong_ty_id = nguoi_goi_ban_dau["CongTyID"]

        # Khóa và đọc hết mọi membership admin trước khi đếm hoặc cập nhật bất kỳ ai.
        # Request hạ quyền khác của công ty phải đợi tập khóa này được giải phóng.
        cursor.execute("""
            SELECT NhaTuyenDungID
            FROM NhaTuyenDung_CongTy WITH (UPDLOCK, HOLDLOCK)
            WHERE CongTyID = ? AND LaQuanTriVien = 1
            ORDER BY NhaTuyenDungID ASC
        """, (cong_ty_id,))
        admin_rows = cursor.fetchall()

        # Caller có thể vừa bị request khác hạ quyền hoặc đổi membership khi đang chờ.
        nguoi_goi_hien_tai, loi = lay_quyen_nguoi_goi(True)
        if loi:
            return loi
        if nguoi_goi_hien_tai != nguoi_goi_ban_dau:
            return jsonify({
                "success": False,
                "message": "Thông tin người xử lý đã thay đổi, vui lòng thử lại."
            }), 409

        admin_ids = [row.NhaTuyenDungID for row in admin_rows]
        if None in admin_ids or len(set(admin_ids)) != len(admin_ids):
            return jsonify({
                "success": False,
                "message": "Dữ liệu bất thường: danh sách quản trị viên công ty không hợp lệ."
            }), 409

        if nguoi_goi_hien_tai["NhaTuyenDungID"] not in admin_ids:
            return jsonify({
                "success": False,
                "message": "Quyền quản trị viên đã thay đổi, vui lòng thử lại."
            }), 409

        cursor.execute("""
            SELECT NhaTuyenDungID
            FROM NhaTuyenDung WITH (HOLDLOCK)
            WHERE NhaTuyenDungID = ?
        """, (nha_tuyen_dung_id,))
        target_rows = cursor.fetchmany(2)

        if not target_rows:
            return jsonify({
                "success": False,
                "message": "Không tìm thấy thành viên trong công ty của bạn."
            }), 404

        if len(target_rows) > 1:
            return jsonify({
                "success": False,
                "message": "Dữ liệu hồ sơ thành viên không hợp lệ."
            }), 409

        cursor.execute("""
            SELECT CongTyID, LaQuanTriVien
            FROM NhaTuyenDung_CongTy WITH (UPDLOCK, HOLDLOCK)
            WHERE NhaTuyenDungID = ?
        """, (nha_tuyen_dung_id,))
        target_membership_rows = cursor.fetchmany(2)

        if not target_membership_rows:
            return jsonify({
                "success": False,
                "message": "Không tìm thấy thành viên trong công ty của bạn."
            }), 404

        if len(target_membership_rows) > 1:
            return jsonify({
                "success": False,
                "message": "Dữ liệu bất thường: thành viên có nhiều liên kết công ty."
            }), 409

        target_membership = target_membership_rows[0]
        if target_membership.CongTyID != cong_ty_id:
            return jsonify({
                "success": False,
                "message": "Không tìm thấy thành viên trong công ty của bạn."
            }), 404

        if target_membership.LaQuanTriVien == 0:
            return jsonify({
                "success": False,
                "message": "Thành viên đã là Nhà tuyển dụng thường."
            }), 409

        if target_membership.LaQuanTriVien != 1:
            return jsonify({
                "success": False,
                "message": "Dữ liệu quyền của thành viên không hợp lệ."
            }), 409

        if nha_tuyen_dung_id not in admin_ids:
            return jsonify({
                "success": False,
                "message": "Thông tin quản trị viên đã thay đổi, vui lòng thử lại."
            }), 409

        if len(admin_rows) <= 1:
            return jsonify({
                "success": False,
                "message": "Công ty phải có ít nhất một quản trị viên."
            }), 409

        cursor.execute("""
            UPDATE NhaTuyenDung_CongTy
            SET LaQuanTriVien = 0
            OUTPUT INSERTED.NhaTuyenDungID
            WHERE NhaTuyenDungID = ? AND CongTyID = ? AND LaQuanTriVien = 1
        """, (nha_tuyen_dung_id, cong_ty_id))

        if len(cursor.fetchmany(2)) != 1:
            return jsonify({
                "success": False,
                "message": "Thông tin thành viên đã thay đổi, không thể hạ quyền."
            }), 409

        cursor.execute("""
            SELECT NTD.TaiKhoanID, CT.TenCongTy
            FROM NhaTuyenDung NTD WITH (HOLDLOCK)
            CROSS JOIN CongTy CT WITH (HOLDLOCK)
            WHERE NTD.NhaTuyenDungID = ? AND CT.CongTyID = ?
        """, (nha_tuyen_dung_id, cong_ty_id))
        nguoi_nhan_rows = cursor.fetchmany(2)
        if len(nguoi_nhan_rows) != 1:
            return jsonify({
                "success": False,
                "message": "Dữ liệu hồ sơ thành viên không hợp lệ."
            }), 409

        create_notification(
            cursor,
            nguoi_nhan_rows[0].TaiKhoanID,
            "Quyền quản trị viên đã thay đổi",
            "Quyền Quản trị viên công ty của bạn tại "
            f"{nguoi_nhan_rows[0].TenCongTy} đã được thu hồi.",
            "HA_QUYEN_QUAN_TRI",
            "/nha-tuyen-dung/cong-ty-page"
        )

        response = jsonify({
            "success": True,
            "message": "Đã hạ quyền quản trị viên công ty.",
            "data": {
                "NhaTuyenDungID": nha_tuyen_dung_id,
                "CongTyID": cong_ty_id,
                "LaQuanTriVien": False
            }
        })
        connection.commit()
        da_commit = True
        return response, 200

    except Exception as exc:
        if isinstance(exc, Error) and any(
            re.search(r"\b1205\b", str(arg)) for arg in exc.args
        ):
            return jsonify({
                "success": False,
                "message": "Quyền quản trị viên đang được thay đổi đồng thời, vui lòng thử lại."
            }), 409

        return jsonify({
            "success": False,
            "message": "Không thể hạ quyền quản trị viên công ty. Vui lòng thử lại."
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


@cong_ty_bp.route("/cong-ty/thanh-vien/<int:nha_tuyen_dung_id>", methods=["DELETE"])
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("NhaTuyenDung")
def xoa_thanh_vien_cong_ty(nha_tuyen_dung_id):
    connection = None
    cursor = None
    da_commit = False

    try:
        tai_khoan_id = request.user.get("TaiKhoanID")
        if type(tai_khoan_id) is not int or tai_khoan_id <= 0:
            return jsonify({
                "success": False,
                "message": "Thông tin tài khoản trong Access Token không hợp lệ."
            }), 401

        connection = get_connection()
        connection.autocommit = False
        cursor = connection.cursor()

        def lay_quyen_nguoi_goi(giu_khoa):
            if giu_khoa:
                cursor.execute("""
                    SELECT NhaTuyenDungID
                    FROM NhaTuyenDung WITH (HOLDLOCK)
                    WHERE TaiKhoanID = ?
                """, (tai_khoan_id,))
            else:
                cursor.execute("""
                    SELECT NhaTuyenDungID
                    FROM NhaTuyenDung
                    WHERE TaiKhoanID = ?
                """, (tai_khoan_id,))
            nguoi_goi_rows = cursor.fetchmany(2)

            if not nguoi_goi_rows:
                return None, (jsonify({
                    "success": False,
                    "message": "Không tìm thấy hồ sơ Nhà tuyển dụng của tài khoản này"
                }), 404)

            if len(nguoi_goi_rows) > 1:
                return None, (jsonify({
                    "success": False,
                    "message": "Dữ liệu bất thường: tài khoản có nhiều hồ sơ Nhà tuyển dụng"
                }), 409)

            nguoi_goi_id = nguoi_goi_rows[0].NhaTuyenDungID
            if nguoi_goi_id is None:
                return None, (jsonify({
                    "success": False,
                    "message": "Dữ liệu hồ sơ Nhà tuyển dụng không hợp lệ"
                }), 409)

            if giu_khoa:
                cursor.execute("""
                    SELECT
                        NTDCT.CongTyID,
                        NTDCT.LaQuanTriVien,
                        CT.CongTyID AS CongTyTonTaiID
                    FROM NhaTuyenDung_CongTy NTDCT WITH (UPDLOCK, HOLDLOCK)
                    LEFT JOIN CongTy CT WITH (HOLDLOCK) ON NTDCT.CongTyID = CT.CongTyID
                    WHERE NTDCT.NhaTuyenDungID = ?
                """, (nguoi_goi_id,))
            else:
                cursor.execute("""
                    SELECT
                        NTDCT.CongTyID,
                        NTDCT.LaQuanTriVien,
                        CT.CongTyID AS CongTyTonTaiID
                    FROM NhaTuyenDung_CongTy NTDCT
                    LEFT JOIN CongTy CT ON NTDCT.CongTyID = CT.CongTyID
                    WHERE NTDCT.NhaTuyenDungID = ?
                """, (nguoi_goi_id,))
            membership_rows = cursor.fetchmany(2)

            if not membership_rows:
                return None, (jsonify({
                    "success": False,
                    "message": "Nhà tuyển dụng chưa thuộc công ty."
                }), 403)

            if len(membership_rows) > 1:
                return None, (jsonify({
                    "success": False,
                    "message": "Dữ liệu bất thường: Nhà tuyển dụng có nhiều liên kết công ty"
                }), 409)

            membership = membership_rows[0]
            if membership.LaQuanTriVien != 1:
                return None, (jsonify({
                    "success": False,
                    "message": "Chỉ quản trị viên công ty được xóa thành viên."
                }), 403)

            if membership.CongTyTonTaiID is None:
                return None, (jsonify({
                    "success": False,
                    "message": "Dữ liệu bất thường: liên kết công ty không hợp lệ"
                }), 409)

            return {
                "NhaTuyenDungID": nguoi_goi_id,
                "CongTyID": membership.CongTyID
            }, None

        # Lần đọc đầu chỉ xác định công ty; quyền sẽ được kiểm tra lại dưới khóa.
        nguoi_goi_ban_dau, loi = lay_quyen_nguoi_goi(False)
        if loi:
            return loi
        cong_ty_id = nguoi_goi_ban_dau["CongTyID"]

        # Cùng tập khóa và thứ tự với route hạ quyền, kể cả khi xóa NTD thường.
        # Đọc hết tập admin trước khi khóa caller/target để tránh đảo thứ tự khóa.
        cursor.execute("""
            SELECT NhaTuyenDungID
            FROM NhaTuyenDung_CongTy WITH (UPDLOCK, HOLDLOCK)
            WHERE CongTyID = ? AND LaQuanTriVien = 1
            ORDER BY NhaTuyenDungID ASC
        """, (cong_ty_id,))
        admin_rows = cursor.fetchall()

        nguoi_goi_hien_tai, loi = lay_quyen_nguoi_goi(True)
        if loi:
            return jsonify({
                "success": False,
                "message": "Thông tin hoặc quyền người xử lý đã thay đổi, vui lòng thử lại."
            }), 409
        if nguoi_goi_hien_tai != nguoi_goi_ban_dau:
            return jsonify({
                "success": False,
                "message": "Thông tin người xử lý đã thay đổi, vui lòng thử lại."
            }), 409

        admin_ids = [row.NhaTuyenDungID for row in admin_rows]
        if None in admin_ids or len(set(admin_ids)) != len(admin_ids):
            return jsonify({
                "success": False,
                "message": "Dữ liệu bất thường: danh sách quản trị viên công ty không hợp lệ."
            }), 409

        if nguoi_goi_hien_tai["NhaTuyenDungID"] not in admin_ids:
            return jsonify({
                "success": False,
                "message": "Quyền quản trị viên đã thay đổi, vui lòng thử lại."
            }), 409

        if nha_tuyen_dung_id == nguoi_goi_hien_tai["NhaTuyenDungID"]:
            return jsonify({
                "success": False,
                "message": "Không thể tự xóa mình khỏi công ty bằng chức năng quản lý thành viên."
            }), 409

        cursor.execute("""
            SELECT NhaTuyenDungID
            FROM NhaTuyenDung WITH (HOLDLOCK)
            WHERE NhaTuyenDungID = ?
        """, (nha_tuyen_dung_id,))
        target_rows = cursor.fetchmany(2)

        if not target_rows:
            return jsonify({
                "success": False,
                "message": "Không tìm thấy thành viên trong công ty của bạn."
            }), 404

        if len(target_rows) > 1:
            return jsonify({
                "success": False,
                "message": "Dữ liệu hồ sơ thành viên không hợp lệ."
            }), 409

        # Đếm mọi membership trước khi xét công ty, không che liên kết bất thường.
        cursor.execute("""
            SELECT CongTyID, LaQuanTriVien
            FROM NhaTuyenDung_CongTy WITH (UPDLOCK, HOLDLOCK)
            WHERE NhaTuyenDungID = ?
        """, (nha_tuyen_dung_id,))
        target_membership_rows = cursor.fetchmany(2)

        if not target_membership_rows:
            return jsonify({
                "success": False,
                "message": "Không tìm thấy thành viên trong công ty của bạn."
            }), 404

        if len(target_membership_rows) > 1:
            return jsonify({
                "success": False,
                "message": "Dữ liệu bất thường: thành viên có nhiều liên kết công ty."
            }), 409

        target_membership = target_membership_rows[0]
        if target_membership.CongTyID != cong_ty_id:
            return jsonify({
                "success": False,
                "message": "Không tìm thấy thành viên trong công ty của bạn."
            }), 404

        if target_membership.LaQuanTriVien not in (0, 1):
            return jsonify({
                "success": False,
                "message": "Dữ liệu quyền của thành viên không hợp lệ."
            }), 409

        if target_membership.LaQuanTriVien == 1:
            if nha_tuyen_dung_id not in admin_ids:
                return jsonify({
                    "success": False,
                    "message": "Thông tin quản trị viên đã thay đổi, vui lòng thử lại."
                }), 409

            if len(admin_rows) <= 1:
                return jsonify({
                    "success": False,
                    "message": "Công ty phải có ít nhất một quản trị viên."
                }), 409

        cursor.execute("""
            DELETE FROM NhaTuyenDung_CongTy
            OUTPUT DELETED.NhaTuyenDungID
            WHERE NhaTuyenDungID = ? AND CongTyID = ?
        """, (nha_tuyen_dung_id, cong_ty_id))

        if len(cursor.fetchmany(2)) != 1:
            return jsonify({
                "success": False,
                "message": "Thông tin thành viên đã thay đổi, không thể xóa."
            }), 409

        response = jsonify({
            "success": True,
            "message": "Đã xóa thành viên khỏi công ty.",
            "data": {
                "NhaTuyenDungID": nha_tuyen_dung_id,
                "CongTyID": cong_ty_id
            }
        })
        connection.commit()
        da_commit = True
        return response, 200

    except Exception as exc:
        if isinstance(exc, Error) and any(
            re.search(r"\b1205\b", str(arg)) for arg in exc.args
        ):
            return jsonify({
                "success": False,
                "message": "Thành viên công ty đang được thay đổi đồng thời, vui lòng thử lại."
            }), 409

        return jsonify({
            "success": False,
            "message": "Không thể xóa thành viên khỏi công ty. Vui lòng thử lại."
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


@cong_ty_bp.route("/cong-ty/yeu-cau-xac-minh", methods=["POST"])
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("NhaTuyenDung")
def gui_yeu_cau_xac_minh_doanh_nghiep():
    connection = None
    cursor = None
    da_commit = False

    try:
        tai_khoan_id = request.user.get("TaiKhoanID")
        if type(tai_khoan_id) is not int or tai_khoan_id <= 0:
            return jsonify({
                "success": False,
                "message": "Thông tin tài khoản trong Access Token không hợp lệ."
            }), 401

        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({
                "success": False,
                "message": "Dữ liệu gửi yêu cầu xác minh phải là một đối tượng JSON hợp lệ."
            }), 400

        # Chỉ đọc dữ liệu khai báo; không nhận ID, quyền hoặc trạng thái xử lý từ client.
        du_lieu_chuoi = {}
        for field in (
            "MaSoThue", "TenCongTy", "DiaChi", "Website", "Email",
            "SoDienThoai", "LinhVuc", "QuyMo",
            "TaiLieuMinhChung", "GhiChuNguoiGui"
        ):
            value = data.get(field)
            if value is not None and not isinstance(value, str):
                return jsonify({
                    "success": False,
                    "message": f"{field} phải là chuỗi ký tự hoặc null."
                }), 400

            value = (value.strip() or None) if value is not None else None
            try:
                do_dai_utf16 = len((value or "").encode("utf-16-le")) // 2
            except UnicodeEncodeError:
                return jsonify({
                    "success": False,
                    "message": f"{field} chứa ký tự không hợp lệ."
                }), 400

            # Chỉ áp dụng giới hạn đã được xác nhận cho hai trường của yêu cầu.
            if field in ("TaiLieuMinhChung", "GhiChuNguoiGui") and do_dai_utf16 > 1000:
                return jsonify({
                    "success": False,
                    "message": f"{field} không được vượt quá 1000 đơn vị UTF-16."
                }), 400
            du_lieu_chuoi[field] = value

        for field in ("MaSoThue", "TenCongTy"):
            if not du_lieu_chuoi[field]:
                return jsonify({
                    "success": False,
                    "message": f"{field} không được để trống."
                }), 400

        nam_thanh_lap = data.get("NamThanhLap")
        if nam_thanh_lap is not None and (
            type(nam_thanh_lap) is not int
            or not 1 <= nam_thanh_lap <= date.today().year
        ):
            return jsonify({
                "success": False,
                "message": "Năm thành lập phải là số nguyên dương và không vượt quá năm hiện tại."
            }), 400

        ma_so_thue = du_lieu_chuoi["MaSoThue"]
        connection = get_connection()
        connection.autocommit = False
        cursor = connection.cursor()

        # Cùng khóa đầu tiên với API gửi yêu cầu tham gia để tuần tự hóa onboarding mỗi NTD.
        cursor.execute("""
            SELECT NhaTuyenDungID
            FROM NhaTuyenDung WITH (UPDLOCK, HOLDLOCK)
            WHERE TaiKhoanID = ?
        """, (tai_khoan_id,))
        nha_tuyen_dung_rows = cursor.fetchmany(2)

        if not nha_tuyen_dung_rows:
            return jsonify({
                "success": False,
                "message": "Không tìm thấy hồ sơ Nhà tuyển dụng của tài khoản này"
            }), 404

        if len(nha_tuyen_dung_rows) > 1:
            return jsonify({
                "success": False,
                "message": "Dữ liệu bất thường: tài khoản có nhiều hồ sơ Nhà tuyển dụng"
            }), 409

        nha_tuyen_dung_id = nha_tuyen_dung_rows[0].NhaTuyenDungID
        if type(nha_tuyen_dung_id) is not int or nha_tuyen_dung_id <= 0:
            return jsonify({
                "success": False,
                "message": "Dữ liệu hồ sơ Nhà tuyển dụng không hợp lệ"
            }), 409

        # Mọi membership đều chặn, kể cả liên kết công ty có dữ liệu bất thường.
        cursor.execute("""
            SELECT CongTyID
            FROM NhaTuyenDung_CongTy WITH (UPDLOCK, HOLDLOCK)
            WHERE NhaTuyenDungID = ?
        """, (nha_tuyen_dung_id,))
        if cursor.fetchmany(2):
            return jsonify({
                "success": False,
                "message": "Nhà tuyển dụng đã thuộc công ty, không thể gửi yêu cầu xác minh doanh nghiệp."
            }), 409

        cursor.execute("""
            SELECT YeuCauThamGiaID
            FROM YeuCauThamGiaCongTy WITH (UPDLOCK, HOLDLOCK)
            WHERE NhaTuyenDungID = ? AND TrangThai = 'CHO_DUYET'
        """, (nha_tuyen_dung_id,))
        if cursor.fetchmany(2):
            return jsonify({
                "success": False,
                "message": "Nhà tuyển dụng đang chờ duyệt tham gia công ty, không thể đồng thời gửi yêu cầu xác minh doanh nghiệp."
            }), 409

        # Chặn pending của chính NTD trên mọi công ty, không chặn yêu cầu của NTD khác.
        cursor.execute("""
            SELECT YeuCauXacMinhID
            FROM YeuCauXacMinhDoanhNghiep WITH (UPDLOCK, HOLDLOCK)
            WHERE NhaTuyenDungID = ? AND TrangThai = 'CHO_DUYET'
        """, (nha_tuyen_dung_id,))
        if cursor.fetchmany(2):
            return jsonify({
                "success": False,
                "message": "Nhà tuyển dụng đã có yêu cầu xác minh doanh nghiệp đang chờ duyệt."
            }), 409

        # HOLDLOCK bảo vệ cả khoảng khóa khi MST chưa tồn tại; giữ khóa đến cuối transaction.
        cursor.execute("""
            SELECT CongTyID, MaSoThue, TenCongTy, TrangThaiXacMinh
            FROM CongTy WITH (UPDLOCK, HOLDLOCK)
            WHERE MaSoThue = ?
        """, (ma_so_thue,))
        cong_ty_rows = cursor.fetchmany(2)

        if len(cong_ty_rows) > 1:
            return jsonify({
                "success": False,
                "message": "Dữ liệu bất thường: có nhiều công ty cùng mã số thuế."
            }), 409

        cong_ty_moi_tao = not cong_ty_rows
        if cong_ty_rows:
            cong_ty = cong_ty_rows[0]
            if cong_ty.TrangThaiXacMinh == "DA_XAC_MINH":
                return jsonify({
                    "success": False,
                    "message": "Doanh nghiệp đã được xác minh. Hãy gửi yêu cầu tham gia công ty."
                }), 409

            if cong_ty.TrangThaiXacMinh == "TU_CHOI":
                return jsonify({
                    "success": False,
                    "message": "Doanh nghiệp đã bị từ chối xác minh. Chức năng gửi lại yêu cầu cho doanh nghiệp này chưa được hỗ trợ."
                }), 409

            if cong_ty.TrangThaiXacMinh != "CHO_XAC_MINH":
                return jsonify({
                    "success": False,
                    "message": "Trạng thái xác minh của doanh nghiệp không hợp lệ."
                }), 409
            # Công ty pending có sẵn được dùng nguyên trạng, không ghi đè bằng body.
        else:
            cursor.execute("""
                INSERT INTO CongTy (
                    MaSoThue, TenCongTy, DiaChi, Website, Email, SoDienThoai,
                    LinhVuc, QuyMo, NamThanhLap, TrangThaiXacMinh, NgayTao
                )
                OUTPUT INSERTED.CongTyID, INSERTED.MaSoThue, INSERTED.TenCongTy
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'CHO_XAC_MINH', SYSUTCDATETIME())
            """, (
                ma_so_thue, du_lieu_chuoi["TenCongTy"], du_lieu_chuoi["DiaChi"],
                du_lieu_chuoi["Website"], du_lieu_chuoi["Email"], du_lieu_chuoi["SoDienThoai"],
                du_lieu_chuoi["LinhVuc"], du_lieu_chuoi["QuyMo"], nam_thanh_lap
            ))
            cong_ty_rows = cursor.fetchmany(2)
            if len(cong_ty_rows) != 1:
                return jsonify({
                    "success": False,
                    "message": "Không thể tạo hồ sơ doanh nghiệp. Vui lòng thử lại."
                }), 500
            cong_ty = cong_ty_rows[0]

        cong_ty_id = cong_ty.CongTyID
        if type(cong_ty_id) is not int or cong_ty_id <= 0:
            return jsonify({
                "success": False,
                "message": "Dữ liệu doanh nghiệp không hợp lệ."
            }), 409

        # TrangThai/NgayGui dùng DEFAULT của DB; các trường xử lý luôn NULL khi gửi mới.
        cursor.execute("""
            INSERT INTO YeuCauXacMinhDoanhNghiep (
                NhaTuyenDungID, CongTyID, TaiLieuMinhChung, GhiChuNguoiGui,
                AdminXuLyID, NgayXuLy, LyDoTuChoi
            )
            OUTPUT INSERTED.YeuCauXacMinhID
            VALUES (?, ?, ?, ?, NULL, NULL, NULL)
        """, (
            nha_tuyen_dung_id, cong_ty_id,
            du_lieu_chuoi["TaiLieuMinhChung"], du_lieu_chuoi["GhiChuNguoiGui"]
        ))
        yeu_cau_rows = cursor.fetchmany(2)
        if len(yeu_cau_rows) != 1:
            return jsonify({
                "success": False,
                "message": "Không thể tạo yêu cầu xác minh doanh nghiệp. Vui lòng thử lại."
            }), 500

        yeu_cau_xac_minh_id = yeu_cau_rows[0].YeuCauXacMinhID
        if type(yeu_cau_xac_minh_id) is not int or yeu_cau_xac_minh_id <= 0:
            return jsonify({
                "success": False,
                "message": "Dữ liệu yêu cầu xác minh doanh nghiệp không hợp lệ."
            }), 409

        response = jsonify({
            "success": True,
            "message": "Đã gửi yêu cầu xác minh doanh nghiệp.",
            "data": {
                "YeuCauXacMinhID": yeu_cau_xac_minh_id,
                "NhaTuyenDungID": nha_tuyen_dung_id,
                "CongTyID": cong_ty_id,
                "MaSoThue": cong_ty.MaSoThue,
                "TenCongTy": cong_ty.TenCongTy,
                "TrangThaiCongTy": "CHO_XAC_MINH",
                "TrangThaiYeuCau": "CHO_DUYET",
                "CongTyMoiTao": cong_ty_moi_tao
            }
        })
        connection.commit()
        da_commit = True
        return response, 201

    except Exception as exc:
        if isinstance(exc, IntegrityError) and any(
            re.search(r"\b(?:2601|2627)\b", str(arg)) for arg in exc.args
        ):
            return jsonify({
                "success": False,
                "message": "Dữ liệu doanh nghiệp hoặc yêu cầu xác minh đã thay đổi, vui lòng tải lại và thử lại."
            }), 409

        if isinstance(exc, Error) and any(
            re.search(r"\b1205\b", str(arg)) for arg in exc.args
        ):
            return jsonify({
                "success": False,
                "message": "Dữ liệu onboarding đang được xử lý đồng thời, vui lòng thử lại."
            }), 409

        return jsonify({
            "success": False,
            "message": "Không thể gửi yêu cầu xác minh doanh nghiệp. Vui lòng thử lại."
        }), 500

    finally:
        # Không để công ty mới được commit nếu bước tạo yêu cầu thất bại.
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


@cong_ty_bp.route("/cong-ty/yeu-cau-xac-minh/<int:yeu_cau_id>/tai-lieu", methods=["POST"])
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("NhaTuyenDung")
def upload_tai_lieu_xac_minh_doanh_nghiep(yeu_cau_id):
    connection = None
    cursor = None
    da_commit = False
    file_moi_da_tao = False
    duong_dan_file = None
    gioi_han_file = 10 * 1024 * 1024
    kich_thuoc_khoi = 64 * 1024

    try:
        tai_khoan_id = request.user.get("TaiKhoanID")
        if type(tai_khoan_id) is not int or tai_khoan_id <= 0:
            return jsonify({
                "success": False,
                "message": "Thông tin tài khoản trong Access Token không hợp lệ."
            }), 401

        if request.mimetype != "multipart/form-data":
            return jsonify({
                "success": False,
                "message": "Vui lòng gửi tài liệu bằng multipart/form-data với trường file."
            }), 400

        # Giới hạn riêng route trước khi parse multipart; chừa phần header/boundary.
        gioi_han_request = gioi_han_file + 64 * 1024
        if request.max_content_length is not None:
            gioi_han_request = min(gioi_han_request, request.max_content_length)
        request.max_content_length = gioi_han_request
        if request.content_length is not None and request.content_length > gioi_han_request:
            raise RequestEntityTooLarge()

        connection = get_connection()
        connection.autocommit = False
        cursor = connection.cursor()

        cursor.execute("""
            SELECT NhaTuyenDungID
            FROM NhaTuyenDung WITH (UPDLOCK, HOLDLOCK)
            WHERE TaiKhoanID = ?
        """, (tai_khoan_id,))
        nha_tuyen_dung_rows = cursor.fetchmany(2)

        if not nha_tuyen_dung_rows:
            return jsonify({
                "success": False,
                "message": "Không tìm thấy hồ sơ Nhà tuyển dụng của tài khoản này"
            }), 404

        if len(nha_tuyen_dung_rows) > 1:
            return jsonify({
                "success": False,
                "message": "Dữ liệu bất thường: tài khoản có nhiều hồ sơ Nhà tuyển dụng"
            }), 409

        nha_tuyen_dung_id = nha_tuyen_dung_rows[0].NhaTuyenDungID
        if type(nha_tuyen_dung_id) is not int or nha_tuyen_dung_id <= 0:
            return jsonify({
                "success": False,
                "message": "Dữ liệu hồ sơ Nhà tuyển dụng không hợp lệ"
            }), 409

        # Giữ khóa yêu cầu qua bước lưu file và UPDATE, không cho đổi chủ/trạng thái giữa chừng.
        cursor.execute("""
            SELECT YeuCauXacMinhID, TrangThai
            FROM YeuCauXacMinhDoanhNghiep WITH (UPDLOCK, HOLDLOCK)
            WHERE YeuCauXacMinhID = ? AND NhaTuyenDungID = ?
        """, (yeu_cau_id, nha_tuyen_dung_id))
        yeu_cau_rows = cursor.fetchmany(2)

        if not yeu_cau_rows:
            return jsonify({
                "success": False,
                "message": "Không tìm thấy yêu cầu xác minh doanh nghiệp của bạn."
            }), 404

        if len(yeu_cau_rows) > 1:
            return jsonify({
                "success": False,
                "message": "Dữ liệu yêu cầu xác minh doanh nghiệp không hợp lệ."
            }), 409

        if yeu_cau_rows[0].TrangThai != "CHO_DUYET":
            return jsonify({
                "success": False,
                "message": "Chỉ được tải tài liệu cho yêu cầu xác minh đang chờ duyệt."
            }), 409

        files = request.files
        tai_lieu_files = files.getlist("file")
        if set(files) != {"file"} or len(tai_lieu_files) != 1:
            return jsonify({
                "success": False,
                "message": "Vui lòng gửi đúng một tệp PDF qua trường file."
            }), 400

        tai_lieu = tai_lieu_files[0]
        ten_file_goc = tai_lieu.filename or ""
        if (
            not ten_file_goc
            or any(ky_tu in ten_file_goc for ky_tu in ("/", "\\", ":", "\x00"))
            or Path(ten_file_goc).suffix.lower() != ".pdf"
        ):
            return jsonify({
                "success": False,
                "message": "Tên tài liệu phải có đuôi .pdf và không chứa đường dẫn."
            }), 400

        stream = tai_lieu.stream
        if stream.read(5) != b"%PDF-":
            return jsonify({
                "success": False,
                "message": "Tài liệu không có chữ ký PDF hợp lệ."
            }), 400

        # Đếm byte theo từng khối, dừng ở tối đa giới hạn + 1; chưa tạo file đích.
        kich_thuoc_file = 5
        while True:
            khoi = stream.read(min(kich_thuoc_khoi, gioi_han_file - kich_thuoc_file + 1))
            if not khoi:
                break
            kich_thuoc_file += len(khoi)
            if kich_thuoc_file > gioi_han_file:
                raise RequestEntityTooLarge()
        stream.seek(0)

        thu_muc_files = private_files_root()
        thu_muc_quan_ly = thu_muc_files / "company_verification"
        thu_muc_yeu_cau = thu_muc_quan_ly / str(yeu_cau_id)
        ten_file_moi = f"{uuid4()}.pdf"
        duong_dan_file = thu_muc_yeu_cau / ten_file_moi
        duong_dan_tuong_doi = f"company_verification/{yeu_cau_id}/{ten_file_moi}"

        def kiem_tra_duong_dan_luu_tru():
            # Chặn cả symlink/junction Windows, không để thư mục bị chuyển ra ngoài gốc lưu.
            for thu_muc in (thu_muc_files, thu_muc_quan_ly, thu_muc_yeu_cau):
                if thu_muc.resolve() != thu_muc:
                    raise ValueError("Invalid verification storage directory")
                try:
                    thong_tin = thu_muc.lstat()
                except FileNotFoundError:
                    continue
                if (
                    not stat.S_ISDIR(thong_tin.st_mode)
                    or getattr(thong_tin, "st_file_attributes", 0)
                    & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
                ):
                    raise ValueError("Invalid verification storage directory")

            if duong_dan_file.resolve() != duong_dan_file:
                raise ValueError("Invalid verification document path")
            duong_dan_file.resolve().relative_to(thu_muc_quan_ly)

        kiem_tra_duong_dan_luu_tru()
        thu_muc_yeu_cau.mkdir(parents=True, exist_ok=True)
        kiem_tra_duong_dan_luu_tru()

        # UUID + exclusive create: không ghi đè file có sẵn, không dùng filename của client.
        with duong_dan_file.open("xb") as file_dich:
            file_moi_da_tao = True
            so_byte_da_ghi = 0
            while True:
                khoi = stream.read(min(kich_thuoc_khoi, gioi_han_file - so_byte_da_ghi + 1))
                if not khoi:
                    break
                so_byte_da_ghi += len(khoi)
                if so_byte_da_ghi > gioi_han_file:
                    raise RequestEntityTooLarge()
                file_dich.write(khoi)
            if so_byte_da_ghi != kich_thuoc_file:
                raise ValueError("Verification document changed while saving")
            file_dich.flush()
            os.fsync(file_dich.fileno())

        cursor.execute("""
            UPDATE YeuCauXacMinhDoanhNghiep
            SET TaiLieuMinhChung = ?
            OUTPUT INSERTED.YeuCauXacMinhID
            WHERE YeuCauXacMinhID = ? AND NhaTuyenDungID = ? AND TrangThai = 'CHO_DUYET'
        """, (duong_dan_tuong_doi, yeu_cau_id, nha_tuyen_dung_id))
        if len(cursor.fetchmany(2)) != 1:
            return jsonify({
                "success": False,
                "message": "Yêu cầu xác minh đã thay đổi, không thể cập nhật tài liệu."
            }), 409

        response = jsonify({
            "success": True,
            "message": "Đã tải lên tài liệu minh chứng.",
            "data": {
                "YeuCauXacMinhID": yeu_cau_id,
                "TaiLieuMinhChung": duong_dan_tuong_doi
            }
        })
        connection.commit()
        da_commit = True
        return response, 200

    except RequestEntityTooLarge:
        return jsonify({
            "success": False,
            "message": "Tài liệu hoặc dữ liệu upload vượt giới hạn cho phép (PDF tối đa 10 MiB)."
        }), 413

    except BadRequest:
        return jsonify({
            "success": False,
            "message": "Dữ liệu upload tài liệu không hợp lệ."
        }), 400

    except Exception as exc:
        if isinstance(exc, Error) and any(
            re.search(r"\b1205\b", str(arg)) for arg in exc.args
        ):
            return jsonify({
                "success": False,
                "message": "Yêu cầu xác minh đang được xử lý đồng thời, vui lòng thử lại."
            }), 409
        return jsonify({
            "success": False,
            "message": "Không thể tải lên tài liệu minh chứng. Vui lòng thử lại."
        }), 500

    finally:
        if connection and not da_commit:
            try:
                connection.rollback()
            except Exception:
                pass
        if file_moi_da_tao and not da_commit:
            try:
                kiem_tra_duong_dan_luu_tru()
                duong_dan_file.unlink(missing_ok=True)
            except Exception:
                current_app.logger.warning("Không thể dọn tài liệu xác minh vừa tạo sau khi xử lý thất bại.")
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


def _admin_verification_error(message, status):
    response = jsonify({"success": False, "message": message})
    response.headers["Cache-Control"] = "private, no-store"
    return response, status


def _open_verification_document(yeu_cau_id, relative_path):
    """Open only the uploaded PDF belonging to this request, without writing."""
    if relative_path is None or isinstance(relative_path, str) and not relative_path.strip():
        raise FileNotFoundError("Verification document missing")
    if not isinstance(relative_path, str) or any(
        ord(character) < 32 or character in '<>:"\\|?*' for character in relative_path
    ):
        raise ValueError("Invalid verification document path")
    parts = relative_path.split("/")
    windows_path = PureWindowsPath(relative_path)
    if (
        len(parts) != 3 or parts[0] != "company_verification"
        or parts[1] != str(yeu_cau_id)
        or any(part in ("", ".", "..") or part != part.rstrip(" .") for part in parts)
        or windows_path.is_absolute() or windows_path.drive or windows_path.is_reserved()
        or Path(parts[-1]).suffix.lower() != ".pdf"
    ):
        raise ValueError("Invalid verification document path")

    files_root = private_files_root()
    managed_root = files_root / "company_verification"
    request_root = managed_root / str(yeu_cau_id)
    document_path = files_root.joinpath(*parts)
    for directory in (files_root, managed_root, request_root):
        info = directory.lstat()
        if (
            not stat.S_ISDIR(info.st_mode)
            or getattr(info, "st_file_attributes", 0)
            & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
            or directory.resolve(strict=True) != directory
        ):
            raise ValueError("Invalid verification storage directory")
    info = document_path.lstat()
    if (
        not stat.S_ISREG(info.st_mode)
        or getattr(info, "st_file_attributes", 0)
        & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
        or document_path.resolve(strict=True) != document_path
    ):
        raise ValueError("Invalid verification document path")
    document_path.resolve(strict=True).relative_to(managed_root)

    handle = document_path.open("rb")
    try:
        opened_info = os.fstat(handle.fileno())
        if (
            not stat.S_ISREG(opened_info.st_mode)
            or not os.path.samestat(info, opened_info)
            or not 5 <= opened_info.st_size <= 10 * 1024 * 1024
            or handle.read(5) != b"%PDF-"
        ):
            raise ValueError("Invalid verification PDF")
        handle.seek(0)
        return handle
    except Exception:
        handle.close()
        raise


def _admin_verification_projection_sql():
    return """
        SELECT YC.YeuCauXacMinhID, YC.NhaTuyenDungID, YC.CongTyID,
               YC.TaiLieuMinhChung, YC.GhiChuNguoiGui, YC.TrangThai,
               YC.NgayGui, YC.AdminXuLyID, YC.NgayXuLy, YC.LyDoTuChoi,
               CT.CongTyID AS CongTyTonTaiID, CT.TenCongTy, CT.MaSoThue,
               CT.TrangThaiXacMinh AS TrangThaiCongTy,
               CT.DiaChi, CT.Website, CT.Email AS EmailCongTy,
               CT.SoDienThoai AS SoDienThoaiCongTy, CT.LinhVuc, CT.QuyMo,
               CT.NamThanhLap,
               NTD.NhaTuyenDungID AS NhaTuyenDungTonTaiID,
               NTD.HoTen AS NguoiGuiHoTen, TK.Email AS NguoiGuiEmail,
               TK.TrangThai AS TrangThaiNguoiGui, VT.TenVaiTro AS VaiTroNguoiGui,
               (SELECT COUNT_BIG(*) FROM dbo.YeuCauXacMinhDoanhNghiep AS KHAC
                WHERE KHAC.CongTyID = YC.CongTyID AND KHAC.TrangThai = 'CHO_DUYET'
                  AND KHAC.YeuCauXacMinhID <> YC.YeuCauXacMinhID) AS SoYeuCauChoKhac
        FROM dbo.YeuCauXacMinhDoanhNghiep AS YC
        LEFT JOIN dbo.CongTy AS CT ON CT.CongTyID = YC.CongTyID
        LEFT JOIN dbo.NhaTuyenDung AS NTD ON NTD.NhaTuyenDungID = YC.NhaTuyenDungID
        LEFT JOIN dbo.TaiKhoan AS TK ON TK.TaiKhoanID = NTD.TaiKhoanID
        LEFT JOIN dbo.VaiTro AS VT ON VT.VaiTroID = TK.VaiTroID
    """


def _admin_verification_payload(row):
    request_id = row["YeuCauXacMinhID"]
    if type(request_id) is not int or not 0 < request_id <= 2147483647:
        raise ValueError("Invalid verification request identifier")
    document_present = isinstance(row["TaiLieuMinhChung"], str) and bool(row["TaiLieuMinhChung"].strip())
    pending = row["TrangThai"] == "CHO_DUYET"
    processing_clean = all(row[field] is None for field in ("AdminXuLyID", "NgayXuLy", "LyDoTuChoi"))
    reason = None
    if not pending:
        reason = "Hồ sơ đã được xử lý hoặc không còn chờ duyệt."
    elif not processing_clean:
        reason = "Dữ liệu xử lý hồ sơ cần được đối chiếu trước khi tiếp tục."
    elif row["CongTyTonTaiID"] != row["CongTyID"] or row["NhaTuyenDungTonTaiID"] != row["NhaTuyenDungID"]:
        reason = "Liên kết công ty hoặc người gửi hồ sơ không hợp lệ."
    elif row["TrangThaiCongTy"] != "CHO_XAC_MINH":
        reason = "Công ty không còn ở trạng thái chờ xác minh."
    elif any(not isinstance(row[field], str) or not row[field].strip() for field in ("TenCongTy", "MaSoThue")):
        reason = "Tên công ty hoặc mã số thuế chưa hợp lệ."
    elif row["TrangThaiNguoiGui"] != "HOAT_DONG" or row["VaiTroNguoiGui"] != "NhaTuyenDung":
        reason = "Tài khoản người gửi không còn đủ điều kiện xác minh."
    elif row["SoYeuCauChoKhac"] != 0:
        reason = "Có nhiều hồ sơ đang chờ cho công ty này. Cần đối chiếu trước khi phê duyệt."
    elif not document_present:
        reason = "Hồ sơ chưa có tài liệu minh chứng."

    public_fields = (
        "YeuCauXacMinhID", "NhaTuyenDungID", "CongTyID", "TenCongTy", "MaSoThue",
        "TrangThai", "TrangThaiCongTy", "NguoiGuiHoTen", "NguoiGuiEmail",
        "GhiChuNguoiGui", "LyDoTuChoi", "AdminXuLyID", "DiaChi", "Website",
        "EmailCongTy", "SoDienThoaiCongTy", "LinhVuc", "QuyMo", "NamThanhLap",
    )
    data = {field: row[field] for field in public_fields}
    for field in ("NgayGui", "NgayXuLy"):
        # Both request defaults and new decisions use SYSUTCDATETIME().
        data[field] = to_utc_iso(row[field]) if row[field] is not None else None
    data.update({
        "CoTaiLieu": document_present,
        "TaiLieuURL": f"/admin/yeu-cau-xac-minh/{request_id}/tai-lieu" if document_present else None,
        "CoTheDuyet": reason is None,
        "CoTheTuChoi": pending and processing_clean,
        "LyDoKhongTheDuyet": reason,
    })
    return data


def _admin_read_verification_requests(yeu_cau_id=None):
    if yeu_cau_id is not None and not 0 < yeu_cau_id <= 2147483647:
        return _admin_verification_error("Mã hồ sơ xác minh không hợp lệ.", 400)
    status_filter = request.args.get("TrangThai")
    if status_filter is not None and status_filter not in ("CHO_DUYET", "DA_DUYET", "TU_CHOI"):
        return _admin_verification_error("Trạng thái hồ sơ xác minh không hợp lệ.", 400)
    connection = cursor = None
    failed = False
    data = []
    try:
        connection = get_connection()
        connection.autocommit = False
        cursor = connection.cursor()
        sql = _admin_verification_projection_sql()
        parameters = []
        predicates = []
        if yeu_cau_id is not None:
            predicates.append("YC.YeuCauXacMinhID = ?")
            parameters.append(yeu_cau_id)
        if status_filter is not None:
            predicates.append("YC.TrangThai = ?")
            parameters.append(status_filter)
        if predicates:
            sql += " WHERE " + " AND ".join(predicates)
        sql += " ORDER BY YC.YeuCauXacMinhID DESC"
        cursor.execute(sql, tuple(parameters))
        columns = [column[0] for column in cursor.description]
        rows = cursor.fetchall()
        if yeu_cau_id is not None and len(rows) > 1:
            raise ValueError("Duplicate verification request")
        data = [_admin_verification_payload(dict(zip(columns, row))) for row in rows]
    except Exception:
        failed = True
    finally:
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
        return _admin_verification_error("Không thể tải hồ sơ xác minh doanh nghiệp. Vui lòng thử lại.", 500)
    if yeu_cau_id is not None and not data:
        return _admin_verification_error("Không tìm thấy hồ sơ xác minh doanh nghiệp.", 404)
    payload = {"success": True, "data": data[0] if yeu_cau_id is not None else data}
    if yeu_cau_id is None:
        payload["total"] = len(data)
    response = jsonify(payload)
    response.headers["Cache-Control"] = "private, no-store"
    return response, 200


@cong_ty_bp.route("/admin/yeu-cau-xac-minh", methods=["GET"])
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("Admin")
def admin_danh_sach_yeu_cau_xac_minh():
    return _admin_read_verification_requests()


@cong_ty_bp.route("/admin/yeu-cau-xac-minh/<int:yeu_cau_id>", methods=["GET"])
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("Admin")
def admin_chi_tiet_yeu_cau_xac_minh(yeu_cau_id):
    return _admin_read_verification_requests(yeu_cau_id)


def _admin_process_verification(yeu_cau_id, approve):
    connection = cursor = None
    committed = False
    document = None
    try:
        account_id = request.user.get("TaiKhoanID")
        if type(account_id) is not int or not 0 < account_id <= 2147483647:
            return _admin_verification_error("Thông tin tài khoản không hợp lệ.", 401)
        if not 0 < yeu_cau_id <= 2147483647:
            return _admin_verification_error("Mã hồ sơ xác minh không hợp lệ.", 400)
        body = request.get_json(silent=True)
        if not isinstance(body, dict) or set(body) != (set() if approve else {"LyDoTuChoi"}):
            return _admin_verification_error("Dữ liệu phê duyệt hoặc từ chối không hợp lệ.", 400)
        rejection_reason = None
        if not approve:
            rejection_reason = body["LyDoTuChoi"]
            if not isinstance(rejection_reason, str) or not rejection_reason.strip():
                return _admin_verification_error("Vui lòng nhập lý do từ chối xác minh.", 400)
            rejection_reason = rejection_reason.strip()
            try:
                length = len(rejection_reason.encode("utf-16-le")) // 2
            except UnicodeEncodeError:
                return _admin_verification_error("Lý do từ chối chứa ký tự không hợp lệ.", 400)
            if length > 1000:
                return _admin_verification_error("Lý do từ chối không được vượt quá 1000 đơn vị UTF-16.", 400)

        connection = get_connection()
        connection.autocommit = False
        cursor = connection.cursor()
        # Keep the current account/role stable through the decision transaction.
        cursor.execute("""
            SELECT TK.TrangThai, VT.TenVaiTro
            FROM dbo.TaiKhoan AS TK WITH (HOLDLOCK)
            INNER JOIN dbo.VaiTro AS VT WITH (HOLDLOCK) ON VT.VaiTroID = TK.VaiTroID
            WHERE TK.TaiKhoanID = ?
        """, (account_id,))
        actor = cursor.fetchmany(2)
        if len(actor) != 1 or actor[0][0] != "HOAT_DONG" or actor[0][1] != "Admin":
            return _admin_verification_error("Tài khoản không có quyền xử lý xác minh doanh nghiệp.", 403)

        # Initial identity lookup holds no update lock; onboarding serializes on NTD first.
        cursor.execute("""
            SELECT NhaTuyenDungID, CongTyID
            FROM dbo.YeuCauXacMinhDoanhNghiep WHERE YeuCauXacMinhID = ?
        """, (yeu_cau_id,))
        initial = cursor.fetchmany(2)
        if not initial:
            return _admin_verification_error("Không tìm thấy hồ sơ xác minh doanh nghiệp.", 404)
        if len(initial) != 1:
            return _admin_verification_error("Dữ liệu hồ sơ xác minh không hợp lệ.", 409)
        recruiter_id, company_id = initial[0]
        if any(type(value) is not int or not 0 < value <= 2147483647 for value in (recruiter_id, company_id)):
            return _admin_verification_error("Liên kết hồ sơ xác minh không hợp lệ.", 409)
        cursor.execute("""
            SELECT NhaTuyenDungID, TaiKhoanID
            FROM dbo.NhaTuyenDung WITH (UPDLOCK, HOLDLOCK)
            WHERE NhaTuyenDungID = ?
        """, (recruiter_id,))
        recruiters = cursor.fetchmany(2)
        if len(recruiters) != 1:
            return _admin_verification_error("Hồ sơ nhà tuyển dụng không hợp lệ.", 409)
        sender_account_id = recruiters[0][1]
        cursor.execute("""
            SELECT CongTyID FROM dbo.NhaTuyenDung_CongTy WITH (UPDLOCK, HOLDLOCK)
            WHERE NhaTuyenDungID = ?
        """, (recruiter_id,))
        existing_memberships = cursor.fetchmany(2)
        cursor.execute("""
            SELECT YeuCauThamGiaID FROM dbo.YeuCauThamGiaCongTy WITH (UPDLOCK, HOLDLOCK)
            WHERE NhaTuyenDungID = ? AND TrangThai = 'CHO_DUYET'
        """, (recruiter_id,))
        pending_joins = cursor.fetchmany(2)
        cursor.execute("""
            SELECT YeuCauXacMinhID, NhaTuyenDungID, CongTyID, TrangThai,
                   TaiLieuMinhChung, AdminXuLyID, NgayXuLy, LyDoTuChoi
            FROM dbo.YeuCauXacMinhDoanhNghiep WITH (UPDLOCK, HOLDLOCK)
            WHERE YeuCauXacMinhID = ?
        """, (yeu_cau_id,))
        requests = cursor.fetchmany(2)
        if not requests:
            return _admin_verification_error("Không tìm thấy hồ sơ xác minh doanh nghiệp.", 404)
        if len(requests) != 1:
            return _admin_verification_error("Dữ liệu hồ sơ xác minh không hợp lệ.", 409)
        verification = requests[0]
        if (
            verification[1] != recruiter_id or verification[2] != company_id
            or verification[3] != "CHO_DUYET" or any(value is not None for value in verification[5:8])
        ):
            return _admin_verification_error("Hồ sơ đã được xử lý hoặc đã thay đổi. Vui lòng tải lại.", 409)
        cursor.execute("""
            SELECT CongTyID, TrangThaiXacMinh, TenCongTy, MaSoThue
            FROM dbo.CongTy WITH (UPDLOCK, HOLDLOCK) WHERE CongTyID = ?
        """, (company_id,))
        companies = cursor.fetchmany(2)
        if len(companies) != 1 or companies[0][1] not in ("CHO_XAC_MINH", "DA_XAC_MINH", "TU_CHOI"):
            return _admin_verification_error("Hồ sơ công ty không hợp lệ.", 409)
        company = companies[0]
        cursor.execute("""
            SELECT YeuCauXacMinhID FROM dbo.YeuCauXacMinhDoanhNghiep WITH (UPDLOCK, HOLDLOCK)
            WHERE CongTyID = ? AND TrangThai = 'CHO_DUYET' AND YeuCauXacMinhID <> ?
        """, (company_id, yeu_cau_id))
        other_pending = cursor.fetchmany(2)

        if approve:
            if company[1] != "CHO_XAC_MINH" or any(not isinstance(value, str) or not value.strip() for value in company[2:4]):
                return _admin_verification_error("Công ty không còn đủ điều kiện phê duyệt xác minh.", 409)
            if other_pending:
                return _admin_verification_error("Có nhiều hồ sơ đang chờ cho công ty này. Cần đối chiếu và xử lý hồ sơ trùng trước.", 409)
            if existing_memberships or pending_joins:
                return _admin_verification_error("Người gửi đã có liên kết công ty hoặc yêu cầu tham gia đang chờ. Vui lòng đối chiếu lại.", 409)
            cursor.execute("""
                SELECT TK.TrangThai, VT.TenVaiTro
                FROM dbo.TaiKhoan AS TK WITH (HOLDLOCK)
                INNER JOIN dbo.VaiTro AS VT WITH (HOLDLOCK) ON VT.VaiTroID = TK.VaiTroID
                WHERE TK.TaiKhoanID = ?
            """, (sender_account_id,))
            senders = cursor.fetchmany(2)
            if len(senders) != 1 or senders[0][0] != "HOAT_DONG" or senders[0][1] != "NhaTuyenDung":
                return _admin_verification_error("Tài khoản người gửi không còn đủ điều kiện xác minh.", 409)
            cursor.execute("""
                SELECT NhaTuyenDungID FROM dbo.NhaTuyenDung_CongTy WITH (UPDLOCK, HOLDLOCK)
                WHERE CongTyID = ?
            """, (company_id,))
            if cursor.fetchmany(2):
                return _admin_verification_error("Công ty đã có thành viên. Cần đối chiếu trước khi phê duyệt.", 409)
            try:
                document = _open_verification_document(yeu_cau_id, verification[4])
            except (FileNotFoundError, NotADirectoryError):
                return _admin_verification_error("Hồ sơ chưa có tài liệu minh chứng hoặc tài liệu không còn tồn tại.", 409)
            except (ValueError, RuntimeError):
                return _admin_verification_error("Tài liệu minh chứng không hợp lệ. Vui lòng kiểm tra lại hồ sơ.", 409)

            cursor.execute("""
                UPDATE dbo.CongTy SET TrangThaiXacMinh = 'DA_XAC_MINH'
                WHERE CongTyID = ? AND TrangThaiXacMinh = 'CHO_XAC_MINH'
            """, (company_id,))
            if cursor.rowcount != 1:
                return _admin_verification_error("Trạng thái công ty đã thay đổi. Vui lòng tải lại.", 409)
            cursor.execute("""
                INSERT INTO dbo.NhaTuyenDung_CongTy (NhaTuyenDungID, CongTyID, LaQuanTriVien)
                VALUES (?, ?, 1)
            """, (recruiter_id, company_id))
            if cursor.rowcount != 1:
                raise ValueError("Unexpected verification membership row count")
        elif company[1] == "CHO_XAC_MINH" and not other_pending:
            # Other applicants retain their pending company and documents unchanged.
            cursor.execute("""
                UPDATE dbo.CongTy SET TrangThaiXacMinh = 'TU_CHOI'
                WHERE CongTyID = ? AND TrangThaiXacMinh = 'CHO_XAC_MINH'
            """, (company_id,))
            if cursor.rowcount != 1:
                return _admin_verification_error("Trạng thái công ty đã thay đổi. Vui lòng tải lại.", 409)

        new_status = "DA_DUYET" if approve else "TU_CHOI"
        cursor.execute("""
            UPDATE dbo.YeuCauXacMinhDoanhNghiep
            SET TrangThai = ?, AdminXuLyID = ?, NgayXuLy = SYSUTCDATETIME(), LyDoTuChoi = ?
            WHERE YeuCauXacMinhID = ? AND NhaTuyenDungID = ? AND CongTyID = ?
                AND TrangThai = 'CHO_DUYET' AND AdminXuLyID IS NULL
                AND NgayXuLy IS NULL AND LyDoTuChoi IS NULL
        """, (new_status, account_id, rejection_reason, yeu_cau_id, recruiter_id, company_id))
        if cursor.rowcount != 1:
            return _admin_verification_error("Hồ sơ đã thay đổi hoặc đã được xử lý. Vui lòng tải lại.", 409)

        response = jsonify({
            "success": True,
            "message": "Đã phê duyệt xác minh doanh nghiệp." if approve else "Đã từ chối xác minh doanh nghiệp.",
            "data": {"YeuCauXacMinhID": yeu_cau_id, "CongTyID": company_id,
                     "NhaTuyenDungID": recruiter_id, "TrangThai": new_status,
                     "LyDoTuChoi": rejection_reason},
        })
        response.headers["Cache-Control"] = "private, no-store"
        connection.commit()
        committed = True
        return response, 200
    except Exception as exc:
        if any(re.search(r"\b(?:1205|1222|2601|2627)\b", str(arg)) for arg in exc.args):
            return _admin_verification_error("Hồ sơ đang được xử lý đồng thời hoặc có liên kết trùng. Vui lòng tải lại.", 409)
        return _admin_verification_error("Không thể xử lý hồ sơ xác minh doanh nghiệp. Vui lòng thử lại.", 500)
    finally:
        if document is not None:
            try:
                document.close()
            except Exception:
                pass
        if connection is not None and not committed:
            try:
                connection.rollback()
            except Exception:
                pass
        for resource in (cursor, connection):
            if resource is not None:
                try:
                    resource.close()
                except Exception:
                    pass


@cong_ty_bp.route("/admin/yeu-cau-xac-minh/<int:yeu_cau_id>/duyet", methods=["POST"])
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("Admin")
def admin_duyet_yeu_cau_xac_minh(yeu_cau_id):
    return _admin_process_verification(yeu_cau_id, approve=True)


@cong_ty_bp.route("/admin/yeu-cau-xac-minh/<int:yeu_cau_id>/tu-choi", methods=["POST"])
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("Admin")
def admin_tu_choi_yeu_cau_xac_minh(yeu_cau_id):
    return _admin_process_verification(yeu_cau_id, approve=False)


@cong_ty_bp.route("/admin/yeu-cau-xac-minh/<int:yeu_cau_id>/tai-lieu", methods=["GET"])
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("Admin")
def admin_xem_tai_lieu_xac_minh_doanh_nghiep(yeu_cau_id):
    connection = cursor = document = None
    handed_to_response = False
    try:
        account_id = request.user.get("TaiKhoanID")
        if type(account_id) is not int or not 0 < account_id <= 2147483647:
            return _admin_verification_error("Thông tin tài khoản không hợp lệ.", 401)
        if not 0 < yeu_cau_id <= 2147483647:
            return _admin_verification_error("Mã hồ sơ xác minh không hợp lệ.", 400)
        connection = get_connection()
        connection.autocommit = False
        cursor = connection.cursor()
        cursor.execute("""
            SELECT YeuCauXacMinhID, TaiLieuMinhChung, TrangThai, CongTyID, NhaTuyenDungID
            FROM dbo.YeuCauXacMinhDoanhNghiep
            WHERE YeuCauXacMinhID = ?
        """, (yeu_cau_id,))
        rows = cursor.fetchmany(2)
        if not rows:
            return _admin_verification_error("Không tìm thấy hồ sơ xác minh doanh nghiệp.", 404)
        if len(rows) != 1 or rows[0][2] not in ("CHO_DUYET", "DA_DUYET", "TU_CHOI"):
            return _admin_verification_error("Dữ liệu hồ sơ xác minh doanh nghiệp không hợp lệ.", 409)
        document = _open_verification_document(yeu_cau_id, rows[0][1])
        # End the read-only transaction before handing a private file to send_file.
        connection.rollback()
        response = send_file(
            document, mimetype="application/pdf", as_attachment=False,
            download_name=f"tai-lieu-minh-chung-{yeu_cau_id}.pdf",
            conditional=False, etag=False, max_age=0,
        )
        response.content_length = os.fstat(document.fileno()).st_size
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.call_on_close(document.close)
        handed_to_response = True
        return response, 200
    except (FileNotFoundError, NotADirectoryError):
        return _admin_verification_error("Không tìm thấy tài liệu minh chứng trên hệ thống.", 404)
    except (ValueError, RuntimeError):
        return _admin_verification_error("Đường dẫn hoặc tài liệu minh chứng không hợp lệ.", 409)
    except Exception:
        return _admin_verification_error("Không thể xem tài liệu minh chứng. Vui lòng thử lại.", 500)
    finally:
        if document is not None and not handed_to_response:
            try:
                document.close()
            except Exception:
                pass
        if connection is not None:
            try:
                connection.rollback()
            except Exception:
                pass
        for resource in (cursor, connection):
            if resource is not None:
                try:
                    resource.close()
                except Exception:
                    pass
