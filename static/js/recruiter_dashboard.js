"use strict";


let dashboardApplications = [];
let dashboardJobs = [];
let currentCompanyId = null;
let currentRecruiterId = null;


/* =========================================================
   BASIC HELPERS
========================================================= */

function getToken() {
    return localStorage.getItem("access_token");
}


function esc(value) {
    return String(value ?? "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#039;");
}


function norm(value) {
    return String(value || "")
        .trim()
        .toUpperCase();
}


function showDashboardMessage(text, type = "info") {
    const box =
        document.getElementById("dashboardMessage");

    if (!box) return;

    box.textContent = text;
    box.className =
        "dashboard-message show " + type;
}


function fmtDate(value) {
    return window.formatVietnamDate(value, { fallback: "--" });
}


/* =========================================================
   USER
========================================================= */

function loadUserInfo() {

    const raw =
        localStorage.getItem("user");

    if (!raw) return;

    try {

        const user =
            JSON.parse(raw);

        const name =
            user.HoTen ||
            user.Email ||
            "Nhà tuyển dụng";

        const userName =
            document.getElementById("userName");

        const welcomeName =
            document.getElementById("welcomeName");

        const avatar =
            document.getElementById("userAvatar");

        if (userName) {
            userName.textContent = name;
        }

        if (welcomeName) {
            welcomeName.textContent = name;
        }

        const words =
            name.trim().split(/\s+/);

        const avatarText =
            words.length >= 2
                ? (
                    words[words.length - 2][0] +
                    words[words.length - 1][0]
                )
                : (
                    name[0] || "N"
                );

        if (avatar) {
            avatar.textContent =
                avatarText.toUpperCase();
        }

    } catch (error) {

        console.error(
            "Không đọc được thông tin người dùng:",
            error
        );
    }
}


/* =========================================================
   COMPANY
========================================================= */

function dashboardPositiveId(value) {
    if ((typeof value !== "number" && typeof value !== "string") ||
        String(value).trim() === "") return null;
    const id = Number(value);
    return Number.isSafeInteger(id) && id > 0 ? id : null;
}


async function fetchDashboardData(url, token, fallbackMessage) {
    let response;
    try {
        response = await fetch(url, {
            headers: { Authorization: "Bearer " + token },
            cache: "no-store"
        });
    } catch {
        throw new Error("Không thể kết nối đến máy chủ. Vui lòng thử lại.");
    }
    if (getToken() !== token) {
        throw new Error("Phiên đăng nhập đã thay đổi. Vui lòng tải lại trang.");
    }
    const result = await response.json().catch(() => null);
    if (response.status === 401) {
        throw new Error("Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.");
    }
    if (response.status === 403) {
        throw new Error(result?.message || "Bạn không có quyền truy cập dữ liệu này.");
    }
    if (!response.ok || result?.success !== true) {
        throw new Error(result?.message || fallbackMessage);
    }
    return result;
}


function dashboardJobInScope(job) {
    if (currentRecruiterId === null) return false;
    if (currentCompanyId !== null) {
        return dashboardPositiveId(job.CongTyID) === currentCompanyId;
    }
    return job.CongTyID === null &&
        dashboardPositiveId(job.NguoiDangID) === currentRecruiterId;
}


