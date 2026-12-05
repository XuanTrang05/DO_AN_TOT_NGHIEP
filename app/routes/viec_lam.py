from flask import Blueprint, jsonify, request, render_template
from app.database import get_connection
from app.auth_middleware import yeu_cau_dang_nhap, yeu_cau_vai_tro
from app.services.job_expiry_service import (
    acquire_job_deadline_lock,
    business_date,
    sync_expired_jobs,
)
from app.services.jd_requirement_source_service import (
    normalize_structured_experience, resolve_job_requirements, requirement_conflicts,
    JDRequirementValidationError,
)
from ai.jd_parser import evidence_kinh_nghiem_jd, evidence_hoc_van_jd, tim_hoc_van_jd

viec_lam_bp = Blueprint("viec_lam", __name__)


def _loi_nguon_yeu_cau(job):
    """Validate source agreement, not a CV or a new Matching score."""
    # Use the same section boundaries as the Matching writers/read feed. A
    # preferred subsection in the description must not swallow required text.
    parts = []
    if job.get("TieuDe"):
        parts.append(str(job["TieuDe"]))
    if job.get("MoTa"):
        parts.append("MÔ TẢ CÔNG VIỆC:\n" + str(job["MoTa"]))
    if job.get("YeuCau"):
        parts.append("YÊU CẦU:\n" + str(job["YeuCau"]))
    text = "\n\n".join(parts)
    experience = evidence_kinh_nghiem_jd(text)
    parsed = {"KinhNghiemEvidence": experience,
              "KinhNghiemToiThieu": experience.get("MinimumYears") or 0.0,
              "HocVan": tim_hoc_van_jd(text), "HocVanEvidence": evidence_hoc_van_jd(text)}
    return requirement_conflicts(resolve_job_requirements(job, parsed))


# =========================================================
# TRANG DANH SÁCH VIỆC LÀM
# =========================================================

@viec_lam_bp.route("/viec-lam-page", methods=["GET"])
def trang_viec_lam():
    return render_template("viec_lam/dashboard.html")


@viec_lam_bp.route("/ung-vien/viec-lam-phu-hop", methods=["GET"])
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("UngVien")
def danh_sach_viec_lam_phu_hop():
    """Current candidate/default CV only; SELECT and in-memory scoring only.

    This intentionally does not use the public-list expiry synchronizer or a
    Matching writer. The separate saved-recommendations page is unchanged.
    """
    # Only the selected workplace is client-supplied. Ownership/default CV
    # continue to come exclusively from the authenticated account/database.
    province_key = None
    if "MaTinhThanh" in request.args:
        values = request.args.getlist("MaTinhThanh")
        raw = values[0] if len(values) == 1 else ""
        parts = raw.split("-")
        invalid = (set(request.args) != {"MaTinhThanh"} or len(values) != 1
                   or len(parts) != 3 or parts[0] != "vn"
                   or parts[1] not in ("2025", "pre2025")
                   or len(parts[2]) != 2 or not parts[2].isascii() or not parts[2].isdecimal())
        if not invalid:
            try:
                from app.services.workplace_location_service import get_province
                invalid = get_province(raw) is None
            except Exception:
                response = jsonify({"success": False, "State": "UNAVAILABLE",
                                    "message": "Danh mục tỉnh/thành phố chưa khả dụng. Vui lòng thử lại."})
                response.headers["Cache-Control"] = "no-store"
                return response, 503
        province_key = raw
        location_id, location_scope = None, "DIA_DIEM"
    else:
        location_values = request.args.getlist("DiaDiemID")
        scope_values = request.args.getlist("PhamViDiaDiem")
        location_scope = scope_values[0] if len(scope_values) == 1 else "DIA_DIEM"
        raw_location = location_values[0] if len(location_values) == 1 else None
        location_id = None
        if (isinstance(raw_location, str) and raw_location.isascii()
                and raw_location.isdecimal() and 0 < len(raw_location) <= 10
                and raw_location[0] != "0"):
            location_id = int(raw_location)
        invalid = (not {"DiaDiemID"}.issubset(request.args)
                or not set(request.args).issubset({"DiaDiemID", "PhamViDiaDiem"})
                or len(scope_values) > 1 or location_scope not in ("DIA_DIEM", "TINH_THANH")
                or location_id is None or not 0 < location_id <= 2147483647)
    if invalid:
        response = jsonify({
            "success": False, "State": "INVALID_REQUEST",
            "message": "Vui lòng chọn một địa điểm làm việc hợp lệ. Danh sách chỉ sử dụng CV mặc định của tài khoản đang đăng nhập.",
        })
        response.headers["Cache-Control"] = "no-store"
        return response, 400

    # Invalid/missing selections must not even import the heavy parser modules.
    try:
        from app.services.candidate_suitable_jobs_service import (
            SuitableJobsError, get_candidate_suitable_jobs,
        )
    except Exception:
        response = jsonify({
            "success": False, "State": "UNAVAILABLE",
            "message": "Chức năng việc làm phù hợp chưa khả dụng. Vui lòng thử lại.",
        })
        response.headers["Cache-Control"] = "no-store"
        return response, 503

    connection = cursor = None
    payload = None
    status = 200
    failed = False
    try:
        connection = get_connection()
        connection.autocommit = False
        cursor = connection.cursor()
        if province_key is not None:
            payload = get_candidate_suitable_jobs(cursor, request.user["TaiKhoanID"], province_key=province_key)
        else:
            payload = get_candidate_suitable_jobs(cursor, request.user["TaiKhoanID"], location_id, location_scope)
        # Prepare JSON before ending the read transaction; never leak driver,
        # parser, filesystem or source-data details in an error response.
        response = jsonify(payload)
    except SuitableJobsError as error:
        status = error.status
        response = jsonify({"success": False, "State": error.state,
                            "message": error.message})
    except Exception:
        failed = True
    finally:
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
        status = 500
        response = jsonify({
            "success": False, "State": "UNAVAILABLE",
            "message": "Không thể tải việc làm phù hợp. Vui lòng thử lại.",
        })
    response.headers["Cache-Control"] = "no-store"
    return response, status


@viec_lam_bp.route("/nha-tuyen-dung/viec-lam-page", methods=["GET"])
def trang_viec_lam_nha_tuyen_dung():
    return render_template("nha_tuyen_dung/viec_lam.html", jobs_scope="company")


@viec_lam_bp.route("/nha-tuyen-dung/viec-lam-cua-toi-page", methods=["GET"])
def trang_viec_lam_cua_toi_nha_tuyen_dung():
    return render_template("nha_tuyen_dung/viec_lam.html", jobs_scope="mine")


@viec_lam_bp.route("/nha-tuyen-dung/dang-tin-page", methods=["GET"])
def trang_dang_tin_nha_tuyen_dung():
    return render_template("nha_tuyen_dung/dang_tin.html")


# =========================================================
# THỐNG KÊ TIN TUYỂN DỤNG ADMIN — CHỈ ĐỌC, KHÔNG ĐỒNG BỘ HẾT HẠN
# =========================================================

