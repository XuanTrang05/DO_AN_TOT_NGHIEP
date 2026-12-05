from flask import Blueprint, jsonify
from app.database import get_connection


dia_diem_bp = Blueprint("dia_diem", __name__)


@dia_diem_bp.route("/dia-diem", methods=["GET"])
def danh_sach_dia_diem():

    connection = None

    try:
        connection = get_connection()
        cursor = connection.cursor()

        cursor.execute("""
            SELECT
                DiaDiemID,
                Tinh_ThanhPho,
                QuanHuyen,
                Latitude,
                Longitude
            FROM DiaDiem
            ORDER BY DiaDiemID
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