"""Serialize timestamps without guessing the timezone of SQL Server local time."""

from datetime import date, datetime, time, timezone


def to_utc_iso(value):
    """Serialize a datetime whose source is known to be UTC.

    SQL DATETIME2 is naive: attach UTC only when the caller knows its source.
    An aware datetime is converted to UTC without changing its instant.
    Calendar dates keep their date-only representation.
    """
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            value = value.replace(tzinfo=timezone.utc)
        else:
            value = value.astimezone(timezone.utc)
        return value.isoformat().replace("+00:00", "Z")
    if isinstance(value, date):
        return value.isoformat()
    raise TypeError("Expected a datetime, date, or None")


def serialize_datetime(value):
    """Keep unknown naive SQL wall time; preserve the instant of aware values.

    SYSDATETIME/GETDATE and unverified DB defaults must not be labelled UTC.
    """
    if isinstance(value, datetime):
        if value.tzinfo is not None and value.utcoffset() is not None:
            return to_utc_iso(value)
        return value.isoformat()
    if isinstance(value, (date, time)):
        return value.isoformat()
    return value