@viec_lam_bp.route("/admin/thong-ke/viec-lam", methods=["GET"])
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("Admin")
def thong_ke_viec_lam_admin():
    connection = None
    cursor = None
    data = None
    failed = False
    try:
        ngay_nghiep_vu = business_date()
        connection = get_connection()
        connection.autocommit = False
        cursor = connection.cursor()
        # One aggregate covers every row. A deadline is inclusive in Vietnam;
        # only active/paused rows become effectively expired, never DA_DONG.
        cursor.execute("""
            SELECT S.TrangThaiHieuLuc, COUNT_BIG(*) AS SoLuong
            FROM (
                SELECT CASE
                    WHEN VL.TrangThai IN ('DANG_TUYEN', 'TAM_DUNG')
                         AND VL.HanUngTuyen IS NOT NULL
                         AND CAST(VL.HanUngTuyen AS date) < ?
                    THEN 'HET_HAN'
                    ELSE VL.TrangThai
                END AS TrangThaiHieuLuc
                FROM dbo.ViecLam AS VL
            ) AS S
            GROUP BY S.TrangThaiHieuLuc
            ORDER BY S.TrangThaiHieuLuc
        """, (ngay_nghiep_vu,))
        known_states = ("DANG_TUYEN", "TAM_DUNG", "HET_HAN", "DA_DONG")
        counts = dict.fromkeys(known_states, 0)
        for status, total in cursor.fetchall():
            if not isinstance(status, str) or type(total) is not int or total < 0:
                raise ValueError("Invalid job statistics")
            counts[status] = counts.get(status, 0) + total
        data = {
            "TongSoTin": sum(counts.values()),
            "DangTuyen": counts["DANG_TUYEN"],
            "TamDung": counts["TAM_DUNG"],
            "HetHan": counts["HET_HAN"],
            "DaDong": counts["DA_DONG"],
            # MAIN CK_ViecLam_TrangThai permits only the four known states;
            # there is currently no job-lock status, column or operation.
            "BiKhoa": 0,
            "HoTroKhoaTin": False,
            "Khac": sum(total for status, total in counts.items() if status not in known_states),
            "TheoTrangThai": [{"TrangThai": status, "SoLuong": total} for status, total in counts.items()],
            "NgayNghiepVu": ngay_nghiep_vu.isoformat(),
        }
    except Exception:
        failed = True
    finally:
        # End the read transaction explicitly; no commit or expiry/notice service.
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
        response = jsonify({"success": False, "message": "Không thể tải thống kê tin tuyển dụng. Vui lòng thử lại."})
        response.headers["Cache-Control"] = "no-store"
        return response, 500
    response = jsonify({"success": True, "data": data})
    response.headers["Cache-Control"] = "no-store"
    return response


# =========================================================
# 1. DANH SÁCH VIỆC LÀM (CÔNG KHAI)
# =========================================================

@viec_lam_bp.route("/viec-lam", methods=["GET"])
def danh_sach_viec_lam():
    # GET is always read-only; retain chi_doc=1 for existing clients.
    chi_doc_values = request.args.getlist("chi_doc")
    if "chi_doc" in request.args and chi_doc_values != ["1"]:
        return jsonify({
            "success": False,
            "message": "Tham số chi_doc chỉ chấp nhận một giá trị 1."
        }), 400
    connection = None
    cursor = None
    read_failed = False
    response = None
    try:
        connection = get_connection()
        connection.autocommit = False
        cursor = connection.cursor()
        # Keep every stored row and the existing JSON shape. Expiry is a
        # SELECT projection, with the same inclusive Vietnam date
        # rule as the synchronizer; closed/other states are never rewritten.
        trang_thai_sql = """CASE
                    WHEN VL.TrangThai IN ('DANG_TUYEN', 'TAM_DUNG')
                         AND VL.HanUngTuyen IS NOT NULL
                         AND CAST(VL.HanUngTuyen AS date) < ?
                    THEN 'HET_HAN'
                    ELSE VL.TrangThai
                END AS TrangThai"""

        sql = f"""
            SELECT
                VL.ViecLamID,
                VL.NguoiDangID,
                VL.TieuDe,
                VL.MoTa,
                VL.YeuCau,
                VL.QuyenLoi,
                VL.DiaDiem,
                VL.HinhThucLamViec,
                VL.MucLuongMin,
                VL.MucLuongMax,
                VL.MucLuongHienThi,
                VL.KinhNghiemToiThieu,
                VL.TrinhDoToiThieu,
                VL.SoLuongTuyen,
                VL.NgayDang,
                VL.HanUngTuyen,
                {trang_thai_sql},

                VL.CongTyID,
                CT.TenCongTy,
                CT.TrangThaiXacMinh,
                NTD.HoTen AS TenNguoiDang,

                NN.NganhNgheID,
                NN.TenNganh

            FROM ViecLam VL

            LEFT JOIN CongTy CT
                ON VL.CongTyID = CT.CongTyID

            LEFT JOIN NhaTuyenDung NTD
                ON VL.NguoiDangID = NTD.NhaTuyenDungID

            LEFT JOIN NganhNghe NN
                ON VL.NganhNgheID = NN.NganhNgheID

            ORDER BY VL.ViecLamID DESC
        """
        cursor.execute(sql, (business_date(),))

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

        response = jsonify({
            "success": True,
            "total": len(data),
            "data": data
        })
    except Exception:
        read_failed = True
    finally:
        if connection is not None:
            try:
                connection.rollback()
            except Exception:
                read_failed = True
        for resource in (cursor, connection):
            if resource is not None:
                try:
                    resource.close()
                except Exception:
                    read_failed = True
    if read_failed:
        return jsonify({
            "success": False,
            "message": "Không thể tải danh sách tin tuyển dụng. Vui lòng thử lại."
        }), 500
    return response



# =========================================================
# DANH SACH VIEC LAM CONG KHAI CHO TRANG CHU
# GET /viec-lam-public
# =========================================================

