"""Source-bound saved CV summaries. No connections, parser or startup side effects.

Parser rows remain immutable. User edits are append-only PhanTichCV rows with
an explicit envelope; Matching snapshots never become editable parser results.
The caller owns authorization, transaction/locks, commit and resource cleanup.
"""

import copy
import hashlib
import json
import math
import re
from pathlib import Path
from app.storage import cv_root, resolve_files_path

from app.services.cv_analysis_source_service import (
    _content_proof, CVSourceChanged, CVSourceUnavailable,
)


ROOT_DIR = Path(__file__).resolve().parents[2]
MODEL_NAME = "cv-user-summary"
MODEL_VERSION = "v1"
META_KEY = "_CVSummary"
SUMMARY_FIELDS = (
    "HoTen", "NganhPhuHopNhat", "KinhNghiemNam", "HocVanChiTiet",
    "KyNang", "ChungChi", "NgoaiNgu",
)
EDUCATION_FIELDS = (
    "Truong", "TrinhDo", "ChuyenNganh", "GPA", "ThangDiem", "ThoiGian",
    "TrangThaiTotNghiep", "XepLoai",
)


class CVSummaryError(ValueError):
    """Constant public codes only; do not expose SQL, paths or private JSON."""

    def __init__(self, code):
        self.code = code
        super().__init__(code)


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)


def _digest(value):
    return hashlib.sha256(_json(value).encode("utf-8")).hexdigest()


def _text(value, maximum=500):
    if value is None or value == "":
        return None
    if (type(value) is not str or len(value) > maximum
            or any(ord(char) < 32 and char not in "\n\t" for char in value)):
        raise CVSummaryError("CV_SUMMARY_INVALID")
    return value.strip() or None


def _number_or_text(value):
    if value is None or value == "":
        return None
    if type(value) in (int, float):
        if not math.isfinite(value) or not 0 <= value <= 100:
            raise CVSummaryError("CV_SUMMARY_INVALID")
        return value
    return _text(value, 100)


def _string_list(value):
    if type(value) is not list or len(value) > 250:
        raise CVSummaryError("CV_SUMMARY_INVALID")
    result, seen = [], set()
    for item in value:
        text = _text(item)
        if not text:
            raise CVSummaryError("CV_SUMMARY_INVALID")
        # Dedupe spelling/case only. Qualification and C/C++/C# stay distinct;
        # the unchanged scorer owns its existing skill-equivalence policy.
        key = text.casefold()
        if key not in seen:
            result.append(text)
            seen.add(key)
    return result


def validate_summary(value):
    """Validate the whole editable projection, never accept internal metadata."""
    if type(value) is not dict or set(value) != set(SUMMARY_FIELDS):
        raise CVSummaryError("CV_SUMMARY_INVALID")
    result = {key: _text(value[key]) for key in ("HoTen", "NganhPhuHopNhat")}
    years = value["KinhNghiemNam"]
    if years is not None and (type(years) not in (int, float)
                              or not math.isfinite(years) or not 0 <= years <= 100):
        raise CVSummaryError("CV_SUMMARY_INVALID")
    result["KinhNghiemNam"] = years
    education = value["HocVanChiTiet"]
    if type(education) is not list or len(education) > 30:
        raise CVSummaryError("CV_SUMMARY_INVALID")
    result["HocVanChiTiet"] = []
    for record in education:
        if type(record) is not dict or set(record) - set(EDUCATION_FIELDS):
            raise CVSummaryError("CV_SUMMARY_INVALID")
        entry = {key: (_number_or_text(record.get(key)) if key in {"GPA", "ThangDiem"}
                       else _text(record.get(key))) for key in EDUCATION_FIELDS}
        if entry["TrangThaiTotNghiep"] not in (
                None, "DA_TOT_NGHIEP", "DANG_HOC", "CHUA_TOT_NGHIEP"):
            raise CVSummaryError("CV_SUMMARY_INVALID")
        result["HocVanChiTiet"].append(entry)
    result["KyNang"] = _string_list(value["KyNang"])
    result["ChungChi"] = _string_list(value["ChungChi"])
    languages = value["NgoaiNgu"]
    if type(languages) is not list or len(languages) > 30:
        raise CVSummaryError("CV_SUMMARY_INVALID")
    result["NgoaiNgu"] = []
    for language in languages:
        if type(language) is not dict or set(language) - {"Ten", "TrinhDo"}:
            raise CVSummaryError("CV_SUMMARY_INVALID")
        entry = {key: _text(language.get(key)) for key in ("Ten", "TrinhDo")}
        if not entry["Ten"]:
            raise CVSummaryError("CV_SUMMARY_INVALID")
        result["NgoaiNgu"].append(entry)
    if len(_json(result).encode("utf-8")) > 100_000:
        raise CVSummaryError("CV_SUMMARY_INVALID")
    return result


