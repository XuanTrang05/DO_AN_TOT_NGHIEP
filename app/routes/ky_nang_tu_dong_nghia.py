from flask import Blueprint, jsonify
from app.database import get_connection


ky_nang_tu_dong_nghia_bp = Blueprint(
    "ky_nang_tu_dong_nghia",
    __name__
)


@ky_nang_tu_dong_nghia_bp.route(
    "/ky-nang-tu-dong-nghia",
    methods=["GET"]
)
def danh_sach_ky_nang_tu_dong_nghia():

    connection = None

    try:
        connection = get_connection()
        cursor = connection.cursor()

        cursor.execute("""
            SELECT
                TDN.TuDongNghiaID,
                TDN.KyNangID,
                KN.TenKyNang,
                KN.NhomKyNang,
                TDN.TuDongNghia

            FROM KyNang_TuDongNghia TDN

            INNER JOIN KyNang KN
                ON TDN.KyNangID = KN.KyNangID

            ORDER BY TDN.TuDongNghiaID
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