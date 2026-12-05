import re

from ai.cv_ai_parser import (
    KY_NANG,
    CHUNG_CHI,
    CHUC_DANH_THEO_NGANH,
    match_phrase,
    text_tim_kiem,
    xac_dinh_nganh_nghe
)


# Keep requirement polarity local. The CV parser's "held award" rules are not
# interchangeable with a JD's requirements (including optional requirements).
_JD_PREFERRED = re.compile(
    r"\b(?:la (?:mot )?loi the|uu tien|khuyen khich|nice to have|preferred|"
    r"prefer|plus|advantage)\b"
)
_JD_REQUIRED = re.compile(
    r"\b(?:required|requires?|mandatory|essential|must(?:\s+(?:have|know|hold))?|"
    r"yeu cau|bat buoc|can co)\b"
)
_JD_NEGATIVE_PREFIX = re.compile(
    r"\b(?:no(?!\s+(?:expiry|expiration)\b)|without|"
    r"(?:do|does)\s+not\s+(?:require|need)|"
    r"(?:don|doesn)['’]t\s+(?:require|need)|"
    r"khong\s+(?:yeu cau|bat buoc|can))\b"
)
_JD_NEGATIVE_SUFFIX = re.compile(
    r"\b(?:not\s+(?:strictly\s+)?(?:required|needed|necessary|mandatory)|"
    r"khong\s+(?:duoc\s+)?(?:yeu cau|bat buoc|can thiet))\b"
)


def _jd_requirement_clauses(text):
    """Preserve dots inside names such as Node.js, and separate assertions."""
    for clause in re.split(
        r"[\r\n;!?•]+|(?<!\d)\.(?=\s|$)|"
        r"\b(?:but|however|whereas|nhưng|tuy nhiên)\b",
        str(text or ""), flags=re.IGNORECASE,
    ):
        if clause.strip():
            yield clause.strip()


def _jd_direct_name_list(fragment, names):
    """A negated list can include several names, but not another assertion."""
    normalized = text_tim_kiem(fragment)
    for name in sorted(set(names), key=len, reverse=True):
        for start, end in reversed(_tim_span_skill(normalized, text_tim_kiem(name))):
            normalized = normalized[:start] + " " + normalized[end:]
    return bool(re.fullmatch(
        r"(?:\s|[,/&:\-()]|\b(?:and|or|va|hoac|either|both|is|are|"
        r"certificates?|certifications?|skills?|knowledge|experience|of|in|with|"
        r"programming|proficiency|a|an|mot|la|co|duoc)\b)*",
        normalized,
    ))


def _jd_requirement_negated(clause, name, names):
    normalized = text_tim_kiem(clause)
    for start, end in _tim_span_skill(normalized, text_tim_kiem(name)):
        rejected = False
        for marker in _JD_NEGATIVE_PREFIX.finditer(normalized):
            if marker.end() <= start and _jd_direct_name_list(
                normalized[marker.end():start], names
            ):
                rejected = True
        for marker in _JD_NEGATIVE_SUFFIX.finditer(normalized):
            if marker.start() >= end and _jd_direct_name_list(
                normalized[end:marker.start()], names
            ):
                rejected = True
        if not rejected:
            return False
    return True


def _jd_skill_requirements(text):
    """Return asserted required/preferred skills without changing score policy."""
    records = []
    patterns = {}
    preferred_section = False
    role = tim_chuc_danh_jd(text)
    for clause in _jd_requirement_clauses(text):
        heading = text_tim_kiem(clause).strip(" :")
        if heading in {"preferred", "nice to have", "uu tien"}:
            preferred_section = True
            continue
        if heading in {"required", "requirements", "yeu cau", "bat buoc"}:
            preferred_section = False
            continue
        names = chuan_hoa_ky_nang_jd(
            clause, _tim_ky_nang_jd_raw(clause, patterns), chuc_danh=role
        )
        for name in names:
            if not _jd_requirement_negated(clause, name, names):
                preferred = _jd_requirement_preferred(clause, name, names, preferred_section)
                records.append((name, preferred))
    return records


