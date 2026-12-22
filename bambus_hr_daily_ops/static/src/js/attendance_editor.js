/** @odoo-module **/

import { useEffect, useRef } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";
import { registry } from "@web/core/registry";
import { AttendanceDashboard } from "./attendance_dashboard";

export class AttendanceEditor extends AttendanceDashboard {
    static template = "bambus_hr_daily_ops.AttendanceEditor";

    setup() {
        super.setup();
        if (["overtime", "fine", "overtime_review", "fine_review"].includes(this.state.statusFilter)) {
            this.state.statusFilter = "approvals";
        }
        this.state.pageSize = 50;
        this.notification = useService("notification");
        this.state.savingIds = {};
        this.state.logEmployee = null;
        this.state.adjustment = null;
        this.state.timingAdjustment = null;
        this.state.punchEditor = null;
        this.state.paidDayDecision = null;
        this.cardRefreshSequence = 0;
        this.appliedCardRefreshSequence = 0;
        this.punchEditorBody = useRef("punchEditorBody");
        this.attendanceScroll = useRef("attendanceScroll");
        useEffect((body) => {
            body?.querySelector("[data-punch-focus]")?.focus({preventScroll: true});
        }, () => [this.punchEditorBody.el, this.state.punchEditor?.focusSession]);
        useEffect((editor) => {
            if (!editor && this.punchEditorTrigger) {
                this.punchEditorTrigger.focus({preventScroll: true});
                this.punchEditorTrigger = null;
                if (this.attendanceScroll.el) {
                    this.attendanceScroll.el.scrollTop = this.punchEditorScrollTop;
                }
            }
        }, () => [this.state.punchEditor]);
    }

    get dateNavigationLocked() {
        return super.dateNavigationLocked || Boolean(this.state.punchEditor);
    }

    canUsePunchEditor(employee) {
        return ["monthly", "daily"].includes(employee.wage_type);
    }

    openPunchEditor(employee, focusField, event) {
        if (this.isSaving(employee.id) || this.state.punchEditor) return;
        this.punchEditorTrigger = event.currentTarget;
        this.punchEditorScrollTop = this.attendanceScroll.el?.scrollTop || 0;
        this.state.punchEditor = {
            employee, date: this.state.data.date, focusField,
            sessions: [], nextSessionKey: 0, reason: "", loading: false, saving: false, error: "",
        };
        this.loadPunchSessions();
    }

    async loadPunchSessions() {
        const form = this.state.punchEditor;
        if (!form || form.loading) return;
        form.error = "";
        form.loading = true;
        try {
            const data = await this.orm.silent.call("bambus.attendance.dashboard", "get_dashboard_punch_sessions",
                [form.employee.id, form.date]);
            form.version = data.version;
            form.sessions = data.sessions.map((session, key) => ({
                ...session, key, originalCheckoutOffset: session.checkout_day_offset,
            }));
            form.nextSessionKey = form.sessions.length;
            if (!form.sessions.length) {
                this.addPunchSession(form);
            } else {
                const missing = form.sessions.findIndex((session) => !session.check_out);
                form.focusSession = form.focusField === "check_out" && missing >= 0
                    ? missing : form.focusField === "check_out" ? form.sessions.length - 1 : 0;
            }
        } catch (error) {
            form.error = error.cause?.message || error.message || "Unable to load punch times.";
        } finally {
            form.loading = false;
        }
    }

    addPunchSession(form = this.state.punchEditor) {
        const key = form.nextSessionKey++;
        form.sessions.push({key, id: false, check_in: "", check_out: "", checkout_day_offset: 0});
        form.focusField = "check_in";
        form.focusSession = key;
    }

    removePunchSession(session) {
        if (session.id) {
            session.deleted = true;
        } else {
            const form = this.state.punchEditor;
            form.sessions = form.sessions.filter((row) => row.key !== session.key);
        }
    }

    setPunchNextDay(session, event) {
        session.checkout_day_offset = event.target.checked ? session.originalCheckoutOffset || 1 : 0;
    }

    closePunchEditor() {
        if (!this.state.punchEditor?.saving) this.state.punchEditor = null;
    }

    onPunchEditorKeydown(event) {
        if (event.key === "Escape") {
            event.stopPropagation();
            this.closePunchEditor();
        }
    }