@viec_lam_bp.route(
    "/viec-lam-public",
    methods=["GET"]
)
def danh_sach_viec_lam_public():

    connection = None
    cursor = None
    read_failed = False
    response = None

    try:

        connection = get_connection()
        connection.autocommit = False
        cursor = connection.cursor()
        # Deadline filtering does not require persisting status or notices.
        ngay_nghiep_vu = business_date()

        cursor.execute("""
            SELECT
                VL.ViecLamID,
                VL.NguoiDangID,
                VL.TieuDe,
                VL.MoTa,
                VL.YeuCau,
                VL.QuyenLoi,
                VL.DiaDiem,
                VL.HinhThucLamViec,
                VL.MucLuongMin,
                VL.MucLuongMax,
                VL.MucLuongHienThi,
                VL.KinhNghiemToiThieu,
                VL.TrinhDoToiThieu,
                VL.SoLuongTuyen,
                VL.NgayDang,
                VL.HanUngTuyen,
                VL.TrangThai,

                VL.CongTyID,
                CT.TenCongTy,
                CT.TrangThaiXacMinh,
                NTD.HoTen AS TenNguoiDang,

                NN.NganhNgheID,
                NN.TenNganh

            FROM ViecLam VL

            LEFT JOIN CongTy CT
                ON VL.CongTyID = CT.CongTyID

            LEFT JOIN NhaTuyenDung NTD
                ON VL.NguoiDangID = NTD.NhaTuyenDungID

            LEFT JOIN NganhNghe NN
                ON VL.NganhNgheID = NN.NganhNgheID

            WHERE
                VL.TrangThai = 'DANG_TUYEN'

                AND
                (
                    VL.HanUngTuyen IS NULL
                    OR
                    CAST(VL.HanUngTuyen AS date)
                        >= ?
                )

            ORDER BY
                VL.NgayDang DESC,
                VL.ViecLamID DESC
        """, (ngay_nghiep_vu,))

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

                if hasattr(
                    value,
                    "isoformat"
                ):
                    value = value.isoformat()

                item[column] = value

            data.append(item)

        response = jsonify({
            "success": True,
            "total": len(data),
            "data": data
        })

    except Exception:
        read_failed = True

    finally:

        if connection is not None:
            try:
                connection.rollback()
            except Exception:
                read_failed = True
        for resource in (cursor, connection):
            if resource is not None:
                try:
                    resource.close()
                except Exception:
                    read_failed = True
    if read_failed:
        return jsonify({
            "success": False,
            "message": "Không thể tải danh sách tin tuyển dụng. Vui lòng thử lại."
        }), 500
    return response, 200



# =========================================================
# 2. KỸ NĂNG YÊU CẦU CỦA VIỆC LÀM (CÔNG KHAI)
# =========================================================

@viec_lam_bp.route("/viec-lam/<int:viec_lam_id>/ky-nang", methods=["GET"])
def ky_nang_viec_lam(viec_lam_id):
    connection = None
    try:
        connection = get_connection()
        cursor = connection.cursor()

        cursor.execute("""
            SELECT
                VLKN.ViecLamID,
                VLKN.KyNangID,
                KN.TenKyNang,
                KN.NhomKyNang,
                VLKN.MucDoYeuCau,
                VLKN.BatBuoc,
                VLKN.SoNamKinhNghiem

            FROM ViecLam_KyNang VLKN

            INNER JOIN KyNang KN
                ON VLKN.KyNangID = KN.KyNangID

            WHERE VLKN.ViecLamID = ?

            ORDER BY
                VLKN.BatBuoc DESC,
                KN.TenKyNang
        """, (viec_lam_id,))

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
            "ViecLamID": viec_lam_id,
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


def _id_duong_hop_le(value):
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _quyen_quan_tri_hop_le(value):
    return type(value) in (bool, int) and value in (0, 1)


def _thong_tin_ntd_hop_le(thong_tin_ntd):
    if not isinstance(thong_tin_ntd, dict):
        return False

    return (
        _id_duong_hop_le(thong_tin_ntd.get("NhaTuyenDungID"))
        and "CongTyID" in thong_tin_ntd
        and (
            thong_tin_ntd["CongTyID"] is None
            or _id_duong_hop_le(thong_tin_ntd["CongTyID"])
        )
        and _quyen_quan_tri_hop_le(thong_tin_ntd.get("LaQuanTriVien"))
        and (
            thong_tin_ntd["CongTyID"] is not None
            or not thong_tin_ntd["LaQuanTriVien"]
        )
    )


def _lay_thong_tin_nha_tuyen_dung(cursor, tai_khoan_id, *, khoa_membership=False):
    """Lấy hồ sơ NTD duy nhất và liên kết công ty hợp lệ, nếu có."""
    # Mutation callers keep the profile and membership (or their absence)
    # stable until the same transaction commits or rolls back.
    khoa_sql = "WITH (HOLDLOCK)" if khoa_membership else ""
    cursor.execute(f"""
        SELECT NhaTuyenDungID
        FROM NhaTuyenDung {khoa_sql}
        WHERE TaiKhoanID = ?
    """, (tai_khoan_id,))
    nha_tuyen_dung_rows = cursor.fetchall()

    if not nha_tuyen_dung_rows:
        return None, (jsonify({
            "success": False,
            "message": "Không tìm thấy hồ sơ Nhà tuyển dụng của tài khoản này"
        }), 404)

    if len(nha_tuyen_dung_rows) != 1:
        return None, (jsonify({
            "success": False,
            "message": "Dữ liệu bất thường: tài khoản có nhiều hồ sơ Nhà tuyển dụng"
        }), 409)

    nha_tuyen_dung_id = nha_tuyen_dung_rows[0][0]
    if not _id_duong_hop_le(nha_tuyen_dung_id):
        return None, (jsonify({
            "success": False,
            "message": "Dữ liệu bất thường: hồ sơ Nhà tuyển dụng không hợp lệ"
        }), 409)

    cursor.execute(f"""
        SELECT NTDCT.CongTyID, NTDCT.LaQuanTriVien, CT.CongTyID AS CongTyTonTaiID
        FROM NhaTuyenDung_CongTy NTDCT {khoa_sql}
        LEFT JOIN CongTy CT ON NTDCT.CongTyID = CT.CongTyID
        WHERE NTDCT.NhaTuyenDungID = ?
    """, (nha_tuyen_dung_id,))
    cong_ty_rows = cursor.fetchall()

    if not cong_ty_rows:
        return {
            "NhaTuyenDungID": nha_tuyen_dung_id,
            "CongTyID": None,
            "LaQuanTriVien": False,
        }, None

    if len(cong_ty_rows) != 1:
        return None, (jsonify({
            "success": False,
            "message": "Dữ liệu bất thường: Nhà tuyển dụng có nhiều liên kết công ty"
        }), 409)

    cong_ty_id, la_quan_tri_vien, cong_ty_ton_tai_id = cong_ty_rows[0]
    if (
        not _id_duong_hop_le(cong_ty_id)
        or not _id_duong_hop_le(cong_ty_ton_tai_id)
        or cong_ty_id != cong_ty_ton_tai_id
        or not _quyen_quan_tri_hop_le(la_quan_tri_vien)
    ):
        return None, (jsonify({
            "success": False,
            "message": "Dữ liệu bất thường: liên kết công ty hoặc quyền Nhà tuyển dụng không hợp lệ"
        }), 409)

    return {
        "NhaTuyenDungID": nha_tuyen_dung_id,
        "CongTyID": cong_ty_id,
        "LaQuanTriVien": la_quan_tri_vien == 1,
    }, None