def _jd_requirement_preferred(clause, name, names, default=False):
    normalized = text_tim_kiem(clause)
    polarities = []
    for start, end in _tim_span_skill(normalized, text_tim_kiem(name)):
        for pattern, status in ((_JD_PREFERRED, True), (_JD_REQUIRED, False)):
            for marker in pattern.finditer(normalized):
                tail = normalized[marker.end():].lstrip()
                prefix_context = (tail.startswith(":") or not any(
                    _tim_span_skill(normalized[:marker.start()], text_tim_kiem(other))
                    for other in names
                ) or any(
                    any(left == 0 for left, _ in _tim_span_skill(tail, text_tim_kiem(other)))
                    for other in names
                ))
                if prefix_context and marker.end() <= start and _jd_direct_name_list(
                    normalized[marker.end():start], names
                ):
                    polarities.append((start - marker.end(), status))
                elif marker.start() >= end and _jd_direct_name_list(
                    normalized[end:marker.start()], names
                ):
                    polarities.append((marker.start() - end, status))
    return min(polarities)[1] if polarities else default


def _jd_certificate_catalog():
    # Explicit names only. These are not equivalence classes.
    return list(dict.fromkeys(CHUNG_CHI + [
        "Basic Vocational Certificate: Restaurant Operations",
        "Basic Vocational Certificate: Culinary Management",
        "VMware Certified Professional 5 - Data Center Virtualization",
        "VMware Certified Professional 5 - Desktop Virtualization",
        "VMware Certified Professional",
        "ITIL Foundation Certified",
        "ITIL Foundation",
        "Microsoft Certified Professional - Server 2012",
    ]))


# =========================================================
# TÌM KỸ NĂNG THÔ TRONG JD
# =========================================================


def _tim_ky_nang_jd_raw(text, patterns=None):
    if not text:
        return []

    if patterns is None:
        patterns = {}

    text_norm = text_tim_kiem(text)
    ket_qua = []

    for skill in sorted(KY_NANG, key=len, reverse=True):

        if skill not in patterns:

            norm = text_tim_kiem(skill)

            if norm == "ads":
                pattern = re.compile(
                    r"(?<![A-Za-z0-9])ADS(?![A-Za-z0-9])"
                )

            elif norm == "node.js" or not norm:
                pattern = None

            elif norm == "c":
                pattern = re.compile(
                    r"(?<![a-z0-9+#])c(?![a-z0-9+#])"
                )

            elif norm == "r":
                pattern = re.compile(
                    r"(?<![a-z0-9])r(?![a-z0-9])"
                )

            elif norm == "c++":
                pattern = re.compile(
                    r"(?<![a-z0-9])c\+\+(?![a-z0-9])"
                )

            elif norm == "c#":
                pattern = re.compile(
                    r"(?<![a-z0-9])c#(?![a-z0-9])"
                )

            else:
                pattern = re.compile(
                    r"(?<!\w)" + re.escape(norm) + r"(?!\w)",
                    re.IGNORECASE
                )

            patterns[skill] = (norm, pattern)

        norm, pattern = patterns[skill]

        if norm == "ads":
            if pattern.search(text):
                ket_qua.append(skill)
            continue

        if norm == "node.js":
            found = bool(
                _tim_span_skill(text_norm, "node.js")
            )
        else:
            found = bool(
                pattern and pattern.search(text_norm)
            )

        if found and skill not in ket_qua:
            ket_qua.append(skill)

    return ket_qua

# =========================================================
# TÌM VỊ TRÍ KỸ NĂNG TRONG TEXT
# =========================================================

def _tim_span_skill(text_norm, skill_norm):
    if not text_norm or not skill_norm:
        return []

    if skill_norm == "c":
        pattern = r"(?<![a-z0-9+#])c(?![a-z0-9+#])"

    elif skill_norm == "r":
        pattern = r"(?<![a-z0-9])r(?![a-z0-9])"

    elif skill_norm == "c++":
        pattern = r"(?<![a-z0-9])c\+\+(?![a-z0-9])"

    elif skill_norm == "c#":
        pattern = r"(?<![a-z0-9])c#(?![a-z0-9])"

    elif skill_norm in {"node.js", "nodejs"}:
        # Canonical Node.js keeps polarity/preference checks working for both
        # spellings, without interpreting its .js suffix as JavaScript.
        pattern = r"(?<!\w)node\.?js(?!\w)"

    else:
        pattern = (
            r"(?<!\w)"
            + re.escape(skill_norm)
            + r"(?!\w)"
        )

    return [
        (m.start(), m.end())
        for m in re.finditer(pattern, text_norm)
    ]


