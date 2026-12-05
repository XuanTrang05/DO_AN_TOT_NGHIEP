"use strict";

// Public display only. Ownership and verification always come from the API.
(() => {
    const text = value => typeof value === "string" ? value.trim() : "";
    const personal = job => job?.CongTyID === null;
    const companyId = job => Number.isSafeInteger(job?.CongTyID) && job.CongTyID > 0;
    function name(job) {
        if (personal(job)) return text(job.TenNguoiDang) || "Nhà tuyển dụng cá nhân";
        return text(job?.TenCongTy) || "Nhà tuyển dụng";
    }
    function verified(job) {
        return companyId(job) && job.TrangThaiXacMinh === "DA_XAC_MINH";
    }
    function badgeHtml(job) {
        if (personal(job)) return '<span class="job-publisher-badge personal">Nhà tuyển dụng cá nhân</span>';
        if (verified(job)) return '<span class="job-publisher-badge verified">Doanh nghiệp đã xác minh</span>';
        return "";
    }
    window.JobPublisher = Object.freeze({ name, personal, verified, badgeHtml });
})();