async function loadCompanyContext() {

    currentCompanyId = null;
    currentRecruiterId = null;

    const token =
        getToken();

    if (!token) {
        showDashboardMessage(
            "Vui lòng đăng nhập để kiểm tra trạng thái công ty.",
            "error"
        );
        return false;
    }

    try {

        const result = await fetchDashboardData(
            "/nha-tuyen-dung/onboarding-status", token,
            "Không thể kiểm tra hồ sơ nhà tuyển dụng. Vui lòng thử lại."
        );

        const onboardingStatus =
            result.onboarding_status;

        const personalStatuses = [
            "CHUA_THUOC_CONG_TY", "CHO_DUYET_THAM_GIA", "CHO_DUYET_XAC_MINH"
        ];
        if (onboardingStatus !== "DA_THUOC_CONG_TY" &&
            !personalStatuses.includes(onboardingStatus)) {
            throw new Error(
                "Trạng thái công ty chưa hợp lệ. Vui lòng tải lại trang."
            );
        }

        const data = result.data || {};
        const recruiterId = dashboardPositiveId(data.NhaTuyenDungID);
        if (recruiterId === null) {
            throw new Error("Không xác định được hồ sơ nhà tuyển dụng hiện tại.");
        }
        const isMember = onboardingStatus === "DA_THUOC_CONG_TY";
        const companyId = isMember ? dashboardPositiveId(data.CongTyID) : null;
        if (isMember && (companyId === null ||
            ![true, false, 0, 1].includes(data.LaQuanTriVien))) {
            throw new Error("Thông tin thành viên công ty không hợp lệ.");
        }
        currentRecruiterId = recruiterId;
        currentCompanyId = companyId;
        document.getElementById("companyWelcome").textContent = isMember
            ? "Theo dõi hoạt động tuyển dụng tại " + (data.TenCongTy || "công ty của bạn") + "."
            : "Đăng tin và quản lý tuyển dụng cá nhân ngay, không cần công ty.";
        document.getElementById("candidateScopeDescription").textContent = isMember
            ? "Hồ sơ ứng tuyển bạn được quản lý trong công ty"
            : "Hồ sơ ứng tuyển vào các tin cá nhân của bạn";
        document.getElementById("recentJobsDescription").textContent = isMember
            ? "Các vị trí tuyển dụng mới nhất của công ty."
            : "Các tin tuyển dụng cá nhân gần đây của bạn.";
        const setup = document.getElementById("personalRecruiterSetup");
        setup.hidden = isMember;
        const setupStatus = {
            CHUA_THUOC_CONG_TY: "Bạn đang tuyển dụng với tư cách cá nhân. Có thể thiết lập công ty bất cứ khi nào cần.",
            CHO_DUYET_THAM_GIA: "Yêu cầu tham gia công ty đang chờ duyệt. Bạn vẫn có thể đăng tin và tuyển dụng cá nhân.",
            CHO_DUYET_XAC_MINH: "Hồ sơ doanh nghiệp đang chờ xác minh. Bạn vẫn có thể đăng tin và tuyển dụng cá nhân."
        };
        document.getElementById("personalRecruiterSetupStatus").textContent = setupStatus[onboardingStatus] || "";
        const listPath = isMember
            ? "/nha-tuyen-dung/viec-lam-page"
            : "/nha-tuyen-dung/viec-lam-cua-toi-page";
        document.querySelectorAll("[data-dashboard-job-list]").forEach(link => {
            link.href = listPath + (link.dataset.jobStatus ? "?trang_thai=" + link.dataset.jobStatus : "");
        });

        return true;

    } catch (error) {

        console.warn(
            "Không tải được trạng thái công ty:",
            error
        );

        showDashboardMessage(
            error.message ||
            "Không thể kiểm tra trạng thái công ty. Vui lòng thử lại.",
            "error"
        );
        return false;
    }
}


/* =========================================================
   APPLICATIONS
========================================================= */

function applicationStatusLabel(value) {

    const status =
        norm(value);

    const labels = {
        TIEP_NHAN: "Tiếp nhận",
        DA_NOP: "Tiếp nhận",
        DA_XEM: "Đã xem",
        DUYET_HO_SO: "Đã duyệt hồ sơ",
        CAN_NHAC: "Cân nhắc",
        PHU_HOP: "Phù hợp",
        CHUA_PHU_HOP: "Chưa phù hợp",
        RUT_HO_SO: "Đã rút hồ sơ"
    };

    return (
        labels[status] ||
        value ||
        "Chưa xác định"
    );
}


