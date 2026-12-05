from flask import Blueprint, jsonify
from app.database import get_connection


cong_ty_theo_doi_bp = Blueprint(
    "cong_ty_theo_doi",
    __name__
)


@cong_ty_theo_doi_bp.route(
    "/cong-ty-theo-doi",
    methods=["GET"]
)
def danh_sach_cong_ty_theo_doi():

    connection = None

    try:
        connection = get_connection()
        cursor = connection.cursor()

        cursor.execute("""
            SELECT
                CTTD.UngVienID,
                UV.HoTen,

                CTTD.CongTyID,
                CT.TenCongTy,

                CTTD.NgayTheoDoi

            FROM CongTyTheoDoi CTTD

            INNER JOIN UngVien UV
                ON CTTD.UngVienID = UV.UngVienID

            INNER JOIN CongTy CT
                ON CTTD.CongTyID = CT.CongTyID

            ORDER BY CTTD.NgayTheoDoi DESC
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
    