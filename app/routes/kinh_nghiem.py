from flask import Blueprint, jsonify
from app.database import get_connection


kinh_nghiem_bp = Blueprint("kinh_nghiem", __name__)


@kinh_nghiem_bp.route("/kinh-nghiem", methods=["GET"])
def danh_sach_kinh_nghiem():

    connection = None

    try:
        connection = get_connection()
        cursor = connection.cursor()

        cursor.execute("""
            SELECT
                KN.KinhNghiemID,
                KN.UngVienID,
                UV.HoTen,

                KN.TenCongTy,
                KN.ViTri,
                KN.TuNgay,
                KN.DenNgay,
                KN.MoTa,
                KN.SoNamKinhNghiem

            FROM KinhNghiem KN

            INNER JOIN UngVien UV
                ON KN.UngVienID = UV.UngVienID

            ORDER BY KN.KinhNghiemID DESC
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