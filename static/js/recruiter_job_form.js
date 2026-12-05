"use strict";

(() => {
    const $ = (id) => document.getElementById(id);
    const form = $("jobPostForm");
    const industrySelect = $("industrySelect");
    const postingScope = $("postingScope");
    const certificates = window.RecruiterJobCertificates.create({ input: $("postCertificateDraft"),
        addButton: $("postCertificateAdd"), list: $("postCertificateList"), message: $("postCertificateError") });
    let membership = null;
    let checkingAccess = false;
    let submitting = false;
    let created = false;
    let loadingIndustries = false;
    let industriesReady = false;
    let industryIds = new Set();

    function getToken() {
        try { return localStorage.getItem("access_token"); }
        catch { return null; }
    }

    function positiveId(value) {
        if (!/^[1-9]\d*$/.test(String(value ?? ""))) return null;
        const number = Number(value);
        return Number.isSafeInteger(number) ? number : null;
    }

    function today() {
        // Recruitment deadlines use the complete business day in Vietnam.
        return window.VietnamDateUtils.todayISO();
    }

    function showSubmitMessage(message = "") {
        $("submitMessage").textContent = message;
        $("submitMessage").hidden = !message;
    }

    function syncControls() {
        const locked = !membership || checkingAccess || submitting || created;
        $("jobPostFields").disabled = locked;
        $("submitPost").disabled = locked;
        $("submitPost").textContent = submitting ? "Đang đăng tin..." : "Đăng tin tuyển dụng";
        $("retryOnboarding").disabled = checkingAccess || submitting || created;
        industrySelect.disabled = locked || loadingIndustries || !industriesReady;
        postingScope.disabled = true;
        certificates.setDisabled(locked);
        $("retryIndustries").disabled = locked || loadingIndustries;
        $("cancelPost").setAttribute("aria-disabled", String(submitting));
        form.setAttribute("aria-busy", String(submitting));
        $("onboardingPanel").setAttribute("aria-busy", String(checkingAccess));
        window.VietnamDateInput.refresh(form.elements.HanUngTuyen);
    }

    function setAccessMessage(title, message, type = "") {
        $("onboardingTitle").textContent = title;
        $("onboardingMessage").textContent = message;
        $("onboardingPanel").className = `job-post-access ${type}`;
    }

    function clearMembership() {
        membership = null;
        $("companyName").hidden = true;
        postingScope.replaceChildren(new Option("Đang xác định tư cách đăng tin", ""));
        postingScope.value = "";
        $("postingScopeHelp").textContent = "Tư cách đăng tin được xác định tự động từ liên kết công ty hiện tại.";
    }

    function applyMembership(value) {
        membership = value;
        const personal = value.companyId === null;
        postingScope.replaceChildren(new Option(
            personal ? "Đăng tin cá nhân" : `Đăng tin công ty — ${value.name}`,
            personal ? "CA_NHAN" : "CONG_TY"
        ));
        updatePostingScope();
    }

    function updatePostingScope() {
        if (!membership) return;
        const personal = membership.companyId === null;
        postingScope.value = personal ? "CA_NHAN" : "CONG_TY";
        $("companyName").textContent = personal ? "Đăng với tư cách Nhà tuyển dụng cá nhân" : membership.name;
        $("companyName").hidden = false;
        $("postingScopeHelp").textContent = personal
            ? "Tin thuộc quyền sở hữu của bạn và không tự chuyển sang công ty khi bạn tham gia doanh nghiệp."
            : `Tin thuộc ${membership.name}; quyền quản lý áp dụng theo vai trò và tư cách thành viên công ty hiện tại.`;
        const pending = {
            CHO_DUYET_THAM_GIA: "Yêu cầu tham gia công ty đang chờ duyệt. ",
            CHO_DUYET_XAC_MINH: "Yêu cầu xác minh doanh nghiệp đang chờ duyệt. "
        }[membership.status] || "";
        setAccessMessage("Bạn có thể đăng tin tuyển dụng", personal
            ? `${pending}Bạn có thể đăng tin cá nhân ngay, không cần chờ phê duyệt công ty.`
            : `Tin sẽ được đăng cho ${membership.name}.`, "ready");
    }

    async function requestJson(url, { method = "GET", body, accessToken } = {}) {
        const headers = { Accept: "application/json" };
        if (accessToken) headers.Authorization = `Bearer ${accessToken}`;
        if (body !== undefined) headers["Content-Type"] = "application/json";
        let response;
        try {
            response = await fetch(url, {
                method, headers, cache: "no-store",
                ...(body === undefined ? {} : { body: JSON.stringify(body) })
            });
        } catch {
            throw new Error(method === "POST"
                ? "Chưa nhận được kết quả đăng tin. Hãy kiểm tra danh sách tin tuyển dụng trước khi thử lại."
                : "Không thể kết nối tới hệ thống. Vui lòng thử lại.");
        }
        const result = await response.json().catch(() => null);
        if (!response.ok || result?.success !== true) {
            // CRUD currently returns raw SQL details on 500; do not show those details.
            let message = "Không thể xử lý yêu cầu. Vui lòng thử lại sau.";
            if (response.status === 401) message = "Phiên đăng nhập không hợp lệ hoặc đã hết hạn. Vui lòng đăng nhập lại.";
            else if (response.status === 403) message = "Bạn không có quyền đăng tin với phạm vi này. Vui lòng kiểm tra lại vai trò và liên kết công ty.";
            else if ([400, 404, 409, 422].includes(response.status) && typeof result?.message === "string") message = result.message;
            else if (response.ok && method === "POST") message = "Chưa xác nhận được kết quả đăng tin. Hãy kiểm tra danh sách tin tuyển dụng trước khi thử lại.";
            throw Object.assign(new Error(message), { status: response.status, fieldErrors: [400, 422].includes(response.status) ? result?.errors : null });
        }
        return result;
    }

    async function readMembership() {
        const accessToken = getToken();
        if (!accessToken) throw new Error("Vui lòng đăng nhập bằng tài khoản Nhà tuyển dụng để đăng tin.");
        const result = await requestJson("/nha-tuyen-dung/onboarding-status", { accessToken });
        const status = result.onboarding_status;
        if (!["DA_THUOC_CONG_TY", "CHO_DUYET_THAM_GIA", "CHO_DUYET_XAC_MINH", "CHUA_THUOC_CONG_TY"].includes(status)) {
            throw new Error("Chưa xác định được hồ sơ Nhà tuyển dụng. Vui lòng kiểm tra lại.");
        }
        // A pending request's CongTyID is not a current membership.
        const data = result.data;
        const isMember = status === "DA_THUOC_CONG_TY";
        const companyId = isMember ? positiveId(data?.CongTyID) : null;
        const recruiterId = positiveId(data?.NhaTuyenDungID);
        if (!recruiterId || (isMember && (!companyId || ![true, false, 0, 1].includes(data.LaQuanTriVien)))) {
            throw new Error("Thông tin Nhà tuyển dụng hoặc liên kết công ty chưa hợp lệ. Vui lòng kiểm tra lại.");
        }
        if (getToken() !== accessToken) throw new Error("Phiên đăng nhập đã thay đổi. Vui lòng kiểm tra lại quyền đăng tin.");
        return {
            companyId, recruiterId, accessToken, status,
            name: isMember ? String(data.TenCongTy || "công ty của bạn") : "Nhà tuyển dụng cá nhân",
            admin: isMember && (data.LaQuanTriVien === true || data.LaQuanTriVien === 1)
        };
    }

    async function checkAccess() {
        if (checkingAccess || submitting || created) return;
        checkingAccess = true;
        clearMembership();
        setAccessMessage("Đang kiểm tra quyền đăng tin", "Vui lòng đợi xác nhận hồ sơ Nhà tuyển dụng của bạn.");
        syncControls();
        try {
            applyMembership(await readMembership());
        } catch (error) {
            setAccessMessage("Chưa thể đăng tin tuyển dụng", error.message, "error");
        } finally {
            checkingAccess = false;
            syncControls();
        }
    }

    async function loadIndustries() {
        if (loadingIndustries || submitting || created) return;
        loadingIndustries = true;
        industriesReady = false;
        $("industryMessage").textContent = "Đang tải danh sách ngành nghề...";
        $("retryIndustries").hidden = true;
        syncControls();
        try {
            const result = await requestJson("/nganh-nghe");
            if (!Array.isArray(result.data)) throw new Error();
            const items = result.data.filter((item) => item && positiveId(item.NganhNgheID) && typeof item.TenNganh === "string" && item.TenNganh.trim());
            if (items.length !== result.data.length) throw new Error();
            const selected = industrySelect.value;
            industrySelect.replaceChildren(new Option("Chọn ngành nghề", ""));
            industryIds = new Set();
            items.forEach((item) => {
                const id = positiveId(item.NganhNgheID);
                industryIds.add(id);
                industrySelect.add(new Option(item.TenNganh.trim(), String(id)));
            });
            if (industryIds.has(positiveId(selected))) industrySelect.value = selected;
            industriesReady = true;
            $("industryMessage").textContent = items.length ? "Chọn ngành phù hợp với vị trí tuyển dụng." : "Chưa có ngành nghề trong danh sách.";
        } catch {
            industryIds = new Set();
            industrySelect.replaceChildren(new Option("Chọn ngành nghề", ""));
            $("industryMessage").textContent = "Chưa tải được ngành nghề. Bạn có thể tải lại hoặc tiếp tục mà không chọn ngành.";
            $("retryIndustries").hidden = false;
        } finally {
            loadingIndustries = false;
            syncControls();
        }
    }

    function invalid(fieldName, message) {
        const field = form.elements[fieldName];
        field.setCustomValidity(message);
        field.setAttribute("aria-invalid", "true");
        if (fieldName === "DiaDiem") {
            $("postWorkplaceError").textContent = message;
            $("postWorkplaceError").hidden = false;
        }
        field.reportValidity();
        throw new Error(message);
    }

    function numericValue(name, { fallback = null, min = 0, integer = false } = {}) {
        const value = form.elements[name].value.trim();
        if (value === "") return fallback;
        const number = Number(value);
        if (!Number.isFinite(number) || number < min || (integer && !Number.isSafeInteger(number))) {
            invalid(name, integer ? `Vui lòng nhập số nguyên từ ${min} trở lên.` : "Vui lòng nhập số không âm hợp lệ.");
        }
        return number;
    }

    function buildPayload() {
        if (!membership) {
            invalid("PhamViDangTin", "Chưa xác định được tư cách đăng tin. Vui lòng kiểm tra lại quyền đăng tin.");
        }
        const scope = membership.companyId === null ? "CA_NHAN" : "CONG_TY";
        const text = (name) => form.elements[name].value.trim();
        const title = text("TieuDe");
        if (!title) invalid("TieuDe", "Vui lòng nhập tiêu đề tin tuyển dụng.");
        const workplace = text("DiaDiem");
        if (!workplace) invalid("DiaDiem", "Vui lòng nhập địa điểm làm việc thực tế.");
        if (workplace.length > 255) invalid("DiaDiem", "Địa điểm làm việc không được vượt quá 255 ký tự.");
        const industryId = text("NganhNgheID") ? positiveId(text("NganhNgheID")) : null;
        if (text("NganhNgheID") && (!industryId || !industryIds.has(industryId))) invalid("NganhNgheID", "Vui lòng chọn ngành nghề trong danh sách.");
        const salary = text("MucLuongHienThi");
        if (salary.length > 200) invalid("MucLuongHienThi", "Mức lương không được vượt quá 200 ký tự.");
        const quantity = numericValue("SoLuongTuyen", { min: 1, integer: true });
        if (quantity === null) invalid("SoLuongTuyen", "Vui lòng nhập số lượng tuyển lớn hơn 0.");
        if (!window.VietnamDateInput.validate(form.elements.HanUngTuyen)) {
            throw new Error("Vui lòng nhập hạn ứng tuyển hợp lệ theo định dạng dd/mm/yyyy, từ hôm nay trở đi.");
        }
        const deadline = text("HanUngTuyen");
        if (!deadline) invalid("HanUngTuyen", "Vui lòng chọn hạn ứng tuyển.");
        if (deadline && deadline < today()) invalid("HanUngTuyen", "Hạn ứng tuyển không được là ngày trong quá khứ.");
        // Only keys read by tao_viec_lam(); company, poster and status are server-owned.
        return {
            PhamViDangTin: scope,
            TieuDe: title,
            NganhNgheID: industryId,
            MoTa: text("MoTa"),
            YeuCau: text("YeuCau"),
            ChungChiYeuCau: certificates.readValues(),
            QuyenLoi: text("QuyenLoi"),
            DiaDiem: workplace,
            HinhThucLamViec: text("HinhThucLamViec"),
            MucLuongHienThi: salary || null,
            // Blank is unspecified; only an explicit zero means no experience required.
            KinhNghiemToiThieu: numericValue("KinhNghiemToiThieu"),
            TrinhDoToiThieu: text("TrinhDoToiThieu"),
            SoLuongTuyen: quantity,
            HanUngTuyen: deadline
        };
    }

    async function submitJob(event) {
        event.preventDefault();
        if (!membership || checkingAccess || submitting || created) return;
        showSubmitMessage();
        Array.from(form.elements).forEach((field) => { if (field.setCustomValidity) field.setCustomValidity(""); });
        let payload;
        try { payload = buildPayload(); }
        catch (error) { showSubmitMessage(error.message); return; }
        if (!form.reportValidity()) return;

        submitting = true;
        syncControls();
        try {
            // Recheck before POST so a changed session/company cannot silently post elsewhere.
            let current;
            try { current = await readMembership(); }
            catch (error) {
                clearMembership();
                setAccessMessage("Chưa thể đăng tin tuyển dụng", error.message, "error");
                throw error;
            }
            if (current.companyId !== membership.companyId || current.recruiterId !== membership.recruiterId || current.accessToken !== membership.accessToken) {
                applyMembership(current);
                throw new Error("Phiên đăng nhập hoặc công ty của bạn đã thay đổi. Vui lòng kiểm tra lại thông tin công ty trước khi nhấn đăng tin.");
            }
            await requestJson("/viec-lam", { method: "POST", accessToken: current.accessToken, body: payload });
            created = true;
            form.hidden = true;
            $("onboardingPanel").hidden = true;
            $("successPanel").hidden = false;
            $("successPanel").focus();
        } catch (error) {
            if ([400, 422].includes(error.status)) {
                if (typeof error.fieldErrors?.ChungChiYeuCau === "string") certificates.setError(error.fieldErrors.ChungChiYeuCau);
                for (const [name, id] of [["DiaDiem", "postWorkplaceError"], ["HanUngTuyen", "postDeadlineServerError"],
                    ["KinhNghiemToiThieu", "postExperienceError"], ["YeuCau", null], ["TrinhDoToiThieu", null]]) {
                    const message = error.fieldErrors?.[name];
                    if (typeof message !== "string" || !message.trim()) continue;
                    if (id) { $(id).textContent = message; $(id).hidden = false; }
                    form.elements[name].setCustomValidity(message);
                    form.elements[name].setAttribute("aria-invalid", "true");
                }
            }
            if ([401, 403, 404, 409].includes(error.status)) {
                clearMembership();
                setAccessMessage("Vui lòng kiểm tra lại quyền đăng tin", error.message, "error");
            }
            showSubmitMessage(error.message);
            $("submitMessage").focus();
        } finally {
            submitting = false;
            syncControls();
        }
    }

    function init() {
        try {
            const user = JSON.parse(localStorage.getItem("user") || "null");
            const name = String(user?.HoTen || user?.Email || "Nhà tuyển dụng").trim();
            $("userName").textContent = name;
            $("userAvatar").textContent = name.split(/\s+/).slice(-2).map((word) => word[0] || "").join("").toUpperCase() || "N";
        } catch { /* Local user data is display-only; access comes from onboarding. */ }
        window.VietnamDateInput.enhance(form.elements.HanUngTuyen, { minToday: true });
        form.addEventListener("submit", submitJob);
        form.addEventListener("input", (event) => {
            if (event.target.setCustomValidity) event.target.setCustomValidity("");
            event.target.setAttribute("aria-invalid", "false");
            if (event.target === form.elements.DiaDiem) {
                $("postWorkplaceError").hidden = true;
                $("postWorkplaceError").textContent = "";
            }
            if (event.target === form.elements.HanUngTuyen) {
                $("postDeadlineServerError").hidden = true;
                $("postDeadlineServerError").textContent = "";
            }
            if (event.target === form.elements.KinhNghiemToiThieu) {
                $("postExperienceError").hidden = true;
                $("postExperienceError").textContent = "";
            }
        });
        $("retryOnboarding").addEventListener("click", checkAccess);
        $("retryIndustries").addEventListener("click", loadIndustries);
        $("cancelPost").addEventListener("click", (event) => { if (submitting) event.preventDefault(); });
        checkAccess();
        loadIndustries();
    }

    init();
})();
