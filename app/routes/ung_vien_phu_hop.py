import json
import math
import os
import re
import stat
from decimal import Decimal
from datetime import datetime
from pathlib import Path, PureWindowsPath
from app.storage import files_root

from flask import Blueprint, current_app, jsonify, request, send_file

from app.auth_middleware import yeu_cau_dang_nhap, yeu_cau_vai_tro
from app.database import get_connection
from app.utils.datetime_utils import serialize_datetime
from app.routes.viec_lam import (
    _co_quyen_quan_ly_viec_lam,
    _lay_thong_tin_nha_tuyen_dung,
)
from app.services.suitable_candidate_sync_service import (
    capture_pair_scope, sync_candidate_pair,
    _dong_bo_ung_vien, _lay_tai_khoan_nguoi_dang, _tao_thong_bao,
)
from app.services.suitable_candidate_matching_service import (
    resolve_current_matching, MatchingRefreshError,
)
from app.services.suitable_candidate_cycle_service import (
    evaluate_candidate_cycle, CycleStateError,
)
from app.services.suitable_candidate_cycle_sql import (
    ensure_cycle_schema, cycle_visibility_sql, cycle_sync_scope_sql, CycleSchemaError,
)
from app.services.matching_input_service import public_matching_explanation
from app.services.matching_assessment_service import assess_saved_matching
from app.services.jd_requirement_source_service import JDRequirementsConflict
from app.services.suitable_candidate_location_service import (
    current_workplace_provinces, matching_desired_location_ids,
)
from app.services.job_expiry_service import business_date
from app.services.required_skills_service import (
    get_required_skill_assessments,
    unavailable_required_skill_assessment,
)


ung_vien_phu_hop_bp = Blueprint("ung_vien_phu_hop", __name__)


class _DuLieuKhongHopLe(Exception):
    """Chỉ dùng với thông báo cố định, không chứa lỗi SQL."""


def _loi(message, status):
    return jsonify({"success": False, "message": message}), status


def _dong_ket_noi(connection, cursor):
    if connection is None:
        return
    try:
        # Giải phóng cả khóa đọc và transaction chưa commit khi return sớm.
        connection.rollback()
    finally:
        try:
            if cursor is not None:
                try:
                    # Không để isolation của API ảnh hưởng connection được tái sử dụng.
                    cursor.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
                finally:
                    cursor.close()
        finally:
            connection.close()


def _xu_ly_loi(exc):
    if isinstance(exc, JDRequirementsConflict):
        return jsonify({
            "success": False,
            "code": exc.code,
            "message": exc.message,
            "errors": exc.errors,
        }), 409
    if isinstance(exc, CycleSchemaError):
        return jsonify({
            "success": False,
            "code": "SUITABLE_CANDIDATE_CYCLE_SCHEMA_REQUIRED",
            "message": "Cấu hình chu kỳ ứng viên phù hợp chưa sẵn sàng. Vui lòng liên hệ quản trị viên để hoàn tất cấu hình.",
        }), 409
    if isinstance(exc, (MatchingRefreshError, CycleStateError)):
        return _loi("Chưa thể xác minh dữ liệu Matching hoặc chu kỳ gợi ý. Vui lòng thử lại sau khi kiểm tra cấu hình.", 409)
    if isinstance(exc, _DuLieuKhongHopLe):
        return _loi(str(exc), 409)
    if re.search(r"\b(?:1205|2601|2627)\b", str(exc)):
        return _loi("Dữ liệu vừa thay đổi. Vui lòng thử lại.", 409)
    return _loi("Không thể xử lý ứng viên phù hợp lúc này. Vui lòng thử lại.", 500)


def _kiem_tra_schema_chu_ky(cursor):
    # MAIN chưa migration phải dừng an toàn trước AI/DML/truy vấn ba cột mới.
    ensure_cycle_schema(cursor)


def _dieu_kien_chu_ky_hien_thi():
    return cycle_visibility_sql()


def _moc_thoi_gian(value):
    return datetime.fromisoformat(value) if isinstance(value, str) else value


def _danh_gia_ky_nang_bat_buoc(cursor, viec_lam_id, cv_ids):
    # Chỉ bổ sung giải thích cho các CV đã qua kiểm tra quyền/điều kiện.
    # Dữ liệu giải thích không quyết định điểm hoặc việc giữ/loại ứng viên.
    try:
        return get_required_skill_assessments(cursor, viec_lam_id, cv_ids)
    except Exception:
        current_app.logger.warning("Không thể tải đánh giá kỹ năng bắt buộc.")
        return {cv_id: unavailable_required_skill_assessment() for cv_id in cv_ids}


