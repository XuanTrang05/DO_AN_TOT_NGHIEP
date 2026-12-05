from flask import Blueprint, jsonify
from app.database import get_connection


lich_su_goi_y_bp = Blueprint("lich_su_goi_y", __name__)


@lich_su_goi_y_bp.route("/lich-su-goi-y", methods=["GET"])
def danh_sach_lich_su_goi_y():

    connection = None

    try:
        connection = get_connection()
        cursor = connection.cursor()

        cursor.execute("""
            SELECT
                LSGY.LichSuGoiYID,
                LSGY.UngVienID,
                UV.HoTen,

                LSGY.ViecLamID,
                VL.TieuDe,

                LSGY.GoiYID,
                LSGY.HanhDong,
                LSGY.ThoiGian

            FROM LichSuGoiY LSGY

            INNER JOIN UngVien UV
                ON LSGY.UngVienID = UV.UngVienID

            INNER JOIN ViecLam VL
                ON LSGY.ViecLamID = VL.ViecLamID

            ORDER BY LSGY.LichSuGoiYID DESC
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