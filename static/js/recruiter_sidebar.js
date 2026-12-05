"use strict";

(() => {
    function initializeRecruiterSidebar() {
        if (window.__recruiterSidebarInitialized) return;

        const sidebar = document.querySelector(".recruiter-sidebar");
        const membersMenu = document.getElementById("recruiterMembersMenu");
        const joinRequestMenu = document.getElementById("recruiterJoinRequestMenu");
        const joinRequestBadge = document.getElementById("recruiterJoinRequestBadge");
        const notificationBadge = document.getElementById("notificationUnreadBadge");
        const companyJobsMenu = document.getElementById("recruiterCompanyJobsMenu");
        const companyInfoMenu = document.getElementById("recruiterCompanyInfoMenu");
        const companySetupMenu = document.getElementById("recruiterCompanySetupMenu");
        if (!sidebar || !membersMenu || !joinRequestMenu || !joinRequestBadge) return;
        window.__recruiterSidebarInitialized = true;

        const isNotificationsPage = window.location.pathname === "/nha-tuyen-dung/thong-bao-page";
        const notificationCountUrl = "/thong-bao/chua-doc/tong?chi_doc=1";
        const nonMemberStatuses = new Set([
            "CHUA_THUOC_CONG_TY",
            "CHO_DUYET_THAM_GIA",
            "CHO_DUYET_XAC_MINH"
        ]);
        let authorizedCompanyId = null;
        let authorizedToken = null;
        let pollTimer = null;
        let running = null;
        let refreshQueued = false;

        function renderCompanyMenus(member) {
            if (companyJobsMenu) companyJobsMenu.hidden = !member;
            if (companyInfoMenu) companyInfoMenu.hidden = !member;
            if (companySetupMenu) companySetupMenu.hidden = member;
        }

        function renderBadge(count) {
            const visible = count > 0;
            joinRequestBadge.textContent = visible ? (count > 99 ? "99+" : String(count)) : "";
            joinRequestBadge.hidden = !visible;
            joinRequestBadge.classList.toggle("show", visible);
            if (visible) {
                const label = `${count} yêu cầu tham gia đang chờ duyệt`;
                joinRequestBadge.setAttribute("aria-label", label);
                joinRequestBadge.title = label;
            } else {
                joinRequestBadge.removeAttribute("aria-label");
                joinRequestBadge.removeAttribute("title");
            }
        }

        function stopPolling() {
            if (pollTimer !== null) {
                window.clearInterval(pollTimer);
                pollTimer = null;
            }
        }

        function hideProtectedMenu() {
            membersMenu.hidden = true;
            joinRequestMenu.hidden = true;
            renderBadge(0);
            authorizedCompanyId = null;
            authorizedToken = null;
            stopPolling();
        }

        function startPolling() {
            if (pollTimer !== null) return;
            pollTimer = window.setInterval(() => {
                if (document.visibilityState !== "visible") return;
                if (authorizedToken !== localStorage.getItem("access_token")) {
                    hideProtectedMenu();
                    renderCompanyMenus(false);
                    void window.refreshRecruiterJoinRequestBadge();
                    return;
                }
                if (authorizedCompanyId !== null) void window.refreshRecruiterJoinRequestBadge();
            }, 60000);
        }

        function assertCurrentSession(token) {
            if (token !== localStorage.getItem("access_token")) {
                const error = new Error("Phiên đăng nhập đã thay đổi.");
                error.staleSession = true;
                throw error;
            }
        }

        async function getSidebarData(url, token) {
            const response = await fetch(url, {
                method: "GET",
                headers: { Authorization: `Bearer ${token}` },
                cache: "no-store"
            });
            assertCurrentSession(token);
            if (!response.ok) {
                const error = new Error(`Không thể tải dữ liệu sidebar (HTTP ${response.status}).`);
                error.status = response.status;
                throw error;
            }
            const result = await response.json();
            assertCurrentSession(token);
            if (result?.success !== true) throw new Error("Dữ liệu sidebar không hợp lệ.");
            return result;
        }

        async function updateSidebar() {
            const token = localStorage.getItem("access_token");
            if (!token) {
                hideProtectedMenu();
                renderCompanyMenus(false);
                return;
            }
            if (authorizedToken !== token) {
                hideProtectedMenu();
                renderCompanyMenus(false);
            }

            try {
                const result = await getSidebarData("/nha-tuyen-dung/onboarding-status", token);
                const status = result.onboarding_status;

                if (nonMemberStatuses.has(status)) {
                    hideProtectedMenu();
                    if (!Number.isSafeInteger(result.data?.NhaTuyenDungID) || result.data.NhaTuyenDungID <= 0) {
                        throw new Error("Hồ sơ Nhà tuyển dụng trong sidebar không hợp lệ.");
                    }
                    renderCompanyMenus(false);
                    sidebar.hidden = false;
                    if (isNotificationsPage) document.body.classList.remove("notifications-standalone");
                    return;
                }

                if (status !== "DA_THUOC_CONG_TY") {
                    hideProtectedMenu();
                    throw new Error("Trạng thái onboarding không hợp lệ.");
                }

                const companyId = result.data?.CongTyID;
                if (!Number.isSafeInteger(companyId) || companyId <= 0) {
                    hideProtectedMenu();
                    throw new Error("Thông tin công ty trong sidebar không hợp lệ.");
                }
                sidebar.hidden = false;
                renderCompanyMenus(true);
                if (isNotificationsPage) document.body.classList.remove("notifications-standalone");
                const isAdmin = result.data?.LaQuanTriVien === true || result.data?.LaQuanTriVien === 1;
                if (!isAdmin) {
                    hideProtectedMenu();
                    return;
                }

                if (authorizedCompanyId !== companyId || authorizedToken !== token) renderBadge(0);
                authorizedCompanyId = companyId;
                authorizedToken = token;
                membersMenu.hidden = false;
                joinRequestMenu.hidden = false;
                startPolling();

                const requests = await getSidebarData("/cong-ty/yeu-cau-tham-gia", token);
                if (requests.CongTyID !== companyId || !Array.isArray(requests.data)) {
                    hideProtectedMenu();
                    throw new Error("Danh sách yêu cầu tham gia không đúng phạm vi công ty.");
                }

                // A refresh after approve/reject must supersede an older in-flight count.
                if (!refreshQueued) renderBadge(requests.data.length);
            } catch (error) {
                if (error.staleSession || token !== localStorage.getItem("access_token")) {
                    hideProtectedMenu();
                    renderCompanyMenus(false);
                    refreshQueued = true;
                    return;
                }
                if (error.status === 401 || error.status === 403) {
                    hideProtectedMenu();
                    renderCompanyMenus(false);
                    return;
                }
                hideProtectedMenu();
                renderCompanyMenus(false);
                renderBadge(0);
                console.error("Chưa cập nhật được yêu cầu tham gia ở sidebar:", error);
            }
        }

        window.refreshRecruiterJoinRequestBadge = function () {
            if (running) {
                refreshQueued = true;
                renderBadge(0);
                return running;
            }

            async function update() {
                do {
                    refreshQueued = false;
                    await updateSidebar();
                } while (refreshQueued);
            }

            running = update().finally(() => {
                running = null;
                if (refreshQueued) return window.refreshRecruiterJoinRequestBadge();
            });
            return running;
        };

        // Personal notification counts never share company-admin authorization or join-request state.
        let notificationRunning = null;
        let notificationQueued = false;
        let notificationRevision = 0;

        function renderNotificationBadge(count) {
            if (!notificationBadge) return;
            const visible = count > 0;
            notificationBadge.textContent = visible ? (count > 99 ? "99+" : String(count)) : "";
            notificationBadge.hidden = !visible;
            notificationBadge.classList.toggle("show", visible);
            if (visible) {
                const label = `${count} thông báo chưa đọc`;
                notificationBadge.setAttribute("aria-label", label);
                notificationBadge.title = label;
            } else {
                notificationBadge.removeAttribute("aria-label");
                notificationBadge.removeAttribute("title");
            }
        }

        async function updateNotificationBadge(revision) {
            const token = localStorage.getItem("access_token");
            if (!token) {
                renderNotificationBadge(0);
                return;
            }
            try {
                const result = await getSidebarData(notificationCountUrl, token);
                const count = result.total;
                if (!Number.isSafeInteger(count) || count < 0) {
                    throw new Error("Số thông báo chưa đọc không hợp lệ.");
                }
                if (revision === notificationRevision && !notificationQueued) renderNotificationBadge(count);
            } catch (error) {
                if (error.staleSession || token !== localStorage.getItem("access_token")) {
                    renderNotificationBadge(0);
                    return;
                }
                if (error.status === 401 || error.status === 403) {
                    renderNotificationBadge(0);
                    return;
                }
                console.error("Chưa cập nhật được số thông báo chưa đọc:", error);
            }
        }

        window.refreshRecruiterNotificationBadge = function (knownUnreadCount) {
            notificationRevision += 1;
            // A successful mark-read updates the badge immediately; the GET then reconciles new events.
            if (Number.isSafeInteger(knownUnreadCount) && knownUnreadCount >= 0) {
                renderNotificationBadge(knownUnreadCount);
            }
            if (notificationRunning) {
                notificationQueued = true;
                return notificationRunning;
            }
            async function update() {
                do {
                    notificationQueued = false;
                    await updateNotificationBadge(notificationRevision);
                } while (notificationQueued);
            }
            notificationRunning = update().finally(() => {
                notificationRunning = null;
                if (notificationQueued) return window.refreshRecruiterNotificationBadge();
            });
            return notificationRunning;
        };

        renderNotificationBadge(0);
        void window.refreshRecruiterNotificationBadge();
        window.addEventListener("focus", () => { void window.refreshRecruiterNotificationBadge(); });
        document.addEventListener("visibilitychange", () => {
            if (document.visibilityState === "visible") void window.refreshRecruiterNotificationBadge();
        });
        window.addEventListener("storage", event => {
            if (event.key !== "access_token" && event.key !== null) return;
            renderNotificationBadge(0);
            if (document.visibilityState === "visible") void window.refreshRecruiterNotificationBadge();
        });

        hideProtectedMenu();
        renderCompanyMenus(false);
        void window.refreshRecruiterJoinRequestBadge();
        window.addEventListener("focus", () => { void window.refreshRecruiterJoinRequestBadge(); });
        document.addEventListener("visibilitychange", () => {
            if (document.visibilityState === "visible") void window.refreshRecruiterJoinRequestBadge();
        });
        window.addEventListener("storage", event => {
            if (event.key !== "access_token" && event.key !== null) return;
            hideProtectedMenu();
            renderCompanyMenus(false);
            if (document.visibilityState === "visible") void window.refreshRecruiterJoinRequestBadge();
        });
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", initializeRecruiterSidebar, { once: true });
    } else {
        initializeRecruiterSidebar();
    }
})();
