"""Create notifications inside the transaction owned by the calling route."""


def application_notification_link(don_ung_tuyen_id):
    """Use the application identifier, never candidate names or message text."""
    return (
        "/nha-tuyen-dung/ung-vien-page"
        f"?don_ung_tuyen_id={don_ung_tuyen_id}"
    )


def mark_application_notifications_read(cursor, tai_khoan_id, don_ung_tuyen_id):
    """Acknowledge only this account's new-application notices in caller's transaction."""
    cursor.execute("""
        UPDATE ThongBao
        SET DaDoc = 1
        WHERE TaiKhoanID = ?
          AND LoaiThongBao = 'UNG_VIEN_MOI_UNG_TUYEN'
          AND LienKet = ?
          AND DaDoc = 0
    """, (tai_khoan_id, application_notification_link(don_ung_tuyen_id)))
    return cursor.rowcount


def create_notification(
    cursor,
    tai_khoan_id,
    tieu_de,
    noi_dung,
    loai_thong_bao,
    lien_ket=None,
):
    """Insert one event notification without committing the caller's transaction."""
    cursor.execute("""
        INSERT INTO ThongBao (
            TaiKhoanID, TieuDe, NoiDung, LoaiThongBao, LienKet, DaDoc, NgayTao
        )
        VALUES (?, ?, ?, ?, ?, 0, SYSDATETIME())
    """, (
        tai_khoan_id,
        tieu_de,
        noi_dung,
        loai_thong_bao,
        lien_ket,
    ))


def sync_recruiter_job_deadline_notifications(cursor, tai_khoan_id, *, today=None):
    """Sync the direct poster's deadlines; the caller must commit or roll back.

    The common transaction lock serializes expiry and inbox sync before any
    profile/job locks. The recipient/type/stable job link remains unchanged.
    Missing or ambiguous profiles do not block access to the personal inbox.
    """
    from datetime import timedelta

    from app.services.job_expiry_service import (
        _create_deadline_notification,
        _deadline_date,
        _sync_expired_jobs_and_notices,
    )

    today = _deadline_date(today)
    _, created_count = _sync_expired_jobs_and_notices(cursor, today=today)

    cursor.execute("""
        SELECT NhaTuyenDungID
        FROM NhaTuyenDung WITH (UPDLOCK, HOLDLOCK)
        WHERE TaiKhoanID = ?
    """, (tai_khoan_id,))
    profiles = cursor.fetchall()

    if len(profiles) != 1:
        return created_count

    nha_tuyen_dung_id = profiles[0][0]
    cursor.execute("""
        SELECT
            VL.ViecLamID,
            VL.TieuDe,
            CONVERT(varchar(10), VL.HanUngTuyen, 103) AS HanUngTuyenHienThi
        FROM ViecLam VL
        WHERE VL.NguoiDangID = ?
          AND VL.HanUngTuyen IS NOT NULL
          AND VL.TrangThai NOT IN ('DA_DONG', 'HET_HAN')
          AND CAST(VL.HanUngTuyen AS date) BETWEEN ? AND ?
        ORDER BY VL.ViecLamID ASC
    """, (nha_tuyen_dung_id, today, today + timedelta(days=3)))
    jobs = cursor.fetchall()

    for job in jobs:
        viec_lam_id, tieu_de_viec_lam, han_ung_tuyen = job
        created_count += _create_deadline_notification(
            cursor,
            tai_khoan_id,
            viec_lam_id,
            tieu_de_viec_lam,
            "TIN_SAP_HET_HAN",
            han_ung_tuyen,
        )

    return created_count