function applicationStatusClass(value) {

    const status =
        norm(value);

    if (
        status === "TIEP_NHAN" ||
        status === "DA_NOP"
    ) {
        return "new";
    }

    if (
        status === "PHU_HOP" ||
        status === "DUYET_HO_SO"
    ) {
        return "good";
    }

    return "";
}


async function loadApplications() {

    const token =
        getToken();

    const body =
        document.getElementById(
            "recentCandidates"
        );

    if (!token) {

        if (body) {
            body.innerHTML = `
                <tr>
                    <td colspan="5">
                        <div class="dashboard-empty">
                            Bạn chưa đăng nhập.
                        </div>
                    </td>
                </tr>
            `;
        }

        return;
    }

    try {

        const result = await fetchDashboardData(
            "/nha-tuyen-dung/don-ung-tuyen", token,
            "Không thể tải hồ sơ ứng viên."
        );
        if (!Array.isArray(result.data)) {
            throw new Error("Dữ liệu hồ sơ ứng viên không hợp lệ.");
        }

        dashboardApplications =
            result.data.filter(item => currentCompanyId !== null
                ? dashboardPositiveId(item.CongTyID) === currentCompanyId
                : item.CongTyID === null);


        /* ---------------------------------------------
           STATISTICS
        --------------------------------------------- */

        document.getElementById(
            "statTotalCandidates"
        ).textContent =
            dashboardApplications.length;


        const newCount =
            dashboardApplications.filter(
                item => {
                    const status =
                        norm(item.TrangThai);

                    return (
                        status === "TIEP_NHAN" ||
                        status === "DA_NOP"
                    );
                }
            ).length;


        document.getElementById(
            "statNewCandidates"
        ).textContent =
            newCount;


        renderRecentCandidates();

    } catch (error) {

        console.error(error);

        if (body) {

            body.innerHTML = `
                <tr>
                    <td colspan="5">
                        <div class="dashboard-empty">
                            ${esc(error.message)}
                        </div>
                    </td>
                </tr>
            `;
        }
    }
}


function renderRecentCandidates() {

    const body =
        document.getElementById(
            "recentCandidates"
        );

    if (!body) return;


    /*
        "H? s? m?i" ch? g?m h? s? v?a ti?p nh?n,
        ch?a ???c nh? tuy?n d?ng x? l?.
    */
    const newApplications =
        dashboardApplications.filter(
            item => {
                const status =
                    norm(item.TrangThai);

                return (
                    status === "TIEP_NHAN" ||
                    status === "DA_NOP"
                );
            }
        );


    if (!newApplications.length) {

        body.innerHTML = `
            <tr>
                <td colspan="5">
                    <div class="dashboard-empty">
                        Chưa có hồ sơ mới cần xử lý.
                    </div>
                </td>
            </tr>
        `;

        return;
    }


    const data =
        [...newApplications]
            .sort(
                (a, b) =>
                    new Date(
                        b.NgayUngTuyen || 0
                    ) -
                    new Date(
                        a.NgayUngTuyen || 0
                    )
            )
            .slice(0, 5);


    body.innerHTML =
        data.map(item => {

            const status =
                applicationStatusLabel(
                    item.TrangThai
                );

            const statusClass =
                applicationStatusClass(
                    item.TrangThai
                );

            return `
                <tr>

                    <td>
                        <div class="candidate-name">
                            ${esc(
                                item.HoTen ||
                                "Ứng viên"
                            )}
                        </div>

                        <div class="candidate-email">
                            ${esc(
                                item.EmailUngVien ||
                                ""
                            )}
                        </div>
                    </td>

                    <td>
                        ${esc(
                            item.TieuDe ||
                            "--"
                        )}
                    </td>

                    <td>
                        ${fmtDate(
                            item.NgayUngTuyen
                        )}
                    </td>

                    <td>
                        <span
                            class="application-status ${statusClass}"
                        >
                            ${esc(status)}
                        </span>
                    </td>

                    <td>
                        <a
                            href="/nha-tuyen-dung/ung-vien-page"
                            class="btn-small"
                        >
                            Xem hồ sơ
                        </a>
                    </td>

                </tr>
            `;

        }).join("");
}


