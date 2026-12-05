"use strict";

// Shared public job presentation. Candidate application state is loaded only
// after authentication; this module never submits an application.
(() => {
    const state = { token: null, identity: null, applications: null, pending: null, revision: 0 };
    const esc = value => String(value ?? "").replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;").replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;").replaceAll("'", "&#039;");
    const text = (value, fallback = "Chưa cập nhật") =>
        typeof value === "string" && value.trim() ? value.trim() : fallback;

    function token() {
        try { return localStorage.getItem("access_token"); }
        catch (_) { return null; }
    }

    function positiveId(value) {
        if (typeof value !== "number" && typeof value !== "string") return null;
        if (typeof value === "string" && !/^[1-9]\d*$/.test(value)) return null;
        const number = Number(value);
        return Number.isSafeInteger(number) && number > 0 ? number : null;
    }

    function isCandidate() {
        return state.identity !== null && state.token !== null && token() === state.token;
    }

    async function readJson(url, accessToken) {
        const response = await fetch(url, { cache: "no-store", headers: { Authorization: "Bearer " + accessToken } });
        const result = await response.json();
        if (!response.ok || !result || result.success !== true) throw new Error("Dashboard data unavailable");
        return result;
    }

    async function prepare({ refresh = false } = {}) {
        const accessToken = token();
        if (state.pending && state.token === accessToken) {
            const pending = state.pending;
            if (!refresh) return pending;
            await pending;
            if (token() !== accessToken) return;
            if (state.pending === pending) state.pending = null;
            return prepare({ refresh: true });
        }
        if (!refresh && state.identity && state.applications instanceof Map && state.token === accessToken) return;
        const revision = ++state.revision;
        state.token = accessToken;
        state.identity = null;
        state.applications = null;
        if (!accessToken) return;

        const operation = (async () => {
            try {
                const auth = await readJson("/test-auth", accessToken);
                if (token() !== accessToken || state.token !== accessToken || state.revision !== revision) return;
                if (!auth.user || auth.user.VaiTro !== "UngVien" || !positiveId(auth.user.TaiKhoanID)) return;
                state.identity = { accountId: positiveId(auth.user.TaiKhoanID) };
                const result = await readJson("/don-ung-tuyen", accessToken);
                if (token() !== accessToken || state.token !== accessToken || state.revision !== revision) return;
                state.applications = applicationStates(result.data);
            } catch (_) {
                // Unknown application state never becomes "not applied".
                // Keep existing host navigation, tokens and messages untouched.
                if (state.token === accessToken && state.revision === revision) state.applications = null;
            }
        })();
        state.pending = operation;
        await operation;
        if (state.pending === operation) state.pending = null;
    }

    // Only an explicitly withdrawn application permits another attempt. Aggregate
    // every row, independent of history ordering: a live/unknown status wins.
    function applicationStates(rows) {
        if (!Array.isArray(rows)) throw new Error("Invalid application list");
        const states = new Map();
        for (const row of rows) {
            const id = positiveId(row && row.ViecLamID);
            if (!id || typeof row.TrangThai !== "string" || !row.TrangThai.trim()) {
                throw new Error("Invalid application record");
            }
            const status = row.TrangThai === "RUT_HO_SO" ? "WITHDRAWN" : "ACTIVE";
            if (status === "ACTIVE" || !states.has(id)) states.set(id, status);
        }
        return states;
    }

    const applicationRevisionKey = "tuyendung.application.revision";
    function signalApplicationChange() {
        // An invalidation signal only, never application/CV data or credentials.
        try { localStorage.setItem(applicationRevisionKey, String(Date.now()) + "-" + String(Math.random())); }
        catch (_) { /* Focus/pageshow still revalidate when storage is unavailable. */ }
    }

    function watchApplicationChanges(callback, { onReturn = true, onSessionChange = true } = {}) {
        let pending = null;
        let dirty = false;
        const refresh = () => {
            if (document.hidden || document.visibilityState === "hidden") return;
            if (pending) { dirty = true; return pending; }
            pending = (async () => {
                do {
                    dirty = false;
                    await callback();
                } while (dirty && !document.hidden && document.visibilityState !== "hidden");
            })().catch(() => {}).finally(() => { pending = null; });
            return pending;
        };
        window.addEventListener("storage", event => {
            if (event.key === applicationRevisionKey || (onSessionChange && (event.key === "access_token"
                || event.key === "user" || event.key === null))) return refresh();
        });
        if (onReturn) {
            window.addEventListener("focus", refresh);
            document.addEventListener("visibilitychange", refresh);
            window.addEventListener("pageshow", event => { if (event.persisted) return refresh(); });
        }
        return refresh;
    }

    function refreshApplyButtons(jobs) {
        // Replace buttons only; keep filters, page, open detail and scroll intact.
        for (const button of document.querySelectorAll("[data-dashboard-apply-id]")) {
            const id = positiveId(button.getAttribute("data-dashboard-apply-id"));
            const job = jobs.find(row => positiveId(row.ViecLamID) === id);
            if (job) button.outerHTML = renderApplyButton(job, {
                className: button.className.replace(/\bcdj-applied\b/g, "").trim()
            });
        }
    }

    function deadlineInfo(job) {
        if (job.HanUngTuyen === null || job.HanUngTuyen === undefined) return "open";
        const dates = window.VietnamDateUtils;
        const date = dates && dates.datePart(job.HanUngTuyen);
        const today = dates && dates.todayISO();
        if (!date || !today) return "unknown";
        return date < today ? "expired" : "open";
    }

    function acceptsApplications(job) {
        return Boolean(job && positiveId(job.ViecLamID)
            && job.TrangThai === "DANG_TUYEN" && deadlineInfo(job) === "open");
    }

    function canApply(job) {
        return isCandidate() && state.applications instanceof Map
            && acceptsApplications(job) && state.applications.get(positiveId(job.ViecLamID)) !== "ACTIVE";
    }

    function canStartApplication(job) {
        // Guests may navigate to login. This grants no API permission and does
        // not treat an unknown signed-in application state as "not applied".
        return acceptsApplications(job) && (!token() || canApply(job));
    }

    function amount(value) {
        if (value === null || value === undefined || typeof value === "boolean"
            || !["number", "string"].includes(typeof value)
            || (typeof value === "string" && !value.trim())) return null;
        const number = Number(value);
        return Number.isFinite(number) && number >= 0 ? number : null;
    }

    function salaryText(job) {
        if (!job || typeof job !== "object") return "Chưa công bố";
        if (typeof job.MucLuongHienThi === "string" && job.MucLuongHienThi.trim()) {
            return job.MucLuongHienThi;
        }
        // SQL decimal(18,2) values arrive as strings. Keep their digits rather
        // than passing them through Number, which can round valid salaries.
        const decimal = value => {
            if (typeof value !== "string" && typeof value !== "number") return null;
            if (typeof value === "number" && (!Number.isFinite(value) || value < 0)) return null;
            const source = String(value).trim();
            if (!/^\d+(?:\.\d+)?$/.test(source)) return null;
            const [rawWhole, rawFraction = ""] = source.split(".");
            const whole = rawWhole.replace(/^0+(?=\d)/, "");
            const fraction = rawFraction.replace(/0+$/, "");
            return { whole, fraction, zero: whole === "0" && !fraction };
        };
        const min = decimal(job.MucLuongMin);
        const max = decimal(job.MucLuongMax);
        const supplied = value => value !== null && value !== undefined
            && !(typeof value === "string" && !value.trim());
        if ((supplied(job.MucLuongMin) && min === null)
            || (supplied(job.MucLuongMax) && max === null)) return "Chưa công bố";
        const money = value => value.whole.replace(/\B(?=(\d{3})+(?!\d))/g, ".")
            + (value.fraction ? "," + value.fraction : "");
        const greater = (left, right) => {
            if (left.whole.length !== right.whole.length) return left.whole.length > right.whole.length;
            if (left.whole !== right.whole) return left.whole > right.whole;
            const scale = Math.max(left.fraction.length, right.fraction.length);
            return left.fraction.padEnd(scale, "0") > right.fraction.padEnd(scale, "0");
        };
        // Zero-only values without an employer's text do not establish whether
        // the salary was omitted, negotiable or entered as zero. Never guess.
        if ((min === null || min.zero) && (max === null || max.zero)) return "Chưa công bố";
        if (min !== null && max !== null) {
            if (greater(min, max)) return "Chưa công bố";
            return `${money(min)} - ${money(max)} VNĐ`;
        }
        if (min !== null) return `Từ ${money(min)} VNĐ`;
        if (max !== null) return `Đến ${money(max)} VNĐ`;
        return "Chưa công bố";
    }

    function experienceText(value) {
        const number = amount(value);
        if (number === null) return "Chưa cập nhật";
        return number === 0 ? "Không yêu cầu kinh nghiệm" : `${number.toLocaleString("vi-VN")} năm kinh nghiệm`;
    }

    function workType(value) {
        const names = {
            ToanThoiGian: "Toàn thời gian", BanThoiGian: "Bán thời gian",
            ThucTap: "Thực tập", TuXa: "Từ xa", Hybrid: "Hybrid",
            FullTime: "Toàn thời gian", PartTime: "Bán thời gian",
            TOAN_THOI_GIAN: "Toàn thời gian", BAN_THOI_GIAN: "Bán thời gian",
            THUC_TAP: "Thực tập", FREELANCE: "Freelance"
        };
        return Object.prototype.hasOwnProperty.call(names, value) ? names[value] : text(value);
    }

    function statusInfo(job) {
        if (job.TrangThai === "TAM_DUNG" && deadlineInfo(job) === "expired") {
            return ["Hết hạn", "ended"];
        }
        if (job.TrangThai === "DANG_TUYEN") {
            const deadline = deadlineInfo(job);
            if (deadline === "open") return ["Đang tuyển", "active"];
            if (deadline === "expired") return ["Hết hạn", "ended"];
            return ["Chưa xác định hạn tuyển", "unknown"];
        }
        const statuses = { TAM_DUNG: "Tạm dừng", DA_DONG: "Đã đóng", HET_HAN: "Hết hạn" };
        return [Object.prototype.hasOwnProperty.call(statuses, job.TrangThai)
            ? statuses[job.TrangThai] : "Chưa xác định", "ended"];
    }

    function renderApplyButton(job, { className = "cdj-button cdj-apply" } = {}) {
        if (!job || typeof job !== "object") return "";
        const id = positiveId(job.ViecLamID);
        if (!id) return "";
        const classes = esc(className);
        if (!acceptsApplications(job)) {
            return `<button data-dashboard-apply-id="${id}" class="${classes}" type="button" disabled>Ngừng nhận hồ sơ</button>`;
        }
        if (token() && (!isCandidate() || !(state.applications instanceof Map))) {
            return `<button data-dashboard-apply-id="${id}" class="${classes}" type="button" disabled title="Vui lòng đăng nhập bằng tài khoản ứng viên hoặc tải lại trang để kiểm tra trạng thái ứng tuyển.">Chưa tải được trạng thái ứng tuyển</button>`;
        }
        if (isCandidate() && state.applications.get(id) === "ACTIVE") {
            return `<button data-dashboard-apply-id="${id}" class="${classes} cdj-applied" type="button" disabled>✓ Đã ứng tuyển</button>`;
        }
        return `<button data-dashboard-apply-id="${id}" class="${classes}" type="button" onclick="applyCandidateDashboardJob(event, ${id})">${isCandidate() && state.applications.get(id) === "WITHDRAWN" ? "Ứng tuyển lại" : "Ứng tuyển ngay"}</button>`;
    }

    function renderCard(job, { saved = false } = {}) {
        if (!job || typeof job !== "object") return "";
        const id = positiveId(job.ViecLamID);
        if (!id) return "";
        const publisher = window.JobPublisher;
        const company = publisher ? publisher.name(job) : "Nhà tuyển dụng";
        const badge = publisher ? publisher.badgeHtml(job) : "";
        const [status, tone] = statusInfo(job);
        const initial = Array.from(company.trim())[0]?.toUpperCase() || "N";
        const title = text(job.TieuDe, "Việc làm chưa đặt tên");
        const description = text(job.MoTa, "Chưa cập nhật mô tả công việc.").replace(/\s+/g, " ");
        const date = value => typeof window.formatVietnamDate === "function"
            ? window.formatVietnamDate(value, { fallback: "Chưa cập nhật" }) : "Chưa cập nhật";
        const meta = (icon, value, label) => `<span class="cdj-meta-item" title="${esc(label)}"><span aria-hidden="true">${icon}</span><span>${esc(value)}</span></span>`;
        const saveLabel = saved ? "Bỏ lưu việc làm" : "Lưu việc làm";

        return `<article class="candidate-dashboard-job" data-dashboard-job-id="${id}">
            <button class="job-save-button cdj-save${saved ? " saved" : ""}" type="button"
                title="${saveLabel}" aria-label="${saveLabel}" aria-pressed="${Boolean(saved)}"
                onclick="toggleSavedJob(event, ${id})">${saved ? "&#9829;" : "&#9825;"}</button>
            <div class="cdj-heading">
                <div class="cdj-logo" aria-hidden="true">${esc(initial)}</div>
                <div class="cdj-publisher">
                    <button type="button" class="cdj-title" onclick="openJobDetailRich(${id})"
                        onmouseenter="showJobPreview(event, ${id})" onmouseleave="scheduleHideJobPreview()">${esc(title)}</button>
                    <div class="cdj-company">${esc(company)}</div>${badge}
                </div>
            </div>
            <div><span class="cdj-status cdj-status-${tone}">${esc(status)}</span></div>
            <div class="cdj-meta">
                ${meta("&#128205;", text(job.DiaDiem), "Địa điểm làm việc")}
                ${meta("&#128188;", workType(job.HinhThucLamViec), "Hình thức làm việc")}
                ${meta("&#128176;", salaryText(job), "Mức lương tuyển dụng")}
                ${meta("&#9201;", experienceText(job.KinhNghiemToiThieu), "Kinh nghiệm yêu cầu")}
                ${meta("&#9638;", text(job.TenNganh), "Ngành nghề")}
            </div>
            <p class="cdj-description">${esc(description)}</p>
            <div class="cdj-footer">
                <div class="cdj-dates"><span>Đăng: ${esc(date(job.NgayDang))}</span><span>Hạn: ${esc(date(job.HanUngTuyen))}</span></div>
                <div class="cdj-actions">${renderApplyButton(job)}
                    <button class="cdj-button cdj-detail" type="button" onclick="openJobDetailRich(${id})">Xem chi tiết</button>
                </div>
            </div>
        </article>`;
    }

    window.CandidateDashboardJobs = Object.freeze({
        prepare, isCandidate, renderCard, salaryText, canApply, canStartApplication,
        renderApplyButton, experienceText, workType, statusInfo, applicationStates,
        refreshApplyButtons, signalApplicationChange, watchApplicationChanges, applicationRevisionKey
    });
})();
