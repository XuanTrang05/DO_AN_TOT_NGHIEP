import os
import re
import pdfplumber
import logging

# Tắt bớt log từ pdfminer
logging.getLogger("pdfminer").setLevel(logging.ERROR)
import warnings

# Bỏ qua các UserWarning từ pdfminer/pypdf
warnings.filterwarnings("ignore", category=UserWarning)


def _lam_sach_text(text):
    if not text:
        return ""

    text = text.replace("\r\n", "\n")
    text = text.replace("\r", "\n")
    text = text.replace("\u00a0", " ")

    text = re.sub(
        r"[ \t]+$",
        "",
        text,
        flags=re.MULTILINE
    )

    text = re.sub(
        r"\n{3,}",
        "\n\n",
        text
    )

    return text.strip()


def _word_rows(words):
    """Retain physical rows; never discard or deduplicate source words."""
    rows = []
    for word in sorted(words, key=lambda item: (float(item['top']), float(item['x0']))):
        top = float(word['top'])
        if not rows or abs(rows[-1]['top'] - top) > 3:
            rows.append({'top': top, 'words': []})
        rows[-1]['words'].append(word)
    for row in rows:
        row['words'].sort(key=lambda item: float(item['x0']))
    return rows


def _render_word_rows(words):
    lines = []
    for row in _word_rows(words):
        line, previous = '', None
        for word in row['words']:
            value = word['text'].strip()
            if not value:
                continue
            if previous is not None:
                line += '    ' if float(word['x0']) - previous > 8 else ' '
            line += value
            previous = float(word['x1'])
        if line:
            lines.append(line)
    return '\n'.join(lines)


def _split_row_at(row, cut, minimum_gap):
    left = [word for word in row['words'] if float(word['x1']) <= cut]
    right = [word for word in row['words'] if float(word['x0']) >= cut]
    crossing = len(left) + len(right) != len(row['words'])
    gap = (min(float(word['x0']) for word in right) -
           max(float(word['x1']) for word in left)) if left and right else None
    spanning = crossing or (gap is not None and gap < minimum_gap)
    return left, right, spanning, gap


def _column_is_dates(words):
    # A job title and its right-aligned date are one record, not two columns.
    letters = re.findall(r'[^\W\d_]+', ' '.join(word['text'] for word in words).lower())
    date_words = {'date', 'dates', 'year', 'years', 'time', 'present', 'current',
                  'now', 'to', 'until', 'jan', 'january', 'feb', 'february',
                  'mar', 'march', 'apr', 'april', 'may', 'jun', 'june', 'jul',
                  'july', 'aug', 'august', 'sep', 'september', 'oct', 'october',
                  'nov', 'november', 'dec', 'december', 'thang', 'tháng', 'nam',
                  'năm', 'den', 'đến', 'nay', 'hien', 'hiện', 'tai', 'tại'}
    return not letters or all(value in date_words for value in letters)


def _has_ruled_table(page):
    try:
        lines = list(page.lines)
        for rect in page.rects:
            x0, x1 = float(rect['x0']), float(rect['x1'])
            top, bottom = float(rect['top']), float(rect['bottom'])
            lines.extend(({'x0': x0, 'x1': x1, 'top': top, 'bottom': top},
                          {'x0': x0, 'x1': x1, 'top': bottom, 'bottom': bottom},
                          {'x0': x0, 'x1': x0, 'top': top, 'bottom': bottom},
                          {'x0': x1, 'x1': x1, 'top': top, 'bottom': bottom}))
        horizontal = [line for line in lines
                      if abs(float(line['bottom']) - float(line['top'])) <= 2
                      and abs(float(line['x1']) - float(line['x0'])) > 50]
        vertical = [line for line in lines
                    if abs(float(line['x1']) - float(line['x0'])) <= 2
                    and abs(float(line['bottom']) - float(line['top'])) > 25]
        return len(horizontal) >= 3 and len(vertical) >= 2
    except (AttributeError, KeyError, TypeError, ValueError):
        return False


