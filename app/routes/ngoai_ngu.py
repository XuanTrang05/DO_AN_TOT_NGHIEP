from flask import Blueprint, jsonify
from app.database import get_connection


ngoai_ngu_bp = Blueprint("ngoai_ngu", __name__)


@ngoai_ngu_bp.route("/ngoai-ngu", methods=["GET"])
def danh_sach_ngoai_ngu():

    connection = None

    try:
        connection = get_connection()
        cursor = connection.cursor()

        cursor.execute("""
            SELECT
                NN.NgoaiNguID,
                NN.UngVienID,
                UV.HoTen,
                NN.TenNgonNgu,
                NN.TrinhDo

            FROM NgoaiNgu NN

            INNER JOIN UngVien UV
                ON NN.UngVienID = UV.UngVienID

            ORDER BY NN.NgoaiNguID DESC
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