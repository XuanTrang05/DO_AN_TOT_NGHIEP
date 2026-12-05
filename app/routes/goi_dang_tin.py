from flask import Blueprint, jsonify
from app.database import get_connection


goi_dang_tin_bp = Blueprint("goi_dang_tin", __name__)


@goi_dang_tin_bp.route("/goi-dang-tin", methods=["GET"])
def danh_sach_goi_dang_tin():

    connection = None

    try:
        connection = get_connection()
        cursor = connection.cursor()

        cursor.execute("""
            SELECT
                GoiID,
                TenGoi,
                Gia,
                SoNgayHienThi,
                UuTienHienThi
            FROM GoiDangTin
            ORDER BY GoiID
        """)

        columns = [column[0] for column in cursor.description]

        rows = cursor.fetchall()

        data = []

        for row in rows:

            item = {}

            for i, column in enumerate(columns):

                value = row[i]

                if hasattr(value, "isoformat"):
                    value = value.isoformat()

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