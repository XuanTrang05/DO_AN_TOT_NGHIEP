from flask import Blueprint, jsonify, request, render_template

from app.database import get_connection
from app.utils.datetime_utils import serialize_datetime
from app.auth_middleware import yeu_cau_dang_nhap


thong_bao_bp = Blueprint(
    "thong_bao",
    __name__
)


# =========================================================
# TRANG THONG BAO - UNG VIEN
# =========================================================

@thong_bao_bp.route(
    "/thong-bao-page",
    methods=["GET"]
)
def trang_thong_bao():
    return render_template(
        "thong_bao/dashboard.html"
    )


@thong_bao_bp.route(
    "/nha-tuyen-dung/thong-bao-page",
    methods=["GET"]
)
def trang_thong_bao_nha_tuyen_dung():
    return render_template("nha_tuyen_dung/thong_bao.html")



# =========================================================
# GET - DANH SACH THONG BAO CUA TAI KHOAN DANG DANG NHAP
# =========================================================

@thong_bao_bp.route(
    "/thong-bao",
    methods=["GET"]
)
@yeu_cau_dang_nhap
def danh_sach_thong_bao():

    # Reading the inbox never creates deadline notices or marks items read.
    chi_doc_values = request.args.getlist("chi_doc")
    if "chi_doc" in request.args and chi_doc_values != ["1"]:
        return jsonify({
            "success": False,
            "message": "Tham số chi_doc chỉ chấp nhận một giá trị 1."
        }), 400

    connection = None
    cursor = None
    read_failed = False
    response = None

    try:
        tai_khoan_id = request.user["TaiKhoanID"]

        connection = get_connection()
        connection.autocommit = False
        cursor = connection.cursor()

        cursor.execute("""
            SELECT
                ThongBaoID,
                TieuDe,
                NoiDung,
                LoaiThongBao,
                LienKet,
                DaDoc,
                NgayTao
            FROM ThongBao
            WHERE TaiKhoanID = ?
            ORDER BY
                NgayTao DESC,
                ThongBaoID DESC
        """, (
            tai_khoan_id,
        ))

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

        response = jsonify({
            "success": True,
            "total": len(data),
            "data": data
        })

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
        return jsonify({
            "success": False,
            "message": "Không thể tải danh sách thông báo. Vui lòng thử lại."
        }), 500
    return response, 200


# =========================================================
# GET - TONG SO THONG BAO CHUA DOC
# =========================================================

@thong_bao_bp.route(
    "/thong-bao/chua-doc/tong",
    methods=["GET"]
)
@yeu_cau_dang_nhap
def tong_thong_bao_chua_doc():

    chi_doc_values = request.args.getlist("chi_doc")
    if "chi_doc" in request.args and chi_doc_values != ["1"]:
        return jsonify({
            "success": False,
            "message": "Tham số chi_doc chỉ chấp nhận một giá trị 1."
        }), 400

    connection = None
    cursor = None
    read_failed = False
    response = None

    try:
        tai_khoan_id = request.user["TaiKhoanID"]

        connection = get_connection()
        connection.autocommit = False
        cursor = connection.cursor()

        cursor.execute("""
            SELECT COUNT(*)
            FROM ThongBao
            WHERE
                TaiKhoanID = ?
                AND DaDoc = 0
        """, (
            tai_khoan_id,
        ))

        total = cursor.fetchone()[0]

        response = jsonify({
            "success": True,
            "total": total
        })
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
        return jsonify({
            "success": False,
            "message": "Không thể tải số thông báo chưa đọc. Vui lòng thử lại."
        }), 500
    return response, 200


# =========================================================
# PUT - DANH DAU MOT THONG BAO DA DOC
# =========================================================

@thong_bao_bp.route(
    "/thong-bao/<int:thong_bao_id>/da-doc",
    methods=["PUT"]
)
@yeu_cau_dang_nhap
def danh_dau_thong_bao_da_doc(thong_bao_id):

    connection = None
    cursor = None

    try:
        tai_khoan_id = request.user["TaiKhoanID"]

        connection = get_connection()
        cursor = connection.cursor()

        cursor.execute("""
            UPDATE ThongBao
            SET DaDoc = 1
            WHERE
                ThongBaoID = ?
                AND TaiKhoanID = ?
        """, (
            thong_bao_id,
            tai_khoan_id
        ))

        if cursor.rowcount != 1:

            connection.rollback()

            return jsonify({
                "success": False,
                "message":
                    "Kh\u00f4ng t\u00ecm th\u1ea5y th\u00f4ng b\u00e1o "
                    "ho\u1eb7c b\u1ea1n kh\u00f4ng c\u00f3 quy\u1ec1n truy c\u1eadp."
            }), 404

        connection.commit()

        return jsonify({
            "success": True,
            "message":
                "\u0110\u00e3 \u0111\u00e1nh d\u1ea5u th\u00f4ng b\u00e1o l\u00e0 \u0111\u00e3 \u0111\u1ecdc.",
            "ThongBaoID": thong_bao_id
        }), 200

    except Exception:

        if connection:
            connection.rollback()

        return jsonify({
            "success": False,
            "message": "Không thể cập nhật thông báo. Vui lòng thử lại."
        }), 500

    finally:

        if cursor:
            cursor.close()

        if connection:
            connection.close()


# =========================================================
# PUT - DANH DAU TAT CA THONG BAO CUA TAI KHOAN DA DOC
# =========================================================

@thong_bao_bp.route(
    "/thong-bao/da-doc/tat-ca",
    methods=["PUT"]
)
@yeu_cau_dang_nhap
def danh_dau_tat_ca_da_doc():

    connection = None
    cursor = None

    try:
        tai_khoan_id = request.user["TaiKhoanID"]

        connection = get_connection()
        cursor = connection.cursor()

        cursor.execute("""
            UPDATE ThongBao
            SET DaDoc = 1
            WHERE
                TaiKhoanID = ?
                AND DaDoc = 0
        """, (
            tai_khoan_id,
        ))

        so_luong = cursor.rowcount

        connection.commit()

        return jsonify({
            "success": True,
            "message":
                "\u0110\u00e3 \u0111\u00e1nh d\u1ea5u t\u1ea5t c\u1ea3 th\u00f4ng b\u00e1o l\u00e0 \u0111\u00e3 \u0111\u1ecdc.",
            "SoLuong": so_luong
        }), 200

    except Exception:

        if connection:
            connection.rollback()

        return jsonify({
            "success": False,
            "message": "Không thể cập nhật thông báo. Vui lòng thử lại."
        }), 500

    finally:

        if cursor:
            cursor.close()

        if connection:
            connection.close()
