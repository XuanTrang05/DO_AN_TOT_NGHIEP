from flask import Blueprint, jsonify
from app.database import get_connection


cv_ky_nang_bp = Blueprint("cv_ky_nang", __name__)


@cv_ky_nang_bp.route("/cv-ky-nang", methods=["GET"])
def danh_sach_cv_ky_nang():

    connection = None

    try:
        connection = get_connection()
        cursor = connection.cursor()

        cursor.execute("""
            SELECT
                CK.CVID,
                CK.KyNangID,

                CV.TieuDeCV,

                KN.TenKyNang,
                KN.NhomKyNang,

                CK.MucDo,
                CK.SoNamKinhNghiem,
                CK.NguonDuLieu

            FROM CV_KyNang CK

            INNER JOIN CV
                ON CK.CVID = CV.CVID

            INNER JOIN KyNang KN
                ON CK.KyNangID = KN.KyNangID

            ORDER BY
                CK.CVID,
                CK.KyNangID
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