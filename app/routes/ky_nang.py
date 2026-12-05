from flask import Blueprint, jsonify
from app.database import get_connection

ky_nang_bp = Blueprint("ky_nang", __name__)


@ky_nang_bp.route("/ky-nang", methods=["GET"])
def danh_sach_ky_nang():
    connection = None

    try:
        connection = get_connection()
        cursor = connection.cursor()

        cursor.execute("""
            SELECT
                KyNangID,
                TenKyNang,
                NhomKyNang,
                KyNangChaID,
                MoTa
            FROM KyNang
            ORDER BY KyNangID
        """)

        columns = [column[0] for column in cursor.description]
        rows = cursor.fetchall()

        data = []

        for row in rows:
            item = {}

            for i, column in enumerate(columns):
                item[column] = row[i]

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


@ky_nang_bp.route("/cv/<int:cvid>/ky-nang", methods=["GET"])
def ky_nang_cua_cv(cvid):
    connection = None

    try:
        connection = get_connection()
        cursor = connection.cursor()

        cursor.execute("""
            SELECT
                CV.CVID,
                CV.TieuDeCV,
                UV.UngVienID,
                UV.HoTen,
                KN.KyNangID,
                KN.TenKyNang,
                KN.NhomKyNang,
                CKN.MucDo,
                CKN.SoNamKinhNghiem,
                CKN.NguonDuLieu
            FROM CV
            INNER JOIN UngVien UV
                ON CV.UngVienID = UV.UngVienID
            INNER JOIN CV_KyNang CKN
                ON CV.CVID = CKN.CVID
            INNER JOIN KyNang KN
                ON CKN.KyNangID = KN.KyNangID
            WHERE CV.CVID = ?
            ORDER BY KN.KyNangID
        """, (cvid,))

        columns = [column[0] for column in cursor.description]
        rows = cursor.fetchall()

        data = []

        for row in rows:
            item = {}

            for i, column in enumerate(columns):
                item[column] = row[i]

            data.append(item)

        cursor.close()
        connection.close()

        return jsonify({
            "success": True,
            "CVID": cvid,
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