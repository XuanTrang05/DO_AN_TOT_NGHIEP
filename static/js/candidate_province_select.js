(function () {
    "use strict";
    if (window.CandidateProvinceSelect) return;

    const catalogUrl = "/static/data/vietnam_provinces.json";
    let catalogPromise = null;

    function validateCatalog(data) {
        if (!data || data.effective_from !== "2025-07-01"
            || typeof data.catalog_version !== "string" || !data.catalog_version
            || !Array.isArray(data.provinces) || data.provinces.length !== 34) {
            throw new Error("Invalid province catalog");
        }
        const keys = new Set(), names = new Set();
        const rows = data.provinces.map(entry => {
            if (!entry || entry.kind !== "CURRENT" || typeof entry.key !== "string"
                || !/^vn-2025-\d{2}$/.test(entry.key) || typeof entry.name !== "string"
                || !entry.name.trim() || keys.has(entry.key) || names.has(entry.name)) {
                throw new Error("Invalid current province entry");
            }
            keys.add(entry.key);
            names.add(entry.name);
            return Object.freeze({ key: entry.key, name: entry.name, kind: "CURRENT" });
        });
        rows.sort((a, b) => a.name.localeCompare(b.name, "vi") || a.key.localeCompare(b.key));
        return Object.freeze(rows);
    }

    function load() {
        if (!catalogPromise) {
            catalogPromise = fetch(catalogUrl, { credentials: "same-origin", cache: "no-cache" })
                .then(response => {
                    if (!response.ok) throw new Error("Province catalog unavailable");
                    return response.json();
                })
                .then(validateCatalog)
                .catch(error => {
                    catalogPromise = null;
                    throw error;
                });
        }
        return catalogPromise;
    }

    function create({ select, status, retry }) {
        if (!select || !status || !retry) throw new Error("Province picker controls required");
        let entries = [], ready = false, loading = false, enabled = !select.disabled;
        let pending = null;

        function option(name, key) {
            const item = document.createElement("option");
            item.textContent = name;
            item.value = key;
            return item;
        }

        function updateEnabled() {
            select.disabled = !enabled || !ready || loading;
            select.setAttribute("aria-busy", loading ? "true" : "false");
        }

        function setEnabled(value) {
            enabled = value === true;
            updateEnabled();
        }

        function getSelectedKey() {
            return ready && enabled && !loading && entries.some(entry => entry.key === select.value)
                ? select.value : null;
        }

        function loadPicker() {
            if (pending) return pending;
            const previous = select.value;
            loading = true;
            ready = false;
            retry.hidden = true;
            status.textContent = "Đang tải danh sách tỉnh/thành phố…";
            updateEnabled();
            pending = load().then(rows => {
                entries = rows;
                select.replaceChildren(option("Chọn tỉnh/thành phố", ""),
                    ...rows.map(entry => option(entry.name, entry.key)));
                select.value = rows.some(entry => entry.key === previous) ? previous : "";
                ready = true;
                status.textContent = "Chọn một trong 34 tỉnh/thành phố. Thông tin được lưu khi đăng ký thành công.";
                return true;
            }).catch(() => {
                entries = [];
                ready = false;
                select.replaceChildren(option("Chưa tải được danh sách tỉnh/thành phố", ""));
                status.textContent = "Không tải được danh sách tỉnh/thành phố. Vui lòng thử tải lại.";
                retry.hidden = false;
                return false;
            }).finally(() => {
                loading = false;
                pending = null;
                updateEnabled();
            });
            return pending;
        }

        retry.addEventListener("click", () => { void loadPicker(); });
        updateEnabled();
        return Object.freeze({ load: loadPicker, getSelectedKey, setEnabled });
    }

    window.CandidateProvinceSelect = Object.freeze({ load, create });
}());
