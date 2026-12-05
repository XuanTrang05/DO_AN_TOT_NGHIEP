from flask import Blueprint, jsonify, request

from app.database import get_connection
from app.auth_middleware import (
    yeu_cau_dang_nhap,
    yeu_cau_vai_tro
)


# =========================================================
# BLUEPRINT
# =========================================================

lich_su_ung_tuyen_bp = Blueprint(
    "lich_su_ung_tuyen",
    __name__
)


# =========================================================
# HÀM CHUYỂN ROW -> DICT
# =========================================================

def _rows_to_dict(cursor, rows):

    columns = [
        column[0]
        for column in cursor.description
    ]

    data = []

    for row in rows:

        item = {}

        for i, column in enumerate(columns):

            value = row[i]

            if hasattr(value, "isoformat"):
                value = value.isoformat()

            item[column] = value

        data.append(item)

    return data


# =========================================================
# GET - LỊCH SỬ ỨNG TUYỂN CỦA ỨNG VIÊN ĐANG ĐĂNG NHẬP
#
# Có thể gọi:
#   GET /lich-su-ung-tuyen
#
# Hoặc lọc theo một đơn:
#   GET /lich-su-ung-tuyen?DonUngTuyenID=3
# =========================================================

@lich_su_ung_tuyen_bp.route(
    "/lich-su-ung-tuyen",
    methods=["GET"]
)
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("UngVien")
def danh_sach_lich_su_ung_tuyen():

    connection = None
    cursor = None

    try:
        tai_khoan_id = request.user["TaiKhoanID"]

        don_ung_tuyen_id = request.args.get(
            "DonUngTuyenID"
        )

        if don_ung_tuyen_id is not None:

            try:
                don_ung_tuyen_id = int(
                    don_ung_tuyen_id
                )
            except (TypeError, ValueError):
                return jsonify({
                    "success": False,
                    "message":
                        "DonUngTuyenID phải là số nguyên."
                }), 400

        connection = get_connection()
        cursor = connection.cursor()

        sql = """
            SELECT
                LS.LichSuID,
                LS.DonUngTuyenID,

                DUT.ViecLamID,
                VL.TieuDe,
                CT.TenCongTy,

                DUT.UngVienID,
                UV.HoTen,

                LS.TrangThaiCu,
                LS.TrangThaiMoi,
                LS.GhiChu,
                LS.ThoiGian

            FROM LichSuUngTuyen LS

            INNER JOIN DonUngTuyen DUT
                ON LS.DonUngTuyenID = DUT.DonUngTuyenID

            INNER JOIN ViecLam VL
                ON DUT.ViecLamID = VL.ViecLamID

            LEFT JOIN CongTy CT
                ON VL.CongTyID = CT.CongTyID

            INNER JOIN UngVien UV
                ON DUT.UngVienID = UV.UngVienID

            WHERE
                UV.TaiKhoanID = ?
        """

        params = [
            tai_khoan_id
        ]

        if don_ung_tuyen_id is not None:

            sql += """
                AND DUT.DonUngTuyenID = ?
            """

            params.append(
                don_ung_tuyen_id
            )

        sql += """
            ORDER BY
                LS.ThoiGian ASC,
                LS.LichSuID ASC
        """

        cursor.execute(
            sql,
            tuple(params)
        )

        rows = cursor.fetchall()

        data = _rows_to_dict(
            cursor,
            rows
        )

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
# GET - LỊCH SỬ CỦA MỘT ĐƠN ỨNG TUYỂN
#
# Ví dụ:
#   GET /lich-su-ung-tuyen/3
#
# Chỉ ứng viên sở hữu đơn đó mới xem được.
# =========================================================

@lich_su_ung_tuyen_bp.route(
    "/lich-su-ung-tuyen/<int:don_ung_tuyen_id>",
    methods=["GET"]
)
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("UngVien")
def lich_su_theo_don(don_ung_tuyen_id):

    connection = None
    cursor = None

    try:
        tai_khoan_id = request.user["TaiKhoanID"]

        connection = get_connection()
        cursor = connection.cursor()

        # -------------------------------------------------
        # 1. Kiểm tra đơn có thuộc ứng viên hiện tại không
        # -------------------------------------------------

        cursor.execute("""
            SELECT
                DUT.DonUngTuyenID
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
                    "bạn không có quyền xem lịch sử của đơn này."
            }), 404

        # -------------------------------------------------
        # 2. Lấy lịch sử theo thời gian tăng dần
        # -------------------------------------------------

        cursor.execute("""
            SELECT
                LS.LichSuID,
                LS.DonUngTuyenID,

                DUT.ViecLamID,
                VL.TieuDe,
                CT.TenCongTy,

                DUT.UngVienID,
                UV.HoTen,

                LS.TrangThaiCu,
                LS.TrangThaiMoi,
                LS.GhiChu,
                LS.ThoiGian

            FROM LichSuUngTuyen LS

            INNER JOIN DonUngTuyen DUT
                ON LS.DonUngTuyenID = DUT.DonUngTuyenID

            INNER JOIN ViecLam VL
                ON DUT.ViecLamID = VL.ViecLamID

            LEFT JOIN CongTy CT
                ON VL.CongTyID = CT.CongTyID

            INNER JOIN UngVien UV
                ON DUT.UngVienID = UV.UngVienID

            WHERE
                LS.DonUngTuyenID = ?
                AND UV.TaiKhoanID = ?

            ORDER BY
                LS.ThoiGian ASC,
                LS.LichSuID ASC
        """, (
            don_ung_tuyen_id,
            tai_khoan_id
        ))

        rows = cursor.fetchall()

        data = _rows_to_dict(
            cursor,
            rows
        )

        return jsonify({
            "success": True,
            "DonUngTuyenID": don_ung_tuyen_id,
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
