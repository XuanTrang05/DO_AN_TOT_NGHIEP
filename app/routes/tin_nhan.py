import re
from decimal import Decimal

from flask import Blueprint, jsonify, request, render_template

from app.database import get_connection
from app.utils.datetime_utils import serialize_datetime
from app.auth_middleware import (
    yeu_cau_dang_nhap,
    yeu_cau_vai_tro
)
from app.routes.ung_vien_phu_hop import _lay_goi_y_cv_co_quyen
from app.routes.viec_lam import (
    _co_quyen_quan_ly_viec_lam,
    _lay_thong_tin_nha_tuyen_dung,
)


tin_nhan_bp = Blueprint(
    "tin_nhan",
    __name__
)


def _sql_nguoi_tham_gia():
    """Dùng cho chat lịch sử; không kiểm tra lại thời hạn suggestion ở đây."""
    return """
        LEFT JOIN DonUngTuyen DUT ON CTC.DonUngTuyenID = DUT.DonUngTuyenID
        LEFT JOIN UngVienPhuHopViecLam UVPH
            ON CTC.UngVienPhuHopID = UVPH.UngVienPhuHopID
        INNER JOIN UngVien UV
            ON UV.UngVienID = COALESCE(DUT.UngVienID, UVPH.UngVienID)
        INNER JOIN ViecLam VL
            ON VL.ViecLamID = COALESCE(DUT.ViecLamID, UVPH.ViecLamID)
        INNER JOIN NhaTuyenDung NTD ON CTC.NhaTuyenDungID = NTD.NhaTuyenDungID
            AND (
                (CTC.DonUngTuyenID IS NOT NULL AND CTC.UngVienPhuHopID IS NULL
                 AND DUT.DonUngTuyenID IS NOT NULL)
                OR
                (CTC.DonUngTuyenID IS NULL AND CTC.UngVienPhuHopID IS NOT NULL
                 AND UVPH.UngVienPhuHopID IS NOT NULL)
            )
    """


def _lay_thong_tin_hoi_thoai(cursor, cuoc_tro_chuyen_id):
    cursor.execute(f"""
        SELECT CTC.CuocTroChuyenID, CTC.DonUngTuyenID, CTC.UngVienPhuHopID,
               DUT.TrangThai AS TrangThaiDon,
               UV.UngVienID, UV.HoTen AS HoTenUngVien,
               UV.TaiKhoanID AS TaiKhoanUngVienID,
               VL.ViecLamID, VL.TieuDe AS TieuDeViecLam,
               NTD.NhaTuyenDungID, NTD.HoTen AS HoTenNhaTuyenDung,
               NTD.TaiKhoanID AS TaiKhoanNhaTuyenDungID,
               CTC.NgayTao, CTC.NgayCapNhat,
               CASE WHEN CTC.DonUngTuyenID IS NOT NULL
                    THEN 'DON_UNG_TUYEN' ELSE 'UNG_VIEN_PHU_HOP'
               END AS NguonCuocTroChuyen
        FROM CuocTroChuyen CTC
        {_sql_nguoi_tham_gia()}
        WHERE CTC.CuocTroChuyenID = ?
    """, (cuoc_tro_chuyen_id,))
    columns = [column[0] for column in cursor.description]
    row = cursor.fetchone()
    return dict(zip(columns, row)) if row is not None else None


def _la_nguoi_tham_gia(thong_tin):
    key = {"UngVien": "TaiKhoanUngVienID", "NhaTuyenDung": "TaiKhoanNhaTuyenDungID"}.get(
        request.user.get("VaiTro")
    )
    return key is not None and thong_tin.get(key) is not None and (
        int(thong_tin[key]) == int(request.user["TaiKhoanID"])
    )


def _du_lieu_hoi_thoai(thong_tin):
    data = {key: serialize_datetime(value) if hasattr(value, "isoformat") else value
            for key, value in thong_tin.items()
            if key not in ("TaiKhoanUngVienID", "TaiKhoanNhaTuyenDungID")}
    data["TrangThaiDon"] = (
        str(data["TrangThaiDon"] or "").strip().upper()
        if data["DonUngTuyenID"] is not None else None
    )
    data["ChoPhepGuiTinNhan"] = data["TrangThaiDon"] != "RUT_HO_SO"
    return data


def _loi_chat(message, status):
    return jsonify({"success": False, "message": message}), status


class _DuLieuChatBatThuong(Exception):
    pass