# =========================================================
# CHUẨN HÓA KỸ NĂNG JD
# =========================================================

def chuan_hoa_ky_nang_jd(text, danh_sach, chuc_danh=None):
    if not danh_sach:
        return []

    text_norm = text_tim_kiem(text)

    # -----------------------------------------------------
    # 1. Loại trùng chính xác
    # -----------------------------------------------------

    ket_qua = []
    da_co = set()

    for skill in danh_sach:

        norm = text_tim_kiem(skill)

        if not norm:
            continue

        if norm not in da_co:
            ket_qua.append(skill)
            da_co.add(norm)

    # -----------------------------------------------------
    # 2. Không coi chức danh tuyển dụng là kỹ năng
    # -----------------------------------------------------

    if chuc_danh:

        role_norm = text_tim_kiem(chuc_danh)

        ket_qua = [
            skill
            for skill in ket_qua
            if text_tim_kiem(skill) != role_norm
        ]

    # -----------------------------------------------------
    # 3. Loại kỹ năng ngắn nếu nó chỉ xuất hiện
    #    bên trong một kỹ năng dài hơn
    #
    # Ví dụ:
    # Altium Designer -> không lấy thêm Altium
    # Embedded C      -> không lấy thêm C
    #
    # Nhưng:
    # SQL Server ... và ... SQL
    # -> vẫn giữ cả hai vì SQL xuất hiện độc lập
    # -----------------------------------------------------

    loai = set()

    for short_skill in ket_qua:

        short_norm = text_tim_kiem(short_skill)
        short_spans = _tim_span_skill(
            text_norm,
            short_norm
        )

        if not short_spans:
            continue

        for long_skill in ket_qua:

            if short_skill == long_skill:
                continue

            long_norm = text_tim_kiem(long_skill)

            if len(long_norm) <= len(short_norm):
                continue

            # Skill ngắn phải thực sự nằm trong tên skill dài
            if short_norm not in long_norm:
                continue

            long_spans = _tim_span_skill(
                text_norm,
                long_norm
            )

            if not long_spans:
                continue

            # Kiểm tra mọi lần xuất hiện của skill ngắn
            # đều nằm trong skill dài hay không.
            tat_ca_bi_bao = True

            for s1, s2 in short_spans:

                bi_bao = any(
                    l1 <= s1 and s2 <= l2
                    for l1, l2 in long_spans
                )

                if not bi_bao:
                    tat_ca_bi_bao = False
                    break

            if tat_ca_bi_bao:
                loai.add(short_skill)
                break

    return [
        skill
        for skill in ket_qua
        if skill not in loai
    ]


# =========================================================
# TÌM KỸ NĂNG JD
# =========================================================

def tim_ky_nang_jd(text):
    if not text:
        return []

    return list(dict.fromkeys(name for name, preferred in _jd_skill_requirements(text)))

# =========================================================
# 2. TÌM KINH NGHIỆM TỐI THIỂU
# =========================================================

