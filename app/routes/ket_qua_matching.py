from flask import Blueprint, jsonify, request, render_template

from app.database import get_connection
from app.utils.datetime_utils import serialize_datetime
from app.auth_middleware import yeu_cau_dang_nhap, yeu_cau_vai_tro
from app.services.cv_job_matching_service import calculate_cv_job_matching
from app.services.cv_summary_service import CVSummaryError
from app.services.jd_requirement_source_service import JDRequirementsConflict
from app.services.matching_input_service import public_matching_explanation
from app.services.matching_assessment_service import assess_saved_matching
from app.services.matching_result_display_service import (
    load_saved_matching_display, public_matching_score,
)
from app.services.suitable_candidate_location_service import matching_desired_location_ids
from app.services.job_expiry_service import business_date
from app.services.suitable_candidate_cycle_sql import (
    CycleSchemaError, cycle_visibility_sql, ensure_cycle_schema,
)
from app.services.matching_service import (
    CV_MODEL_NAME,
    CV_MODEL_VERSION,
    JD_MODEL_NAME,
    JD_MODEL_VERSION,
    MATCHING_MODEL_NAME,
    MATCHING_MODEL_VERSION,
    tim_duong_dan_cv,
    to_json,
    phan_tram_diem,
    tinh_diem_ky_nang_phan_tram,
)

# Giữ export các helper/model ở trên cho goi_y_viec_lam.py hiện tại.
ket_qua_matching_bp = Blueprint("ket_qua_matching", __name__)


class _PhamViDiaDiemKhongHopLe(ValueError):
    pass


def _dieu_kien_dia_diem_goi_y(cursor, dieu_kien_quan_ly, params_quan_ly, ngay):
    # Chỉ đọc nơi làm việc của tin đã qua phạm vi quyền; chưa đọc CV/Matching.
    # HOLDLOCK giữ cùng dữ liệu địa điểm đến truy vấn kết quả trong transaction.
    cursor.execute(f"""
        SELECT VL.ViecLamID, VL.DiaDiemID, VL.DiaDiem, VL.MoTa, VL.YeuCau,
               DD.DiaDiemID AS WorkplaceLocationID,
               DD.Tinh_ThanhPho AS WorkplaceProvince
        FROM ViecLam VL WITH (HOLDLOCK)
        LEFT JOIN DiaDiem DD WITH (HOLDLOCK) ON DD.DiaDiemID = VL.DiaDiemID
        WHERE ({dieu_kien_quan_ly}) AND VL.TrangThai = 'DANG_TUYEN'
          AND (VL.HanUngTuyen IS NULL OR CAST(VL.HanUngTuyen AS date) >= ?)
        ORDER BY VL.ViecLamID
    """, (*params_quan_ly, ngay))
    columns = [column[0] for column in cursor.description]
    jobs = [dict(zip(columns, row)) for row in cursor.fetchall()]
    if not jobs:
        return "1 = 0", ()
    cursor.execute("""
        SELECT DiaDiemID, Tinh_ThanhPho FROM DiaDiem WITH (HOLDLOCK)
        ORDER BY DiaDiemID
    """)
    locations = cursor.fetchall()
    grouped = {}
    seen = set()
    for job in jobs:
        identifier = job["ViecLamID"]
        if (type(identifier) is not int or not 0 < identifier <= 2147483647
                or identifier in seen):
            raise _PhamViDiaDiemKhongHopLe()
        seen.add(identifier)
        desired = matching_desired_location_ids(job, locations)
        if desired:
            grouped.setdefault(desired, []).append(identifier)
    predicates, params = [], []
    for desired, job_ids in grouped.items():
        if len(params_quan_ly) + 1 + len(params) + len(job_ids) + len(desired) > 2000:
            raise _PhamViDiaDiemKhongHopLe()
        jobs_sql = ",".join("?" for _ in job_ids)
        desired_sql = ",".join("?" for _ in desired)
        predicates.append(f"(VL.ViecLamID IN ({jobs_sql}) AND UV.DiaDiemID IN ({desired_sql}))")
        params.extend((*job_ids, *desired))
    return " OR ".join(predicates) if predicates else "1 = 0", tuple(params)


@ket_qua_matching_bp.route(
    "/ai-matching-page",
    methods=["GET"]
)
def trang_ai_matching():

    return render_template(
        "matching/dashboard.html"
    )


