/* Online CV form. No parser, matching, default-CV change or automatic save. */
(() => {
    "use strict";
    const SUCCESS = "CV đã được tạo thành công! CV đã được thêm vào mục quản lí CV";
    const MAX_PHOTO = 3 * 1024 * 1024;
    const sectionLimit = key => ["education", "languages"].includes(key) ? 30 : 40;
    const SECTIONS = [
        {key: "skills", title: "Kỹ năng", item: "kỹ năng", fields: [
            ["name", "Tên kỹ năng"], ["level", "Mức độ (nếu muốn khai)"], ["description", "Mô tả", "textarea"]]},
        {key: "education", title: "Học vấn", item: "mục học vấn", fields: [
            ["school", "Trường"], ["degree", "Bằng cấp / trình độ"], ["major", "Chuyên ngành"],
            ["start", "Bắt đầu", "date-text"], ["end", "Kết thúc", "date-text"], ["gpa", "GPA / xếp loại (số hoặc chữ)"],
            ["gpa_scale", "Thang điểm (nếu có)"], ["status", "Trạng thái", "select", [
                ["", "Chưa khai"], ["DANG_HOC", "Đang học"], ["DA_TOT_NGHIEP", "Đã tốt nghiệp"], ["CHUA_TOT_NGHIEP", "Chưa tốt nghiệp"]]]]},
        {key: "experience", title: "Kinh nghiệm làm việc", item: "công việc", fields: [
            ["company", "Công ty"], ["position", "Vị trí"], ["start", "Bắt đầu", "date-text"], ["end", "Kết thúc", "date-text"],
            ["current", "Đang làm công việc này", "checkbox"], ["type", "Loại kinh nghiệm (ví dụ: thực tập)"],
            ["description", "Mô tả công việc", "textarea"], ["achievements", "Thành tích", "textarea"]]},
        {key: "projects", title: "Dự án", item: "dự án", fields: [
            ["name", "Tên dự án"], ["role", "Vai trò"], ["start", "Bắt đầu", "date-text"], ["end", "Kết thúc", "date-text"],
            ["description", "Mô tả", "textarea"], ["technologies", "Công nghệ / kỹ năng sử dụng", "textarea"], ["url", "Liên kết (https://…)"]]},
        {key: "certificates", title: "Chứng chỉ", item: "chứng chỉ", fields: [
            ["name", "Tên chứng chỉ"], ["issuer", "Đơn vị cấp"], ["issued", "Ngày cấp", "date-text"], ["expires", "Hết hạn", "date-text"],
            ["status", "Trạng thái", "select", [["", "Chưa khai"], ["DA_CO", "Đã có"], ["DANG_HOC", "Đang học"], ["DANG_THI", "Đang thi"], ["HET_HAN", "Hết hạn"]]]]},
        {key: "languages", title: "Ngoại ngữ", item: "ngoại ngữ", fields: [
            ["name", "Ngôn ngữ"], ["level", "Trình độ (theo thông tin bạn khai)"], ["description", "Mô tả khả năng", "textarea"]]}
    ];

    function validateBasic(form) {
        if (!form.title.trim()) return "Vui lòng nhập tên CV.";
        if (!form.personal.full_name.trim()) return "Vui lòng nhập họ và tên.";
        if (form.personal.email && !/^[^\s@<>\"]+@[^\s@<>\"]+\.[^\s@<>\"]+$/.test(form.personal.email)) return "Email chưa đúng định dạng.";
        const phone = form.personal.phone;
        if (phone && (!/^\+?[0-9][0-9 ()\-.]{5,30}$/.test(phone) || !/^\d{7,15}$/.test(phone.replace(/\D/g, "")))) return "Số điện thoại chưa đúng định dạng.";
        return null;
    }
    function validPhotoSelection(file) {
        if (!file) return null;
        if (!["image/jpeg", "image/png"].includes(file.type)) return "Chỉ chọn ảnh JPEG hoặc PNG. Backend sẽ kiểm tra nội dung ảnh.";
        if (!file.size || file.size > MAX_PHOTO) return "Ảnh phải có dung lượng từ 1 byte đến 3 MB.";
        return null;
    }
    function savedResult(value) {
        const data = value?.data;
        if (value?.success !== true || !Number.isSafeInteger(data?.CVID) || data.CVID <= 0
            || typeof data.TieuDeCV !== "string" || !data.TieuDeCV.trim()
            || data.DownloadURL !== `/api/cv/${data.CVID}/tai-xuong`
            || data.SummaryURL !== `/phan-tich-cv-page?CVID=${data.CVID}`) return null;
        return data;
    }
    function downloadFilename(title) {
        const clean = title.replace(/[\x00-\x1f\x7f/\\:*?"<>|]/g, "_").replace(/[. ]+$/, "").slice(0, 180).trim();
        return (clean || "CV") + ".pdf";
    }
    const errors = {
        CV_BUILDER_REQUIRED: "Vui lòng kiểm tra các trường bắt buộc và tên của từng mục đã nhập.",
        CV_BUILDER_INVALID_EMAIL: "Email chưa đúng định dạng.", CV_BUILDER_INVALID_PHONE: "Số điện thoại chưa đúng định dạng.",
        CV_BUILDER_INVALID_DATE: "Thời gian cần có dạng YYYY, MM/YYYY hoặc DD/MM/YYYY và là ngày hợp lệ.",
        CV_BUILDER_REVERSED_DATE: "Thời gian kết thúc phải phù hợp với thời gian bắt đầu.",
        CV_BUILDER_CONFLICTING_DATE: "Công việc đang làm không được có ngày kết thúc.",
        CV_BUILDER_INVALID_PHOTO: "Ảnh không hợp lệ. Hãy chọn tệp JPEG hoặc PNG thật, tối đa 3 MB.",
        CV_BUILDER_PHOTO_DIMENSIONS: "Ảnh cần có mỗi chiều 16–4096 pixel, tối đa 12 triệu pixel.",
        CV_BUILDER_INVALID_URL: "Liên kết dự án cần bắt đầu bằng http:// hoặc https://.",
        CV_BUILDER_REQUEST_CONFLICT: "Mã lưu đã gắn với nội dung khác. Hãy kiểm tra Quản lý CV trước khi tiếp tục.",
        CV_BUILDER_SOURCE_INVALID: "Nguồn PDF của CV chưa được xác minh. Hãy kiểm tra Quản lý CV hoặc liên hệ hỗ trợ.",
        CV_BUILDER_READ_INVALID: "Chưa đọc lại được dữ liệu CV đã lưu. Không tạo lại CV; hãy kiểm tra Quản lý CV hoặc liên hệ hỗ trợ.",
        CV_BUILDER_INVALID_STATUS: "Trạng thái học vấn hoặc chứng chỉ chưa hợp lệ. Hãy chọn lại trạng thái trong biểu mẫu.",
        CV_BUILDER_INVALID_FIELD: "Có trường không đúng định dạng hoặc vượt giới hạn độ dài.",
        CV_BUILDER_FORM_TOO_LARGE: "Nội dung CV quá dài. Hãy rút gọn thông tin và thử lại."
    };

    function mount(document, environment) {
        const form = document.getElementById("cvBuilderForm");
        if (!form) return;
        const get = id => document.getElementById(id), rows = {};
        let photo = null, photoURL = null, previewURL = null, requestID = null;
        let busy = false, saved = null, uncertain = false;
        const token = () => environment.localStorage.getItem("access_token");
        const show = (message, type = "error") => { get("builderMessage").textContent = message; get("builderMessage").dataset.type = type; get("builderMessage").hidden = false; };
        const setBusy = state => { busy = state; get("builderFields").disabled = state || Boolean(saved) || uncertain; get("builderBusy").hidden = !state; };
        const revoke = key => { if (key) environment.URL.revokeObjectURL(key); };
        const changed = () => {
            if (busy || saved || uncertain) return;
            requestID = null;
            if (previewURL) {
                revoke(previewURL); previewURL = null; get("builderPreview").removeAttribute("src");
                get("builderPreviewPanel").hidden = true;
            }
        };
        function make(tag, text, cls) {
            const element = document.createElement(tag);
            if (text !== undefined) element.textContent = text;
            if (cls) element.className = cls;
            return element;
        }
        function addItem(section) {
            if (busy || saved || uncertain) return;
            const limit = sectionLimit(section.key);
            if (rows[section.key].length >= limit) { show(`Nhóm này tối đa ${limit} mục.`); return; }
            const item = make("div", undefined, "builder-item");
            const heading = make("div", undefined, "builder-item-heading");
            heading.appendChild(make("strong", section.title));
            const remove = make("button", "Xóa mục", "builder-remove"); remove.type = "button";
            heading.appendChild(remove); item.appendChild(heading);
            const grid = make("div", undefined, "builder-grid"), fields = {};
            for (const [name, labelText, type, options] of section.fields) {
                const label = make("label", labelText, type === "textarea" ? "builder-wide" : type === "checkbox" ? "builder-check" : "");
                const input = make(type === "textarea" ? "textarea" : type === "select" ? "select" : "input");
                input.name = section.key + "_" + name;
                input.setAttribute("aria-label", labelText);
                if (type === "select") for (const [value, text] of options) { const option = make("option", text); option.value = value; input.appendChild(option); }
                else if (type === "checkbox") input.type = "checkbox";
                else { if (type !== "textarea") input.type = "text"; input.maxLength = type === "textarea" ? 8000 : ["gpa", "gpa_scale"].includes(name) ? 100 : 500; }
                if (type === "date-text") input.placeholder = "YYYY, MM/YYYY hoặc DD/MM/YYYY";
                fields[name] = input; label.appendChild(input); grid.appendChild(label);
            }
            item.appendChild(grid);
            const record = {element: item, fields}; rows[section.key].push(record);
            remove.addEventListener("click", () => { if (busy || saved || uncertain) return; rows[section.key] = rows[section.key].filter(row => row !== record); item.remove(); changed(); });
            if (fields.current) fields.current.addEventListener("change", () => { fields.end.disabled = fields.current.checked; if (fields.current.checked) fields.end.value = ""; changed(); });
            get("builderList_" + section.key).appendChild(item); changed();
        }
        for (const section of SECTIONS) {
            rows[section.key] = [];
            const card = make("section", undefined, "builder-card"); card.appendChild(make("h2", section.title));
            card.appendChild(make("p", "Có thể để trống. Chỉ nhập thông tin bạn muốn khai trong CV.", "builder-help"));
            const list = make("div"); list.id = "builderList_" + section.key; card.appendChild(list);
            const add = make("button", "+ Thêm " + section.item); add.type = "button"; add.dataset.section = section.key;
            add.addEventListener("click", () => addItem(section)); card.appendChild(add); get("builderSections").appendChild(card);
        }
        function readForm() {
            const value = {version: 1, title: get("builderTitle").value.trim(), personal: {
                full_name: get("builderFullName").value.trim(), email: get("builderEmail").value.trim(), phone: get("builderPhone").value.trim()
            }, industry: get("builderIndustry").value.trim()};
            for (const section of SECTIONS) value[section.key] = rows[section.key].map(row => Object.fromEntries(
                Object.entries(row.fields).map(([name, field]) => [name, field.type === "checkbox" ? field.checked : field.value.trim()])
            )).filter(item => Object.values(item).some(Boolean));
            return value;
        }
        function multipart(value, save) {
            const body = new environment.FormData(); body.append("data", JSON.stringify(value));
            if (photo) body.append("photo", photo);
            if (save) {
                if (!requestID) requestID = environment.crypto.randomUUID();
                body.append("RequestID", requestID);
            }
            return body;
        }
        function markUncertain() {
            uncertain = true;
            show("Chưa xác minh được kết quả lưu. Không bấm lưu lại hoặc tạo lại CV. Hãy mở Quản lý CV để kiểm tra và liên hệ hỗ trợ nếu cần; dữ liệu đang nhập vẫn được giữ trên trang này.");
        }
        async function submit(save) {
            if (busy || saved || uncertain) return;
            if (!token()) { show("Bạn cần đăng nhập bằng tài khoản ứng viên để tạo CV. Nội dung đang nhập được giữ trên trang này."); return; }
            if (save && typeof environment.crypto?.randomUUID !== "function") { show("Trình duyệt chưa hỗ trợ mã lưu an toàn. Hãy mở website qua HTTPS hoặc localhost bằng Chrome mới; dữ liệu form được giữ nguyên."); return; }
            const value = readForm(), invalid = validateBasic(value);
            if (invalid) { show(invalid); return; }
            let posted = false;
            try {
                const body = multipart(value, save);
                setBusy(true); show(save ? "Đang tạo và lưu CV…" : "Đang tạo bản xem trước…", "info");
                posted = true;
                const response = await environment.fetch("/api/cv/tao-truc-tuyen" + (save ? "" : "/xem-truoc"), {
                    method: "POST", headers: {Authorization: "Bearer " + token()}, body, cache: "no-store"
                });
                if (!response.ok) {
                    let result = {}; try { result = await response.json(); } catch (_) { /* No untrusted server text in the UI. */ }
                    const code = result.code || result.error_code || result.error || result.message;
                    if (save && (String(code).includes("COMMIT") && String(code).includes("UNKNOWN"))) { markUncertain(); return; }
                    if (save && response.status >= 500 && !code) { markUncertain(); return; }
                    show(response.status === 401 ? "Phiên đăng nhập đã hết hạn. Hãy đăng nhập lại để tiếp tục; dữ liệu form chưa bị xóa."
                        : response.status === 403 ? "Chỉ tài khoản ứng viên được tạo CV."
                            : errors[code] || "Chưa hoàn tất thao tác. Dữ liệu form được giữ nguyên; hãy kiểm tra thông tin hoặc liên hệ hỗ trợ.");
                    return;
                }
                if (!save) {
                    const blob = await response.blob();
                    if (blob.type && !blob.type.toLowerCase().includes("application/pdf")) throw new Error("INVALID_PREVIEW");
                    revoke(previewURL); previewURL = environment.URL.createObjectURL(blob);
                    get("builderPreview").src = previewURL; get("builderPreviewPanel").hidden = false;
                    get("builderPreviewStatus").textContent = "Bản xem trước chưa được lưu. Kiểm tra thứ tự nội dung và xuống trang trước khi lưu.";
                    show("Đã tạo bản xem trước. Chưa thêm CV vào Quản lý CV.", "info");
                    return;
                }
                const result = await response.json();
                saved = savedResult(result);
                if (!saved) { markUncertain(); return; }
                get("builderSuccess").hidden = false; get("builderSummary").href = saved.SummaryURL;
                show(SUCCESS, "success");
                get("builderSuccess").scrollIntoView?.({behavior: "smooth", block: "start"});
            } catch (_) {
                if (save && posted) markUncertain();
                else show("Không tạo được bản xem trước. Dữ liệu form vẫn được giữ; hãy kiểm tra kết nối và thử lại khi sẵn sàng.");
            } finally { setBusy(false); }
        }
        form.addEventListener("input", changed); form.addEventListener("change", changed);
        form.addEventListener("submit", event => { event.preventDefault(); void submit(true); });
        get("builderPreviewButton").addEventListener("click", () => { void submit(false); });
        get("builderPhoto").addEventListener("change", () => {
            if (busy || saved || uncertain) return;
            const selected = get("builderPhoto").files[0], invalid = validPhotoSelection(selected);
            if (invalid) { get("builderPhoto").value = ""; show(invalid); return; }
            revoke(photoURL); photo = selected || null; photoURL = photo ? environment.URL.createObjectURL(photo) : null;
            get("builderPhotoPreview").hidden = !photo; get("builderRemovePhoto").hidden = !photo;
            if (photo) get("builderPhotoPreview").src = photoURL; else get("builderPhotoPreview").removeAttribute("src");
            changed();
        });
        get("builderRemovePhoto").addEventListener("click", () => {
            if (busy || saved || uncertain) return;
            revoke(photoURL); photoURL = null; photo = null; get("builderPhoto").value = "";
            get("builderPhotoPreview").removeAttribute("src"); get("builderPhotoPreview").hidden = true; get("builderRemovePhoto").hidden = true; changed();
        });
        get("builderDownload").addEventListener("click", async () => {
            if (!saved || get("builderDownload").disabled) return;
            get("builderDownload").disabled = true;
            try {
                const response = await environment.fetch(saved.DownloadURL, {headers: {Authorization: "Bearer " + token()}, cache: "no-store"});
                if (!response.ok) throw new Error("DOWNLOAD_FAILED");
                const blob = await response.blob();
                if (blob.type && !blob.type.toLowerCase().includes("application/pdf")) throw new Error("DOWNLOAD_FAILED");
                const url = environment.URL.createObjectURL(blob), anchor = make("a");
                anchor.href = url; anchor.download = downloadFilename(saved.TieuDeCV); document.body.appendChild(anchor); anchor.click(); anchor.remove();
                environment.setTimeout(() => revoke(url), 1000);
            } catch (_) { show("Chưa tải được PDF. CV đã lưu vẫn được giữ; bạn có thể tải lại từ Quản lý CV."); }
            finally { get("builderDownload").disabled = false; }
        });
        environment.addEventListener("beforeunload", event => {
            revoke(photoURL); revoke(previewURL);
            if (busy || uncertain) { event.preventDefault(); event.returnValue = ""; }
        });
        if (!token()) show("Đăng nhập bằng tài khoản ứng viên để xem trước và lưu CV. Trang này không tự đăng nhập hay gửi dữ liệu.", "info");
        return {readForm, submit, addItem, getState: () => ({busy, saved, uncertain, requestID, photo})};
    }
    if (typeof module !== "undefined" && module.exports) module.exports = {SECTIONS, SUCCESS, validateBasic, validPhotoSelection, savedResult, downloadFilename, mount};
    if (typeof document !== "undefined") mount(document, window);
})();
