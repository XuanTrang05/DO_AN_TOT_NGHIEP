from flask import Blueprint, jsonify, request
from app.auth_middleware import yeu_cau_dang_nhap, yeu_cau_vai_tro
from app.database import get_connection
from app.utils.datetime_utils import serialize_datetime


phan_tich_jd_bp = Blueprint(
    "phan_tich_jd",
    __name__
)


@phan_tich_jd_bp.route("/phan-tich-jd", methods=["GET"])
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("UngVien", "NhaTuyenDung")
def danh_sach_phan_tich_jd():

    connection = None
    cursor = None

    try:
        connection = get_connection()
        cursor = connection.cursor()

        tai_khoan_id = request.user["TaiKhoanID"]
        if request.user["VaiTro"] == "UngVien":
            dieu_kien = """
                EXISTS (
                    SELECT 1 FROM KetQuaMatching KQ
                    INNER JOIN CV ON CV.CVID = KQ.CVID
                    INNER JOIN UngVien UV ON UV.UngVienID = CV.UngVienID
                    WHERE KQ.PhanTichJDID = PTJD.PhanTichJDID
                      AND KQ.ViecLamID = PTJD.ViecLamID
                      AND UV.TaiKhoanID = ?
                )
            """
            params = (tai_khoan_id,)
        else:
            from app.routes.viec_lam import (
                _dieu_kien_quan_ly_viec_lam,
                _lay_thong_tin_nha_tuyen_dung,
            )

            thong_tin_ntd, loi = _lay_thong_tin_nha_tuyen_dung(
                cursor, tai_khoan_id
            )
            if loi is not None:
                return loi
            dieu_kien, params = _dieu_kien_quan_ly_viec_lam(thong_tin_ntd)

        cursor.execute(f"""
            SELECT
                PTJD.PhanTichJDID,
                PTJD.ViecLamID,

                VL.TieuDe,

                VL.CongTyID,
                CT.TenCongTy,

                PTJD.ModelName,
                PTJD.ModelVersion,
                PTJD.TrangThai,
                PTJD.EmbeddingVector,
                PTJD.KetQuaJSON,
                PTJD.ThoiGianPhanTich

            FROM PhanTichJD PTJD

            INNER JOIN ViecLam VL
                ON PTJD.ViecLamID = VL.ViecLamID

            LEFT JOIN CongTy CT
                ON VL.CongTyID = CT.CongTyID

            WHERE {dieu_kien}

            ORDER BY
                PTJD.PhanTichJDID DESC
        """, params)

        columns = [
            column[0]
            for column in cursor.description
        ]

        rows = cursor.fetchall()

        data = []

        for row in rows:

            item = {}

            for i, column in enumerate(columns):

                value = row[i]

                if hasattr(value, "isoformat"):
                    value = serialize_datetime(value)

                item[column] = value

            data.append(item)

        return jsonify({
            "success": True,
            "total": len(data),
            "data": data
        })

    except Exception:

        return jsonify({
            "success": False,
            "message": "Kh\u00f4ng th\u1ec3 t\u1ea3i ph\u00e2n t\u00edch JD l\u00fac n\u00e0y. Vui l\u00f2ng th\u1eed l\u1ea1i."
        }), 500

    finally:
        if cursor:
            try:
                cursor.close()
            except Exception:
                pass
        if connection:
            try:
                connection.close()
            except Exception:
                pass