def _lay_viec_lam_co_quyen(cursor, viec_lam_id, dong_bo=False, ngay_nghiep_vu=None):
    ngay_nghiep_vu = ngay_nghiep_vu or business_date()
    thong_tin_ntd, error = _lay_thong_tin_nha_tuyen_dung(
        cursor, request.user["TaiKhoanID"]
    )
    if error is not None:
        return None, error

    # Chỉ nội suy hint do server cố định; mọi ID đều là tham số SQL.
    lock_hint = "UPDLOCK, HOLDLOCK" if dong_bo else "HOLDLOCK"
    cursor.execute(f"""
        SELECT ViecLamID, CongTyID, NguoiDangID, TieuDe,
               CASE WHEN TrangThai = 'DANG_TUYEN'
                    AND (HanUngTuyen IS NULL
                         OR CAST(HanUngTuyen AS date) >= ?)
                    THEN 1 ELSE 0 END AS DangNhanUngVien
        FROM ViecLam WITH ({lock_hint})
        WHERE ViecLamID = ?
    """, (ngay_nghiep_vu, viec_lam_id))
    row = cursor.fetchone()
    if row is None:
        return None, _loi("Không tìm thấy tin tuyển dụng.", 404)
    if not _co_quyen_quan_ly_viec_lam(thong_tin_ntd, row[2], row[1]):
        return None, _loi("Bạn không có quyền quản lý tin tuyển dụng này.", 403)
    return {
        "ViecLamID": row[0],
        "CongTyID": row[1],
        "NguoiDangID": row[2],
        "TieuDe": row[3],
        "DangNhanUngVien": row[4] == 1,
    }, None


def _lay_dia_diem_ung_vien_phu_hop(cursor, viec_lam_id):
    # Chỉ gọi sau kiểm tra quyền. Khóa đọc được giữ đến cuối transaction;
    # không dùng địa chỉ công ty và không đọc hồ sơ/CV để lọc địa điểm.
    cursor.execute("""
        SELECT VL.DiaDiemID, VL.DiaDiem, VL.MoTa, VL.YeuCau,
               DD.DiaDiemID AS WorkplaceLocationID,
               DD.Tinh_ThanhPho AS WorkplaceProvince
        FROM ViecLam VL WITH (HOLDLOCK)
        LEFT JOIN DiaDiem DD WITH (HOLDLOCK) ON DD.DiaDiemID = VL.DiaDiemID
        WHERE VL.ViecLamID = ?
    """, (viec_lam_id,))
    columns = [column[0] for column in cursor.description]
    row = cursor.fetchone()
    if row is None:
        raise _DuLieuKhongHopLe("Địa điểm làm việc vừa thay đổi. Vui lòng tải lại.")
    job = dict(zip(columns, row))
    if not current_workplace_provinces(job):
        return ()
    cursor.execute("""
        SELECT DiaDiemID, Tinh_ThanhPho FROM DiaDiem WITH (HOLDLOCK)
        ORDER BY DiaDiemID
    """)
    identifiers = matching_desired_location_ids(job, cursor.fetchall())
    # Chừa chỗ cho các tham số tin/ngày và ngưỡng của truy vấn SQL Server.
    if len(identifiers) > 2000:
        raise _DuLieuKhongHopLe("Chưa thể xác minh phạm vi địa điểm mong muốn.")
    return identifiers


def _lay_cv_mac_dinh_hop_le(cursor, viec_lam_id):
    # Phạm vi hẹp: CV mới trong 2 ngày HOẶC đúng gợi ý/cùng chu kỳ còn hạn gốc.
    # Không dùng Matching mới nhất làm bằng chứng độ mới.
    dia_diem_ids = _lay_dia_diem_ung_vien_phu_hop(cursor, viec_lam_id)
    if not dia_diem_ids:
        return []
    location_params = ",".join("?" for _ in dia_diem_ids)
    # Lock the parent before touching any CV rows. CV upload/default/delete
    # uses this same parent protocol; CV -> parent would invert that order.
    cursor.execute(f"""
        SELECT UV.UngVienID FROM UngVien UV WITH (UPDLOCK, HOLDLOCK)
        WHERE UV.DiaDiemID IN ({location_params})
        ORDER BY UV.UngVienID
    """, tuple(dia_diem_ids))
    cursor.fetchall()
    cursor.execute(f"""
        SELECT CV.UngVienID, CV.CVID, UV.HoTen,
               NULL AS MatchingID, NULL AS DiemTong,
               (SELECT COUNT(*) FROM CV AS MacDinh
                WHERE MacDinh.UngVienID = CV.UngVienID
                  AND MacDinh.LaCVMacDinh = 1) AS SoCVMacDinh
        FROM CV WITH (UPDLOCK, HOLDLOCK)
        INNER JOIN UngVien UV ON UV.UngVienID = CV.UngVienID
        LEFT JOIN UngVienPhuHopViecLam UVPH WITH (UPDLOCK, HOLDLOCK)
          ON UVPH.ViecLamID = ? AND UVPH.UngVienID = CV.UngVienID
        WHERE CV.LaCVMacDinh = 1 AND CV.TrangThai = 'HOAT_DONG'
          AND UV.DiaDiemID IN ({location_params})
          AND {cycle_sync_scope_sql()}
          AND NOT EXISTS (
              SELECT 1 FROM DonUngTuyen DUT WITH (HOLDLOCK)
              WHERE DUT.UngVienID = CV.UngVienID AND DUT.ViecLamID = ?
                AND (DUT.TrangThai IS NULL OR DUT.TrangThai <> 'RUT_HO_SO')
          )
        ORDER BY CV.UngVienID ASC
    """, (viec_lam_id, *dia_diem_ids, viec_lam_id))
    rows = cursor.fetchall()
    da_gap = set()
    for row in rows:
        if row[5] != 1 or row[0] in da_gap:
            raise _DuLieuKhongHopLe("Dữ liệu bất thường: ứng viên có nhiều CV mặc định.")
        da_gap.add(row[0])
    return rows








