from flask import Blueprint, jsonify, request, render_template

from app.database import get_connection
from app.services.job_expiry_service import business_date

from app.auth_middleware import (
    yeu_cau_dang_nhap,
    yeu_cau_vai_tro
)


viec_lam_da_luu_bp = Blueprint(
    "viec_lam_da_luu",
    __name__
)


def _lay_ung_vien_id(
    cursor,
    tai_khoan_id
):

    cursor.execute(
        """
        SELECT
            UngVienID
        FROM UngVien
        WHERE TaiKhoanID = ?
        """,
        (
            tai_khoan_id,
        )
    )

    row = cursor.fetchone()

    if not row:
        return None

    return row[0]


# =========================================================
# TRANG VIEC LAM DA LUU
# =========================================================

@viec_lam_da_luu_bp.route(
    "/viec-lam-da-luu-page",
    methods=["GET"]
)
def trang_viec_lam_da_luu():

    return render_template(
        "viec_lam_da_luu/index.html"
    )


# =========================================================
# GET - DANH SACH VIEC LAM DA LUU CUA UNG VIEN DANG LOGIN
# =========================================================

@viec_lam_da_luu_bp.route(
    "/viec-lam-da-luu",
    methods=["GET"]
)
@yeu_cau_dang_nhap
@yeu_cau_vai_tro(
    "UngVien"
)
def danh_sach_viec_lam_da_luu():
    return _doc_viec_lam_da_luu()


@viec_lam_da_luu_bp.route(
    "/viec-lam-da-luu/<int:viec_lam_id>", methods=["GET"]
)
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("UngVien")
def chi_tiet_viec_lam_da_luu(viec_lam_id):
    """Read the current posting by ID, only while saved by this candidate."""
    return _doc_viec_lam_da_luu(viec_lam_id)


def _doc_viec_lam_da_luu(viec_lam_id=None):
    """One live SELECT contract for list/detail; never persist expiry/notices."""
    connection = None
    cursor = None
    read_failed = False
    payload = None
    status = 200
    try:
        connection = get_connection()
        connection.autocommit = False
        cursor = connection.cursor()
        ung_vien_id = _lay_ung_vien_id(cursor, request.user["TaiKhoanID"])
        if not ung_vien_id:
            payload = {"success": False, "message": "Không tìm thấy hồ sơ ứng viên."}
            status = 404
        else:
            # Only a fixed fragment varies; both IDs are bound parameters.
            detail_filter = "AND VLDL.ViecLamID = ?" if viec_lam_id is not None else ""
            parameters = ((ung_vien_id, viec_lam_id) if viec_lam_id is not None
                          else (ung_vien_id,))
            cursor.execute(f"""
                SELECT
                    VLDL.UngVienID,
                    UV.HoTen,
                    VLDL.ViecLamID,
                    VL.NguoiDangID,
                    VL.TieuDe,
                    VL.MoTa,
                    VL.YeuCau,
                    VL.QuyenLoi,
                    VL.DiaDiem,
                    VL.DiaDiemID,
                    VL.HinhThucLamViec,
                    VL.MucLuongMin,
                    VL.MucLuongMax,
                    VL.MucLuongHienThi,
                    VL.KinhNghiemToiThieu,
                    VL.TrinhDoToiThieu,
                    VL.SoLuongTuyen,
                    VL.NgayDang,
                    VL.HanUngTuyen,
                    VL.TrangThai,
                    VL.CongTyID,
                    CT.TenCongTy,
                    CT.TrangThaiXacMinh,
                    NTD.HoTen AS TenNguoiDang,
                    VL.NganhNgheID,
                    NN.TenNganh,
                    VLDL.NgayLuu
                FROM ViecLamDaLuu VLDL
                INNER JOIN UngVien UV ON VLDL.UngVienID = UV.UngVienID
                INNER JOIN ViecLam VL ON VLDL.ViecLamID = VL.ViecLamID
                LEFT JOIN CongTy CT ON VL.CongTyID = CT.CongTyID
                LEFT JOIN NhaTuyenDung NTD ON VL.NguoiDangID = NTD.NhaTuyenDungID
                LEFT JOIN NganhNghe NN ON VL.NganhNgheID = NN.NganhNgheID
                WHERE VLDL.UngVienID = ?
                    {detail_filter}
                ORDER BY VLDL.NgayLuu DESC, VLDL.ViecLamID DESC
            """, parameters)
            columns = [column[0] for column in cursor.description]
            rows = cursor.fetchall()
            today = business_date().isoformat()
            data = []
            for row in rows:
                item = {}
                for column, value in zip(columns, row):
                    item[column] = value.isoformat() if hasattr(value, "isoformat") else value
                # Keep stored status, derive deadline-aware display in memory.
                effective_status = item.get("TrangThai")
                deadline = item.get("HanUngTuyen")
                if (effective_status in ("DANG_TUYEN", "TAM_DUNG")
                        and deadline and deadline[:10] < today):
                    effective_status = "HET_HAN"
                item["TrangThaiHienThi"] = effective_status
                item["CoTheUngTuyen"] = effective_status == "DANG_TUYEN"
                data.append(item)
            if viec_lam_id is not None:
                if data:
                    payload = {"success": True, "data": data[0]}
                else:
                    payload = {"success": False, "message": "Không tìm thấy việc làm đã lưu."}
                    status = 404
            else:
                payload = {"success": True, "total": len(data), "data": data}
    except Exception:
        read_failed = True
    finally:
        if connection is not None:
            try:
                connection.rollback()
            except Exception:
                read_failed = True
        for resource in (cursor, connection):
            if resource is not None:
                try:
                    resource.close()
                except Exception:
                    read_failed = True
    if read_failed:
        payload = {"success": False, "message": "Không thể tải việc làm đã lưu. Vui lòng thử lại."}
        status = 500
    response = jsonify(payload)
    response.headers["Cache-Control"] = "no-store"
    return response, status