def evidence_kinh_nghiem_jd(text):
    """Describe an asserted minimum without conflating missing and explicit zero.

    A range is one claim: its lower bound is the minimum, including when the
    two endpoints use different units. Distinct claims are retained as a
    conflict; this helper does not choose a policy for incompatible sources.
    Preferred, negated and maximum-only durations are not mandatory minima.
    """
    records = []
    preferred_section = False
    quantity = r"\d+(?:[.,]\d+)?"
    unit = r"(?:thang|months?|nam|years?)"
    separator = r"(?:[-–—\u00ad]|\bto\b|\bden\b|\band\b)"
    duration = re.compile(
        rf"(?<![\w.])(?P<low>{quantity})\s*(?P<low_unit>{unit})?\s*"
        rf"{separator}\s*(?P<high>{quantity})\s*(?P<high_unit>{unit})(?!\w)"
        rf"|(?<![\w.])(?P<single>{quantity})\s*\+?\s*(?P<unit>{unit})(?!\w)"
    )

    def years(number, unit_name):
        value = float(number.replace(",", "."))
        return value / 12.0 if unit_name.startswith(("thang", "month")) else value

    for original in _jd_requirement_clauses(text):
        normalized = text_tim_kiem(original)
        heading = normalized.strip("[] :")
        if heading in {"preferred", "nice to have", "uu tien"}:
            preferred_section = True
            continue
        if heading in {"required", "requirements", "yeu cau", "bat buoc"}:
            preferred_section = False
            continue
        # Separate independent assertions while preserving a decimal comma.
        clauses = re.split(r",(?!\d)\s*", normalized)
        for clause in clauses:
            if not re.search(r"\b(?:kinh nghiem|experience)\b", clause):
                continue
            # Preserve only the bounded requirement phrase, never an entire JD.
            evidence_text = original.strip()[:320]
            required = bool(_JD_REQUIRED.search(clause))
            preferred = bool(_JD_PREFERRED.search(clause)) or (preferred_section and not required)
            if preferred:
                continue
            no_experience = re.search(
                r"\b(?:khong\s+(?:yeu cau|can|bat buoc)\s+(?:co\s+)?kinh nghiem|"
                r"no\s+(?:(?:prior|previous|work)\s+)?experience\s+(?:is\s+)?"
                r"(?:required|necessary|needed)|experience\s+(?:is\s+)?not\s+"
                r"(?:required|necessary|needed))\b", clause,
            )
            if no_experience:
                records.append({"Text": evidence_text, "Kind": "EXPLICIT_ZERO", "MinimumYears": 0.0})
                continue
            if (_JD_NEGATIVE_PREFIX.search(clause) or _JD_NEGATIVE_SUFFIX.search(clause)
                    or re.search(r"\b(?:toi da|at most|maximum|up to|less than|duoi)\b", clause)):
                continue
            for match in duration.finditer(clause):
                # Require experience near this time span: a benefits line or
                # probation period is not evidence of experience requirements.
                context = clause[max(0, match.start() - 60):match.end() + 60]
                if not re.search(r"\b(?:kinh nghiem|experience)\b", context):
                    continue
                if match.group("single") is not None:
                    minimum = years(match.group("single"), match.group("unit"))
                    kind = "EXPLICIT_ZERO" if minimum == 0 else "MINIMUM"
                else:
                    low_unit = match.group("low_unit") or match.group("high_unit")
                    minimum = years(match.group("low"), low_unit)
                    maximum = years(match.group("high"), match.group("high_unit"))
                    kind = "RANGE" if maximum >= minimum else "INVALID_RANGE"
                    if kind == "INVALID_RANGE":
                        minimum = None
                records.append({"Text": evidence_text, "Kind": kind, "MinimumYears": minimum})
    records = [dict(items) for items in dict.fromkeys(tuple(row.items()) for row in records)]
    minima = {row["MinimumYears"] for row in records}
    ambiguous = len(minima) > 1 or any(row["Kind"] == "INVALID_RANGE" for row in records)
    minimum = next(iter(minima)) if len(minima) == 1 and not ambiguous else None
    status = ("AMBIGUOUS" if ambiguous else "NOT_FOUND" if minimum is None
              else "EXPLICIT_ZERO" if minimum == 0 else "MINIMUM")
    return {"Status": status, "MinimumYears": minimum, "Evidence": records,
            "RequiresConfirmation": ambiguous}


def tim_kinh_nghiem_toi_thieu(text):
    # Legacy callers retain a numeric value. New source resolution must inspect
    # KinhNghiemEvidence instead: fallback zero does not assert "no experience".
    minimum = evidence_kinh_nghiem_jd(text)["MinimumYears"]
    return 0.0 if minimum is None else minimum


# =========================================================
# 3. TÌM HỌC VẤN
# =========================================================