@ung_vien_phu_hop_bp.route(
    "/nha-tuyen-dung/viec-lam/<int:viec_lam_id>/ung-vien-phu-hop/dong-bo",
    methods=["POST"],
)
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("NhaTuyenDung")
def dong_bo_ung_vien_phu_hop(viec_lam_id):
    connection = None
    cursor = None
    try:
        connection = get_connection()
        connection.autocommit = False
        cursor = connection.cursor()
        # Chỉ đọc ngày nghiệp vụ; kiểm tra quyền và hạn trước mọi DML.
        ngay_nghiep_vu = business_date()
        # Giữ cả profile/membership từ helper dùng chung đến cuối transaction.
        cursor.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE")
        viec_lam, error = _lay_viec_lam_co_quyen(
            cursor, viec_lam_id, dong_bo=True, ngay_nghiep_vu=ngay_nghiep_vu
        )
        if error is not None:
            return error
        if not viec_lam["DangNhanUngVien"]:
            return _loi("Chỉ đồng bộ khi tin đang tuyển và còn hạn ứng tuyển.", 409)

        _kiem_tra_schema_chu_ky(cursor)
        rows = _lay_cv_mac_dinh_hop_le(cursor, viec_lam_id)
        da_tao = da_cap_nhat = thong_bao_da_tao = 0
        so_matching_da_co = so_matching_moi = so_ung_vien_tren_60 = 0
        pair_scopes = []
        for row in rows:
            scope = capture_pair_scope(cursor, row[0], row[1], viec_lam_id)
            result = sync_candidate_pair(
                cursor, scope, manager_account_id=request.user["TaiKhoanID"],
                matching_resolver=resolve_current_matching,
            )
            pair_scopes.append(scope)
            so_matching_moi += int(not result.reused)
            so_matching_da_co += int(result.reused)
            so_ung_vien_tren_60 += int(result.score > 60)
            da_tao += int(result.created)
            da_cap_nhat += int(not result.created)
            thong_bao_da_tao += int(result.notified)

        # Khóa SQL giữ membership/JD/CV/đơn ứng tuyển đến commit. Đọc lại cả
        # ngày nghiệp vụ và phạm vi để xử lý việc đồng bộ vượt qua hạn/mốc ngày.
        viec_lam_cuoi, error = _lay_viec_lam_co_quyen(
            cursor, viec_lam_id, dong_bo=True, ngay_nghiep_vu=business_date()
        )
        if error is not None:
            return error
        if not viec_lam_cuoi["DangNhanUngVien"]:
            raise _DuLieuKhongHopLe("Tin tuyển dụng đã hết hiệu lực trong khi đồng bộ.")
        rows_cuoi = _lay_cv_mac_dinh_hop_le(cursor, viec_lam_id)
        if {(r[0], r[1]) for r in rows_cuoi} != {(r[0], r[1]) for r in rows}:
            raise _DuLieuKhongHopLe("CV mặc định hoặc thời hạn gợi ý vừa thay đổi.")
        for scope in pair_scopes:
            if capture_pair_scope(cursor, scope.candidate_id, scope.cv_id, scope.job_id) != scope:
                raise _DuLieuKhongHopLe("Chu kỳ CV mặc định vừa thay đổi.")

        response = jsonify({
            "success": True,
            "message": "Đã đồng bộ ứng viên phù hợp.",
            "ViecLamID": viec_lam_id,
            "SoCVHopLe": len(rows),
            "SoMatchingDaCo": so_matching_da_co,
            "SoMatchingMoi": so_matching_moi,
            "SoUngVienTren60": so_ung_vien_tren_60,
            "SoThongBaoMoi": thong_bao_da_tao,
            "total": len(rows),
            "data": {
                "DaTao": da_tao,
                "DaCapNhat": da_cap_nhat,
                "ThongBaoDaTao": thong_bao_da_tao,
            },
        })
        connection.commit()
        return response, 200
    except Exception as exc:
        return _xu_ly_loi(exc)
    finally:
        try:
            _dong_ket_noi(connection, cursor)
        except Exception:
            # Không để lỗi đóng connection lộ thông tin SQL/connection.
            pass