/* =========================================================
   JOBS
========================================================= */

function isExpired(job) {

    const deadline = window.VietnamDateUtils.datePart(job?.HanUngTuyen);
    const today = window.VietnamDateUtils.todayISO();

    // SQL deadlines include the whole calendar day in Vietnam.
    return Boolean(deadline && deadline < today);
}


function effectiveJobStatus(job) {

    const status = norm(job.TrangThai);
    if (["DANG_TUYEN", "TAM_DUNG"].includes(status) && isExpired(job)) {
        return "HET_HAN";
    }
    return status;
}


function jobCategory(job) {

    const status =
        effectiveJobStatus(job);

    if (
        status === "HET_HAN" ||
        status === "DA_DONG"
    ) {
        return "ENDED";
    }

    if (
        status === "TAM_DUNG"
    ) {
        return "PAUSED";
    }

    if (
        status === "DANG_TUYEN"
    ) {
        return "ACTIVE";
    }

    return "OTHER";
}


function jobStatusLabel(job) {

    const status =
        effectiveJobStatus(job);

    if (status === "DANG_TUYEN") {
        return "Đang tuyển";
    }

    if (status === "TAM_DUNG") {
        return "Tạm dừng";
    }

    if (status === "HET_HAN") {
        return "Hết hạn";
    }

    if (status === "DA_DONG") {
        return "Đã đóng";
    }

    return (
        job.TrangThai ||
        "Chưa xác định"
    );
}


function jobStatusClass(job) {

    const category =
        jobCategory(job);

    if (category === "ACTIVE") {
        return "active";
    }

    if (category === "PAUSED") {
        return "paused";
    }

    return "ended";
}


async function loadJobs() {

    const recentBox =
        document.getElementById(
            "recentJobs"
        );

    try {

        const result = await fetchDashboardData(
            "/viec-lam?chi_doc=1", getToken(), "Không thể tải tin tuyển dụng."
        );
        if (!Array.isArray(result.data)) {
            throw new Error("Dữ liệu tin tuyển dụng không hợp lệ.");
        }


        let jobs =
            Array.isArray(result.data)
                ? result.data
                : (
                    Array.isArray(result)
                        ? result
                        : []
                );


        // Membership chỉ lấy từ onboarding-status; không suy ra từ tin/hồ sơ.
        jobs = jobs.filter(dashboardJobInScope);


        dashboardJobs =
            jobs;


        updateJobStats();

        renderRecentJobs();

    } catch (error) {

        console.error(error);

        if (recentBox) {

            recentBox.innerHTML = `
                <div class="dashboard-empty">
                    ${esc(error.message)}
                </div>
            `;
        }
    }
}


function updateJobStats() {

    const total =
        dashboardJobs.length;

    const active =
        dashboardJobs.filter(
            job =>
                jobCategory(job) ===
                "ACTIVE"
        ).length;

    const paused =
        dashboardJobs.filter(
            job =>
                jobCategory(job) ===
                "PAUSED"
        ).length;

    const ended =
        dashboardJobs.filter(
            job =>
                jobCategory(job) ===
                "ENDED"
        ).length;


    document.getElementById(
        "statTotalJobs"
    ).textContent =
        total;

    document.getElementById(
        "statActiveJobs"
    ).textContent =
        active;

    document.getElementById(
        "statPausedJobs"
    ).textContent =
        paused;

    document.getElementById(
        "statEndedJobs"
    ).textContent =
        ended;
}