def _tao_hoac_mo_chat_theo_nguon(don_ung_tuyen_id=None, ung_vien_phu_hop_id=None):
    connection = cursor = None
    try:
        connection = get_connection()
        connection.autocommit = False
        cursor = connection.cursor()
        cursor.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE")
        if don_ung_tuyen_id is not None:
            # Khóa nguồn trước khi tìm/tạo chat để các request đồng thời dùng cùng ID.
            cursor.execute("""
                SELECT DUT.TrangThai, UV.TaiKhoanID,
                       VL.NguoiDangID, NTD.TaiKhoanID, VL.CongTyID
                FROM DonUngTuyen DUT WITH (UPDLOCK, HOLDLOCK)
                INNER JOIN UngVien UV ON UV.UngVienID = DUT.UngVienID
                INNER JOIN ViecLam VL ON VL.ViecLamID = DUT.ViecLamID
                LEFT JOIN NhaTuyenDung NTD ON NTD.NhaTuyenDungID = VL.NguoiDangID
                WHERE DUT.DonUngTuyenID = ?
            """, (don_ung_tuyen_id,))
            row = cursor.fetchone()
            if row is None:
                return _loi_chat("Không tìm thấy đơn ứng tuyển.", 404)
            if request.user["VaiTro"] == "NhaTuyenDung":
                thong_tin_ntd, error = _lay_thong_tin_nha_tuyen_dung(
                    cursor, request.user["TaiKhoanID"]
                )
                if error is not None:
                    return error
                if not _co_quyen_quan_ly_viec_lam(thong_tin_ntd, row[2], row[4]):
                    return _loi_chat("Bạn không có quyền truy cập đơn ứng tuyển này.", 403)
            trang_thai = str(row[0] or "").strip().upper()
            nha_tuyen_dung_id = row[2]
            nguoi_tham_gia_nguon = {
                "TaiKhoanUngVienID": row[1], "TaiKhoanNhaTuyenDungID": row[3]
            }
            source_column, source_id = "DonUngTuyenID", don_ung_tuyen_id
        else:
            cursor.execute("""
                SELECT UngVienPhuHopID
                FROM UngVienPhuHopViecLam WITH (UPDLOCK, HOLDLOCK)
                WHERE UngVienPhuHopID = ?
            """, (ung_vien_phu_hop_id,))
            if cursor.fetchone() is None:
                return _loi_chat("Không tìm thấy ứng viên phù hợp.", 404)
            # Tái sử dụng quyền membership và toàn bộ điều kiện suggestion hiện hành.
            goi_y, error = _lay_goi_y_cv_co_quyen(cursor, ung_vien_phu_hop_id)
            if error is not None:
                return error
            cursor.execute("""
                SELECT VL.NguoiDangID, NTD.TaiKhoanID
                FROM ViecLam VL WITH (HOLDLOCK)
                INNER JOIN NhaTuyenDung NTD ON NTD.NhaTuyenDungID = VL.NguoiDangID
                WHERE VL.ViecLamID = ?
            """, (goi_y["ViecLamID"],))
            row = cursor.fetchone()
            if row is None:
                raise _DuLieuChatBatThuong("Không xác định được người đăng tin.")
            nha_tuyen_dung_id = row[0]
            if int(row[1]) != int(request.user["TaiKhoanID"]):
                return _loi_chat("Chỉ người đăng tin trực tiếp được tạo hoặc mở chat này.", 403)
            source_column, source_id = "UngVienPhuHopID", ung_vien_phu_hop_id

        # Tên cột chỉ được chọn từ hai hằng server, không lấy từ request.
        cursor.execute(f"""
            SELECT CuocTroChuyenID
            FROM CuocTroChuyen WITH (UPDLOCK, HOLDLOCK)
            WHERE {source_column} = ?
        """, (source_id,))
        rows = cursor.fetchall()
        if len(rows) > 1:
            raise _DuLieuChatBatThuong("Dữ liệu bất thường: nguồn có nhiều cuộc trò chuyện.")
        if rows:
            thong_tin = _lay_thong_tin_hoi_thoai(cursor, rows[0][0])
            if thong_tin is None:
                raise _DuLieuChatBatThuong("Nguồn cuộc trò chuyện không hợp lệ.")
            # Chat đã có luôn giữ chủ lưu trong CTC, kể cả người đăng tin thay đổi.
            if not _la_nguoi_tham_gia(thong_tin):
                return _loi_chat("Bạn không có quyền truy cập cuộc trò chuyện này.", 403)
            return jsonify({"success": True, "created": False,
                            "message": "Đã mở cuộc trò chuyện.",
                            "data": _du_lieu_hoi_thoai(thong_tin)}), 200

        if don_ung_tuyen_id is not None:
            if not _la_nguoi_tham_gia(nguoi_tham_gia_nguon):
                return _loi_chat("Bạn không có quyền tạo cuộc trò chuyện của đơn này.", 403)
            if trang_thai == "RUT_HO_SO":
                return _loi_chat("Đơn đã rút hồ sơ nên không thể tạo cuộc trò chuyện mới.", 409)
        cursor.execute("""
            INSERT INTO CuocTroChuyen (
                DonUngTuyenID, UngVienPhuHopID, NhaTuyenDungID, NgayTao, NgayCapNhat
            )
            OUTPUT INSERTED.CuocTroChuyenID
            VALUES (?, ?, ?, SYSDATETIME(), SYSDATETIME())
        """, (don_ung_tuyen_id, ung_vien_phu_hop_id, nha_tuyen_dung_id))
        row = cursor.fetchone()
        if row is None:
            raise _DuLieuChatBatThuong("Không xác định được cuộc trò chuyện vừa tạo.")
        thong_tin = _lay_thong_tin_hoi_thoai(cursor, row[0])
        if thong_tin is None or not _la_nguoi_tham_gia(thong_tin):
            raise _DuLieuChatBatThuong("Dữ liệu người tham gia cuộc trò chuyện không hợp lệ.")
        response = jsonify({"success": True, "created": True,
                            "message": "Đã tạo cuộc trò chuyện.",
                            "data": _du_lieu_hoi_thoai(thong_tin)})
        connection.commit()
        return response, 201
    except _DuLieuChatBatThuong as exc:
        return _loi_chat(str(exc), 409)
    except Exception as exc:
        if re.search(r"\b(?:1205|2601|2627)\b", str(exc)):
            return _loi_chat("Dữ liệu vừa thay đổi. Vui lòng thử lại.", 409)
        return _loi_chat("Không thể mở cuộc trò chuyện. Vui lòng thử lại.", 500)
    finally:
        if connection is not None:
            try:
                connection.rollback()
            except Exception:
                pass
            if cursor is not None:
                try:
                    cursor.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
                except Exception:
                    pass
                try:
                    cursor.close()
                except Exception:
                    pass
            try:
                connection.close()
            except Exception:
                pass


# =========================================================
# TRANG TIN NHAN
# =========================================================

@tin_nhan_bp.route(
    "/tin-nhan-page",
    methods=["GET"]
)
def trang_tin_nhan():
    return render_template(
        "tin_nhan/dashboard.html"
    )


# =========================================================
# TRANG TIN NHAN - NHA TUYEN DUNG
# =========================================================

@tin_nhan_bp.route(
    "/nha-tuyen-dung/tin-nhan-page",
    methods=["GET"]
)
def trang_tin_nhan_nha_tuyen_dung():
    return render_template(
        "tin_nhan/nha_tuyen_dung.html"
    )



