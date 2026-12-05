/* Display only: never fetches, recalculates or persists Matching. */
(function (root) {
    "use strict";
    const text = (value) => typeof value === "string" ? value.trim() : "";
    const escape = (value) => String(value ?? "").replace(/[&<>"']/g, (c) =>
        ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
    const criterionLabels = Object.freeze({ ChungChi: "Chứng chỉ", HocVan: "Học vấn",
        KyNang: "Kỹ năng", KinhNghiem: "Kinh nghiệm", NganhNghe: "Ngành nghề" });
    const reasonLabels = Object.freeze({
        CHUNG_CHI_CHUA_HO_TRO: "Yêu cầu chứng chỉ chưa được hỗ trợ đối chiếu.",
        CHUNG_CHI_UU_TIEN_CHUA_CO_CHINH_SACH_DIEM: "Chứng chỉ được ưu tiên; chưa có quy tắc chấm điểm riêng.",
        CHUA_XAC_MINH_TUONG_DUONG_CHUNG_CHI: "Chưa xác minh chứng chỉ trong CV tương đương yêu cầu.",
        CHUA_CO_BANG_CHUNG_TOT_NGHIEP: "Chưa có bằng chứng xác nhận đã tốt nghiệp."
    });
    function reasonText(value) {
        const reason = text(value);
        return reasonLabels[reason] || (/^[A-Z][A-Z0-9_]+$/.test(reason)
            ? "Cần đối chiếu thêm yêu cầu này." : reason);
    }
    function freshness(result) {
        return ["FRESH", "STALE", "UNKNOWN"].includes(result?.MatchingFreshness)
            ? result.MatchingFreshness : "UNKNOWN";
    }
    function isCurrent(result) { return freshness(result) === "FRESH"; }
    function isFiveCriteria(result) {
        const policy = result?.ScoringPolicy;
        return policy?.Version === 2 && policy.ID === "cv-jd-five-criteria-v2";
    }
    function policyLabel(result) {
        if (isFiveCriteria(result)) return "Chính sách 5 tiêu chí: kỹ năng bắt buộc 50, kinh nghiệm 25, ngành nghề 15, học vấn 5, chứng chỉ 5.";
        if (result?.ScoringPolicy?.Version === 1 || result?.IsLegacyScoringPolicy === true)
            return "Kết quả lịch sử — chính sách cũ: kỹ năng bắt buộc 40, kỹ năng ưu tiên 10, kinh nghiệm 25, ngành nghề 15, học vấn 5, chứng chỉ 5.";
        return "Chưa xác định chính sách chấm điểm của kết quả đã lưu.";
    }
    function historicalScoreText(result, formatter) {
        // Only the backend can expose the stored historical total. Never reconstruct it.
        const value = result?.HistoricalScore;
        if (isFiveCriteria(result) || typeof value !== "number" || !Number.isFinite(value)) return "";
        return "Điểm lịch sử đã lưu: " + (formatter ? formatter(value) : value.toLocaleString("vi-VN") + "%")
            + ". Không phải điểm hiện tại đã xác minh.";
    }
    function policyHtml(result, formatter) {
        const saved = historicalScoreText(result, formatter);
        return '<p class="metric-note matching-policy">' + escape(policyLabel(result)) + "</p>"
            + (saved ? '<p class="metric-note matching-historical-score">' + escape(saved) + "</p>" : "");
    }
    function scoringSkills(result, value) {
        if (isFiveCriteria(result) && typeof value === "string" && /^\s*\{/.test(value)) {
            try { value = JSON.parse(value); } catch { return []; }
        }
        if (!isFiveCriteria(result) || !value || typeof value !== "object" || Array.isArray(value)) return value;
        // Preferred skill evidence remains in old snapshots, but is not a new criterion.
        return Array.isArray(value.BatBuoc) ? value.BatBuoc : [];
    }
    function score(result, value, formatter) {
        if (!isCurrent(result)) return freshness(result) === "STALE" ? "Cần tính lại" : "Chưa xác minh";
        if (isFiveCriteria(result) && result?.ScoreStatus === "NO_APPLICABLE_CRITERIA") return "Không có tiêu chí áp dụng";
        if (typeof value !== "number" || !Number.isFinite(value)) return "Chưa có dữ liệu";
        return formatter ? formatter(value) : value.toLocaleString("vi-VN", { maximumFractionDigits: 2 }) + "%";
    }
    function component(result, criterion, value, formatter) {
        if (!isCurrent(result)) return {
            value: score(result, value, formatter),
            message: "Cần xác minh hoặc tính lại trước khi sử dụng điểm này."
        };
        const key = criterion === "KyNang" ? "KyNangBatBuoc" : criterion;
        const detail = result?.DiemThanhPhan?.[criterion] || result?.DiemThanhPhan?.[key]
            || (isFiveCriteria(result) ? result?.ScoringDetails?.[key] : null);
        const metadata = detail && typeof detail === "object" && !Array.isArray(detail) ? detail : {};
        // A saved zero is a score. Raw contributions never replace a missing saved score.
        const savedValue = typeof value === "number" && Number.isFinite(value) ? value
            : isFiveCriteria(result) && typeof metadata.Percent === "number" && Number.isFinite(metadata.Percent)
                && metadata.Percent >= 0 && metadata.Percent <= 100 ? metadata.Percent : null;
        if (savedValue !== null) return {
            value: formatter ? formatter(savedValue) : savedValue.toLocaleString("vi-VN", { maximumFractionDigits: 2 }) + "%",
            message: text(metadata.Message)
        };
        const notRequired = metadata.Status === "NOT_APPLICABLE"
            && (isFiveCriteria(result) || ["JD_EXPERIENCE_NOT_REQUIRED", "JD_EDUCATION_NOT_REQUIRED"].includes(metadata.Reason));
        return {
            value: notRequired ? "Không yêu cầu" : "Chưa có dữ liệu",
            message: text(metadata.Message) || (notRequired ? "Tiêu chí không áp dụng, được loại khỏi tổng trọng số."
                : metadata.Status === "CV_DATA_MISSING" ? "CV chưa có dữ liệu để đánh giá tiêu chí này."
                    : "Kết quả chưa cung cấp điểm thành phần đã lưu.")
        };
    }
    function candidateInfo(result, cvid) {
        const info = result?.ThongTinUngVien;
        const expected = Number(cvid);
        const valid = Number.isSafeInteger(expected) && expected > 0
            && info && typeof info === "object" && !Array.isArray(info)
            && info.Source === "MATCHING_CV_SNAPSHOT" && Number(info.CVID) === expected
            && (result.CVID === null || result.CVID === undefined || Number(result.CVID) === expected);
        const field = (key) => valid ? text(info[key]) : "";
        return Object.freeze({
            HoTen: field("HoTen") || "Chưa có thông tin",
            SoDienThoai: field("SoDienThoai") || "Chưa có thông tin",
            Email: field("Email") || "Chưa có thông tin",
            TieuDeCV: field("TieuDeCV"),
            verified: Boolean(valid)
        });
    }
    function years(value) {
        return typeof value === "number" && Number.isFinite(value) && value >= 0
            ? value.toLocaleString("vi-VN", { maximumFractionDigits: 2 }) + " năm"
            : "Chưa có thông tin";
    }
    function noticeHtml(result) {
        if (!isCurrent(result)) {
            const message = freshness(result) === "STALE"
                ? "Kết quả đã cũ; cần tính lại với CV, JD và phiên bản phân tích hiện tại."
                : "Chưa xác minh tính hiện tại của kết quả Matching.";
            return '<div class="matching-evaluation-notice" role="status"><strong>' + message + "</strong></div>";
        }
        const storedCriteria = Array.isArray(result?.TieuChiChuaDanhGia) ? result.TieuChiChuaDanhGia.filter(
            (item) => item && typeof item === "object" && [item.TieuChi, item.LyDo, item.YeuCau].some(text)) : [];
        const unassessedCriteria = ["KinhNghiem", "HocVan"].filter(
            (name) => result?.DiemThanhPhan?.[name]?.Status === "REQUIREMENT_UNASSESSED"
        ).map((name) => ({ TieuChi: name, LyDo: text(result.DiemThanhPhan[name].Message)
            || "Yêu cầu trong JD chưa được đánh giá trong kết quả đã lưu." }));
        const criteria = storedCriteria.concat(unassessedCriteria);
        const incomplete = result?.TrangThaiDanhGia === "CHUA_DANH_GIA_DAY_DU" || criteria.length > 0;
        if (!incomplete && result?.TrangThaiDanhGia === "DA_DANH_GIA_CAC_TIEU_CHI_NHAN_DIEN"
            && Array.isArray(result.TieuChiChuaDanhGia) && result.TieuChiChuaDanhGia.length === 0) return "";
        if (!incomplete) return '<div class="matching-evaluation-notice" role="status">Chưa xác minh mức độ đánh giá.</div>';
        const details = criteria.map((item) => [criterionLabels[text(item.TieuChi)] || text(item.TieuChi),
            text(item.YeuCau), reasonText(item.LyDo)]
            .filter(Boolean).map(escape).join(" — "));
        return '<div class="matching-evaluation-notice is-incomplete" role="status"><strong>Chưa đánh giá đầy đủ</strong>'
            + (details.length ? "<ul>" + details.map((detail) => "<li>" + detail + "</li>").join("") + "</ul>"
                : "<p>Cần kiểm tra thêm các yêu cầu chưa đối chiếu được.</p>") + "</div>";
    }
    root.MatchingDisplay = Object.freeze({ freshness, isCurrent, score, component, candidateInfo, years, noticeHtml,
        isFiveCriteria, policyLabel, policyHtml, historicalScoreText, scoringSkills });
}(window));