@ung_vien_phu_hop_bp.route(
    "/nha-tuyen-dung/viec-lam/<int:viec_lam_id>/ung-vien-phu-hop",
    methods=["GET"],
)
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("NhaTuyenDung")
def danh_sach_ung_vien_phu_hop(viec_lam_id):
    nguong = None
    if "nguong" in request.args:
        try:
            nguong = float(request.args["nguong"])
            if not math.isfinite(nguong) or not 60 <= nguong <= 100:
                raise ValueError
        except (ValueError, OverflowError):
            return _loi("Ngưỡng điểm phải là số từ 60 đến 100.", 400)

    connection = None
    cursor = None
    try:
        connection = get_connection()
        connection.autocommit = False
        cursor = connection.cursor()
        ngay_nghiep_vu = business_date()
        cursor.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE")
        viec_lam, error = _lay_viec_lam_co_quyen(cursor, viec_lam_id, ngay_nghiep_vu=ngay_nghiep_vu)
        if error is not None:
            return error
        if not viec_lam["DangNhanUngVien"]:
            return jsonify({
                "success": True, "ViecLamID": viec_lam_id, "total": 0, "data": []
            }), 200

        _kiem_tra_schema_chu_ky(cursor)
        # GET dùng HanHienThi, không áp lại cửa sổ CV 2 ngày:
        # gợi ý ưu tiên vẫn có thể hiển thị đủ 7 ngày.
        dia_diem_ids = _lay_dia_diem_ung_vien_phu_hop(cursor, viec_lam_id)
        if not dia_diem_ids:
            return jsonify({
                "success": True, "ViecLamID": viec_lam_id, "total": 0, "data": []
            }), 200
        location_params = ",".join("?" for _ in dia_diem_ids)
        sql = f"""
            SELECT UVPH.UngVienPhuHopID, UVPH.UngVienID, UV.HoTen,
                   UVPH.CVID, CV.TieuDeCV, UVPH.MatchingID, UVPH.DiemPhuHop,
                   KQ.DiemKyNang, KQ.DiemKinhNghiem, KQ.DiemHocVan,
                   KQ.DiemViTri, KQ.DiemSemantic, KQ.KyNangPhuHopJSON,
                   KQ.KyNangThieuJSON, KQ.GiaiThich,
                   UVPH.NgayPhatHien, UVPH.HanHienThi, UVPH.LaUuTien95,
                   NULLIF(LTRIM(RTRIM(DD_MongMuon.Tinh_ThanhPho)), '')
                       AS DiaDiemLamViecMongMuon,
                   KQ.DiemTong AS MatchingScoreReference
            FROM UngVienPhuHopViecLam UVPH
            INNER JOIN ViecLam VL ON VL.ViecLamID = UVPH.ViecLamID
            INNER JOIN UngVien UV ON UV.UngVienID = UVPH.UngVienID
            LEFT JOIN DiaDiem DD_MongMuon ON DD_MongMuon.DiaDiemID = UV.DiaDiemID
            INNER JOIN CV ON CV.CVID = UVPH.CVID
                         AND CV.UngVienID = UVPH.UngVienID
            INNER JOIN KetQuaMatching KQ ON KQ.MatchingID = UVPH.MatchingID
                                       AND KQ.CVID = UVPH.CVID
                                       AND KQ.ViecLamID = UVPH.ViecLamID
            WHERE UVPH.ViecLamID = ?
              AND UV.DiaDiemID IN ({location_params})
              AND UVPH.DiemPhuHop > 60
              AND VL.TrangThai = 'DANG_TUYEN'
              AND (VL.HanUngTuyen IS NULL
                   OR CAST(VL.HanUngTuyen AS date) >= ?)
              AND CV.LaCVMacDinh = 1 AND CV.TrangThai = 'HOAT_DONG'
              AND SYSDATETIME() <= UVPH.HanHienThi
              AND {_dieu_kien_chu_ky_hien_thi()}
              AND NOT EXISTS (
                  SELECT 1 FROM CV AS MacDinhKhac
                  WHERE MacDinhKhac.UngVienID = CV.UngVienID
                    AND MacDinhKhac.LaCVMacDinh = 1
                    AND MacDinhKhac.CVID <> CV.CVID
              )
              AND NOT EXISTS (
                  SELECT 1 FROM DonUngTuyen DUT WITH (HOLDLOCK)
                  WHERE DUT.ViecLamID = UVPH.ViecLamID
                    AND DUT.UngVienID = UVPH.UngVienID
                    AND (
                        DUT.TrangThai IS NULL
                        OR DUT.TrangThai <> 'RUT_HO_SO'
                    )
              )
        """
        params = [viec_lam_id, *dia_diem_ids, ngay_nghiep_vu]
        if nguong is not None and nguong > 60:
            sql += " AND UVPH.DiemPhuHop >= ?"
            params.append(nguong)
        sql += """
            ORDER BY UVPH.DiemPhuHop DESC, UVPH.NgayPhatHien DESC,
                     UVPH.UngVienPhuHopID ASC
        """
        cursor.execute(sql, tuple(params))
        columns = [column[0] for column in cursor.description]
        data = []
        unverified = 0
        freshness_cache = {}
        for row in cursor.fetchall():
            item = {}
            for column, value in zip(columns, row):
                if isinstance(value, Decimal):
                    value = float(value)
                elif hasattr(value, "isoformat"):
                    value = serialize_datetime(value)
                if column == "GiaiThich":
                    value = public_matching_explanation(value)
                item[column] = value
            item["LaUuTien95"] = item["LaUuTien95"] == 1
            score_reference = item.pop("MatchingScoreReference", None)
            if (score_reference is None or item["DiemPhuHop"] != float(score_reference)):
                unverified += 1
                continue
            proof = assess_saved_matching(
                cursor, item["CVID"], viec_lam_id, item["MatchingID"],
                cache=freshness_cache,
            )
            if proof.get("MatchingFreshness") != "FRESH":
                unverified += 1
                continue
            item.update(proof)
            data.append(item)
        assessments = _danh_gia_ky_nang_bat_buoc(
            cursor, viec_lam_id, [item["CVID"] for item in data]
        )
        for item in data:
            item["DanhGiaKyNangBatBuoc"] = assessments[item["CVID"]]
        response = {
            "success": True,
            "ViecLamID": viec_lam_id,
            "total": len(data),
            "data": data,
        }
        if not data:
            # Absence of a currently eligible stored suggestion is not proof
            # that a newly selected/default CV has already been evaluated.
            response["message"] = (
                "Chưa có gợi ý đã lưu đủ điều kiện hiển thị. Hồ sơ mới hoặc nội dung vừa thay đổi "
                "có thể cần được đánh giá lại."
            )
        if unverified:
            response.update({
                "UnverifiedMatchingCount": unverified,
                "MatchingNeedsRecalculation": True,
                "message": "Một số kết quả Matching cần tính lại hoặc chưa xác minh; danh sách chỉ hiển thị kết quả hiện tại đã xác minh.",
            })
        return jsonify(response), 200
    except Exception as exc:
        return _xu_ly_loi(exc)
    finally:
        try:
            _dong_ket_noi(connection, cursor)
        except Exception:
            pass