def evidence_hoc_van_jd(text):
    """Keep mandatory degree alternatives separate from the legacy scorer.

    The legacy scalar picks a highest mentioned level. It is not proof that
    this level was mandatory: a higher degree can merely be preferred, or an
    alternative. This additive evidence is only for source-conflict checking.
    """
    levels = (
        ("Thạc sĩ", r"thac si|master(?:'s)?\s+degree"),
        ("Đại học", r"dai hoc|cu nhan|bachelor(?:'s)?(?:\s+degree)?|university degree"),
        ("Cao đẳng", r"cao dang|college degree"),
    )
    groups, records, ambiguous = [], [], False
    preferred_section = False
    for original in _jd_requirement_clauses(text):
        heading = text_tim_kiem(original).strip("[] :")
        if heading in {"preferred", "nice to have", "uu tien"}:
            preferred_section = True
            continue
        if heading in {"required", "requirements", "yeu cau", "bat buoc"}:
            preferred_section = False
            continue
        # A comma introducing a new requirement polarity is a real boundary;
        # the comma within an accepted degree list remains in the same group.
        clauses = re.split(
            r",(?=\s*(?:ưu tiên|uu tien|preferred|bắt buộc|bat buoc|yêu cầu|yeu cau|must|required)\b)",
            original, flags=re.IGNORECASE,
        )
        for clause in clauses:
            normalized = text_tim_kiem(clause)
            matches = []
            for level, pattern in levels:
                for match in re.finditer(
                    r"\b(?:(?:da\s+)?tot nghiep\s+)?(?:" + pattern + r")\b", normalized,
                ):
                    matches.append((match.start(), match.end(), level, match.group()))
            matches.sort()
            names = [row[3] for row in matches]
            mandatory = []
            for start, end, level, name in matches:
                if _jd_requirement_negated(normalized, name, names):
                    kind = "NEGATED"
                elif _jd_requirement_preferred(normalized, name, names, preferred_section):
                    kind = "PREFERRED"
                else:
                    kind = "REQUIRED"
                    if level not in mandatory:
                        mandatory.append(level)
                record = {"Text": clause.strip()[:320], "Level": level, "Kind": kind}
                if record not in records:
                    records.append(record)
            if not mandatory:
                continue
            if len(mandatory) > 1 and not re.search(r"\b(?:or|hoac)\b|/", normalized):
                # Do not silently choose the highest of independently stated
                # levels, or reinterpret an AND as an accepted alternative.
                ambiguous = True
            if mandatory not in groups:
                groups.append(mandatory)
    if groups and not set(groups[0]).intersection(*map(set, groups[1:])):
        ambiguous = True
    return {"Status": "AMBIGUOUS" if ambiguous else "REQUIRED" if groups else "NOT_FOUND",
            "MandatoryLevelGroups": groups, "Evidence": records,
            "RequiresConfirmation": ambiguous}


def tim_hoc_van_jd(text):
    if not text:
        return None

    levels = (
        ("Thạc sĩ", r"thac si|master(?:'s)?\s+degree"),
        ("Đại học", r"dai hoc|cu nhan|bachelor(?:'s)?(?:\s+degree)?|university degree"),
        ("Cao đẳng", r"cao dang|college degree"),
    )
    for label, pattern in levels:
        for clause in _jd_requirement_clauses(text):
            normalized = text_tim_kiem(clause)
            for occurrence in re.finditer(
                r"\b(?:(?:da\s+)?tot nghiep\s+)?(?:" + pattern + r")\b",
                normalized,
            ):
                name = occurrence.group()
                if not _jd_requirement_negated(normalized, name, [name]):
                    return label
    return None


# =========================================================
# 4. TÌM CHỨNG CHỈ
# =========================================================

def tim_chung_chi_jd(text):
    if not text:
        return []

    # These are explicitly stated qualifications, not equivalence classes.
    # A generic VMware mention must not swallow a version or track suffix.
    catalog = _jd_certificate_catalog()
    found = set()
    for clause in _jd_requirement_clauses(text):
        normalized = text_tim_kiem(clause).replace("–", "-").replace("—", "-")
        spans = []
        for title in sorted(catalog, key=len, reverse=True):
            for start, end in _tim_span_skill(normalized, text_tim_kiem(title)):
                if any(left <= start and end <= right for left, right, _ in spans):
                    continue
                if title == "VMware Certified Professional" and re.match(
                    r"\s*(?:\d|[-(])", normalized[end:]
                ):
                    continue
                spans.append((start, end, title))
        names = [title for _, _, title in spans]
        for start, end, title in spans:
            if _jd_requirement_negated(normalized, title, names):
                continue
            # Training offered by an employer or a job title is not a demand
            # for an applicant to hold the corresponding certificate.
            if re.search(r"\b(?:teach(?:ing)?|instructor|trainer|coursework|"
                         r"provid(?:e|es|ing)|offer(?:s|ed|ing)?|sponsor(?:s|ed)?)\b",
                         normalized):
                continue
            explicit_requirement = bool(re.search(
                r"\b(?:required|require(?:s)?|must|mandatory|essential|preferred|"
                r"prefer|advantage|plus|hold|possess|yeu cau|bat buoc|uu tien|"
                r"can co|co chung chi)\b", normalized
            ))
            bare_title = normalized.strip(" -*:•") == text_tim_kiem(title)
            certificate_label = bool(re.fullmatch(
                r"(?:certificates?|certifications?|chung chi)(?:\s+yeu cau)?\s*:",
                normalized[:start].strip(),
            ))
            if explicit_requirement or bare_title or certificate_label:
                found.add(title)
    return [title for title in catalog if title in found]

