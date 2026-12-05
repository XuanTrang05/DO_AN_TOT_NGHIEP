from flask import Blueprint, jsonify
from app.database import get_connection


lich_su_tim_kiem_bp = Blueprint(
    "lich_su_tim_kiem",
    __name__
)


@lich_su_tim_kiem_bp.route(
    "/lich-su-tim-kiem",
    methods=["GET"]
)
def danh_sach_lich_su_tim_kiem():

    connection = None

    try:
        connection = get_connection()
        cursor = connection.cursor()

        cursor.execute("""
            SELECT
                LSTK.TimKiemID,

                LSTK.UngVienID,
                UV.HoTen,

                LSTK.TuKhoa,
                LSTK.BoLoc,
                LSTK.ThoiGian

            FROM LichSuTimKiem LSTK

            INNER JOIN UngVien UV
                ON LSTK.UngVienID = UV.UngVienID

            ORDER BY LSTK.ThoiGian DESC
        """)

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