    async savePunchSessions() {
        const form = this.state.punchEditor;
        if (!form || form.saving || form.loading || !form.version) return;
        const {employee, date} = form;
        const sessions = form.sessions.map(({id, check_in, check_out, checkout_day_offset, deleted}) =>
            deleted ? {id, deleted: true} :
                {id, check_in, check_out, checkout_day_offset: check_out ? checkout_day_offset : 0});
        const sequence = this.loadSequence;
        const cardSequence = ++this.cardRefreshSequence;
        form.saving = true;
        form.error = "";
        this.state.savingIds[employee.id] = true;
        try {
            const data = await this.orm.silent.call("bambus.attendance.dashboard", "save_dashboard_punch_sessions",
                [employee.id, date, sessions, form.version], {reason: form.reason, card_filters: this.serverFilters});
            if (sequence === this.loadSequence && date === this.state.selectedDate) {
                this.applyEmployeeRefresh(employee, data, cardSequence);
            }
            this.state.punchEditor = null;
            this.notification.add("Attendance updated.", {type: "success"});
        } catch (error) {
            form.error = error.cause?.message || error.message || "Unable to save punch times.";
        } finally {
            form.saving = false;
            this.state.savingIds[employee.id] = false;
        }
    }

    openApprovals() {
        this.state.statusFilter = "approvals";
        this.state.currentPage = 1;
        this.queueFilteredLoad();
    }

    openPaidDayDecision(employee) {
        if (!this.canEditAttendance || this.isSaving(employee.id)) return;
        this.state.paidDayDecision = {
            employee, date: this.state.data.date, reason: "", saving: false,
            action: employee.paid_day_withheld ? "restore" : "withhold",
        };
    }

    closePaidDayDecision() {
        if (!this.state.paidDayDecision?.saving) this.state.paidDayDecision = null;
    }

    async savePaidDayDecision() {
        const form = this.state.paidDayDecision;
        if (!form || form.saving || (form.action === "restore" && !form.reason.trim())) return;
        const kind = form.employee.paid_day_kind;
        form.saving = true;
        this.state.savingIds[form.employee.id] = true;
        const sequence = this.loadSequence;
        const cardSequence = this.state.serverPaging ? ++this.cardRefreshSequence : 0;
        try {
            const data = await this.orm.silent.call("bambus.attendance.dashboard", "set_dashboard_paid_day", [
                form.employee.id, form.date, kind, form.action, form.reason.trim(),
            ], {compact_response: this.state.serverPaging, card_filters: this.serverFilters});
            if (sequence === this.loadSequence && form.date === this.state.selectedDate) {
                this.applyEmployeeRefresh(form.employee, data, cardSequence);
            }
            this.state.paidDayDecision = null;
            const label = kind === "regular" ? "Normal day pay" : "Paid-off credit";
            this.notification.add(form.action === "withhold" ? `${label} withheld.` : `${label} restored according to the current template.`, {type: "success"});
        } catch (error) {
            this.notification.add(error.cause?.message || error.message || "Unable to update paid-off credit.", {type: "danger"});
        } finally {
            form.saving = false;
            this.state.savingIds[form.employee.id] = false;
        }
    }

    get refreshPageCount() {
        return this.pageCount;
    }

    wageBadge(employee) {
        return {
            monthly: {label: "Monthly", className: "monthly"},
            daily: {label: "Daily", className: "daily"},
            hourly: {label: "Hourly", className: "hourly"},
        }[employee.wage_type] || {label: "Wage type unavailable", className: "unknown"};
    }

    // A flat roster: split employees into pages without department boundaries.
    get filteredDailyGroups() {
        return [{id: "all", name: "", employees: this.filteredDailyEmployees}];
    }

    get dailyGroupPages() {
        if (this.state.serverPaging) return [this.filteredDailyGroups];
        const employees = this.filteredDailyEmployees;
        const pages = [];
        for (let start = 0; start < employees.length; start += this.state.pageSize) {
            pages.push([{id: "all", name: "", employees: employees.slice(start, start + this.state.pageSize)}]);
        }
        return pages;
    }

