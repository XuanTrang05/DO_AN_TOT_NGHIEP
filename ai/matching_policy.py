"""Versioned scoring weights; saved explanations never inherit today's policy.

This module is pure and intentionally has no application, SQL or parser import.
"""

import math

CURRENT_POLICY_VERSION = 2
CURRENT_POLICY_ID = "cv-jd-five-criteria-v2"
TRONG_SO5 = {
    "KyNangBatBuoc": 50,
    "KinhNghiem": 25,
    "NganhNghe": 15,
    "HocVan": 5,
    "ChungChi": 5,
}
LEGACY_WEIGHTS6 = {
    "KyNangBatBuoc": 40,
    "KyNangUuTien": 10,
    "KinhNghiem": 25,
    "NganhNghe": 15,
    "HocVan": 5,
    "ChungChi": 5,
}
LEGACY_POLICY_ID = "cv-jd-six-criteria-v1"


def current_scoring_policy():
    return {"Version": CURRENT_POLICY_VERSION, "ID": CURRENT_POLICY_ID,
            "Weights": dict(TRONG_SO5)}


def saved_scoring_policy(explanation):
    """Read an approved saved policy, without rescoring or inventing a version.

    Old six-component explanations did not store a policy marker. The explicit
    preferred-component key is evidence for that legacy format. An invalid or
    unknown explicit marker must never fall back to this inference.
    """
    if not isinstance(explanation, dict):
        return None
    if "ScoringPolicy" not in explanation:
        components = explanation.get("ChiTietDiem")
        if isinstance(components, dict) and "KyNangUuTien" in components:
            return {"Version": 1, "ID": LEGACY_POLICY_ID,
                    "Weights": dict(LEGACY_WEIGHTS6), "InferredLegacy": True}
        return None
    marker = explanation["ScoringPolicy"]
    if not isinstance(marker, dict) or type(marker.get("Version")) is not int:
        return None
    if marker["Version"] == CURRENT_POLICY_VERSION:
        expected = current_scoring_policy()
    elif marker["Version"] == 1:
        expected = {"Version": 1, "ID": LEGACY_POLICY_ID,
                    "Weights": dict(LEGACY_WEIGHTS6)}
    else:
        return None
    weights = marker.get("Weights")
    if (marker.get("ID") != expected["ID"] or not isinstance(weights, dict)
            or set(weights) != set(expected["Weights"])
            or any(type(weights[key]) not in (int, float)
                   or weights[key] != value
                   for key, value in expected["Weights"].items())):
        return None
    return expected


def public_scoring_metadata(explanation):
    """Project validated scoring metadata, without exposing arbitrary input text."""
    policy = saved_scoring_policy(explanation)
    result = {"ScoringPolicy": policy,
              "IsLegacyScoringPolicy": bool(policy and policy["Version"] == 1),
              "ScoreStatus": None, "ScoringDetails": {}}
    if not isinstance(explanation, dict) or not policy:
        return result
    if (isinstance(explanation.get("ScoreStatus"), str)
            and explanation["ScoreStatus"] in {"SCORED", "NO_APPLICABLE_CRITERIA"}):
        result["ScoreStatus"] = explanation["ScoreStatus"]
    if policy["Version"] != CURRENT_POLICY_VERSION:
        return result
    details = explanation.get("ScoringDetails")
    if not isinstance(details, dict) or set(details) != set(TRONG_SO5):
        return result
    projected = {}
    for criterion, weight in TRONG_SO5.items():
        item = details[criterion]
        if not isinstance(item, dict):
            return result
        percent, raw = item.get("Percent"), item.get("RawContribution")
        status, reason = item.get("Status"), item.get("Reason")
        if (type(item.get("Weight")) not in (int, float)
                or item["Weight"] != weight
                or type(raw) not in (int, float) or not math.isfinite(raw)
                or not 0 <= raw <= weight
                or not isinstance(status, str)
                or status not in {"SCORED", "CV_DATA_MISSING", "NOT_APPLICABLE"}
                or not isinstance(reason, str)
                or reason not in {"CRITERION_SCORED", "CV_INFORMATION_MISSING",
                                  "JD_REQUIREMENT_NOT_APPLICABLE"}):
            return result
        if status == "SCORED":
            if (type(percent) not in (int, float) or not math.isfinite(percent)
                    or not 0 <= percent <= 100
                    or reason != "CRITERION_SCORED"
                    or not math.isclose(raw, percent / 100 * weight,
                                        abs_tol=0.0000001)):
                return result
        elif (percent is not None or raw != 0
              or reason != ("CV_INFORMATION_MISSING" if status == "CV_DATA_MISSING"
                            else "JD_REQUIREMENT_NOT_APPLICABLE")):
            return result
        projected[criterion] = {"Percent": percent, "Weight": weight,
                                "RawContribution": raw, "Status": status,
                                "Reason": reason}
    result["ScoringDetails"] = projected
    return result