# =========================================================
# POST - TAO / MO CUOC TRO CHUYEN THEO DON UNG TUYEN
# =========================================================

@tin_nhan_bp.route(
    "/don-ung-tuyen/<int:don_ung_tuyen_id>/cuoc-tro-chuyen",
    methods=["POST"],
)
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("UngVien", "NhaTuyenDung")
def tao_hoac_mo_cuoc_tro_chuyen(don_ung_tuyen_id):
    return _tao_hoac_mo_chat_theo_nguon(don_ung_tuyen_id=don_ung_tuyen_id)


@tin_nhan_bp.route(
    "/nha-tuyen-dung/ung-vien-phu-hop/<int:ung_vien_phu_hop_id>/cuoc-tro-chuyen",
    methods=["POST"],
)
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("NhaTuyenDung")
def tao_hoac_mo_chat_ung_vien_phu_hop(ung_vien_phu_hop_id):
    return _tao_hoac_mo_chat_theo_nguon(ung_vien_phu_hop_id=ung_vien_phu_hop_id)


# =========================================================
# GET - CHI TIET VIEC LAM CUA CUOC TRO CHUYEN
# =========================================================

@tin_nhan_bp.route(
    "/cuoc-tro-chuyen/<int:cuoc_tro_chuyen_id>/viec-lam",
    methods=["GET"],
)
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("UngVien", "NhaTuyenDung")
def chi_tiet_viec_lam_cuoc_tro_chuyen(cuoc_tro_chuyen_id):
    connection = cursor = None
    try:
        connection = get_connection()
        cursor = connection.cursor()

        # Nguồn việc làm và hai tài khoản đều lấy từ cuộc trò chuyện trong DB.
        thong_tin = _lay_thong_tin_hoi_thoai(cursor, cuoc_tro_chuyen_id)
        if thong_tin is None:
            return _loi_chat("Không tìm thấy cuộc trò chuyện.", 404)
        if not _la_nguoi_tham_gia(thong_tin):
            return _loi_chat("Bạn không có quyền truy cập cuộc trò chuyện này.", 403)

        # Xem lịch sử chat: không lọc trạng thái/hạn tuyển hoặc hạn suggestion.
        cursor.execute("""
            SELECT VL.ViecLamID, VL.TieuDe, CT.TenCongTy, NN.TenNganh,
                   VL.DiaDiem, VL.HinhThucLamViec, VL.MucLuongHienThi,
                   VL.MucLuongMin, VL.MucLuongMax,
                   VL.KinhNghiemToiThieu, VL.TrinhDoToiThieu,
                   VL.SoLuongTuyen, VL.NgayDang, VL.HanUngTuyen,
                   VL.TrangThai, VL.MoTa, VL.YeuCau, VL.QuyenLoi
            FROM ViecLam VL
            LEFT JOIN CongTy CT ON CT.CongTyID = VL.CongTyID
            LEFT JOIN NganhNghe NN ON NN.NganhNgheID = VL.NganhNgheID
            WHERE VL.ViecLamID = ?
        """, (thong_tin["ViecLamID"],))
        columns = [column[0] for column in cursor.description]
        row = cursor.fetchone()
        if row is None:
            return _loi_chat("Không tìm thấy công việc của cuộc trò chuyện này.", 404)

        data = {}
        for column, value in zip(columns, row):
            if isinstance(value, Decimal):
                value = float(value)
            elif hasattr(value, "isoformat"):
                value = serialize_datetime(value)
            data[column] = value

        return jsonify({"success": True, "data": data}), 200
    except Exception:
        return _loi_chat("Không thể tải chi tiết công việc. Vui lòng thử lại.", 500)
    finally:
        if cursor is not None:
            try:
                cursor.close()
            except Exception:
                pass
        if connection is not None:
            try:
                connection.close()
            except Exception:
                pass


# =========================================================
# GET - LAY DANH SACH TIN NHAN CUA CUOC TRO CHUYEN
# =========================================================

