"""Pure input fingerprints for a future, explicitly authorized Matching refresh.

It performs no I/O, imports no application/parser/AI modules, reads no clock,
and logs nothing. Writers may attach its metadata to new results; comparison
does not itself change the current cache/reuse policy.
Callers supply the actual source, parsed snapshots, implementation revisions,
configuration and parser context; fingerprints do not establish ownership.

Source changes require examination, not necessarily rescoring. FRESH below
means only that verified feature inputs and pipeline contracts agree. A future
caller must still check snapshot relations, authorization and eligibility.
Legacy metadata without that evidence remains UNKNOWN, never implicitly stale.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
import hashlib
import json
import math
import re


METADATA_KEY = "_MatchingInput"
METADATA_VERSION = 1
FEATURE_CONTRACT_VERSION = 3
PIPELINE_CONTRACT_VERSION = 1
JD_SOURCE_FIELDS = (
    "TieuDe", "MoTa", "YeuCau", "KinhNghiemToiThieu", "TrinhDoToiThieu",
)
CV_FEATURE_FIELDS = (
    "KyNang", "KinhNghiemNam", "NganhPhuHopNhat", "HocVan", "ChungChi",
)
JD_FEATURE_FIELDS = (
    "KyNangBatBuoc", "KinhNghiemToiThieu", "NganhNghe",
    "HocVan", "ChungChi", "YeuCauTotNghiep", "TieuChiChuaDanhGia",
)
PIPELINE_COMPONENTS = (
    "cv_parser", "jd_parser", "normalization", "scorer", "pdf_extractor",
)
_SHA256 = re.compile(r"[0-9a-f]{64}\Z")


class MatchingInputError(ValueError):
    """Constant error codes only: never interpolate input, paths or JSON."""


@dataclass(frozen=True)
class FreshnessResult:
    status: str
    reason: str
    jd_source_changed: bool | None = None
    cv_source_changed: bool | None = None


def _typed(value, ancestors=None, depth=0):
    """Unambiguous encoding; preserve types, presence and container order.

    Even nested mapping order is retained: the engine consumes HocVan mapping
    values in insertion order. Sets, arbitrary objects and nonfinite numbers
    are rejected instead of using default=str or silently normalizing them.
    """
    if depth > 64:
        raise MatchingInputError("INPUT_STRUCTURE_INVALID")
    if value is None:
        return ["null"]
    if type(value) is bool:
        return ["bool", value]
    if type(value) is int:
        try:
            return ["int", str(value)]
        except ValueError:
            raise MatchingInputError("INPUT_NUMBER_INVALID") from None
    if type(value) is float:
        if not math.isfinite(value):
            raise MatchingInputError("INPUT_NUMBER_INVALID")
        return ["float", value.hex()]
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise MatchingInputError("INPUT_NUMBER_INVALID")
        return ["decimal", str(value)]
    if type(value) is str:
        return ["str", value]
    if not isinstance(value, (Mapping, list)):
        raise MatchingInputError("INPUT_TYPE_UNSUPPORTED")

    ancestors = set() if ancestors is None else ancestors
    identity = id(value)
    if identity in ancestors:
        raise MatchingInputError("INPUT_STRUCTURE_INVALID")
    ancestors.add(identity)
    try:
        if isinstance(value, Mapping):
            if any(type(key) is not str for key in value):
                raise MatchingInputError("INPUT_KEY_INVALID")
            return ["object", [[key, _typed(item, ancestors, depth + 1)]
                               for key, item in value.items()]]
        return ["list", [_typed(item, ancestors, depth + 1) for item in value]]
    finally:
        ancestors.remove(identity)


def _digest(domain, value):
    try:
        encoded = json.dumps(
            [domain, _typed(value)], ensure_ascii=False,
            separators=(",", ":"), allow_nan=False,
        ).encode("utf-8")
    except (UnicodeError, RecursionError, OverflowError):
        raise MatchingInputError("INPUT_ENCODING_INVALID") from None
    return hashlib.sha256(encoded).hexdigest()


def _projection(data, fields):
    if not isinstance(data, Mapping):
        raise MatchingInputError("INPUT_OBJECT_REQUIRED")
    # Fixed outer field order; absence cannot collide with a user-supplied value.
    return [[field, field in data, data[field] if field in data else None]
            for field in fields]


def fingerprint_jd_source(job):
    """Hash only service-consumed raw fields, before text assembly/overrides.

    Keep NULL vs zero and raw whitespace: service fallback/override decisions
    depend on them. A changed source hash alone never proves a changed score.
    Salary, location, deadline, NganhNgheID and ownership fields are excluded.
    """
    return _digest("jd-source-v1", _projection(job, JD_SOURCE_FIELDS))


def fingerprint_cv_source(content, *, source_kind, parser_context):
    """Hash PDF bytes or exact stored text, without opening any file.

    PDF layout affects certificate parsing, so extracted text alone is not a
    substitute for PDF bytes. Never pass a filename, path or mtime as content.
    parser_context must include the caller-observed ISO as_of_date because the
    current CV parser uses today's date for ongoing work experience. Additional
    context is hashed, not stored. Supplying context does not change the parser.
    """
    if source_kind == "PDF":
        if type(content) is not bytes or not content:
            raise MatchingInputError("CV_SOURCE_INVALID")
        content_hash = hashlib.sha256(content).hexdigest()
    elif source_kind in ("STORED_TEXT", "SAVED_SUMMARY"):
        if type(content) is not str or not content.strip():
            raise MatchingInputError("CV_SOURCE_INVALID")
        domain = "cv-saved-summary-v1" if source_kind == "SAVED_SUMMARY" else "cv-stored-text-v1"
        content_hash = _digest(domain, content)
    else:
        raise MatchingInputError("CV_SOURCE_KIND_INVALID")

    if not isinstance(parser_context, Mapping):
        raise MatchingInputError("CV_PARSER_CONTEXT_REQUIRED")
    as_of = parser_context.get("as_of_date")
    try:
        valid_date = (type(as_of) is str and len(as_of) == 10
                      and date.fromisoformat(as_of).isoformat() == as_of)
    except ValueError:
        valid_date = False
    if not valid_date:
        raise MatchingInputError("CV_PARSER_CONTEXT_INVALID")
    return _digest("cv-source-v1", {
        "SourceKind": source_kind, "ContentSHA256": content_hash,
        "ParserContext": parser_context,
    })


def fingerprint_cv_features(parsed_cv):
    return _digest("cv-features-v1", _projection(parsed_cv, CV_FEATURE_FIELDS))


def fingerprint_jd_features(parsed_jd):
    return _digest("jd-features-v3-five-criteria", _projection(parsed_jd, JD_FEATURE_FIELDS))


def _is_digest(value):
    return type(value) is str and _SHA256.fullmatch(value) is not None


def fingerprint_component(artifacts, *, version):
    """Identify caller-supplied implementation bytes, not a model label alone.

    No filesystem access: a future integration supplies approved code/dictionary
    artifacts and dependency-version manifest bytes. Artifact names are sorted;
    their contents and declared version are hashed and never returned as text.
    """
    if type(version) is not str or not version.strip():
        raise MatchingInputError("COMPONENT_VERSION_REQUIRED")
    if not isinstance(artifacts, Mapping) or not artifacts:
        raise MatchingInputError("COMPONENT_ARTIFACTS_REQUIRED")
    if any(type(name) is not str or not name
           or type(content) is not bytes or not content
           for name, content in artifacts.items()):
        raise MatchingInputError("COMPONENT_ARTIFACT_INVALID")
    revisions = [[name, hashlib.sha256(artifacts[name]).hexdigest()]
                 for name in sorted(artifacts)]
    return _digest("pipeline-component-v1", [version, revisions])


def build_pipeline_contract(*, component_revisions, configuration):
    """Record implementation/config identity; do not import or alter the engine.

    configuration must describe the actual weights, equivalent-skill groups and
    dependency/normalization settings, not a new set of weights for calculation.
    Sets must be represented explicitly by the caller. Static v1 labels alone
    are insufficient: every component requires its SHA256 implementation revision.
    """
    if (not isinstance(component_revisions, Mapping)
            or set(component_revisions) != set(PIPELINE_COMPONENTS)
            or any(not _is_digest(value) for value in component_revisions.values())):
        raise MatchingInputError("PIPELINE_COMPONENTS_INVALID")
    if not isinstance(configuration, Mapping) or not configuration:
        raise MatchingInputError("PIPELINE_CONFIGURATION_REQUIRED")
    return {
        "Version": PIPELINE_CONTRACT_VERSION,
        "FeatureContractVersion": FEATURE_CONTRACT_VERSION,
        "ComponentRevisions": {key: component_revisions[key]
                               for key in PIPELINE_COMPONENTS},
        "ConfigurationSHA256": _digest("pipeline-configuration-v1", configuration),
    }


def _validate_pipeline(value):
    keys = {"Version", "FeatureContractVersion", "ComponentRevisions",
            "ConfigurationSHA256"}
    if not isinstance(value, Mapping) or set(value) != keys:
        raise MatchingInputError("PIPELINE_CONTRACT_INVALID")
    if (type(value["Version"]) is not int
            or value["Version"] != PIPELINE_CONTRACT_VERSION
            or type(value["FeatureContractVersion"]) is not int
            or value["FeatureContractVersion"] != FEATURE_CONTRACT_VERSION):
        raise MatchingInputError("PIPELINE_VERSION_UNSUPPORTED")
    revisions = value["ComponentRevisions"]
    if (not isinstance(revisions, Mapping)
            or set(revisions) != set(PIPELINE_COMPONENTS)
            or any(not _is_digest(item) for item in revisions.values())
            or not _is_digest(value["ConfigurationSHA256"])):
        raise MatchingInputError("PIPELINE_CONTRACT_INVALID")
    return {
        "Version": value["Version"],
        "FeatureContractVersion": value["FeatureContractVersion"],
        "ComponentRevisions": {key: revisions[key] for key in PIPELINE_COMPONENTS},
        "ConfigurationSHA256": value["ConfigurationSHA256"],
    }


def build_matching_input_metadata(*, job, cv_content, cv_source_kind,
                                  cv_features, jd_features, parser_context,
                                  pipeline_contract):
    """Return hash-only metadata, suitable for a future reserved GiaiThich key.

    This does not add metadata to existing JSON or write a Matching. Feature
    arguments must be the snapshots actually supplied to the unchanged engine.
    """
    pipeline = _validate_pipeline(pipeline_contract)
    return {
        "Version": METADATA_VERSION,
        "Pipeline": pipeline,
        "JD": {
            "SourceSHA256": fingerprint_jd_source(job),
            "FeaturesSHA256": fingerprint_jd_features(jd_features),
        },
        "CV": {
            "SourceKind": cv_source_kind,
            "SourceSHA256": fingerprint_cv_source(
                cv_content, source_kind=cv_source_kind, parser_context=parser_context),
            "FeaturesSHA256": fingerprint_cv_features(cv_features),
        },
    }


def _validate_metadata(value):
    if (not isinstance(value, Mapping)
            or set(value) != {"Version", "Pipeline", "JD", "CV"}):
        raise MatchingInputError("METADATA_INVALID")
    if type(value["Version"]) is not int or value["Version"] != METADATA_VERSION:
        raise MatchingInputError("METADATA_VERSION_UNSUPPORTED")
    pipeline = _validate_pipeline(value["Pipeline"])
    for name, keys in (("JD", {"SourceSHA256", "FeaturesSHA256"}),
                       ("CV", {"SourceKind", "SourceSHA256", "FeaturesSHA256"})):
        section = value[name]
        if (not isinstance(section, Mapping) or set(section) != keys
                or not _is_digest(section["SourceSHA256"])
                or not _is_digest(section["FeaturesSHA256"])):
            raise MatchingInputError("METADATA_INVALID")
    if value["CV"]["SourceKind"] not in ("PDF", "STORED_TEXT", "SAVED_SUMMARY"):
        raise MatchingInputError("METADATA_INVALID")
    return {"Version": value["Version"], "Pipeline": pipeline,
            "JD": dict(value["JD"]), "CV": dict(value["CV"])}


def _json_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise MatchingInputError("EXPLANATION_INVALID")
        result[key] = value
    return result


def _json_constant(_value):
    raise MatchingInputError("EXPLANATION_INVALID")


def _json_float(value):
    number = float(value)
    if not math.isfinite(number):
        raise MatchingInputError("EXPLANATION_INVALID")
    return number


def compare_matching_inputs(stored_explanation, current_metadata):
    """Classify input evidence, without lookup, recalculation or authorization.

    UNKNOWN is not a decision to invalidate or trust a historical Matching.
    Source/context changes with equal verified features can still be FRESH;
    those source flags tell a future caller not to reuse unverified analyses.
    """
    try:
        current = _validate_metadata(current_metadata)
    except MatchingInputError:
        return FreshnessResult("UNKNOWN", "CURRENT_METADATA_INVALID")
    try:
        explanation = stored_explanation
        if type(explanation) is str:
            explanation = json.loads(explanation, object_pairs_hook=_json_pairs,
                                     parse_constant=_json_constant,
                                     parse_float=_json_float)
        if not isinstance(explanation, Mapping):
            return FreshnessResult("UNKNOWN", "EXPLANATION_INVALID")
        # Also reject malformed/nonfinite values in already-decoded objects.
        # Validation only: never retain, log or hash the old explanation here.
        _typed(explanation)
        if METADATA_KEY not in explanation:
            return FreshnessResult("UNKNOWN", "METADATA_MISSING")
        stored = _validate_metadata(explanation[METADATA_KEY])
    except MatchingInputError as error:
        return FreshnessResult("UNKNOWN", str(error))
    except (TypeError, ValueError, RecursionError):
        return FreshnessResult("UNKNOWN", "EXPLANATION_INVALID")

    if stored["Pipeline"] != current["Pipeline"]:
        return FreshnessResult("UNKNOWN", "PIPELINE_INCOMPATIBLE")
    jd_changed = stored["JD"]["SourceSHA256"] != current["JD"]["SourceSHA256"]
    cv_changed = (stored["CV"]["SourceKind"] != current["CV"]["SourceKind"]
                  or stored["CV"]["SourceSHA256"] != current["CV"]["SourceSHA256"])
    features_changed = any(stored[key]["FeaturesSHA256"] != current[key]["FeaturesSHA256"]
                           for key in ("JD", "CV"))
    if features_changed:
        return FreshnessResult("STALE", "SCORING_INPUTS_CHANGED", jd_changed, cv_changed)
    reason = "SCORING_INPUTS_UNCHANGED" if jd_changed or cv_changed else "INPUTS_UNCHANGED"
    return FreshnessResult("FRESH", reason, jd_changed, cv_changed)


def public_matching_explanation(value):
    """Remove reserved metadata from a response without modifying saved JSON.

    Preserve the existing string/object/NULL contract. Legacy strings without
    metadata are returned byte for byte. Malformed strings that could contain
    reserved metadata fail closed rather than echoing internal data.
    """
    def remove_internal(item):
        if isinstance(item, dict):
            changed = METADATA_KEY in item
            public = {}
            for key, child in item.items():
                if key == METADATA_KEY:
                    continue
                cleaned, child_changed = remove_internal(child)
                public[key] = cleaned
                changed = changed or child_changed
            return public, changed
        if isinstance(item, list):
            changed = False
            public = []
            for child in item:
                cleaned, child_changed = remove_internal(child)
                public.append(cleaned)
                changed = changed or child_changed
            return public, changed
        return item, False

    try:
        decoded = json.loads(value) if type(value) is str else value
        public, changed = remove_internal(decoded)
        if not changed:
            return dict(value) if isinstance(value, dict) else value
        if type(value) is str:
            return json.dumps(public, ensure_ascii=False, allow_nan=False)
        return public
    except (TypeError, ValueError, RecursionError):
        if type(value) is str:
            unescaped = re.sub(r"\\u([0-9a-fA-F]{4})",
                               lambda match: chr(int(match.group(1), 16)), value)
            return None if METADATA_KEY in unescaped else value
        return None
