from flask import Blueprint, jsonify
from app.database import get_connection
from app.auth_middleware import yeu_cau_dang_nhap, yeu_cau_vai_tro


thong_ke_mo_hinh_ai_bp = Blueprint(
    "thong_ke_mo_hinh_ai",
    __name__
)


@thong_ke_mo_hinh_ai_bp.route(
    "/thong-ke-mo-hinh-ai",
    methods=["GET"]
)
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("Admin")
def danh_sach_thong_ke_mo_hinh_ai():

    connection = None
    cursor = None
    response = None
    failed = False

    try:
        connection = get_connection()
        connection.autocommit = False
        cursor = connection.cursor()

        cursor.execute("""
            SELECT
                ModelID,
                ModelName,
                ModelVersion,
                Accuracy,
                PrecisionScore,
                RecallScore,
                F1Score,
                SoLuongMau,
                GhiChu,
                NgayDanhGia
            FROM ThongKeMoHinhAI
            ORDER BY NgayDanhGia DESC, ModelID DESC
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

        # Prepare JSON before cleanup so conversion errors also stay private.
        response = jsonify({
            "success": True,
            "total": len(data),
            "data": data
        })

    except Exception:
        failed = True
    finally:
        # End this SELECT-only transaction without committing anything.
        if connection is not None:
            try:
                connection.rollback()
            except Exception:
                failed = True
        for resource in (cursor, connection):
            if resource is not None:
                try:
                    resource.close()
                except Exception:
                    failed = True

    if failed:
        response = jsonify({
            "success": False,
            "message": "Không thể tải thống kê mô hình AI. Vui lòng thử lại."
        })
        response.headers["Cache-Control"] = "no-store"
        return response, 500
    response.headers["Cache-Control"] = "no-store"
    return response
