"use strict";

(() => {
    // The hidden original input is the API value; the editable text is always
    // dd/mm/yyyy. No native date input or browser locale decides its format.
    const instances = new WeakMap();
    let active = null;
    let nextId = 0;
    const days = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"];
    const utils = () => window.VietnamDateUtils;

    function element(tag, className, text) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        if (text !== undefined) node.textContent = text;
        return node;
    }

    function calendarDate(iso) {
        const [year, month, day] = iso.split("-").map(Number);
        const date = new Date(0);
        date.setUTCHours(0, 0, 0, 0);
        date.setUTCFullYear(year, month - 1, day);
        return date;
    }

    function isoDate(date) {
        return `${String(date.getUTCFullYear()).padStart(4, "0")}-${String(date.getUTCMonth() + 1).padStart(2, "0")}-${String(date.getUTCDate()).padStart(2, "0")}`;
    }

    function shiftDays(iso, count) {
        const date = calendarDate(iso);
        date.setUTCDate(date.getUTCDate() + count);
        return isoDate(date);
    }

    function monthStart(iso) { return `${iso.slice(0, 7)}-01`; }

    function shiftMonth(iso, count) {
        const date = calendarDate(iso);
        const wantedDay = date.getUTCDate();
        date.setUTCDate(1);
        date.setUTCMonth(date.getUTCMonth() + count);
        const nextMonth = new Date(date.getTime());
        nextMonth.setUTCMonth(nextMonth.getUTCMonth() + 1);
        nextMonth.setUTCDate(0);
        date.setUTCDate(Math.min(wantedDay, nextMonth.getUTCDate()));
        return isoDate(date);
    }

    function disabled(widget) {
        return widget.input.disabled || widget.input.matches(":disabled") || widget.input.readOnly;
    }

    function bounds(widget) {
        const configured = utils().parseISO(widget.input.min || "");
        const today = widget.options.minToday ? utils().todayISO() : null;
        widget.minimum = today && (!configured || today > configured) ? today : configured;
        widget.maximum = utils().parseISO(widget.input.max || "");
        return widget;
    }

    function selectable(widget, iso) {
        return !!utils().parseISO(iso) && (!widget.minimum || iso >= widget.minimum)
            && (!widget.maximum || iso <= widget.maximum);
    }

    function close(input, restoreFocus = false) {
        const widget = instances.get(input);
        if (!widget) return;
        widget.popup.hidden = true;
        widget.display.setAttribute("aria-expanded", "false");
        widget.button.setAttribute("aria-expanded", "false");
        if (active === widget) active = null;
        if (restoreFocus && !disabled(widget)) widget.display.focus();
    }

    function notify(widget) {
        widget.input.dispatchEvent(new Event("input", { bubbles: true }));
        widget.input.dispatchEvent(new Event("change", { bubbles: true }));
    }

    function validate(input) {
        const widget = instances.get(input);
        if (!widget) return false;
        bounds(widget);
        const raw = widget.display.value.trim();
        const iso = utils().parseDisplay(raw);
        const retainedSavedDate = iso && iso === widget.existingPast && widget.minimum && iso < widget.minimum
            && (!widget.maximum || iso <= widget.maximum);
        let message = "";
        if (!raw) {
            input.value = "";
            if (input.required || widget.display.required) message = "Vui lòng chọn ngày.";
        } else if (!iso) {
            input.value = "";
            message = "Nhập ngày hợp lệ theo định dạng dd/mm/yyyy.";
        } else if (!selectable(widget, iso) && !retainedSavedDate) {
            input.value = "";
            message = widget.minimum && iso < widget.minimum
                ? `Ngày không được trước ${utils().displayISO(widget.minimum)}.`
                : `Ngày không được sau ${utils().displayISO(widget.maximum)}.`;
        } else {
            input.value = iso;
        }
        widget.display.setCustomValidity(message);
        widget.display.setAttribute("aria-invalid", String(!!message));
        widget.error.textContent = message;
        widget.error.hidden = !message;
        // Remember writes made by the widget so refresh can distinguish an
        // external canonical value change from an invalid, partially typed date.
        widget.lastValue = input.value;
        return !message;
    }

    function position(widget) {
        if (widget.popup.hidden) return;
        const rect = widget.wrapper.getBoundingClientRect();
        const width = Math.min(328, Math.max(240, window.innerWidth - 24));
        const height = widget.popup.getBoundingClientRect().height || 350;
        widget.popup.style.width = `${width}px`;
        widget.popup.style.left = `${Math.max(12, Math.min(rect.left, window.innerWidth - width - 12))}px`;
        const below = rect.bottom + 6;
        const top = below + height <= window.innerHeight - 12 ? below : Math.max(12, rect.top - height - 6);
        widget.popup.style.top = `${top}px`;
    }

    function focusDay(widget) {
        const day = widget.dayButtons.find(node => node.dataset.date === widget.cursor && !node.disabled);
        if (day) day.focus();
        else widget.next.focus();
    }

    function moveCursor(widget, next) {
        bounds(widget);
        if (!utils().parseISO(next)) return;
        if (widget.minimum && next < widget.minimum) next = widget.minimum;
        if (widget.maximum && next > widget.maximum) next = widget.maximum;
        widget.cursor = next;
        widget.month = monthStart(next);
        render(widget);
        focusDay(widget);
    }

    function dayKeydown(widget, event) {
        let next;
        if (event.key === "ArrowLeft") next = shiftDays(widget.cursor, -1);
        else if (event.key === "ArrowRight") next = shiftDays(widget.cursor, 1);
        else if (event.key === "ArrowUp") next = shiftDays(widget.cursor, -7);
        else if (event.key === "ArrowDown") next = shiftDays(widget.cursor, 7);
        else if (event.key === "Home") next = shiftDays(widget.cursor, -((calendarDate(widget.cursor).getUTCDay() + 6) % 7));
        else if (event.key === "End") next = shiftDays(widget.cursor, 6 - ((calendarDate(widget.cursor).getUTCDay() + 6) % 7));
        else if (event.key === "PageUp") next = shiftMonth(widget.cursor, event.shiftKey ? -12 : -1);
        else if (event.key === "PageDown") next = shiftMonth(widget.cursor, event.shiftKey ? 12 : 1);
        if (next) {
            event.preventDefault();
            moveCursor(widget, next);
        }
        // Native button keyboard activation handles Enter and Space.
    }

    function choose(widget, iso) {
        bounds(widget);
        if (disabled(widget) || !selectable(widget, iso)) return;
        widget.existingPast = null;
        widget.input.value = iso;
        widget.display.value = utils().displayISO(iso);
        validate(widget.input);
        notify(widget);
        close(widget.input, true);
    }

    function render(widget) {
        bounds(widget);
        widget.title.textContent = `Tháng ${Number(widget.month.slice(5, 7))}, ${widget.month.slice(0, 4)}`;
        widget.grid.replaceChildren();
        widget.dayButtons = [];
        const header = element("div", "vn-date-week");
        header.setAttribute("role", "row");
        days.forEach(day => {
            const label = element("span", "vn-date-weekday", day);
            label.setAttribute("role", "columnheader");
            header.append(label);
        });
        widget.grid.append(header);
        const first = calendarDate(widget.month);
        const offset = (first.getUTCDay() + 6) % 7;
        const start = shiftDays(widget.month, -offset);
        for (let week = 0; week < 6; week += 1) {
            const row = element("div", "vn-date-week");
            row.setAttribute("role", "row");
            for (let day = 0; day < 7; day += 1) {
                const iso = shiftDays(start, week * 7 + day);
                const button = element("button", "vn-date-day", String(Number(iso.slice(-2))));
                button.type = "button";
                button.dataset.date = iso;
                button.setAttribute("role", "gridcell");
                button.setAttribute("aria-label", utils().displayISO(iso));
                button.setAttribute("aria-selected", String(iso === widget.input.value));
                if (iso === utils().todayISO()) button.setAttribute("aria-current", "date");
                if (iso.slice(0, 7) !== widget.month.slice(0, 7)) button.classList.add("vn-date-other-month");
                button.disabled = !selectable(widget, iso) || disabled(widget);
                button.tabIndex = iso === widget.cursor && !button.disabled ? 0 : -1;
                button.addEventListener("click", () => choose(widget, iso));
                button.addEventListener("keydown", event => {
                    widget.cursor = iso;
                    dayKeydown(widget, event);
                });
                widget.dayButtons.push(button);
                row.append(button);
            }
            widget.grid.append(row);
        }
        const previous = shiftMonth(widget.month, -1);
        const previousEnd = shiftDays(widget.month, -1);
        const next = shiftMonth(widget.month, 1);
        widget.previous.disabled = !utils().parseISO(previous) || !!(widget.minimum && previousEnd < widget.minimum);
        widget.next.disabled = !utils().parseISO(next) || !!(widget.maximum && next > widget.maximum);
        position(widget);
    }

    function open(widget) {
        if (disabled(widget)) return;
        if (active && active !== widget) close(active.input);
        // A modal dialog makes nodes outside its subtree inert. Keep this
        // calendar in the same top-layer dialog as its input while editing.
        const host = widget.input.closest("dialog") || document.body;
        if (widget.popup.parentNode !== host) host.append(widget.popup);
        bounds(widget);
        widget.cursor = utils().parseISO(widget.input.value) || utils().todayISO();
        if (widget.minimum && widget.cursor < widget.minimum) widget.cursor = widget.minimum;
        if (widget.maximum && widget.cursor > widget.maximum) widget.cursor = widget.maximum;
        widget.month = monthStart(widget.cursor);
        widget.popup.hidden = false;
        widget.display.setAttribute("aria-expanded", "true");
        widget.button.setAttribute("aria-expanded", "true");
        active = widget;
        render(widget);
        focusDay(widget);
    }

    function setValue(input, value, options = {}) {
        const widget = instances.get(input);
        if (!widget) return false;
        widget.revision += 1;
        const iso = utils().datePart(value);
        input.value = iso || "";
        const raw = value === null || value === undefined ? "" : String(value).trim();
        // Invalid nonempty programmatic values must remain visibly invalid;
        // silently clearing them would turn a bad optional date into a valid NULL.
        widget.display.value = iso ? utils().displayISO(iso) : raw;
        bounds(widget);
        // Remember only this exact saved date, including when an open edit
        // form crosses midnight and today's saved deadline becomes yesterday.
        widget.existingPast = options.allowExistingPast && iso ? iso : null;
        const valid = validate(input);
        if (!widget.popup.hidden) {
            widget.cursor = iso && selectable(widget, iso) ? iso : widget.minimum || utils().todayISO();
            widget.month = monthStart(widget.cursor);
            render(widget);
        }
        return valid;
    }

    function refresh(input) {
        const widget = instances.get(input);
        if (!widget) return;
        widget.display.required = input.required;
        widget.display.disabled = input.disabled;
        widget.display.readOnly = input.readOnly;
        widget.button.disabled = disabled(widget);
        if (input.value !== widget.lastValue) {
            const value = utils().parseISO(input.value);
            widget.display.value = value ? utils().displayISO(value) : input.value || "";
            if (value !== widget.existingPast) widget.existingPast = null;
        }
        bounds(widget);
        validate(input);
        if (disabled(widget)) close(input);
    }

    function enhance(input, options = {}) {
        if (instances.has(input)) return instances.get(input);
        if (!utils()) throw new Error("VietnamDateUtils phải được tải trước bộ chọn ngày.");
        const originalValue = input.value;
        const id = input.id || `vietnamDate${++nextId}`;
        if (!input.id) input.id = id;
        const wrapper = element("div", "vn-date-input");
        const display = element("input", "vn-date-text");
        display.type = "text";
        display.id = `${id}Display`;
        display.placeholder = "dd/mm/yyyy";
        // Mobile keyboards must provide the literal '/' separator as well.
        display.inputMode = "text";
        display.maxLength = 10;
        display.autocomplete = "off";
        display.required = input.required;
        display.setAttribute("aria-haspopup", "dialog");
        display.setAttribute("aria-expanded", "false");
        const button = element("button", "vn-date-toggle", "▦");
        button.type = "button";
        button.setAttribute("aria-label", "Mở lịch chọn ngày");
        button.setAttribute("aria-haspopup", "dialog");
        button.setAttribute("aria-expanded", "false");
        const popup = element("div", "vn-date-popup");
        popup.id = `${id}Calendar`;
        popup.hidden = true;
        popup.setAttribute("role", "dialog");
        popup.setAttribute("aria-modal", "false");
        popup.setAttribute("aria-label", "Chọn ngày, định dạng ngày/tháng/năm");
        display.setAttribute("aria-controls", popup.id);
        button.setAttribute("aria-controls", popup.id);
        const toolbar = element("div", "vn-date-toolbar");
        const previous = element("button", "vn-date-month-button", "‹");
        previous.type = "button";
        previous.setAttribute("aria-label", "Tháng trước");
        const title = element("span", "vn-date-month-title");
        title.setAttribute("aria-live", "polite");
        const next = element("button", "vn-date-month-button", "›");
        next.type = "button";
        next.setAttribute("aria-label", "Tháng sau");
        toolbar.append(previous, title, next);
        const grid = element("div", "vn-date-grid");
        grid.setAttribute("role", "grid");
        grid.setAttribute("aria-label", "Ngày trong tháng");
        const hint = element("p", "vn-date-hint", "Phím mũi tên: đổi ngày · Page Up/Down: đổi tháng · Escape: đóng lịch");
        popup.append(toolbar, grid, hint);
        const error = element("small", "vn-date-error");
        error.id = `${id}Error`;
        error.hidden = true;
        error.setAttribute("aria-live", "polite");
        display.setAttribute("aria-describedby", [input.getAttribute("aria-describedby"), error.id].filter(Boolean).join(" "));
        wrapper.append(display, button, error);
        input.insertAdjacentElement("afterend", wrapper);
        input.type = "hidden";
        const ownerDialog = input.closest("dialog");
        (ownerDialog || document.body).append(popup);
        document.querySelectorAll("label[for]").forEach(label => {
            if (label.getAttribute("for") === id) label.setAttribute("for", display.id);
        });
        const widget = { input, wrapper, display, button, popup, previous, next, title, grid, error,
            options: { minToday: false, ...options }, existingPast: null, dayButtons: [], revision: 0, lastValue: input.value };
        instances.set(input, widget);
        button.addEventListener("click", () => popup.hidden ? open(widget) : close(input, true));
        display.addEventListener("input", () => {
            const before = input.value;
            validate(input);
            if (input.value !== before) notify(widget);
        });
        display.addEventListener("change", () => validate(input));
        display.addEventListener("focus", () => bounds(widget));
        display.addEventListener("keydown", event => {
            if (event.key === "ArrowDown") {
                event.preventDefault();
                open(widget);
            }
        });
        input.addEventListener("change", () => {
            // A partially typed date stays visible; notify() does not erase it.
            if (input.value !== widget.lastValue) refresh(input);
        });
        previous.addEventListener("click", () => {
            if (!previous.disabled) moveCursor(widget, shiftMonth(widget.cursor, -1));
        });
        next.addEventListener("click", () => {
            if (!next.disabled) moveCursor(widget, shiftMonth(widget.cursor, 1));
        });
        if (input.form) input.form.addEventListener("reset", () => {
            close(input);
            const revision = widget.revision;
            setTimeout(() => {
                // openForm resets then immediately loads a saved deadline.
                // Its explicit setValue must win over this deferred reset sync.
                if (widget.revision === revision) {
                    setValue(input, input.value, { allowExistingPast: !!options.allowExistingPast });
                }
            }, 0);
        });
        if (ownerDialog) {
            ownerDialog.addEventListener("close", () => close(input));
            ownerDialog.addEventListener("cancel", event => {
                if (active === widget) {
                    event.preventDefault();
                    close(input, true);
                }
            });
        }
        setValue(input, originalValue, { allowExistingPast: !!options.allowExistingPast });
        refresh(input);
        return widget;
    }

    document.addEventListener("pointerdown", event => {
        if (active && !active.wrapper.contains(event.target) && !active.popup.contains(event.target)) close(active.input);
    });
    document.addEventListener("focusin", event => {
        if (active && !active.wrapper.contains(event.target) && !active.popup.contains(event.target)) close(active.input);
    });
    document.addEventListener("keydown", event => {
        if (active && event.key === "Escape") {
            event.preventDefault();
            event.stopPropagation();
            close(active.input, true);
        }
    }, true);
    document.addEventListener("scroll", () => { if (active) position(active); }, true);
    window.addEventListener("resize", () => { if (active) position(active); });
    window.VietnamDateInput = { enhance, setValue, validate, refresh, close };
})();