@tin_nhan_bp.route(
    "/cuoc-tro-chuyen/<int:cuoc_tro_chuyen_id>/tin-nhan",
    methods=["GET"]
)
@yeu_cau_dang_nhap
@yeu_cau_vai_tro(
    "UngVien",
    "NhaTuyenDung"
)
def danh_sach_tin_nhan(
    cuoc_tro_chuyen_id
):
    connection = None
    cursor = None

    try:
        tai_khoan_id = request.user["TaiKhoanID"]
        vai_tro = request.user["VaiTro"]

        # -------------------------------------------------
        # PHAN TRANG TIN NHAN
        # Mac dinh: 30 tin / lan
        # before_id: lay cac tin cu hon TinNhanID nay
        # -------------------------------------------------

        limit_raw = request.args.get(
            "limit",
            "30"
        )

        before_id_raw = request.args.get(
            "before_id"
        )

        try:
            limit = int(limit_raw)
        except (TypeError, ValueError):
            return jsonify({
                "success": False,
                "message":
                    "Tham s\u1ed1 limit "
                    "kh\u00f4ng h\u1ee3p l\u1ec7."
            }), 400

        if limit < 1 or limit > 100:
            return jsonify({
                "success": False,
                "message":
                    "limit ph\u1ea3i t\u1eeb "
                    "1 \u0111\u1ebfn 100."
            }), 400

        before_id = None

        if (
            before_id_raw is not None
            and str(before_id_raw).strip() != ""
        ):
            try:
                before_id = int(
                    before_id_raw
                )
            except (TypeError, ValueError):
                return jsonify({
                    "success": False,
                    "message":
                        "Tham s\u1ed1 before_id "
                        "kh\u00f4ng h\u1ee3p l\u1ec7."
                }), 400

            if before_id <= 0:
                return jsonify({
                    "success": False,
                    "message":
                        "before_id ph\u1ea3i "
                        "l\u1edbn h\u01a1n 0."
                }), 400

        connection = get_connection()
        cursor = connection.cursor()

        # -------------------------------------------------
        # 1. KIEM TRA CUOC TRO CHUYEN VA QUYEN TRUY CAP
        # -------------------------------------------------

        cursor.execute(f"""
            SELECT TOP 1
                CTC.CuocTroChuyenID,
                CTC.DonUngTuyenID,

                DUT.TrangThai,

                UV.UngVienID,
                UV.HoTen AS HoTenUngVien,
                UV.TaiKhoanID
                    AS TaiKhoanUngVienID,

                VL.ViecLamID,
                VL.TieuDe
                    AS TieuDeViecLam,

                NTD.NhaTuyenDungID,
                NTD.HoTen
                    AS HoTenNhaTuyenDung,
                NTD.TaiKhoanID
                    AS TaiKhoanNhaTuyenDungID,
                CTC.UngVienPhuHopID,
                CASE WHEN CTC.DonUngTuyenID IS NOT NULL
                     THEN 'DON_UNG_TUYEN' ELSE 'UNG_VIEN_PHU_HOP'
                END AS NguonCuocTroChuyen

            FROM CuocTroChuyen CTC
            {_sql_nguoi_tham_gia()}


            WHERE CTC.CuocTroChuyenID = ?
        """, (
            cuoc_tro_chuyen_id,
        ))

        row = cursor.fetchone()

        if not row:
            return jsonify({
                "success": False,
                "message":
                    "Kh\u00f4ng t\u00ecm th\u1ea5y "
                    "cu\u1ed9c tr\u00f2 chuy\u1ec7n."
            }), 404

        don_ung_tuyen_id = row[1]
        trang_thai = None if row[1] is None else str(
            row[2] or ""
        ).strip().upper()

        ung_vien_id = row[3]
        ho_ten_ung_vien = row[4]
        tai_khoan_ung_vien_id = row[5]

        viec_lam_id = row[6]
        tieu_de_viec_lam = row[7]

        nha_tuyen_dung_id = row[8]
        ho_ten_nha_tuyen_dung = row[9]
        tai_khoan_nha_tuyen_dung_id = row[10]

        # -------------------------------------------------
        # 2. CHI 2 BEN CUA CUOC TRO CHUYEN DUOC XEM
        # -------------------------------------------------

        if vai_tro == "UngVien":

            if (
                int(tai_khoan_ung_vien_id)
                != int(tai_khoan_id)
            ):
                return jsonify({
                    "success": False,
                    "message":
                        "B\u1ea1n kh\u00f4ng c\u00f3 "
                        "quy\u1ec1n xem cu\u1ed9c "
                        "tr\u00f2 chuy\u1ec7n n\u00e0y."
                }), 403

        elif vai_tro == "NhaTuyenDung":

            if (
                int(tai_khoan_nha_tuyen_dung_id)
                != int(tai_khoan_id)
            ):
                return jsonify({
                    "success": False,
                    "message":
                        "B\u1ea1n kh\u00f4ng c\u00f3 "
                        "quy\u1ec1n xem cu\u1ed9c "
                        "tr\u00f2 chuy\u1ec7n n\u00e0y."
                }), 403

        # -------------------------------------------------
        # 3. LAY TIN NHAN THEO KEYSET PAGINATION
        #
        # Lay limit + 1 dong de biet con trang cu hon hay khong.
        # Query DESC de SQL chi can lay cac tin gan nhat.
        # Sau do reverse de frontend van nhan theo thu tu cu -> moi.
        # -------------------------------------------------

        params = [
            cuoc_tro_chuyen_id
        ]

        dieu_kien_before = ""

        if before_id is not None:

            dieu_kien_before = """
                AND TN.TinNhanID < ?
            """

            params.append(
                before_id
            )

        sql_tin_nhan = f"""
            SELECT TOP ({limit + 1})
                TN.TinNhanID,
                TN.CuocTroChuyenID,
                TN.NguoiGuiTaiKhoanID,
                TN.NoiDung,
                TN.ThoiGianGui,
                TN.DaDoc,
                TN.ThoiGianDoc

            FROM TinNhan TN

            WHERE TN.CuocTroChuyenID = ?

            {dieu_kien_before}

            ORDER BY
                TN.TinNhanID DESC
        """

        cursor.execute(
            sql_tin_nhan,
            tuple(params)
        )

        rows = cursor.fetchall()

        has_more = (
            len(rows) > limit
        )

        if has_more:
            rows = rows[:limit]

        # SQL lay moi -> cu.
        # Frontend can cu -> moi.
        rows.reverse()

        tin_nhan = []

        for item in rows:

            thoi_gian_gui = item[4]
            thoi_gian_doc = item[6]

            tin_nhan.append({
                "TinNhanID":
                    item[0],

                "CuocTroChuyenID":
                    item[1],

                "NguoiGuiTaiKhoanID":
                    item[2],

                "NoiDung":
                    item[3],

                "ThoiGianGui":
                    serialize_datetime(thoi_gian_gui)
                    if hasattr(
                        thoi_gian_gui,
                        "isoformat"
                    )
                    else thoi_gian_gui,

                "DaDoc":
                    bool(item[5]),

                "ThoiGianDoc":
                    serialize_datetime(thoi_gian_doc)
                    if hasattr(
                        thoi_gian_doc,
                        "isoformat"
                    )
                    else thoi_gian_doc,

                "LaTinNhanCuaToi":
                    int(item[2])
                    == int(tai_khoan_id)
            })

        return jsonify({
            "success": True,

            "conversation": {
                "UngVienPhuHopID": row[11],
                "NguonCuocTroChuyen": row[12],
                "CuocTroChuyenID":
                    cuoc_tro_chuyen_id,

                "DonUngTuyenID":
                    don_ung_tuyen_id,

                "TrangThaiDon":
                    trang_thai,

                "UngVienID":
                    ung_vien_id,

                "HoTenUngVien":
                    ho_ten_ung_vien,

                "ViecLamID":
                    viec_lam_id,

                "TieuDeViecLam":
                    tieu_de_viec_lam,

                "NhaTuyenDungID":
                    nha_tuyen_dung_id,

                "HoTenNhaTuyenDung":
                    ho_ten_nha_tuyen_dung,

                "ChoPhepGuiTinNhan":
                    trang_thai != "RUT_HO_SO"
            },

            "total":
                len(tin_nhan),

            "pagination": {
                "limit":
                    limit,

                "before_id":
                    before_id,

                "has_more":
                    has_more,

                "next_before_id":
                    tin_nhan[0]["TinNhanID"]
                    if (
                        has_more
                        and tin_nhan
                    )
                    else None
            },

            "data":
                tin_nhan
        }), 200

    except Exception as e:

        return jsonify({
            "success": False,
            "message": str(e)
        }), 500

    finally:

        if cursor:
            cursor.close()

        if connection:
            connection.close()