def _section_supported_gutter(rows, width):
    # A persistent physical gutter with independent section headings on
    # both sides outranks a gap between skill names and proficiency labels.
    import unicodedata
    headings = {
        'thong tin ca nhan', 'personal information', 'contact',
        'ky nang', 'skills', 'ngoai ngu', 'languages', 'language',
        'hoc van', 'education', 'kinh nghiem lam viec', 'kinh nghiem',
        'work experience', 'experience', 'employment history',
        'muc tieu nghe nghiep', 'career objective', 'objective',
        'du an', 'projects', 'chung chi', 'certificates', 'certifications',
        'hoat dong', 'activities', 'so thich', 'interests', 'references',
    }
    def heading(words):
        text = ' '.join(w['text'] for w in words).casefold().replace('đ', 'd')
        text = ''.join(c for c in unicodedata.normalize('NFD', text)
                       if not unicodedata.combining(c))
        return ' '.join(text.strip(' :|–—-').split())
    minimum_gap = max(24.0, width * 0.04)
    candidates = set()
    for row in rows:
        for a, b in zip(row['words'], row['words'][1:]):
            lo, hi = float(a['x1']), float(b['x0'])
            cut = (lo + hi) / 2
            if hi - lo >= minimum_gap and width * 0.18 <= cut <= width * 0.82:
                candidates.add(cut)
    credible = []
    for cut in sorted(candidates):
        parts = [_split_row_at(row, cut, minimum_gap) for row in rows]
        # Conservative: do not override layouts with any spanning text.
        if any(part[2] for part in parts):
            continue
        left_rows = [part[0] for part in parts if part[0]]
        right_rows = [part[1] for part in parts if part[1]]
        both = [part for part in parts if part[0] and part[1]]
        if min(len(left_rows), len(right_rows)) < 6 or len(both) < 3:
            continue
        if min(len({heading(w) for w in left_rows} & headings),
               len({heading(w) for w in right_rows} & headings)) < 2:
            continue
        lo = max(float(w['x1']) for words in left_rows for w in words)
        hi = min(float(w['x0']) for words in right_rows for w in words)
        if hi - lo < minimum_gap:
            continue
        credible.append((lo, hi))
    if not credible or max(x[0] for x in credible) >= min(x[1] for x in credible):
        return None
    return (max(x[0] for x in credible) + min(x[1] for x in credible)) / 2


def _detect_column_cut(rows, width):
    section_cut = _section_supported_gutter(rows, width)
    if section_cut is not None:
        return section_cut, []
    minimum_gap = max(24.0, width * 0.04)
    candidates = set()
    for row in rows:
        for left, right in zip(row['words'], row['words'][1:]):
            lo, hi = float(left['x1']), float(right['x0'])
            if hi - lo >= minimum_gap and width * 0.18 <= (lo + hi) / 2 <= width * 0.82:
                candidates.add((lo + hi) / 2)
    credible = []
    uncertain = False
    for cut in sorted(candidates):
        parts = [_split_row_at(row, cut, minimum_gap) for row in rows]
        support = [part for part in parts if not part[2] and part[0] and part[1]]
        left_rows = [i for i, part in enumerate(parts) if part[0] and not part[2]]
        right_rows = [i for i, part in enumerate(parts) if part[1] and not part[2]]
        left_words = [word for part in parts if not part[2] for word in part[0]]
        right_words = [word for part in parts if not part[2] for word in part[1]]
        if (min(len(left_rows), len(right_rows), len(support)) >= 2
                and not _column_is_dates(left_words)
                and not _column_is_dates(right_words)):
            uncertain = True
        if min(len(left_rows), len(right_rows), len(support)) < 3:
            continue
        if sum(part[2] for part in parts) > max(2, len(rows) * 0.2):
            continue
        if len(support) < min(len(left_rows), len(right_rows)) * 0.45:
            continue
        if (min(len(left_words), len(right_words)) < 3
                or _column_is_dates(left_words) or _column_is_dates(right_words)):
            continue
        supported_y = [rows[i]['top'] for i, part in enumerate(parts)
                       if not part[2] and part[0] and part[1]]
        if max(supported_y) - min(supported_y) < 24:
            continue
        lo = max(max(float(word['x1']) for word in part[0]) for part in support)
        hi = min(min(float(word['x0']) for word in part[1]) for part in support)
        credible.append((len(support), cut, lo, hi))
    if not credible:
        return None, ['layout_low_confidence'] if uncertain else []
    credible.sort(reverse=True)
    best = credible[0]
    # Several disjoint, equally plausible gutters indicate three columns or a
    # complex form. Preserve the old row order instead of inventing a reading.
    for other in credible[1:]:
        disjoint = other[2] >= best[3] or best[2] >= other[3]
        if disjoint and other[0] >= best[0] * 0.8:
            return None, ['layout_ambiguous']
    return best[1], []


