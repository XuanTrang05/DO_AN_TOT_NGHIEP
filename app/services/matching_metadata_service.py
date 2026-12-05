"""Best-effort provenance for new Matching writes, never a cache policy.

Only approved source-code files and the CV already being parsed are read. No
connector, parser or AI module is imported here. Missing evidence returns None;
writers keep their original scoring/transaction behavior and omit metadata.
Opaque captures deliberately hide paths, source text and fingerprints in repr.
"""

from collections.abc import Mapping
import ast
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from datetime import date
from importlib.metadata import version
import inspect
import json
import marshal
from pathlib import Path
import re
import sys
from types import CodeType
import unicodedata

from app.services.matching_input_service import (
    FEATURE_CONTRACT_VERSION, METADATA_KEY, METADATA_VERSION,
    build_pipeline_contract, compare_matching_inputs, fingerprint_component,
    fingerprint_cv_features, fingerprint_cv_source, fingerprint_jd_features,
    fingerprint_jd_source,
)


_ROOT = Path(__file__).resolve().parents[2]
_MODULES = {
    "cv_parser": ("ai.cv_ai_parser", "cv_ai_parser.py", "phan_tich_cv"),
    "jd_parser": ("ai.jd_parser", "jd_parser.py", "phan_tich_jd"),
    "scorer": ("ai.matching_engine", "matching_engine.py", "tinh_matching"),
    "pdf_extractor": ("ai.pdf_parser", "pdf_parser.py", "trich_xuat_text_tu_pdf"),
}
_WRITERS = ("app.services.matching_service", "app.routes.goi_y_viec_lam")
_BATCH_CONTRACT_JSON = ContextVar("matching_pipeline_batch_contract", default=None)


class MatchingPipelineChanged(ValueError):
    """A read batch's implementation evidence changed before publication."""


class MatchingPipelineUnavailable(ValueError):
    """A read batch could not establish its initial implementation evidence."""


@dataclass(frozen=True, repr=False)
class _PipelineCapture:
    contract: dict = field(repr=False)


@dataclass(frozen=True, repr=False)
class _CVCapture:
    source: object = field(repr=False)
    source_kind: str = field(repr=False)
    analysis_day: str = field(repr=False)
    source_hash: str = field(repr=False)
    feature_hash: str | None = field(default=None, repr=False)
    verified: bool = field(default=False, repr=False)


def _configuration_value(value):
    """Snapshot runtime constants, preserving order and distinguishing sets."""
    if value is None or type(value) in (bool, int, float, str):
        return value
    if isinstance(value, Mapping):
        if any(type(key) is not str for key in value):
            raise ValueError("UNVERIFIABLE_CONFIGURATION")
        return {key: _configuration_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_configuration_value(item) for item in value]
    if isinstance(value, tuple):
        return {"Tuple": [_configuration_value(item) for item in value]}
    if isinstance(value, (set, frozenset)):
        items = [_configuration_value(item) for item in value]
        return {"Set": sorted(items, key=lambda item: json.dumps(
            item, ensure_ascii=False, sort_keys=True, allow_nan=False))}
    if isinstance(value, re.Pattern):
        return {"Regex": value.pattern, "Flags": value.flags}
    raise ValueError("UNVERIFIABLE_CONFIGURATION")


def _module_artifacts(module, expected_path, entry):
    if Path(module.__file__).resolve() != expected_path.resolve():
        raise ValueError("UNVERIFIABLE_IMPLEMENTATION")
    function = getattr(module, entry)
    if not inspect.isfunction(function) or function.__module__ != module.__name__:
        raise ValueError("UNVERIFIABLE_IMPLEMENTATION")
    # Include the code actually loaded, not just a possibly changed file on disk.
    # Marshal 3+ encodes object sharing/refcounts; an ordinary parser call can
    # change those bytes without changing code/defaults. Protocol 2 preserves
    # the implementation evidence without those runtime reference flags.
    functions = {
        name: marshal.dumps((value.__code__, value.__defaults__, value.__kwdefaults__), 2)
        for name, value in sorted(vars(module).items())
        if inspect.isfunction(value) and value.__module__ == module.__name__
    }
    if not functions:
        raise ValueError("UNVERIFIABLE_IMPLEMENTATION")
    return {"source.py": expected_path.read_bytes(), **functions}


