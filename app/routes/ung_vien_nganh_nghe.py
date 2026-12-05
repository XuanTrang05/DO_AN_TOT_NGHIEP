from flask import Blueprint, jsonify
from app.database import get_connection


ung_vien_nganh_nghe_bp = Blueprint(
    "ung_vien_nganh_nghe",
    __name__
)


@ung_vien_nganh_nghe_bp.route(
    "/ung-vien-nganh-nghe",
    methods=["GET"]
)
def danh_sach_ung_vien_nganh_nghe():

    connection = None

    try:
        connection = get_connection()
        cursor = connection.cursor()

        cursor.execute("""
            SELECT
                UVNN.UngVienID,
                UV.HoTen,

                UVNN.NganhNgheID,
                NN.TenNganh,

                UVNN.MucDoUuTien

            FROM UngVien_NganhNghe UVNN

            INNER JOIN UngVien UV
                ON UVNN.UngVienID = UV.UngVienID

            INNER JOIN NganhNghe NN
                ON UVNN.NganhNgheID = NN.NganhNgheID

            ORDER BY UVNN.UngVienID,
                     UVNN.MucDoUuTien
        """)

        columns = [col[0] for col in cursor.description]
        rows = cursor.fetchall()

        data = []

        for row in rows:

            item = {}

            for i, col in enumerate(columns):

                value = row[i]

                if hasattr(value, "isoformat"):
                    value = value.isoformat()

                item[col] = value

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