# =========================================================
# POST - GUI TIN NHAN
# =========================================================

@tin_nhan_bp.route(
    "/cuoc-tro-chuyen/<int:cuoc_tro_chuyen_id>/tin-nhan",
    methods=["POST"]
)
@yeu_cau_dang_nhap
@yeu_cau_vai_tro(
    "UngVien",
    "NhaTuyenDung"
)
def gui_tin_nhan(
    cuoc_tro_chuyen_id
):
    connection = None
    cursor = None

    try:
        tai_khoan_id = request.user["TaiKhoanID"]
        vai_tro = request.user["VaiTro"]

        data = request.get_json(
            silent=True
        ) or {}

        noi_dung = data.get("NoiDung")

        # -------------------------------------------------
        # 1. KIEM TRA NOI DUNG
        # -------------------------------------------------

        if not isinstance(
            noi_dung,
            str
        ):
            return jsonify({
                "success": False,
                "message":
                    "N\u1ed9i dung tin nh\u1eafn "
                    "kh\u00f4ng h\u1ee3p l\u1ec7."
            }), 400

        noi_dung = noi_dung.strip()

        if not noi_dung:
            return jsonify({
                "success": False,
                "message":
                    "Tin nh\u1eafn kh\u00f4ng "
                    "\u0111\u01b0\u1ee3c \u0111\u1ec3 tr\u1ed1ng."
            }), 400

        if len(noi_dung) > 5000:
            return jsonify({
                "success": False,
                "message":
                    "Tin nh\u1eafn kh\u00f4ng "
                    "\u0111\u01b0\u1ee3c v\u01b0\u1ee3t qu\u00e1 "
                    "5000 k\u00fd t\u1ef1."
            }), 400

        connection = get_connection()
        cursor = connection.cursor()

        # -------------------------------------------------
        # 2. KIEM TRA CUOC TRO CHUYEN + QUYEN
        # -------------------------------------------------

        cursor.execute(f"""
            SELECT TOP 1
                CTC.CuocTroChuyenID,
                CTC.DonUngTuyenID,

                DUT.TrangThai,

                UV.TaiKhoanID
                    AS TaiKhoanUngVienID,

                NTD.TaiKhoanID
                    AS TaiKhoanNhaTuyenDungID,
                CTC.UngVienPhuHopID,
                CASE WHEN CTC.DonUngTuyenID IS NOT NULL
                     THEN 'DON_UNG_TUYEN' ELSE 'UNG_VIEN_PHU_HOP'
                END AS NguonCuocTroChuyen

            FROM CuocTroChuyen CTC
            {_sql_nguoi_tham_gia()}


            WHERE CTC.CuocTroChuyenID = ?
        """, (
            cuoc_tro_chuyen_id,
        ))

        row = cursor.fetchone()

        if not row:
            return jsonify({
                "success": False,
                "message":
                    "Kh\u00f4ng t\u00ecm th\u1ea5y "
                    "cu\u1ed9c tr\u00f2 chuy\u1ec7n."
            }), 404

        don_ung_tuyen_id = row[1]

        trang_thai = None if row[1] is None else str(
            row[2] or ""
        ).strip().upper()

        tai_khoan_ung_vien_id = row[3]
        tai_khoan_nha_tuyen_dung_id = row[4]

        # -------------------------------------------------
        # 3. KIEM TRA NGUOI GUI CO PHAI THANH VIEN CHAT
        # -------------------------------------------------

        if vai_tro == "UngVien":

            if (
                int(tai_khoan_ung_vien_id)
                != int(tai_khoan_id)
            ):
                return jsonify({
                    "success": False,
                    "message":
                        "B\u1ea1n kh\u00f4ng c\u00f3 "
                        "quy\u1ec1n g\u1eedi tin nh\u1eafn "
                        "trong cu\u1ed9c tr\u00f2 chuy\u1ec7n n\u00e0y."
                }), 403

        elif vai_tro == "NhaTuyenDung":

            if (
                int(tai_khoan_nha_tuyen_dung_id)
                != int(tai_khoan_id)
            ):
                return jsonify({
                    "success": False,
                    "message":
                        "B\u1ea1n kh\u00f4ng c\u00f3 "
                        "quy\u1ec1n g\u1eedi tin nh\u1eafn "
                        "trong cu\u1ed9c tr\u00f2 chuy\u1ec7n n\u00e0y."
                }), 403

        # -------------------------------------------------
        # 4. DON DA RUT -> CHI XEM LICH SU, KHONG GUI MOI
        # -------------------------------------------------

        if don_ung_tuyen_id is not None and trang_thai == 'RUT_HO_SO':

            return jsonify({
                "success": False,
                "message":
                    "\u0110\u01a1n \u1ee9ng tuy\u1ec3n "
                    "\u0111\u00e3 r\u00fat h\u1ed3 s\u01a1. "
                    "B\u1ea1n ch\u1ec9 c\u00f3 th\u1ec3 "
                    "xem l\u1ecbch s\u1eed tin nh\u1eafn."
            }), 409

        # -------------------------------------------------
        # 5. LUU TIN NHAN
        # -------------------------------------------------

        cursor.execute("""
            INSERT INTO TinNhan
            (
                CuocTroChuyenID,
                NguoiGuiTaiKhoanID,
                NoiDung,
                ThoiGianGui,
                DaDoc,
                ThoiGianDoc
            )
            OUTPUT
                INSERTED.TinNhanID,
                INSERTED.CuocTroChuyenID,
                INSERTED.NguoiGuiTaiKhoanID,
                INSERTED.NoiDung,
                INSERTED.ThoiGianGui,
                INSERTED.DaDoc,
                INSERTED.ThoiGianDoc
            VALUES
            (
                ?,
                ?,
                ?,
                SYSDATETIME(),
                0,
                NULL
            )
        """, (
            cuoc_tro_chuyen_id,
            tai_khoan_id,
            noi_dung
        ))

        tin_row = cursor.fetchone()

        # -------------------------------------------------
        # 6. CAP NHAT THOI GIAN CUOC TRO CHUYEN
        # -------------------------------------------------

        cursor.execute("""
            UPDATE CuocTroChuyen
            SET NgayCapNhat = SYSDATETIME()
            WHERE CuocTroChuyenID = ?
        """, (
            cuoc_tro_chuyen_id,
        ))

        connection.commit()

        thoi_gian_gui = tin_row[4]
        thoi_gian_doc = tin_row[6]

        return jsonify({
            "success": True,
            "message":
                "\u0110\u00e3 g\u1eedi tin nh\u1eafn.",
            "data": {
                "UngVienPhuHopID": row[5],
                "NguonCuocTroChuyen": row[6],
                "TinNhanID":
                    tin_row[0],

                "CuocTroChuyenID":
                    tin_row[1],

                "DonUngTuyenID":
                    don_ung_tuyen_id,

                "NguoiGuiTaiKhoanID":
                    tin_row[2],

                "NoiDung":
                    tin_row[3],

                "ThoiGianGui":
                    serialize_datetime(thoi_gian_gui)
                    if hasattr(
                        thoi_gian_gui,
                        "isoformat"
                    )
                    else thoi_gian_gui,

                "DaDoc":
                    bool(tin_row[5]),

                "ThoiGianDoc":
                    thoi_gian_doc,

                "LaTinNhanCuaToi":
                    True
            }
        }), 201

    except Exception as e:

        if connection:
            try:
                connection.rollback()
            except Exception:
                pass

        return jsonify({
            "success": False,
            "message": str(e)
        }), 500

    finally:

        if cursor:
            cursor.close()

        if connection:
            connection.close()


