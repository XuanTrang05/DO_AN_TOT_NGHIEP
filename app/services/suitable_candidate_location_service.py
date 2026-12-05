"""Pure province matching for desired locations; no SQL, AI, or profile content.

The workplace resolver already validates the origin of the job location. Both
historical and current names are compared in the dated current province scope,
never by district IDs or company headquarters.
"""
from app.services.workplace_location_service import get_province, resolve_workplace


def current_workplace_provinces(job):
    resolution = resolve_workplace(job)
    if resolution.get("source") == "UNKNOWN":
        return frozenset()
    provinces = set()
    for key in resolution.get("province_keys", ()):
        entry = get_province(key)
        if entry is None:
            return frozenset()
        current_key = entry["key"] if entry["kind"] == "CURRENT" else entry["current_key"]
        current = get_province(current_key)
        if current is None or current["kind"] != "CURRENT":
            return frozenset()
        provinces.add(current_key)
    return frozenset(provinces)


def matching_desired_location_ids(job, locations):
    """Return verified DiaDiem IDs whose province is a job workplace province.

    Only the public location catalog is passed in. No candidate record or CV is
    fetched in order to discover which location IDs are permitted.
    """
    job_provinces = current_workplace_provinces(job)
    if not job_provinces:
        return ()
    identifiers, accepted = set(), set()
    for row in locations:
        if len(row) != 2:
            raise ValueError("INVALID_DESIRED_LOCATION_CATALOG")
        identifier, province_name = row
        if (type(identifier) is not int or not 0 < identifier <= 2147483647
                or identifier in identifiers):
            raise ValueError("INVALID_DESIRED_LOCATION_CATALOG")
        identifiers.add(identifier)
        desired = current_workplace_provinces({
            "DiaDiemID": identifier,
            "WorkplaceLocationID": identifier,
            "WorkplaceProvince": province_name,
        })
        if desired and job_provinces.intersection(desired):
            accepted.add(identifier)
    return tuple(sorted(accepted))