def _lay_goi_y_cv_co_quyen(cursor, ung_vien_phu_hop_id, ngay_nghiep_vu=None):
    ngay_nghiep_vu = ngay_nghiep_vu or business_date()
    cursor.execute("""
        SELECT ViecLamID
        FROM UngVienPhuHopViecLam
        WHERE UngVienPhuHopID = ?
    """, (ung_vien_phu_hop_id,))
    row = cursor.fetchone()
    if row is None:
        return None, _loi("Không tìm thấy ứng viên phù hợp.", 404)
    viec_lam, error = _lay_viec_lam_co_quyen(cursor, row[0], ngay_nghiep_vu=ngay_nghiep_vu)
    if error is not None:
        return None, error
    if not viec_lam["DangNhanUngVien"]:
        return None, _loi("Ứng viên phù hợp này không còn khả dụng.", 404)

    _kiem_tra_schema_chu_ky(cursor)
    dia_diem_ids = _lay_dia_diem_ung_vien_phu_hop(cursor, viec_lam["ViecLamID"])
    if not dia_diem_ids:
        return None, _loi("Ứng viên phù hợp này không còn khả dụng.", 404)
    location_params = ",".join("?" for _ in dia_diem_ids)
    # Giữ đúng điều kiện của GET danh sách; không áp lại giới hạn CV 2 ngày.
    cursor.execute(f"""
        SELECT UVPH.UngVienPhuHopID, UVPH.UngVienID, UV.HoTen,
               UVPH.CVID, CV.TieuDeCV, UVPH.ViecLamID,
               VL.TieuDe AS TieuDeViecLam,
               CV.DuongDanFile, CV.TenFile, CV.LoaiFile,
               UVPH.MatchingID, UVPH.DiemPhuHop,
               KQ.DiemKyNang, KQ.DiemKinhNghiem, KQ.DiemHocVan,
               KQ.KyNangPhuHopJSON, KQ.KyNangThieuJSON, KQ.GiaiThich
        FROM UngVienPhuHopViecLam UVPH
        INNER JOIN ViecLam VL ON VL.ViecLamID = UVPH.ViecLamID
        INNER JOIN UngVien UV ON UV.UngVienID = UVPH.UngVienID
        INNER JOIN CV ON CV.CVID = UVPH.CVID AND CV.UngVienID = UVPH.UngVienID
        INNER JOIN KetQuaMatching KQ ON KQ.MatchingID = UVPH.MatchingID
                                   AND KQ.CVID = UVPH.CVID
                                   AND KQ.ViecLamID = UVPH.ViecLamID
        WHERE UVPH.UngVienPhuHopID = ? AND UVPH.ViecLamID = ?
          AND UV.DiaDiemID IN ({location_params})
          AND UVPH.DiemPhuHop > 60
          AND VL.TrangThai = 'DANG_TUYEN'
          AND (VL.HanUngTuyen IS NULL
               OR CAST(VL.HanUngTuyen AS date) >= ?)
          AND CV.LaCVMacDinh = 1 AND CV.TrangThai = 'HOAT_DONG'
          AND SYSDATETIME() <= UVPH.HanHienThi
          AND {_dieu_kien_chu_ky_hien_thi()}
          AND NOT EXISTS (
              SELECT 1 FROM CV AS MacDinhKhac
              WHERE MacDinhKhac.UngVienID = CV.UngVienID
                AND MacDinhKhac.LaCVMacDinh = 1 AND MacDinhKhac.CVID <> CV.CVID
          )
          AND NOT EXISTS (
              SELECT 1 FROM DonUngTuyen DUT WITH (HOLDLOCK)
              WHERE DUT.ViecLamID = UVPH.ViecLamID
                AND DUT.UngVienID = UVPH.UngVienID
                AND (
                    DUT.TrangThai IS NULL
                    OR DUT.TrangThai <> 'RUT_HO_SO'
                )
          )
    """, (ung_vien_phu_hop_id, viec_lam["ViecLamID"], *dia_diem_ids, ngay_nghiep_vu))
    columns = [column[0] for column in cursor.description]
    row = cursor.fetchone()
    if row is None:
        return None, _loi("Ứng viên phù hợp này không còn khả dụng.", 404)
    suggestion = dict(zip(columns, row))
    proof = assess_saved_matching(
        cursor, suggestion["CVID"], suggestion["ViecLamID"], suggestion["MatchingID"]
    )
    if proof.get("MatchingFreshness") != "FRESH":
        return None, (jsonify({
            "success": False,
            "code": "MATCHING_RECALCULATION_REQUIRED",
            "message": "Kết quả Matching cần tính lại hoặc chưa xác minh với CV/JD hiện tại.",
            **proof,
        }), 409)
    suggestion.update(proof)
    return suggestion, None


