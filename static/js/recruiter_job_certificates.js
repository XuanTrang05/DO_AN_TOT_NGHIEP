"use strict";

(() => {
    // These are job requirement names, never private candidate certificate IDs.
    const MAX_ITEMS = 20;
    const MAX_LENGTH = 200;
    const escape = (text) => String(text).replace(/[&<>"']/g, (char) => ({
        "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
    })[char]);
    // Match the backend's lower-case identity without changing source spelling
    // or merging canonically distinct Unicode names.
    const identity = (text) => text.toLowerCase();

    function splitRequirements(value) {
        const text = typeof value === "string" ? value : "";
        const open = "[Chứng chỉ yêu cầu]\n", close = "\n[/Chứng chỉ yêu cầu]";
        if (!text.endsWith(close)) return { text, certificates: [] };
        const delimiter = "\n\n" + open;
        const boundary = text.lastIndexOf(delimiter);
        const start = boundary >= 0 ? boundary + 2 : text.startsWith(open) ? 0 : -1;
        if (start < 0) return { text, certificates: [] };
        const lines = text.slice(start + open.length, -close.length).split("\n");
        const values = lines.map((line) => line.startsWith("- ") ? line.slice(2) : "");
        if (!values.length || values.length > MAX_ITEMS || values.some((item) => !item.trim()
            || item !== item.trim() || item.length > MAX_LENGTH || /[\u0000-\u001f\u007f\[\]]/.test(item))
            || new Set(values.map(identity)).size !== values.length) return { text, certificates: [] };
        return { text: boundary >= 0 ? text.slice(0, boundary) : "", certificates: values };
    }

    function create({ input, addButton, list, message }) {
        let values = [];
        let disabled = false;

        function error(text = "") {
            message.textContent = text;
            message.hidden = !text;
            input.setCustomValidity(text);
            input.setAttribute("aria-invalid", String(Boolean(text)));
        }

        function validate(items) {
            if (!Array.isArray(items) || items.length > MAX_ITEMS) throw new Error(`Chỉ khai báo tối đa ${MAX_ITEMS} chứng chỉ yêu cầu.`);
            const checked = [], seen = new Set();
            for (const item of items) {
                if (typeof item !== "string" || !item.trim() || item.trim().length > MAX_LENGTH || /[\u0000-\u001f\u007f\[\]]/.test(item)) {
                    throw new Error(`Tên chứng chỉ phải có từ 1 đến ${MAX_LENGTH} ký tự, trên một dòng.`);
                }
                const value = item.trim(), key = identity(value);
                if (seen.has(key)) throw new Error("Chứng chỉ này đã có trong danh sách yêu cầu.");
                checked.push(value); seen.add(key);
            }
            return checked;
        }

        function render() {
            list.innerHTML = values.map((value, index) => `<li><span>${escape(value)}</span><button type="button" data-remove-certificate="${index}" aria-label="Loại bỏ chứng chỉ ${escape(value)}"${disabled ? " disabled" : ""}>×</button></li>`).join("");
            input.disabled = disabled;
            addButton.disabled = disabled;
        }

        function add() {
            if (disabled) return false;
            try {
                values = validate([...values, input.value.trim()]);
                input.value = "";
                error(); render(); input.focus();
                return true;
            } catch (issue) {
                error(issue.message); input.focus();
                return false;
            }
        }

        addButton.addEventListener("click", add);
        input.addEventListener("input", () => error());
        input.addEventListener("keydown", (event) => {
            if (event.key !== "Enter") return;
            event.preventDefault();
            if (input.value.trim()) add();
        });
        list.addEventListener("click", (event) => {
            const button = event.target.closest("[data-remove-certificate]");
            if (!button || button.disabled || disabled) return;
            const index = Number(button.dataset.removeCertificate);
            if (!Number.isInteger(index) || index < 0 || index >= values.length) return;
            values.splice(index, 1); error(); render(); input.focus();
        });

        return {
            setValues(items) {
                // Invalid server data blocks this form instead of silently dropping it.
                values = validate(items);
                input.value = ""; error(); render();
            },
            readValues() {
                if (input.value.trim() && !add()) throw new Error(message.textContent);
                values = validate(values);
                return values.slice();
            },
            setError(value) { error(typeof value === "string" ? value : ""); },
            setDisabled(value) { disabled = Boolean(value); render(); }
        };
    }

    window.RecruiterJobCertificates = Object.freeze({ create, splitRequirements });
})();
