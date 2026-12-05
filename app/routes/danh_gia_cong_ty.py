from flask import Blueprint, jsonify
from app.database import get_connection


danh_gia_cong_ty_bp = Blueprint(
    "danh_gia_cong_ty",
    __name__
)


@danh_gia_cong_ty_bp.route("/danh-gia-cong-ty", methods=["GET"])
def danh_sach_danh_gia_cong_ty():

    connection = None

    try:
        connection = get_connection()
        cursor = connection.cursor()

        cursor.execute("""
            SELECT
                DG.DanhGiaID,
                DG.CongTyID,
                CT.TenCongTy,

                DG.UngVienID,
                UV.HoTen,

                DG.SoSao,
                DG.NoiDung,
                DG.NgayDanhGia

            FROM DanhGiaCongTy DG

            INNER JOIN CongTy CT
                ON DG.CongTyID = CT.CongTyID

            INNER JOIN UngVien UV
                ON DG.UngVienID = UV.UngVienID

            ORDER BY DG.DanhGiaID DESC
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