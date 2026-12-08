from collections import defaultdict
from datetime import datetime, timedelta, date, time

import pytz

from odoo import api, fields, models


class HrAttendanceOvertime(models.Model):
    _inherit = "hr.attendance.overtime"

    # ---------- helpers ----------
    def _date_list(self, start_date, end_date):
        s = fields.Date.to_date(start_date)
        e = fields.Date.to_date(end_date)
        out = []
        cur = s
        while cur <= e:
            out.append(cur)
            cur += timedelta(days=1)
        return out

    def _get_contract_on_date(self, employee, d):
        Contract = self.env["hr.contract"].sudo()
        return Contract.search([
            ("employee_id", "=", employee.id),
            ("state", "!=", "cancel"),
            "|", ("date_start", "=", False), ("date_start", "<=", d),
            "|", ("date_end", "=", False), ("date_end", ">=", d),
        ], order="date_start desc, id desc", limit=1)

    def _get_calendar_tz(self, employee, contract):
        cal = (contract.resource_calendar_id if contract and contract.resource_calendar_id else False) or employee.resource_calendar_id
        return (cal.tz if cal and cal.tz else False) or (self.env.user.tz or "UTC")

    def _get_shift_rules_for_employee_on_date(self, employee, dt_date):
        return employee._get_attendance_work_periods(dt_date)

    def _shift_bounds_local(self, tz, d, shifts):
        bounds = []
        for hf, ht in shifts:
            midnight = datetime.combine(d, time.min)
            start_at = midnight + timedelta(minutes=round(hf * 60))
            end_at = midnight + timedelta(minutes=round(ht * 60))
            if end_at <= start_at:
                end_at += timedelta(days=1)
            start = tz.localize(start_at)
            end = tz.localize(end_at)
            bounds.append((start, end))
        return bounds

    def _ctx_ts(self, tzname, dt_utc):
        return fields.Datetime.context_timestamp(self.with_context(tz=tzname), dt_utc)

    def _automation_overtime_bounds(self, automation, shift_end, tz, day):
        """Return configurable local OT bounds without customer-specific values."""
        if not automation or not shift_end:
            return shift_end, False

        start = shift_end
        if automation.overtime_start_mode == "offset":
            start += timedelta(minutes=automation.overtime_start_offset_minutes)
        elif automation.overtime_start_mode == "fixed":
            hour = float(automation.overtime_start_hour or 0.0)
            start = tz.localize(datetime.combine(day, time.min)).replace(
                hour=int(hour), minute=int(round((hour % 1) * 60))
            )
            if start < shift_end:
                start += timedelta(days=1)

        end = False
        if automation.overtime_end_mode == "fixed":
            hour = float(automation.overtime_end_hour or 0.0)
            end = tz.localize(datetime.combine(day, time.min)).replace(
                hour=int(hour), minute=int(round((hour % 1) * 60))
            )
            while end <= start:
                end += timedelta(days=1)
        elif automation.overtime_end_mode == "duration":
            end = start + timedelta(minutes=automation.maximum_overtime_minutes)
        return start, end

    def _round_overtime_minutes(self, minutes, automation):
        block = int(automation.overtime_rounding_minutes or 0) if automation else 0
        return (minutes // block) * block if block else minutes

    def _monthly_scheduled_hours(self, employee, year, month):
        first = date(year, month, 1)
        next_m = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
        total = 0.0
        cur = first
        while cur < next_m:
            shifts = self._get_shift_rules_for_employee_on_date(employee, cur)
            total += sum((ht - hf) for hf, ht in shifts) if shifts else 0.0
            cur += timedelta(days=1)
        return total

    def _last_attendance(self, day_att):
        return day_att.sorted(key=lambda a: ((a.check_out or a.check_in), a.id))[-1] if day_att else False


    def _subtract_intervals(self, intervals, subtracts):
        """intervals/subtracts: list of (start_dt, end_dt) tz-aware datetimes"""
        out = []
        for s, e in intervals:
            parts = [(s, e)]
            for ls, le in subtracts:
                new_parts = []
                for ps, pe in parts:
                    # no overlap
                    if le <= ps or ls >= pe:
                        new_parts.append((ps, pe))
                        continue
                    # left remainder
                    if ls > ps:
                        new_parts.append((ps, ls))
                    # right remainder
                    if le < pe:
                        new_parts.append((le, pe))
                parts = new_parts
            out.extend([(ps, pe) for ps, pe in parts if pe > ps])
        return out

    def _get_validated_leave_intervals_local(self, leaves, tzname, tz, d):
        """
        Returns validated hr.leave intervals overlapping local day 'd' in tz-aware local datetimes.
        """
        day_start_local = tz.localize(datetime(d.year, d.month, d.day, 0, 0, 0))
        day_end_local = day_start_local + timedelta(days=1)

        # Odoo stores datetimes as naive UTC; convert to naive UTC for domains
        day_start_utc = day_start_local.astimezone(pytz.UTC).replace(tzinfo=None)
        day_end_utc = day_end_local.astimezone(pytz.UTC).replace(tzinfo=None)

        intervals = []
        for lv in leaves:
            if not lv.date_from or not lv.date_to:
                continue
            s_utc = max(lv.date_from, day_start_utc)
            e_utc = min(lv.date_to, day_end_utc)
            if e_utc <= s_utc:
                continue

            s_loc = self._ctx_ts(tzname, s_utc)
            e_loc = self._ctx_ts(tzname, e_utc)

            if s_loc.tzinfo is None:
                s_loc = tz.localize(s_loc)
            if e_loc.tzinfo is None:
                e_loc = tz.localize(e_loc)

            intervals.append((s_loc, e_loc))

        return sorted(intervals, key=lambda x: x[0])

    def _is_public_holiday(self, contract, tz, day):
        calendar = contract.resource_calendar_id if contract else False
        start = tz.localize(datetime.combine(day, time.min)).astimezone(
            pytz.UTC
        ).replace(tzinfo=None)
        end = (tz.localize(datetime.combine(day, time.min)) + timedelta(days=1)).astimezone(
            pytz.UTC
        ).replace(tzinfo=None)
        domain = [
            ("resource_id", "=", False),
            ("date_from", "<", end),
            ("date_to", ">", start),
        ]
        if calendar:
            domain = [
                ("resource_id", "=", False),
                "|",
                ("calendar_id", "=", calendar.id),
                ("calendar_id", "=", False),
                *domain[1:],
            ]
        else:
            domain.append(("calendar_id", "=", False))
        return bool(self.env["resource.calendar.leaves"].sudo().search_count(domain))


    def _queue_base_overtime(self, base_overtime, employee, day, duration, updates, creates, create_zero=True):
        if base_overtime:
            if base_overtime.duration != duration:
                updates[duration].append(base_overtime.id)
        elif duration or create_zero:
            creates.append({
                "employee_id": employee.id,
                "date": day,
                "adjustment": False,
                "duration": duration,
            })

    def _queue_changed_day_metrics(self, attendances, values, updates):
        """Collect changed attendance fields so identical writes can share one ORM call."""
        for attendance in attendances:
            changes = tuple((key, value) for key, value in values.items() if attendance[key] != value)
            if changes:
                updates[changes].append(attendance.id)

    def _queue_day_metrics(self, attendances, clear_values, last_values, updates):
        """Keep metrics on the last punch without clearing and restoring it."""
        last = self._last_attendance(attendances)
        self._queue_changed_day_metrics(attendances - last, clear_values, updates)
        self._queue_changed_day_metrics(last, dict(clear_values, **last_values), updates)

    # ===========================
    # MAIN: recompute
    # ===========================
    @api.model
    def bambus_recompute_range(self, employee_ids, date_start, date_end):
        Attendance = self.env["hr.attendance"].sudo()
        Param = self.env["ir.config_parameter"].sudo()
        Overtime = self.sudo()


        # safe flags (won't break if fields are not yet added)
        has_fine_hours = "bambus_fine_hours" in Attendance._fields
        has_fine_amount = "bambus_fine_amount" in Attendance._fields
        has_late = "bambus_late_minutes" in Attendance._fields
        has_sched = "bambus_scheduled_hours" in Attendance._fields
        has_short = "bambus_shortfall_hours" in Attendance._fields
        has_early = "bambus_early_leave_minutes" in Attendance._fields
        has_gap = "bambus_gap_minutes" in Attendance._fields


        start_date = fields.Date.to_date(date_start)
        end_date = fields.Date.to_date(date_end)
        days = self._date_list(start_date, end_date)

        employees = self.env["hr.employee"].browse(employee_ids).exists()
        if not employees or not days:
            return

        attendances = Attendance.search([
            ("employee_id", "in", employees.ids),
            ("check_in", ">=", fields.Datetime.to_datetime(start_date) - timedelta(days=1)),
            ("check_in", "<=", fields.Datetime.to_datetime(end_date) + timedelta(days=1)),
        ])
        punches_by_employee = attendances.grouped(lambda attendance: attendance.employee_id.id)
        if not punches_by_employee:
            return
        # Cover every local day in the range regardless of employee timezone.
        # The interval helper clips these candidates to the actual local day.
        leaves_by_employee = self.env["hr.leave"].sudo().search([
            ("employee_id", "in", list(punches_by_employee)),
            ("state", "=", "validate"),
            ("date_from", "<", fields.Datetime.to_datetime(end_date) + timedelta(days=2)),
            ("date_to", ">", fields.Datetime.to_datetime(start_date) - timedelta(days=1)),
        ]).grouped(lambda leave: leave.employee_id.id)
        base_overtime_by_day = {
            (overtime.employee_id.id, overtime.date): overtime
            for overtime in Overtime.search([
                ("employee_id", "in", list(punches_by_employee)),
                ("date", ">=", start_date),
                ("date", "<=", end_date),
                ("adjustment", "=", False),
            ])
        }
        overtime_attendance_ids = []
        overtime_updates = defaultdict(list)
        overtime_creates = []
        metric_updates = defaultdict(list)
        holiday_by_schedule_day = {}
        month_sched_cache = {}

        for emp in employees:
            atts = punches_by_employee.get(emp.id)
            if not atts:
                continue
            company = emp.company_id
            ot_mode = company.bambus_ot_mode  # 'odoo' or 'custom'

            # group by local date using employee/calendar tz
            contract0 = self._get_contract_on_date(emp, start_date)
            tzname0 = self._get_calendar_tz(emp, contract0)
            by_date = atts.grouped(lambda attendance: self._ctx_ts(tzname0, attendance.check_in).date())

            for d in days:
                day_att = by_date.get(d)
                if not day_att:
                    continue  # no absence fine as per your request

                automation = emp._get_attendance_automation_template(d)
                contract = contract0 if d == start_date else self._get_contract_on_date(emp, d)
                tzname = self._get_calendar_tz(emp, contract)
                tz = pytz.timezone(tzname)

                wage_type = (getattr(contract, "wage_type", "") or "monthly").strip().lower() if contract else "monthly"

                # --------------------------
                # compute schedule (effective) for storing scheduled/shortfall
                # --------------------------
                shifts = self._get_shift_rules_for_employee_on_date(emp, d)
                bounds = self._shift_bounds_local(tz, d, shifts) if shifts else []
                is_weekly_off = emp._is_attendance_weekly_off(d)
                holiday_key = (contract.resource_calendar_id.id, tzname, d)
                if holiday_key not in holiday_by_schedule_day:
                    holiday_by_schedule_day[holiday_key] = self._is_public_holiday(contract, tz, d)
                is_public_holiday = holiday_by_schedule_day[holiday_key]

                employee_leaves = leaves_by_employee.get(emp.id)
                leave_intervals = (
                    self._get_validated_leave_intervals_local(employee_leaves, tzname, tz, d)
                    if bounds and employee_leaves else []
                )

                effective_bounds = []
                per_shift_effective = []
                for b in bounds:
                    segs = self._subtract_intervals([b], leave_intervals)
                    per_shift_effective.append(segs)
                    effective_bounds.extend(segs)

                scheduled = sum((e - s).total_seconds() for s, e in effective_bounds) / 3600.0
                worked = sum(day_att.mapped("worked_hours")) if day_att else 0.0

                # ---> NEW FIX: Save the true schedule length (usually 8.0) before zeroing it <---
                base_shift_hours = scheduled if scheduled > 0 else 8.0

                # Weekly-off classification comes from the effective employee template.
                if is_weekly_off or is_public_holiday:
                    scheduled = 0.0

                # minute-rounded storage (Option B style)
                scheduled_minutes = int(round((scheduled or 0.0) * 60.0))
                scheduled_store = scheduled_minutes / 60.0

                # keep shortfall aligned with fine (both represent total deficit)
                shortfall_minutes = int(round(max(0.0, (scheduled or 0.0) - (worked or 0.0)) * 60.0))
                shortfall_store = shortfall_minutes / 60.0
                # later, we ensure fine_minutes == shortfall_minutes through the split


                # If no schedule => clear everything (including scheduled/shortfall)
                # This naturally includes weekends (no shift) and festivals/holidays (shift zeroed by leave)
                if scheduled <= 0:
                    clear_vals = {}
                    if has_fine_hours:
                        clear_vals["bambus_fine_hours"] = 0.0
                    if has_fine_amount:
                        clear_vals["bambus_fine_amount"] = 0.0
                    if has_late:
                        clear_vals["bambus_late_minutes"] = 0
                    if has_sched:
                        clear_vals["bambus_scheduled_hours"] = 0.0
                    if has_short:
                        clear_vals["bambus_shortfall_hours"] = 0.0

                    if clear_vals:
                        self._queue_changed_day_metrics(day_att, clear_vals, metric_updates)

                    if ot_mode == "custom" or automation:
                        # Apply the explicit template policy; legacy switches cannot override it.
                        if automation:
                            policy = (
                                automation.public_holiday_overtime_policy
                                if is_public_holiday
                                else automation.weekly_off_overtime_policy
                            )
                            allow_weekend_ot = (
                                (is_weekly_off or is_public_holiday) and policy == "all"
                            )
                        else:
                            allow_weekend_ot = False
                        
                        # 2. Apply the effective template; the contract only supplies wage terms.
                        allow_ot = bool(
                            contract
                            and wage_type in ("daily", "monthly")
                            and automation
                            and automation.overtime_enabled
                        )

                        # 3. If both are True, calculate OT ONLY for time worked beyond the standard shift
                        duration_to_store = 0.0
                        if allow_weekend_ot and allow_ot:
                            # On configured non-working days every valid worked hour
                            # is proposed for HR review; HR may still edit it.
                            duration_to_store = max(0.0, worked)
                            if (
                                automation
                                and duration_to_store * 60 < automation.minimum_overtime_minutes
                            ):
                                duration_to_store = 0.0

                        Overtime._queue_base_overtime(
                            base_overtime_by_day.get((emp.id, d)), emp, d, duration_to_store,
                            overtime_updates, overtime_creates, create_zero=False,
                        )
                        overtime_attendance_ids.extend(day_att.ids)

                    continue

                # ---------------------------------------------------------
                # HOURLY (flexible): paid for worked hours, no penalty, no OT
                # (still stores scheduled/shortfall for reporting)
                # ---------------------------------------------------------
                if wage_type == "hourly":
                    # clear day values first (keep only last record)
                    clear_vals = {}
                    if has_fine_hours:
                        clear_vals["bambus_fine_hours"] = 0.0
                    if has_fine_amount:
                        clear_vals["bambus_fine_amount"] = 0.0
                    if has_late:
                        clear_vals["bambus_late_minutes"] = 0
                    if has_sched:
                        clear_vals["bambus_scheduled_hours"] = 0.0
                    if has_short:
                        clear_vals["bambus_shortfall_hours"] = 0.0
                    last = self._last_attendance(day_att)
                    if last:
                        last_vals = {}
                        if has_sched:
                            last_vals["bambus_scheduled_hours"] = scheduled_store
                        if has_short:
                            last_vals["bambus_shortfall_hours"] = shortfall_store
                        self._queue_day_metrics(day_att, clear_vals, last_vals, metric_updates)

                    # Hourly = paid per worked hour => NO schedule-based overtime.
                    # Force the day's base overtime to 0 so the attendance stops
                    # showing native "Over Time / Extra Hours" (worked - schedule).
                    # Done for BOTH ot modes: the default "odoo" mode would
                    # otherwise leave worked-minus-schedule overtime on the record,
                    # which is exactly the number that was surpassing the limit.
                    Overtime._queue_base_overtime(
                        base_overtime_by_day.get((emp.id, d)), emp, d, 0.0, overtime_updates, overtime_creates,
                    )
                    overtime_attendance_ids.extend(day_att.ids)

                    continue

                # --------------------------
                # Strict schedule employees (monthly/daily)
                # --------------------------

                # build checkins
                checkins = []
                for a in day_att:
                    if a.check_in:
                        ci = self._ctx_ts(tzname, a.check_in)
                        if ci.tzinfo is None:
                            ci = tz.localize(ci)
                        checkins.append(ci)
                checkins.sort()

                # Calculate each scheduled session independently. The first
                # session uses the normal arrival grace; later sessions use the
                # post-break grace (normally zero), so morning grace cannot
                # cancel a late return from lunch.
                late_minutes = 0
                post_break_late_minutes = 0
                for session_index, segs in enumerate(per_shift_effective):
                    if not segs:
                        continue
                    eff_start = segs[0][0]
                    ci_in_eff = next(
                        (ci for ci in checkins if any(ss <= ci <= ee for ss, ee in segs)),
                        None
                    )
                    if ci_in_eff and ci_in_eff > eff_start:
                        session_late_minutes = int(round(
                            (ci_in_eff - eff_start).total_seconds() / 60.0
                        ))
                        session_grace = (
                            automation.late_grace_minutes
                            if automation and session_index == 0
                            else automation.post_break_grace_minutes
                            if automation
                            else 0
                        )
                        adjusted_session_late = max(
                            0, session_late_minutes - session_grace
                        )
                        late_minutes += adjusted_session_late
                        if session_index:
                            post_break_late_minutes += adjusted_session_late

                # ---- OT (worked time after scheduled end only; excludes gaps)
                sched_end = max([e for _, e in effective_bounds], default=False)

                # ---- Early leave minutes (only when employee finishes before schedule end)
                early_leave_minutes = 0
                last_co = None
                for a in day_att:
                    if a.check_out:
                        co = self._ctx_ts(tzname, a.check_out)
                        if co.tzinfo is None:
                            co = tz.localize(co)
                        if (last_co is None) or (co > last_co):
                            last_co = co

                if sched_end and last_co and last_co < sched_end:
                    early_leave_minutes = int(round((sched_end - last_co).total_seconds() / 60.0))

                gap_minutes = max(0, int(shortfall_minutes or 0) - int(late_minutes or 0) - int(early_leave_minutes or 0))

                ot_hours = 0.0
                ot_start, ot_end = self._automation_overtime_bounds(
                    automation, sched_end, tz, d
                )
                if ot_start:
                    for a in day_att:
                        if not a.check_in or not a.check_out:
                            continue

                        ci = self._ctx_ts(tzname, a.check_in)
                        co = self._ctx_ts(tzname, a.check_out)
                        if ci.tzinfo is None:
                            ci = tz.localize(ci)
                        if co.tzinfo is None:
                            co = tz.localize(co)

                        start = max(ci, ot_start)
                        end = min(co, ot_end) if ot_end else co
                        if end > start:
                            ot_hours += (end - start).total_seconds() / 3600.0

                # Option B rounding for OT too
                # Option B rounding for OT too
                ot_minutes = int(round((ot_hours or 0.0) * 60.0))
                ot_minutes = self._round_overtime_minutes(ot_minutes, automation)
                
                # Fetch "Tolerance Time In Favor Of Company" from settings
                company_tolerance = int(getattr(company, 'overtime_company_threshold', 0))
                
                # Overtime is determined from completed attendance inside the
                # configured OT window. A late arrival or another shortfall in
                # regular hours must not erase genuine work performed after the
                # OT start time; fines and OT are reviewed independently.
                if ot_minutes <= company_tolerance:
                    ot_minutes = 0

                if automation:
                    if not automation.overtime_enabled:
                        ot_minutes = 0
                    elif ot_minutes < automation.minimum_overtime_minutes:
                        ot_minutes = 0

                ot_hours = ot_minutes / 60.0

                # ---- Fine split (simple + always matched)
                scheduled_minutes = int(round((scheduled or 0.0) * 60.0))
                worked_minutes = int(round((worked or 0.0) * 60.0))


                half_day_threshold = (
                    automation.half_day_hours if automation
                    else float(Param.get_param("hr_payroll.half_day_hours", 4) or 4)
                )
                full_day_threshold = (
                    scheduled if automation and automation.full_day_basis == "schedule"
                    else automation.full_day_hours if automation
                    else float(Param.get_param("hr_payroll.full_day_hours", 8) or 8)
                )

                # Ensure late_minutes and early_leave_minutes are integers
                late_minutes = int(late_minutes or 0)
                detected_late_minutes = late_minutes
                early_leave_minutes = int(early_leave_minutes or 0)

                # An open punch has not finished its shift yet. It is valid to
                # propose the already-known late arrival, but the remaining
                # scheduled time is not an early-exit/break deficit. Treating
                # it as such made a short late arrival appear as an almost
                # full-day fine until the employee punched out.
                has_open_attendance = any(
                    attendance.check_in and not attendance.check_out
                    for attendance in day_att
                )

                # Calculate the actual deficit against the full day schedule
                actual_deficit_minutes = max(0, scheduled_minutes - worked_minutes)

                # APPLY WORK HOUR RULES THRESHOLDS
                if has_open_attendance:
                    early_leave_minutes = 0
                    gap_minutes = 0
                    deficit_minutes = late_minutes
                elif half_day_threshold <= worked < full_day_threshold:
                    # Employee completed a valid half-day. 
                    early_leave_minutes = 0
                    gap_minutes = 0
                    
                    # Calculate deficit against a 4-hour half-day schedule
                    half_day_sched_mins = scheduled_minutes / 2
                    half_deficit = max(0, half_day_sched_mins - worked_minutes)
                    
                    # Cap late minutes so they are forgiven if they worked 4+ hours
                    late_minutes = int(min(late_minutes, half_deficit))
                    deficit_minutes = late_minutes 
                    
                elif worked >= full_day_threshold:
                    # Employee completed a full day. Forgive early leave and gap.
                    early_leave_minutes = 0
                    gap_minutes = 0
                    
                    # Cap late minutes by the actual deficit. 
                    # If worked >= scheduled, actual_deficit_minutes is 0, erasing the late fine.
                    late_minutes = int(max(late_minutes, actual_deficit_minutes))
                    deficit_minutes = late_minutes
                    
                else:
                    # Standard calculation: didn't meet thresholds, penalize against full schedule
                    deficit_minutes = actual_deficit_minutes
                    late_minutes = int(min(late_minutes, deficit_minutes))
                    early_leave_minutes = int(min(early_leave_minutes, deficit_minutes - late_minutes))
                    gap_minutes = max(0, deficit_minutes - late_minutes - early_leave_minutes)

                # Late-entry rules are independent from total worked-hour
                # classification. Threshold handling may forgive an early exit
                # or another gap, but it must not erase a detected morning or
                # post-break late arrival.
                late_minutes = max(
                    late_minutes, detected_late_minutes, post_break_late_minutes
                )

                if automation:
                    late_minutes = late_minutes if automation.late_enabled else 0
                    early_leave_minutes = (
                        max(0, early_leave_minutes - automation.early_exit_grace_minutes)
                        if automation.early_exit_enabled else 0
                    )
                    if not automation.break_enabled:
                        gap_minutes = 0
                    elif automation.allowed_break_minutes:
                        gap_minutes = max(0, gap_minutes - automation.allowed_break_minutes)

                # fine is the sum of enabled rule buckets
                fine_minutes = late_minutes + early_leave_minutes + gap_minutes
                fine_hours = fine_minutes / 60.0


                # ---------------------------------------------------------
                # Fine applicability + rate (fixed / wage_based)
                # ---------------------------------------------------------
                fine_amount = 0.0
                reviewed_components = emp._attendance_exception_components(d)
                if reviewed_components is not None:
                    late_minutes = sum(value['hours'] * 60 for key, value in reviewed_components.items() if key == 'late' or key.startswith('late_'))
                    early_leave_minutes = sum(value['hours'] * 60 for key, value in reviewed_components.items() if key == 'early' or key.startswith('early_'))
                    gap_minutes = sum(value['hours'] * 60 for key, value in reviewed_components.items() if key == 'break' or key.startswith('break_'))
                    fine_minutes = late_minutes + early_leave_minutes + gap_minutes
                    fine_hours = fine_minutes / 60.0
                automation_fine_enabled = bool(
                    automation
                    and (
                        automation.late_enabled
                        or automation.early_exit_enabled
                        or automation.break_enabled
                    )
                )
                if not (contract and automation_fine_enabled):
                    fine_hours = 0.0
                    fine_amount = 0.0
                else:
                    fine_rate = 0.0

                    salary_hours = automation._salary_calculation_day_hours(emp, d, contract)
                    if automation and automation.fine_calculation_type == "salary_minute":
                        if wage_type == "daily":
                            daily_rate = float(getattr(contract, "daily_wage", 0.0) or 0.0)
                        elif wage_type == "monthly":
                            daily_rate = contract._get_monthly_daily_rate(d)
                        else:
                            daily_rate = 0.0
                        fine_amount = (
                            fine_minutes * daily_rate / (salary_hours * 60.0)
                            if salary_hours > 0 else 0.0
                        )
                    elif automation and automation.fine_calculation_type in ("fixed", "fixed_hour"):
                        fine_rate = float(automation.fine_rate or 0.0)
                    else:
                        if wage_type == "daily":
                            daily_wage = float(getattr(contract, "daily_wage", 0.0) or 0.0)
                            fine_rate = (daily_wage / scheduled) if (daily_wage > 0 and scheduled > 0) else 0.0
                        else:
                            wage = float(getattr(contract, "wage", 0.0) or 0.0)
                            if wage > 0:
                                key = (emp.id, d.year, d.month)
                                if key not in month_sched_cache:
                                    month_sched_cache[key] = self._monthly_scheduled_hours(emp, d.year, d.month)
                                month_sched = month_sched_cache[key]
                                fine_rate = (wage / month_sched) if month_sched > 0 else 0.0

                    if not (automation and automation.fine_calculation_type == "salary_minute"):
                        fine_amount = fine_hours * fine_rate if fine_rate > 0 else 0.0
                        if automation and automation.fine_calculation_type == "fixed":
                            fine_amount = fine_rate
                    # Limits, prevent overcharge
                    if wage_type == "daily":
                        fine_amount = min(fine_amount, contract.daily_wage)

                    currency = emp.company_id.currency_id
                    if currency:
                        fine_amount = currency.round(fine_amount)

                # ---- Custom mode writes OT duration so hr.attendance.overtime_hours shows it
                if ot_mode == "custom" or automation:
                    allow_ot = bool(
                        contract
                        and wage_type in ("daily", "monthly")
                        and automation
                        and automation.overtime_enabled
                    )
                    duration_to_store = ot_hours if allow_ot else 0.0
                    if automation and not automation.overtime_enabled:
                        duration_to_store = 0.0

                    Overtime._queue_base_overtime(
                        base_overtime_by_day.get((emp.id, d)), emp, d, duration_to_store,
                        overtime_updates, overtime_creates,
                    )
                    overtime_attendance_ids.extend(day_att.ids)

                # ---- Store day metrics only on last attendance of the day
                clear_vals = {}
                if has_fine_hours:
                    clear_vals["bambus_fine_hours"] = 0.0
                if has_fine_amount:
                    clear_vals["bambus_fine_amount"] = 0.0
                if has_late:
                    clear_vals["bambus_late_minutes"] = 0
                if has_sched:
                    clear_vals["bambus_scheduled_hours"] = 0.0
                if has_short:
                    clear_vals["bambus_shortfall_hours"] = 0.0
                if has_early:
                    clear_vals["bambus_early_leave_minutes"] = 0
                if has_gap:
                    clear_vals["bambus_gap_minutes"] = 0

                last = self._last_attendance(day_att)
                if last:
                    last_vals = {}
                    if has_late:
                        last_vals["bambus_late_minutes"] = int(late_minutes or 0)
                    if has_fine_hours:
                        last_vals["bambus_fine_hours"] = fine_hours
                    if has_fine_amount:
                        last_vals["bambus_fine_amount"] = fine_amount
                    if has_sched:
                        last_vals["bambus_scheduled_hours"] = scheduled_store
                    if has_short:
                        last_vals["bambus_shortfall_hours"] = shortfall_store
                    if has_early:
                        last_vals["bambus_early_leave_minutes"] = int(early_leave_minutes or 0)
                    if has_gap:
                        last_vals["bambus_gap_minutes"] = int(gap_minutes or 0)

                    self._queue_day_metrics(day_att, clear_vals, last_vals, metric_updates)

        for changes, ids in metric_updates.items():
            Attendance.browse(ids).with_context(bambus_skip_recompute=True).write(dict(changes))
        for duration, ids in overtime_updates.items():
            Overtime.browse(ids).write({"duration": duration})
        if overtime_creates:
            Overtime.create(overtime_creates)
        if overtime_attendance_ids:
            Attendance.browse(overtime_attendance_ids)._recompute_bambus_overtime_hours()
