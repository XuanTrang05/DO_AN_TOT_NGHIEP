from flask import Blueprint, jsonify
from app.database import get_connection


lich_phong_van_bp = Blueprint(
    "lich_phong_van",
    __name__
)


@lich_phong_van_bp.route(
    "/lich-phong-van",
    methods=["GET"]
)
def danh_sach_lich_phong_van():

    connection = None

    try:
        connection = get_connection()
        cursor = connection.cursor()

        cursor.execute("""
            SELECT
                LPV.LichPhongVanID,

                LPV.DonUngTuyenID,

                DUT.UngVienID,
                UV.HoTen,

                DUT.ViecLamID,
                VL.TieuDe,

                LPV.ThoiGianBatDau,
                LPV.ThoiGianKetThuc,
                LPV.HinhThuc,
                LPV.DiaDiem,
                LPV.LinkPhongVan,
                LPV.GhiChu,
                LPV.TrangThai

            FROM LichPhongVan LPV

            INNER JOIN DonUngTuyen DUT
                ON LPV.DonUngTuyenID = DUT.DonUngTuyenID

            INNER JOIN UngVien UV
                ON DUT.UngVienID = UV.UngVienID

            INNER JOIN ViecLam VL
                ON DUT.ViecLamID = VL.ViecLamID

            ORDER BY LPV.ThoiGianBatDau DESC
        """)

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