from flask import Blueprint, jsonify
from app.database import get_connection


hoc_van_bp = Blueprint("hoc_van", __name__)


@hoc_van_bp.route("/hoc-van", methods=["GET"])
def danh_sach_hoc_van():

    connection = None

    try:
        connection = get_connection()
        cursor = connection.cursor()

        cursor.execute("""
            SELECT
                HV.HocVanID,
                HV.UngVienID,
                UV.HoTen,
                HV.Truong,
                HV.ChuyenNganh,
                HV.TrinhDo,
                HV.GPA,
                HV.TuNam,
                HV.DenNam,
                HV.MoTa

            FROM HocVan HV

            INNER JOIN UngVien UV
                ON HV.UngVienID = UV.UngVienID

            ORDER BY HV.HocVanID DESC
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