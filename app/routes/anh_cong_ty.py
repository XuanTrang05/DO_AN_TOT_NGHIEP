from flask import Blueprint, jsonify
from app.database import get_connection


anh_cong_ty_bp = Blueprint("anh_cong_ty", __name__)


@anh_cong_ty_bp.route("/anh-cong-ty", methods=["GET"])
def danh_sach_anh_cong_ty():

    connection = None

    try:
        connection = get_connection()
        cursor = connection.cursor()

        cursor.execute("""
            SELECT
                AC.AnhID,
                AC.CongTyID,
                CT.TenCongTy,

                AC.DuongDanAnh,
                AC.MoTa,
                AC.LaLogo,
                AC.ThuTuHienThi,
                AC.NgayTaiLen

            FROM AnhCongTy AC

            INNER JOIN CongTy CT
                ON AC.CongTyID = CT.CongTyID

            ORDER BY
                AC.CongTyID,
                AC.LaLogo DESC,
                AC.ThuTuHienThi ASC,
                AC.AnhID ASC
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