from flask import Blueprint, jsonify
from app.database import get_connection


cv_chung_chi_bp = Blueprint("cv_chung_chi", __name__)


@cv_chung_chi_bp.route("/cv-chung-chi", methods=["GET"])
def danh_sach_cv_chung_chi():

    connection = None

    try:
        connection = get_connection()
        cursor = connection.cursor()

        cursor.execute("""
            SELECT
                CC.CVID,
                CC.ChungChiID,

                CV.TieuDeCV,
                CH.TenChungChi,
                CH.ToChucCap,
                CH.NgayCap,
                CH.NgayHetHan,
                CH.MaChungChi

            FROM CV_ChungChi CC

            INNER JOIN CV
                ON CC.CVID = CV.CVID

            INNER JOIN ChungChi CH
                ON CC.ChungChiID = CH.ChungChiID

            ORDER BY CC.CVID, CC.ChungChiID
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