"""Internal, transaction-bound synchronization of one default-CV/job pair.

No Flask/request/JWT, connector, scheduler or worker is imported here. The
manager ID is an explicit server-owned authorization scope, not a token or a
client ownership claim. The HTTP route remains responsible for JWT/role checks.
Future background callers must resolve an authorized manager from SQL; this
module never treats a missing manager as system-wide permission.

Phase 1 retains parser execution under the caller's locks. Moving preparation
outside the transaction requires a separate sealed-input/publication protocol.
"""

from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
import math
import re

from app.services.cv_default_lock_service import lock_candidate_default
from app.services.job_expiry_service import business_date
from app.services.suitable_candidate_cycle_service import evaluate_candidate_cycle, CycleStateError
from app.services.suitable_candidate_cycle_sql import ensure_cycle_schema, cycle_sync_scope_sql
from app.services.suitable_candidate_location_service import matching_desired_location_ids
from app.services.suitable_candidate_matching_service import resolve_current_matching


class SuitableCandidateSyncError(CycleStateError):
    """Fixed-code conflict; never contains source text or raw SQL errors."""


class PairCommitOutcomeUnknown(SuitableCandidateSyncError):
    """Never retry blindly: a lost commit acknowledgement needs SQL reconciliation."""


def _require(condition, code):
    if not condition:
        raise SuitableCandidateSyncError(code)


def _valid_id(value):
    return type(value) is int and 0 < value <= 2147483647


@dataclass(frozen=True)
class PairScope:
    candidate_id: int
    cv_id: int
    job_id: int
    cycle_anchor: str

    def __post_init__(self):
        _require(all(_valid_id(value) for value in
                     (self.candidate_id, self.cv_id, self.job_id)), "PAIR_SCOPE_INVALID")
        # The seventh fractional digit is opaque: never round-trip this token
        # through Python datetime. SQL performs the authoritative comparison.
        _require(type(self.cycle_anchor) is str and re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,7})?",
            self.cycle_anchor) is not None, "PAIR_CYCLE_TOKEN_INVALID")


@dataclass(frozen=True)
class PairResult:
    suggestion_id: int
    created: bool
    notified: bool
    matching_id: int
    score: object
    reused: bool
    connection_reusable: bool = True


def capture_pair_scope(cursor, candidate_id, cv_id, job_id):
    """SELECT a SQL-generated cycle token; discovery alone never authorizes DML."""
    _require(all(_valid_id(value) for value in (candidate_id, cv_id, job_id)),
             "PAIR_SCOPE_INVALID")
    cursor.execute("""
        SELECT CONVERT(varchar(33), NgayDatMacDinh, 126)
        FROM CV WHERE CVID = ? AND UngVienID = ?
          AND LaCVMacDinh = 1 AND TrangThai = 'HOAT_DONG'
          AND NgayDatMacDinh IS NOT NULL
    """, (cv_id, candidate_id))
    rows = cursor.fetchall()
    _require(len(rows) == 1, "PAIR_DEFAULT_CV_CHANGED")
    return PairScope(candidate_id, cv_id, job_id, rows[0][0])