# =========================================================
# 5. TÌM CHỨC DANH TUYỂN DỤNG
# =========================================================

def tim_chuc_danh_jd(text):
    if not text:
        return None

    # Ưu tiên các dòng đầu vì tiêu đề tuyển dụng
    # thường nằm ở đầu JD.
    lines = [
        line.strip()
        for line in text.splitlines()
        if line.strip()
    ]

    header_text = "\n".join(lines[:15])

    danh_sach_chuc_danh = []

    for danh_sach in CHUC_DANH_THEO_NGANH.values():
        danh_sach_chuc_danh.extend(danh_sach)

    # Loại trùng và ưu tiên chức danh dài trước
    danh_sach_chuc_danh = list(dict.fromkeys(danh_sach_chuc_danh))
    danh_sach_chuc_danh.sort(key=len, reverse=True)

    # Tìm ở phần đầu JD trước
    for chuc_danh in danh_sach_chuc_danh:
        if match_phrase(header_text, chuc_danh):
            return chuc_danh

    # Nếu không thấy thì tìm toàn bộ JD
    for chuc_danh in danh_sach_chuc_danh:
        if match_phrase(text, chuc_danh):
            return chuc_danh

    return None

# =========================================================
# 6. XÁC ĐỊNH NGÀNH NGHỀ JD
# =========================================================

def xac_dinh_nganh_jd(text):
    if not text:
        return None

    ky_nang = tim_ky_nang_jd(text)
    chuc_danh = tim_chuc_danh_jd(text)

    chuc_danh_list = []

    if chuc_danh:
        chuc_danh_list.append(chuc_danh)

    ket_qua = xac_dinh_nganh_nghe(
        text,
        ky_nang=ky_nang,
        chuc_danh=chuc_danh_list
    )

    if not ket_qua:
        return None

    return ket_qua[0]["Nganh"]

# =========================================================
# TÁCH KỸ NĂNG BẮT BUỘC / ƯU TIÊN
# =========================================================

def tim_ky_nang_uu_tien_jd(text):
    if not text:
        return []

    records = _jd_skill_requirements(text)
    required = {name for name, preferred in records if not preferred}
    return list(dict.fromkeys(name for name, preferred in records
                              if preferred and name not in required))

# =========================================================
# TÌM KỸ NĂNG BẮT BUỘC
# =========================================================

def tim_ky_nang_bat_buoc_jd(text):
    if not text:
        return []

    tat_ca = tim_ky_nang_jd(text)
    uu_tien = tim_ky_nang_uu_tien_jd(text)

    return [
        skill
        for skill in tat_ca
        if skill not in uu_tien
    ]


def yeu_cau_tot_nghiep_jd(text):
    """Only an explicit completed degree requirement needs graduation proof.

    A bare level, university name, employer location or student-friendly line
    must not be converted into a claim that a degree has been completed.
    """
    for clause in _jd_requirement_clauses(text):
        normalized = text_tim_kiem(clause)
        degree = re.search(
            r"\b(?:(?:da\s+)?tot nghiep\s+(?:dai hoc|cao dang|cu nhan|thac si|tien si)|"
            r"(?:bachelor|master)(?:'s)?\s+degree|university degree|college degree|"
            r"dai hoc|cao dang|cu nhan|thac si|tien si|bachelor|master|doctorate|phd)\b",
            normalized,
        )
        if not degree:
            continue
        if _jd_requirement_negated(normalized, degree.group(), [degree.group()]):
            continue
        if re.search(r"\b(?:tot nghiep|da tot nghiep|graduated|graduate of|"
                     r"completed\s+(?:a\s+)?(?:bachelor|master|university|college)|"
                     r"(?:bachelor|master)(?:'s)?\s+degree\s+(?:is\s+)?required|"
                     r"must\s+(?:have|hold|possess)\s+(?:a\s+)?(?:bachelor|master)|"
                     r"(?:university|college)\s+degree\s+(?:is\s+)?required)\b",
                     normalized):
            return True
    return False