def _duong_dan_pdf_cv_an_toan(goi_y):
    """Chỉ trả file PDF thường, nằm trực tiếp trong thư mục upload CV."""
    thu_muc_files = files_root()
    thu_muc_cv = thu_muc_files / "cv"
    ten_file = goi_y["TenFile"]
    if ten_file is None or (isinstance(ten_file, str) and not ten_file.strip()):
        path_text = goi_y["DuongDanFile"]
        if not isinstance(path_text, str) or not path_text.strip():
            raise FileNotFoundError
        path_text = path_text.strip().replace("\\", "/")
        if path_text.startswith("/files/cv/"):
            path_text = path_text[1:]
        if path_text.startswith("files/cv/"):
            ten_file = path_text[len("files/cv/"):]
        else:
            # Hỗ trợ path tuyệt đối cũ chỉ khi vẫn nằm đúng thư mục CV.
            path = Path(path_text)
            try:
                if not path.is_absolute():
                    raise ValueError
                ten_file = str(path.relative_to(thu_muc_cv))
            except ValueError:
                raise _DuLieuKhongHopLe("Đường dẫn file CV không hợp lệ.") from None

    if (
        not isinstance(ten_file, str)
        or not ten_file
        or any(ord(char) < 32 or char in '<>:"/\\|?*' for char in ten_file)
        or ten_file != ten_file.rstrip(" .")
        or PureWindowsPath(ten_file).is_reserved()
        or Path(ten_file).suffix.lower() != ".pdf"
        or str(goi_y["LoaiFile"] or "pdf").strip().lower()
        not in ("pdf", ".pdf", "application/pdf")
    ):
        raise _DuLieuKhongHopLe("Đường dẫn hoặc định dạng file CV không hợp lệ.")

    duong_dan = thu_muc_cv / ten_file
    for directory in (thu_muc_files, thu_muc_cv):
        info = directory.lstat()
        if (
            not stat.S_ISDIR(info.st_mode)
            or getattr(info, "st_file_attributes", 0)
            & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
            or directory.resolve(strict=True) != directory
        ):
            raise _DuLieuKhongHopLe("Đường dẫn file CV không hợp lệ.")
    info = duong_dan.lstat()
    if (
        not stat.S_ISREG(info.st_mode)
        or getattr(info, "st_file_attributes", 0)
        & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
        or duong_dan.resolve(strict=True) != duong_dan
    ):
        raise _DuLieuKhongHopLe("Đường dẫn file CV không hợp lệ.")
    duong_dan.resolve(strict=True).relative_to(thu_muc_cv)
    return duong_dan, info


