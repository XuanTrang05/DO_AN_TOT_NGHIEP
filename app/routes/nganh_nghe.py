from flask import Blueprint, jsonify
from app.database import get_connection


nganh_nghe_bp = Blueprint("nganh_nghe", __name__)


@nganh_nghe_bp.route("/nganh-nghe", methods=["GET"])
def danh_sach_nganh_nghe():

    connection = None

    try:
        connection = get_connection()
        cursor = connection.cursor()

        cursor.execute("""
            SELECT
                NganhNgheID,
                TenNganh,
                MoTa
            FROM NganhNghe
            ORDER BY NganhNgheID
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