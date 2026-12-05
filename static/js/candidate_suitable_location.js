/* Select-only current provinces; historical area mapping stays in the catalog/backend. */
(function (global) {
    "use strict";

    function normalize(value) {
        return String(value ?? "").normalize("NFD").replace(/[\u0300-\u036f]/g, "")
            .replace(/[đĐ]/g, "d").toLowerCase().replace(/\s+/g, " ").trim();
    }

    function escapeHTML(value) {
        return String(value).replace(/[&<>"']/g, char => ({
            "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
        })[char]);
    }

    function create({ input, list, status, retry, onChange, loadJSON }) {
        const placeholder = "Chọn tỉnh/thành phố";
        let locations = [], selected = null, active = -1, loading = null, ready = false;
        let catalogVersion = null;

        function close() {
            list.hidden = true;
            input.setAttribute("aria-expanded", "false");
            input.removeAttribute("aria-activedescendant");
            active = -1;
        }

        function getSelectedKey() {
            return ready && selected && input.dataset.provinceKey === selected.key
                && input.textContent === selected.name ? selected.key : null;
        }

        function getSelectedName() {
            return getSelectedKey() ? selected.name : null;
        }

        function getCatalogVersion() {
            return ready ? catalogVersion : null;
        }

        function showOptions() {
            if (!ready) return;
            list.innerHTML = locations.map((item, index) =>
                `<li role="presentation"><button type="button" role="option" tabindex="-1" id="suitableLocationOption-${index}" data-location-index="${index}" aria-selected="false">${escapeHTML(item.label)}</button></li>`
            ).join("");
            list.hidden = false;
            input.setAttribute("aria-expanded", "true");
            updateActive(selected ? locations.findIndex(item => item.key === selected.key) : 0);
            status.textContent = "34 tỉnh/thành phố. Cuộn và chọn, hoặc dùng phím mũi tên và Enter.";
        }

        function select(index) {
            if (!Number.isInteger(index) || !locations[index]) return;
            const previousKey = getSelectedKey();
            selected = locations[index];
            input.textContent = selected.name;
            input.dataset.provinceKey = selected.key;
            input.setAttribute("aria-invalid", "false");
            close();
            status.textContent = "Đã chọn tỉnh/thành phố. Bấm Tìm việc làm phù hợp để xem kết quả.";
            if (previousKey !== selected.key) onChange();
            input.focus();
        }

        function updateActive(index) {
            if (!locations.length) return;
            active = (index + locations.length) % locations.length;
            const options = list.querySelectorAll('[role="option"]');
            options.forEach((option, position) => {
                option.setAttribute("aria-selected", String(position === active));
                if (position === active) option.scrollIntoView({ block: "nearest" });
            });
            input.setAttribute("aria-activedescendant", "suitableLocationOption-" + active);
        }

        input.addEventListener("click", () => {
            if (list.hidden) showOptions();
            else close();
        });
        input.addEventListener("keydown", event => {
            if (!ready) return;
            if (["ArrowDown", "ArrowUp"].includes(event.key)) {
                event.preventDefault();
                if (list.hidden) {
                    showOptions();
                    if (!selected && event.key === "ArrowUp") updateActive(locations.length - 1);
                } else updateActive(active + (event.key === "ArrowDown" ? 1 : -1));
            } else if (["Home", "End"].includes(event.key)) {
                event.preventDefault();
                if (list.hidden) showOptions();
                updateActive(event.key === "Home" ? 0 : locations.length - 1);
            } else if (["Enter", " "].includes(event.key)) {
                event.preventDefault();
                if (list.hidden) showOptions();
                else select(active);
            } else if (event.key === "Escape") {
                event.preventDefault();
                close();
            } else if (event.key === "Tab") {
                close();
            }
        });
        list.addEventListener("mousedown", event => event.preventDefault());
        list.addEventListener("click", event => {
            const option = event.target.closest("[data-location-index]");
            if (option && list.contains(option)) select(Number(option.dataset.locationIndex));
        });
        document.addEventListener("click", event => {
            if (!input.contains(event.target) && !list.contains(event.target)) close();
        });

        async function load() {
            if (loading) return loading;
            if (selected) {
                selected = null;
                onChange();
            }
            ready = false;
            input.textContent = placeholder;
            delete input.dataset.provinceKey;
            input.setAttribute("aria-invalid", "false");
            input.disabled = true;
            retry.hidden = true;
            status.textContent = "Đang tải địa điểm...";
            close();
            const operation = (async () => {
                try {
                    const { response, result } = await loadJSON();
                    if (!response.ok || !result || result.catalog_version !== "vn-province-2025-07-01.v1"
                        || result.effective_from !== "2025-07-01" || !Array.isArray(result.provinces)
                        || !Array.isArray(result.historical_provinces)) {
                        const error = new Error("LOCATION_UNAVAILABLE");
                        error.status = response.status;
                        throw error;
                    }
                    const keys = new Set();
                    const currentKeys = new Set(), names = new Set();
                    const choices = [];
                    const addChoice = (item, kind) => {
                        const expectedPrefix = kind === "CURRENT" ? /^vn-2025-[0-9]{2}$/ : /^vn-pre2025-[0-9]{2}$/;
                        if (!item || typeof item.key !== "string" || !expectedPrefix.test(item.key)
                            || keys.has(item.key) || item.kind !== kind
                            || typeof item.name !== "string" || !item.name.trim()
                            || !Array.isArray(item.aliases) || item.aliases.some(alias => typeof alias !== "string" || !alias.trim())
                            || (kind === "HISTORICAL" && !currentKeys.has(item.current_key))) {
                            throw new Error("INVALID_LOCATION_DATA");
                        }
                        keys.add(item.key);
                        if (kind === "CURRENT") {
                            const name = normalize(item.name);
                            if (names.has(name)) throw new Error("INVALID_LOCATION_DATA");
                            currentKeys.add(item.key);
                            names.add(name);
                            choices.push({ key: item.key, name: item.name, label: item.name });
                        }
                    };
                    result.provinces.forEach(item => addChoice(item, "CURRENT"));
                    result.historical_provinces.forEach(item => addChoice(item, "HISTORICAL"));
                    if (choices.length !== 34) throw new Error("INVALID_LOCATION_DATA");
                    locations = choices.sort((a, b) => a.name.localeCompare(b.name, "vi")
                        || a.key.localeCompare(b.key));
                    catalogVersion = result.catalog_version;
                    ready = true;
                    input.disabled = false;
                    status.textContent = "Chọn một trong 34 tỉnh/thành phố theo mốc 01/07/2025, sau đó bấm Tìm việc làm phù hợp.";
                } catch (error) {
                    locations = [];
                    selected = null;
                    catalogVersion = null;
                    onChange();
                    status.textContent = error.status === 401 ? "Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại."
                        : error.status === 403 ? "Tài khoản không có quyền tải địa điểm."
                        : "Không thể tải địa điểm. Vui lòng kiểm tra kết nối và thử lại.";
                    retry.hidden = false;
                } finally {
                    loading = null;
                }
            })();
            loading = operation;
            return operation;
        }

        retry.addEventListener("click", load);
        return {
            load, getSelectedKey, getSelectedName, getCatalogVersion,
            focus: () => input.focus(),
            validate: () => {
                if (getSelectedKey()) return true;
                input.setAttribute("aria-invalid", "true");
                status.textContent = "Vui lòng chọn một tỉnh/thành phố trong danh sách.";
                input.focus();
                return false;
            }
        };
    }

    global.CandidateSuitableLocation = Object.freeze({ create, normalize });
})(window);