def _co_quyen_quan_ly_viec_lam(thong_tin_ntd, nguoi_dang_id, cong_ty_id):
    """Tin cá nhân thuộc người đăng; tin công ty cần thành viên hiện tại."""
    if not _thong_tin_ntd_hop_le(thong_tin_ntd) or not _id_duong_hop_le(nguoi_dang_id):
        return False

    la_nguoi_dang = nguoi_dang_id == thong_tin_ntd["NhaTuyenDungID"]
    if cong_ty_id is None:
        return la_nguoi_dang

    return (
        _id_duong_hop_le(cong_ty_id)
        and cong_ty_id == thong_tin_ntd["CongTyID"]
        and (la_nguoi_dang or thong_tin_ntd["LaQuanTriVien"] == 1)
    )


def _dieu_kien_quan_ly_viec_lam(thong_tin_ntd):
    """Trả về điều kiện SQL cho alias cố định VL cùng tham số quyền quản lý."""
    if not _thong_tin_ntd_hop_le(thong_tin_ntd):
        return "(1 = 0)", ()

    nha_tuyen_dung_id = thong_tin_ntd["NhaTuyenDungID"]
    dieu_kien_ca_nhan = "(VL.CongTyID IS NULL AND VL.NguoiDangID = ?)"
    cong_ty_id = thong_tin_ntd["CongTyID"]
    if cong_ty_id is None:
        return dieu_kien_ca_nhan, (nha_tuyen_dung_id,)

    if thong_tin_ntd["LaQuanTriVien"]:
        dieu_kien_cong_ty = "(VL.CongTyID = ? AND VL.NguoiDangID > 0)"
        tham_so_cong_ty = (cong_ty_id,)
    else:
        dieu_kien_cong_ty = "(VL.CongTyID = ? AND VL.NguoiDangID = ?)"
        tham_so_cong_ty = (cong_ty_id, nha_tuyen_dung_id)

    return (
        f"({dieu_kien_ca_nhan} OR {dieu_kien_cong_ty})",
        (nha_tuyen_dung_id,) + tham_so_cong_ty,
    )


# =========================================================
# 3. TẠO BÀI TUYỂN DỤNG MỚI (CHỈ NHÀ TUYỂN DỤNG)
# =========================================================

def _chuan_hoa_muc_luong_hien_thi(value):
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Mức lương hiển thị phải là chuỗi hoặc null.")

    value = value.strip()
    try:
        # Match NVARCHAR(200) storage and the frontend maxlength in UTF-16 units.
        do_dai = len(value.encode("utf-16-le")) // 2
    except UnicodeEncodeError:
        raise ValueError("Mức lương hiển thị chứa ký tự không hợp lệ.") from None
    if do_dai > 200:
        raise ValueError("Mức lương hiển thị không được vượt quá 200 ký tự.")
    return value or None


