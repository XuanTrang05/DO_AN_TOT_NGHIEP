from flask import Blueprint, jsonify, request
from app.auth_middleware import yeu_cau_dang_nhap, yeu_cau_vai_tro
from app.database import get_connection
from app.utils.datetime_utils import serialize_datetime


phan_tich_cv_bp = Blueprint(
    "phan_tich_cv",
    __name__
)


@phan_tich_cv_bp.route("/phan-tich-cv", methods=["GET"])
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("UngVien")
def danh_sach_phan_tich_cv():

    connection = None
    cursor = None

    try:
        # Recruiters use the existing application/suggestion-scoped endpoints.
        # Neither account nor candidate ownership may come from query parameters.
        tai_khoan_id = request.user.get("TaiKhoanID")
        if type(tai_khoan_id) is not int or not 0 < tai_khoan_id <= 2147483647:
            return jsonify({
                "success": False,
                "message": "Thông tin xác thực không hợp lệ."
            }), 401

        cv_id = None
        cv_ids = request.args.getlist("CVID")
        if cv_ids:
            if (len(cv_ids) != 1 or not cv_ids[0].isascii()
                    or not cv_ids[0].isdecimal() or len(cv_ids[0]) > 10):
                return jsonify({
                    "success": False,
                    "message": "CVID không hợp lệ."
                }), 400
            cv_id = int(cv_ids[0])
            if not 0 < cv_id <= 2147483647:
                return jsonify({
                    "success": False,
                    "message": "CVID không hợp lệ."
                }), 400

        connection = get_connection()
        cursor = connection.cursor()

        # Select analysis metadata only; never fetch raw AI payloads here.
        sql = """
            SELECT
                PTCV.PhanTichCVID,
                PTCV.CVID,

                CV.TieuDeCV,

                PTCV.ModelName,
                PTCV.ModelVersion,
                PTCV.TrangThai,
                PTCV.TongSoKyNang,
                PTCV.SoNamKinhNghiem,
                PTCV.ThoiGianPhanTich

            FROM PhanTichCV PTCV

            INNER JOIN CV
                ON PTCV.CVID = CV.CVID

            INNER JOIN UngVien UV
                ON CV.UngVienID = UV.UngVienID

            WHERE UV.TaiKhoanID = ?
        """
        parameters = [tai_khoan_id]
        if cv_id is not None:
            sql += " AND CV.CVID = ?"
            parameters.append(cv_id)
        sql += """
            ORDER BY
                PTCV.PhanTichCVID DESC
        """
        cursor.execute(sql, tuple(parameters))

        columns = [
            column[0]
            for column in cursor.description
        ]

        rows = cursor.fetchall()
        if cv_id is not None and not rows:
            return jsonify({
                "success": False,
                "message": "Không tìm thấy kết quả phân tích CV trong phạm vi được phép."
            }), 404

        data = []

        for row in rows:

            item = {}

            for i, column in enumerate(columns):

                value = row[i]

                if hasattr(value, "isoformat"):
                    value = serialize_datetime(value)

                item[column] = value

            data.append(item)

        response = jsonify({
            "success": True,
            "total": len(data),
            "data": data
        })
        response.headers["Cache-Control"] = "private, no-store"
        return response, 200

    except Exception:

        return jsonify({
            "success": False,
            "message": "Không thể tải kết quả phân tích CV. Vui lòng thử lại sau."
        }), 500

    finally:
        for resource in (cursor, connection):
            if resource is not None:
                try:
                    resource.close()
                except Exception:
                    pass