# =========================================================
# POST - LUU VIEC LAM
# =========================================================

@viec_lam_da_luu_bp.route(
    "/viec-lam-da-luu/<int:viec_lam_id>",
    methods=["POST"]
)
@yeu_cau_dang_nhap
@yeu_cau_vai_tro(
    "UngVien"
)
def luu_viec_lam(
    viec_lam_id
):

    connection = None
    cursor = None

    try:

        tai_khoan_id = (
            request.user[
                "TaiKhoanID"
            ]
        )

        connection = get_connection()
        cursor = connection.cursor()

        ung_vien_id = (
            _lay_ung_vien_id(
                cursor,
                tai_khoan_id
            )
        )

        if not ung_vien_id:

            return jsonify({
                "success": False,
                "message":
                    "Kh\u00f4ng t\u00ecm th\u1ea5y h\u1ed3 s\u01a1 \u1ee9ng vi\u00ean."
            }), 404


        cursor.execute(
            """
            SELECT
                ViecLamID
            FROM ViecLam
            WHERE ViecLamID = ?
            """,
            (
                viec_lam_id,
            )
        )

        if not cursor.fetchone():

            return jsonify({
                "success": False,
                "message":
                    "Vi\u1ec7c l\u00e0m kh\u00f4ng t\u1ed3n t\u1ea1i."
            }), 404


        cursor.execute(
            """
            SELECT
                UngVienID
            FROM ViecLamDaLuu
            WHERE
                UngVienID = ?
                AND ViecLamID = ?
            """,
            (
                ung_vien_id,
                viec_lam_id
            )
        )

        if cursor.fetchone():

            return jsonify({
                "success": True,
                "message":
                    "Vi\u1ec7c l\u00e0m \u0111\u00e3 \u0111\u01b0\u1ee3c l\u01b0u tr\u01b0\u1edbc \u0111\u00f3.",
                "data": {
                    "ViecLamID":
                        viec_lam_id,
                    "DaLuu":
                        True
                }
            }), 200


        cursor.execute(
            """
            INSERT INTO ViecLamDaLuu
            (
                UngVienID,
                ViecLamID,
                NgayLuu
            )
            VALUES
            (
                ?,
                ?,
                SYSDATETIME()
            )
            """,
            (
                ung_vien_id,
                viec_lam_id
            )
        )

        connection.commit()


        return jsonify({
            "success": True,
            "message":
                "\u0110\u00e3 l\u01b0u vi\u1ec7c l\u00e0m.",
            "data": {
                "ViecLamID":
                    viec_lam_id,
                "DaLuu":
                    True
            }
        }), 201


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
# DELETE - BO LUU VIEC LAM
# =========================================================

@viec_lam_da_luu_bp.route(
    "/viec-lam-da-luu/<int:viec_lam_id>",
    methods=["DELETE"]
)
@yeu_cau_dang_nhap
@yeu_cau_vai_tro(
    "UngVien"
)
def bo_luu_viec_lam(
    viec_lam_id
):

    connection = None
    cursor = None

    try:

        tai_khoan_id = (
            request.user[
                "TaiKhoanID"
            ]
        )

        connection = get_connection()
        cursor = connection.cursor()

        ung_vien_id = (
            _lay_ung_vien_id(
                cursor,
                tai_khoan_id
            )
        )

        if not ung_vien_id:

            return jsonify({
                "success": False,
                "message":
                    "Kh\u00f4ng t\u00ecm th\u1ea5y h\u1ed3 s\u01a1 \u1ee9ng vi\u00ean."
            }), 404


        cursor.execute(
            """
            DELETE FROM ViecLamDaLuu
            WHERE
                UngVienID = ?
                AND ViecLamID = ?
            """,
            (
                ung_vien_id,
                viec_lam_id
            )
        )

        connection.commit()


        return jsonify({
            "success": True,
            "message":
                "\u0110\u00e3 b\u1ecf l\u01b0u vi\u1ec7c l\u00e0m.",
            "data": {
                "ViecLamID":
                    viec_lam_id,
                "DaLuu":
                    False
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
