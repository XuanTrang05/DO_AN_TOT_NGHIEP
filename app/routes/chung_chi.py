from flask import Blueprint, jsonify
from app.database import get_connection


chung_chi_bp = Blueprint("chung_chi", __name__)


@chung_chi_bp.route("/chung-chi", methods=["GET"])
def danh_sach_chung_chi():

    connection = None

    try:
        connection = get_connection()
        cursor = connection.cursor()

        cursor.execute("""
            SELECT
                CC.ChungChiID,
                CC.UngVienID,
                UV.HoTen,

                CC.TenChungChi,
                CC.ToChucCap,
                CC.NgayCap,
                CC.NgayHetHan,
                CC.MaChungChi,
                CC.DuongDanFile

            FROM ChungChi CC

            INNER JOIN UngVien UV
                ON CC.UngVienID = UV.UngVienID

            ORDER BY CC.ChungChiID DESC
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