@ket_qua_matching_bp.route(
    "/ket-qua-matching",
    methods=["GET"]
)
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("UngVien", "NhaTuyenDung")
def danh_sach_ket_qua_matching():

    connection = None
    cursor = None

    try:

        connection = get_connection()
        connection.autocommit = False
        cursor = connection.cursor()

        tai_khoan_id = request.user["TaiKhoanID"]
        if request.user["VaiTro"] == "UngVien":
            dieu_kien = "UV.TaiKhoanID = ?"
            params = (tai_khoan_id,)
        else:
            # Import lazily because existing matching consumers import this module.
            from app.routes.viec_lam import (
                _dieu_kien_quan_ly_viec_lam,
                _lay_thong_tin_nha_tuyen_dung,
            )

            thong_tin_ntd, loi = _lay_thong_tin_nha_tuyen_dung(
                cursor, tai_khoan_id
            )
            if loi is not None:
                return loi
            dieu_kien_viec_lam, params_viec_lam = _dieu_kien_quan_ly_viec_lam(
                thong_tin_ntd
            )
            # Only the recruiter suggestion-access branch needs cycle columns.
            # Candidate-owned history and application relationships stay intact.
            ensure_cycle_schema(cursor)
            ngay_nghiep_vu = business_date()
            dieu_kien_dia_diem, params_dia_diem = _dieu_kien_dia_diem_goi_y(
                cursor, dieu_kien_viec_lam, params_viec_lam, ngay_nghiep_vu,
            )
            # Managing a job alone does not expose privately calculated CVs.
            # Preserve application history, including withdrawn applications;
            # suggestions must still satisfy the existing GET eligibility rules.
            dieu_kien = f"""
                ({dieu_kien_viec_lam})
                AND (
                    EXISTS (
                        SELECT 1 FROM DonUngTuyen DUT
                        WHERE DUT.ViecLamID = KQ.ViecLamID
                          AND DUT.CVID = KQ.CVID
                          AND DUT.UngVienID = UV.UngVienID
                    )
                    OR EXISTS (
                        SELECT 1 FROM UngVienPhuHopViecLam UVPH
                        WHERE UVPH.MatchingID = KQ.MatchingID
                          AND UVPH.ViecLamID = KQ.ViecLamID
                          AND UVPH.CVID = KQ.CVID
                          AND UVPH.UngVienID = UV.UngVienID
                          AND UVPH.DiemPhuHop > 60
                          AND VL.TrangThai = 'DANG_TUYEN'
                          AND (VL.HanUngTuyen IS NULL
                               OR CAST(VL.HanUngTuyen AS date) >= ?)
                          AND ({dieu_kien_dia_diem})
                          AND CV.LaCVMacDinh = 1
                          AND CV.TrangThai = 'HOAT_DONG'
                          AND SYSDATETIME() <= UVPH.HanHienThi
                          AND {cycle_visibility_sql()}
                          AND NOT EXISTS (
                              SELECT 1 FROM CV AS MacDinhKhac
                              WHERE MacDinhKhac.UngVienID = CV.UngVienID
                                AND MacDinhKhac.LaCVMacDinh = 1
                                AND MacDinhKhac.CVID <> CV.CVID
                          )
                          AND NOT EXISTS (
                              SELECT 1 FROM DonUngTuyen DUTKhac
                              WHERE DUTKhac.ViecLamID = UVPH.ViecLamID
                                AND DUTKhac.UngVienID = UVPH.UngVienID
                                AND (DUTKhac.TrangThai IS NULL
                                     OR DUTKhac.TrangThai <> 'RUT_HO_SO')
                          )
                    )
                )
            """
            params = (*params_viec_lam, ngay_nghiep_vu, *params_dia_diem)

        cursor.execute(f"""
            SELECT
                KQ.MatchingID,
                KQ.CVID,
                KQ.ViecLamID,
                KQ.PhanTichCVID,
                KQ.PhanTichJDID,
                KQ.ModelName,
                KQ.ModelVersion,
                KQ.DiemTong,
                KQ.DiemKyNang,
                KQ.DiemKinhNghiem,
                KQ.DiemHocVan,
                KQ.DiemViTri,
                KQ.DiemSemantic,
                KQ.KyNangPhuHopJSON,
                KQ.KyNangThieuJSON,
                KQ.GiaiThich,
                KQ.ThoiGianTinh,

                CV.TieuDeCV,

                UV.UngVienID,

                VL.TieuDe,

                VL.CongTyID,
                CT.TenCongTy

            FROM KetQuaMatching KQ

            INNER JOIN CV
                ON KQ.CVID = CV.CVID

            INNER JOIN UngVien UV
                ON CV.UngVienID = UV.UngVienID

            INNER JOIN ViecLam VL
                ON KQ.ViecLamID = VL.ViecLamID

            LEFT JOIN CongTy CT
                ON VL.CongTyID = CT.CongTyID

            WHERE {dieu_kien}

            ORDER BY
                KQ.MatchingID DESC
        """, params)

        columns = [
            column[0]
            for column in cursor.description
        ]

        rows = cursor.fetchall()

        data = []
        assessment_cache = {}

        for row in rows:

            item = {}

            for i, column in enumerate(columns):

                value = row[i]

                if hasattr(value, "isoformat"):
                    value = serialize_datetime(value)

                if column == "GiaiThich":
                    value = public_matching_explanation(value)
                if column in ('DiemTong', 'DiemKyNang', 'DiemKinhNghiem',
                              'DiemHocVan', 'DiemViTri', 'DiemSemantic'):
                    value = public_matching_score(value)
                item[column] = value

            data.append(item)
            stored_score = item.get('DiemTong')
            assessment = assess_saved_matching(cursor, item.get('CVID'),
                                               item.get('ViecLamID'),
                                               item.get('MatchingID'), cache=assessment_cache)
            item.update(assessment)
            if assessment.get('MatchingFreshness') != 'FRESH':
                for key in ('DiemTong', 'DiemPhuHop', 'DiemKyNang', 'DiemKinhNghiem',
                            'DiemHocVan', 'DiemViTri', 'DiemSemantic'):
                    if key in item:
                        item[key] = None
            item.update(load_saved_matching_display(cursor, item, stored_score=stored_score))
            # Legacy key stays compatible but now uses this result's exact CV
            # snapshot, never the account profile or a different default CV.
            item['HoTen'] = item['ThongTinUngVien']['HoTen']

        return jsonify({
            "success": True,
            "total": len(data),
            "data": data
        })

    except _PhamViDiaDiemKhongHopLe:
        return jsonify({
            "success": False,
            "message": "Chưa thể xác minh phạm vi địa điểm ứng viên phù hợp. Vui lòng thử lại sau.",
        }), 409

    except CycleSchemaError:
        return jsonify({
            "success": False,
            "message": "Cấu trúc chu kỳ ứng viên phù hợp chưa sẵn sàng. Vui lòng hoàn tất migration trước khi sử dụng.",
        }), 409

    except Exception:

        return jsonify({
            "success": False,
            "message": "Kh\u00f4ng th\u1ec3 t\u1ea3i k\u1ebft qu\u1ea3 matching l\u00fac n\u00e0y. Vui l\u00f2ng th\u1eed l\u1ea1i."
        }), 500

    finally:

        if cursor:
            try:
                cursor.close()
            except Exception:
                pass

        if connection:
            try:
                connection.rollback()
            except Exception:
                pass
            finally:
                try:
                    connection.close()
                except Exception:
                    pass


