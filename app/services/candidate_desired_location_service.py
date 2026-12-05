"""Map candidate province choices to existing DiaDiem rows, without writes.

Only the versioned 34-current-province catalog is accepted for a new choice.
Legacy district IDs/text are preserved until a caller explicitly changes them.
The catalog describes geography; it never authorizes inventing a SQL identifier.
"""
from app.services.workplace_location_service import get_province, resolve_workplace


class DesiredLocationError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def validate_current_province_key(value, *, required=False):
    if value is None or value == "":
        if required:
            raise DesiredLocationError("Vui lòng chọn địa điểm làm việc mong muốn")
        return None
    entry = get_province(value)
    if entry is None or entry["kind"] != "CURRENT":
        raise DesiredLocationError("Tỉnh/thành phố mong muốn không thuộc danh mục hiện hành.")
    return entry["key"]


def _structured_province(location_id, province_name):
    resolution = resolve_workplace({
        "DiaDiemID": location_id, "WorkplaceLocationID": location_id,
        "WorkplaceProvince": province_name,
    })
    keys = resolution.get("province_keys", ())
    return get_province(keys[0]) if len(keys) == 1 else None


def desired_province_data(location_id, province_name):
    """Normalize a verified existing province field, never a free-text address."""
    entry = _structured_province(location_id, province_name)
    if entry is not None and entry["kind"] != "CURRENT":
        entry = get_province(entry.get("current_key"))
    if entry is None or entry["kind"] != "CURRENT":
        return {"TinhThanhPhoKey": None, "TenTinhThanhPhoMongMuon": None}
    return {"TinhThanhPhoKey": entry["key"], "TenTinhThanhPhoMongMuon": entry["name"]}


def resolve_current_province(cursor, key):
    """Require one existing current province-level row; never pick a district.

    HOLDLOCK protects the matching SQL range until the caller finishes its
    registration/profile transaction. Missing/ambiguous catalogs fail closed.
    """
    key = validate_current_province_key(key, required=True)
    cursor.execute("""
        SELECT DiaDiemID, Tinh_ThanhPho, QuanHuyen
        FROM DiaDiem WITH (HOLDLOCK)
        WHERE QuanHuyen IS NULL OR LTRIM(RTRIM(QuanHuyen)) = N''
        ORDER BY DiaDiemID
    """)
    matches = []
    seen = set()
    for row in cursor.fetchall():
        identifier, province_name, district_name = row
        if (type(identifier) is not int or not 0 < identifier <= 2147483647
                or identifier in seen or (district_name is not None
                                          and (not isinstance(district_name, str)
                                               or district_name.strip()))):
            raise DesiredLocationError("Dữ liệu danh mục địa điểm cần được kiểm tra.", 409)
        seen.add(identifier)
        entry = _structured_province(identifier, province_name)
        if entry is not None and entry["kind"] == "CURRENT" and entry["key"] == key:
            matches.append((identifier, entry["name"]))
    if len(matches) != 1:
        raise DesiredLocationError(
            "Tỉnh/thành phố đã chọn chưa có một địa điểm cấp tỉnh duy nhất trong hệ thống. "
            "Vui lòng liên hệ quản trị viên; chưa có thay đổi nào được lưu.", 409,
        )
    return matches[0]


def resolve_legacy_location(cursor, location_id):
    """Keep the existing ID API while requiring a real, recognized location."""
    cursor.execute("""
        SELECT Tinh_ThanhPho, QuanHuyen
        FROM DiaDiem WITH (HOLDLOCK)
        WHERE DiaDiemID = ?
    """, (location_id,))
    location = cursor.fetchone()
    if location is None:
        raise DesiredLocationError("Địa điểm mong muốn không tồn tại.")
    province_name, district_name = location
    normalized = desired_province_data(location_id, province_name)
    if normalized["TinhThanhPhoKey"] is None:
        raise DesiredLocationError("Địa điểm mong muốn chưa ánh xạ được tới tỉnh/thành phố hợp lệ.")
    display = ", ".join(part.strip() for part in (district_name, province_name)
                        if isinstance(part, str) and part.strip()) or None
    return location_id, display, province_name
