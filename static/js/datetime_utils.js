"use strict";

(() => {
    const vietnamTimeZone = "Asia/Ho_Chi_Minh";
    const calendarPattern = /^\d{4}-\d{2}-\d{2}$/;
    const timestampPattern = /^(\d{4}-\d{2}-\d{2})T(\d{2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?$/i;
    const formatters = new Map();

    function parseISO(value) {
        if (typeof value !== "string") return null;
        const text = value.trim();
        if (!calendarPattern.test(text)) return null;
        const [year, month, day] = text.split("-").map(Number);
        if (year < 1 || month < 1 || month > 12 || day < 1) return null;
        const leap = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
        const days = [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
        return day <= days[month - 1] ? text : null;
    }

    function parseDisplay(value) {
        if (typeof value !== "string") return null;
        const match = value.trim().match(/^(\d{2})\/(\d{2})\/(\d{4})$/);
        return match ? parseISO(`${match[3]}-${match[2]}-${match[1]}`) : null;
    }

    function displayISO(value) {
        const iso = parseISO(value);
        return iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}` : "";
    }

    function datePart(value) {
        if (typeof value !== "string") return null;
        const match = value.trim().match(/^(\d{4}-\d{2}-\d{2})(?:$|[T ])/);
        return match ? parseISO(match[1]) : null;
    }

    const businessDayFormatter = new Intl.DateTimeFormat("en-CA", {
        timeZone: vietnamTimeZone, year: "numeric", month: "2-digit", day: "2-digit"
    });

    function todayISO(now = new Date()) {
        const date = new Date(now);
        if (Number.isNaN(date.getTime())) return null;
        const parts = Object.fromEntries(businessDayFormatter.formatToParts(date)
            .filter(part => part.type !== "literal").map(part => [part.type, part.value]));
        return `${parts.year.padStart(4, "0")}-${parts.month}-${parts.day}`;
    }

    function parseValue(value) {
        if (value === null || value === undefined || value === "") return null;
        if (value instanceof Date || typeof value === "number") {
            const date = new Date(value);
            return Number.isNaN(date.getTime()) ? null : { date, floating: false };
        }
        if (typeof value !== "string") return null;
        const text = value.trim().replace(/^(\d{4}-\d{2}-\d{2}) /, "$1T");
        const calendar = parseISO(text) !== null;
        const timestamp = text.match(timestampPattern);
        if (!calendar && (!timestamp || !parseISO(timestamp[1])
            || Number(timestamp[2]) > 23 || Number(timestamp[3]) > 59
            || Number(timestamp[4] || 0) > 59)) return null;
        const floating = calendar || !timestamp[5];

        // UTC is only a formatting carrier for an unknown wall-clock value.
        // It does not declare that an unmarked API timestamp was stored in UTC.
        const date = new Date(calendar ? `${text}T00:00:00Z` : floating ? `${text}Z` : text);
        if (Number.isNaN(date.getTime())) return null;
        if (floating) {
            if (date.toISOString().slice(0, 10) !== text.slice(0, 10)) return null;
            if (!calendar && date.toISOString().slice(11, 16) !== text.slice(11, 16)) return null;
        }
        return { date, floating };
    }

    function format(value, options, dateOnly) {
        const settings = options || {};
        const parsed = parseValue(value);
        if (!parsed) return settings.fallback ?? "Chưa cập nhật";
        // Explicit offsets use Vietnam's IANA zone. Unknown naive SQL values
        // retain their existing wall time, avoiding an unjustified extra shift.
        const timeZone = parsed.floating ? "UTC" : vietnamTimeZone;
        const includeYear = settings.includeYear !== false;
        const includeSeconds = !dateOnly && settings.includeSeconds === true;
        const key = `${timeZone}:${dateOnly}:${includeYear}:${includeSeconds}`;
        if (!formatters.has(key)) {
            formatters.set(key, new Intl.DateTimeFormat("vi-VN", {
                timeZone,
                day: "2-digit",
                month: "2-digit",
                ...(includeYear ? { year: "numeric" } : {}),
                ...(!dateOnly ? { hour: "2-digit", minute: "2-digit", hourCycle: "h23" } : {}),
                ...(includeSeconds ? { second: "2-digit" } : {})
            }));
        }
        const parts = Object.fromEntries(formatters.get(key).formatToParts(parsed.date)
            .filter(part => part.type !== "literal").map(part => [part.type, part.value]));
        const day = `${parts.day}/${parts.month}${includeYear ? `/${parts.year.padStart(4, "0")}` : ""}`;
        if (dateOnly) return day;
        return `${parts.hour}:${parts.minute}${includeSeconds ? `:${parts.second}` : ""} ${day}`;
    }

    window.formatVietnamDateTime = (value, options) => format(value, options, false);
    window.formatVietnamDate = (value, options) => format(value, options, true);
    window.VietnamDateUtils = Object.freeze({ parseISO, parseDisplay, displayISO, datePart, todayISO });
})();