# =========================================================
# GET - DANH SACH CUOC TRO CHUYEN
# =========================================================

@tin_nhan_bp.route(
    "/cuoc-tro-chuyen",
    methods=["GET"]
)
@yeu_cau_dang_nhap
@yeu_cau_vai_tro(
    "UngVien",
    "NhaTuyenDung"
)
def danh_sach_cuoc_tro_chuyen():
    connection = None
    cursor = None

    try:
        tai_khoan_id = request.user["TaiKhoanID"]
        vai_tro = request.user["VaiTro"]

        # -------------------------------------------------
        # PHAN TRANG DANH SACH CUOC TRO CHUYEN
        # Mac dinh 30 cuoc / lan.
        #
        # Cursor gom:
        # - before_time
        # - before_id
        #
        # Khong dung OFFSET.
        # -------------------------------------------------

        limit_raw = request.args.get(
            "limit",
            "30"
        )

        before_time = request.args.get(
            "before_time"
        )

        before_id_raw = request.args.get(
            "before_id"
        )

        q = (
            request.args.get("q")
            or ""
        ).strip()

        if len(q) > 200:
            return jsonify({
                "success": False,
                "message":
                    "Từ khóa tìm kiếm "
                    "không được "
                    "quá 200 ký tự."
            }), 400

        try:
            limit = int(limit_raw)
        except (TypeError, ValueError):
            return jsonify({
                "success": False,
                "message":
                    "Tham s\u1ed1 limit "
                    "kh\u00f4ng h\u1ee3p l\u1ec7."
            }), 400

        if limit < 1 or limit > 100:
            return jsonify({
                "success": False,
                "message":
                    "limit ph\u1ea3i t\u1eeb "
                    "1 \u0111\u1ebfn 100."
            }), 400

        before_id = None

        if before_id_raw is not None:
            try:
                before_id = int(
                    before_id_raw
                )
            except (TypeError, ValueError):
                return jsonify({
                    "success": False,
                    "message":
                        "before_id kh\u00f4ng "
                        "h\u1ee3p l\u1ec7."
                }), 400

            if before_id <= 0:
                return jsonify({
                    "success": False,
                    "message":
                        "before_id ph\u1ea3i "
                        "l\u1edbn h\u01a1n 0."
                }), 400

        # Cursor phai co du ca time va id,
        # hoac khong co ca hai.
        if (
            (before_time and before_id is None)
            or
            (not before_time and before_id is not None)
        ):
            return jsonify({
                "success": False,
                "message":
                    "before_time v\u00e0 before_id "
                    "ph\u1ea3i \u0111\u01b0\u1ee3c "
                    "truy\u1ec1n c\u00f9ng nhau."
            }), 400

        connection = get_connection()
        cursor = connection.cursor()

        cursor_condition = ""

        params = [
            tai_khoan_id,

            vai_tro,
            tai_khoan_id,

            vai_tro,
            tai_khoan_id
        ]

        search_condition = ""

        if q:
            like_q = f"%{q}%"

            if vai_tro == "UngVien":
                search_condition = """
                    AND
                    (
                        NTD.HoTen LIKE ?
                        OR VL.TieuDe LIKE ?
                    )
                """

            elif vai_tro == "NhaTuyenDung":
                search_condition = """
                    AND
                    (
                        UV.HoTen LIKE ?
                        OR VL.TieuDe LIKE ?
                    )
                """

            params.extend([
                like_q,
                like_q
            ])

        if (
            before_time
            and before_id is not None
        ):

            cursor_condition = """
                AND
                (
                    CTC.NgayCapNhat
                        < CONVERT(
                            datetime2,
                            ?,
                            126
                        )

                    OR
                    (
                        CTC.NgayCapNhat
                            = CONVERT(
                                datetime2,
                                ?,
                                126
                            )

                        AND
                        CTC.CuocTroChuyenID < ?
                    )
                )
            """

            params.extend([
                before_time,
                before_time,
                before_id
            ])

        sql = f"""
            SELECT TOP ({limit + 1})
                CTC.CuocTroChuyenID,
                CTC.DonUngTuyenID,

                DUT.TrangThai,

                UV.UngVienID,
                UV.HoTen AS HoTenUngVien,
                UV.TaiKhoanID
                    AS TaiKhoanUngVienID,

                VL.ViecLamID,
                VL.TieuDe
                    AS TieuDeViecLam,

                NTD.NhaTuyenDungID,
                NTD.HoTen
                    AS HoTenNhaTuyenDung,
                NTD.TaiKhoanID
                    AS TaiKhoanNhaTuyenDungID,

                CTC.NgayTao,
                CTC.NgayCapNhat,

                TN_CUOI.TinNhanID
                    AS TinNhanCuoiID,
                TN_CUOI.NoiDung
                    AS NoiDungCuoi,
                TN_CUOI.ThoiGianGui
                    AS ThoiGianTinNhanCuoi,
                TN_CUOI.NguoiGuiTaiKhoanID
                    AS NguoiGuiTinNhanCuoi,

                (
                    SELECT COUNT(*)

                    FROM TinNhan TN_CHUA_DOC

                    WHERE
                        TN_CHUA_DOC.CuocTroChuyenID =
                            CTC.CuocTroChuyenID

                        AND
                        TN_CHUA_DOC.DaDoc = 0

                        AND
                        TN_CHUA_DOC.NguoiGuiTaiKhoanID
                            <> ?
                ) AS SoTinChuaDoc,
                CTC.UngVienPhuHopID,
                CASE WHEN CTC.DonUngTuyenID IS NOT NULL
                     THEN 'DON_UNG_TUYEN' ELSE 'UNG_VIEN_PHU_HOP'
                END AS NguonCuocTroChuyen

            FROM CuocTroChuyen CTC
            {_sql_nguoi_tham_gia()}


            OUTER APPLY
            (
                SELECT TOP 1
                    TN.TinNhanID,
                    TN.NoiDung,
                    TN.ThoiGianGui,
                    TN.NguoiGuiTaiKhoanID

                FROM TinNhan TN

                WHERE
                    TN.CuocTroChuyenID =
                    CTC.CuocTroChuyenID

                ORDER BY
                    TN.TinNhanID DESC
            ) TN_CUOI

            WHERE
                (
                    (
                        ? = 'UngVien'
                        AND UV.TaiKhoanID = ?
                    )
                    OR
                    (
                        ? = 'NhaTuyenDung'
                        AND NTD.TaiKhoanID = ?
                    )
                )

                AND EXISTS (
                    SELECT 1
                    FROM TinNhan TN_EXIST
                    WHERE TN_EXIST.CuocTroChuyenID = CTC.CuocTroChuyenID
                )

                {search_condition}

                {cursor_condition}

            ORDER BY
                CTC.NgayCapNhat DESC,
                CTC.CuocTroChuyenID DESC
        """

        cursor.execute(
            sql,
            tuple(params)
        )

        rows = cursor.fetchall()

        has_more = (
            len(rows) > limit
        )

        if has_more:
            rows = rows[:limit]

        data = []

        for row in rows:

            ngay_tao = row[11]
            ngay_cap_nhat = row[12]
            thoi_gian_tin_cuoi = row[15]

            data.append({
                "UngVienPhuHopID": row[18],
                "NguonCuocTroChuyen": row[19],
                "CuocTroChuyenID":
                    row[0],

                "DonUngTuyenID":
                    row[1],

                "TrangThaiDon":
                    row[2],

                "UngVienID":
                    row[3],

                "HoTenUngVien":
                    row[4],

                "ViecLamID":
                    row[6],

                "TieuDeViecLam":
                    row[7],

                "NhaTuyenDungID":
                    row[8],

                "HoTenNhaTuyenDung":
                    row[9],

                "NgayTao":
                    serialize_datetime(ngay_tao)
                    if hasattr(
                        ngay_tao,
                        "isoformat"
                    )
                    else ngay_tao,

                "NgayCapNhat":
                    serialize_datetime(ngay_cap_nhat)
                    if hasattr(
                        ngay_cap_nhat,
                        "isoformat"
                    )
                    else ngay_cap_nhat,

                "TinNhanCuoiID":
                    row[13],

                "NoiDungCuoi":
                    row[14],

                "ThoiGianTinNhanCuoi":
                    serialize_datetime(thoi_gian_tin_cuoi)
                    if hasattr(
                        thoi_gian_tin_cuoi,
                        "isoformat"
                    )
                    else thoi_gian_tin_cuoi,

                "NguoiGuiTinNhanCuoi":
                    row[16],

                "SoTinChuaDoc":
                    int(
                        row[17] or 0
                    ),

                "ChoPhepGuiTinNhan":
                    str(
                        row[2] or ""
                    ).strip().upper()
                    != "RUT_HO_SO"
            })

        next_before_time = None
        next_before_id = None

        if (
            has_more
            and rows
        ):

            last_row = rows[-1]

            last_time = last_row[12]

            next_before_time = (
                last_time.isoformat()
                if hasattr(
                    last_time,
                    "isoformat"
                )
                else last_time
            )

            next_before_id = int(
                last_row[0]
            )

        return jsonify({
            "success": True,

            "total":
                len(data),

            "pagination": {
                "limit":
                    limit,

                "has_more":
                    has_more,

                "next_before_time":
                    next_before_time,

                "next_before_id":
                    next_before_id
            },

            "data":
                data
        }), 200

    except Exception as e:

        return jsonify({
            "success": False,
            "message": str(e)
        }), 500

    finally:

        if cursor:
            cursor.close()

        if connection:
            connection.close()