def yeu_cau_chuyen_nganh_jd(text):
    """Keep asserted fields of study separate from a degree level.

    A stated major is evidence of a qualification requirement, not evidence
    that the employer requires a university degree. The original phrase is
    retained so unsupported qualifications can be reviewed without guessing.
    """
    result = []
    preferred_section = False
    for clause in _jd_requirement_clauses(text):
        normalized = text_tim_kiem(clause)
        heading = normalized.strip("[] :")
        if heading in {"preferred", "nice to have", "uu tien"}:
            preferred_section = True
            continue
        if heading in {"required", "requirements", "yeu cau", "bat buoc"}:
            preferred_section = False
            continue
        major = re.search(
            r"\b(?:chuyen nganh|nganh dao tao|major(?:ing)?\s+in|"
            r"degree\s+in|graduate\s+(?:in|of))\s*:?\s+\S", normalized,
        )
        if not major:
            continue
        if (_JD_NEGATIVE_PREFIX.search(normalized)
                or _JD_NEGATIVE_SUFFIX.search(normalized)
                or _JD_PREFERRED.search(normalized)
                or (preferred_section and not _JD_REQUIRED.search(normalized))):
            continue
        if not (_JD_REQUIRED.search(normalized)
                or re.search(r"\b(?:tot nghiep|graduated|graduate|degree)\b", normalized)
                or normalized.startswith(("chuyen nganh:", "nganh dao tao:", "major:"))):
            continue
        evidence = clause.strip()[:320]
        if evidence not in result:
            result.append(evidence)
    return result


