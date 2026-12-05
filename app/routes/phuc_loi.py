from flask import Blueprint, jsonify
from app.database import get_connection


phuc_loi_bp = Blueprint("phuc_loi", __name__)


@phuc_loi_bp.route("/phuc-loi", methods=["GET"])
def danh_sach_phuc_loi():

    connection = None

    try:
        connection = get_connection()
        cursor = connection.cursor()

        cursor.execute("""
            SELECT
                PL.PhucLoiID,
                PL.ViecLamID,
                VL.TieuDe,
                VL.CongTyID,
                CT.TenCongTy,
                PL.TenPhucLoi,
                PL.MoTa

            FROM PhucLoi PL

            INNER JOIN ViecLam VL
                ON PL.ViecLamID = VL.ViecLamID

            LEFT JOIN CongTy CT
                ON VL.CongTyID = CT.CongTyID

            ORDER BY PL.PhucLoiID DESC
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