def normalize_summary(parsed):
    """Project stored data without rerunning NLP or inferring missing values."""
    industry = parsed.get("NganhPhuHopNhat")
    if isinstance(industry, dict):
        industry = industry.get("Nganh")
    education = parsed.get("HocVanChiTiet")
    if not isinstance(education, list):
        legacy = parsed.get("HocVan")
        education = [legacy] if isinstance(legacy, dict) else (
            [{"TrinhDo": legacy}] if isinstance(legacy, str) and legacy else [])
    years = parsed.get("KinhNghiemNam")
    evidence = parsed.get("KinhNghiemDanhGia") or {}
    if evidence.get("DurationEvidenceStatus") in {"NOT_FOUND", "INSUFFICIENT_DATES"}:
        years = None
    elif (years == 0 and not evidence.get("DurationEvidenceStatus")
          and not evidence.get("SourcePeriods")):
        # A legacy parser's default zero is not an affirmative zero-duration
        # claim. A real year-only zero retains its explicit dated evidence.
        years = None
    # Do not rewrite a qualitative GPA, null or a legitimate zero.
    return validate_summary({
        "HoTen": parsed.get("HoTen"), "NganhPhuHopNhat": industry,
        "KinhNghiemNam": years,
        "HocVanChiTiet": [{key: item.get(key) for key in EDUCATION_FIELDS}
                          if isinstance(item, dict) else {"TrinhDo": item}
                          for item in education if isinstance(item, (dict, str))],
        "KyNang": parsed.get("KyNang") or [], "ChungChi": parsed.get("ChungChi") or [],
        "NgoaiNgu": [{"Ten": item.get("Ten"), "TrinhDo": item.get("TrinhDo")}
                     if isinstance(item, dict) else {"Ten": item, "TrinhDo": None}
                     for item in (parsed.get("NgoaiNgu") or []) if isinstance(item, (dict, str))],
    })


def apply_summary(parsed, summary):
    """Effective features; originals/raw evidence remain in immutable parser row.

    Rebuild all exposed derived display fields so old parser projections cannot
    silently override a correction. No new evidence or proficiency is inferred.
    """
    summary = validate_summary(summary)
    result = copy.deepcopy(parsed)
    result.update(copy.deepcopy(summary))
    result["HocVan"] = copy.deepcopy(summary["HocVanChiTiet"][0]) if summary["HocVanChiTiet"] else None
    result["KyNangChuanHoa"] = list(summary["KyNang"])
    result["KyNangHienThi"] = list(summary["KyNang"])
    result["KyNangTheoNganh"] = {}
    result["ChungChiChuan"] = list(summary["ChungChi"])
    result["ChungChiHienThi"] = list(summary["ChungChi"])
    result["NganhNghe"] = []
    result["IndustryNeedsConfirmation"] = not bool(summary["NganhPhuHopNhat"])
    result["IndustryEvidenceStatus"] = "USER_EDITED" if summary["NganhPhuHopNhat"] else "INSUFFICIENT"
    # Original temporal evidence remains in the original parser row, separate
    # from the user's estimate. Never claim the edit is a measured duration.
    result["KinhNghiemDanhGia"] = {
        "DurationEvidenceStatus": ("USER_EDITED" if summary["KinhNghiemNam"] is not None else "NOT_FOUND"),
        "Method": "USER_EDITED", "Warnings": [],
        "OriginalEvidence": copy.deepcopy(parsed.get("KinhNghiemDanhGia")),
    }
    # Old education warnings describe the parser's old projection, not the
    # corrected values. Keep that evidence in the immutable parser row and
    # recompute the small numeric consistency check on the explicit edit.
    result["FieldValidationWarnings"] = [copy.deepcopy(item) for item in
        (parsed.get("FieldValidationWarnings") or []) if isinstance(item, dict)
        and not str(item.get("Field", "")).startswith("HocVan")]
    for education in summary["HocVanChiTiet"]:
        gpa_value, scale_value = education.get("GPA"), education.get("ThangDiem")
        value = ("" if gpa_value is None else str(gpa_value)).replace(",", ".")
        scale = ("" if scale_value is None else str(scale_value)).replace(",", ".")
        if "/" in value and not scale:
            value, scale = value.split("/", 1)
        numeric = r"[+-]?[0-9]+(?:\.[0-9]+)?"
        if (re.fullmatch(numeric, value.strip())
                and re.fullmatch(numeric, scale.strip())
                and (float(value) < 0 or float(scale) <= 0 or float(value) > float(scale))):
            result["FieldValidationWarnings"].append({
                "Field": "HocVan.GPA", "Code": "GPA_INVALID",
                "Message": "GPA nằm ngoài thang điểm đã khai; hãy kiểm tra lại thông tin đã sửa.",
            })
    result["UserSummaryEdited"] = True
    return result


