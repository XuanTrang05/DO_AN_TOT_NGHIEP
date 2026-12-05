from flask import Blueprint, jsonify
from app.database import get_connection


viec_lam_ky_nang_bp = Blueprint(
    "viec_lam_ky_nang",
    __name__
)


@viec_lam_ky_nang_bp.route(
    "/viec-lam-ky-nang",
    methods=["GET"]
)
def danh_sach_viec_lam_ky_nang():

    connection = None

    try:
        connection = get_connection()
        cursor = connection.cursor()

        cursor.execute("""
            SELECT
                VLK.ViecLamID,
                VL.TieuDe,

                VLK.KyNangID,
                KN.TenKyNang,
                KN.NhomKyNang,

                VLK.MucDoYeuCau,
                VLK.BatBuoc,
                VLK.SoNamKinhNghiem

            FROM ViecLam_KyNang VLK

            INNER JOIN ViecLam VL
                ON VLK.ViecLamID = VL.ViecLamID

            INNER JOIN KyNang KN
                ON VLK.KyNangID = KN.KyNangID

            ORDER BY VLK.ViecLamID,
                     VLK.BatBuoc DESC,
                     VLK.KyNangID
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