"use strict";

(() => {
    const $ = (id) => document.getElementById(id);
    const missing = "Chưa cập nhật";
    let loading = false;

    function text(value) {
        if (typeof value === "string") return value.trim() || missing;
        if (typeof value === "number" && Number.isFinite(value)) return String(value);
        return missing;
    }

    function loadUserInfo() {
        try {
            const user = JSON.parse(localStorage.getItem("user") || "null");
            const name = text(user?.HoTen) !== missing ? text(user.HoTen)
                : text(user?.Email) !== missing ? text(user.Email) : "Nhà tuyển dụng";
            $("userName").textContent = name;
            $("userAvatar").textContent = Array.from(name)[0].toUpperCase();
        } catch {
            // The company and permissions are always loaded from the authenticated API.
        }
    }

    function websiteUrl(value) {
        if (typeof value !== "string") return null;
        let candidate = value.trim();
        if (!candidate || /[\\\s\u0000-\u001f\u007f]/.test(candidate)) return null;
        if (!/^https?:\/\//i.test(candidate)) {
            if (!/^[^/?#:@]+\.[^/?#:@]+(?:[/?#]|$)/.test(candidate)) return null;
            candidate = `https://${candidate}`;
        }
        try {
            const url = new URL(candidate);
            if (!["http:", "https:"].includes(url.protocol) || url.username || url.password) return null;
            return url.href;
        } catch {
            return null;
        }
    }

    function logoUrl(value) {
        if (typeof value !== "string") return null;
        const candidate = value.trim();
        if (!candidate || /[\\\s\u0000-\u001f\u007f]/.test(candidate)
            || candidate.startsWith("//") || /(?:^|\/)\.{1,2}(?:\/|$)/.test(candidate)) return null;
        if (!/^https?:\/\//i.test(candidate) && /:/.test(candidate)) return null;
        try {
            const url = new URL(candidate, `${window.location.origin}/`);
            if (!["http:", "https:"].includes(url.protocol) || url.username || url.password) return null;
            if (url.pathname.split("/").some((part) => {
                const decoded = decodeURIComponent(part);
                return decoded === "." || decoded === ".." || /[\\:\u0000-\u001f]/.test(decoded);
            })) return null;
            return url.href;
        } catch {
            return null;
        }
    }

    function renderLogo(company) {
        const image = $("companyLogo");
        const fallback = $("companyLogoFallback");
        const name = text(company.TenCongTy);
        const words = name === missing ? [] : name.split(/\s+/);
        fallback.textContent = words.length ? words.slice(0, 2).map((word) => Array.from(word)[0]).join("").toUpperCase() : "CT";
        fallback.hidden = false;
        image.hidden = true;
        image.removeAttribute("src");
        image.alt = name === missing ? "Logo công ty" : `Logo ${name}`;
        image.onload = () => { fallback.hidden = true; image.hidden = false; };
        image.onerror = () => { image.hidden = true; fallback.hidden = false; };
        const url = logoUrl(company.Logo);
        if (url) image.src = url;
    }

    function renderCompany(company) {
        const fields = {
            companyName: "TenCongTy", companyTaxNumber: "MaSoThue",
            companyGeneralName: "TenCongTy", companyGeneralTaxNumber: "MaSoThue",
            companyIndustry: "LinhVuc", companySize: "QuyMo", companyFoundedYear: "NamThanhLap",
            companyAddress: "DiaChi", companyEmail: "Email", companyPhone: "SoDienThoai",
            companyDescription: "MoTa"
        };
        Object.entries(fields).forEach(([id, key]) => { $(id).textContent = text(company[key]); });

        const statuses = {
            DA_XAC_MINH: ["Đã xác minh", "verified"],
            CHO_XAC_MINH: ["Chờ xác minh", "pending"],
            TU_CHOI: ["Đã từ chối", "rejected"]
        };
        const [label, style] = statuses[company.TrangThaiXacMinh] || [missing, ""];
        $("companyVerificationBadge").textContent = label;
        $("companyVerificationBadge").className = `company-badge ${style}`;
        const isAdmin = company.LaQuanTriVien === true || company.LaQuanTriVien === 1;
        $("companyAdminBadge").hidden = !isAdmin;

        const website = $("companyWebsite");
        website.textContent = text(company.Website);
        const url = websiteUrl(company.Website);
        if (url) {
            const link = document.createElement("a");
            link.href = url;
            link.textContent = text(company.Website);
            link.target = "_blank";
            link.rel = "noopener noreferrer";
            website.replaceChildren(link);
        }
        renderLogo(company);
    }

    function showError(error) {
        const titles = {
            401: "Vui lòng đăng nhập lại",
            403: "Chưa thể xem thông tin công ty",
            404: "Không tìm thấy thông tin công ty",
            409: "Thông tin công ty cần được kiểm tra"
        };
        $("companyErrorTitle").textContent = titles[error.status] || "Không thể tải thông tin công ty";
        $("companyErrorMessage").textContent = error.message;
        $("companyError").hidden = false;
    }

    async function loadCompany() {
        if (loading) return;
        loading = true;
        $("companyLoading").hidden = false;
        $("companyError").hidden = true;
        $("companyDetails").hidden = true;
        $("companyDetails").setAttribute("aria-busy", "true");
        $("companyRetryButton").disabled = true;
        $("companyAdminBadge").hidden = true;
        try {
            const token = localStorage.getItem("access_token");
            if (!token) throw Object.assign(new Error("Vui lòng đăng nhập bằng tài khoản Nhà tuyển dụng để xem thông tin công ty."), { status: 401 });
            const response = await fetch("/nha-tuyen-dung/cong-ty-hien-tai", {
                method: "GET",
                headers: { Authorization: `Bearer ${token}` },
                cache: "no-store"
            });
            const result = await response.json().catch(() => null);
            if (!response.ok || result?.success !== true) {
                let message = "Không thể tải thông tin công ty. Vui lòng thử lại sau.";
                if (response.status === 401) message = "Phiên đăng nhập đã hết hạn hoặc không hợp lệ. Vui lòng đăng nhập lại.";
                else if ([403, 404, 409].includes(response.status) && typeof result?.message === "string" && result.message.trim()) message = result.message;
                else if (response.status === 403) message = "Bạn chưa thuộc công ty hoặc không có quyền xem thông tin này.";
                else if (response.status === 409) message = "Thông tin hồ sơ hoặc thành viên công ty chưa nhất quán. Vui lòng liên hệ quản trị viên.";
                throw Object.assign(new Error(message), { status: response.status });
            }
            if (!result.data || typeof result.data !== "object" || Array.isArray(result.data)
                || !Number.isSafeInteger(result.data.CongTyID) || result.data.CongTyID <= 0) {
                throw new Error("Thông tin công ty trả về không hợp lệ. Vui lòng thử lại sau.");
            }
            renderCompany(result.data);
            $("companyDetails").hidden = false;
        } catch (error) {
            if (error instanceof TypeError) showError(new Error("Không thể kết nối tới hệ thống. Vui lòng thử lại."));
            else showError(error);
        } finally {
            loading = false;
            $("companyLoading").hidden = true;
            $("companyDetails").setAttribute("aria-busy", "false");
            $("companyRetryButton").disabled = false;
        }
    }

    $("companyRetryButton").addEventListener("click", loadCompany);
    loadUserInfo();
    loadCompany();
})();
