from flask import Blueprint, jsonify, request, render_template

from app.database import get_connection
from app.services.job_expiry_service import business_date, run_job_expiry_sync
from app.auth_middleware import (
    yeu_cau_dang_nhap,
    yeu_cau_vai_tro,
)

from ai.pdf_parser import trich_xuat_text_tu_pdf
from ai.cv_ai_parser import phan_tich_cv
from ai.jd_parser import phan_tich_jd
from ai.matching_engine import tinh_matching, TRONG_SO
from app.services.matching_input_service import METADATA_KEY
from app.services.matching_assessment_service import public_assessment_fields
from app.services.matching_result_display_service import public_matching_score
from app.services.cv_summary_service import (
    load_current_saved_summary, verify_saved_summary, CVSummaryError,
)
from app.services.matching_service import lock_matching_summary_inputs, new_matching_scoring_metadata
from app.services.jd_requirement_source_service import (
    resolve_job_requirements, ensure_job_requirements, JDRequirementsConflict,
)
from app.services.matching_metadata_service import (
    capture_pipeline_contract,
    capture_cv_context,
    complete_cv_context,
    build_current_matching_metadata,
    finalize_matching_metadata,
)

# Dùng lại đúng helper + version model của Matching API đã chốt
from app.routes.ket_qua_matching import (
    tim_duong_dan_cv,
    to_json,
    phan_tram_diem,
    tinh_diem_ky_nang_phan_tram,
    CV_MODEL_NAME,
    CV_MODEL_VERSION,
    JD_MODEL_NAME,
    JD_MODEL_VERSION,
    MATCHING_MODEL_NAME,
    MATCHING_MODEL_VERSION,
)


goi_y_viec_lam_bp = Blueprint(
    "goi_y_viec_lam",
    __name__
)


RECOMMENDATION_MODEL_NAME = "rule-based-recommendation"
RECOMMENDATION_MODEL_VERSION = "v1"


# =========================================================
# TRANG GIAO DIỆN GỢI Ý VIỆC LÀM
# =========================================================

@goi_y_viec_lam_bp.route(
    "/goi-y-viec-lam-page",
    methods=["GET"]
)
def trang_goi_y_viec_lam():

    return render_template(
        "goi_y_viec_lam/dashboard.html"
    )



# =========================================================
# HELPER
# =========================================================

def _lay_ung_vien_id(cursor, tai_khoan_id):

    cursor.execute(
        """
        SELECT UngVienID
        FROM UngVien
        WHERE TaiKhoanID = ?
        """,
        (tai_khoan_id,)
    )

    row = cursor.fetchone()

    return row[0] if row else None


def _ghep_jd_text(tieu_de, mo_ta, yeu_cau):

    parts = []

    if tieu_de:
        parts.append(str(tieu_de))

    if mo_ta:
        parts.append(
            "MÔ TẢ CÔNG VIỆC:\n"
            + str(mo_ta)
        )

    if yeu_cau:
        parts.append(
            "YÊU CẦU:\n"
            + str(yeu_cau)
        )

    return "\n\n".join(parts)


def _gop_ky_nang(data):

    if not data:
        return []

    required = data.get("BatBuoc") or []
    preferred = data.get("UuTien") or []

    result = []

    for skill in required + preferred:

        if skill not in result:
            result.append(skill)

    return result


def _tao_ly_do_goi_y(
    diem,
    ky_nang_phu_hop,
    ky_nang_thieu
):

    matched = _gop_ky_nang(
        ky_nang_phu_hop
    )

    missing = _gop_ky_nang(
        ky_nang_thieu
    )

    matched_text = (
        ", ".join(matched[:5])
        if matched
        else "chưa có"
    )

    missing_text = (
        ", ".join(missing[:5])
        if missing
        else "không có"
    )

    return (
        f"Mức độ phù hợp {diem}%. "
        f"Kỹ năng phù hợp: {matched_text}. "
        f"Kỹ năng còn thiếu: {missing_text}."
    )


# =========================================================
# GET - DANH SÁCH GỢI Ý CỦA ỨNG VIÊN ĐANG ĐĂNG NHẬP
# =========================================================

