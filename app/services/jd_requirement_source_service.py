"""Resolve already-parsed JD requirements against explicit structured inputs.

This module is pure: it opens no database/file, runs no parser or scorer, and
does not infer whether a historical zero was entered deliberately. Conflicting
values retain the existing structured engine input ONLY so callers can show
the evidence; callers must gate a new Matching with requirement_conflicts().
"""

from collections.abc import Mapping
from copy import deepcopy
from decimal import Decimal, InvalidOperation
import math
import re
import unicodedata


EXPERIENCE_FIELD = "KinhNghiemToiThieu"
EDUCATION_FIELD = "TrinhDoToiThieu"
EXPERIENCE_INVALID_MESSAGE = (
    "Kinh nghiệm tối thiểu phải là số từ 0 đến 99,99 năm, tối đa hai chữ số thập phân; "
    "để trống nếu chưa khai yêu cầu."
)
EXPERIENCE_CONFLICT_MESSAGE = (
    "Kinh nghiệm tối thiểu có dữ liệu mâu thuẫn hoặc chưa rõ. "
    "Vui lòng đối chiếu trường kinh nghiệm với nội dung yêu cầu và xác nhận lại."
)
EDUCATION_CONFLICT_MESSAGE = (
    "Bậc học vấn trong trường trình độ tối thiểu khác nội dung yêu cầu. "
    "Vui lòng đối chiếu và xác nhận lại yêu cầu bằng cấp."
)


class JDRequirementValidationError(ValueError):
    """A fixed field error; never reflect raw input or internal exception text."""

    field = EXPERIENCE_FIELD
    code = "JD_EXPERIENCE_INVALID"

    def __init__(self):
        self.message = EXPERIENCE_INVALID_MESSAGE
        super().__init__(self.message)
        self.errors = {self.field: EXPERIENCE_INVALID_MESSAGE}


class JDRequirementsConflict(ValueError):
    code = "JD_REQUIREMENTS_CONFIRMATION_REQUIRED"

    def __init__(self, errors=None):
        self.message = "Yêu cầu tuyển dụng cần được nhà tuyển dụng xác nhận lại trước khi tính Matching."
        super().__init__(self.message)
        allowed = {
            EXPERIENCE_FIELD: EXPERIENCE_CONFLICT_MESSAGE,
            EDUCATION_FIELD: EDUCATION_CONFLICT_MESSAGE,
        }
        # Select fixed messages only; never reflect text from a caller.
        self.errors = {field: message for field, message in allowed.items()
                       if isinstance(errors, Mapping) and field in errors}


