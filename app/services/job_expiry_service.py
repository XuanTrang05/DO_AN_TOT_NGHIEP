"""Synchronize job deadlines in the caller's SQL Server transaction."""

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


try:
    _BUSINESS_TIMEZONE = ZoneInfo("Asia/Ho_Chi_Minh")
except ZoneInfoNotFoundError:
    # Some Windows installations do not provide an IANA timezone database.
    _BUSINESS_TIMEZONE = timezone(timedelta(hours=7), "Asia/Ho_Chi_Minh")


def business_date(now=None):
    """Return the Vietnamese calendar date for an aware instant (UTC by default)."""
    if now is None:
        now = datetime.now(timezone.utc)
    if not isinstance(now, datetime):
        raise TypeError("now must be an aware datetime")
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must include a timezone")
    return now.astimezone(_BUSINESS_TIMEZONE).date()


def _deadline_date(today):
    if today is None:
        return business_date()
    if isinstance(today, datetime) or not isinstance(today, date):
        raise TypeError("today must be a calendar date")
    return today


def acquire_job_deadline_lock(cursor):
    """Use one lock order for expiry and soon-deadline notification requests."""
    cursor.execute("""
        IF @@TRANCOUNT = 0 BEGIN TRANSACTION;
        DECLARE @deadline_lock_result int;
        EXEC @deadline_lock_result = sys.sp_getapplock
            @Resource = N'TuyenDungAI.JobDeadlineSync',
            @LockMode = 'Exclusive',
            @LockOwner = 'Transaction',
            @LockTimeout = 10000;
        IF @deadline_lock_result < 0
            THROW 50001, 'Could not acquire job deadline sync lock.', 1;
    """)


def _create_deadline_notification(
    cursor,
    tai_khoan_id,
    viec_lam_id,
    tieu_de_viec_lam,
    loai_thong_bao,
    han_ung_tuyen=None,
):
    """Create at most one deadline notice; the caller holds the deadline lock."""
    if tai_khoan_id is None:
        return 0

    lien_ket = (
        "/nha-tuyen-dung/viec-lam-cua-toi-page"
        f"?viec_lam_id={viec_lam_id}&notice={loai_thong_bao}"
    )
    cursor.execute("""
        SELECT CASE WHEN NOT EXISTS (
            SELECT 1
            FROM ThongBao WITH (UPDLOCK, HOLDLOCK)
            WHERE TaiKhoanID = ?
              AND LoaiThongBao = ?
              AND LienKet = ?
        ) THEN 1 ELSE 0 END
    """, (tai_khoan_id, loai_thong_bao, lien_ket))
    if not cursor.fetchone()[0]:
        return 0

    if loai_thong_bao == "TIN_DA_HET_HAN":
        tieu_de = "Tin tuyển dụng đã hết hạn"
        noi_dung = f"Tin {tieu_de_viec_lam} đã hết hạn."
    else:
        tieu_de = "Tin tuyển dụng sắp hết hạn"
        noi_dung = (
            f"Tin {tieu_de_viec_lam} sẽ hết hạn vào ngày {han_ung_tuyen}."
        )

    cursor.execute("""
        INSERT INTO ThongBao (
            TaiKhoanID, TieuDe, NoiDung, LoaiThongBao, LienKet, DaDoc, NgayTao
        )
        VALUES (?, ?, ?, ?, ?, 0, SYSDATETIME())
    """, (tai_khoan_id, tieu_de, noi_dung, loai_thong_bao, lien_ket))
    return 1


def _sync_expired_jobs_and_notices(cursor, *, today=None, viec_lam_id=None):
    today = _deadline_date(today)
    acquire_job_deadline_lock(cursor)

    parameters = [today]
    job_filter = ""
    if viec_lam_id is not None:
        job_filter = "AND VL.ViecLamID = ?"
        parameters.append(viec_lam_id)
    cursor.execute(f"""
        SELECT
            VL.ViecLamID,
            VL.TieuDe,
            VL.TrangThai,
            NTD.TaiKhoanID
        FROM ViecLam VL WITH (UPDLOCK, HOLDLOCK)
        LEFT JOIN NhaTuyenDung NTD ON NTD.NhaTuyenDungID = VL.NguoiDangID
        WHERE VL.HanUngTuyen IS NOT NULL
          AND CAST(VL.HanUngTuyen AS date) < ?
          AND VL.TrangThai IN ('DANG_TUYEN', 'TAM_DUNG', 'HET_HAN')
          {job_filter}
        ORDER BY VL.ViecLamID ASC
    """, tuple(parameters))
    jobs = cursor.fetchall()
    transitioned_count = 0
    notification_count = 0

    for job_id, title, status, poster_account_id in jobs:
        if status in ("DANG_TUYEN", "TAM_DUNG"):
            cursor.execute("""
                UPDATE ViecLam
                SET TrangThai = 'HET_HAN', NgayCapNhat = SYSDATETIME()
                WHERE ViecLamID = ?
                  AND TrangThai IN ('DANG_TUYEN', 'TAM_DUNG')
                  AND HanUngTuyen IS NOT NULL
                  AND CAST(HanUngTuyen AS date) < ?
            """, (job_id, today))
            transitioned_count += 1

        notification_count += _create_deadline_notification(
            cursor,
            poster_account_id,
            job_id,
            title,
            "TIN_DA_HET_HAN",
        )

    return transitioned_count, notification_count


def sync_expired_jobs(cursor, *, today=None, viec_lam_id=None):
    """Persist overdue open/paused jobs and notices without committing.

    The deadline itself remains inclusive. DA_DONG is never modified or notified.
    Existing HET_HAN jobs receive any missing expired notice using the unchanged
    recipient/type/link key. Call before other reads/locks in a new transaction.
    For a job insert/edit, acquire_job_deadline_lock must precede business locks
    and writes; then pass that job's ID here before committing the write.
    """
    transitioned_count, _ = _sync_expired_jobs_and_notices(
        cursor, today=today, viec_lam_id=viec_lam_id
    )
    return transitioned_count


def run_job_expiry_sync(connection, cursor, *, today=None):
    """Commit a short expiry phase before the route starts its own work.

    The connection must use manual transactions and have no pending business
    work. Return the single business date to reuse in the request's SQL filters.
    In-transaction job writes should use sync_expired_jobs instead.
    """
    if connection.autocommit:
        raise ValueError("Job expiry synchronization requires autocommit=False")
    today = _deadline_date(today)
    try:
        sync_expired_jobs(cursor, today=today)
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    return today