def _render_columns(rows, cut, width, height):
    minimum_gap = max(24.0, width * 0.04)
    output, band_left, band_right = [], [], []

    def flush():
        for words in (band_left, band_right):
            value = _render_word_rows(words)
            if value:
                output.append(value)
        band_left.clear()
        band_right.clear()

    for row in rows:
        left, right, spanning, _ = _split_row_at(row, cut, minimum_gap)
        marginal = not (left and right) and (row['top'] < height * 0.08
                                           or row['top'] > height * 0.92)
        if spanning or marginal:
            flush()
            output.append(_render_word_rows(row['words']))
        else:
            band_left.extend(left)
            band_right.extend(right)
    flush()
    return '\n'.join(output)


def _extract_page_text_details(page):
    """Return geometry-based text and non-sensitive layout warning codes."""
    warnings_found = []
    try:
        words = page.extract_words(x_tolerance=2, y_tolerance=3,
                                   keep_blank_chars=False, use_text_flow=False) or []
        if not words:
            # Some PDFs have a readable character stream even when word
            # grouping fails. Preserve the old extract_text fallback contract.
            try:
                text = page.extract_text(x_tolerance=2, y_tolerance=3) or ''
                return {'text': text, 'layout': 'fallback' if text else 'single_column',
                        'warnings': ['fallback_text'] if text else []}
            except Exception:
                return {'text': '', 'layout': 'fallback',
                        'warnings': ['text_extraction_failed']}
        rows = _word_rows(words)
        width, height = float(page.width), float(page.height)
        if _has_ruled_table(page):
            return {'text': _render_word_rows(words), 'layout': 'fallback',
                    'warnings': ['table_layout_fallback']}
        cut, layout_warnings = _detect_column_cut(rows, width)
        return {'text': (_render_columns(rows, cut, width, height) if cut is not None
                         else _render_word_rows(words)),
                'layout': ('two_column' if cut is not None else
                           'fallback' if layout_warnings else 'single_column'),
                'warnings': layout_warnings}
    except Exception:
        warnings_found.append('word_extraction_failed')
    try:
        text = page.extract_text(x_tolerance=2, y_tolerance=3) or ''
        if text:
            warnings_found.append('fallback_text')
        return {'text': text, 'layout': 'fallback', 'warnings': warnings_found}
    except Exception:
        return {'text': '', 'layout': 'fallback',
                'warnings': warnings_found + ['text_extraction_failed']}


def _extract_page_text(page):
    """Backward-compatible page string; structured warnings are available above."""
    return _extract_page_text_details(page)['text']


def _page_object_metadata(page):
    """Read local PDF objects; missing metadata is never evidence of a blank page."""
    metadata = {}
    known = True
    for name in ("chars", "images", "lines", "rects", "curves"):
        try:
            objects = getattr(page, name)
            if not isinstance(objects, (list, tuple)):
                raise ValueError("Unavailable page metadata")
            metadata[name] = objects
        except Exception:
            known = False
            metadata[name] = None
    try:
        # An absent optional annotation attribute is compatible with older page
        # adapters. A declared property that fails is unknown, including when its
        # getter raises AttributeError. Never inspect annotation values/contents.
        annotation_property = any(
            "annots" in cls.__dict__ for cls in type(page).__mro__
        )
        try:
            annotations = page.annots
        except AttributeError:
            if annotation_property:
                raise
            annotations = None
        if annotations is None:
            annotations = []
        if not isinstance(annotations, (list, tuple)):
            raise ValueError("Unavailable annotation metadata")
        metadata["annots"] = annotations
    except Exception:
        known = False
        metadata["annots"] = None
    metadata["known"] = known
    return metadata


def _large_page_image(page, images):
    """Recognize page-sized raster content without treating small logos as scans."""
    try:
        width, height = float(page.width), float(page.height)
        if width <= 0 or height <= 0:
            return False
        page_area = width * height
        image_areas = []
        for item in images:
            x0 = max(0.0, float(item["x0"]))
            x1 = min(width, float(item["x1"]))
            top = max(0.0, float(item["top"]))
            bottom = min(height, float(item["bottom"]))
            image_areas.append(max(0.0, x1 - x0) * max(0.0, bottom - top))
        # Sum also recognizes a scan split into several image strips. Sparse
        # marginal text is required separately, so body text with artwork stays valid.
        return bool(image_areas) and (
            max(image_areas) / page_area >= 0.5
            or sum(image_areas) / page_area >= 0.7
        )
    except Exception:
        return False