@goi_y_viec_lam_bp.route(
    "/goi-y-viec-lam",
    methods=["GET"]
)
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("UngVien")
def danh_sach_goi_y_viec_lam():

    connection = None
    cursor = None

    try:

        user = request.user
        tai_khoan_id = user["TaiKhoanID"]

        connection = get_connection()
        connection.autocommit = False
        cursor = connection.cursor()
        ngay_nghiep_vu = business_date()

        ung_vien_id = _lay_ung_vien_id(
            cursor,
            tai_khoan_id
        )

        if not ung_vien_id:

            return jsonify({
                "success": False,
                "message":
                    "Không tìm thấy hồ sơ Ứng viên"
            }), 404

        cursor.execute(
            """
            SELECT
                GY.GoiYID,
                GY.UngVienID,
                GY.ViecLamID,
                GY.MatchingID,
                GY.DiemGoiY,
                GY.ThuTu,
                GY.LyDoGoiY,
                GY.ModelName,
                GY.ModelVersion,
                GY.ThoiGianGoiY,
                GY.DaXem,
                GY.DaUngTuyen,

                UV.HoTen,

                VL.TieuDe,
                VL.DiaDiem,
                VL.MucLuongMin,
                VL.MucLuongMax,

                CT.TenCongTy,

                KQ.CVID,
                CV.TieuDeCV,
                KQ.GiaiThich AS SavedMatchingExplanation,
                KQ.DiemTong AS SavedMatchingScore

            FROM GoiYViecLam GY

            INNER JOIN UngVien UV
                ON GY.UngVienID = UV.UngVienID

            INNER JOIN ViecLam VL
                ON GY.ViecLamID = VL.ViecLamID

            LEFT JOIN CongTy CT
                ON VL.CongTyID = CT.CongTyID

            LEFT JOIN KetQuaMatching KQ
                ON GY.MatchingID = KQ.MatchingID
                AND KQ.ViecLamID = GY.ViecLamID
                AND EXISTS (
                    SELECT 1 FROM CV AS MatchingCVScope
                    WHERE MatchingCVScope.CVID = KQ.CVID
                      AND MatchingCVScope.UngVienID = GY.UngVienID
                )

            LEFT JOIN CV
                ON KQ.CVID = CV.CVID

            WHERE
                GY.UngVienID = ?
                AND GY.ModelName = ?
                AND VL.TrangThai = N'DANG_TUYEN'
                AND (VL.HanUngTuyen IS NULL OR CAST(VL.HanUngTuyen AS date) >= ?)

            ORDER BY
                GY.ThuTu ASC,
                GY.DiemGoiY DESC,
                GY.GoiYID DESC
            """,
            (
                ung_vien_id,
                RECOMMENDATION_MODEL_NAME,
                ngay_nghiep_vu
            )
        )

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

            saved_score = public_matching_score(item.pop("SavedMatchingScore", None))
            item.update(public_assessment_fields(item.pop("SavedMatchingExplanation", None)))
            item.setdefault("ScoringPolicy", None)
            item.setdefault("IsLegacyScoringPolicy", False)
            item.setdefault("ScoreStatus", None)
            # This legacy list has no complete current-source/revision proof.
            # Reading history must not recalculate it or present it as current.
            item.update({
                "MatchingFreshness": "UNKNOWN",
                "MatchingFreshnessReason": "LEGACY_RECOMMENDATION_NOT_REVERIFIED",
                "MatchingNeedsRecalculation": True,
                "ScoringDetails": {},
                "HistoricalScore": saved_score if item["IsLegacyScoringPolicy"] else None,
                "DiemGoiY": None,
                "LyDoGoiY": "Kết quả gợi ý đã lưu chưa được xác minh với CV/JD và chính sách hiện tại; cần kiểm tra trước khi dùng điểm.",
            })
            data.append(item)

        return jsonify({
            "success": True,
            "UngVienID": ung_vien_id,
            "total": len(data),
            "data": data
        }), 200

    except Exception as e:

        return jsonify({
            "success": False,
            "message": str(e)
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


# =========================================================
# POST - TẠO GỢI Ý VIỆC LÀM TỪ CV
# =========================================================

@goi_y_viec_lam_bp.route(
    "/goi-y-viec-lam/tao",
    methods=["POST"]
)
@yeu_cau_dang_nhap
@yeu_cau_vai_tro("UngVien")
def tao_goi_y_viec_lam():

    connection = None
    cursor = None

    try:

        # -------------------------------------------------
        # 1. NGƯỜI DÙNG + BODY
        # -------------------------------------------------

        user = request.user

        tai_khoan_id = user[
            "TaiKhoanID"
        ]

        body = (
            request.get_json(
                silent=True
            )
            or {}
        )

        cvid = body.get("CVID")

        top_n = body.get(
            "TopN",
            10
        )

        if cvid is None:

            return jsonify({
                "success": False,
                "message": "Thiếu CVID"
            }), 400

        try:

            cvid = int(cvid)
            top_n = int(top_n)

        except (
            TypeError,
            ValueError
        ):

            return jsonify({
                "success": False,
                "message":
                    "CVID và TopN phải là số nguyên"
            }), 400

        if top_n < 1:
            top_n = 1

        if top_n > 50:
            top_n = 50


        # -------------------------------------------------
        # 2. KẾT NỐI DATABASE
        # -------------------------------------------------

        connection = get_connection()
        connection.autocommit = False
        cursor = connection.cursor()
        ngay_nghiep_vu = run_job_expiry_sync(connection, cursor)


        # -------------------------------------------------
        # 3. LẤY ỨNG VIÊN
        # -------------------------------------------------

        ung_vien_id = _lay_ung_vien_id(
            cursor,
            tai_khoan_id
        )

        if not ung_vien_id:

            return jsonify({
                "success": False,
                "message":
                    "Không tìm thấy hồ sơ Ứng viên"
            }), 404


        # -------------------------------------------------
        # 4. KIỂM TRA CV THUỘC ỨNG VIÊN
        # -------------------------------------------------

        cursor.execute(
            """
            SELECT
                CV.CVID,
                CV.UngVienID,
                CV.TieuDeCV,
                CV.DuongDanFile,
                CV.TenFile,
                CV.NoiDungTrichXuat

            FROM CV

            INNER JOIN UngVien UV
                ON CV.UngVienID = UV.UngVienID

            WHERE
                CV.CVID = ?
                AND UV.TaiKhoanID = ?
            """,
            (
                cvid,
                tai_khoan_id
            )
        )

        cv_row = cursor.fetchone()

        if not cv_row:

            return jsonify({
                "success": False,
                "message":
                    "Không tìm thấy CV hoặc "
                    "CV không thuộc tài khoản của bạn"
            }), 403

        (
            cvid,
            ung_vien_id,
            tieu_de_cv,
            duong_dan_file,
            ten_file,
            noi_dung_trich_xuat
        ) = cv_row


        # Saved CV information is the shared input for Matching. Missing or
        # stale analyses stop here; no PDF reparse may replace reviewed edits.
        lock_matching_summary_inputs(cursor, cvid, ung_vien_id)
        saved_summary = load_current_saved_summary(cursor, cvid, lock=True)
        if saved_summary is None:
            raise RuntimeError("CV_SUMMARY_UNAVAILABLE")
        cv_data = saved_summary["features"]
        pipeline_context = capture_pipeline_contract()
        cv_context = capture_cv_context(saved_summary["source_payload"],
                                        source_kind="SAVED_SUMMARY")
        cv_context = complete_cv_context(cv_context, cv_data)
        if (cv_context is None or pipeline_context is None
                or not verify_saved_summary(cursor, cvid, saved_summary, lock=True)):
            raise RuntimeError("CV_SUMMARY_UNVERIFIABLE")

        # -------------------------------------------------
        # 7. LƯU PhanTichCV
        # -------------------------------------------------

        cursor.execute(
            """
            INSERT INTO PhanTichCV
            (
                CVID,
                ModelName,
                ModelVersion,
                TrangThai,
                TongSoKyNang,
                SoNamKinhNghiem,
                NoiDungChuanHoa,
                EmbeddingVector,
                KetQuaJSON,
                ThoiGianPhanTich
            )
            OUTPUT
                INSERTED.PhanTichCVID
            VALUES
            (
                ?,
                ?,
                ?,
                ?,
                ?,
                ?,
                ?,
                ?,
                ?,
                SYSDATETIME()
            )
            """,
            (
                cvid,
                "cv-saved-summary-matching",
                "v1",
                "HOAN_THANH",
                len(
                    cv_data.get(
                        "KyNang",
                        []
                    )
                ),
                cv_data.get(
                    "KinhNghiemNam",
                    0
                ),
                None,
                None,
                to_json(
                    cv_data
                )
            )
        )

        phan_tich_cv_id = (
            cursor.fetchone()[0]
        )


        # -------------------------------------------------
        # 8. LẤY VIỆC LÀM ĐANG TUYỂN
        # -------------------------------------------------

        cursor.execute(
            """
            SELECT
                VL.ViecLamID,
                VL.TieuDe,
                VL.MoTa,
                VL.YeuCau,
                VL.KinhNghiemToiThieu,
                VL.TrinhDoToiThieu,
                VL.DiaDiem,
                VL.MucLuongMin,
                VL.MucLuongMax,
                CT.TenCongTy

            FROM ViecLam VL WITH (HOLDLOCK)

            LEFT JOIN CongTy CT
                ON VL.CongTyID = CT.CongTyID

            WHERE
                VL.TrangThai = N'DANG_TUYEN'
                AND (VL.HanUngTuyen IS NULL OR CAST(VL.HanUngTuyen AS date) >= ?)

            ORDER BY
                VL.ViecLamID DESC
            """,
            (ngay_nghiep_vu,)
        )

        jobs = cursor.fetchall()

        if not jobs:

            return jsonify({
                "success": True,
                "message":
                    "Hiện chưa có việc làm đang tuyển",
                "CVID": cvid,
                "total": 0,
                "data": []
            }), 200


        # -------------------------------------------------
        # 9. MATCHING CV VỚI TỪNG VIỆC LÀM
        # -------------------------------------------------

        recommendations = []
        requirement_issues = []
        scoring_issues = []
        processed_job_ids = []

        for job in jobs:

            (
                viec_lam_id,
                tieu_de,
                mo_ta,
                yeu_cau,
                kinh_nghiem_db,
                trinh_do_db,
                dia_diem,
                muc_luong_min,
                muc_luong_max,
                ten_cong_ty
            ) = job


            # ---------------------------------------------
            # JD Parser
            # ---------------------------------------------

            jd_text = _ghep_jd_text(
                tieu_de,
                mo_ta,
                yeu_cau
            )

            jd_data = phan_tich_jd(
                jd_text
            )

            try:
                jd_data = ensure_job_requirements(resolve_job_requirements({
                    "TieuDe": tieu_de, "MoTa": mo_ta, "YeuCau": yeu_cau,
                    "KinhNghiemToiThieu": kinh_nghiem_db, "TrinhDoToiThieu": trinh_do_db,
                }, jd_data))
            except JDRequirementsConflict as error:
                # No JD/Matching is published for this job. Other independent
                # jobs can continue; preserve this job's old suggestions too.
                requirement_issues.append({
                    "ViecLamID": viec_lam_id, "Code": error.code,
                    "message": error.message, "errors": error.errors,
                })
                continue
            processed_job_ids.append(viec_lam_id)


            # ---------------------------------------------
            # Lưu PhanTichJD
            # ---------------------------------------------

            cursor.execute(
                """
                INSERT INTO PhanTichJD
                (
                    ViecLamID,
                    ModelName,
                    ModelVersion,
                    TrangThai,
                    EmbeddingVector,
                    KetQuaJSON,
                    ThoiGianPhanTich
                )
                OUTPUT
                    INSERTED.PhanTichJDID
                VALUES
                (
                    ?,
                    ?,
                    ?,
                    ?,
                    ?,
                    ?,
                    SYSDATETIME()
                )
                """,
                (
                    viec_lam_id,
                    JD_MODEL_NAME,
                    JD_MODEL_VERSION,
                    "HOAN_THANH",
                    None,
                    to_json(
                        jd_data
                    )
                )
            )

            phan_tich_jd_id = (
                cursor.fetchone()[0]
            )


            # ---------------------------------------------
            # Matching
            # ---------------------------------------------

            matching_metadata = build_current_matching_metadata(
                job={
                    "TieuDe": tieu_de,
                    "MoTa": mo_ta,
                    "YeuCau": yeu_cau,
                    "KinhNghiemToiThieu": kinh_nghiem_db,
                    "TrinhDoToiThieu": trinh_do_db,
                },
                cv_features=cv_data,
                jd_features=jd_data,
                cv_context=cv_context,
                pipeline_context=pipeline_context,
            )
            matching = tinh_matching(
                cv_data,
                jd_data
            )
            scoring = new_matching_scoring_metadata(matching)
            matching_metadata = finalize_matching_metadata(
                matching_metadata,
                cv_features=cv_data,
                jd_features=jd_data,
                pipeline_context=pipeline_context,
            )

            diem_ky_nang = (
                tinh_diem_ky_nang_phan_tram(
                    matching,
                    jd_data
                )
            )

            # Persist criterion percentages from the validated policy, preserving
            # numeric zero and missing CV information as different values.
            diem_kinh_nghiem = scoring["ScoringDetails"]["KinhNghiem"]["Percent"]
            diem_hoc_van = scoring["ScoringDetails"]["HocVan"]["Percent"]
            ky_nang_phu_hop = {"BatBuoc": matching["KyNangBatBuocPhuHop"]}
            ky_nang_thieu = {"BatBuoc": matching["KyNangBatBuocThieu"]}

            giai_thich = {
                **scoring,
                "ChiTietDiem":
                    matching[
                        "ChiTietDiem"
                    ],

                "TongDiemTho":
                    matching[
                        "TongDiemTho"
                    ],

                "TongTrongSoApDung":
                    matching[
                        "TongTrongSoApDung"
                    ],

                "NganhCV":
                    matching[
                        "NganhCV"
                    ],

                "NganhJD":
                    matching[
                        "NganhJD"
                    ],

                "KinhNghiemCV":
                    matching[
                        "KinhNghiemCV"
                    ],

                "KinhNghiemYeuCau":
                    matching[
                        "KinhNghiemYeuCau"
                    ],
            }
            if matching_metadata is not None:
                giai_thich[METADATA_KEY] = matching_metadata
            assessment = {key: matching[key] for key in (
                'TrangThaiDanhGia', 'CanhBaoDanhGia', 'TieuChiChuaDanhGia')
                if key in matching}
            giai_thich.update(assessment)


            # ---------------------------------------------
            # Lưu KetQuaMatching
            # ---------------------------------------------

            cursor.execute(
                """
                INSERT INTO KetQuaMatching
                (
                    CVID,
                    ViecLamID,
                    PhanTichCVID,
                    PhanTichJDID,
                    ModelName,
                    ModelVersion,
                    DiemTong,
                    DiemKyNang,
                    DiemKinhNghiem,
                    DiemHocVan,
                    DiemViTri,
                    DiemSemantic,
                    KyNangPhuHopJSON,
                    KyNangThieuJSON,
                    GiaiThich,
                    ThoiGianTinh
                )
                OUTPUT
                    INSERTED.MatchingID
                VALUES
                (
                    ?,
                    ?,
                    ?,
                    ?,
                    ?,
                    ?,
                    ?,
                    ?,
                    ?,
                    ?,
                    ?,
                    ?,
                    ?,
                    ?,
                    ?,
                    SYSDATETIME()
                )
                """,
                (
                    cvid,
                    viec_lam_id,
                    phan_tich_cv_id,
                    phan_tich_jd_id,
                    MATCHING_MODEL_NAME,
                    MATCHING_MODEL_VERSION,
                    matching[
                        "DiemPhuHop"
                    ],
                    diem_ky_nang,
                    diem_kinh_nghiem,
                    diem_hoc_van,
                    None,
                    None,
                    to_json(
                        ky_nang_phu_hop
                    ),
                    to_json(
                        ky_nang_thieu
                    ),
                    to_json(
                        giai_thich
                    )
                )
            )

            matching_id = (
                cursor.fetchone()[0]
            )


            # ---------------------------------------------
            # Gom dữ liệu để xếp hạng
            # ---------------------------------------------

            if scoring["ScoreStatus"] == "NO_APPLICABLE_CRITERIA":
                scoring_issues.append({"ViecLamID": viec_lam_id,
                    "Reason": "NO_APPLICABLE_CRITERIA",
                    "message": "Không có tiêu chí JD áp dụng để đánh giá mức độ phù hợp."})
                continue

            diem_goi_y = float(
                matching[
                    "DiemPhuHop"
                ]
            )

            recommendations.append({
                **assessment,
                **scoring,
                "MatchingFreshness": "FRESH" if matching_metadata is not None else "UNKNOWN",
                "MatchingNeedsRecalculation": matching_metadata is None,
                "ViecLamID":
                    viec_lam_id,

                "MatchingID":
                    matching_id,

                "DiemGoiY":
                    diem_goi_y,

                "TieuDe":
                    tieu_de,

                "TenCongTy":
                    ten_cong_ty,

                "DiaDiem":
                    dia_diem,

                "MucLuongMin":
                    (
                        float(muc_luong_min)
                        if muc_luong_min is not None
                        else None
                    ),

                "MucLuongMax":
                    (
                        float(muc_luong_max)
                        if muc_luong_max is not None
                        else None
                    ),

                "NganhCV":
                    matching[
                        "NganhCV"
                    ],

                "NganhJD":
                    matching[
                        "NganhJD"
                    ],

                "KyNangPhuHop":
                    ky_nang_phu_hop,

                "KyNangThieu":
                    ky_nang_thieu,

                "LyDoGoiY":
                    _tao_ly_do_goi_y(
                        diem_goi_y,
                        ky_nang_phu_hop,
                        ky_nang_thieu
                    )
            })


        # -------------------------------------------------
        # 10. XẾP HẠNG
        # -------------------------------------------------

        if requirement_issues and not processed_job_ids:
            connection.rollback()
            return jsonify({
                "success": False, "State": "JD_REQUIREMENTS_CONFIRMATION_REQUIRED",
                "code": "JD_REQUIREMENTS_CONFIRMATION_REQUIRED",
                "message": "Các tin đang xét cần nhà tuyển dụng xác nhận yêu cầu; chưa tạo Matching mới.",
                "Issues": requirement_issues, "total": 0, "data": [],
            }), 409

        recommendations.sort(
            key=lambda item: (
                -item["DiemGoiY"],
                item["ViecLamID"]
            )
        )

        recommendations = (
            recommendations[:top_n]
        )


        # -------------------------------------------------
        # 11. XÓA GỢI Ý RULE-BASED CŨ CỦA ỨNG VIÊN
        #
        # Không đụng các dòng lịch sử model cũ
        # như sentence-transformers.
        # -------------------------------------------------

        if requirement_issues:
            # A partial run must not erase suggestions belonging to jobs whose
            # source requirements could not be evaluated. Bound parameters per
            # job also avoid a potentially unbounded SQL IN parameter list.
            for processed_job_id in processed_job_ids:
                cursor.execute("""
                    DELETE FROM GoiYViecLam
                    WHERE UngVienID = ? AND ModelName = ? AND ViecLamID = ?
                """, (ung_vien_id, RECOMMENDATION_MODEL_NAME, processed_job_id))
        else:
            cursor.execute("""
                DELETE FROM GoiYViecLam
                WHERE UngVienID = ? AND ModelName = ?
            """, (ung_vien_id, RECOMMENDATION_MODEL_NAME))


        # -------------------------------------------------
        # 12. LƯU GỢI Ý MỚI
        # -------------------------------------------------

        for index, item in enumerate(
            recommendations,
            start=1
        ):

            cursor.execute(
                """
                INSERT INTO GoiYViecLam
                (
                    UngVienID,
                    ViecLamID,
                    MatchingID,
                    DiemGoiY,
                    ThuTu,
                    LyDoGoiY,
                    ModelName,
                    ModelVersion,
                    ThoiGianGoiY,
                    DaXem,
                    DaUngTuyen
                )
                VALUES
                (
                    ?,
                    ?,
                    ?,
                    ?,
                    ?,
                    ?,
                    ?,
                    ?,
                    SYSDATETIME(),
                    0,
                    0
                )
                """,
                (
                    ung_vien_id,
                    item[
                        "ViecLamID"
                    ],
                    item[
                        "MatchingID"
                    ],
                    item[
                        "DiemGoiY"
                    ],
                    index,
                    item[
                        "LyDoGoiY"
                    ],
                    RECOMMENDATION_MODEL_NAME,
                    RECOMMENDATION_MODEL_VERSION
                )
            )

            item[
                "ThuTu"
            ] = index


        # -------------------------------------------------
        # 13. COMMIT
        # -------------------------------------------------

        if not verify_saved_summary(cursor, cvid, saved_summary, lock=True):
            raise RuntimeError("CV_SUMMARY_CHANGED")
        connection.commit()


        # -------------------------------------------------
        # 14. RESPONSE
        # -------------------------------------------------

        return jsonify({
            "success": True,
            "message": (
                "Đã xử lý các tin hợp lệ; một số tin cần nhà tuyển dụng xác nhận yêu cầu."
                if requirement_issues else
                ("Một số tin không có tiêu chí JD áp dụng; chưa đưa vào gợi ý."
                 if scoring_issues else "Tạo gợi ý việc làm thành công")),
            "State": "PARTIAL" if requirement_issues or scoring_issues else "READY",
            "Issues": requirement_issues + scoring_issues,
            "CVID": cvid,
            "TieuDeCV": tieu_de_cv,
            "UngVienID": ung_vien_id,
            "total": len(
                recommendations
            ),
            "data": recommendations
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
            "message": "Vui lòng phân tích CV và lưu thông tin trước khi tính gợi ý việc làm.",
        }), 409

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

            try:
                cursor.close()
            except Exception:
                pass

        if connection:

            try:
                connection.close()
            except Exception:
                pass
