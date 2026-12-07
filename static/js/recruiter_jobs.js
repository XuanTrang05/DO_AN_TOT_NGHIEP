"use strict";

(() => {
    const $ = (id) => document.getElementById(id);
    const jobsScope = document.body.dataset.jobsScope === "mine" ? "mine" : "company";
    const form = $("jobForm");
    const dialog = $("jobDialog");
    const detailDialog = $("jobDetailDialog");
    const candidateAnalysisDialog = $("suitableCandidateAnalysisDialog");
    const certificates = window.RecruiterJobCertificates.create({ input: $("editCertificateDraft"),
        addButton: $("editCertificateAdd"), list: $("editCertificateList"), message: $("editCertificateError") });
    let initialCertificates = "[]";
    let detailPreviousBodyOverflow = null;
    let analysisPreviousBodyOverflow = null;
    let candidateAnalysisVersion = 0;
    let candidateAnalysisState = null;
    let candidateRevalidationPromise = null;
    const candidateCVRequests = new Set();
    const candidateChatRequests = new Set();
    const candidateCVTabs = new Map();
    let candidateCVTabTimer = null;
    const workTypes = {
        ToanThoiGian: "Toàn thời gian", BanThoiGian: "Bán thời gian",
        ThucTap: "Thực tập", TuXa: "Từ xa"
    };
    const numericFields = new Set([
        "NganhNgheID", "SoLuongTuyen", "KinhNghiemToiThieu"
    ]);
    const nullableFields = new Set([
        "NganhNgheID", "HanUngTuyen", "KinhNghiemToiThieu"
    ]);
    const fieldNames = [
        "TieuDe", "NganhNgheID", "DiaDiem", "HinhThucLamViec", "SoLuongTuyen",
        "HanUngTuyen", "KinhNghiemToiThieu", "MucLuongHienThi",
        "TrinhDoToiThieu", "MoTa", "YeuCau", "QuyenLoi"
    ];
    let company = null;
    let jobs = [];
    let loading = false;
    let busy = false;
    let editingJob = null;
    let initialValues = {};
    let formVersion = 0;
    let industries = null;
    let notificationDeepLinkHandled = false;
    const suitableCandidateStates = new Map();
    const suitableCandidateSyncStates = new Map();
    const suitableCandidateDeniedJobs = new Set();
    const expandedSuitableCandidateJobs = new Set();
    let suitableCandidateSession = "";
    let candidateSessionExpired = false;
    let suitableCandidateReadVersion = 0;

    function token() {
        return localStorage.getItem("access_token");
    }

    function positiveId(value) {
        if (!/^[1-9]\d*$/.test(String(value ?? ""))) return null;
        const number = Number(value);
        return Number.isSafeInteger(number) ? number : null;
    }

    function esc(value) {
        return String(value ?? "").replace(/[&<>"']/g, (char) => ({
            "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
        })[char]);
    }

    function normalize(value) {
        return String(value ?? "").normalize("NFD").replace(/[\u0300-\u036f]/g, "")
            .replace(/đ/gi, "d").toLowerCase().trim();
    }

    function rawStatus(job) {
        return String(job.TrangThai || "").trim().toUpperCase();
    }

    function dateOnly(value) {
        // SQL dates are compared by calendar day, including the entire deadline day.
        return window.VietnamDateUtils.datePart(value) || "";
    }

    function expired(job) {
        const deadline = dateOnly(job.HanUngTuyen);
        const today = window.VietnamDateUtils.todayISO();
        return Boolean(deadline && deadline < today);
    }

    function effectiveStatus(job) {
        const status = rawStatus(job);
        // Read-only API responses and the page share the same Vietnam-day rule.
        if (["DANG_TUYEN", "TAM_DUNG"].includes(status) && expired(job)) return "HET_HAN";
        return status;
    }

    function category(job) {
        const status = effectiveStatus(job);
        return ["DA_DONG", "HET_HAN"].includes(status) ? "DA_KET_THUC" : status;
    }

    function statusInfo(job) {
        const status = effectiveStatus(job);
        if (status === "DA_DONG") return ["Đã đóng", "ended"];
        if (status === "HET_HAN") return ["Hết hạn", "ended"];
        if (status === "DANG_TUYEN") return ["Đang tuyển", "active"];
        if (status === "TAM_DUNG") return ["Tạm dừng", "paused"];
        return ["Chưa xác định", "unknown"];
    }

    function displayDate(value, fallback = "Chưa cập nhật") {
        return window.formatVietnamDate(value, { fallback });
    }

    function displaySalary(job) {
        const text = typeof job.MucLuongHienThi === "string" ? job.MucLuongHienThi.trim() : "";
        if (text) return text;
        const formatAmount = (value) => {
            if (value === null || value === undefined || String(value).trim() === "") return null;
            if (!["number", "string"].includes(typeof value)) return null;
            const amount = Number(value);
            return Number.isFinite(amount) ? amount.toLocaleString("vi-VN", { maximumFractionDigits: 2 }) : null;
        };
        const min = formatAmount(job.MucLuongMin);
        const max = formatAmount(job.MucLuongMax);
        if (min !== null && max !== null) return `${min} - ${max} VNĐ`;
        if (min !== null) return `Từ ${min} VNĐ`;
        if (max !== null) return `Đến ${max} VNĐ`;
        return "Chưa cập nhật";
    }

    function notice(id, message = "", type = "") {
        const element = $(id);
        element.textContent = message;
        element.className = `jobs-notice ${type}`;
        element.hidden = !message;
    }

    function emptyState(title, description, offerCreate = false) {
        const createAction = offerCreate
            ? '<a href="/nha-tuyen-dung/dang-tin-page" class="jobs-button primary">Đăng tin tuyển dụng</a>' : "";
        $("jobsList").innerHTML = `<div class="jobs-state"><h3>${esc(title)}</h3><p>${esc(description)}</p>${createAction}</div>`;
    }

    function syncControls() {
        const unavailable = !company || loading || busy;
        $("createJobButton").disabled = unavailable;
        $("jobSearch").disabled = unavailable;
        $("statusFilter").disabled = unavailable;
        $("reloadJobsButton").disabled = loading || busy;
        document.querySelectorAll(".jobs-stat, [data-job-action]").forEach((button) => {
            button.disabled = unavailable;
        });
        document.querySelectorAll("[data-candidate-sync]").forEach((button) => {
            const state = candidateSyncState(positiveId(button.dataset.candidateSync));
            button.disabled = unavailable || candidateSessionExpired || suitableCandidateDeniedJobs.has(positiveId(button.dataset.candidateSync)) ||
                ["pending", "unknown"].includes(state?.status);
        });
        $("jobFields").disabled = busy || !company;
        $("saveJobButton").disabled = busy || !company;
        certificates.setDisabled(busy || !company);
        dialog.querySelectorAll("[data-close-dialog]").forEach((button) => { button.disabled = busy; });
        window.VietnamDateInput.refresh(form.elements.HanUngTuyen);
    }

    function resetCompany() {
        company = null;
        jobs = [];
        $("companyName").hidden = true;
        $("permissionNote").hidden = true;
        ["statTotal", "statActive", "statPaused", "statEnded"].forEach((id) => { $(id).textContent = "—"; });
        $("resultsSummary").textContent = "Chưa có danh sách tin tuyển dụng.";
    }

    async function api(url, { method = "GET", body, authenticated = true, syncRequest = false, readRequest = false } = {}) {
        if (readRequest && method !== "GET") throw new Error("Yêu cầu đọc lại chỉ được dùng GET.");
        const headers = {};
        if (authenticated) {
            const accessToken = token();
            if (!accessToken) throw Object.assign(new Error("Vui lòng đăng nhập bằng tài khoản Nhà tuyển dụng."), { status: 401 });
            headers.Authorization = `Bearer ${accessToken}`;
        }
        if (body !== undefined) headers["Content-Type"] = "application/json";
        let response;
        let result;
        let timeout;
        const controller = syncRequest || readRequest ? new AbortController() : null;
        try {
            // A timeout cannot prove that SQL rolled back. Never retry this POST automatically.
            if (controller) timeout = setTimeout(() => controller.abort(), syncRequest ? 120000 : 20000);
            response = await fetch(url, {
                method, headers, cache: "no-store",
                // Never redirect a confirmed per-job POST to a different route/job.
                ...(controller ? { signal: controller.signal, redirect: "error" } : {}),
                ...(body === undefined ? {} : { body: JSON.stringify(body) })
            });
            result = await response.json().catch(() => null);
        } catch {
            throw Object.assign(new Error(syncRequest ? "Chưa xác định được kết quả đồng bộ." : "Không thể kết nối tới hệ thống. Vui lòng thử lại."), { outcomeUnknown: syncRequest });
        } finally {
            if (timeout) clearTimeout(timeout);
        }
        if (!response.ok || result?.success !== true) {
            let message = "Không thể thực hiện thao tác. Vui lòng thử lại sau.";
            if (response.status === 401) message = "Phiên đăng nhập đã hết hạn hoặc không hợp lệ. Vui lòng đăng nhập lại.";
            else if (response.status === 403) message = "Bạn không có quyền thực hiện thao tác này. Hãy kiểm tra vai trò và quyền quản lý tin của mình.";
            else if ([400, 404, 409, 422].includes(response.status) && typeof result?.message === "string") message = result.message;
            // Existing CRUD can return SQL details on 500; never display them.
            throw Object.assign(new Error(message), { status: response.status, code: result?.code, outcomeUnknown: syncRequest &&
                (response.status === 408 || response.status >= 500 || response.ok || !result || typeof result.success !== "boolean"),
                fieldErrors: [400, 422].includes(response.status) ? result?.errors : null });
        }
        return result;
    }

    async function loadPage(successMessage = "") {
        if (loading) return;
        loading = true;
        // A reload starts a new read generation. Late responses cannot restore old data.
        suitableCandidateReadVersion += 1;
        candidateRevalidationPromise = null;
        closeSuitableCandidateAnalysis();
        suitableCandidateStates.clear();
        suitableCandidateDeniedJobs.clear();
        resetCompany();
        syncControls();
        notice("pageMessage");
        $("jobsList").setAttribute("aria-busy", "true");
        emptyState("Đang tải tin tuyển dụng", "Đang xác nhận hồ sơ Nhà tuyển dụng của bạn...");
        try {
            const accessToken = token();
            const onboarding = await api("/nha-tuyen-dung/onboarding-status");
            if (accessToken !== token()) throw new Error("Phiên đăng nhập đã thay đổi. Vui lòng tải lại trang.");
            const status = onboarding.onboarding_status;
            if (!["DA_THUOC_CONG_TY", "CHO_DUYET_THAM_GIA", "CHO_DUYET_XAC_MINH", "CHUA_THUOC_CONG_TY"].includes(status)) {
                throw new Error("Chưa xác định được hồ sơ Nhà tuyển dụng. Vui lòng tải lại.");
            }
            const data = onboarding.data;
            // Pending request IDs are not memberships and never grant company access.
            const isMember = status === "DA_THUOC_CONG_TY";
            const companyId = isMember ? positiveId(data?.CongTyID) : null;
            const recruiterId = positiveId(data?.NhaTuyenDungID);
            if (!recruiterId || (isMember && (!companyId || ![true, false, 0, 1].includes(data.LaQuanTriVien)))) {
                throw new Error("Chưa xác định được hồ sơ và quyền của bạn. Vui lòng tải lại trang.");
            }
            const result = await api("/viec-lam?chi_doc=1", { authenticated: false });
            if (accessToken !== token()) throw new Error("Phiên đăng nhập đã thay đổi. Vui lòng tải lại trang.");
            if (!Array.isArray(result.data)) throw new Error("Danh sách tin tuyển dụng không hợp lệ. Vui lòng tải lại.");
            const requestedJobId = positiveId(new URLSearchParams(window.location.search).get("viec_lam_id"));
            // Existing matching notifications link to the company page. An owner's
            // personal job belongs in My Jobs, without widening the company list.
            if (jobsScope === "company" && companyId !== null && requestedJobId !== null && result.data.some((job) =>
                job && positiveId(job.ViecLamID) === requestedJobId && job.CongTyID === null && positiveId(job.NguoiDangID) === recruiterId
            )) {
                window.location.assign(`/nha-tuyen-dung/viec-lam-cua-toi-page${window.location.search}`);
                return;
            }
            company = { id: companyId, recruiterId, admin: isMember && (data.LaQuanTriVien === true || data.LaQuanTriVien === 1) };
            // Scope the list before statistics, search, rendering, and candidate matching.
            jobs = result.data.filter((job) => job && positiveId(job.ViecLamID) && (
                viewingOwnJobs() ? positiveId(job.NguoiDangID) === recruiterId : positiveId(job.CongTyID) === companyId
            ));
            const candidateSession = `${recruiterId}:${companyId}:${company.admin}:${accessToken}`;
            if (candidateSession !== suitableCandidateSession) {
                suitableCandidateSession = candidateSession;
                suitableCandidateStates.clear();
            }
            candidateSessionExpired = false;
            notice("candidateSessionMessage");
            $("companyName").textContent = companyId === null ? "Nhà tuyển dụng cá nhân" : (data.TenCongTy || "Công ty của bạn");
            $("companyName").hidden = false;
            $("jobsPageTitle").textContent = viewingOwnJobs() ? "Tin của tôi" : "Tin tuyển dụng";
            document.title = `${viewingOwnJobs() ? "Tin của tôi" : "Tin tuyển dụng"} - Hệ thống tuyển dụng`;
            $("jobsBreadcrumb").textContent = `Nhà tuyển dụng / ${viewingOwnJobs() ? "Tin của tôi" : "Tin tuyển dụng"}`;
            $("jobsStats").setAttribute("aria-label", viewingOwnJobs() ? "Thống kê tin do bạn đăng" : "Thống kê tin của công ty");
            $("jobsPageDescription").textContent = viewingOwnJobs()
                ? "Theo dõi tin cá nhân và tin công ty do bạn đăng. Nguồn sở hữu và quyền quản lý được hiển thị riêng cho từng tin."
                : "Theo dõi các vị trí tuyển dụng của công ty bạn. Tin cá nhân được quản lý riêng trong Tin của tôi.";
            $("statTotalDescription").textContent = viewingOwnJobs() ? "Tất cả tin do bạn đăng" : "Tất cả tin của công ty";
            $("permissionNote").textContent = "Tin cá nhân chỉ do người đăng quản lý. Tin công ty do người đăng hoặc quản trị viên còn thuộc đúng công ty quản lý.";
            $("permissionNote").hidden = !jobs.some((job) => !mayManage(job));
            $("statTotal").textContent = jobs.length;
            $("statActive").textContent = jobs.filter((job) => category(job) === "DANG_TUYEN").length;
            $("statPaused").textContent = jobs.filter((job) => category(job) === "TAM_DUNG").length;
            $("statEnded").textContent = jobs.filter((job) => category(job) === "DA_KET_THUC").length;
            renderJobs();
            notice("pageMessage", successMessage, "success");
            // Only read saved suggestions. Opening or reloading this page never runs Matching.
            void Promise.allSettled(jobs.filter((job) => effectiveStatus(job) === "DANG_TUYEN" && mayManage(job))
                .map((job) => loadSuitableCandidates(job.ViecLamID)));
        } catch (error) {
            resetCompany();
            if ([401, 403].includes(error.status)) denyCandidateAccess(null, 401);
            emptyState("Chưa thể hiển thị tin tuyển dụng", "Vui lòng kiểm tra phiên đăng nhập và thử tải lại.");
            notice("pageMessage", (successMessage ? `${successMessage} Tuy nhiên, danh sách chưa được tải lại. ` : "") + error.message, "error");
        } finally {
            loading = false;
            $("jobsList").setAttribute("aria-busy", "false");
            syncControls();
            if (company) openNotificationJobDeepLink();
        }
    }

    function openNotificationJobDeepLink() {
        if (notificationDeepLinkHandled || loading || busy || !company) return;
        const params = new URLSearchParams(window.location.search);
        const jobId = positiveId(params.get("viec_lam_id"));
        if (jobId === null) return;
        notificationDeepLinkHandled = true;
        const job = jobs.find((item) => positiveId(item.ViecLamID) === jobId);
        if (!job) {
            notice("pageMessage", "Tin tuyển dụng trong thông báo không còn tồn tại hoặc không thuộc phạm vi bạn được xem.", "error");
            return;
        }
        $("jobSearch").value = "";
        $("statusFilter").value = "ALL";
        if (positiveId(params.get("ung_vien_id")) !== null && effectiveStatus(job) === "DANG_TUYEN") {
            // Notification links locate the section; only a user click expands its protected details.
            renderJobs();
            document.querySelector(`[data-candidates-for="${jobId}"]`)?.scrollIntoView({ block: "center" });
        } else {
            renderJobs();
            openJobDetailModal(jobId);
        }
    }

    function mayManage(job) {
        if (!company) return false;
        const posterId = positiveId(job.NguoiDangID);
        // Only an explicit NULL means personal ownership; missing IDs fail closed.
        if (job.CongTyID === null) return posterId !== null && posterId === company.recruiterId;
        const companyId = positiveId(job.CongTyID);
        if (company.id === null || companyId !== company.id) return false;
        return company.admin || (posterId !== null && posterId === company.recruiterId);
    }

    function viewingOwnJobs() {
        return jobsScope === "mine" || company?.id === null;
    }

    function ownershipLabel(job) {
        if (job.CongTyID === null) return "Tin cá nhân";
        return positiveId(job.CongTyID) ? `Tin công ty · ${job.TenCongTy || "Chưa cập nhật tên công ty"}` : "Chưa xác định nguồn sở hữu";
    }

    function actionButton(job, action, label, extraClass = "") {
        return `<button type="button" class="jobs-button ${extraClass}" data-job-action="${action}" data-job-id="${positiveId(job.ViecLamID)}">${label}</button>`;
    }

    function candidateState(jobId) {
        const state = suitableCandidateStates.get(jobId);
        const job = jobs.find((item) => positiveId(item.ViecLamID) === jobId);
        return !candidateSessionExpired && job && mayManage(job) && effectiveStatus(job) === "DANG_TUYEN" &&
            state && state.companyId === company?.id && state.recruiterId === company?.recruiterId && state.accessToken === token() ? state : null;
    }

    function currentCandidateRequest(jobId, state) {
        return suitableCandidateStates.get(jobId) === state && state.version === suitableCandidateReadVersion && candidateState(jobId) === state;
    }

    function candidateScore(value) {
        if (value === null || value === undefined || String(value).trim() === "") return null;
        if (!["number", "string"].includes(typeof value)) return null;
        const score = Number(value);
        return Number.isFinite(score) ? `${score.toFixed(2)}%` : null;
    }

    function requiredSkillsAssessment(value) {
        const data = value && typeof value === "object" && !Array.isArray(value) ? value : {};
        const list = (key) => Array.isArray(data[key])
            ? [...new Set(data[key].filter((item) => typeof item === "string").map((item) => item.trim()).filter(Boolean))] : [];
        const count = (key, fallback) => Number.isSafeInteger(data[key]) && data[key] >= 0 ? data[key] : fallback;
        const required = list("KyNangBatBuoc");
        const matched = list("KyNangBatBuocDaDapUng");
        const missing = list("KyNangBatBuocConThieu");
        const status = ["THIEU_KY_NANG", "DAP_UNG_DAY_DU", "KHONG_CO_YEU_CAU_BAT_BUOC"].includes(data.TrangThai)
            ? data.TrangThai : "CHUA_DU_DU_LIEU";
        return {
            status, required, matched, missing,
            totalKnown: Number.isSafeInteger(data.TongKyNangBatBuoc) && data.TongKyNangBatBuoc >= 0,
            total: count("TongKyNangBatBuoc", required.length),
            matchedCount: count("SoKyNangDaDapUng", matched.length),
            missingCount: count("SoKyNangConThieu", missing.length),
            source: typeof data.NguonKyNangBatBuoc === "string" ? data.NguonKyNangBatBuoc : ""
        };
    }

    function renderRequiredSkillsAssessment(value, detailed = false) {
        const assessment = requiredSkillsAssessment(value);
        const unknown = assessment.status === "CHUA_DU_DU_LIEU";
        const missing = assessment.status === "THIEU_KY_NANG";
        const complete = assessment.status === "DAP_UNG_DAY_DU";
        const stateClass = missing ? " is-warning" : complete ? " is-complete" : " is-neutral";
        let summary = "Chưa có đủ dữ liệu để đánh giá kỹ năng bắt buộc.";
        if (missing) summary = `Chưa đáp ứng đủ kỹ năng bắt buộc (${assessment.matchedCount}/${assessment.total})`;
        else if (complete) summary = "Đáp ứng đầy đủ kỹ năng bắt buộc";
        else if (assessment.status === "KHONG_CO_YEU_CAU_BAT_BUOC") summary = "Không có yêu cầu kỹ năng bắt buộc.";
        const remaining = missing && assessment.missing.length
            ? `<p class="jobs-required-skills-missing"><strong>Còn thiếu:</strong> ${esc(assessment.missing.join(", "))}</p>` : "";
        const sourceLabels = {
            VIEC_LAM_KY_NANG: "Kỹ năng bắt buộc NTD khai báo",
            YEU_CAU: "Trích từ yêu cầu ứng viên của NTD"
        };
        const sourceLabel = Object.hasOwn(sourceLabels, assessment.source)
            ? sourceLabels[assessment.source] : "Chưa xác định được nguồn yêu cầu kỹ năng bắt buộc.";
        const skillList = (title, skills, emptyMessage) => `<section class="jobs-analysis-section"><h4>${esc(title)}</h4>${skills.length
            ? `<ul>${skills.map((skill) => `<li>${esc(skill)}</li>`).join("")}</ul>`
            : `<p class="jobs-analysis-empty">${esc(emptyMessage)}</p>`}</section>`;
        const details = detailed ? `<p class="jobs-required-skills-source">${esc(sourceLabel)}</p>
            <dl class="jobs-required-skills-counts">
                <div><dt>Tổng số kỹ năng bắt buộc</dt><dd>${unknown && !assessment.totalKnown ? "Chưa xác định" : assessment.total}</dd></div>
                <div><dt>Đã đáp ứng</dt><dd>${unknown ? "Chưa xác định" : assessment.matchedCount}</dd></div>
                <div><dt>Còn thiếu</dt><dd>${unknown ? "Chưa xác định" : assessment.missingCount}</dd></div>
            </dl>
            <div class="jobs-required-skills-lists">
                ${skillList("Kỹ năng bắt buộc đã đáp ứng", unknown ? [] : assessment.matched, unknown ? "Chưa có đủ dữ liệu để đánh giá." : "Không có kỹ năng trong nhóm này.")}
                ${skillList("Kỹ năng bắt buộc còn thiếu", unknown ? [] : assessment.missing, unknown ? "Chưa có đủ dữ liệu để đánh giá." : "Không có kỹ năng bắt buộc còn thiếu.")}
            </div>
            <p class="jobs-required-skills-note">Đánh giá này đối chiếu yêu cầu tuyển dụng hiện tại với dữ liệu CV hiện tại, độc lập với điểm và kỹ năng tổng hợp JD của Matching đã lưu.</p>` : "";
        return `<section class="jobs-required-skills${stateClass}" aria-label="Đánh giá kỹ năng bắt buộc">
            ${detailed ? '<h4>Đánh giá kỹ năng bắt buộc</h4>' : ""}
            <p class="jobs-required-skills-summary"><span aria-hidden="true">${missing ? "⚠" : complete ? "✓" : "ⓘ"}</span> <strong>${esc(summary)}</strong></p>
            ${remaining}${details}
        </section>`;
    }


    function renderRequiredSkillsList(value) {
        const assessment = requiredSkillsAssessment(value);

        const sourceLabels = {
            VIEC_LAM_KY_NANG: "Kỹ năng do nhà tuyển dụng khai báo",
            YEU_CAU: "Trích từ yêu cầu ứng viên của nhà tuyển dụng"
        };

        const sourceLabel = Object.hasOwn(sourceLabels, assessment.source)
            ? sourceLabels[assessment.source]
            : "";

        const emptyMessage =
            assessment.status === "KHONG_CO_YEU_CAU_BAT_BUOC"
            ? "Không có yêu cầu kỹ năng bắt buộc."
            : "Chưa trích xuất được danh sách kỹ năng yêu cầu.";

        return `<section class="jobs-required-skills is-neutral"
            aria-label="Kỹ năng yêu cầu">
            <h4>Kỹ năng yêu cầu</h4>
            ${sourceLabel
                ? `<p class="jobs-required-skills-source">${esc(sourceLabel)}</p>`
                : ""}
            <div class="jobs-analysis-section">
                ${assessment.required.length
                    ? `<ul>${assessment.required.map(
                        skill => `<li>${esc(skill)}</li>`
                    ).join("")}</ul>`
                    : `<p class="jobs-analysis-empty">${esc(emptyMessage)}</p>`}
            </div>
            ${assessment.required.length
                ? `<p class="jobs-required-skills-note">Danh sách kỹ năng được nhận diện từ yêu cầu tuyển dụng, không đồng nghĩa tất cả kỹ năng đều phải đáp ứng đồng thời.</p>`
                : ""}
        </section>`;
    }

    function suitableCandidateBody(state, jobId) {
        if (candidateSessionExpired) return '<p class="jobs-candidates-message jobs-candidates-error">Vui lòng đăng nhập lại để xem ứng viên phù hợp.</p>';
        if (!state) return '<p class="jobs-candidates-message">Kết quả cần được xác minh lại. Đóng rồi mở danh sách hoặc bấm Tải lại để đọc dữ liệu hiện tại.</p>';
        if (state.status === "loading") {
            return '<p class="jobs-candidates-message"><span class="jobs-candidates-spinner" aria-hidden="true"></span>Đang tải danh sách ứng viên đã lưu...</p>';
        }
        const verified = state.status === "ready" && !state.needsValidation;
        const readNotice = state.status === "revalidating"
            ? '<p class="jobs-candidates-message" role="status">Đang xác minh lại bằng dữ liệu chỉ đọc. Hồ sơ lần đọc trước vẫn được giữ; điểm chưa được xác minh.</p>'
            : state.status === "error" ? `<p class="jobs-candidates-message jobs-candidates-error" role="alert">${esc(state.message)}${state.data.length ? " Hồ sơ dưới đây thuộc lần đọc trước; chưa xác minh được kết quả hiện tại." : ""}</p>` : "";
        const freshnessNotice = state.requiresRecalculation
            ? '<p class="matching-evaluation-notice" role="status">Một số kết quả Matching đã cũ hoặc chưa xác minh; cần tính lại bằng thao tác riêng. Danh sách chỉ hiển thị kết quả hiện tại đủ điều kiện.</p>' : "";
        if (!state.data.length) {
            if (!verified) return readNotice;
            return freshnessNotice + '<p class="jobs-candidates-message">Chưa có gợi ý đã lưu đủ điều kiện hiển thị. Hồ sơ mới hoặc nội dung vừa thay đổi có thể cần được đánh giá lại.</p>';
        }
        // Preserve the backend's filtering and order; only format its returned data.
        return `${readNotice}${freshnessNotice}<ul class="jobs-candidate-list">${state.data.map((storedCandidate) => {
            const candidate = verified ? storedCandidate : { ...storedCandidate,
                MatchingFreshness: "UNKNOWN", MatchingNeedsRecalculation: true };
            const candidateId = positiveId(candidate.UngVienPhuHopID);
            const currentMatching = window.MatchingDisplay.isCurrent(candidate);
            const priority = currentMatching && candidate.LaUuTien95 === true;
            // Only the candidate's GET-provided province is authoritative here.
            const desiredLocation = typeof candidate.DiaDiemLamViecMongMuon === "string"
                && candidate.DiaDiemLamViecMongMuon.trim()
                ? candidate.DiaDiemLamViecMongMuon.trim() : "Chưa cập nhật";
            const details = [
                ["Kỹ năng tổng hợp JD", candidate.DiemKyNang],
                ["Kinh nghiệm", candidate.DiemKinhNghiem],
                ["Học vấn", candidate.DiemHocVan]
            ].map(([label, value]) => {
                const score = currentMatching ? candidateScore(value) : null;
                return score === null ? "" : `<span>${label} ${esc(score)}</span>`;
            }).filter(Boolean).join("");
            return `<li class="jobs-candidate-card${priority ? " is-priority" : ""}">
                <div class="jobs-candidate-main">
                    <div class="jobs-candidate-info">
                        <h5>${esc(candidate.HoTen || "Ứng viên")}</h5>
                        <p>${esc(candidate.TieuDeCV || "CV chưa có tiêu đề")}</p>
                        <p>Địa điểm làm việc mong muốn: ${esc(desiredLocation)}</p>
                    </div>
                    <strong class="jobs-candidate-score" aria-label="Độ phù hợp tổng thể">${esc(window.MatchingDisplay.score(candidate, candidate.DiemPhuHop, candidateScore))}</strong>
                </div>
                <div class="jobs-candidate-footer">
                    <span class="jobs-candidate-badge${priority ? " high" : ""}">${!currentMatching ? "Chưa xác minh kết quả hiện tại" : priority ? "Matching rất cao" : "Đạt ngưỡng gợi ý"}</span>
                    ${details ? `<div class="jobs-candidate-details">${details}</div>` : ""}
                </div>
                ${window.MatchingDisplay.noticeHtml(candidate)}
                ${requiredSkillsAssessment(candidate.DanhGiaKyNangBatBuoc).status === "CHUA_DU_DU_LIEU"
                    ? ""
                    : renderRequiredSkillsAssessment(candidate.DanhGiaKyNangBatBuoc)}
                ${candidateId ? `<div class="jobs-candidate-actions" aria-label="Thao tác với ứng viên">
                    <button type="button" class="jobs-button" data-candidate-action="view-cv" data-suitable-candidate-id="${candidateId}"${!verified || candidateCVRequests.has(candidateId) ? " disabled" : ""}>${candidateCVRequests.has(candidateId) ? "Đang mở CV..." : "Xem CV"}</button>
                    <button type="button" class="jobs-button" data-candidate-action="analyse-cv" data-suitable-candidate-id="${candidateId}" aria-haspopup="dialog" aria-controls="suitableCandidateAnalysisDialog"${verified ? "" : " disabled"}>Phân tích CV</button>
                    <button type="button" class="jobs-button" data-candidate-action="message" data-suitable-candidate-id="${candidateId}" aria-busy="${candidateChatRequests.has(candidateId)}"${!verified || candidateChatRequests.has(candidateId) ? " disabled" : ""}>${candidateChatRequests.has(candidateId) ? "Đang mở chat..." : "Nhắn tin"}</button>
                </div>` : ""}
            </li>`;
        }).join("")}</ul>
            <div class="jobs-candidates-footer">
                <button type="button" class="jobs-candidates-collapse" data-candidate-toggle="${jobId}" aria-controls="suitable-candidates-body-${jobId}" aria-label="Thu gọn danh sách ứng viên phù hợp">Thu gọn <span aria-hidden="true">▲</span></button>
            </div>`;
    }

    function suitableCandidateSection(jobId) {
        const state = candidateState(jobId);
        const expanded = expandedSuitableCandidateJobs.has(jobId);
        return `<section class="jobs-candidates" data-candidates-for="${jobId}" aria-label="Ứng viên phù hợp" aria-busy="${!candidateSessionExpired && (!state || state.status === "loading")}">
            <h4 class="jobs-candidates-heading">
                <button type="button" class="jobs-candidates-toggle" data-candidate-toggle="${jobId}" aria-expanded="${expanded}" aria-controls="suitable-candidates-body-${jobId}">
                    <span>Ứng viên phù hợp</span>
                    <span class="jobs-candidates-summary">
                        <span class="jobs-candidates-count" data-candidate-count>${state?.status === "ready" ? `${state.data.length} ứng viên` : ""}</span>
                        <span class="jobs-candidates-chevron" data-candidate-chevron aria-hidden="true">${expanded ? "▲" : "▼"}</span>
                    </span>
                </button>
            </h4>
            <div data-candidate-sync-controls>${candidateSyncControls(jobId)}</div>
            <div id="suitable-candidates-body-${jobId}" class="jobs-candidates-body" data-candidate-body role="status" aria-live="polite"${expanded ? "" : " hidden"}>${suitableCandidateBody(state, jobId)}</div>
        </section>`;
    }

    function toggleSuitableCandidates(value) {
        const jobId = positiveId(value);
        if (!jobId) return;
        const section = document.querySelector(`[data-candidates-for="${jobId}"]`);
        if (!section) return;
        const button = section.querySelector("[data-candidate-toggle]");
        const body = section.querySelector("[data-candidate-body]");
        const chevron = section.querySelector("[data-candidate-chevron]");
        if (!button || !body || !chevron) return;

        const expanded = !expandedSuitableCandidateJobs.has(jobId);
        if (expanded) expandedSuitableCandidateJobs.add(jobId);
        else expandedSuitableCandidateJobs.delete(jobId);
        button.setAttribute("aria-expanded", String(expanded));
        body.hidden = !expanded;
        chevron.textContent = expanded ? "▲" : "▼";
        if (expanded) void loadSuitableCandidates(jobId);
    }

    function updateSuitableCandidates(jobId) {
        const state = candidateState(jobId);
        const job = jobs.find((item) => positiveId(item.ViecLamID) === jobId);
        // Resolve the current DOM after filters/reloads, never retain a stale card.
        const section = document.querySelector(`[data-candidates-for="${jobId}"]`);
        if (!section) return;
        const body = section.querySelector("[data-candidate-body]");
        const count = section.querySelector("[data-candidate-count]");
        if (!body || !count) return;
        if (!state || !job || effectiveStatus(job) !== "DANG_TUYEN") {
            body.innerHTML = '<p class="jobs-candidates-message">Không thể xác minh danh sách hiện tại; tin hoặc quyền truy cập cần được kiểm tra lại.</p>';
            count.textContent = "";
            return;
        }
        section.setAttribute("aria-busy", String(["loading", "revalidating"].includes(state.status)));
        count.textContent = state.status === "ready" ? `${state.data.length} ứng viên` :
            state.data.length ? `${state.data.length} hồ sơ đã đọc · chưa xác minh lại` : "";
        const html = suitableCandidateBody(state, jobId);
        if (body.__candidateHTML === html) return;
        const scrollTop = body.scrollTop, scrollLeft = body.scrollLeft;
        const pageX = window.scrollX, pageY = window.scrollY;
        body.innerHTML = html;
        body.__candidateHTML = html;
        body.scrollTop = scrollTop; body.scrollLeft = scrollLeft;
        if (Number.isFinite(pageX) && Number.isFinite(pageY) && typeof window.scrollTo === "function") {
            window.scrollTo({ left: pageX, top: pageY, behavior: "instant" });
        }
    }

    function candidateSyncKey(jobId) {
        return `${company?.recruiterId}:${company?.id}:${token()}:${jobId}`;
    }

    function candidateSyncState(jobId) {
        return suitableCandidateSyncStates.get(candidateSyncKey(jobId));
    }

    function candidateSyncControls(jobId) {
        const state = candidateSyncState(jobId);
        const blocked = candidateSessionExpired || suitableCandidateDeniedJobs.has(jobId);
        const pending = state?.status === "pending";
        const unknown = state?.status === "unknown";
        const message = state?.message || "Chỉ đồng bộ khi bạn muốn kiểm tra và cập nhật kết quả Matching cho tin này.";
        return `<div class="jobs-candidates-sync">
            <button type="button" class="jobs-button" data-candidate-sync="${jobId}" aria-busy="${pending}"${loading || busy || blocked || pending || unknown ? " disabled" : ""}>${pending ? "Đang đồng bộ..." : "Đồng bộ ứng viên"}</button>
            <p class="jobs-candidates-sync-message${["error", "unknown"].includes(state?.status) ? " is-error" : state?.status === "success" ? " is-success" : ""}" data-candidate-sync-status="${state?.status || "idle"}" role="status" aria-live="polite">${esc(message)}</p>
        </div>`;
    }

    function updateCandidateSyncControls(jobId) {
        const section = document.querySelector(`[data-candidates-for="${jobId}"]`);
        const controls = section?.querySelector("[data-candidate-sync-controls]");
        if (controls) controls.innerHTML = candidateSyncControls(jobId);
    }

    function denyCandidateAccess(jobId, status) {
        if (status === 401) {
            candidateSessionExpired = true;
            suitableCandidateStates.clear();
            expandedSuitableCandidateJobs.clear();
            candidateRevalidationPromise = null;
            notice("candidateSessionMessage", "Phiên đăng nhập đã hết hạn hoặc không hợp lệ. Vui lòng đăng nhập lại.", "error");
        } else {
            suitableCandidateDeniedJobs.add(jobId);
            suitableCandidateStates.set(jobId, {
                status: "error", data: [], message: "Bạn không có quyền xem danh sách ứng viên của tin này.",
                version: suitableCandidateReadVersion, companyId: company?.id,
                recruiterId: company?.recruiterId, accessToken: token()
            });
        }
        // Any already-open protected analysis must also stop displaying its data.
        candidateAnalysisState = null;
        candidateAnalysisVersion += 1;
        if (candidateAnalysisDialog.open) candidateAnalysisDialog.close();
        $("suitableCandidateAnalysisContent").innerHTML = "";
        renderJobs();
    }

    function checkCandidateSession() {
        if (!company || !suitableCandidateSession) return;
        const current = `${company.recruiterId}:${company.id}:${company.admin}:${token()}`;
        if (current === suitableCandidateSession) return;
        suitableCandidateReadVersion += 1;
        denyCandidateAccess(null, 401);
        notice("candidateSessionMessage", "Phiên đăng nhập đã thay đổi. Vui lòng Tải lại để xác nhận quyền trước khi xem ứng viên.", "error");
    }

    function invalidateCandidateMatching() {
        checkCandidateSession();
        if (!company || candidateSessionExpired) return Promise.resolve();
        if (candidateRevalidationPromise) return candidateRevalidationPromise;
        // Focus is not a business mutation or a reason to discard an open view.
        // Closed accordions revalidate on their next expansion; open ones GET now.
        for (const state of suitableCandidateStates.values()) state.needsValidation = true;
        const reads = [...expandedSuitableCandidateJobs].map((jobId) => {
            updateSuitableCandidates(jobId);
            return loadSuitableCandidates(jobId, { force: true, background: true });
        });
        if (candidateAnalysisDialog.open && candidateAnalysisState) {
            reads.push(refreshSuitableCandidateAnalysis(candidateAnalysisState));
        }
        const pending = Promise.allSettled(reads);
        candidateRevalidationPromise = pending;
        void pending.finally(() => {
            if (candidateRevalidationPromise === pending) candidateRevalidationPromise = null;
        });
        return pending;
    }

    async function syncSuitableCandidates(value) {
        const jobId = positiveId(value);
        const job = jobs.find((item) => positiveId(item.ViecLamID) === jobId);
        if (!jobId || !company || loading || busy || candidateSessionExpired || suitableCandidateDeniedJobs.has(jobId) ||
            !job || !mayManage(job) || effectiveStatus(job) !== "DANG_TUYEN") return;
        const key = candidateSyncKey(jobId);
        if (["pending", "unknown"].includes(suitableCandidateSyncStates.get(key)?.status)) return;
        if (!window.confirm(`Đồng bộ ứng viên cho tin #${jobId}: ${job.TieuDe || "Tin tuyển dụng"}?\n\nThao tác này có thể tạo kết quả Matching, cập nhật gợi ý và gửi thông báo. Chỉ tin này được đồng bộ.`)) return;
        const state = { status: "pending", message: "Đang xử lý đồng bộ. Không gửi lại yêu cầu trong khi chờ kết quả." };
        suitableCandidateSyncStates.set(key, state);
        updateCandidateSyncControls(jobId);
        try {
            const result = await api(`/nha-tuyen-dung/viec-lam/${jobId}/ung-vien-phu-hop/dong-bo`, { method: "POST", syncRequest: true });
            // A successful envelope for another job is not a confirmed outcome for this request.
            if (positiveId(result.ViecLamID) !== jobId || !result.data || typeof result.data !== "object" || Array.isArray(result.data)) {
                throw Object.assign(new Error(), { outcomeUnknown: true });
            }
            state.message = "Đồng bộ đã hoàn thành. Đang tải lại danh sách đã lưu.";
            if (candidateSyncKey(jobId) !== key) return;
            updateCandidateSyncControls(jobId);
            await loadSuitableCandidates(jobId, { force: true });
            if (candidateSyncKey(jobId) !== key) return;
            state.status = "success";
            state.message = candidateState(jobId)?.status === "ready" ? "Đồng bộ hoàn thành; danh sách đã được tải lại." :
                "Đồng bộ đã hoàn thành nhưng chưa tải được danh sách. Dùng Tải lại để chỉ đọc kết quả; không cần đồng bộ lại.";
        } catch (error) {
            state.status = error.outcomeUnknown ? "unknown" : "error";
            state.message = error.outcomeUnknown ? "Chưa xác định được kết quả đồng bộ. Không gửi lại yêu cầu; chỉ Tải lại danh sách và đối chiếu dữ liệu trước khi quyết định tiếp." :
                error.message || "Không thể đồng bộ ứng viên. Danh sách đã đọc vẫn được giữ nguyên.";
            if (candidateSyncKey(jobId) === key && [401, 403].includes(error.status)) denyCandidateAccess(jobId, error.status);
        } finally {
            if (candidateSyncKey(jobId) === key) updateCandidateSyncControls(jobId);
        }
    }

    function loadSuitableCandidates(value, { force = false, background = false } = {}) {
        const jobId = positiveId(value);
        if (!jobId || !company) return Promise.resolve();
        const job = jobs.find((item) => positiveId(item.ViecLamID) === jobId);
        if (candidateSessionExpired || suitableCandidateDeniedJobs.has(jobId) || !job || !mayManage(job) || effectiveStatus(job) !== "DANG_TUYEN") return Promise.resolve();
        const existing = candidateState(jobId);
        if (background && existing?.promise && ["loading", "revalidating"].includes(existing.status)) return existing.promise;
        if (!force && existing && !existing.needsValidation) return existing.promise || Promise.resolve();
        const state = {
            status: existing?.data?.length ? "revalidating" : "loading", data: existing?.data || [],
            requiresRecalculation: existing?.requiresRecalculation === true, needsValidation: true,
            version: suitableCandidateReadVersion,
            companyId: company.id, recruiterId: company.recruiterId, accessToken: token()
        };
        suitableCandidateStates.set(jobId, state);
        updateSuitableCandidates(jobId);
        const run = async () => {
            if (!currentCandidateRequest(jobId, state)) return;
            try {
                const url = `/nha-tuyen-dung/viec-lam/${jobId}/ung-vien-phu-hop`;
                const result = await api(`${url}?nguong=60`, { readRequest: true });
                if (!currentCandidateRequest(jobId, state)) return;
                if (!Array.isArray(result.data) || result.data.some((item) => !item || typeof item !== "object" || Array.isArray(item))) {
                    throw new Error("Danh sách ứng viên không hợp lệ. Vui lòng tải lại trang.");
                }
                if ((result.ViecLamID !== undefined && positiveId(result.ViecLamID) !== jobId) ||
                    result.data.some((item) => item.ViecLamID !== undefined && positiveId(item.ViecLamID) !== jobId)) {
                    throw new Error("Phản hồi không thuộc đúng tin tuyển dụng. Chưa cập nhật danh sách.");
                }
                state.data = result.data;
                state.requiresRecalculation = result.MatchingNeedsRecalculation === true
                    || (Number.isSafeInteger(result.UnverifiedMatchingCount) && result.UnverifiedMatchingCount > 0);
                state.status = "ready";
                state.needsValidation = false;
            } catch (error) {
                if (!currentCandidateRequest(jobId, state)) return;
                state.status = "error";
                if (error.status === 403) {
                    denyCandidateAccess(jobId, 403);
                } else if (error.status === 401) {
                    denyCandidateAccess(jobId, 401);
                } else {
                    state.message = error.message || "Chưa thể tải ứng viên phù hợp. Vui lòng thử lại sau.";
                }
            } finally {
                if (candidateState(jobId) === state) updateSuitableCandidates(jobId);
                updateCandidateSyncControls(jobId);
            }
        };
        state.promise = run();
        return state.promise;
    }

    function jobCard(job) {
        const status = effectiveStatus(job);
        const [label, badgeClass] = statusInfo(job);
        let actions = "";
        if (mayManage(job)) {
            actions += actionButton(job, "edit", "Sửa");
            if (status === "DANG_TUYEN") actions += actionButton(job, "pause", "Tạm dừng");
            if (status === "TAM_DUNG" && !expired(job)) actions += actionButton(job, "reopen", "Mở lại", "primary");
            if (["DANG_TUYEN", "TAM_DUNG"].includes(status)) actions += actionButton(job, "close", "Đóng tin");
            // Backend permits editing/deleting terminal jobs, but no status transition.
            actions += actionButton(job, "delete", "Xóa", "danger");
        }
        let deadlineNote = "";
        if (["DA_DONG", "HET_HAN"].includes(status)) {
            deadlineNote = "Tin đã kết thúc, không thể mở lại.";
        }
        const details = [
            ["Ngành nghề", job.TenNganh || "Chưa cập nhật"],
            ["Địa điểm", job.DiaDiem || "Chưa cập nhật"],
            ["Hình thức", workTypes[job.HinhThucLamViec] || job.HinhThucLamViec || "Chưa cập nhật"],
            ["Mức lương", displaySalary(job)],
            ["Số lượng tuyển", job.SoLuongTuyen ?? "Chưa cập nhật"],
            ["Ngày đăng", displayDate(job.NgayDang)],
            ["Hạn ứng tuyển", displayDate(job.HanUngTuyen, "Không giới hạn")]
        ];
        const candidates = status === "DANG_TUYEN" && mayManage(job) ? suitableCandidateSection(positiveId(job.ViecLamID)) : "";
        return `<article class="jobs-card">
            <div class="jobs-card-top">
                <div class="jobs-card-title"><small>TIN #${positiveId(job.ViecLamID)}</small><h3><button type="button" class="jobs-title-button" data-job-detail="${positiveId(job.ViecLamID)}" aria-haspopup="dialog" aria-controls="jobDetailDialog">${esc(job.TieuDe || "Chưa có tiêu đề")}</button></h3><span class="jobs-ownership${job.CongTyID === null ? " personal" : ""}">${esc(ownershipLabel(job))}</span></div>
                <span class="jobs-badge ${badgeClass}">${label}</span>
            </div>
            <dl class="jobs-meta">${details.map(([name, value]) => `<div><dt>${name}</dt><dd>${esc(value)}</dd></div>`).join("")}</dl>
            <div class="jobs-card-bottom">
                <p class="jobs-deadline-note">${esc(deadlineNote || (actions ? "" : "Bạn có thể xem tin này; quyền quản lý phụ thuộc người đăng và tư cách thành viên công ty hiện tại."))}</p>
                <div class="jobs-actions" aria-label="Thao tác với tin tuyển dụng">${actions}</div>
            </div>${candidates}
        </article>`;
    }

    function renderJobs() {
        if (!company) return;
        const search = normalize($("jobSearch").value);
        const filter = $("statusFilter").value;
        document.querySelectorAll(".jobs-stat").forEach((button) => {
            const selected = button.dataset.filter === filter;
            button.classList.toggle("is-selected", selected);
            button.setAttribute("aria-pressed", String(selected));
        });
        const visibleJobs = jobs.filter((job) => (
            (filter === "ALL" || category(job) === filter) &&
            normalize([job.TieuDe, job.TenNganh, job.DiaDiem, workTypes[job.HinhThucLamViec]].join(" ")).includes(search)
        ));
        $("resultsSummary").textContent = `Hiển thị ${visibleJobs.length} / ${jobs.length} ${viewingOwnJobs() ? "tin do bạn đăng" : "tin của công ty"}`;
        if (!jobs.length && viewingOwnJobs()) emptyState("Bạn chưa đăng tin tuyển dụng nào.", "Đăng tin đầu tiên để bắt đầu tuyển dụng.", true);
        else if (!jobs.length) emptyState("Chưa có tin tuyển dụng", "Đăng tin đầu tiên để bắt đầu tuyển dụng cho công ty.");
        else if (!visibleJobs.length) emptyState("Không tìm thấy tin phù hợp", "Thử từ khóa khác hoặc chọn tất cả trạng thái.");
        else $("jobsList").innerHTML = visibleJobs.map(jobCard).join("");
        syncControls();
    }

    function jobDetailText(value) {
        const text = String(value ?? "").trim();
        return text || "Chưa cập nhật";
    }

    function openJobDetailModal(viecLamId) {
        if (!company || loading || busy || dialog.open || detailDialog.open || candidateAnalysisDialog.open) return;
        const id = positiveId(viecLamId);
        const job = id && jobs.find((item) => positiveId(item.ViecLamID) === id);
        if (!job) return;

        const [label, badgeClass] = statusInfo(job);
        const experience = jobDetailText(job.KinhNghiemToiThieu);
        const details = [
            ["Ngành nghề", jobDetailText(job.TenNganh)],
            ["Địa điểm", jobDetailText(job.DiaDiem)],
            ["Hình thức", workTypes[job.HinhThucLamViec] || jobDetailText(job.HinhThucLamViec)],
            ["Mức lương", displaySalary(job)],
            ["Kinh nghiệm", experience === "Chưa cập nhật" ? experience : `${experience} năm`],
            ["Trình độ", jobDetailText(job.TrinhDoToiThieu)],
            ["Số lượng tuyển", jobDetailText(job.SoLuongTuyen)],
            ["Hạn ứng tuyển", displayDate(job.HanUngTuyen)]
        ];
        const requirements = window.RecruiterJobCertificates.splitRequirements(job.YeuCau);
        const sections = [
            ["Mô tả công việc", job.MoTa],
            ["Yêu cầu ứng viên", requirements.text],
            ["Quyền lợi", job.QuyenLoi]
        ];
        $("jobDetailContent").innerHTML = `
            <div class="jobs-detail-heading">
                <h3>${esc(jobDetailText(job.TieuDe))}</h3>
                <span class="jobs-badge ${badgeClass}">${label}</span>
            </div>
            <p class="jobs-detail-company">${esc(ownershipLabel(job))}</p>
            <p class="jobs-detail-posted">Ngày đăng: ${esc(displayDate(job.NgayDang))}</p>
            <dl class="jobs-meta jobs-detail-meta">${details.map(([name, value]) => `<div><dt>${name}</dt><dd>${esc(value)}</dd></div>`).join("")}</dl>
            ${sections.map(([title, value]) => `<section class="jobs-detail-section"><h4>${title}</h4><p>${esc(jobDetailText(value))}</p></section>`).join("")}
            <section class="jobs-detail-section"><h4>Chứng chỉ yêu cầu</h4>${requirements.certificates.length
                ? `<ul>${requirements.certificates.map((name) => `<li>${esc(name)}</li>`).join("")}</ul>`
                : "<p>Không yêu cầu chứng chỉ riêng.</p>"}</section>`;

        detailDialog.showModal();
        detailPreviousBodyOverflow = document.body.style.overflow;
        document.body.style.overflow = "hidden";
    }

    function closeJobDetailModal() {
        if (detailDialog.open) detailDialog.close();
    }

    function selectedSuitableCandidate(value) {
        const id = positiveId(value);
        if (!id || !company) return null;
        for (const job of jobs) {
            if (effectiveStatus(job) !== "DANG_TUYEN") continue;
            const state = candidateState(positiveId(job.ViecLamID));
            const candidate = state?.status === "ready" && !state.needsValidation &&
                state.data.find((item) => positiveId(item.UngVienPhuHopID) === id);
            if (candidate) return candidate;
        }
        return null;
    }

    async function openSuitableCandidateConversation(value) {
        const id = positiveId(value);
        if (!selectedSuitableCandidate(id) || loading || busy || candidateChatRequests.has(id)) return;
        const accessToken = token();
        candidateChatRequests.add(id);
        document.querySelectorAll(`[data-candidate-action="message"][data-suitable-candidate-id="${id}"]`).forEach((button) => {
            button.disabled = true;
            button.setAttribute("aria-busy", "true");
            button.textContent = "Đang mở chat...";
        });
        notice("pageMessage");
        let navigating = false;
        try {
            const result = await api(`/nha-tuyen-dung/ung-vien-phu-hop/${id}/cuoc-tro-chuyen`, { method: "POST" });
            if (accessToken !== token()) throw new Error("Phiên đăng nhập đã thay đổi. Vui lòng tải lại trang.");
            const conversationId = positiveId(result.data?.CuocTroChuyenID);
            if (!conversationId) throw new Error("Không nhận được cuộc trò chuyện hợp lệ. Vui lòng thử lại.");
            window.location.assign(`/nha-tuyen-dung/tin-nhan-page?cuoc_tro_chuyen_id=${conversationId}`);
            navigating = true;
        } catch (error) {
            notice("pageMessage", error.message || "Không thể mở cuộc trò chuyện. Vui lòng thử lại.", "error");
        } finally {
            if (!navigating) {
                candidateChatRequests.delete(id);
                document.querySelectorAll(`[data-candidate-action="message"][data-suitable-candidate-id="${id}"]`).forEach((button) => {
                    button.disabled = false;
                    button.setAttribute("aria-busy", "false");
                    button.textContent = "Nhắn tin";
                });
            }
        }
    }

    function trackCandidateCVTab(url, tab) {
        candidateCVTabs.set(url, tab);
        if (candidateCVTabTimer !== null) return;
        // Keep the URL usable while the PDF tab is open, including its download button.
        candidateCVTabTimer = window.setInterval(() => {
            for (const [blobURL, pdfTab] of candidateCVTabs) {
                if (pdfTab.closed) {
                    URL.revokeObjectURL(blobURL);
                    candidateCVTabs.delete(blobURL);
                }
            }
            if (!candidateCVTabs.size) {
                window.clearInterval(candidateCVTabTimer);
                candidateCVTabTimer = null;
            }
        }, 5000);
    }

    async function viewSuitableCandidateCV(value) {
        const id = positiveId(value);
        if (!selectedSuitableCandidate(id) || loading || busy || candidateCVRequests.has(id)) return;
        const accessToken = token();
        if (!accessToken) {
            notice("pageMessage", "Vui lòng đăng nhập lại để xem CV ứng viên.", "error");
            return;
        }
        // Open synchronously from the click; never place a Bearer token in a URL.
        const tab = window.open("", "_blank");
        if (!tab) {
            notice("pageMessage", "Vui lòng cho phép mở tab mới để xem CV ứng viên.", "error");
            return;
        }
        tab.opener = null;
        tab.document.title = "Đang mở CV ứng viên";
        tab.document.body.textContent = "Đang tải CV ứng viên...";
        candidateCVRequests.add(id);
        document.querySelectorAll(`[data-candidate-action="view-cv"][data-suitable-candidate-id="${id}"]`).forEach((button) => {
            button.disabled = true;
            button.textContent = "Đang mở CV...";
        });
        let blobURL = null;
        try {
            const response = await fetch(`/nha-tuyen-dung/ung-vien-phu-hop/${id}/cv`, {
                headers: { Authorization: `Bearer ${accessToken}` }, cache: "no-store"
            });
            if (!response.ok) {
                const result = await response.json().catch(() => null);
                const fallback = response.status === 401 ? "Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại." : "Không thể mở CV ứng viên. Vui lòng thử lại.";
                throw new Error([400, 403, 404, 409].includes(response.status) && typeof result?.message === "string" ? result.message : fallback);
            }
            if (accessToken !== token()) throw new Error("Phiên đăng nhập đã thay đổi. Vui lòng tải lại trang.");
            const blob = await response.blob();
            if (!blob.size || blob.type.split(";")[0].toLowerCase() !== "application/pdf") {
                throw new Error("Không nhận được tệp PDF hợp lệ từ hệ thống.");
            }
            if (accessToken !== token()) throw new Error("Phiên đăng nhập đã thay đổi. Vui lòng tải lại trang.");
            if (tab.closed) return;
            blobURL = URL.createObjectURL(blob);
            tab.location.replace(blobURL);
            trackCandidateCVTab(blobURL, tab);
        } catch (error) {
            if (blobURL) URL.revokeObjectURL(blobURL);
            if (!tab.closed) tab.close();
            notice("pageMessage", error instanceof TypeError ? "Không thể kết nối tới hệ thống. Vui lòng thử lại." : (error.message || "Không thể mở CV ứng viên."), "error");
        } finally {
            candidateCVRequests.delete(id);
            document.querySelectorAll(`[data-candidate-action="view-cv"][data-suitable-candidate-id="${id}"]`).forEach((button) => {
                button.disabled = !selectedSuitableCandidate(id);
                button.textContent = "Xem CV";
            });
        }
    }

    function analysisListItems(value, depth = 0) {
        if (depth > 3 || value === null || value === undefined) return [];
        if (typeof value === "string") {
            const text = value.trim();
            if (!text) return [];
            if (/^[\[{]/.test(text)) {
                try { return analysisListItems(JSON.parse(text), depth + 1); }
                catch { return []; }
            }
            return [text];
        }
        if (typeof value === "number") return Number.isFinite(value) ? [String(value)] : [];
        if (Array.isArray(value)) return value.flatMap((item) => analysisListItems(item, depth + 1));
        if (typeof value !== "object") return [];
        if (Object.hasOwn(value, "BatBuoc") || Object.hasOwn(value, "UuTien")) {
            return [["Bắt buộc", value.BatBuoc], ["Ưu tiên", value.UuTien]]
                .flatMap(([label, items]) => analysisListItems(items, depth + 1).map((item) => `${label}: ${item}`));
        }
        const fields = [
            ["TenTruong", "Trường"], ["Truong", "Trường"], ["ChuyenNganh", "Chuyên ngành"],
            ["TrinhDo", "Trình độ"], ["BangCap", "Bằng cấp"], ["GPA", "GPA"],
            ["XepLoai", "Xếp loại"], ["ThoiGian", "Thời gian"], ["Ten", ""],
            ["TenKyNang", ""], ["KyNang", ""], ["TenChungChi", ""],
            ["ChungChi", ""], ["NgonNgu", ""], ["TenNgoaiNgu", ""],
            ["TrinhDoNgoaiNgu", "Trình độ"], ["ChucDanh", ""], ["CongTy", "Công ty"],
            ["MoTa", ""]
        ];
        const parts = fields.flatMap(([key, label]) => {
            const field = value[key];
            if (!["string", "number"].includes(typeof field) || !String(field).trim()) return [];
            return [`${label ? `${label}: ` : ""}${String(field).trim()}`];
        });
        return parts.length ? [parts.join(" · ")] : [];
    }

    function analysisSection(title, value, omitRequiredPrefix = false) {
        const items = analysisListItems(value).map((item) =>
            omitRequiredPrefix ? item.replace(/^Bắt buộc:\s*/, "") : item
        );
        return `<section class="jobs-analysis-section"><h4>${esc(title)}</h4>${items.length
            ? `<ul>${items.map((item) => `<li>${esc(item)}</li>`).join("")}</ul>`
            : '<p class="jobs-analysis-empty">Chưa có dữ liệu</p>'}</section>`;
    }

    function renderSuitableCandidateAnalysis(data) {
        const result = data.KetQua && typeof data.KetQua === "object" && !Array.isArray(data.KetQua) ? data.KetQua : {};
        const matching = data.Matching && typeof data.Matching === "object" ? data.Matching : {};
        const years = data.SoNamKinhNghiem ?? result.KinhNghiemNam;
        const yearsText = years === null || years === undefined || String(years).trim() === "" ? "Chưa có dữ liệu" : `${years} năm`;
        const skills = Object.hasOwn(result, "KyNangHienThi") ? result.KyNangHienThi : result.KyNang;
        const certificates = Object.hasOwn(result, "ChungChiHienThi") ? result.ChungChiHienThi : result.ChungChi;
        const details = [
            ["Số năm kinh nghiệm", yearsText],
            ["Thời gian phân tích", window.formatVietnamDateTime(data.ThoiGianPhanTich, { fallback: "Chưa có dữ liệu" })]
        ];
        const fiveCriteria = window.MatchingDisplay.isFiveCriteria(matching);
        const skillLabel = fiveCriteria ? "Kỹ năng bắt buộc" : "Kỹ năng tổng hợp JD";
        const scores = [[skillLabel, "KyNang", matching.DiemKyNang], ["Kinh nghiệm", "KinhNghiem", matching.DiemKinhNghiem],
            ["Ngành nghề", "NganhNghe", matching.DiemNganhNghe], ["Học vấn", "HocVan", matching.DiemHocVan],
            ["Chứng chỉ", "ChungChi", matching.DiemChungChi]];
        return `<div class="jobs-analysis-summary">
                <div><h3>${esc(data.HoTen || "Ứng viên")}</h3><p>${esc(data.TieuDeCV || "CV chưa có tiêu đề")}</p><p>Tin tuyển dụng: ${esc(data.TieuDeViecLam || "Chưa cập nhật")}</p></div>
                <div class="jobs-analysis-total"><span>Độ phù hợp tổng</span><strong data-analysis-score>${esc(window.MatchingDisplay.score(matching, matching.DiemPhuHop, candidateScore))}</strong></div>
            </div>
            <div class="jobs-analysis-scores">${scores.map(([label, key, value]) => {
                const component = window.MatchingDisplay.component(matching, key, value, candidateScore);
                return `<div><span>${label}</span><strong data-analysis-score>${esc(component.value)}</strong>${component.message ? `<small>${esc(component.message)}</small>` : ""}</div>`;
            }).join("")}</div>
            ${window.MatchingDisplay.policyHtml(matching, candidateScore)}
            ${window.MatchingDisplay.noticeHtml(matching)}
            ${renderRequiredSkillsList(data.DanhGiaKyNangBatBuoc)}
            <dl class="jobs-meta jobs-detail-meta">${details.map(([label, value]) => `<div><dt>${label}</dt><dd>${esc(value)}</dd></div>`).join("")}</dl>
            <div class="jobs-analysis-sections">
                ${analysisSection("Kỹ năng", skills)}
                ${analysisSection("Kinh nghiệm", result.KinhNghiem ?? [yearsText])}
                ${analysisSection("Học vấn", result.HocVan)}
                ${analysisSection("Chứng chỉ", certificates)}
                ${analysisSection("Ngoại ngữ", result.NgoaiNgu ?? result.NgonNgu)}
                ${analysisSection(`${skillLabel} phù hợp`, window.MatchingDisplay.scoringSkills(matching, matching.KyNangPhuHopJSON), true)}
                ${analysisSection(`${skillLabel} còn thiếu`, window.MatchingDisplay.scoringSkills(matching, matching.KyNangThieuJSON), true)}
            </div>`;
    }

    async function openSuitableCandidateAnalysis(value) {
        const id = positiveId(value);
        if (!selectedSuitableCandidate(id) || loading || busy || dialog.open || detailDialog.open || candidateAnalysisDialog.open) return;
        const job = jobs.find((item) => candidateState(positiveId(item.ViecLamID))?.data.some(
            (candidate) => positiveId(candidate.UngVienPhuHopID) === id));
        if (!job) return;
        const content = $("suitableCandidateAnalysisContent");
        content.setAttribute("aria-busy", "true");
        content.innerHTML = '<p class="jobs-candidates-message"><span class="jobs-candidates-spinner" aria-hidden="true"></span>Đang tải kết quả phân tích CV...</p>';
        candidateAnalysisDialog.showModal();
        analysisPreviousBodyOverflow = document.body.style.overflow;
        document.body.style.overflow = "hidden";
        const state = { id, jobId: positiveId(job.ViecLamID), accessToken: token(),
            companyId: company.id, recruiterId: company.recruiterId, version: ++candidateAnalysisVersion,
            data: null, html: null, verification: "pending", promise: null };
        candidateAnalysisState = state;
        await refreshSuitableCandidateAnalysis(state);
    }

    function currentCandidateAnalysis(state) {
        const job = jobs.find((item) => positiveId(item.ViecLamID) === state.jobId);
        return candidateAnalysisState === state && state.version === candidateAnalysisVersion &&
            candidateAnalysisDialog.open && !candidateSessionExpired && state.accessToken === token() &&
            state.companyId === company?.id && state.recruiterId === company?.recruiterId &&
            job && mayManage(job);
    }

    function analysisReadNotice(state, message, type = "") {
        const scrollTop = candidateAnalysisDialog.scrollTop;
        notice("suitableCandidateAnalysisStatus", message, type);
        const content = $("suitableCandidateAnalysisContent");
        content.querySelectorAll("[data-analysis-score]").forEach((element) => {
            if (state.verification === "current") {
                if (element.dataset.verifiedScore !== undefined) {
                    element.textContent = element.dataset.verifiedScore;
                    delete element.dataset.verifiedScore;
                }
            } else {
                if (element.dataset.verifiedScore === undefined) element.dataset.verifiedScore = element.textContent;
                element.textContent = state.verification === "pending" ? "Đang xác minh" : "Chưa xác minh";
            }
        });
        candidateAnalysisDialog.querySelectorAll("[data-reload-candidate-analysis]").forEach((button) => {
            button.disabled = state.verification === "pending";
        });
        candidateAnalysisDialog.scrollTop = scrollTop;
    }

    function refreshSuitableCandidateAnalysis(state) {
        if (!currentCandidateAnalysis(state)) return Promise.resolve();
        if (state.promise) return state.promise;
        const content = $("suitableCandidateAnalysisContent");
        const current = () => currentCandidateAnalysis(state);
        state.verification = "pending";
        content.setAttribute("aria-busy", "true");
        analysisReadNotice(state, "Đang xác minh dữ liệu hiện tại bằng GET; không chạy lại phân tích hoặc Matching.");
        const run = async () => {
        try {
            const response = await api(`/nha-tuyen-dung/ung-vien-phu-hop/${state.id}/phan-tich-cv`, { readRequest: true });
            if (!current()) return;
            if (!response.data || typeof response.data !== "object" || Array.isArray(response.data)) throw new Error("Kết quả phân tích CV không hợp lệ.");
            const data = response.data;
            if ((data.UngVienPhuHopID !== undefined && positiveId(data.UngVienPhuHopID) !== state.id) ||
                (data.ViecLamID !== undefined && positiveId(data.ViecLamID) !== state.jobId)) {
                throw new Error("Phản hồi không thuộc hồ sơ đang xem. Chưa xác minh được dữ liệu.");
            }
            const html = renderSuitableCandidateAnalysis(data);
            const changed = state.html !== null && state.html !== html;
            const scrollTop = candidateAnalysisDialog.scrollTop, contentScroll = content.scrollTop;
            if (state.html !== html) content.innerHTML = html;
            state.data = data; state.html = html;
            state.verification = window.MatchingDisplay.isCurrent(data.Matching) ? "current" : "stale";
            analysisReadNotice(state, state.verification !== "current"
                ? "Kết quả đã cũ hoặc chưa xác minh; cần cập nhật Matching bằng thao tác riêng. Không dùng điểm cũ như kết quả hiện tại."
                : changed ? "Dữ liệu đã thay đổi; đang hiển thị kết quả vừa xác minh từ hệ thống." : "",
                state.verification === "current" ? "" : "error");
            candidateAnalysisDialog.scrollTop = scrollTop; content.scrollTop = contentScroll;
        } catch (error) {
            if (!current()) return;
            if ([401, 403].includes(error.status)) {
                denyCandidateAccess(state.jobId, error.status);
                return;
            }
            state.verification = error.status === 409 ? "stale" : "error";
            if (!state.data || [404, 409].includes(error.status)) {
                content.innerHTML = '<p class="jobs-analysis-empty">Không hiển thị dữ liệu cũ như kết quả hiện tại. Bạn có thể đóng cửa sổ hoặc đọc lại sau khi dữ liệu được cập nhật.</p>';
                state.html = null;
            }
            analysisReadNotice(state, error.status === 409
                ? "Kết quả Matching đã cũ hoặc cần tính lại. Việc quay lại tab chỉ đọc dữ liệu, không tự đồng bộ."
                : `${error.message || "Không thể tải kết quả phân tích CV."} Chưa xác minh được dữ liệu hiện tại; đây không phải kết quả rỗng.`, "error");
        } finally {
            if (current()) content.setAttribute("aria-busy", "false");
        }
        };
        const pending = run();
        state.promise = pending;
        void pending.finally(() => { if (state.promise === pending) state.promise = null; });
        return pending;
    }

    function closeSuitableCandidateAnalysis() {
        candidateAnalysisVersion += 1;
        candidateAnalysisState = null;
        if (candidateAnalysisDialog.open) candidateAnalysisDialog.close();
    }

    async function loadIndustries(version, selected, job) {
        const select = form.elements.NganhNgheID;
        select.disabled = true;
        $("industryHelp").textContent = "Đang tải ngành nghề...";
        try {
            if (!industries) {
                const result = await api("/nganh-nghe", { authenticated: false });
                if (!Array.isArray(result.data)) throw new Error();
                industries = result.data.filter((item) => positiveId(item.NganhNgheID));
            }
            if (version !== formVersion) return;
            select.replaceChildren(new Option("Chưa chọn ngành nghề", ""));
            industries.forEach((item) => select.add(new Option(item.TenNganh, item.NganhNgheID)));
            if (selected && !Array.from(select.options).some((option) => option.value === selected)) {
                select.add(new Option(job?.TenNganh || "Ngành nghề hiện tại", selected));
            }
            select.value = selected;
            $("industryHelp").textContent = "";
        } catch {
            if (version === formVersion) $("industryHelp").textContent = "Chưa tải được ngành nghề. Bạn vẫn có thể lưu các thông tin khác.";
        } finally {
            if (version === formVersion) select.disabled = false;
        }
    }

    function openForm(job = null) {
        if (!company || !job || loading || busy || !mayManage(job)) return;
        editingJob = job;
        form.reset();
        form.querySelectorAll("[data-current-worktype]").forEach((option) => option.remove());
        const industrySelect = form.elements.NganhNgheID;
        industrySelect.replaceChildren(new Option("Chưa chọn ngành nghề", ""));
        if (job?.NganhNgheID) industrySelect.add(new Option(job.TenNganh || "Ngành nghề hiện tại", job.NganhNgheID));
        if (job && !Object.hasOwn(workTypes, job.HinhThucLamViec)) {
            const option = new Option(job.HinhThucLamViec || "Chưa cập nhật", job.HinhThucLamViec || "");
            option.dataset.currentWorktype = "true";
            form.elements.HinhThucLamViec.add(option);
        }
        const requirements = window.RecruiterJobCertificates.splitRequirements(job.YeuCau);
        certificates.setValues(requirements.certificates);
        initialCertificates = JSON.stringify(requirements.certificates);
        fieldNames.forEach((name) => {
            const field = form.elements[name];
            if (name === "HanUngTuyen") {
                // Keep the saved date visible; the current required/minimum rule
                // is checked before saving, including a legacy expired deadline.
                window.VietnamDateInput.setValue(field, dateOnly(job[name]));
            } else if (name === "YeuCau") field.value = requirements.text;
            else if (job) field.value = job[name] ?? "";
            if (field.setCustomValidity) field.setCustomValidity("");
            field.setAttribute("aria-invalid", "false");
            initialValues[name] = field.value;
        });
        $("editWorkplaceError").textContent = "";
        $("editWorkplaceError").hidden = true;
        $("editDeadlineServerError").textContent = "";
        $("editDeadlineServerError").hidden = true;
        $("editExperienceError").textContent = "";
        $("editExperienceError").hidden = true;
        notice("formMessage");
        $("jobDialogTitle").textContent = job ? "Sửa tin tuyển dụng" : "Đăng tin tuyển dụng";
        $("jobDialogDescription").textContent = job ? "Cập nhật nội dung tin tuyển dụng. Trạng thái tin được giữ nguyên." : "Tin tuyển dụng được đăng cho công ty bạn đang tham gia.";
        $("saveJobButton").textContent = job ? "Lưu thay đổi" : "Đăng tin tuyển dụng";
        dialog.showModal();
        form.elements.TieuDe.focus();
        loadIndustries(++formVersion, industrySelect.value, job);
    }

    function collectPayload() {
        const workplace = form.elements.DiaDiem.value.trim();
        if (!workplace || workplace.length > 255) {
            const message = !workplace ? "Vui lòng nhập địa điểm làm việc thực tế." : "Địa điểm làm việc không được vượt quá 255 ký tự.";
            form.elements.DiaDiem.setCustomValidity(message);
            form.elements.DiaDiem.setAttribute("aria-invalid", "true");
            $("editWorkplaceError").textContent = message;
            $("editWorkplaceError").hidden = false;
            form.elements.DiaDiem.focus();
            throw new Error(message);
        }
        if (!window.VietnamDateInput.validate(form.elements.HanUngTuyen)) {
            throw new Error("Vui lòng nhập hạn ứng tuyển hợp lệ theo định dạng dd/mm/yyyy, từ hôm nay trở đi.");
        }
        if (!form.elements.HanUngTuyen.value.trim()) {
            throw new Error("Vui lòng chọn hạn ứng tuyển.");
        }
        const payload = {};
        for (const name of fieldNames) {
            const field = form.elements[name];
            if (field.disabled) continue;
            const value = name === "YeuCau" ? field.value : field.value.trim();
            if (editingJob && value === initialValues[name]) continue;
            if (name === "TieuDe" && !value) {
                field.focus();
                throw new Error("Vui lòng nhập tiêu đề tin tuyển dụng.");
            }
            if (name === "MucLuongHienThi") {
                if (value.length > 200) {
                    field.focus();
                    throw new Error("Mức lương không được vượt quá 200 ký tự.");
                }
                // Unlike the legacy COALESCE fields, salary text supports explicit clearing.
                payload[name] = value || null;
                continue;
            }
            if (name === "KinhNghiemToiThieu") {
                // PUT uses presence for this field: omitted preserves; null clears; zero is real.
                const years = value === "" ? null : Number(value);
                if (years !== null && (!Number.isFinite(years) || years < 0)) {
                    field.focus();
                    throw new Error("Vui lòng nhập số năm kinh nghiệm không âm hợp lệ.");
                }
                payload[name] = years;
                continue;
            }
            if (nullableFields.has(name) && !value) {
                // PUT uses COALESCE: sending null cannot clear an existing value.
                if (editingJob && initialValues[name] !== "") {
                    field.focus();
                    throw new Error("Thông tin này đã có dữ liệu và hiện chỉ có thể thay thế, chưa thể xóa trống.");
                }
                continue;
            }
            payload[name] = numericFields.has(name) ? Number(value) : value;
        }
        const selectedCertificates = certificates.readValues();
        if (JSON.stringify(selectedCertificates) !== initialCertificates || Object.hasOwn(payload, "YeuCau")) {
            payload.ChungChiYeuCau = selectedCertificates;
        }
        return payload;
    }

    function handleActionError(error) {
        if ([400, 422].includes(error.status) && dialog.open) {
            if (typeof error.fieldErrors?.ChungChiYeuCau === "string") certificates.setError(error.fieldErrors.ChungChiYeuCau);
            for (const [name, id] of [["DiaDiem", "editWorkplaceError"], ["HanUngTuyen", "editDeadlineServerError"],
                ["KinhNghiemToiThieu", "editExperienceError"], ["YeuCau", null], ["TrinhDoToiThieu", null]]) {
                const message = error.fieldErrors?.[name];
                if (typeof message !== "string" || !message.trim()) continue;
                if (id) { $(id).textContent = message; $(id).hidden = false; }
                form.elements[name].setCustomValidity(message);
                form.elements[name].setAttribute("aria-invalid", "true");
            }
        }
        if (error.status === 401) {
            resetCompany();
            emptyState("Vui lòng đăng nhập lại", "Phiên đăng nhập đã hết hạn hoặc không hợp lệ.");
        }
        notice(dialog.open ? "formMessage" : "pageMessage", error.message, "error");
    }

    async function saveJob(event) {
        event.preventDefault();
        if (!company || !editingJob || !mayManage(editingJob) || busy || loading) return;
        // A previous server conflict can be resolved by changing either source.
        for (const name of fieldNames) form.elements[name].setCustomValidity?.("");
        let payload;
        try {
            payload = collectPayload();
            if (!form.reportValidity()) return;
            if (!Object.keys(payload).length) {
                notice("formMessage", "Bạn chưa thay đổi thông tin nào.");
                return;
            }
        } catch (error) {
            notice("formMessage", error.message, "error");
            return;
        }
        busy = true;
        syncControls();
        notice("formMessage");
        try {
            await api(editingJob ? `/viec-lam/${positiveId(editingJob.ViecLamID)}` : "/viec-lam", {
                method: editingJob ? "PUT" : "POST", body: payload
            });
            const message = editingJob ? "Đã cập nhật tin tuyển dụng." : "Đã đăng tin tuyển dụng.";
            dialog.close();
            await loadPage(message);
        } catch (error) {
            handleActionError(error);
        } finally {
            busy = false;
            syncControls();
        }
    }

    async function handleJobAction(event) {
        const button = event.target.closest("[data-job-action]");
        if (!button || busy || loading || !company) return;
        const job = jobs.find((item) => positiveId(item.ViecLamID) === positiveId(button.dataset.jobId));
        if (!job || !mayManage(job)) return;
        const action = button.dataset.jobAction;
        if (action === "edit") return openForm(job);
        const transitions = { pause: "TAM_DUNG", reopen: "DANG_TUYEN", close: "DA_DONG" };
        const prompts = {
            pause: "Tạm dừng tin tuyển dụng này?", reopen: "Mở lại tin tuyển dụng này?",
            close: "Đóng tin tuyển dụng này? Tin đã đóng sẽ không thể mở lại.",
            delete: "Xóa tin tuyển dụng này? Thao tác này không thể hoàn tác."
        };
        if (!Object.hasOwn(prompts, action)) return;
        if (action !== "delete" && (
            !["DANG_TUYEN", "TAM_DUNG"].includes(effectiveStatus(job)) ||
            (action === "reopen" && expired(job))
        )) return;
        if (!window.confirm(`${prompts[action]}\n\n${job.TieuDe || "Tin tuyển dụng"}`)) return;
        busy = true;
        syncControls();
        notice("pageMessage");
        try {
            const id = positiveId(job.ViecLamID);
            if (action === "delete") await api(`/viec-lam/${id}`, { method: "DELETE" });
            else await api(`/nha-tuyen-dung/viec-lam/${id}/trang-thai`, {
                method: "PUT", body: { TrangThaiMoi: transitions[action] }
            });
            await loadPage(action === "delete" ? "Đã xóa tin tuyển dụng." : "Đã cập nhật trạng thái tin tuyển dụng.");
        } catch (error) {
            handleActionError(error);
        } finally {
            busy = false;
            syncControls();
        }
    }

    function init() {
        window.VietnamDateInput.enhance(form.elements.HanUngTuyen, { minToday: true });
        try {
            const user = JSON.parse(localStorage.getItem("user") || "null");
            const name = String(user?.HoTen || user?.Email || "Nhà tuyển dụng").trim();
            $("userName").textContent = name;
            $("userAvatar").textContent = name.split(/\s+/).slice(-2).map((word) => word[0] || "").join("").toUpperCase() || "N";
        } catch { /* Display defaults; only the onboarding API determines membership. */ }
        const requestedFilter = new URLSearchParams(window.location.search).get("trang_thai");
        if (["DANG_TUYEN", "TAM_DUNG", "DA_KET_THUC"].includes(requestedFilter)) $("statusFilter").value = requestedFilter;
        else if (["DA_DONG", "HET_HAN"].includes(requestedFilter)) $("statusFilter").value = "DA_KET_THUC";
        $("createJobButton").addEventListener("click", () => window.location.assign("/nha-tuyen-dung/dang-tin-page"));
        $("reloadJobsButton").addEventListener("click", () => loadPage());
        // Session changes invalidate protected data; these callbacks never POST or refresh tokens.
        window.addEventListener("storage", (event) => {
            if (event.key === "access_token" || event.key === null) checkCandidateSession();
        });
        window.addEventListener("focus", invalidateCandidateMatching);
        document.addEventListener("visibilitychange", () => { if (!document.hidden) invalidateCandidateMatching(); });
        window.addEventListener("pageshow", (event) => { if (event.persisted) void invalidateCandidateMatching(); });
        $("jobSearch").addEventListener("input", renderJobs);
        $("statusFilter").addEventListener("change", renderJobs);
        document.querySelectorAll(".jobs-stat").forEach((button) => button.addEventListener("click", () => {
            $("statusFilter").value = button.dataset.filter;
            renderJobs();
        }));
        $("jobsList").addEventListener("click", handleJobAction);
        $("jobsList").addEventListener("click", (event) => {
            const sync = event.target.closest("[data-candidate-sync]");
            if (sync && !sync.disabled) void syncSuitableCandidates(sync.dataset.candidateSync);
        });
        $("jobsList").addEventListener("click", (event) => {
            const button = event.target.closest("[data-candidate-toggle]");
            if (button) toggleSuitableCandidates(button.dataset.candidateToggle);
        });
        $("jobsList").addEventListener("click", (event) => {
            const title = event.target.closest("[data-job-detail]");
            if (title) openJobDetailModal(title.dataset.jobDetail);
        });
        $("jobsList").addEventListener("click", (event) => {
            const button = event.target.closest("[data-candidate-action]");
            if (!button || button.disabled) return;
            if (button.dataset.candidateAction === "view-cv") void viewSuitableCandidateCV(button.dataset.suitableCandidateId);
            else if (button.dataset.candidateAction === "analyse-cv") void openSuitableCandidateAnalysis(button.dataset.suitableCandidateId);
            else if (button.dataset.candidateAction === "message") void openSuitableCandidateConversation(button.dataset.suitableCandidateId);
        });
        candidateAnalysisDialog.querySelectorAll("[data-close-candidate-analysis]").forEach((button) => {
            button.addEventListener("click", closeSuitableCandidateAnalysis);
        });
        candidateAnalysisDialog.querySelectorAll("[data-reload-candidate-analysis]").forEach((button) => {
            button.addEventListener("click", () => {
                checkCandidateSession();
                if (candidateAnalysisState) void refreshSuitableCandidateAnalysis(candidateAnalysisState);
            });
        });
        let analysisBackdropPointerDown = false;
        const outsideAnalysis = (event) => {
            if (event.target !== candidateAnalysisDialog) return false;
            const bounds = candidateAnalysisDialog.getBoundingClientRect();
            return event.clientX < bounds.left || event.clientX > bounds.right ||
                event.clientY < bounds.top || event.clientY > bounds.bottom;
        };
        candidateAnalysisDialog.addEventListener("pointerdown", (event) => {
            analysisBackdropPointerDown = (event.button === undefined || event.button === 0) && outsideAnalysis(event);
        });
        candidateAnalysisDialog.addEventListener("pointercancel", () => { analysisBackdropPointerDown = false; });
        window.addEventListener("blur", () => { analysisBackdropPointerDown = false; });
        candidateAnalysisDialog.addEventListener("click", (event) => {
            const close = analysisBackdropPointerDown && outsideAnalysis(event);
            analysisBackdropPointerDown = false;
            if (close) closeSuitableCandidateAnalysis();
        });
        candidateAnalysisDialog.addEventListener("close", () => {
            candidateAnalysisVersion += 1;
            candidateAnalysisState = null;
            $("suitableCandidateAnalysisContent").setAttribute("aria-busy", "false");
            if (analysisPreviousBodyOverflow !== null) {
                document.body.style.overflow = analysisPreviousBodyOverflow;
                analysisPreviousBodyOverflow = null;
            }
        });
        detailDialog.querySelectorAll("[data-close-job-detail]").forEach((button) => {
            button.addEventListener("click", closeJobDetailModal);
        });
        detailDialog.addEventListener("click", (event) => {
            if (event.target !== detailDialog) return;
            const bounds = detailDialog.getBoundingClientRect();
            if (event.clientX < bounds.left || event.clientX > bounds.right ||
                event.clientY < bounds.top || event.clientY > bounds.bottom) {
                closeJobDetailModal();
            }
        });
        // Native Escape closes this dialog and returns focus to the title button.
        detailDialog.addEventListener("close", () => {
            if (detailPreviousBodyOverflow !== null) {
                document.body.style.overflow = detailPreviousBodyOverflow;
                detailPreviousBodyOverflow = null;
            }
        });
        form.addEventListener("submit", saveJob);
        form.addEventListener("input", (event) => {
            event.target.setCustomValidity?.("");
            event.target.setAttribute("aria-invalid", "false");
            if (event.target === form.elements.HanUngTuyen) {
                $("editDeadlineServerError").textContent = "";
                $("editDeadlineServerError").hidden = true;
            }
            if (event.target === form.elements.KinhNghiemToiThieu) {
                $("editExperienceError").textContent = "";
                $("editExperienceError").hidden = true;
            }
            if (event.target !== form.elements.DiaDiem) return;
            event.target.setCustomValidity("");
            event.target.setAttribute("aria-invalid", "false");
            $("editWorkplaceError").textContent = "";
            $("editWorkplaceError").hidden = true;
        });
        dialog.querySelectorAll("[data-close-dialog]").forEach((button) => button.addEventListener("click", () => {
            if (!busy) dialog.close();
        }));
        dialog.addEventListener("cancel", (event) => { if (busy) event.preventDefault(); });
        dialog.addEventListener("close", () => {
            formVersion += 1;
            window.VietnamDateInput.close(form.elements.HanUngTuyen);
        });
        loadPage();
    }

    init();
})();