def _rows(cursor, sql, parameters=()):
    cursor.execute(sql, parameters)
    names = [item[0] for item in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


def _load_recruiter(cursor, account_id):
    if not _valid_id(account_id):
        return None
    rows = _rows(cursor, """
        SELECT NTD.NhaTuyenDungID, TK.TrangThai, VT.TenVaiTro
        FROM NhaTuyenDung NTD WITH (HOLDLOCK)
        INNER JOIN TaiKhoan TK WITH (HOLDLOCK) ON TK.TaiKhoanID = NTD.TaiKhoanID
        INNER JOIN VaiTro VT WITH (HOLDLOCK) ON VT.VaiTroID = TK.VaiTroID
        WHERE TK.TaiKhoanID = ?
    """, (account_id,))
    if (len(rows) != 1 or rows[0]["TrangThai"] != "HOAT_DONG"
            or rows[0]["TenVaiTro"] != "NhaTuyenDung"
            or not _valid_id(rows[0]["NhaTuyenDungID"])):
        return None
    profile_id = rows[0]["NhaTuyenDungID"]
    memberships = _rows(cursor, """
        SELECT M.CongTyID, M.LaQuanTriVien, CT.CongTyID AS CompanyExistsID
        FROM NhaTuyenDung_CongTy M WITH (HOLDLOCK)
        LEFT JOIN CongTy CT WITH (HOLDLOCK) ON CT.CongTyID = M.CongTyID
        WHERE M.NhaTuyenDungID = ?
    """, (profile_id,))
    if len(memberships) > 1:
        return None
    company, admin = None, False
    if memberships:
        membership = memberships[0]
        company, admin = membership["CongTyID"], membership["LaQuanTriVien"]
        if (not _valid_id(company) or company != membership["CompanyExistsID"]
                or not isinstance(admin, (int, bool)) or admin not in (0, 1)):
            return None
    return {"NhaTuyenDungID": profile_id, "CongTyID": company,
            "LaQuanTriVien": bool(admin)}


def _can_manage(profile, poster_id, company_id):
    if profile is None or not _valid_id(poster_id):
        return False
    owner = profile["NhaTuyenDungID"] == poster_id
    if company_id is None:
        return owner
    return (_valid_id(company_id) and profile["CongTyID"] == company_id
            and (owner or profile["LaQuanTriVien"]))


def _read_managed_job(cursor, job_id, manager_account_id):
    profile = _load_recruiter(cursor, manager_account_id)
    _require(profile is not None, "PAIR_MANAGER_NOT_ACTIVE")
    rows = _rows(cursor, """
        SELECT VL.ViecLamID, VL.CongTyID, VL.NguoiDangID, VL.TieuDe,
               VL.MoTa, VL.YeuCau, VL.KinhNghiemToiThieu, VL.TrinhDoToiThieu,
               VL.TrangThai, VL.HanUngTuyen, VL.DiaDiemID, VL.DiaDiem,
               DD.DiaDiemID AS WorkplaceLocationID, DD.Tinh_ThanhPho AS WorkplaceProvince,
               CASE WHEN VL.TrangThai = 'DANG_TUYEN'
                    AND (VL.HanUngTuyen IS NULL OR CAST(VL.HanUngTuyen AS date) >= ?)
                    THEN 1 ELSE 0 END AS DangNhanUngVien
        FROM ViecLam VL WITH (UPDLOCK, HOLDLOCK)
        LEFT JOIN DiaDiem DD WITH (HOLDLOCK) ON DD.DiaDiemID = VL.DiaDiemID
        WHERE VL.ViecLamID = ?
    """, (business_date(), job_id))
    _require(len(rows) == 1, "PAIR_JOB_MISSING")
    job = rows[0]
    _require(_can_manage(profile, job["NguoiDangID"], job["CongTyID"]),
             "PAIR_MANAGER_PERMISSION_CHANGED")
    _require(job["DangNhanUngVien"] == 1, "PAIR_JOB_NOT_RECRUITING")
    return job


def _read_pair_state(cursor, scope, manager_account_id):
    # Shared order: manager/membership -> job -> candidate parent -> CV set.
    job = _read_managed_job(cursor, scope.job_id, manager_account_id)
    _require(lock_candidate_default(cursor, scope.candidate_id), "PAIR_CANDIDATE_MISSING")
    candidates = _rows(cursor, """
        SELECT UV.UngVienID, UV.HoTen, UV.DiaDiemID, UV.TaiKhoanID,
               TK.TrangThai, VT.TenVaiTro
        FROM UngVien UV WITH (HOLDLOCK)
        INNER JOIN TaiKhoan TK WITH (HOLDLOCK) ON TK.TaiKhoanID = UV.TaiKhoanID
        INNER JOIN VaiTro VT WITH (HOLDLOCK) ON VT.VaiTroID = TK.VaiTroID
        WHERE UV.UngVienID = ?
    """, (scope.candidate_id,))
    _require(len(candidates) == 1 and candidates[0]["TrangThai"] == "HOAT_DONG"
             and candidates[0]["TenVaiTro"] == "UngVien", "PAIR_CANDIDATE_NOT_ACTIVE")
    cvs = _rows(cursor, """
        SELECT CV.CVID, CV.UngVienID, CV.TieuDeCV, CV.DuongDanFile, CV.TenFile,
               CV.NoiDungTrichXuat, CV.LaCVMacDinh, CV.TrangThai,
               CONVERT(varchar(33), CV.NgayDatMacDinh, 126) AS CycleAnchor
        FROM CV WITH (UPDLOCK, HOLDLOCK)
        WHERE CV.CVID = ? AND CV.UngVienID = ?
          AND CV.LaCVMacDinh = 1 AND CV.TrangThai = 'HOAT_DONG'
          AND CV.NgayDatMacDinh = CONVERT(datetime2(7), ?, 126)
          AND NOT EXISTS (SELECT 1 FROM CV C2 WITH (HOLDLOCK)
              WHERE C2.UngVienID = CV.UngVienID AND C2.LaCVMacDinh = 1 AND C2.CVID <> CV.CVID)
    """, (scope.cv_id, scope.candidate_id, scope.cycle_anchor))
    _require(len(cvs) == 1, "PAIR_DEFAULT_CYCLE_CHANGED")
    locations = _rows(cursor, "SELECT DiaDiemID,Tinh_ThanhPho FROM DiaDiem WITH (HOLDLOCK) ORDER BY DiaDiemID")
    location_rows = tuple((row["DiaDiemID"], row["Tinh_ThanhPho"]) for row in locations)
    allowed = matching_desired_location_ids(job, location_rows)
    _require(candidates[0]["DiaDiemID"] in allowed, "PAIR_LOCATION_NOT_MATCHED")
    cursor.execute("""
        SELECT DonUngTuyenID FROM DonUngTuyen WITH (HOLDLOCK)
        WHERE ViecLamID = ? AND UngVienID = ?
          AND (TrangThai IS NULL OR TrangThai <> 'RUT_HO_SO')
    """, (scope.job_id, scope.candidate_id))
    _require(not cursor.fetchall(), "PAIR_ALREADY_APPLIED")
    cursor.execute(f"""
        SELECT CV.CVID FROM CV WITH (HOLDLOCK)
        LEFT JOIN UngVienPhuHopViecLam UVPH WITH (UPDLOCK, HOLDLOCK)
          ON UVPH.ViecLamID = ? AND UVPH.UngVienID = CV.UngVienID
        WHERE CV.CVID = ? AND {cycle_sync_scope_sql()}
    """, (scope.job_id, scope.cv_id))
    _require(len(cursor.fetchall()) == 1, "PAIR_CYCLE_EXPIRED")
    return {"job": job, "candidate": candidates[0], "cv": cvs[0], "locations": location_rows}


class _MatchingCursor:
    """Revalidate before the resolver's first DML; track its exact CV extraction.

    Matching's existing PDF writer is allowed to update extracted text. A fresh
    source comparison must not confuse that expected update with a changed CV.
    No source content is logged or returned in a result object.
    """
    def __init__(self, cursor, before_write, expected_cv, cv_id):
        self.cursor, self.before_write = cursor, before_write
        self.expected_cv, self.cv_id = expected_cv, cv_id
        self.wrote = False

    def __getattr__(self, name):
        return getattr(self.cursor, name)

    def execute(self, sql, *parameters):
        if re.match(r"\s*(?:INSERT|UPDATE|DELETE)\b", sql, re.I):
            if not self.wrote:
                self.before_write()
                self.wrote = True
            if re.match(r"\s*UPDATE\s+CV\s+SET\s+NoiDungTrichXuat\s*=", sql, re.I):
                values = parameters[0] if len(parameters) == 1 and isinstance(parameters[0], (list, tuple)) else parameters
                _require(len(values) == 3 and values[2] == self.cv_id
                         and values[1] == "DA_TRICH_XUAT", "PAIR_UNEXPECTED_EXTRACTION_WRITE")
                self.expected_cv["NoiDungTrichXuat"] = values[0]
        self.cursor.execute(sql, *parameters)
        return self


def sync_candidate_pair(cursor, scope, *, manager_account_id, matching_resolver=None):
    """Synchronize exactly one pair inside the caller's uncommitted transaction.

    Never commit, connect, close resources or retry here. Every exception must
    cause the caller to roll back. A Worker is deliberately not started here.
    """
    _require(isinstance(scope, PairScope) and _valid_id(manager_account_id), "PAIR_AUTHORITY_REQUIRED")
    _require(cursor.connection.autocommit is False, "PAIR_TRANSACTION_REQUIRED")
    ensure_cycle_schema(cursor)
    initial = _read_pair_state(cursor, scope, manager_account_id)
    expected = {**initial, "cv": dict(initial["cv"])}

    def recheck():
        current = _read_pair_state(cursor, scope, manager_account_id)
        _require(current == expected, "PAIR_INPUT_CHANGED")
        return current

    protected = _MatchingCursor(cursor, recheck, expected["cv"], scope.cv_id)
    resolver = matching_resolver or resolve_current_matching
    matching = resolver(protected, scope.cv_id, scope.job_id)
    _require(isinstance(matching, dict), "PAIR_MATCHING_INVALID")
    score = matching.get("DiemPhuHop")
    _require(not isinstance(score, bool) and isinstance(score, (int, float, Decimal))
             and math.isfinite(float(score)) and 0 <= score <= 100
             and _valid_id(matching.get("MatchingID")) and type(matching.get("Reused")) is bool,
             "PAIR_MATCHING_INVALID")
    recheck()
    cursor.execute("""
        SELECT DiemTong FROM KetQuaMatching WITH (UPDLOCK, HOLDLOCK)
        WHERE MatchingID = ? AND CVID = ? AND ViecLamID = ?
    """, (matching["MatchingID"], scope.cv_id, scope.job_id))
    stored = cursor.fetchall()
    _require(len(stored) == 1 and stored[0][0] is not None
             and Decimal(str(stored[0][0])) == Decimal(str(score)),
             "PAIR_MATCHING_RELATION_CHANGED")
    row = (scope.candidate_id, scope.cv_id, initial["candidate"]["HoTen"],
           matching["MatchingID"], score, 1)
    suggestion_id, created, should_notify = _dong_bo_ung_vien(cursor, scope.job_id, row)
    notified, recipient = False, None
    if should_notify:
        recipient = _lay_tai_khoan_nguoi_dang(cursor, initial["job"]["NguoiDangID"])
        notified = _tao_thong_bao(cursor, recipient, initial["job"], row, suggestion_id)
    recheck()
    if notified:
        recipient_profile = _load_recruiter(cursor, recipient)
        _require(_can_manage(recipient_profile, initial["job"]["NguoiDangID"], initial["job"]["CongTyID"])
                 and recipient_profile["NhaTuyenDungID"] == initial["job"]["NguoiDangID"],
                 "PAIR_NOTICE_RECIPIENT_CHANGED")
    return PairResult(suggestion_id, created, notified, matching["MatchingID"], score, matching["Reused"])


def run_pair_transaction(connection, scope, *, manager_account_id, matching_resolver=None,
                         before_commit=None):
    """Worker-ready opt-in transaction on an idle caller-owned connection.

    Requiring autocommit prevents accidentally committing somebody else's
    unfinished transaction. No connector, retry, worker loop or close is owned.
    """
    _require(connection.autocommit is True, "PAIR_IDLE_CONNECTION_REQUIRED")
    cursor = connection.cursor()
    started = False
    commit_attempted = committed = False
    reusable = True
    try:
        cursor.execute("SELECT @@TRANCOUNT")
        _require(cursor.fetchone()[0] == 0, "PAIR_IDLE_CONNECTION_REQUIRED")
        connection.autocommit = False
        started = True
        cursor.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE")
        result = sync_candidate_pair(cursor, scope, manager_account_id=manager_account_id,
                                     matching_resolver=matching_resolver)
        if before_commit is not None:
            before_commit(cursor, result)
        commit_attempted = True
        connection.commit()
        committed = True
    except BaseException:
        if started:
            try:
                connection.rollback()
            except Exception:
                reusable = False
        if commit_attempted and not committed:
            raise PairCommitOutcomeUnknown("PAIR_COMMIT_OUTCOME_UNKNOWN") from None
        raise
    finally:
        if started:
            try:
                cursor.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
            except Exception:
                reusable = False
            finally:
                try:
                    # Do not enable autocommit after a failed rollback: a
                    # reusable connection must never commit residual work.
                    if reusable:
                        connection.autocommit = True
                except Exception:
                    reusable = False
        try:
            cursor.close()
        except Exception:
            reusable = False
    # Cleanup must not turn an acknowledged COMMIT into a false failed task.
    # The caller must discard its connection when this flag is false.
    return result if reusable else replace(result, connection_reusable=False)


def _moc_thoi_gian(value):
    return datetime.fromisoformat(value) if isinstance(value, str) else value


def _dong_bo_ung_vien(cursor, viec_lam_id, row):
    ung_vien_id, cv_id, _, matching_id, diem, _ = row
    cursor.execute("""
        SELECT UngVienPhuHopID, CVID, NgayPhatHien, HanHienThi,
               LaUuTien95, DaThongBao, NgayThongBao, NgayCapNhat,
               ChuKyNgayDatMacDinh, NgayDauDat95, HanUuTienGoc
        FROM UngVienPhuHopViecLam WITH (UPDLOCK, HOLDLOCK)
        WHERE ViecLamID = ? AND UngVienID = ?
    """, (viec_lam_id, ung_vien_id))
    columns = [c[0] for c in cursor.description]
    existing_rows = cursor.fetchall()
    if len(existing_rows) > 1:
        raise CycleStateError("Dữ liệu gợi ý ứng viên không nhất quán.")
    existing = dict(zip(columns, existing_rows[0])) if existing_rows else None
    if existing is not None:
        for key in ("NgayPhatHien", "HanHienThi", "NgayThongBao", "NgayCapNhat",
                    "ChuKyNgayDatMacDinh", "NgayDauDat95", "HanUuTienGoc"):
            existing[key] = _moc_thoi_gian(existing[key])

    # So sánh anchor trong SQL để giữ đủ datetime2(7), kể cả CV A -> B -> A.
    cursor.execute("""
        SELECT CV.NgayDatMacDinh, SYSDATETIME() AS ThoiDiemDongBo,
               CASE
                 WHEN UVPH.UngVienPhuHopID IS NULL THEN 0
                 WHEN UVPH.CVID <> CV.CVID THEN 0
                 WHEN UVPH.ChuKyNgayDatMacDinh IS NOT NULL THEN
                   CASE WHEN UVPH.ChuKyNgayDatMacDinh = CV.NgayDatMacDinh
                        THEN 1 ELSE 0 END
                 WHEN CV.NgayDatMacDinh > UVPH.NgayCapNhat THEN 0
                 ELSE NULL END AS CungChuKy
        FROM CV WITH (UPDLOCK, HOLDLOCK)
        LEFT JOIN UngVienPhuHopViecLam UVPH WITH (UPDLOCK, HOLDLOCK)
          ON UVPH.ViecLamID = ? AND UVPH.UngVienID = CV.UngVienID
        WHERE CV.CVID = ? AND CV.UngVienID = ?
          AND CV.LaCVMacDinh = 1 AND CV.TrangThai = 'HOAT_DONG'
          AND CV.NgayDatMacDinh IS NOT NULL
          AND NOT EXISTS (
              SELECT 1 FROM CV MacDinhKhac WITH (HOLDLOCK)
              WHERE MacDinhKhac.UngVienID = CV.UngVienID
                AND MacDinhKhac.LaCVMacDinh = 1 AND MacDinhKhac.CVID <> CV.CVID
          )
    """, (viec_lam_id, cv_id, ung_vien_id))
    cv_rows = cursor.fetchall()
    if len(cv_rows) != 1:
        raise CycleStateError("CV mặc định vừa thay đổi. Vui lòng thử lại.")
    default_at, now, same_cycle = cv_rows[0]
    decision = evaluate_candidate_cycle(
        cv_id=cv_id, default_set_at=_moc_thoi_gian(default_at),
        now=_moc_thoi_gian(now), score=diem, existing=existing,
        same_cycle=None if same_cycle is None else bool(same_cycle),
    )
    if not decision.eligible_for_sync:
        raise CycleStateError("Chu kỳ gợi ý đã hết hạn. Vui lòng tải lại.")
    v = decision.values
    if existing is None:
        cursor.execute("""
            INSERT INTO UngVienPhuHopViecLam (
                ViecLamID, UngVienID, CVID, MatchingID, DiemPhuHop,
                NgayPhatHien, HanHienThi, LaUuTien95, DaThongBao,
                NgayThongBao, NgayCapNhat,
                ChuKyNgayDatMacDinh, NgayDauDat95, HanUuTienGoc
            )
            OUTPUT INSERTED.UngVienPhuHopID
            SELECT ?, CV.UngVienID, CV.CVID, ?, ?, SYSDATETIME(),
                   CASE WHEN ? = 1 THEN ? ELSE DATEADD(DAY, 2, CV.NgayDatMacDinh) END,
                   ?, 0, NULL, SYSDATETIME(), CV.NgayDatMacDinh, ?, ?
            FROM CV WITH (UPDLOCK, HOLDLOCK)
            WHERE CV.CVID = ? AND CV.UngVienID = ?
              AND CV.LaCVMacDinh = 1 AND CV.TrangThai = 'HOAT_DONG'
        """, (viec_lam_id, matching_id, diem, int(decision.priority),
              v["HanUuTienGoc"], int(decision.priority),
              v["NgayDauDat95"], v["HanUuTienGoc"], cv_id, ung_vien_id))
    else:
        update_parameters = (
            matching_id, diem, int(decision.new_cycle), int(decision.legacy_transition),
            int(decision.new_cycle), v["NgayDauDat95"], v["NgayDauDat95"],
            int(decision.new_cycle), v["HanUuTienGoc"], v["HanUuTienGoc"],
            int(decision.legacy_transition), int(decision.priority),
            int(decision.new_cycle), v["HanUuTienGoc"], v["HanUuTienGoc"],
            int(decision.priority), int(decision.new_cycle), int(decision.new_cycle),
            cv_id, existing["UngVienPhuHopID"], viec_lam_id, ung_vien_id,
        )
        # Compare the exact UPDATE projection under the locks already held.
        # EXCEPT treats two NULLs as equal; SQL retains datetime2(7) precision.
        # NgayCapNhat is deliberately excluded: a scan is not a business change.
        cursor.execute("""
            SELECT CASE WHEN EXISTS (
                SELECT UVPH.CVID, UVPH.MatchingID, UVPH.DiemPhuHop,
                       UVPH.NgayPhatHien, UVPH.ChuKyNgayDatMacDinh,
                       UVPH.NgayDauDat95, UVPH.HanUuTienGoc, UVPH.HanHienThi,
                       UVPH.LaUuTien95, UVPH.DaThongBao, UVPH.NgayThongBao
                EXCEPT
                SELECT CV.CVID, ?, ?,
                       CASE WHEN ? = 1 THEN SYSDATETIME() ELSE UVPH.NgayPhatHien END,
                       CASE WHEN ? = 1 THEN NULL ELSE CV.NgayDatMacDinh END,
                       CASE WHEN ? = 1 THEN ? ELSE COALESCE(UVPH.NgayDauDat95, ?) END,
                       CASE WHEN ? = 1 THEN ? ELSE COALESCE(UVPH.HanUuTienGoc, ?) END,
                       CASE WHEN ? = 1 THEN UVPH.HanHienThi
                            WHEN ? = 0 THEN DATEADD(DAY, 2, CV.NgayDatMacDinh)
                            WHEN ? = 1 THEN ?
                            ELSE COALESCE(UVPH.HanUuTienGoc, ?) END,
                       ?, CASE WHEN ? = 1 THEN 0 ELSE UVPH.DaThongBao END,
                       CASE WHEN ? = 1 THEN NULL ELSE UVPH.NgayThongBao END
            ) THEN 1 ELSE 0 END AS BusinessChanged
            FROM UngVienPhuHopViecLam UVPH WITH (UPDLOCK, HOLDLOCK)
            INNER JOIN CV WITH (UPDLOCK, HOLDLOCK)
               ON CV.CVID = ? AND CV.UngVienID = UVPH.UngVienID
            WHERE UVPH.UngVienPhuHopID = ?
              AND UVPH.ViecLamID = ? AND UVPH.UngVienID = ?
              AND CV.LaCVMacDinh = 1 AND CV.TrangThai = 'HOAT_DONG'
        """, update_parameters)
        business_changes = cursor.fetchall()
        _require(len(business_changes) == 1 and business_changes[0][0] in (0, 1),
                 "PAIR_SUGGESTION_STATE_CHANGED")
        if business_changes[0][0] == 0:
            # A pending notification still follows the original guarded path.
            return existing["UngVienPhuHopID"], False, decision.should_notify
        # Giữ timestamp ưu tiên/thông báo gốc trực tiếp trong SQL, không roundtrip.
        cursor.execute("""
            UPDATE UVPH
            SET CVID = CV.CVID, MatchingID = ?, DiemPhuHop = ?,
                NgayPhatHien = CASE WHEN ? = 1 THEN SYSDATETIME()
                                   ELSE UVPH.NgayPhatHien END,
                ChuKyNgayDatMacDinh = CASE WHEN ? = 1 THEN NULL
                                          ELSE CV.NgayDatMacDinh END,
                NgayDauDat95 = CASE WHEN ? = 1 THEN ?
                                   ELSE COALESCE(UVPH.NgayDauDat95, ?) END,
                HanUuTienGoc = CASE WHEN ? = 1 THEN ?
                                   ELSE COALESCE(UVPH.HanUuTienGoc, ?) END,
                HanHienThi = CASE WHEN ? = 1 THEN UVPH.HanHienThi
                                  WHEN ? = 0 THEN DATEADD(DAY, 2, CV.NgayDatMacDinh)
                                  WHEN ? = 1 THEN ?
                                  ELSE COALESCE(UVPH.HanUuTienGoc, ?) END,
                LaUuTien95 = ?,
                DaThongBao = CASE WHEN ? = 1 THEN 0 ELSE UVPH.DaThongBao END,
                NgayThongBao = CASE WHEN ? = 1 THEN NULL ELSE UVPH.NgayThongBao END,
                NgayCapNhat = SYSDATETIME()
            OUTPUT INSERTED.UngVienPhuHopID
            FROM UngVienPhuHopViecLam UVPH
            INNER JOIN CV WITH (UPDLOCK, HOLDLOCK)
               ON CV.CVID = ? AND CV.UngVienID = UVPH.UngVienID
            WHERE UVPH.UngVienPhuHopID = ?
              AND UVPH.ViecLamID = ? AND UVPH.UngVienID = ?
              AND CV.LaCVMacDinh = 1 AND CV.TrangThai = 'HOAT_DONG'
        """, update_parameters)
    changed = cursor.fetchall()
    if len(changed) != 1:
        raise CycleStateError("Dữ liệu gợi ý vừa thay đổi. Vui lòng thử lại.")
    return changed[0][0], existing is None, decision.should_notify


def _lay_tai_khoan_nguoi_dang(cursor, nguoi_dang_id):
    cursor.execute("""
        SELECT NTD.TaiKhoanID
        FROM NhaTuyenDung NTD
        INNER JOIN TaiKhoan TK ON TK.TaiKhoanID = NTD.TaiKhoanID
        WHERE NTD.NhaTuyenDungID = ?
    """, (nguoi_dang_id,))
    rows = cursor.fetchall()
    if len(rows) != 1:
        raise CycleStateError("Không xác định được tài khoản người đăng tin.")
    return rows[0][0]


def _tao_thong_bao(cursor, tai_khoan_id, viec_lam, row, goi_y_id):
    # Người nhận phải vẫn là người đăng và còn quyền quản lý tin ở hiện tại.
    # Giữ khóa membership đến hết transaction; không chuyển thông báo cho admin.
    thong_tin_nguoi_nhan = _load_recruiter(cursor, tai_khoan_id)
    if (not _can_manage(thong_tin_nguoi_nhan, viec_lam["NguoiDangID"], viec_lam["CongTyID"])
            or thong_tin_nguoi_nhan["NhaTuyenDungID"] != viec_lam["NguoiDangID"]):
        return False

    ung_vien_id, _, ho_ten, _, diem, _ = row
    # Kiểm tra lại theo ứng viên + tin, không theo CV đã dùng để ứng tuyển.
    # Khóa được giữ trong transaction đồng bộ, trước INSERT và đặt DaThongBao.
    cursor.execute("""
        SELECT TOP 1 1
        FROM DonUngTuyen DUT WITH (HOLDLOCK)
        WHERE DUT.UngVienID = ? AND DUT.ViecLamID = ?
          AND (
              DUT.TrangThai IS NULL
              OR DUT.TrangThai <> 'RUT_HO_SO'
          )
    """, (ung_vien_id, viec_lam["ViecLamID"]))
    if cursor.fetchone() is not None:
        return False

    diem_text = format(diem, "f").rstrip("0").rstrip(".") if isinstance(
        diem, Decimal
    ) and diem.as_tuple().exponent < 0 else str(diem)
    noi_dung = (
        f"Chúng tôi tìm thấy ứng viên {ho_ten} có tỷ lệ phù hợp "
        f"{diem_text}% với công việc {viec_lam['TieuDe']}."
    )
    lien_ket = (
        "/nha-tuyen-dung/viec-lam-page"
        f"?viec_lam_id={viec_lam['ViecLamID']}&ung_vien_id={ung_vien_id}"
    )
    cursor.execute("""
        INSERT INTO ThongBao (
            TaiKhoanID, TieuDe, NoiDung, LoaiThongBao, LienKet, DaDoc, NgayTao
        )
        VALUES (?, N'Ứng viên có độ phù hợp cao', ?,
                'UNG_VIEN_PHU_HOP_95', ?, 0, SYSDATETIME())
    """, (tai_khoan_id, noi_dung, lien_ket))
    cursor.execute("""
        UPDATE UngVienPhuHopViecLam
        SET DaThongBao = 1, NgayThongBao = SYSDATETIME()
        OUTPUT INSERTED.UngVienPhuHopID
        WHERE UngVienPhuHopID = ? AND ViecLamID = ?
          AND UngVienID = ? AND DaThongBao = 0 AND DiemPhuHop >= 95
    """, (goi_y_id, viec_lam["ViecLamID"], ung_vien_id))
    if len(cursor.fetchall()) != 1:
        raise CycleStateError("Trạng thái thông báo vừa thay đổi. Vui lòng thử lại.")
    return True