    async updateEmployeeField(employee, field, event) {
        if (!this.canEditAttendance || this.state.savingIds[employee.id]) {
            return;
        }
        const previousStatus = employee.status;
        const previousValue = employee[field];
        employee[field] = event.target.value;
        if (["not_marked", "paid_weekly_off", "paid_public_holiday", "unpaid_weekly_off", "unpaid_public_holiday"].includes(employee.status) && employee.check_in_value && employee.check_out_value) {
            employee.status = "present";
            employee.status_label = "Present";
        }
        await this.saveEmployee(employee, {
            previousStatus,
            field,
            previousValue,
            statusManual: Boolean(employee.check_in_value && employee.check_out_value),
        });
    }

    openTimingAdjustment(employee) {
        if (!this.canEditAttendance || this.state.savingIds[employee.id]) return;
        this.state.timingAdjustment = {
            employee,
            checkIn: employee.check_in_value || "",
            checkOut: employee.check_out_value || "",
            saving: false,
        };
    }

    closeTimingAdjustment() {
        if (!this.state.timingAdjustment?.saving) this.state.timingAdjustment = null;
    }

    updateTimingField(field, event) {
        this.state.timingAdjustment[field] = event.target.value;
    }

    async saveTimingAdjustment() {
        const timing = this.state.timingAdjustment;
        if (!timing || timing.saving) return;
        timing.saving = true;
        const employee = timing.employee;
        const previousStatus = employee.status;
        employee.check_in_value = timing.checkIn;
        employee.check_out_value = timing.checkOut;
        if (timing.checkIn && timing.checkOut) {
            employee.status = "present";
            employee.status_label = "Present";
        }
        this.state.timingAdjustment = null;
        await this.saveEmployee(employee, {
            previousStatus,
            statusManual: Boolean(timing.checkIn && timing.checkOut),
        });
    }

    async setStatus(employee, status) {
        if (!this.canEditAttendance || this.state.savingIds[employee.id]) {
            return;
        }
        const previousStatus = employee.status;
        employee.status = status;
        employee.status_label = {
            present: "Present", absent: "Absent", halfday: "Half Day", leave: "Leave",
        }[status];
        await this.saveEmployee(employee, {
            previousStatus, statusManual: true, statusOnly: status === "absent" || this.canUsePunchEditor(employee),
        });
    }

    applyStatusTransition(employee, previousStatus, nextStatus) {
        if (!this.state.data || previousStatus === nextStatus) {
            return;
        }
        const updateCounter = (record) => {
            if (previousStatus && previousStatus in record) {
                record[previousStatus] = Math.max(0, (record[previousStatus] || 0) - 1);
            }
            if (nextStatus && nextStatus in record) {
                record[nextStatus] = (record[nextStatus] || 0) + 1;
            }
        };
        updateCounter(this.state.data.metrics);
        const department = this.state.data.departments?.find((item) => item.name === employee.department);
        const shift = this.state.data.shifts?.find((item) => item.name === employee.shift);
        if (department) {
            updateCounter(department);
        }
        if (shift) {
            updateCounter(shift);
        }
    }

    async createHalfDayLeave(employee) {
        if (!this.canEditAttendance || this.state.savingIds[employee.id]) return;
        const date = this.state.data.date;
        this.state.savingIds[employee.id] = true;
        try {
            const action = await this.orm.call("bambus.attendance.dashboard", "create_half_day_leave", [employee.id, date]);
            if (date !== this.state.selectedDate) return;
            await this.action.doAction(action, { onClose: () => this.syncEmployee(employee, date) });
        } catch (error) {
            this.notification.add(error.cause?.message || error.message || "Unable to open half-day leave.", {type: "danger"});
        } finally {
            this.state.savingIds[employee.id] = false;
        }
    }

    async toggleAbsent(employee) {
        if (employee.status === "absent") {
            await this.revokeStatus(employee, "absent");
            return;
        }
        await this.setStatus(employee, "absent");
    }

    async toggleLeave(employee) {
        if (employee.status === "leave" || (employee.leave_id && !employee.leave_is_half_day)) {
            await this.revokeStatus(employee, "leave");
            return;
        }
        this.openLeave(employee);
    }