def _kiem_tra_dia_diem_va_han_ung_tuyen(dia_diem, han_ung_tuyen, ngay_nghiep_vu):
    """Validate actual workplace text and a date-only deadline before any DML."""
    import re
    from datetime import date, datetime

    errors = {}
    if not isinstance(dia_diem, str) or not dia_diem.strip():
        errors["DiaDiem"] = "Vui lòng nhập địa điểm làm việc thực tế."
    else:
        try:
            size = len(dia_diem.encode("utf-16-le")) // 2
        except UnicodeEncodeError:
            size = -1
        if size < 0 or size > 255 or any(ord(char) < 32 for char in dia_diem):
            errors["DiaDiem"] = "Địa điểm làm việc không hợp lệ hoặc vượt quá 255 ký tự."

    deadline = None
    if isinstance(han_ung_tuyen, datetime):
        deadline = han_ung_tuyen.date()
    elif type(han_ung_tuyen) is date:
        deadline = han_ung_tuyen
    elif isinstance(han_ung_tuyen, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", han_ung_tuyen):
        try:
            deadline = date.fromisoformat(han_ung_tuyen)
        except ValueError:
            pass
    if deadline is None:
        errors["HanUngTuyen"] = "Vui lòng chọn hạn ứng tuyển hợp lệ theo định dạng yyyy-mm-dd."
    elif deadline < ngay_nghiep_vu:
        errors["HanUngTuyen"] = "Hạn ứng tuyển không được ở trong quá khứ theo ngày Việt Nam."
    return errors


def _chuan_hoa_chung_chi_yeu_cau(value):
    """Only job requirement names; never candidate certificate IDs or files."""
    if not isinstance(value, list) or len(value) > 20:
        raise ValueError("Chứng chỉ yêu cầu phải là danh sách không quá 20 tên chứng chỉ.")
    names = []
    seen = set()
    for name in value:
        if not isinstance(name, str):
            raise ValueError("Tên chứng chỉ yêu cầu phải là văn bản.")
        name = name.strip()
        try:
            size = len(name.encode("utf-16-le")) // 2
        except UnicodeEncodeError:
            size = -1
        if (not name or size < 0 or size > 200 or not name.isprintable()
                or "[" in name or "]" in name):
            raise ValueError("Tên chứng chỉ không hợp lệ hoặc vượt quá 200 ký tự.")
        # Match the browser's Vietnamese lowercase identity without Unicode
        # normalization or case-fold expansions that merge distinct names.
        key = name.lower()
        if key not in seen:
            seen.add(key)
            names.append(name)
    return names


def _tach_chung_chi_yeu_cau(yeu_cau):
    """Read only our strict terminal section; leave arbitrary legacy text intact."""
    if not isinstance(yeu_cau, str):
        raise ValueError("Yêu cầu tuyển dụng phải là văn bản.")
    start = "[Chứng chỉ yêu cầu]\n"
    end = "\n[/Chứng chỉ yêu cầu]"
    index = yeu_cau.rfind(start)
    if index < 0 or not yeu_cau.endswith(end):
        return yeu_cau, []
    if index and not yeu_cau[:index].endswith("\n\n"):
        return yeu_cau, []
    content = yeu_cau[index + len(start):-len(end)]
    lines = content.split("\n")
    if not lines or any(not line.startswith("- ") for line in lines):
        return yeu_cau, []
    raw_names = [line[2:] for line in lines]
    try:
        names = _chuan_hoa_chung_chi_yeu_cau(raw_names)
    except ValueError:
        return yeu_cau, []
    if names != raw_names:
        return yeu_cau, []
    return (yeu_cau[:index - 2] if index else ""), names


def _ghep_chung_chi_yeu_cau(yeu_cau, names):
    """Store explicit requirements in existing YeuCau, with no schema changes."""
    normalized = _chuan_hoa_chung_chi_yeu_cau(names)
    base, _ = _tach_chung_chi_yeu_cau(yeu_cau)
    if not normalized:
        return base
    section = "[Chứng chỉ yêu cầu]\n" + "\n".join("- " + name for name in normalized)
    section += "\n[/Chứng chỉ yêu cầu]"
    return base + "\n\n" + section if base else section


@viec_lam_bp.route("/viec-lam", methods=["POST"])
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("NhaTuyenDung")
def tao_viec_lam():
    """Current membership determines scope; an explicit scope must match it."""
    connection = None
    cursor = None
    try:
        user = request.user
        tai_khoan_id = user["TaiKhoanID"]
        data = request.get_json() or {}

        if not isinstance(data, dict):
            return jsonify({"success": False, "message": "Dữ liệu bài tuyển dụng không hợp lệ."}), 400

        tieu_de = data.get("TieuDe")
        mo_ta = data.get("MoTa", "")
        yeu_cau = data.get("YeuCau", "")
        quyen_loi = data.get("QuyenLoi", "")
        dia_diem = data.get("DiaDiem", "")
        hinh_thuc = data.get("HinhThucLamViec", "ToanThoiGian")
        muc_luong_min = data.get("MucLuongMin")
        muc_luong_max = data.get("MucLuongMax")
        kinh_nghiem = data.get("KinhNghiemToiThieu")
        trinh_do = data.get("TrinhDoToiThieu", "")
        so_luong = data.get("SoLuongTuyen", 1)
        han_ung_tuyen = data.get("HanUngTuyen")
        nganh_nghe_id = data.get("NganhNgheID")
        pham_vi_dang_tin = data.get("PhamViDangTin")

        if not tieu_de:
            return jsonify({"success": False, "message": "Tiêu đề công việc không được để trống"}), 400

        if "PhamViDangTin" in data and (
            not isinstance(pham_vi_dang_tin, str)
            or pham_vi_dang_tin not in ("CA_NHAN", "CONG_TY")
        ):
            return jsonify({
                "success": False,
                "message": "PhamViDangTin phải là CA_NHAN hoặc CONG_TY."
            }), 400

        try:
            muc_luong_hien_thi = _chuan_hoa_muc_luong_hien_thi(data.get("MucLuongHienThi"))
        except ValueError as error:
            return jsonify({"success": False, "message": str(error)}), 400

        connection = get_connection()
        connection.autocommit = False
        cursor = connection.cursor()
        ngay_nghiep_vu = business_date()
        acquire_job_deadline_lock(cursor)

        thong_tin_ntd, loi = _lay_thong_tin_nha_tuyen_dung(
            cursor, tai_khoan_id, khoa_membership=True
        )
        if loi:
            connection.rollback()
            return loi

        cong_ty_id = thong_tin_ntd["CongTyID"]
        nha_tuyen_dung_id = thong_tin_ntd["NhaTuyenDungID"]

        if pham_vi_dang_tin == "CONG_TY" and cong_ty_id is None:
            connection.rollback()
            return jsonify({
                "success": False,
                "message": "Nhà tuyển dụng chưa được liên kết với công ty"
            }), 403

        if pham_vi_dang_tin == "CA_NHAN" and cong_ty_id is not None:
            connection.rollback()
            return jsonify({
                "success": False,
                "message": "Nhà tuyển dụng đã thuộc công ty chỉ được đăng tin dưới danh nghĩa công ty."
            }), 403

        errors = _kiem_tra_dia_diem_va_han_ung_tuyen(dia_diem, han_ung_tuyen, ngay_nghiep_vu)
        if errors:
            connection.rollback()
            return jsonify({"success": False, "message": next(iter(errors.values())), "errors": errors}), 400

        if "ChungChiYeuCau" in data:
            try:
                yeu_cau = _ghep_chung_chi_yeu_cau(yeu_cau, data["ChungChiYeuCau"])
            except ValueError as error:
                connection.rollback()
                return jsonify({"success": False, "message": str(error),
                                "errors": {"ChungChiYeuCau": str(error)}}), 400

        try:
            kinh_nghiem = normalize_structured_experience(kinh_nghiem)
            source_errors = _loi_nguon_yeu_cau({
                "TieuDe": tieu_de, "MoTa": mo_ta, "YeuCau": yeu_cau,
                "KinhNghiemToiThieu": kinh_nghiem, "TrinhDoToiThieu": trinh_do,
            })
        except JDRequirementValidationError as error:
            connection.rollback()
            return jsonify({"success": False, "code": error.code,
                            "message": next(iter(error.errors.values())), "errors": error.errors}), 400
        if source_errors:
            connection.rollback()
            return jsonify({"success": False, "code": "JD_REQUIREMENTS_CONFLICT",
                            "message": "Yêu cầu tuyển dụng mâu thuẫn. Vui lòng chỉnh thông tin cho nhất quán.",
                            "errors": source_errors}), 422

        cursor.execute("""
            INSERT INTO ViecLam (
                CongTyID, NguoiDangID, NganhNgheID, TieuDe, MoTa, YeuCau, QuyenLoi,
                DiaDiem, HinhThucLamViec, MucLuongMin, MucLuongMax, MucLuongHienThi,
                KinhNghiemToiThieu, TrinhDoToiThieu, SoLuongTuyen,
                NgayDang, HanUngTuyen, TrangThai
            )
            OUTPUT INSERTED.ViecLamID
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, GETDATE(), ?, N'DANG_TUYEN')
        """, (
            cong_ty_id, nha_tuyen_dung_id, nganh_nghe_id, tieu_de, mo_ta, yeu_cau, quyen_loi,
            dia_diem, hinh_thuc, muc_luong_min, muc_luong_max, muc_luong_hien_thi,
            kinh_nghiem, trinh_do, so_luong, han_ung_tuyen
        ))
        viec_lam_moi_id = cursor.fetchone()[0]
        sync_expired_jobs(cursor, today=ngay_nghiep_vu, viec_lam_id=viec_lam_moi_id)

        connection.commit()

        return jsonify({"success": True, "message": "Tạo bài tuyển dụng thành công"}), 201

    except Exception:
        if connection: connection.rollback()
        return jsonify({"success": False, "message": "Chưa thể tạo bài tuyển dụng. Vui lòng thử lại."}), 500
    finally:
        if cursor: cursor.close()
        if connection: connection.close()


# =========================================================
# 4. CẬP NHẬT BÀI TUYỂN DỤNG (NGƯỜI ĐĂNG / QUẢN TRỊ VIÊN CÔNG TY)
# =========================================================

@viec_lam_bp.route("/viec-lam/<int:viec_lam_id>", methods=["PUT"])
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("NhaTuyenDung")
def cap_nhat_viec_lam(viec_lam_id):
    connection = None
    cursor = None
    try:
        user = request.user
        tai_khoan_id = user["TaiKhoanID"]
        data = request.get_json() or {}

        if not isinstance(data, dict):
            return jsonify({"success": False, "message": "Dữ liệu bài tuyển dụng không hợp lệ."}), 400

        connection = get_connection()
        connection.autocommit = False
        cursor = connection.cursor()
        ngay_nghiep_vu = business_date()
        acquire_job_deadline_lock(cursor)

        thong_tin_ntd, loi = _lay_thong_tin_nha_tuyen_dung(
            cursor, tai_khoan_id, khoa_membership=True
        )
        if loi:
            connection.rollback()
            return loi

        cursor.execute("""
            SELECT VL.NguoiDangID, VL.CongTyID, VL.DiaDiem, VL.HanUngTuyen, VL.YeuCau,
                   VL.TieuDe, VL.MoTa, VL.KinhNghiemToiThieu, VL.TrinhDoToiThieu
            FROM ViecLam VL WITH (UPDLOCK, HOLDLOCK)
            WHERE VL.ViecLamID = ?
        """, (viec_lam_id,))

        row = cursor.fetchone()
        if not row or not _co_quyen_quan_ly_viec_lam(thong_tin_ntd, row[0], row[1]):
            connection.rollback()
            return jsonify({"success": False, "message": "Không tìm thấy bài đăng hoặc bạn không có quyền sửa"}), 403

        dia_diem_hieu_luc = data["DiaDiem"] if "DiaDiem" in data else row[2]
        han_hieu_luc = data["HanUngTuyen"] if "HanUngTuyen" in data else row[3]
        errors = _kiem_tra_dia_diem_va_han_ung_tuyen(dia_diem_hieu_luc, han_hieu_luc, ngay_nghiep_vu)
        if errors:
            connection.rollback()
            return jsonify({"success": False, "message": next(iter(errors.values())), "errors": errors}), 400

        # A free-text workplace edit must not retain a conflicting structured
        # province from the old job. Never infer a new location ID from text.
        thay_doi_dia_diem = "DiaDiem" in data and data["DiaDiem"] != row[2]

        if "ChungChiYeuCau" in data:
            try:
                base_yeu_cau = data.get("YeuCau")
                if base_yeu_cau is None:
                    base_yeu_cau = row[4] if row[4] is not None else ""
                data = dict(data)
                data["YeuCau"] = _ghep_chung_chi_yeu_cau(base_yeu_cau, data["ChungChiYeuCau"])
            except ValueError as error:
                connection.rollback()
                return jsonify({"success": False, "message": str(error),
                                "errors": {"ChungChiYeuCau": str(error)}}), 400

        co_muc_luong_hien_thi = "MucLuongHienThi" in data
        try:
            muc_luong_hien_thi = _chuan_hoa_muc_luong_hien_thi(data.get("MucLuongHienThi"))
        except ValueError as error:
            connection.rollback()
            return jsonify({"success": False, "message": str(error)}), 400

        has_experience = "KinhNghiemToiThieu" in data
        try:
            experience = normalize_structured_experience(data.get("KinhNghiemToiThieu")) if has_experience else None
            source_errors = {}
            if set(data) & {"TieuDe", "MoTa", "YeuCau", "KinhNghiemToiThieu", "TrinhDoToiThieu"}:
                effective = {key: data[key] if data.get(key) is not None else saved
                             for key, saved in (("TieuDe", row[5]), ("MoTa", row[6]),
                                                ("YeuCau", row[4]), ("TrinhDoToiThieu", row[8]))}
                effective["KinhNghiemToiThieu"] = experience if has_experience else row[7]
                source_errors = _loi_nguon_yeu_cau(effective)
        except JDRequirementValidationError as error:
            connection.rollback()
            return jsonify({"success": False, "code": error.code,
                            "message": next(iter(error.errors.values())), "errors": error.errors}), 400
        if source_errors:
            connection.rollback()
            return jsonify({"success": False, "code": "JD_REQUIREMENTS_CONFLICT",
                            "message": "Yêu cầu tuyển dụng mâu thuẫn. Vui lòng chỉnh thông tin cho nhất quán.",
                            "errors": source_errors}), 422

        # Preserve an already expired job's terminal state even if this edit
        # extends its deadline. Both syncs affect only this authorized job and
        # share the edit transaction; rejected/failed edits commit nothing.
        sync_expired_jobs(cursor, today=ngay_nghiep_vu, viec_lam_id=viec_lam_id)

        cursor.execute("""
            UPDATE ViecLam
            SET TieuDe = COALESCE(?, TieuDe),
                MoTa = COALESCE(?, MoTa),
                YeuCau = COALESCE(?, YeuCau),
                QuyenLoi = COALESCE(?, QuyenLoi),
                DiaDiem = COALESCE(?, DiaDiem),
                HinhThucLamViec = COALESCE(?, HinhThucLamViec),
                MucLuongMin = COALESCE(?, MucLuongMin),
                MucLuongMax = COALESCE(?, MucLuongMax),
                MucLuongHienThi = CASE WHEN ? = 1 THEN ? ELSE MucLuongHienThi END,
                KinhNghiemToiThieu = CASE WHEN ? = 1 THEN ? ELSE KinhNghiemToiThieu END,
                TrinhDoToiThieu = COALESCE(?, TrinhDoToiThieu),
                SoLuongTuyen = COALESCE(?, SoLuongTuyen),
                HanUngTuyen = COALESCE(?, HanUngTuyen),
                NganhNgheID = COALESCE(?, NganhNgheID),
                DiaDiemID = CASE WHEN ? = 1 THEN NULL ELSE DiaDiemID END
            WHERE ViecLamID = ?
        """, (
            data.get("TieuDe"), data.get("MoTa"), data.get("YeuCau"),
            data.get("QuyenLoi"), data.get("DiaDiem"), data.get("HinhThucLamViec"),
            data.get("MucLuongMin"), data.get("MucLuongMax"),
            int(co_muc_luong_hien_thi), muc_luong_hien_thi, int(has_experience), experience,
            data.get("TrinhDoToiThieu"), data.get("SoLuongTuyen"), data.get("HanUngTuyen"),
            data.get("NganhNgheID"), int(thay_doi_dia_diem), viec_lam_id
        ))
        if cursor.rowcount != 1:
            raise RuntimeError("Job update did not affect exactly one authorized record")
        sync_expired_jobs(cursor, today=ngay_nghiep_vu, viec_lam_id=viec_lam_id)

        connection.commit()
        return jsonify({"success": True, "message": "Cập nhật bài tuyển dụng thành công"}), 200

    except Exception:
        if connection: connection.rollback()
        return jsonify({"success": False, "message": "Chưa thể cập nhật bài tuyển dụng. Vui lòng thử lại."}), 500
    finally:
        if cursor: cursor.close()
        if connection: connection.close()


# =========================================================

# =========================================================
# CAP NHAT TRANG THAI TUYEN DUNG
#
# DANG_TUYEN -> TAM_DUNG / DA_DONG
# TAM_DUNG   -> DANG_TUYEN / DA_DONG
# DA_DONG / HET_HAN -> ket thuc, khong mo lai
# =========================================================

@viec_lam_bp.route(
    "/nha-tuyen-dung/viec-lam/<int:viec_lam_id>/trang-thai",
    methods=["PUT"]
)
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("NhaTuyenDung", "Admin")
def cap_nhat_trang_thai_viec_lam(
    viec_lam_id
):

    connection = None
    cursor = None

    try:

        tai_khoan_id = request.user.get("TaiKhoanID")
        la_admin_he_thong = request.user.get("VaiTro") == "Admin"
        if not _id_duong_hop_le(tai_khoan_id):
            return jsonify({"success": False, "message": "Tài khoản không hợp lệ."}), 403

        data = request.get_json() or {}

        trang_thai_moi = str(
            data.get(
                "TrangThaiMoi",
                ""
            )
        ).strip().upper()

        # System moderation may close either ownership type, but cannot grant
        # recruiters' edit/pause/reopen rights to Admin through this route.
        if la_admin_he_thong and trang_thai_moi != "DA_DONG":
            return jsonify({"success": False, "message": "Admin chỉ được đóng tin tuyển dụng."}), 403

        trang_thai_hop_le = {
            "DANG_TUYEN",
            "TAM_DUNG",
            "DA_DONG"
        }

        if (
            trang_thai_moi
            not in trang_thai_hop_le
        ):

            return jsonify({
                "success": False,
                "message":
                    "Tr\u1ea1ng th\u00e1i m\u1edbi kh\u00f4ng h\u1ee3p l\u1ec7."
            }), 400


        connection = get_connection()
        connection.autocommit = False
        cursor = connection.cursor()
        ngay_nghiep_vu = business_date()
        acquire_job_deadline_lock(cursor)


        # -------------------------------------------------
        # Kiểm tra người đăng hoặc quản trị viên của công ty sở hữu tin.
        # -------------------------------------------------

        thong_tin_ntd = None
        if not la_admin_he_thong:
            thong_tin_ntd, loi = _lay_thong_tin_nha_tuyen_dung(
                cursor, tai_khoan_id, khoa_membership=True
            )
            if loi:
                connection.rollback()
                return loi

        cursor.execute(
            """
            SELECT TOP 1
                VL.TrangThai,

                CASE
                    WHEN
                        VL.HanUngTuyen IS NULL
                        OR
                        CAST(VL.HanUngTuyen AS date) >= ?
                    THEN 1
                    ELSE 0
                END AS ConHanUngTuyen,
                VL.NguoiDangID,
                VL.CongTyID

            FROM ViecLam VL WITH (UPDLOCK, HOLDLOCK)

            WHERE
                VL.ViecLamID = ?
            """,
            (
                ngay_nghiep_vu,
                viec_lam_id,
            )
        )

        row = cursor.fetchone()


        if not row or (not la_admin_he_thong and not _co_quyen_quan_ly_viec_lam(thong_tin_ntd, row[2], row[3])):

            connection.rollback()
            return jsonify({
                "success": False,
                "message":
                    "Không tìm thấy bài tuyển dụng hoặc bạn không có quyền quản lý tin."
            }), 404 if la_admin_he_thong else 403


        trang_thai_cu = str(
            row[0] or ""
        ).strip().upper()

        con_han = bool(
            row[1]
        )

        # A stale stored state must not let an overdue job be paused, closed or
        # reopened. Compute the effective state without writing on rejection.
        if trang_thai_cu in {"DANG_TUYEN", "TAM_DUNG"} and not con_han:
            trang_thai_cu = "HET_HAN"


        chuyen_hop_le = {

            "DANG_TUYEN": {
                "TAM_DUNG",
                "DA_DONG"
            },

            "TAM_DUNG": {
                "DANG_TUYEN",
                "DA_DONG"
            },

            "DA_DONG": set(),
            "HET_HAN": set()
        }


        if (
            trang_thai_cu
            not in chuyen_hop_le
        ):

            connection.rollback()
            return jsonify({
                "success": False,
                "message":
                    "Tr\u1ea1ng th\u00e1i hi\u1ec7n t\u1ea1i c\u1ee7a "
                    "b\u00e0i tuy\u1ec3n d\u1ee5ng kh\u00f4ng h\u1ee3p l\u1ec7."
            }), 409


        if (
            trang_thai_moi
            ==
            trang_thai_cu
        ):

            connection.rollback()
            return jsonify({
                "success": False,
                "message":
                    "B\u00e0i tuy\u1ec3n d\u1ee5ng \u0111\u00e3 \u1edf "
                    "tr\u1ea1ng th\u00e1i n\u00e0y."
            }), 409


        if (
            trang_thai_moi
            not in
            chuyen_hop_le[
                trang_thai_cu
            ]
        ):

            connection.rollback()
            return jsonify({
                "success": False,
                "message":
                    "Kh\u00f4ng th\u1ec3 chuy\u1ec3n t\u1eeb "
                    f"{trang_thai_cu} "
                    "sang "
                    f"{trang_thai_moi}."
            }), 409


        # Neu mo lai tu TAM_DUNG thi han ung tuyen
        # van phai con hieu luc.

        if (
            trang_thai_moi
            ==
            "DANG_TUYEN"
            and
            not con_han
        ):

            connection.rollback()
            return jsonify({
                "success": False,
                "message":
                    "Kh\u00f4ng th\u1ec3 m\u1edf l\u1ea1i \u1ee9ng tuy\u1ec3n "
                    "v\u00ec b\u00e0i \u0111\u00e3 h\u1ebft h\u1ea1n. "
                    "H\u00e3y c\u1eadp nh\u1eadt h\u1ea1n \u1ee9ng tuy\u1ec3n tr\u01b0\u1edbc."
            }), 409


        cursor.execute(
            """
            UPDATE ViecLam

            SET
                TrangThai = ?,
                NgayCapNhat = SYSDATETIME()

            WHERE
                ViecLamID = ?
                AND
                TrangThai = ?
            """,
            (
                trang_thai_moi,
                viec_lam_id,
                trang_thai_cu
            )
        )


        if cursor.rowcount != 1:

            connection.rollback()

            return jsonify({
                "success": False,
                "message":
                    "Tr\u1ea1ng th\u00e1i b\u00e0i tuy\u1ec3n d\u1ee5ng "
                    "\u0111\u00e3 thay \u0111\u1ed5i. Vui l\u00f2ng t\u1ea3i l\u1ea1i."
            }), 409


        connection.commit()


        return jsonify({
            "success": True,
            "message":
                "C\u1eadp nh\u1eadt tr\u1ea1ng th\u00e1i tuy\u1ec3n d\u1ee5ng "
                "th\u00e0nh c\u00f4ng.",
            "data": {
                "ViecLamID":
                    viec_lam_id,

                "TrangThaiCu":
                    trang_thai_cu,

                "TrangThaiMoi":
                    trang_thai_moi
            }
        }), 200


    except Exception as e:

        if connection:
            connection.rollback()

        return jsonify({
            "success": False,
            "message": "Không thể cập nhật trạng thái tin tuyển dụng. Vui lòng thử lại."
        }), 500


    finally:

        if cursor:
            cursor.close()

        if connection:
            connection.close()



def _co_du_lieu_phu_thuoc_viec_lam(cursor, viec_lam_id):
    """Protect incoming FK rows (including cascades) and known logical links.

    The caller holds an exclusive parent lock in the delete transaction. Only
    job-skill assignments may be removed with an otherwise unreferenced job.
    Missing or unfamiliar relationship metadata must never enable deletion.
    """
    cursor.execute("""
        SELECT FK.object_id, S.name, T.name, C.name, RC.name,
               FK.is_disabled, FK.is_not_trusted
        FROM sys.foreign_keys AS FK
        INNER JOIN sys.foreign_key_columns AS FKC
            ON FKC.constraint_object_id = FK.object_id
        INNER JOIN sys.tables AS T ON T.object_id = FKC.parent_object_id
        INNER JOIN sys.schemas AS S ON S.schema_id = T.schema_id
        INNER JOIN sys.columns AS C ON C.object_id = FKC.parent_object_id
            AND C.column_id = FKC.parent_column_id
        INNER JOIN sys.columns AS RC ON RC.object_id = FKC.referenced_object_id
            AND RC.column_id = FKC.referenced_column_id
        WHERE FK.referenced_object_id = OBJECT_ID(N'dbo.ViecLam', N'U')
        ORDER BY FK.object_id, FKC.constraint_column_id
    """)
    relationships = cursor.fetchall()
    seen_ids = set()
    targets = set()
    for fk_id, schema, table, column, referenced, disabled, untrusted in relationships:
        if (not _id_duong_hop_le(fk_id) or fk_id in seen_ids
                or any(not isinstance(name, str) or not name for name in (schema, table, column))
                or referenced != "ViecLamID"
                or type(disabled) not in (bool, int) or disabled != 0
                or type(untrusted) not in (bool, int) or untrusted != 0):
            raise ValueError("Dependency metadata requires review")
        seen_ids.add(fk_id)
        targets.add((schema, table, column))
    # These relationships are present in the checked-in SQL Server schema.
    # Also inspect any additional FK instead of silently skipping new tables.
    expected = {
        ("dbo", table, "ViecLamID") for table in (
            "DonUngTuyen", "GoiYViecLam", "KetQuaMatching", "LichSuGoiY",
            "PhanTichJD", "PhucLoi", "UngVienPhuHopViecLam",
            "ViecLamDaLuu", "ViecLam_KyNang",
        )
    }
    if not expected.issubset(targets):
        raise ValueError("Dependency metadata is incomplete")
    for schema, table, column in sorted(targets):
        if (schema, table, column) == ("dbo", "ViecLam_KyNang", "ViecLamID"):
            continue
        # Identifiers originate exclusively from system metadata; quote them
        # as identifiers, while the job identifier remains a bound parameter.
        qualified = ".".join("[" + name.replace("]", "]]") + "]" for name in (schema, table))
        field = "[" + column.replace("]", "]]") + "]"
        cursor.execute(f"SELECT TOP 1 1 FROM {qualified} WITH (HOLDLOCK) WHERE {field} = ?", (viec_lam_id,))
        if cursor.fetchone() is not None:
            return True
    # Notifications link to jobs by URL, without a job FK. Use exact path and
    # parameter boundaries (job 11 must never accidentally match job 110).
    links = (
        f"/nha-tuyen-dung/viec-lam-page?viec_lam_id={viec_lam_id}",
        f"/nha-tuyen-dung/viec-lam-cua-toi-page?viec_lam_id={viec_lam_id}",
    )
    cursor.execute("""
        SELECT TOP 1 1 FROM dbo.ThongBao WITH (HOLDLOCK)
        WHERE LienKet IN (?, ?)
           OR LEFT(LienKet, LEN(?)) = ?
           OR LEFT(LienKet, LEN(?)) = ?
    """, (links[0], links[1], links[0] + "&", links[0] + "&", links[1] + "&", links[1] + "&"))
    return cursor.fetchone() is not None


# 5. XÓA BÀI TUYỂN DỤNG (NGƯỜI ĐĂNG / QUẢN TRỊ VIÊN CÔNG TY / ADMIN)
# =========================================================

@viec_lam_bp.route("/viec-lam/<int:viec_lam_id>", methods=["DELETE"])
@yeu_cau_dang_nhap
def xoa_viec_lam(viec_lam_id):
    connection = None
    cursor = None
    try:
        user = request.user
        vai_tro = user.get("VaiTro")
        tai_khoan_id = user.get("TaiKhoanID")
        if vai_tro not in {"Admin", "NhaTuyenDung"} or not _id_duong_hop_le(tai_khoan_id):
            return jsonify({"success": False, "message": "Bạn không có quyền xóa"}), 403

        connection = get_connection()
        connection.autocommit = False
        cursor = connection.cursor()
        acquire_job_deadline_lock(cursor)

        thong_tin_ntd = None
        if vai_tro == "NhaTuyenDung":
            thong_tin_ntd, loi = _lay_thong_tin_nha_tuyen_dung(
                cursor, tai_khoan_id, khoa_membership=True
            )
            if loi:
                connection.rollback()
                return loi

        # The X lock blocks concurrent FK inserts while dependencies are checked.
        # Admin has system-wide authority; company admins still use membership.
        cursor.execute("""
            SELECT VL.NguoiDangID, VL.CongTyID
            FROM ViecLam VL WITH (XLOCK, HOLDLOCK)
            WHERE VL.ViecLamID = ?
        """, (viec_lam_id,))
        row = cursor.fetchone()
        if not row:
            connection.rollback()
            return jsonify({"success": False, "message": "Không tìm thấy bài tuyển dụng"}), 404
        if vai_tro != "Admin" and not _co_quyen_quan_ly_viec_lam(thong_tin_ntd, row[0], row[1]):
            connection.rollback()
            return jsonify({"success": False, "message": "Bạn không có quyền xóa"}), 403

        try:
            co_phu_thuoc = _co_du_lieu_phu_thuoc_viec_lam(cursor, viec_lam_id)
        except ValueError:
            connection.rollback()
            return jsonify({"success": False, "message": "Chưa xác minh được dữ liệu liên quan. Tin chưa bị xóa; hãy đóng tin hoặc liên hệ quản trị."}), 409
        if co_phu_thuoc:
            connection.rollback()
            return jsonify({"success": False, "message": "Không thể xóa tin có hồ sơ, phân tích hoặc dữ liệu liên quan. Hãy dùng Đóng tin để giữ lịch sử."}), 409

        cursor.execute("DELETE FROM ViecLam_KyNang WHERE ViecLamID = ?", (viec_lam_id,))
        cursor.execute("DELETE FROM ViecLam WHERE ViecLamID = ?", (viec_lam_id,))
        if cursor.rowcount != 1:
            connection.rollback()
            return jsonify({"success": False, "message": "Tin đã thay đổi. Chưa xóa tin; vui lòng tải lại."}), 409

        connection.commit()
        return jsonify({"success": True, "message": "Xóa bài tuyển dụng thành công"}), 200

    except Exception as e:
        if connection: connection.rollback()
        # A concurrent/previously unknown FK must not trigger cascade cleanup
        # or expose table names and SQL Server connection details to clients.
        if getattr(e, "args", ()) and e.args[0] == "23000":
            return jsonify({"success": False, "message": "Không thể xóa tin có dữ liệu liên quan. Hãy dùng Đóng tin để giữ lịch sử."}), 409
        return jsonify({"success": False, "message": "Không thể xóa tin tuyển dụng. Vui lòng thử lại."}), 500
    finally:
        if cursor: cursor.close()
        if connection: connection.close()