# =========================================================
# GET - TONG SO TIN NHAN CHUA DOC
# DUNG CHO BADGE SIDEBAR
# =========================================================

@tin_nhan_bp.route(
    "/tin-nhan/chua-doc/tong",
    methods=["GET"]
)
@yeu_cau_dang_nhap
@yeu_cau_vai_tro(
    "UngVien",
    "NhaTuyenDung"
)
def tong_tin_nhan_chua_doc():

    connection = None
    cursor = None

    try:

        tai_khoan_id = request.user["TaiKhoanID"]
        vai_tro = request.user["VaiTro"]

        connection = get_connection()
        cursor = connection.cursor()

        cursor.execute(f"""
            SELECT
                COUNT_BIG(*) AS TongTinChuaDoc

            FROM TinNhan TN

            INNER JOIN CuocTroChuyen CTC
                ON TN.CuocTroChuyenID =
                   CTC.CuocTroChuyenID
            {_sql_nguoi_tham_gia()}


            WHERE
                TN.DaDoc = 0

                AND TN.NguoiGuiTaiKhoanID
                    <> ?

                AND
                (
                    (
                        ? = 'UngVien'
                        AND UV.TaiKhoanID = ?
                    )
                    OR
                    (
                        ? = 'NhaTuyenDung'
                        AND NTD.TaiKhoanID = ?
                    )
                )
        """, (
            tai_khoan_id,

            vai_tro,
            tai_khoan_id,

            vai_tro,
            tai_khoan_id
        ))

        row = cursor.fetchone()

        tong = (
            int(row[0])
            if row and row[0] is not None
            else 0
        )

        return jsonify({
            "success": True,
            "data": {
                "TongTinChuaDoc":
                    tong
            }
        }), 200

    except Exception as e:

        return jsonify({
            "success": False,
            "message": str(e)
        }), 500

    finally:

        if cursor:
            cursor.close()

        if connection:
            connection.close()


