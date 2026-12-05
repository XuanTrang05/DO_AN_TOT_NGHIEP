from flask import Blueprint, jsonify
from app.database import get_connection


cv_phien_ban_bp = Blueprint("cv_phien_ban", __name__)


@cv_phien_ban_bp.route("/cv-phien-ban", methods=["GET"])
def danh_sach_cv_phien_ban():

    connection = None

    try:
        connection = get_connection()
        cursor = connection.cursor()

        cursor.execute("""
            SELECT
                PB.PhienBanID,
                PB.CVID,

                CV.TieuDeCV,

                PB.NoiDungTrichXuat,
                PB.DuongDanFileSnapshot,
                PB.NgayTaoPhienBan

            FROM CV_PhienBan PB

            INNER JOIN CV
                ON PB.CVID = CV.CVID

            ORDER BY
                PB.CVID,
                PB.PhienBanID DESC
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