def _source(cv):
    root = cv_root(project_root=ROOT_DIR)
    candidates = []
    if cv[3]:
        candidates.append(root / str(cv[3]))
    if cv[2]:
        try:
            candidates.append(resolve_files_path(str(cv[2]), project_root=ROOT_DIR))
        except ValueError:
            pass
    for candidate in candidates:
        path = candidate.resolve()
        allowed_roots = (root, (ROOT_DIR / "files" / "cv").resolve())
        if not any(path.is_relative_to(folder) for folder in allowed_roots) or path.suffix.lower() != ".pdf":
            continue
        if path.is_file():
            try:
                digest, size = _content_proof(path)
            except (OSError, CVSourceChanged, CVSourceUnavailable):
                raise CVSummaryError("CV_SOURCE_UNAVAILABLE") from None
            return str(path), {"CVID": int(cv[0]), "Kind": "PDF", "SHA256": digest,
                               "SizeBytes": size, "Verified": True}
    raise CVSummaryError("CV_SOURCE_UNAVAILABLE")


def _matches(proof, source):
    return (type(proof) is dict and proof.get("Verified") is True
            and all(proof.get(key) == source[key] for key in source))


def read_summary_state(cursor, cv_id, *, lock=False, cv_row=None):
    """SELECT + hash only. No extraction, parser, matching, commit or DML."""
    if cv_row is None:
        cursor.execute("""SELECT CVID, UngVienID, DuongDanFile, TenFile, TrangThai
                          FROM CV WHERE CVID = ?""", (cv_id,))
        cv_row = cursor.fetchone()
    if not cv_row or cv_row[4] != "HOAT_DONG":
        raise CVSummaryError("CV_SUMMARY_NOT_FOUND")
    file_path, source = _source(cv_row)
    hint = " WITH (HOLDLOCK)" if lock else ""
    cursor.execute("""SELECT PhanTichCVID, ModelName, KetQuaJSON
                      FROM PhanTichCV""" + hint + """
                      WHERE CVID = ? AND TrangThai = N'HOAN_THANH'
                      ORDER BY PhanTichCVID DESC""", (cv_id,))
    rows = cursor.fetchall()
    parser, edited, online = None, None, None
    for row in rows:
        # Matching snapshots are history, never another summary revision.
        if row[1] not in {MODEL_NAME, "cv-rule-parser", "cv-online-form"}:
            continue
        try:
            data = json.loads(row[2])
        except (TypeError, ValueError):
            raise CVSummaryError("CV_SUMMARY_INVALID_STORED") from None
        if type(data) is not dict:
            raise CVSummaryError("CV_SUMMARY_INVALID_STORED")
        if not _matches(data.get("CVSource"), source):
            continue
        if row[1] == MODEL_NAME and edited is None:
            meta = data.get(META_KEY)
            if (not isinstance(meta, dict) or meta.get("Version") != 1
                    or meta.get("Kind") != "USER_EDIT"):
                raise CVSummaryError("CV_SUMMARY_INVALID_STORED")
            edited = (int(row[0]), validate_summary(meta.get("TomTat")))
        elif row[1] == "cv-rule-parser" and parser is None:
            parser = (int(row[0]), data)
        elif row[1] == "cv-online-form" and online is None:
            from app.services.cv_builder_service import verify_form_record
            try:
                verify_form_record(data)
                normalize_summary(data)
            except ValueError:
                raise CVSummaryError("CV_SUMMARY_INVALID_STORED") from None
            online = (int(row[0]), data)
    if parser is None and online is None:
        raise CVSummaryError("CV_SUMMARY_STALE" if rows else "CV_SUMMARY_NOT_ANALYZED")
    # Explicit structured input is authoritative for a generated PDF. A later
    # Parser run is retained separately and does not replace that input/edit.
    base = online or parser
    base_features = copy.deepcopy(base[1])
    # The full private form/photo envelope belongs only to its immutable source
    # record, not every Matching snapshot or subsequent correction.
    base_features.pop("_CVOnline", None)
    features = apply_summary(base_features, edited[1]) if edited else copy.deepcopy(base_features)
    projection = edited[1] if edited else normalize_summary(features)
    revision_fields = {"CVID": cv_id, "Parser": parser[0] if parser else None,
                       "Edit": edited[0] if edited else None, "Source": source, "Summary": projection}
    if online:
        revision_fields["OnlineForm"] = online[0]
    revision = _digest(revision_fields)
    source_token = _digest(source)
    payload = _json({"CVID": cv_id, "Revision": revision, "Source": source})
    return {"features": features, "parser_features": base_features, "summary": projection, "revision": revision,
            "source_token": source_token, "source_payload": payload, "source": source,
            "file_path": file_path, "row_id": edited[0] if edited else base[0],
            "parser_id": parser[0] if parser else None, "edited": edited is not None, "cv_id": cv_id,
            "source_kind": "ONLINE_FORM" if online else "PARSER",
            "form_record": online[1] if online else None, "form_id": online[0] if online else None}