function renderRecentJobs() {

    const box =
        document.getElementById(
            "recentJobs"
        );

    if (!box) return;


    if (!dashboardJobs.length) {

        box.innerHTML = `
            <div class="dashboard-empty">
                Chưa có tin tuyển dụng để hiển thị.
            </div>
        `;

        return;
    }


    const jobs =
        [...dashboardJobs]
            .sort(
                (a, b) =>
                    new Date(
                        b.NgayDang || 0
                    ) -
                    new Date(
                        a.NgayDang || 0
                    )
            )
            .slice(0, 5);


    box.innerHTML =
        jobs.map(job => {

            const statusClass =
                jobStatusClass(job);

            const statusLabel =
                jobStatusLabel(job);

            return `
                <div class="recent-job">

                    <div class="job-info">

                        <div class="job-title">
                            ${esc(
                                job.TieuDe ||
                                "Tin tuyển dụng"
                            )}
                        </div>

                        <div class="job-meta">
                            ${job.CongTyID === null ? "Tin cá nhân" : esc(job.TenCongTy || "Tin công ty")}
                            &nbsp;•&nbsp;
                            Đăng:
                            ${fmtDate(job.NgayDang)}
                            &nbsp;•&nbsp;
                            Hạn:
                            ${fmtDate(job.HanUngTuyen)}
                        </div>

                    </div>

                    <span
                        class="job-status ${statusClass}"
                    >
                        ${esc(statusLabel)}
                    </span>

                </div>
            `;

        }).join("");
}


/* =========================================================
   NOTIFICATIONS
========================================================= */

async function loadNotifications() {

    const token =
        getToken();

    const box =
        document.getElementById(
            "recentNotifications"
        );

    if (!box) return;


    if (!token) {

        box.innerHTML = `
            <div class="dashboard-empty">
                Chưa đăng nhập.
            </div>
        `;

        return;
    }


    try {

        const result = await fetchDashboardData(
            "/thong-bao?chi_doc=1", token, "Không thể tải thông báo."
        );


        const notifications =
            Array.isArray(result.data)
                ? result.data
                : [];


        if (!notifications.length) {

            box.innerHTML = `
                <div class="dashboard-empty">
                    Chưa có thông báo.
                </div>
            `;

            return;
        }


        const data =
            notifications.slice(0, 5);


        box.innerHTML =
            data.map(item => {

                const text =
                    item.NoiDung ||
                    item.TieuDe ||
                    item.ThongBao ||
                    "Bạn có một thông báo mới.";

                const date =
                    item.NgayTao ||
                    item.ThoiGian ||
                    item.NgayGui;

                return `
                    <div class="notification-item">

                        <div class="notification-icon">
                            &#128276;
                        </div>

                        <div class="notification-content">

                            <div class="notification-text">
                                ${esc(text)}
                            </div>

                            <div class="notification-time">
                                ${fmtDate(date)}
                            </div>

                        </div>

                    </div>
                `;

            }).join("");


    } catch (error) {

        console.error(error);

        box.innerHTML = `
            <div class="dashboard-empty">
                ${esc(error.message || "Chưa thể tải thông báo.")}
            </div>
        `;
    }
}


/* =========================================================
   INITIALIZE
========================================================= */

async function initRecruiterDashboard() {

    loadUserInfo();

    const hasRecruiterContext =
        await loadCompanyContext();

    if (hasRecruiterContext !== true) {
        ["recentJobs", "recentNotifications"].forEach(id => {
            document.getElementById(id).innerHTML = '<div class="dashboard-empty">Không thể tải dữ liệu. Vui lòng tải lại trang sau khi kiểm tra phiên đăng nhập.</div>';
        });
        document.getElementById("recentCandidates").innerHTML = '<tr><td colspan="5"><div class="dashboard-empty">Chưa xác định được phạm vi tuyển dụng.</div></td></tr>';
        return;
    }

    await Promise.all([
        loadApplications(),
        loadNotifications(),
        loadJobs()
    ]);
}


document.addEventListener(
    "DOMContentLoaded",
    initRecruiterDashboard
);