@ket_qua_matching_bp.route("/ket-qua-matching/tinh", methods=["POST"])
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("UngVien")
def tinh_ket_qua_matching():
    connection = None
    cursor = None
    try:
        tai_khoan_id = request.user["TaiKhoanID"]
        body = request.get_json(silent=True) or {}
        if not isinstance(body, dict):
            return jsonify({
                "success": False,
                "message": "Dữ liệu JSON không hợp lệ",
            }), 400
        cvid = body.get("CVID")
        viec_lam_id = body.get("ViecLamID")
        if cvid is None:
            return jsonify({"success": False, "message": "Thiếu CVID"}), 400
        if viec_lam_id is None:
            return jsonify({"success": False, "message": "Thiếu ViecLamID"}), 400
        try:
            cvid = int(cvid)
            viec_lam_id = int(viec_lam_id)
        except (TypeError, ValueError):
            return jsonify({
                "success": False,
                "message": "CVID và ViecLamID phải là số nguyên",
            }), 400

        connection = get_connection()
        connection.autocommit = False
        cursor = connection.cursor()
        cursor.execute("""
            SELECT CV.CVID
            FROM CV
            INNER JOIN UngVien UV ON CV.UngVienID = UV.UngVienID
            WHERE CV.CVID = ? AND UV.TaiKhoanID = ?
        """, (cvid, tai_khoan_id))
        if cursor.fetchone() is None:
            return jsonify({
                "success": False,
                "message": "Không tìm thấy CV hoặc CV không thuộc tài khoản của bạn",
            }), 403

        data = calculate_cv_job_matching(cvid, viec_lam_id, cursor=cursor)
        if data.get('MatchingNeedsRecalculation'):
            return jsonify({
                'success': False,
                'message': 'Kết quả Matching cần tính lại hoặc chưa xác minh được đầu vào hiện tại.',
                'data': data,
            }), 409
        connection.commit()
        return jsonify({
            "success": True,
            "message": ("Không có tiêu chí JD áp dụng để tính mức độ phù hợp."
                        if data.get("ScoreStatus") == "NO_APPLICABLE_CRITERIA"
                        else "Matching CV - việc làm thành công"),
            "data": data,
        }), 201
    except JDRequirementsConflict as error:
        if connection:
            connection.rollback()
        return jsonify({"success": False, "State": error.code, "code": error.code,
                        "message": error.message, "errors": error.errors}), 409
    except CVSummaryError as error:
        if connection:
            try:
                connection.rollback()
            except Exception:
                pass
        return jsonify({
            "success": False,
            "State": error.code,
            "message": "Vui lòng phân tích và kiểm tra CV đã chọn trước khi tính Matching.",
        }), 409
    except Exception:
        if connection:
            try:
                connection.rollback()
            except Exception:
                pass
        return jsonify({
            "success": False,
            "message": "Chưa thể tính Matching CV - việc làm. Vui lòng thử lại.",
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