def _only_sparse_marginal_text(page, text, chars):
    sparse = (
        len(re.sub(r"\s", "", text)) <= 180
        and len([line for line in text.splitlines() if line.strip()]) <= 3
    )
    # With a page-sized image, an unpositioned short text layer cannot establish
    # that the raster body was extracted. Keep the partial text for review.
    if not chars:
        return sparse
    try:
        height = float(page.height)
        if height <= 0:
            return sparse
        positioned = [
            char for char in chars
            if str(char.get("text", "")).strip()
        ]
        if not positioned:
            return sparse
        return all(
            float(char["bottom"]) <= height * 0.15
            or float(char["top"]) >= height * 0.85
            for char in positioned
        )
    except Exception:
        return sparse


def _pdf_page_quality(page, page_number):
    warnings_page = []
    layout = "fallback"
    try:
        details = _extract_page_text_details(page)
        text = _lam_sach_text(details.get("text", ""))
        layout = details.get("layout", "fallback")
        warnings_page.extend(details.get("warnings", []))
    except Exception:
        warnings_page.append("layout_extraction_failed")
        try:
            text = _lam_sach_text(page.extract_text(x_tolerance=2, y_tolerance=3) or "")
        except Exception:
            text = ""
            warnings_page.append("text_extraction_failed")

    metadata = _page_object_metadata(page)
    if not metadata["known"]:
        warnings_page.append("page_metadata_unavailable")

    images = metadata["images"] or []
    extraction_failed = any(
        warning.endswith("_extraction_failed") for warning in warnings_page
    )
    if text:
        status = "text"
        if images and _large_page_image(page, images) and _only_sparse_marginal_text(
            page, text, metadata["chars"]
        ):
            status = "suspected_scan"
            warnings_page.append("scan_image_with_sparse_text")
    elif extraction_failed:
        status = "extraction_failed"
    elif images:
        status = "suspected_scan"
        warnings_page.append("image_without_text")
    elif metadata["known"] and not any(
        metadata[name] for name in ("chars", "lines", "rects", "curves", "annots")
    ):
        status = "blank"
    else:
        status = "unreadable"
        warnings_page.append("objects_without_readable_text")
        if metadata["annots"]:
            warnings_page.append("annotations_without_readable_text")

    return {
        "page_number": page_number,
        "status": status,
        "text": text,
        "layout": layout,
        "warnings": list(dict.fromkeys(warnings_page)),
    }


def trich_xuat_pdf_chi_tiet(file_path):
    """Return local text and page quality, retaining partial text on incomplete PDFs.

    Page numbers are one-based. Only ``text`` and proven ``blank`` pages are
    complete. Errors and warnings intentionally contain no paths or exception text.
    This report is opt-in; the existing tuple API rejects incomplete documents.
    """
    report = {
        "text": "",
        "complete": False,
        "error": None,
        "pages": [],
        "warnings": [],
        "page_count": 0,
    }
    try:
        if not file_path:
            report["error"] = "Chưa cung cấp đường dẫn file PDF"
            return report
        path = os.fsdecode(os.fspath(file_path))
        if not os.path.exists(path):
            report["error"] = "Không tìm thấy file PDF"
            return report
        if not os.path.isfile(path):
            report["error"] = "Đường dẫn không phải là file PDF"
            return report
        if not path.lower().endswith(".pdf"):
            report["error"] = "File không phải định dạng PDF"
            return report

        with pdfplumber.open(path) as pdf:
            for page_number, page in enumerate(pdf.pages, start=1):
                report["pages"].append(_pdf_page_quality(page, page_number))
    except Exception:
        report["warnings"].append("document_read_failed")
        report["error"] = "Không thể đọc đầy đủ file PDF"

    report["page_count"] = len(report["pages"])
    report["text"] = _lam_sach_text("\n".join(
        page["text"] for page in report["pages"] if page["text"]
    ))
    incomplete_pages = [
        page["page_number"] for page in report["pages"]
        if page["status"] not in ("text", "blank")
    ]
    for page in report["pages"]:
        report["warnings"].extend(page["warnings"])
    report["warnings"] = list(dict.fromkeys(report["warnings"]))
    if incomplete_pages:
        indices = ", ".join(str(number) for number in incomplete_pages)
        report["error"] = (
            "Không thể trích xuất đầy đủ văn bản PDF "
            f"(trang cần kiểm tra/OCR: {indices})"
        )
    elif report["error"] is None:
        if not report["pages"]:
            report["error"] = "File PDF không có trang"
        elif not report["text"]:
            report["error"] = "File PDF không có nội dung văn bản"
        else:
            report["complete"] = True
    return report


def trich_xuat_text_tu_pdf(file_path):
    """Preserve the legacy ``(text, error)`` shape without accepting partial PDFs."""
    report = trich_xuat_pdf_chi_tiet(file_path)
    if not report["complete"]:
        return None, report["error"]
    return report["text"], None