def _gia_tri_phan_tich_json(value):
    if isinstance(value, dict):
        return {key: _gia_tri_phan_tich_json(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_gia_tri_phan_tich_json(item) for item in value]
    if isinstance(value, (Decimal, float)):
        if not math.isfinite(float(value)):
            raise _DuLieuKhongHopLe("Dữ liệu phân tích CV đã lưu không hợp lệ.")
        return float(value)
    if hasattr(value, "isoformat"):
        return serialize_datetime(value)
    return value


@ung_vien_phu_hop_bp.route(
    "/nha-tuyen-dung/ung-vien-phu-hop/<int:ung_vien_phu_hop_id>/cv",
    methods=["GET"],
)
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("NhaTuyenDung")
def xem_cv_ung_vien_phu_hop(ung_vien_phu_hop_id):
    connection = cursor = file_cv = None
    da_giao_file = False
    try:
        connection = get_connection()
        connection.autocommit = False
        cursor = connection.cursor()
        ngay_nghiep_vu = business_date()
        cursor.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE")
        goi_y, error = _lay_goi_y_cv_co_quyen(cursor, ung_vien_phu_hop_id, ngay_nghiep_vu=ngay_nghiep_vu)
        if error is not None:
            return error
        duong_dan, info = _duong_dan_pdf_cv_an_toan(goi_y)
        file_cv = duong_dan.open("rb")
        opened_info = os.fstat(file_cv.fileno())
        if not stat.S_ISREG(opened_info.st_mode) or not os.path.samestat(info, opened_info):
            raise _DuLieuKhongHopLe("File CV đã thay đổi. Vui lòng thử lại.")
        response = send_file(
            file_cv, mimetype="application/pdf", as_attachment=False,
            download_name=f"cv-{goi_y['CVID']}.pdf",
            conditional=False, etag=False, max_age=0,
        )
        response.content_length = opened_info.st_size
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.call_on_close(file_cv.close)
        da_giao_file = True
        return response, 200
    except (FileNotFoundError, NotADirectoryError):
        return _loi("Không tìm thấy file CV trên hệ thống.", 404)
    except Exception as exc:
        return _xu_ly_loi(exc)
    finally:
        if file_cv is not None and not da_giao_file:
            try:
                file_cv.close()
            except Exception:
                pass
        try:
            _dong_ket_noi(connection, cursor)
        except Exception:
            pass


@ung_vien_phu_hop_bp.route(
    "/nha-tuyen-dung/ung-vien-phu-hop/<int:ung_vien_phu_hop_id>/phan-tich-cv",
    methods=["GET"],
)
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("NhaTuyenDung")
def phan_tich_cv_ung_vien_phu_hop(ung_vien_phu_hop_id):
    connection = cursor = None
    try:
        connection = get_connection()
        connection.autocommit = False
        cursor = connection.cursor()
        ngay_nghiep_vu = business_date()
        cursor.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE")
        goi_y, error = _lay_goi_y_cv_co_quyen(cursor, ung_vien_phu_hop_id, ngay_nghiep_vu=ngay_nghiep_vu)
        if error is not None:
            return error
        cursor.execute("""
            SELECT PC.PhanTichCVID, PC.CVID, PC.ModelName, PC.ModelVersion,
                   PC.TrangThai AS TrangThaiPhanTich, PC.TongSoKyNang,
                   PC.SoNamKinhNghiem, PC.KetQuaJSON, PC.ThoiGianPhanTich,
                   KQ.PhanTichCVID AS MatchingPhanTichCVID,
                   KQ.PhanTichJDID AS MatchingPhanTichJDID,
                   KQ.DiemTong AS DiemTongMatching,
                   PJ.PhanTichJDID, PJ.ViecLamID AS ViecLamJDID,
                   PJ.KetQuaJSON AS KetQuaJDJSON
            FROM KetQuaMatching KQ
            LEFT JOIN PhanTichCV PC ON PC.PhanTichCVID = KQ.PhanTichCVID
            LEFT JOIN PhanTichJD PJ ON PJ.PhanTichJDID = KQ.PhanTichJDID
            WHERE KQ.MatchingID = ? AND KQ.CVID = ? AND KQ.ViecLamID = ?
        """, (goi_y["MatchingID"], goi_y["CVID"], goi_y["ViecLamID"]))
        columns = [column[0] for column in cursor.description]
        row = cursor.fetchone()
        if row is None:
            return _loi("Không tìm thấy kết quả Matching được lưu.", 404)
        snapshot = dict(zip(columns, row))
        if (
            snapshot["MatchingPhanTichCVID"] is None
            or snapshot["MatchingPhanTichJDID"] is None
        ):
            raise _DuLieuKhongHopLe("Kết quả Matching thiếu liên kết bản phân tích gốc.")
        if snapshot["PhanTichCVID"] is None or snapshot["PhanTichJDID"] is None:
            return _loi("Không tìm thấy bản phân tích gốc của kết quả Matching.", 404)
        if (
            snapshot["CVID"] != goi_y["CVID"]
            or snapshot["ViecLamJDID"] != goi_y["ViecLamID"]
        ):
            raise _DuLieuKhongHopLe("Liên kết bản phân tích gốc không hợp lệ.")

        # Điểm tổng sao chép ở gợi ý phải vẫn thuộc cùng Matching đang hiển thị.
        try:
            diem_matching = float(snapshot["DiemTongMatching"])
            diem_goi_y = float(goi_y["DiemPhuHop"])
        except (ValueError, TypeError, OverflowError):
            raise _DuLieuKhongHopLe("Dữ liệu điểm Matching đã lưu không hợp lệ.") from None
        if (
            not math.isfinite(diem_matching)
            or not math.isfinite(diem_goi_y)
            or diem_matching != diem_goi_y
        ):
            raise _DuLieuKhongHopLe("Dữ liệu điểm Matching đã lưu không nhất quán.")

        # Chỉ dùng đúng hai snapshot gốc; không thay bằng lần phân tích mới nhất.
        ket_qua = {}
        for key in ("KetQuaJSON", "KetQuaJDJSON"):
            try:
                parsed = json.loads(snapshot[key])
                if not isinstance(parsed, dict):
                    raise ValueError
                ket_qua[key] = _gia_tri_phan_tich_json(parsed)
            except (ValueError, TypeError, UnicodeError, _DuLieuKhongHopLe):
                raise _DuLieuKhongHopLe("Dữ liệu bản phân tích CV/JD gốc không hợp lệ.") from None

        data = {key: snapshot[key] for key in (
            "PhanTichCVID", "CVID", "ModelName", "ModelVersion",
            "TrangThaiPhanTich", "TongSoKyNang", "SoNamKinhNghiem",
            "ThoiGianPhanTich",
        )}
        data.update({key: goi_y[key] for key in (
            "UngVienPhuHopID", "UngVienID", "HoTen", "CVID", "TieuDeCV",
            "ViecLamID", "TieuDeViecLam",
        )})
        data["KetQua"] = ket_qua["KetQuaJSON"]
        data["Matching"] = {key: goi_y[key] for key in (
            "MatchingID", "DiemPhuHop", "DiemKyNang", "DiemKinhNghiem",
            "DiemHocVan", "KyNangPhuHopJSON", "KyNangThieuJSON", "GiaiThich",
        )}
        data["Matching"]["GiaiThich"] = public_matching_explanation(
            data["Matching"]["GiaiThich"]
        )
        data["Matching"].update({key: goi_y[key] for key in (
            "MatchingFreshness", "MatchingFreshnessReason", "MatchingNeedsRecalculation",
            "TrangThaiDanhGia", "CanhBaoDanhGia", "TieuChiChuaDanhGia",
        )})
        data["Matching"].update({key: goi_y[key] for key in (
            "ScoringPolicy", "IsLegacyScoringPolicy", "ScoringDetails", "ScoreStatus",
        ) if key in goi_y})
        data["DanhGiaKyNangBatBuoc"] = _danh_gia_ky_nang_bat_buoc(
            cursor, goi_y["ViecLamID"], [goi_y["CVID"]]
        )[goi_y["CVID"]]
        response = jsonify({"success": True, "data": _gia_tri_phan_tich_json(data)})
        response.headers["Cache-Control"] = "private, no-store"
        return response, 200
    except Exception as exc:
        return _xu_ly_loi(exc)
    finally:
        try:
            _dong_ket_noi(connection, cursor)
        except Exception:
            pass