    async revokeStatus(employee, status) {
        if (!this.canEditAttendance || this.state.savingIds[employee.id]) {
            return;
        }
        this.state.savingIds[employee.id] = true;
        try {
            await this.orm.silent.call(
                "bambus.attendance.dashboard",
                "revoke_dashboard_status",
                [employee.id, this.state.data.date, status]
            );
            const previousStatus = employee.status;
            const nextStatus = employee.has_attendance ? "present" : "not_marked";
            employee.status = nextStatus;
            employee.status_label = nextStatus === "present" ? "Present" : "Not Marked";
            employee.leave_id = false;
            employee.leave_is_half_day = false;
            employee.line_id = false;
            this.applyStatusTransition(employee, previousStatus, nextStatus);
            await this.syncEmployee(employee);
            this.notification.add(`${employee.name} ${status === "absent" ? "absence" : "leave"} revoked.`, {
                type: "success",
            });
        } catch (error) {
            this.notification.add(error.cause?.message || error.message || "Unable to revoke status.", {
                type: "danger",
            });
        } finally {
            this.state.savingIds[employee.id] = false;
        }
    }

    openLeave(employee) {
        if (!this.canEditAttendance) return;
        const date = this.state.data.date;
        this.action.doAction({
            type: "ir.actions.act_window",
            name: employee.leave_id ? "Time Off" : "New Time Off Request",
            res_model: "hr.leave",
            res_id: employee.leave_id || false,
            views: [[false, "form"]],
            target: "new",
            context: {
                default_employee_id: employee.id,
                default_holiday_type: "employee",
                default_request_date_from: this.state.data.date,
                default_request_date_to: this.state.data.date,
            },
        }, {
            onClose: () => this.syncEmployee(employee, date),
        });
    }

    async syncEmployee(employee, date = this.state.data.date, afterReview = false) {
        if (date !== this.state.selectedDate) return;
        const sequence = this.loadSequence;
        const cardSequence = this.state.serverPaging ? ++this.cardRefreshSequence : 0;
        try {
            const data = await this.orm.silent.call(
                "bambus.attendance.dashboard",
                "get_attendance_dashboard",
                [],
                {selected_date: date, ...(cardSequence ? {
                    offset: 0, limit: 1, refresh_employee_id: employee.id, ...this.serverFilters,
                    after_review: afterReview,
                } : {})}
            );
            if (sequence !== this.loadSequence || date !== this.state.selectedDate) return;
            this.applyEmployeeRefresh(employee, data, cardSequence);
            if (cardSequence) {
                if (data.card_refresh?.reload_review_filter && cardSequence === this.appliedCardRefreshSequence) {
                    await this.load(date, {afterReview: true});
                }
                return;
            }
            if (afterReview && ["overtime", "fine", "overtime_review", "fine_review", "approvals"].includes(this.state.statusFilter)) {
                const pendingOT = data.metrics.overtime_review_count === undefined ? data.daily_attendance.some(row => row.overtime_review_pending) : Boolean(data.metrics.overtime_review_count);
                const pendingFine = data.metrics.fine_review_count === undefined ? data.daily_attendance.some(row => row.fine_review_pending) : Boolean(data.metrics.fine_review_count);
                const combined = this.state.statusFilter === "approvals";
                const activePending = combined ? pendingOT || pendingFine :
                    this.state.statusFilter.startsWith("overtime") ? pendingOT : pendingFine;
                if (!activePending) {
                    this.state.statusFilter = combined ? "all" :
                        pendingOT ? "overtime_review" : pendingFine ? "fine_review" : "all";
                    this.state.currentPage = 1;
                }
            }
        } catch (error) {
            this.notification.add(error.cause?.message || error.message || "Unable to refresh attendance.", {
                type: "danger",
            });
        }
    }

    applyEmployeeRefresh(employee, data, cardSequence) {
        const rows = this.state.data.daily_attendance;
        const updatedEmployee = data.daily_attendance.find((item) => item.id === employee.id);
        if (updatedEmployee) {
            Object.assign(employee, updatedEmployee);
        } else if (data.card_refresh) {
            const index = rows.findIndex((item) => item.id === employee.id);
            if (index >= 0) {
                rows.splice(index, 1);
                // The removed row occupied a position in the loaded prefix.
                this.state.nextOffset = Math.max(0, this.state.nextOffset - 1);
            }
        }
        if (!cardSequence || cardSequence > this.appliedCardRefreshSequence) {
            this.state.data.metrics = data.metrics;
            this.state.data.departments = data.departments;
            this.state.data.shifts = data.shifts;
            if (cardSequence) this.appliedCardRefreshSequence = cardSequence;
            if (data.card_refresh) this.state.totalRows = data.card_refresh.total;
        }
        if (data.card_refresh) this.state.hasMore = this.state.nextOffset < this.state.totalRows;
    }