def _writer_source_artifacts(name, writer):
    """Describe the same approved writer code with or without a Flask import.

    Compile only: executing source to obtain these objects would import Flask,
    authentication/configuration and optional application side effects. Loaded
    writer helpers must match their source, so omission of the optional route
    does not weaken protection against runtime helper/default replacement.
    """
    path = _ROOT / (name.replace(".", "/") + ".py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    compiled = compile(tree, str(path), "exec", dont_inherit=True)
    code_objects = {value.co_name: value for value in compiled.co_consts
                    if isinstance(value, CodeType)}
    expected = {}
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        defaults = (tuple(ast.literal_eval(value) for value in node.args.defaults)
                    if node.args.defaults else None)
        keyword_defaults = {
            arg.arg: ast.literal_eval(value)
            for arg, value in zip(node.args.kwonlyargs, node.args.kw_defaults)
            if value is not None
        } or None
        expected[node.name] = marshal.dumps(
            (code_objects[node.name], defaults, keyword_defaults), 2)
    if writer is not None:
        actual = {}
        for function_name, function in vars(writer).items():
            if not inspect.isfunction(function) or function.__module__ != name:
                continue
            original = inspect.unwrap(function)
            actual[function_name] = marshal.dumps(
                (original.__code__, original.__defaults__, original.__kwdefaults__), 2)
        if actual != expected:
            raise ValueError("UNVERIFIABLE_WRITER_IMPLEMENTATION")
    return {name + "." + key: value for key, value in expected.items()}


def _current_pipeline_contract():
    modules = {}
    revisions = {}
    configuration = {}
    for component, (module_name, filename, entry) in _MODULES.items():
        module = sys.modules[module_name]
        artifacts = _module_artifacts(module, _ROOT / "ai" / filename, entry)
        modules[component] = module
        revisions[component] = fingerprint_component(
            artifacts, version="runtime-v2-stable-marshal2")
        configuration[component] = {
            name: _configuration_value(value)
            for name, value in sorted(vars(module).items())
            if name.isupper()
        }

    cv_module = modules["cv_parser"]
    for component in ("jd_parser", "scorer"):
        if modules[component].text_tim_kiem is not cv_module.text_tim_kiem:
            raise ValueError("UNVERIFIABLE_NORMALIZER")
    # Imported aliases in the writers must still be the functions we identified.
    writer_artifacts = {}
    for name in _WRITERS:
        writer = sys.modules.get(name)
        if writer is not None:
            for component, (_, _, entry) in _MODULES.items():
                if getattr(writer, entry, None) is not getattr(modules[component], entry):
                    raise ValueError("UNVERIFIABLE_WRITER_BINDING")
            if getattr(writer, "TRONG_SO", None) is not modules["scorer"].TRONG_SO:
                raise ValueError("UNVERIFIABLE_WRITER_BINDING")
        writer_artifacts.update(_writer_source_artifacts(name, writer))
    # Saved-summary projection is now part of the effective Matching input.
    # Verify helpers actually loaded against the disk implementation, using the
    # same compile-only path even when this module has not been imported yet.
    summary_name = "app.services.cv_summary_service"
    writer_artifacts.update(_writer_source_artifacts(summary_name, sys.modules.get(summary_name)))
    # Online form projection supplies saved-summary inputs too. Provenance only:
    # the feature contract, scorer and scoring weights are unchanged.
    builder_name = "app.services.cv_builder_features_service"
    writer_artifacts.update(_writer_source_artifacts(builder_name, sys.modules.get(builder_name)))
    requirements_name = "app.services.jd_requirement_source_service"
    writer_artifacts.update(_writer_source_artifacts(requirements_name, sys.modules.get(requirements_name)))
    policy_name = "ai.matching_policy"
    policy_module = sys.modules.get(policy_name)
    if (policy_module is None
            or getattr(modules["scorer"], "current_scoring_policy", None)
                is not getattr(policy_module, "current_scoring_policy", None)
            or modules["scorer"].TRONG_SO is not getattr(policy_module, "TRONG_SO5", None)):
        raise ValueError("UNVERIFIABLE_SCORING_POLICY_BINDING")
    writer_artifacts.update(_writer_source_artifacts(policy_name, policy_module))
    # Function/source checks alone cannot observe changed module globals or an
    # imported helper/weight alias replaced without changing its source file.
    configuration["scoring_policy"] = {
        name: _configuration_value(value)
        for name, value in sorted(vars(policy_module).items())
        if name.isupper()
    }

    revisions["normalization"] = fingerprint_component({
        "normalizer": marshal.dumps(cv_module.text_tim_kiem.__code__, 2),
        "fingerprints.py": (_ROOT / "app/services/matching_input_service.py").read_bytes(),
    }, version=f"feature-contract-{FEATURE_CONTRACT_VERSION}-stable-marshal2")
    configuration["runtime"] = {
        "python": sys.version, "unicode": unicodedata.unidata_version,
        "pdfplumber": version("pdfplumber"), "pdfminer.six": version("pdfminer.six"),
    }
    configuration["source_assembly"] = fingerprint_component({
        "matching_service.py": (_ROOT / "app/services/matching_service.py").read_bytes(),
        "cv_summary_service.py": (_ROOT / "app/services/cv_summary_service.py").read_bytes(),
        "cv_builder_features_service.py": (_ROOT / "app/services/cv_builder_features_service.py").read_bytes(),
        "goi_y_viec_lam.py": (_ROOT / "app/routes/goi_y_viec_lam.py").read_bytes(),
        "jd_requirement_source_service.py": (_ROOT / "app/services/jd_requirement_source_service.py").read_bytes(),
        "matching_policy.py": (_ROOT / "ai/matching_policy.py").read_bytes(),
        **writer_artifacts,
    }, version="source-assembly-v5-five-criteria-policy-stable-marshal2")
    return build_pipeline_contract(component_revisions=revisions,
                                   configuration=configuration)


def capture_pipeline_contract():
    try:
        batch = _BATCH_CONTRACT_JSON.get()
        contract = json.loads(batch) if batch is not None else _current_pipeline_contract()
        return _PipelineCapture(contract)
    except Exception:
        # Never log exception details: filesystem/package errors may expose paths.
        return None


def _pipeline_unchanged(context):
    current = capture_pipeline_contract()
    return (isinstance(context, _PipelineCapture)
            and current is not None and current.contract == context.contract)


@contextmanager
def matching_pipeline_batch():
    """Opt-in read-only batch with complete entry/exit implementation checks.

    Evidence is private to the current context and never persisted or reused by
    another request. Intermediate results are tentative until this context exits
    successfully: callers must not publish a response or perform writes inside
    it. Existing writers keep their original per-operation checks by default.
    """
    if _BATCH_CONTRACT_JSON.get() is not None:
        raise MatchingPipelineUnavailable("MATCHING_PIPELINE_BATCH_NESTED")
    try:
        contract = _current_pipeline_contract()
        if not isinstance(contract, dict) or not contract:
            raise ValueError("MATCHING_PIPELINE_UNAVAILABLE")
        serialized = json.dumps(contract, ensure_ascii=False, allow_nan=False)
    except Exception:
        raise MatchingPipelineUnavailable("MATCHING_PIPELINE_UNAVAILABLE") from None
    token = _BATCH_CONTRACT_JSON.set(serialized)
    try:
        yield
        try:
            unchanged = _current_pipeline_contract() == contract
        except Exception:
            unchanged = False
        if not unchanged:
            raise MatchingPipelineChanged("MATCHING_PIPELINE_CHANGED")
    finally:
        _BATCH_CONTRACT_JSON.reset(token)


def _parser_day():
    # Observe the actual parser's local clock, not UTC/business date or a saved
    # historical timestamp. No parser parameter/global is patched or overridden.
    parser_date = sys.modules["ai.cv_ai_parser"].date.today()
    if not isinstance(parser_date, date):
        raise ValueError("UNVERIFIABLE_ANALYSIS_DAY")
    return parser_date.isoformat()


def _cv_source_hash(source, source_kind, analysis_day):
    content = Path(source).read_bytes() if source_kind == "PDF" else source
    return fingerprint_cv_source(content, source_kind=source_kind,
                                 parser_context={"as_of_date": analysis_day})


def capture_cv_context(source, *, source_kind):
    try:
        analysis_day = _parser_day()
        source_hash = _cv_source_hash(source, source_kind, analysis_day)
        return _CVCapture(source, source_kind, analysis_day, source_hash)
    except Exception:
        return None


def complete_cv_context(context, cv_features):
    """Seal evidence immediately after fresh CV parsing, never from history.

    A parse crossing midnight or observing changed PDF bytes has no trustworthy
    context. A sealed capture can be used later in the same batch, even on the
    next day: its date describes that completed parse, not a new/current parse.
    """
    try:
        if (not isinstance(context, _CVCapture) or context.verified
                or context.analysis_day != _parser_day()
                or context.source_hash != _cv_source_hash(
                    context.source, context.source_kind, context.analysis_day)):
            return None
        return replace(context, source=None, verified=True,
                       feature_hash=fingerprint_cv_features(cv_features))
    except Exception:
        return None


def build_current_matching_metadata(*, job, cv_features, jd_features,
                                    cv_context, pipeline_context):
    try:
        if (not isinstance(cv_context, _CVCapture) or not cv_context.verified
                or not _pipeline_unchanged(pipeline_context)):
            return None
        cv_hash = fingerprint_cv_features(cv_features)
        if cv_hash != cv_context.feature_hash:
            return None
        return {
            "Version": METADATA_VERSION,
            "Pipeline": pipeline_context.contract,
            "JD": {"SourceSHA256": fingerprint_jd_source(job),
                   "FeaturesSHA256": fingerprint_jd_features(jd_features)},
            "CV": {"SourceKind": cv_context.source_kind,
                   "SourceSHA256": cv_context.source_hash,
                   "FeaturesSHA256": cv_hash},
        }
    except Exception:
        return None


def finalize_matching_metadata(metadata, *, cv_features, jd_features,
                               pipeline_context):
    try:
        if metadata is None or not _pipeline_unchanged(pipeline_context):
            return None
        # The scorer must have seen exactly the feature inputs fingerprinted
        # before it ran. Do not fabricate provenance if a component mutated them.
        if (metadata["CV"]["FeaturesSHA256"] != fingerprint_cv_features(cv_features)
                or metadata["JD"]["FeaturesSHA256"] != fingerprint_jd_features(jd_features)
                or compare_matching_inputs({METADATA_KEY: metadata}, metadata).status != "FRESH"):
            return None
        return metadata
    except Exception:
        return None
