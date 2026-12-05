from flask import Blueprint, jsonify
from app.database import get_connection


phan_hoi_matching_bp = Blueprint(
    "phan_hoi_matching",
    __name__
)


# =========================================================
# DANH SÁCH PHẢN HỒI MATCHING
# URL: /phan-hoi-matching
# =========================================================

@phan_hoi_matching_bp.route(
    "/phan-hoi-matching",
    methods=["GET"]
)
def danh_sach_phan_hoi_matching():

    connection = None

    try:

        # -------------------------------------------------
        # Kết nối SQL Server
        # -------------------------------------------------

        connection = get_connection()

        cursor = connection.cursor()

        # -------------------------------------------------
        # Lấy toàn bộ dữ liệu bảng PhanHoiMatching
        # -------------------------------------------------

        cursor.execute("""
            SELECT *
            FROM PhanHoiMatching
            ORDER BY 1 DESC
        """)

        # -------------------------------------------------
        # Lấy tên các cột
        # -------------------------------------------------

        columns = [
            column[0]
            for column in cursor.description
        ]

        rows = cursor.fetchall()

        # -------------------------------------------------
        # Chuyển dữ liệu SQL Server thành JSON
        # -------------------------------------------------

        data = []

        for row in rows:

            item = {}

            for i, column in enumerate(columns):

                value = row[i]

                # Chuyển datetime/date sang chuỗi
                if hasattr(value, "isoformat"):
                    value = value.isoformat()

                item[column] = value

            data.append(item)

        # -------------------------------------------------
        # Đóng kết nối
        # -------------------------------------------------

        cursor.close()
        connection.close()

        # -------------------------------------------------
        # Trả kết quả
        # -------------------------------------------------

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