def tieu_chi_chua_danh_gia_jd(text):
    """Retain narrow, explicit unassessed requirement evidence, not new points.

    Unsupported names never enter ChungChi. This is not a general detector of
    every requirement in natural language and does not certify completeness.
    Only bounded certificate titles are retained; the surrounding JD is not.
    """
    catalog = _jd_certificate_catalog()
    supported = {text_tim_kiem(title) for title in catalog}
    warnings = []
    seen = set()
    section_required = False
    section_preferred = False
    for clause in _jd_requirement_clauses(text):
        normalized = text_tim_kiem(clause)
        heading = normalized.strip("[] :")
        if heading in {"chung chi yeu cau", "required certificates", "required certifications"}:
            section_required = not normalized.startswith("[/")
            section_preferred = False
            continue
        if heading in {"preferred", "nice to have", "uu tien", "preferred certificates",
                       "preferred certifications", "chung chi uu tien"}:
            section_preferred = True
            continue
        if heading in {"required", "requirements", "yeu cau", "bat buoc"}:
            section_preferred = False
            continue
        if normalized.startswith("[/"):
            section_required = False
            section_preferred = False
            continue
        explicit = section_required or section_preferred or bool(
            _JD_REQUIRED.search(normalized) or _JD_PREFERRED.search(normalized)
        )
        if not explicit:
            continue
        candidates = []
        # Capture the stated version/track; never reduce an unknown qualification
        # to a known generic family. Bounds keep warnings small and predictable.
        patterns = (
            r"\b(?:VMware Certified Professional|Microsoft Certified Professional|"
            r"AWS Certified|ITIL|Basic Vocational Certificate)"
            r"(?:[\s:–—-]+[A-Za-z0-9][A-Za-z0-9/&+.-]*){0,12}",
            r"\b(?:[A-Za-z][A-Za-z0-9/+.-]*\s+){1,7}(?:Certificate|Certification)\b",
        )
        for pattern in patterns:
            for match in re.finditer(pattern, clause, flags=re.IGNORECASE):
                title = match.group().strip()
                title = re.sub(
                    r"^(?:(?:required|mandatory|preferred|require|requires|must|hold|have|"
                    r"possess|no|without|an?|the)\s*:?\s+)+", "", title, flags=re.IGNORECASE,
                )
                title = re.split(
                    r"\s+(?:is|are|must|should|will|shall|required|mandatory|preferred|"
                    r"advantage|plus|not|for|contact|email|applicant|candidate|phone|from)\b",
                    title, maxsplit=1, flags=re.IGNORECASE,
                )[0].strip(" .:;–—-")
                title = re.sub(r"\s+", " ", title).replace("–", "-").replace("—", "-")
                if not title or len(title) > 160 or len(title.split()) < 2:
                    continue
                candidates.append(title)
        # The general Certificate pattern may have found only the prefix of
        # a longer vocational qualification; retain the complete stated title.
        candidates = [title for title in dict.fromkeys(candidates) if not any(
            len(other) > len(title) and text_tim_kiem(other).startswith(text_tim_kiem(title))
            for other in candidates
        )]
        for title in candidates:
            candidate_norm = text_tim_kiem(title)
            if (candidate_norm in supported or
                    any(candidate_norm == name + suffix for name in supported
                        for suffix in (" certificate", " certification"))):
                continue
            if _jd_requirement_negated(clause, title, candidates + catalog):
                continue
            key = ("CHUNG_CHI_CHUA_HO_TRO", title)
            if key not in seen:
                seen.add(key)
                warnings.append({"TieuChi": "ChungChi", "LyDo": key[0], "YeuCau": title})
        asserted = tim_chung_chi_jd(clause)
        for title in asserted:
            if not _jd_requirement_preferred(clause, title, asserted, section_preferred):
                continue
            key = ("CHUNG_CHI_UU_TIEN_CHUA_CO_CHINH_SACH_DIEM", title)
            if key not in seen:
                seen.add(key)
                warnings.append({"TieuChi": "ChungChi", "LyDo": key[0], "YeuCau": title})
    # Completed studies in a major do not establish the degree level. Preserve
    # the requirement as unassessed rather than fabricating "Đại học".
    for phrase in yeu_cau_chuyen_nganh_jd(text):
        if not tim_hoc_van_jd(phrase):
            warnings.append({"TieuChi": "HocVan", "LyDo": "HOC_VAN_THIEU_BAC_BANG_CAP",
                             "YeuCau": phrase})
    experience = evidence_kinh_nghiem_jd(text)
    if experience["RequiresConfirmation"]:
        warnings.append({"TieuChi": "KinhNghiem", "LyDo": "KINH_NGHIEM_JD_MAU_THUAN",
                         "YeuCau": "; ".join(dict.fromkeys(
                             row["Text"] for row in experience["Evidence"]))[:320]})
    return warnings
# =========================================================
# 7. PARSER JD CHÍNH
# =========================================================

def phan_tich_jd(text):
    if not text:
        return {}

    chuc_danh = tim_chuc_danh_jd(text)
    records = _jd_skill_requirements(text)

    ky_nang = list(dict.fromkeys(
        name for name, preferred in records
    ))

    required = {
        name for name, preferred in records
        if not preferred
    }

    uu_tien = list(dict.fromkeys(
        name for name, preferred in records
        if preferred and name not in required
    ))

    bat_buoc = [
        skill for skill in ky_nang
        if skill not in uu_tien
    ]

    industries = xac_dinh_nganh_nghe(
        text,
        ky_nang=ky_nang,
        chuc_danh=[chuc_danh] if chuc_danh else []
    )

    return {
        "ChucDanh": chuc_danh,
        "NganhNghe": industries[0]["Nganh"] if industries else None,

        "KyNang": ky_nang,

        "KyNangBatBuoc": bat_buoc,

        "KyNangUuTien": uu_tien,

        "KinhNghiemToiThieu": tim_kinh_nghiem_toi_thieu(text),

        "KinhNghiemEvidence": evidence_kinh_nghiem_jd(text),

        "HocVan": tim_hoc_van_jd(text),

        "HocVanEvidence": evidence_hoc_van_jd(text),

        "YeuCauTotNghiep": yeu_cau_tot_nghiep_jd(text),

        "YeuCauChuyenNganh": yeu_cau_chuyen_nganh_jd(text),

        "ChungChi": tim_chung_chi_jd(text),

        "TieuChiChuaDanhGia": tieu_chi_chua_danh_gia_jd(text),
    }