def load_current_saved_summary(cursor, cv_id, *, lock=False):
    return read_summary_state(cursor, cv_id, lock=lock)


def verify_saved_summary(cursor, cv_id, summary, *, lock=False):
    current = read_summary_state(cursor, cv_id, lock=lock)
    if current["revision"] != summary["revision"] or current["source_token"] != summary["source_token"]:
        raise CVSummaryError("CV_SUMMARY_CONFLICT")
    return current


def public_summary(state):
    features = copy.deepcopy(state["features"])
    features.pop(META_KEY, None)
    features.pop("_CVOnline", None)
    return {"CVID": state["cv_id"], "PhanTichCVID": state["row_id"],
            "ParserPhanTichCVID": state["parser_id"], "Revision": state["revision"],
            "SourceToken": state["source_token"], "Status": "FRESH",
            "DaChinhSua": state["edited"], "SourceKind": state.get("source_kind", "PARSER"), "KetQua": features,
            "TomTat": state["summary"]}


def append_summary(cursor, state, summary):
    """Append one correction under the caller's owner/CV/revision locks."""
    summary = validate_summary(summary)
    if summary == state["summary"]:
        return state
    effective = apply_summary(state["parser_features"], summary)
    effective[META_KEY] = {
        "Version": 1, "Kind": "USER_EDIT", "TomTat": summary,
        "ParserPhanTichCVID": state["parser_id"], "PreviousRevision": state["revision"],
    }
    if state.get("form_id"):
        effective[META_KEY]["OnlineFormPhanTichCVID"] = state["form_id"]
    cursor.execute("""INSERT INTO PhanTichCV
        (CVID, ModelName, ModelVersion, TrangThai, TongSoKyNang,
         SoNamKinhNghiem, NoiDungChuanHoa, EmbeddingVector, KetQuaJSON, ThoiGianPhanTich)
        OUTPUT INSERTED.PhanTichCVID
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, SYSDATETIME())""",
        (state["cv_id"], MODEL_NAME, MODEL_VERSION, "HOAN_THANH", len(summary["KyNang"]),
         summary["KinhNghiemNam"], None, None, _json(effective)))
    row = cursor.fetchone()
    if not row:
        raise CVSummaryError("CV_SUMMARY_SAVE_FAILED")
    # Build the response before commit, without a second post-commit query.
    new = dict(state, features=effective, summary=summary, row_id=int(row[0]), edited=True)
    revision_fields = {"CVID": state["cv_id"], "Parser": state["parser_id"],
                       "Edit": int(row[0]), "Source": state["source"], "Summary": summary}
    if state.get("form_id"):
        revision_fields["OnlineForm"] = state["form_id"]
    new["revision"] = _digest(revision_fields)
    new["source_payload"] = _json({"CVID": state["cv_id"], "Revision": new["revision"],
                                   "Source": state["source"]})
    return new


def verify_summary_source(state):
    """Recheck the exact original bytes immediately before COMMIT/publication."""
    try:
        digest, size = _content_proof(state["file_path"])
    except (OSError, CVSourceChanged, CVSourceUnavailable):
        raise CVSummaryError("CV_SOURCE_UNAVAILABLE") from None
    if digest != state["source"]["SHA256"] or size != state["source"]["SizeBytes"]:
        raise CVSummaryError("CV_SUMMARY_STALE")
