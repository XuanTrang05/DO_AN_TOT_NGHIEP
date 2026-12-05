"""Candidate-row serialization shared by CV writes and internal Matching.

The caller owns the transaction. The lock deliberately precedes CV row locks
and lasts until that transaction commits or rolls back; this module never
commits, starts background work, or imports application configuration.
"""


def lock_candidate_default(cursor, ung_vien_id):
    """Lock the stable owner row; return False if that owner no longer exists."""
    if isinstance(ung_vien_id, bool) or not isinstance(ung_vien_id, int) or ung_vien_id <= 0:
        raise ValueError("Invalid candidate identity for default-CV lock")
    cursor.execute("""
        SELECT UngVienID
        FROM UngVien WITH (UPDLOCK, HOLDLOCK)
        WHERE UngVienID = ?
    """, (ung_vien_id,))
    row = cursor.fetchone()
    return row is not None and row[0] == ung_vien_id