# =========================================================
# PUT - DANH DAU TIN NHAN DA DOC
# =========================================================

@tin_nhan_bp.route(
    "/cuoc-tro-chuyen/<int:cuoc_tro_chuyen_id>/da-doc",
    methods=["PUT"]
)
@yeu_cau_dang_nhap
@yeu_cau_vai_tro(
    "UngVien",
    "NhaTuyenDung"
)
def danh_dau_tin_nhan_da_doc(
    cuoc_tro_chuyen_id
):
    connection = None
    cursor = None

    try:
        tai_khoan_id = request.user["TaiKhoanID"]
        vai_tro = request.user["VaiTro"]

        connection = get_connection()
        cursor = connection.cursor()

        # -------------------------------------------------
        # 1. KIEM TRA QUYEN TRUY CAP CUOC TRO CHUYEN
        # -------------------------------------------------

        cursor.execute(f"""
            SELECT TOP 1
                CTC.CuocTroChuyenID,

                UV.TaiKhoanID
                    AS TaiKhoanUngVienID,

                NTD.TaiKhoanID
                    AS TaiKhoanNhaTuyenDungID

            FROM CuocTroChuyen CTC
            {_sql_nguoi_tham_gia()}


            WHERE CTC.CuocTroChuyenID = ?
        """, (
            cuoc_tro_chuyen_id,
        ))

        row = cursor.fetchone()

        if not row:
            return jsonify({
                "success": False,
                "message":
                    "Kh\u00f4ng t\u00ecm th\u1ea5y "
                    "cu\u1ed9c tr\u00f2 chuy\u1ec7n."
            }), 404

        tai_khoan_ung_vien_id = row[1]
        tai_khoan_nha_tuyen_dung_id = row[2]

        if vai_tro == "UngVien":

            if (
                int(tai_khoan_ung_vien_id)
                != int(tai_khoan_id)
            ):
                return jsonify({
                    "success": False,
                    "message":
                        "B\u1ea1n kh\u00f4ng c\u00f3 "
                        "quy\u1ec1n truy c\u1eadp "
                        "cu\u1ed9c tr\u00f2 chuy\u1ec7n n\u00e0y."
                }), 403

        elif vai_tro == "NhaTuyenDung":

            if (
                int(tai_khoan_nha_tuyen_dung_id)
                != int(tai_khoan_id)
            ):
                return jsonify({
                    "success": False,
                    "message":
                        "B\u1ea1n kh\u00f4ng c\u00f3 "
                        "quy\u1ec1n truy c\u1eadp "
                        "cu\u1ed9c tr\u00f2 chuy\u1ec7n n\u00e0y."
                }), 403

        # -------------------------------------------------
        # 2. CHI DANH DAU TIN CUA BEN KIA
        # -------------------------------------------------

        cursor.execute("""
            UPDATE TinNhan
            SET
                DaDoc = 1,
                ThoiGianDoc = SYSDATETIME()

            WHERE
                CuocTroChuyenID = ?
                AND DaDoc = 0
                AND NguoiGuiTaiKhoanID <> ?
        """, (
            cuoc_tro_chuyen_id,
            tai_khoan_id
        ))

        so_tin_da_doc = cursor.rowcount

        connection.commit()

        return jsonify({
            "success": True,
            "message":
                "\u0110\u00e3 c\u1eadp nh\u1eadt "
                "tr\u1ea1ng th\u00e1i \u0111\u00e3 \u0111\u1ecdc.",
            "data": {
                "CuocTroChuyenID":
                    cuoc_tro_chuyen_id,

                "SoTinDaDoc":
                    int(
                        so_tin_da_doc or 0
                    )
            }
        }), 200

    except Exception as e:

        if connection:
            try:
                connection.rollback()
            except Exception:
                pass

        return jsonify({
            "success": False,
            "message": str(e)
        }), 500

    finally:

        if cursor:
            cursor.close()

        if connection:
            connection.close()
