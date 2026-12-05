"use strict";

(() => {
    const $ = id => document.getElementById(id);
    const filters = [...document.querySelectorAll("[data-notification-filter]")];
    const knownStatuses = new Set(["DA_THUOC_CONG_TY", "CHUA_THUOC_CONG_TY", "CHO_DUYET_THAM_GIA", "CHO_DUYET_XAC_MINH"]);
    let notifications = [];
    let selectedFilter = "all";
    let loading = false;
    let markingAll = false;
    let canUseInbox = false;
    const markingIds = new Set();
    const sessionToken = localStorage.getItem("access_token");

    function isRead(item) { return item.DaDoc === true || item.DaDoc === 1; }
    function unreadCount() { return notifications.filter(item => !isRead(item)).length; }
    function showMessage(message = "", kind = "") {
        $("notificationMessage").textContent = message;
        $("notificationMessage").className = `notification-notice ${kind}`;
        $("notificationMessage").hidden = !message;
    }
    function updateControls() {
        const busy = loading || markingAll || markingIds.size > 0;
        $("notificationReload").disabled = busy;
        $("notificationRetry").disabled = busy;
        $("notificationMarkAll").disabled = busy || !canUseInbox || unreadCount() === 0;
        $("notificationMarkAll").textContent = markingAll ? "Đang đánh dấu..." : "Đánh dấu tất cả đã đọc";
        $("notificationData").setAttribute("aria-busy", String(busy));
        for (const button of filters) button.disabled = loading;
        for (const button of $("notificationList").querySelectorAll("button")) {
            button.disabled = busy || !canUseInbox;
        }
    }
    async function requestApi(url, method = "GET") {
        const token = localStorage.getItem("access_token");
        if (!token || token !== sessionToken) throw new Error("Phiên đăng nhập đã thay đổi. Vui lòng đăng nhập lại.");
        let response;
        try {
            response = await fetch(url, { method, headers: { Authorization: `Bearer ${token}` }, cache: "no-store" });
        } catch {
            throw new Error("Không thể kết nối đến hệ thống. Vui lòng thử lại.");
        }
        if (token !== localStorage.getItem("access_token")) throw new Error("Phiên đăng nhập đã thay đổi. Vui lòng đăng nhập lại.");
        let result = null;
        try { result = await response.json(); } catch { /* Reject malformed API responses below. */ }
        if (token !== localStorage.getItem("access_token")) throw new Error("Phiên đăng nhập đã thay đổi. Vui lòng đăng nhập lại.");
        if (!response.ok || result?.success !== true) {
            const error = new Error(response.status === 401 ? "Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại." : (result?.message || "Không thể xử lý thông báo. Vui lòng thử lại."));
            error.status = response.status;
            throw error;
        }
        return result;
    }
    function safeInternalLink(value) {
        if (typeof value !== "string" || !value.startsWith("/") || value.startsWith("//")
            || /[\\\u0000-\u0020\u007f]/.test(value)) return null;
        try {
            const url = new URL(value, window.location.origin);
            if (url.origin !== window.location.origin || url.pathname.startsWith("//")) return null;
            return url.pathname + url.search + url.hash;
        } catch { return null; }
    }
    function dateText(value) {
        return window.formatVietnamDateTime(value, { fallback: "Chưa cập nhật" });
    }
    function iconFor(type) {
        const paths = {
            bell: ["M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9", "M10 21h4"],
            person: ["M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0", "M4 21v-2a7 7 0 0 1 14 0v2", "M20 5v6m-3-3h6"],
            star: ["m12 3 2.8 5.7 6.2.9-4.5 4.4 1.1 6.2-5.6-3-5.6 3 1.1-6.2L3 9.6l6.2-.9L12 3Z"],
            clock: ["M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0", "M12 6v6l4 2"],
            calendar: ["M8 2v4m8-4v4M3 10h18M5 4h14a2 2 0 0 1 2 2v14H3V6a2 2 0 0 1 2-2Z", "m10 14 4 4m0-4-4 4"],
            check: ["M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0", "m7 12 3 3 7-7"],
            cross: ["M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0", "m8 8 8 8m0-8-8 8"],
            shield: ["M12 2 3 6v6c0 5 9 10 9 10s9-5 9-10V6l-9-4Z", "m8 12 3 3 5-6"],
            shieldMinus: ["M12 2 3 6v6c0 5 9 10 9 10s9-5 9-10V6l-9-4Z", "M8 12h8"]
        };
        const typeIcons = {
            UNG_VIEN_MOI_UNG_TUYEN: "person", NHAC_XEM_HO_SO: "bell", NHAC_NHA_TUYEN_DUNG: "bell",
            UNG_VIEN_PHU_HOP_CAO: "star", UNG_VIEN_PHU_HOP_95: "star", TIN_SAP_HET_HAN: "clock", TIN_DA_HET_HAN: "calendar",
            YEU_CAU_THAM_GIA_MOI: "person", YEU_CAU_THAM_GIA_DA_DUYET: "check", YEU_CAU_THAM_GIA_TU_CHOI: "cross",
            NANG_QUYEN_QUAN_TRI: "shield", HA_QUYEN_QUAN_TRI: "shieldMinus"
        };
        const key = Object.hasOwn(typeIcons, type) ? typeIcons[type] : "bell";
        const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
        svg.setAttribute("viewBox", "0 0 24 24");
        svg.setAttribute("fill", "none");
        svg.setAttribute("stroke", "currentColor");
        svg.setAttribute("stroke-width", "1.7");
        svg.setAttribute("stroke-linecap", "round");
        svg.setAttribute("stroke-linejoin", "round");
        svg.setAttribute("aria-hidden", "true");
        for (const value of paths[key]) {
            const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
            path.setAttribute("d", value);
            svg.append(path);
        }
        return svg;
    }
    function textNode(className, text) {
        const node = document.createElement("span");
        node.className = className;
        node.textContent = typeof text === "string" && text.trim() ? text : "Chưa cập nhật";
        return node;
    }
    function render() {
        const unread = unreadCount();
        $("notificationTotal").textContent = String(notifications.length);
        $("notificationUnread").textContent = String(unread);
        $("notificationRead").textContent = String(notifications.length - unread);
        const visibleItems = notifications.filter(item => selectedFilter === "all" || (selectedFilter === "read" ? isRead(item) : !isRead(item)));
        $("notificationResultCount").textContent = `${visibleItems.length} thông báo`;
        for (const button of filters) {
            const selected = button.dataset.notificationFilter === selectedFilter;
            button.classList.toggle("active", selected);
            button.setAttribute("aria-pressed", String(selected));
        }
        $("notificationEmpty").hidden = visibleItems.length > 0;
        $("notificationList").hidden = visibleItems.length === 0;
        $("notificationEmptyTitle").textContent = selectedFilter === "unread" ? "Bạn không có thông báo chưa đọc." : selectedFilter === "read" ? "Bạn chưa có thông báo đã đọc." : "Bạn chưa có thông báo nào.";
        $("notificationEmptySubtitle").hidden = selectedFilter !== "all";
        $("notificationList").replaceChildren();
        const fragment = document.createDocumentFragment();
        for (const item of visibleItems) {
            const button = document.createElement("button");
            button.type = "button";
            button.className = `recruiter-notification-item${isRead(item) ? "" : " unread"}`;
            const icon = textNode("recruiter-notification-icon", "");
            icon.textContent = "";
            icon.append(iconFor(item.LoaiThongBao));
            const body = document.createElement("span");
            body.className = "recruiter-notification-body";
            body.append(textNode("recruiter-notification-title", item.TieuDe), textNode("recruiter-notification-content", item.NoiDung), textNode("recruiter-notification-time", dateText(item.NgayTao)));
            button.append(icon, body);
            if (!isRead(item)) {
                const dot = textNode("recruiter-notification-dot", "");
                dot.textContent = "";
                dot.setAttribute("aria-label", "Chưa đọc");
                button.append(dot);
            }
            button.addEventListener("click", () => { void openNotification(item); });
            fragment.append(button);
        }
        $("notificationList").append(fragment);
        updateControls();
    }
    function handleAuthorizationError(error) {
        if (error.status === 401 || error.status === 403 || sessionToken !== localStorage.getItem("access_token")) {
            canUseInbox = false;
            notifications = [];
            $("notificationList").replaceChildren();
            $("notificationData").hidden = true;
            document.querySelector(".recruiter-sidebar").hidden = true;
            document.body.classList.add("notifications-standalone");
        }
    }
    function currentSession() {
        if (sessionToken && sessionToken === localStorage.getItem("access_token")) return true;
        handleAuthorizationError({ status: 401 });
        showMessage("Phiên đăng nhập đã thay đổi. Vui lòng tải lại trang hoặc đăng nhập lại.", "error");
        updateControls();
        return false;
    }
    async function loadNotifications() {
        if (!currentSession()) return;
        if (loading || markingAll || markingIds.size > 0) return;
        loading = true;
        canUseInbox = false;
        $("notificationLoading").hidden = false;
        $("notificationData").hidden = true;
        $("notificationError").hidden = true;
        showMessage();
        updateControls();
        try {
            const onboarding = await requestApi("/nha-tuyen-dung/onboarding-status");
            if (!knownStatuses.has(onboarding.onboarding_status)) throw new Error("Trạng thái tài khoản Nhà tuyển dụng không hợp lệ.");
            const member = onboarding.onboarding_status === "DA_THUOC_CONG_TY";
            if (member && (!Number.isSafeInteger(onboarding.data?.CongTyID) || onboarding.data.CongTyID <= 0)) throw new Error("Thông tin công ty không hợp lệ.");
            if (!Number.isSafeInteger(onboarding.data?.NhaTuyenDungID) || onboarding.data.NhaTuyenDungID <= 0) throw new Error("Hồ sơ Nhà tuyển dụng không hợp lệ.");
            document.body.classList.remove("notifications-standalone");
            document.querySelector(".recruiter-sidebar").hidden = false;
            const result = await requestApi("/thong-bao");
            if (!Array.isArray(result.data) || result.data.some(item => !item || !Number.isSafeInteger(item.ThongBaoID) || item.ThongBaoID <= 0)) throw new Error("Danh sách thông báo không hợp lệ.");
            notifications = result.data;
            canUseInbox = true;
            render();
            $("notificationData").hidden = false;
            void window.refreshRecruiterNotificationBadge?.(unreadCount());
        } catch (error) {
            handleAuthorizationError(error);
            $("notificationErrorMessage").textContent = error.message;
            $("notificationError").hidden = false;
        } finally {
            loading = false;
            $("notificationLoading").hidden = true;
            updateControls();
        }
    }
    async function openNotification(item) {
        if (!currentSession()) return;
        if (!canUseInbox || loading || markingAll || markingIds.size > 0) return;
        const link = safeInternalLink(item.LienKet);
        if (isRead(item)) {
            if (link) window.location.assign(link);
            return;
        }
        markingIds.add(item.ThongBaoID);
        showMessage();
        updateControls();
        try {
            await requestApi(`/thong-bao/${item.ThongBaoID}/da-doc`, "PUT");
            item.DaDoc = true;
            render();
            void window.refreshRecruiterNotificationBadge?.(unreadCount());
            if (link) window.location.assign(link);
        } catch (error) {
            handleAuthorizationError(error);
            showMessage(error.message, "error");
        } finally {
            markingIds.delete(item.ThongBaoID);
            updateControls();
        }
    }
    async function markAllAsRead() {
        if (!currentSession()) return;
        if (!canUseInbox || loading || markingAll || markingIds.size > 0 || unreadCount() === 0) return;
        markingAll = true;
        showMessage();
        updateControls();
        try {
            const result = await requestApi("/thong-bao/da-doc/tat-ca", "PUT");
            for (const item of notifications) item.DaDoc = true;
            render();
            showMessage(result.message || "Đã đánh dấu tất cả thông báo là đã đọc.", "success");
            void window.refreshRecruiterNotificationBadge?.(0);
        } catch (error) {
            handleAuthorizationError(error);
            showMessage(error.message, "error");
        } finally {
            markingAll = false;
            updateControls();
        }
    }
    for (const button of filters) {
        button.addEventListener("click", () => {
            if (!currentSession()) return;
            if (loading) return;
            selectedFilter = button.dataset.notificationFilter;
            render();
        });
    }
    $("notificationReload").addEventListener("click", () => { void loadNotifications(); });
    $("notificationRetry").addEventListener("click", () => { void loadNotifications(); });
    $("notificationMarkAll").addEventListener("click", () => { void markAllAsRead(); });
    window.addEventListener("storage", event => {
        if (event.key === "access_token" || event.key === null) currentSession();
    });
    function refreshVisibleNotifications() {
        if (document.visibilityState !== "visible" || !currentSession()) return;
        void loadNotifications();
    }
    window.addEventListener("focus", refreshVisibleNotifications);
    document.addEventListener("visibilitychange", refreshVisibleNotifications);
    window.addEventListener("pageshow", event => {
        if (event.persisted) refreshVisibleNotifications();
    });
    void loadNotifications();
})();
