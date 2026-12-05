"""Pure policy for one job/candidate suggestion and its default-CV cycle.

All times must come from the same database time axis.  This module does not
read a clock, access SQL/AI, or create a cycle from a job or Matching ID.
SQL callers must compare datetime2(7) cycle anchors in SQL and pass the exact
``same_cycle`` result: Python/pyodbc datetimes have only microsecond precision.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Mapping


class CycleStateError(ValueError):
    """Safe fixed-code policy failure; never includes candidate information."""


@dataclass(frozen=True)
class CycleDecision:
    eligible_for_sync: bool
    visible: bool
    should_notify: bool
    new_cycle: bool
    legacy_transition: bool
    cycle_anchor: datetime | None
    first_priority_at: datetime | None
    original_priority_until: datetime | None
    display_until: datetime
    priority: bool
    notification_sent: bool
    notification_at: datetime | None

    @property
    def values(self):
        """Fresh mapping for the existing suggestion UPDATE/INSERT fields.

        The SQL writer must copy the cycle anchor from CV.NgayDatMacDinh
        directly, rather than binding ``cycle_anchor`` back through pyodbc.
        For a legacy decision all three cycle columns must remain NULL.
        """
        return {
            "ChuKyNgayDatMacDinh": self.cycle_anchor,
            "NgayDauDat95": self.first_priority_at,
            "HanUuTienGoc": self.original_priority_until,
            "HanHienThi": self.display_until,
            "LaUuTien95": int(self.priority),
            "DaThongBao": int(self.notification_sent),
            "NgayThongBao": self.notification_at,
        }


def _time(value, now, *, optional=False):
    if value is None and optional:
        return None
    if not isinstance(value, datetime):
        raise CycleStateError("CYCLE_TIMESTAMP_INVALID")
    if (value.utcoffset() is None) != (now.utcoffset() is None):
        raise CycleStateError("CYCLE_TIME_AXIS_MISMATCH")
    return value


def _flag(value):
    if not isinstance(value, (bool, int)) or value not in (0, 1):
        raise CycleStateError("CYCLE_FLAG_INVALID")
    return bool(value)


def _score(value):
    if isinstance(value, bool):
        raise CycleStateError("CYCLE_SCORE_INVALID")
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise CycleStateError("CYCLE_SCORE_INVALID") from None
    if not number.is_finite() or not 0 <= number <= 100:
        raise CycleStateError("CYCLE_SCORE_INVALID")
    return number


def _id(value):
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise CycleStateError("CYCLE_CV_ID_INVALID")
    return value


def _after_days(value, days):
    try:
        return value + timedelta(days=days)
    except OverflowError:
        raise CycleStateError("CYCLE_TIMESTAMP_OUT_OF_RANGE") from None


def _decision(*, eligible, visible, notify=False, new_cycle=False, legacy=False,
              anchor=None, first=None, priority_until=None, display_until,
              priority=False, sent=False, notification_at=None):
    return CycleDecision(
        eligible_for_sync=eligible, visible=visible, should_notify=notify,
        new_cycle=new_cycle, legacy_transition=legacy, cycle_anchor=anchor,
        first_priority_at=first, original_priority_until=priority_until,
        display_until=display_until, priority=priority,
        notification_sent=sent, notification_at=notification_at,
    )


def evaluate_candidate_cycle(*, cv_id, default_set_at, score, now,
                             existing=None, same_cycle=None):
    """Return an immutable decision without modifying the historical row.

    ``existing`` uses SQL column names: CVID, NgayPhatHien, HanHienThi,
    LaUuTien95, DaThongBao, NgayThongBao and the three cycle columns.
    ``same_cycle`` is the SQL equality result for CVID + datetime2(7) anchor.
    For an all-NULL legacy row, leave it None unless a new cycle is proven.

    Legacy rows retain their existing deadline and notification state, with
    no invented first-95 timestamp and no extra seven days.  Their currently
    active stored deadline is a bounded transition scope, not a reconstructed
    priority timestamp.  A fresh score below 95 still loses visibility after
    the normal two-day window.  A later rebound can use the preserved deadline.
    """
    cv_id = _id(cv_id)
    if not isinstance(now, datetime):
        raise CycleStateError("CYCLE_TIMESTAMP_INVALID")
    default_set_at = _time(default_set_at, now)
    if default_set_at > now:
        raise CycleStateError("CYCLE_DEFAULT_IN_FUTURE")
    points = _score(score)
    if same_cycle is not None and not isinstance(same_cycle, bool):
        raise CycleStateError("CYCLE_COMPARISON_INVALID")
    ordinary_until = _after_days(default_set_at, 2)
    ordinary_active = now <= ordinary_until

    if existing is None:
        if same_cycle is True:
            raise CycleStateError("CYCLE_COMPARISON_INVALID")
        is_new = True
        anchor = default_set_at
        first = priority_until = notification_at = None
        sent = False
    else:
        if not isinstance(existing, Mapping):
            raise CycleStateError("CYCLE_ROW_INVALID")
        try:
            old_cv = _id(existing["CVID"])
            detected = _time(existing["NgayPhatHien"], now)
            display = _time(existing["HanHienThi"], now)
            old_priority = _flag(existing["LaUuTien95"])
            sent = _flag(existing["DaThongBao"])
            notification_at = _time(existing.get("NgayThongBao"), now, optional=True)
            anchor = _time(existing.get("ChuKyNgayDatMacDinh"), now, optional=True)
            first = _time(existing.get("NgayDauDat95"), now, optional=True)
            priority_until = _time(existing.get("HanUuTienGoc"), now, optional=True)
        except KeyError:
            raise CycleStateError("CYCLE_ROW_INVALID") from None
        if detected > now or (notification_at is not None and notification_at > now):
            raise CycleStateError("CYCLE_TIMESTAMP_IN_FUTURE")
        if (first is None) != (priority_until is None):
            raise CycleStateError("CYCLE_PRIORITY_PAIR_INVALID")
        if anchor is None and first is not None:
            raise CycleStateError("CYCLE_ANCHOR_MISSING")
        if anchor is not None:
            if anchor > now:
                raise CycleStateError("CYCLE_ANCHOR_IN_FUTURE")
            if first is not None and (
                first < anchor or first > now
                or priority_until != _after_days(first, 7)
            ):
                raise CycleStateError("CYCLE_PRIORITY_BOUNDS_INVALID")
            if same_cycle is None:
                raise CycleStateError("CYCLE_SQL_COMPARISON_REQUIRED")
        if same_cycle is True and old_cv != cv_id:
            raise CycleStateError("CYCLE_COMPARISON_INVALID")

        is_new = old_cv != cv_id or same_cycle is False
        if not is_new and anchor is None:
            # Keep every legacy timestamp unchanged.  In particular, do not
            # derive first95 by subtracting seven days from HanHienThi.
            eligible = ordinary_active or now <= display
            visible = bool(eligible and now <= display and points > 60 and (
                ordinary_active or (points >= 95 and now <= display)
            ))
            return _decision(
                eligible=eligible, visible=visible, legacy=True,
                display_until=display, priority=bool(points >= 95),
                sent=sent, notification_at=notification_at,
            )
        if is_new:
            anchor = default_set_at
            first = priority_until = notification_at = None
            sent = False

    eligible = ordinary_active or (
        not is_new and priority_until is not None and now <= priority_until
    )
    if not eligible:
        # The caller must not run Matching or persist this decision.  Returning
        # the old priority boundaries also prevents accidental extension.
        return _decision(
            eligible=False, visible=False, new_cycle=is_new, anchor=anchor,
            first=first, priority_until=priority_until,
            display_until=priority_until or ordinary_until,
            priority=bool(points >= 95), sent=sent, notification_at=notification_at,
        )
    if points >= 95 and first is None:
        # Only an eligible ordinary-cycle candidate can first cross the threshold.
        first = now
        priority_until = _after_days(now, 7)
    priority = points >= 95
    display_until = priority_until if priority and priority_until is not None else ordinary_until
    visible = bool(points > 60 and now <= display_until)
    return _decision(
        eligible=True, visible=visible,
        notify=bool(priority and visible and not sent),
        new_cycle=is_new, anchor=anchor, first=first,
        priority_until=priority_until, display_until=display_until,
        priority=priority, sent=sent, notification_at=notification_at,
    )