    showDailyAttendance() {
        this.state.statusFilter = "all";
        this.state.employeeFilterId = false;
        this.state.query = "";
        this.state.currentPage = 1;
        this.queueFilteredLoad();
    }

    openLogs(employee) {
        this.state.logEmployee = employee;
    }

    async openAttendanceEntries(employee) {
        try {
            const action = await this.orm.call("bambus.attendance.dashboard", "open_dashboard_attendance_entries", [
                employee.id, this.state.data.date,
            ]);
            await this.action.doAction(action);
        } catch (error) {
            this.notification.add(error.cause?.message || error.message || "Unable to open attendance entries.", {
                type: "danger",
            });
        }
    }

    closeLogs() {
        this.state.logEmployee = null;
    }

    async openAdjustment(employee, adjustment, reviewSessions = false) {
        const sequence = this.loadSequence;
        if (!this.canEditAttendance || this.state.savingIds[employee.id]) {
            return;
        }
        try {
            const data = await this.orm.call(
                "bambus.attendance.dashboard",
                adjustment === "hourly_pay" ? "get_dashboard_adjustment" : "get_dashboard_review",
                adjustment === "hourly_pay" ? [employee.id, this.state.data.date, adjustment] :
                    reviewSessions ? [employee.id, this.state.data.date, true] : [employee.id, this.state.data.date]
            );
            if (sequence !== this.loadSequence || !this.canEditAttendance) return;
            this.state.adjustment = { ...data, employeeRecord: employee, saving: false };
        } catch (error) {
            this.notification.add(
                error.cause?.message || error.message || "Unable to open attendance update.",
                { type: "danger" }
            );
        }
    }

    closeAdjustment() {
        if (!this.state.adjustment?.saving) {
            this.state.adjustment = null;
        }
    }