def normalize_structured_experience(value):
    """Validate the existing decimal(4,2) field, preserving missing vs zero."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        raise JDRequirementValidationError()
    if isinstance(value, str):
        value = value.strip()
        if not re.fullmatch(r"\d+(?:[.,]\d{1,2})?", value):
            raise JDRequirementValidationError()
        value = value.replace(",", ".")
    try:
        number = Decimal(str(value))
        if (not number.is_finite() or number < 0 or number > Decimal("99.99")
                or number != number.quantize(Decimal("0.01"))):
            raise JDRequirementValidationError()
    except (InvalidOperation, ValueError, OverflowError):
        raise JDRequirementValidationError() from None
    return float(number)


def _text_number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        return None
    try:
        number = float(value)
    except (ValueError, OverflowError):
        return None
    return number if math.isfinite(number) and number >= 0 else None


def _same_number(left, right):
    return abs(left - right) <= 1e-9


def _normal_text(value):
    if not isinstance(value, str):
        return ""
    text = unicodedata.normalize("NFD", value.strip().casefold().replace("đ", "d"))
    return "".join(char for char in text if unicodedata.category(char) != "Mn")


def _degree_level(value):
    normalized = _normal_text(value)
    # Exact word boundaries avoid treating a workplace/school substring as a
    # new requirement. These are names of levels, not a graduation inference.
    for level, pattern in (
        ("Thạc sĩ", r"\b(?:thac si|master(?:'s)?(?: degree)?)\b"),
        ("Đại học", r"\b(?:dai hoc|cu nhan|bachelor(?:'s)?(?: degree)?|university degree)\b"),
        ("Cao đẳng", r"\b(?:cao dang|college degree)\b"),
    ):
        if re.search(pattern, normalized):
            return level
    return None


def _append_warning(result, criterion, reason, requirement):
    current = result.get("TieuChiChuaDanhGia")
    if not isinstance(current, list):
        current = []
        result["TieuChiChuaDanhGia"] = current
    warning = {"TieuChi": criterion, "LyDo": reason, "YeuCau": requirement}
    if warning not in current:
        current.append(warning)


def _experience(result, job):
    structured = normalize_structured_experience(job.get(EXPERIENCE_FIELD))
    evidence = result.get("KinhNghiemEvidence")
    legacy = not isinstance(evidence, Mapping)
    evidence = evidence if isinstance(evidence, Mapping) else {}
    status = evidence.get("Status", "LEGACY_UNVERIFIED")
    text_minimum = _text_number(evidence.get("MinimumYears"))
    ambiguous = (status == "AMBIGUOUS" or evidence.get("RequiresConfirmation") is True
                 or status not in {"NOT_FOUND", "EXPLICIT_ZERO", "MINIMUM", "LEGACY_UNVERIFIED"}
                 or (status in {"MINIMUM", "EXPLICIT_ZERO"} and text_minimum is None)
                 or (status == "EXPLICIT_ZERO" and text_minimum != 0)
                 or (status == "NOT_FOUND" and evidence.get("MinimumYears") is not None))
    text_asserted = status in {"MINIMUM", "EXPLICIT_ZERO"} and text_minimum is not None
    conflict = (structured is not None and text_asserted
                and not _same_number(structured, text_minimum))
    if structured is not None:
        minimum = structured
        source = "STRUCTURED"
        reason = "SOURCES_AGREE" if text_asserted and not conflict else "STRUCTURED_ONLY"
        result[EXPERIENCE_FIELD] = structured
    elif text_asserted:
        minimum, source, reason = text_minimum, "TEXT", "TEXT_ONLY"
        result[EXPERIENCE_FIELD] = text_minimum
    else:
        minimum, source, reason = None, "UNSPECIFIED", "NO_REQUIREMENT_EVIDENCE"
        # Keep the existing numeric scorer contract for a genuinely absent
        # requirement. Metadata distinguishes that absence from explicit zero.
        if not legacy:
            result[EXPERIENCE_FIELD] = 0.0
        else:
            # An old numeric parser value may be the upper end of a range.
            # Without the new evidence contract it cannot authorize scoring.
            minimum = None
            source, reason = "LEGACY_PARSER", "PARSER_EVIDENCE_UNAVAILABLE"
            ambiguous = True
    resolved_status = "RESOLVED" if minimum is not None else "NOT_SPECIFIED"
    if legacy and structured is None:
        resolved_status = "LEGACY_UNVERIFIED"
    if conflict or ambiguous:
        resolved_status = ("CONFLICT" if conflict else
                           "LEGACY_UNVERIFIED" if legacy and structured is None else "AMBIGUOUS")
        reason = ("EXPERIENCE_SOURCE_CONFLICT" if conflict else
                  "PARSER_EVIDENCE_UNAVAILABLE" if legacy and structured is None else
                  "TEXT_EXPERIENCE_AMBIGUOUS")
        _append_warning(result, "KinhNghiem", reason, EXPERIENCE_CONFLICT_MESSAGE)
    return {
        "Status": resolved_status, "Source": source, "StructuredYears": structured,
        "TextMinimumYears": text_minimum, "MinimumYears": minimum,
        "RequiresConfirmation": bool(conflict or ambiguous), "Reason": reason,
    }


def _education(result, job):
    raw_structured = job.get(EDUCATION_FIELD)
    structured = raw_structured.strip() if isinstance(raw_structured, str) else None
    structured = structured or None
    parsed = result.get("HocVan")
    text_level = _degree_level(parsed)
    structured_level = _degree_level(structured)
    ambiguous = False
    groups = None
    evidence_status = "LEGACY_UNVERIFIED"
    if "HocVanEvidence" in result:
        evidence = result["HocVanEvidence"]
        groups = evidence.get("MandatoryLevelGroups") if isinstance(evidence, Mapping) else None
        evidence_status = evidence.get("Status") if isinstance(evidence, Mapping) else None
        valid = (isinstance(evidence, Mapping)
                 and evidence_status in {"NOT_FOUND", "REQUIRED", "AMBIGUOUS"}
                 and type(evidence.get("RequiresConfirmation")) is bool
                 and isinstance(groups, list) and len(groups) <= 32
                 and all(isinstance(group, list) and 0 < len(group) <= 3
                         and all(type(level) is str and _degree_level(level) == level
                                 for level in group) for group in groups)
                 and (evidence_status != "NOT_FOUND" or not groups)
                 and (evidence_status != "REQUIRED" or bool(groups)))
        if not valid:
            groups, text_level, ambiguous = [], None, True
            evidence_status = "INVALID"
        else:
            accepted = set(groups[0]).intersection(*map(set, groups[1:])) if groups else set()
            ambiguous = (evidence_status == "AMBIGUOUS" or evidence["RequiresConfirmation"]
                         or bool(groups) and not accepted)
            # TextLevel is evidence for one mandatory level only. Preserve the
            # legacy parsed HocVan field separately; do not choose a highest
            # level among alternatives for this conflict check.
            text_level = next(iter(accepted)) if len(accepted) == 1 and not ambiguous else None
    conflict = (structured_level is not None and
                (any(structured_level not in group for group in groups)
                 if groups is not None and not ambiguous else
                 text_level is not None and structured_level != text_level))
    if structured:
        result["HocVan"] = structured
        source, level = "STRUCTURED", structured_level
        agree = (groups is not None and bool(groups) and not ambiguous and not conflict
                 or text_level == structured_level and text_level is not None)
        reason = "SOURCES_AGREE" if agree else "STRUCTURED_ONLY"
    else:
        source, level = ("TEXT", text_level) if text_level else ("UNSPECIFIED", None)
        reason = "TEXT_ONLY" if text_level else "NO_DEGREE_LEVEL_EVIDENCE"
    status = "RESOLVED" if level else "NOT_SPECIFIED"
    # Keep existing parser warnings for a stated major/graduation requirement
    # with no level. This does not synthesize a level or change scoring policy.
    if (not level and isinstance(result.get("YeuCauChuyenNganh"), list)
            and result["YeuCauChuyenNganh"]):
        status, reason = "UNASSESSED", "EDUCATION_MAJOR_WITHOUT_DEGREE_LEVEL"
    if conflict:
        status, reason = "CONFLICT", "EDUCATION_SOURCE_CONFLICT"
        _append_warning(result, "HocVan", reason, EDUCATION_CONFLICT_MESSAGE)
    elif ambiguous:
        status, reason = "AMBIGUOUS", "EDUCATION_EVIDENCE_UNVERIFIABLE"
        _append_warning(result, "HocVan", reason, EDUCATION_CONFLICT_MESSAGE)
    return {
        "Status": status, "Source": source, "StructuredLevel": structured,
        "TextLevel": text_level, "Level": level,
        "RequiresConfirmation": bool(conflict or ambiguous), "Reason": reason,
        "TextEvidenceStatus": evidence_status,
        "MandatoryLevelGroups": deepcopy(groups) if groups is not None else None,
    }


def resolve_job_requirements(job, jd_features):
    """Return a separate feature snapshot with source evidence and no scoring."""
    if not isinstance(job, Mapping) or not isinstance(jd_features, Mapping):
        raise ValueError("JD_REQUIREMENT_INPUT_INVALID")
    result = deepcopy(dict(jd_features))
    experience = _experience(result, job)
    education = _education(result, job)
    result["_JDRequirements"] = {
        "Version": 1, "Experience": experience, "Education": education,
    }
    return result


def requirement_conflicts(resolved):
    """Return field errors that callers must resolve before new scoring."""
    if not isinstance(resolved, Mapping):
        return {}
    evidence = resolved.get("_JDRequirements")
    if not isinstance(evidence, Mapping):
        return {}
    errors = {}
    for key, field, message in (
        ("Experience", EXPERIENCE_FIELD, EXPERIENCE_CONFLICT_MESSAGE),
        ("Education", EDUCATION_FIELD, EDUCATION_CONFLICT_MESSAGE),
    ):
        record = evidence.get(key)
        if isinstance(record, Mapping) and record.get("RequiresConfirmation") is True:
            errors[field] = message
    return errors


def ensure_job_requirements(resolved):
    """Gate a new computation; returning a value never itself scores or writes."""
    errors = requirement_conflicts(resolved)
    if errors:
        raise JDRequirementsConflict(errors)
    return resolved