    adjustmentHours(value) {
        const hours = Math.max(Number(value) || 0, 0);
        const whole = Math.floor(hours);
        const minutes = Math.round((hours - whole) * 60);
        return `${String(whole + Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;
    }

    updateAdjustmentHours(event) {
        const match = /^\s*(\d+):([0-5]\d)\s*$/.exec(event.target.value);
        if (!match) {
            event.target.setCustomValidity("Use HH:MM, for example 01:30.");
            return;
        }
        event.target.setCustomValidity("");
        this.state.adjustment.hours = Number(match[1]) + Number(match[2]) / 60;
    }

    updateAdjustmentField(field, event) {
        this.state.adjustment[field] = field === "rate" ? Number(event.target.value) || 0 : event.target.value;
    }

    formatAdjustmentAmount(amount) {
        const currency = this.state.adjustment.currency;
        const value = Number(amount || 0).toFixed(currency.decimal_places ?? 2);
        return currency.position === "after" ? `${value} ${currency.symbol}` : `${currency.symbol} ${value}`;
    }

    get adjustmentAmount() {
        return this.adjustmentItemAmount(this.state.adjustment);
    }

    adjustmentItemAmount(item) {
        item = { ...this.state.adjustment, ...item };
        if (!item) {
            return 0;
        }
        const hours = Math.max(Number(item.hours) || 0, 0);
        const rate = Math.max(Number(item.rate) || 0, 0);
        const multipliers = { salary_1: 1, salary_1_5: 1.5, salary_2: 2 };
        if (item.calculation_type === "fixed") return rate;
        if (item.calculation_type === "fixed_hour") return hours * rate;
        if (item.calculation_type === "half_day") return item.daily_rate / 2;
        if (item.calculation_type === "full_day") return item.daily_rate;
        if (item.calculation_type === "regularize") return 0;
        if (item.calculation_type === "salary_minute") return hours * 60 * item.salary_per_minute;
        return hours * item.hourly_rate * (multipliers[item.calculation_type] || 0);
    }

    updateReviewField(item, field, event) {
        if (field === "hours") {
            const match = /^\s*(\d+):([0-5]\d)\s*$/.exec(event.target.value);
            event.target.setCustomValidity(match ? "" : "Use HH:MM, for example 01:30.");
            item.invalidHours = !match;
            if (match) item.hours = Number(match[1]) + Number(match[2]) / 60;
        } else {
            item[field] = field === "rate" ? Number(event.target.value) : event.target.value;
        }
    }

    ignoreReviewItem(item) {
        this.state.adjustment.items = this.state.adjustment.items.filter(row => row.id !== item.id);
    }

    async saveAdjustment() {
        const adjustment = this.state.adjustment;
        if (!adjustment || adjustment.saving) {
            return;
        }
        adjustment.saving = true;
        const employee = adjustment.employeeRecord;
        this.state.savingIds[employee.id] = true;
        try {
            if (adjustment.adjustment === "review") {
                await this.orm.silent.call("bambus.attendance.dashboard", "save_dashboard_review",
                    [adjustment.wizard_id, adjustment.items]);
            } else {
                await this.orm.silent.call(
                    "bambus.attendance.dashboard",
                    "save_dashboard_adjustment",
                    [adjustment.wizard_id, adjustment.adjustment, {
                        hours: adjustment.hours,
                        calculation_type: adjustment.calculation_type,
                        rate: adjustment.rate,
                        note: adjustment.note,
                    }]
                );
            }
            this.state.adjustment = null;
            this.notification.add(
                `${adjustment.adjustment === "review" ? "Attendance adjustments" : adjustment.adjustment === "overtime" ? "Overtime" : (adjustment.adjustment === "hourly_pay" ? "Hourly pay" : "Late / fine")} saved for ${adjustment.employee}.`,
                { type: "success" }
            );
            await this.syncEmployee(employee, adjustment.date, true);
        } catch (error) {
            adjustment.saving = false;
            this.notification.add(error.cause?.message || error.message || "Unable to save attendance update.", { type: "danger" });
        } finally {
            this.state.savingIds[employee.id] = false;
        }
    }

    async saveEmployee(employee, rollback = {}) {
        if (!this.canEditAttendance || this.state.savingIds[employee.id]) {
            return;
        }
        this.state.savingIds[employee.id] = true;
        try {
            const result = await this.orm.silent.call(
                "bambus.attendance.dashboard",
                "update_dashboard_attendance",
                [employee.id, this.state.data.date, {
                    status: ["paid_weekly_off", "paid_public_holiday", "unpaid_weekly_off", "unpaid_public_holiday"].includes(employee.status) ? "not_marked" : employee.status,
                    status_manual: Boolean(rollback.statusManual),
                    ...(!rollback.statusOnly && {
                        check_in: employee.check_in_value || false,
                        check_out: employee.check_out_value || false,
                    }),
                }]
            );
            employee.line_id = result.line_id;
            employee.worked_hours = result.worked_hours;
            this.applyStatusTransition(employee, rollback.previousStatus, result.status);
            if (this.state.serverPaging || rollback.statusOnly ||
                ["paid_weekly_off", "paid_public_holiday", "unpaid_weekly_off", "unpaid_public_holiday"].includes(rollback.previousStatus)) {
                await this.syncEmployee(employee);
            }
            this.notification.add(`${employee.name} attendance saved automatically.`, { type: "success" });
        } catch (error) {
            if (rollback.previousStatus) {
                employee.status = rollback.previousStatus;
                employee.status_label = {
                    present: "Present", absent: "Absent", halfday: "Half Day",
                    leave: "Leave", not_marked: "Not Marked",
                    paid_weekly_off: "Paid Weekly Off", paid_public_holiday: "Paid Public Holiday",
                    unpaid_weekly_off: "Unpaid Weekly Off", unpaid_public_holiday: "Unpaid Public Holiday",
                }[rollback.previousStatus];
            }
            if (rollback.field) {
                employee[rollback.field] = rollback.previousValue;
            }
            this.notification.add(error.cause?.message || error.message || "Unable to update attendance.", {
                type: "danger",
            });
        } finally {
            this.state.savingIds[employee.id] = false;
        }
    }

    isSaving(employeeId) {
        return !this.canEditAttendance || Boolean(this.state.savingIds[employeeId]);
    }
}

registry.category("actions").add("bambus_attendance_editor", AttendanceEditor);
