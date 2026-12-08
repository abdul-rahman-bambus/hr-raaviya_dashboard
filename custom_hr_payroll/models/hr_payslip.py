# -*- coding: utf-8 -*-
from odoo import _, models, fields, api
from datetime import datetime, timedelta, time
from odoo.tools import DEFAULT_SERVER_DATETIME_FORMAT

from collections import defaultdict
import pytz

import logging

_logger = logging.getLogger(__name__)


class HrPayslip(models.Model):
    _inherit = "hr.payslip"

    days_excl_weekend_holidays = fields.Float("Scheduled Regular Days", compute="_compute_all_stats", store=True)
    total_working_days = fields.Float("Regular Worked Days", compute="_compute_all_stats", store=True)
    total_worked_hours_excl_ot = fields.Float("Regular Worked Hours (Excluding OT)", compute="_compute_all_stats", store=True)
    total_validated_overtime = fields.Float("Overtime", compute="_compute_all_stats", store=True)
    total_late_login_minutes = fields.Float("Late Login Hours", compute="_compute_all_stats", store=True)
    total_late_after_grace = fields.Float("Late after grace", compute="_compute_all_stats", store=True)

    weekend_days = fields.Float("Weekly-off Calendar Days", compute="_compute_all_stats", store=True)
    weekend_worked = fields.Float("Weekly-off Worked Days", compute="_compute_all_stats", store=True)
    weekend_hours = fields.Float("Weekly-off Worked Hours", compute="_compute_all_stats", store=True)


    holiday_days = fields.Float("Public Holiday Calendar Days", compute="_compute_all_stats", store=True)
    holiday_worked = fields.Float("Public Holiday Worked Days", compute="_compute_all_stats", store=True)
    holiday_hours = fields.Float("Public Holiday Worked Hours", compute="_compute_all_stats", store=True)


    total_worker_hours = fields.Float("Total Worked Hours (Worker)", compute="_compute_worker_hours", store=True)
    total_worker_days = fields.Float("Total Worked Days (Worker)", compute="_compute_worker_hours", store=True)
    
    employee_type = fields.Selection(related='employee_id.employee_type')

    @api.depends('line_ids.total', 'line_ids.code', 'line_ids.category_id',
                 'line_ids.category_id.parent_id')
    def _compute_pay(self):
        """Read saved totals, including wage-specific BASIC rule codes."""
        for slip in self:
            basic = 0.0
            for line in slip.line_ids:
                category = line.category_id
                while category and category.code != 'BASIC':
                    category = category.parent_id
                if category:
                    basic += line.total
            slip.basic_pay = basic
            slip.gross_pay = sum(slip.line_ids.filtered(lambda line: line.code == 'GROSS').mapped('total'))
            slip.net_pay = sum(slip.line_ids.filtered(lambda line: line.code == 'NET').mapped('total'))

    def _payslip_leave_codes(self):
        leave_types = self.env['hr.leave.type'].search([('code', '!=', False)])
        unpaid_types = leave_types.filtered('unpaid')
        return set((leave_types - unpaid_types).mapped('code')), set(unpaid_types.mapped('code'))

    def _get_saved_payable_days(self, leave_codes=None):
        self.ensure_one()
        if self.contract_id.wage_type == 'hourly':
            return self.total_worker_days
        rows = self.worked_days_line_ids
        if not rows:
            return None
        paid, unpaid = leave_codes if leave_codes is not None else self._payslip_leave_codes()
        codes = set(rows.mapped('code'))
        if codes & paid & unpaid:
            return None
        paid = (paid | {'WORK100', 'DAYSWORKED', 'WEEKEND', 'HOLIDAYS',
                        'PAID_WEEKLY_OFF', 'PAID_PUBLIC_HOLIDAY'}) - unpaid
        if codes - (paid | unpaid):
            return None
        return sum(row.number_of_days for row in rows if row.code in paid)

    def _get_printed_absence_days(self):
        """Read current scheduled absence for an accessible payslip's employee."""
        self.ensure_one()
        self.check_access('read')
        employee = self.employee_id
        contract = self.contract_id
        calendar = contract.resource_calendar_id or employee.resource_calendar_id
        if not (employee and contract and calendar and employee.resource_id):
            return 0.0
        tz = pytz.timezone(calendar.tz or 'UTC')
        first = max(self.date_from, contract.date_start or self.date_from)
        today = fields.Date.context_today(self.with_context(tz=tz.zone))
        last = min(self.date_to, contract.date_end or self.date_to, today - timedelta(days=1))
        if last < first:
            return 0.0
        start = tz.localize(datetime.combine(first, time.min))
        end = tz.localize(datetime.combine(last + timedelta(days=1), time.min))
        start_utc = start.astimezone(pytz.UTC).replace(tzinfo=None)
        end_utc = end.astimezone(pytz.UTC).replace(tzinfo=None)

        # Payroll officers can print authorized slips without attendance or
        # time-off officer permissions. Only read the slip employee and period.
        calendar = calendar.sudo()
        resource = employee.resource_id.sudo()
        company_scope = [('time_type', '=', 'leave'), ('company_id', 'in', [False, self.company_id.id])]
        holidays = calendar._leave_intervals_batch(
            start, end, domain=company_scope + [('resource_id', '=', False)], tz=tz,
        )[False]
        schedule = calendar._attendance_intervals_batch(start, end, resources=resource, tz=tz)[resource.id] - holidays
        leave = calendar._leave_intervals_batch(start, end, resources=resource, tz=tz,
            domain=company_scope + [('resource_id', '=', resource.id), ('holiday_id.state', '=', 'validate')],
        )[resource.id]
        punches = self.env['hr.attendance'].sudo().search([
            ('employee_id', '=', employee.id), ('check_in', '>=', start_utc),
            ('check_in', '<', end_utc),
        ])
        punched_days = {punch.check_in.replace(tzinfo=pytz.UTC).astimezone(tz).date() for punch in punches}
        marked_absent = set()
        if 'bambus.attendance.day.review' in self.env:
            marked_absent = set(self.env['bambus.attendance.day.review'].sudo().search([
                ('employee_id', '=', employee.id), ('company_id', '=', self.company_id.id),
                ('date', '>=', first), ('date', '<=', last),
                ('attendance_status_manual', '=', True), ('status', '=', 'absent'),
            ]).mapped('date'))

        scheduled_seconds = defaultdict(float)
        for begin, stop, _records in schedule:
            scheduled_seconds[begin.date()] += (stop - begin).total_seconds()
        uncovered_seconds = defaultdict(float)
        for begin, stop, _records in schedule - leave:
            uncovered_seconds[begin.date()] += (stop - begin).total_seconds()
        return sum(
            uncovered_seconds[day] / seconds
            for day, seconds in scheduled_seconds.items()
            if seconds > 0 and (day not in punched_days or day in marked_absent)
            and not employee._is_attendance_weekly_off(day)
        )

    def _employee_payslip_print_data(self):
        """Present saved salary lines without evaluating any salary rules."""
        self.ensure_one()
        contract = self.contract_id
        basis = {
            'monthly': (_('Monthly salary'), contract.wage),
            'daily': (_('Daily rate'), contract.daily_wage),
            'hourly': (_('Hourly rate'), contract.hourly_rate),
        }.get(contract.wage_type)
        sign = -1 if self.credit_note else 1
        totals = defaultdict(float)
        earnings = []
        deductions = []
        for line in self.line_ids.sorted(lambda line: (line.sequence, line.id)):
            total = sign * line.total
            if line.code in ('GROSS', 'NET'):
                totals[line.code] += total
                continue
            category = line.category_id
            while category and category.code not in ('DED', 'GROSS', 'NET'):
                category = category.parent_id
            if category.code in ('GROSS', 'NET'):
                continue
            if category.code == 'DED':
                totals['deductions'] += total
                target = deductions
            else:
                target = earnings
            if line.appears_on_payslip and not self.company_id.currency_id.is_zero(total):
                target.append((line.name, total))

        gross = totals.get('GROSS')
        net = totals.get('NET')
        raw_deductions = totals['deductions']
        # Both positive and negative deduction lines exist on saved slips.
        deduction_sign = -1
        if gross is not None and net is not None:
            if self.company_id.currency_id.is_zero(gross - net - raw_deductions):
                deduction_sign = 1
        deduction_total = deduction_sign * raw_deductions if raw_deductions else 0.0
        paid_leave, unpaid_leave = self._payslip_leave_codes()
        payable_days = self._get_saved_payable_days((paid_leave, unpaid_leave))
        absence_days = self._get_printed_absence_days()
        other_days = 0.0
        if contract.wage_type == 'monthly' and payable_days is not None:
            calendar = contract.resource_calendar_id or self.employee_id.resource_calendar_id
            today = fields.Date.context_today(self.with_context(tz=calendar.tz or 'UTC'))
            first = max(self.date_from, contract.date_start or self.date_from)
            last = min(self.date_to, contract.date_end or self.date_to)
            if first <= last < today:
                unpaid_leave_days = sum(row.number_of_days for row in self.worked_days_line_ids
                                        if row.code in unpaid_leave - paid_leave)
                period_days = (last - first).days + 1
                other_days = max(0.0, round(period_days - payable_days - unpaid_leave_days - absence_days, 2))
        return {
            'basis': basis,
            'payable_days': payable_days,
            'paid_leave_codes': paid_leave - unpaid_leave,
            'unpaid_leave_codes': unpaid_leave - paid_leave,
            'absence_days': absence_days,
            'other_days': other_days,
            'hourly': contract.wage_type == 'hourly',
            'earnings': earnings,
            'deductions': [(name, deduction_sign * amount) for name, amount in deductions],
            'gross': gross,
            'total_deductions': deduction_total if self.line_ids else None,
            'net': net,
        }


    def action_compute_sheet(self):
        # Stored hourly totals intentionally refresh on Compute Sheet. Exporting
        # a report must not change the salary of an existing payslip.
        editable = self.filtered(lambda slip: slip.state in ('draft', 'verify'))
        if not editable:
            return True
        editable.filtered(lambda slip: slip.contract_id.wage_type == 'hourly')._compute_worker_hours()
        return super(HrPayslip, editable).action_compute_sheet()

    def _bambus_hourly_billable_hours(self, employee, contract, date_from, date_to):
        """
        Billable worked hours for an hourly-wage employee over [date_from, date_to],
        where each local day uses the effective template or contract hour limit.

        This is the single place the "Hourly Wage Hour Limit" is enforced:
        the field means "the employee cannot be billed beyond this time" *per day*.
        Raw hr.attendance.worked_hours are left completely authentic - only the
        billable total returned here is capped. A limit of 0 means "no cap"
        (all 24h/day billable), matching the field's help text.

        Returns (billable_hours, num_attendance_days).
        """
        if not employee or not contract or not date_from or not date_to:
            return 0.0, 0

        # FIX 1: Protect against strings passed during Compute Sheet / onchange re-evaluations
        if isinstance(date_from, str):
            date_from = fields.Date.from_string(date_from)
        if isinstance(date_to, str):
            date_to = fields.Date.from_string(date_to)

        tzname = (contract.resource_calendar_id.tz
                  if contract.resource_calendar_id and contract.resource_calendar_id.tz
                  else (self.env.user.tz or "UTC"))
        local_tz = pytz.timezone(tzname)

        # 1. Create local datetime boundaries (Midnight to 23:59:59 in local TZ)
        local_dfrom = local_tz.localize(datetime.combine(date_from, time.min))
        local_dto = local_tz.localize(datetime.combine(date_to, time.max))

        # 2. Convert to naive UTC 
        utc_dfrom = local_dfrom.astimezone(pytz.utc).replace(tzinfo=None)
        utc_dto = local_dto.astimezone(pytz.utc).replace(tzinfo=None)

        # FIX 2: Force standard string format so the ORM never drops the query during recompute
        utc_dfrom_str = utc_dfrom.strftime(DEFAULT_SERVER_DATETIME_FORMAT)
        utc_dto_str = utc_dto.strftime(DEFAULT_SERVER_DATETIME_FORMAT)

        # 3. Query using the properly formatted UTC boundaries
        attendances = self.env['hr.attendance'].sudo().search([
            ('employee_id', '=', employee.id),
            ('check_out', '!=', False),
            ('check_in', '>=', utc_dfrom_str),
            ('check_in', '<=', utc_dto_str),
        ])

        # sum authentic worked hours per LOCAL day, then cap each day
        per_day = defaultdict(float)
        for att in attendances:
            if not att.check_in or (att.worked_hours or 0.0) <= 0:
                continue
            d = fields.Datetime.context_timestamp(self.with_context(tz=tzname), att.check_in).date()
            per_day[d] += (att.worked_hours or 0.0)

        billable = 0.0
        for day, hours in per_day.items():
            limit = employee._get_attendance_hourly_limit(day, contract)
            billable += min(hours, limit) if limit > 0 else hours

        return billable, len(per_day)

    def _get_worker_total_hours(self, slip):
        """Billable (per-day capped) worked hours + attendance days for hourly employees."""
        employee = slip.employee_id
        contract = slip.contract_id

        if not employee or not contract or contract.wage_type != 'hourly':
            return 0.0, 0

        return self._bambus_hourly_billable_hours(
            employee, contract, slip.date_from, slip.date_to
        )

    @api.depends("employee_id", "contract_id", "date_from", "date_to")
    def _compute_worker_hours(self):
        for slip in self:
            slip.total_worker_hours = 0.0
            slip.total_worker_days = 0.0
            if (not slip.employee_id or 
                not slip.contract_id or 
                slip.contract_id.wage_type != 'hourly' or 
                not slip.date_from):
                continue
            slip.total_worker_hours, slip.total_worker_days = self._get_worker_total_hours(slip)


    # ---------------------------
    # Helpers
    # ---------------------------
    def _to_local(self, dt, tz):
        """Return tz-aware datetime in tz (tz is a pytz timezone)."""
        if not dt:
            return None
        if isinstance(dt, str):
            dt = fields.Datetime.from_string(dt)
        # assume stored in UTC if naive
        if dt.tzinfo is None:
            dt = pytz.utc.localize(dt)
        return dt.astimezone(tz)

    def _get_schedule_segments(self, calendar, day):
        """
        Return list of (time_start, time_end) tuples for the weekday of `day`.
        E.g. [(time(9,45), time(14,0)), (time(14,45), time(18,45))]
        """
        if not calendar:
            return []
        Att = self.env["resource.calendar.attendance"]
        weekday = str(day.weekday())  # 0=Mon .. 6=Sun
        rules = Att.search([("calendar_id", "=", calendar.id), ("dayofweek", "=", weekday)], order="hour_from asc")
        segs = []
        for r in rules:
            try:
                hf = float(r.hour_from or 0.0)
                ht = float(r.hour_to or 0.0)
            except Exception:
                continue
            h1, m1 = int(hf), int(round((hf - int(hf)) * 60))
            h2, m2 = int(ht), int(round((ht - int(ht)) * 60))
            segs.append((time(h1, m1), time(h2, m2)))
        return segs

    # ---------------------------
    # Main compute
    # ---------------------------
    @api.depends("date_from", "date_to", "employee_id", "contract_id", "employee_id.attendance_ids")
    def _compute_all_stats(self):
        for slip in self:
            # initialize
            slip.days_excl_weekend_holidays = 0.0
            slip.total_working_days = 0.0
            slip.total_worked_hours_excl_ot = 0.0
            slip.total_validated_overtime = 0.0
            slip.total_late_login_minutes = 0.0
            slip.total_late_after_grace = 0.0
            slip.weekend_days = 0.0
            slip.weekend_worked = 0.0
            slip.weekend_hours = 0.0
            slip.holiday_days = 0
            slip.holiday_worked = 0.0
            slip.holiday_hours = 0.0

            # guards
            if not (slip.date_from and slip.date_to and slip.employee_id and slip.contract_id and slip.contract_id.resource_calendar_id):
                continue

            start = fields.Date.from_string(slip.date_from)
            end = fields.Date.from_string(slip.date_to)
            employee = slip.employee_id
            calendar = slip.contract_id.resource_calendar_id

            tz_str = self.env.user.tz or self.env.context.get("tz") or "UTC"
            tz = pytz.timezone(tz_str)

            # --- Sundays in the month (calendar count) ---
            all_dates = []
            cur = start
            while cur <= end:
                all_dates.append(cur)
                cur = cur + timedelta(days=1)
            
            weekend_dates_in_period = {
                d for d in all_dates if employee._is_attendance_weekly_off(d)
            }

            slip.weekend_days = float(len(weekend_dates_in_period))
            
            half_day_hrs = float(self.env['ir.config_parameter'].sudo().get_param('hr_payroll.half_day_hours', 4))
            full_day_hrs = float(self.env['ir.config_parameter'].sudo().get_param('hr_payroll.full_day_hours', 8))

            # --- Public holidays from resource.calendar.leaves (global leaves: resource_id = False) ---
            CalendarLeave = self.env["resource.calendar.leaves"]
            ph_leaves = CalendarLeave.search([
                ("calendar_id", "=", calendar.id),
                ("resource_id", "=", False),
                ("date_from", "<=", fields.Datetime.to_string(datetime.combine(end, time.max))),
                ("date_to", ">=", fields.Datetime.to_string(datetime.combine(start, time.min))),
            ])
            public_holiday_dates = set()
            for lv in ph_leaves:
                s_local = self._to_local(lv.date_from, tz).date()
                e_local = self._to_local(lv.date_to, tz).date()
                d = s_local
                while d <= e_local:
                    if start <= d <= end:
                        public_holiday_dates.add(d)
                    d += timedelta(days=1)
            slip.holiday_days = len(public_holiday_dates)
            weekend_dates_in_period -= public_holiday_dates
            slip.weekend_days = float(len(weekend_dates_in_period))

            # Generate all days between start and end
            total_days_list = [
            start + timedelta(days=i)
            for i in range((end - start).days + 1)]
            total_month_days = len(total_days_list) 
            slip.days_excl_weekend_holidays = (total_month_days - (slip.holiday_days + slip.weekend_days))
            # --- fetch attendance rows intersecting the payslip period ---
            Attendance = self.env["hr.attendance"]
            attends = Attendance.search([
                ("employee_id", "=", employee.id),
                ("check_in", "<=", fields.Datetime.to_string(datetime.combine(end, time.max))),
                ("check_out", ">=", fields.Datetime.to_string(datetime.combine(start, time.min))),
            ], order="check_in asc")

            grace_minutes = int(self.env['ir.config_parameter'].sudo().get_param(
            'custom_hr_payroll.late_login_grace_minutes', 0) or 0)
            grace_hours = grace_minutes / 60.0
            # group attendances by local date (no overnight splitting)
            daily = {}
            period_start_dt = tz.localize(datetime.combine(start, time.min))
            period_end_dt = tz.localize(datetime.combine(end, time.max))
            for a in attends:
                if not a.check_in or not a.check_out:
                    continue
                ci = self._to_local(a.check_in, tz)
                co = self._to_local(a.check_out, tz)
                # discard if outside payslip period
                if co <= period_start_dt or ci >= period_end_dt:
                    continue
                # clip to period
                if ci < period_start_dt:
                    ci = period_start_dt
                if co > period_end_dt:
                    co = period_end_dt
                day = ci.date()
                daily.setdefault(day, []).append((ci, co))

            # totals
            total_days = 0.0
            total_normal_hours = 0.0
            total_ot_hours = 0.0
            total_late_minutes = 0.0
            weekend_worked_days = 0.0
            weekend_total_hours = 0.0
            holiday_worked_days = 0.0
            holiday_total_hours = 0.0
            normal_ot_hours = 0.0
            weekend_ot_hours = 0.0
            holiday_ot_hours = 0.0

            # iterate per-day
            for day_date, segs in sorted(daily.items()):
                is_weekend = day_date in weekend_dates_in_period
                is_holiday = day_date in public_holiday_dates
                if is_weekend or is_holiday:
                    worked = sum((co - ci).total_seconds() for ci, co in segs) / 3600.0
                    day_fraction = 1.0 if worked >= full_day_hrs else 0.5 if worked >= half_day_hrs else 0.0
                    if is_holiday:
                        holiday_worked_days += day_fraction
                        holiday_total_hours += worked
                    else:
                        weekend_worked_days += day_fraction
                        weekend_total_hours += worked
                    continue
                sched_time_segs = employee._get_attendance_work_periods(day_date)
                if not sched_time_segs:
                    continue
                schedule_dt = [
                    (tz.localize(datetime.combine(day_date, time.min)) + timedelta(hours=start),
                     tz.localize(datetime.combine(day_date, time.min)) + timedelta(hours=end))
                    for start, end in sched_time_segs
                ]
                last_sched_end = schedule_dt[-1][1]

                # --- LATE (per segment, full minutes only) ---
                check_ins = sorted(ci for ci, co in segs)
                day_late_minutes = 0

                for seg_start, seg_end in schedule_dt:

                    # segment duration
                    duration_sec = (seg_end - seg_start).total_seconds()

                    # skip lunch / break segments
                    if duration_sec < 3600:
                        continue

                    eligible = [ci for ci in check_ins if seg_start < ci <= seg_end]
                    if not eligible:
                        continue

                    matched_ci = min(eligible)

                    if matched_ci > seg_start:
                        diff_seconds = (matched_ci - seg_start).total_seconds()
                        late_full_minutes = int(diff_seconds // 60)
                        day_late_minutes += late_full_minutes

                    check_ins.remove(matched_ci)

                # --- normal hours (attendance ∩ schedule) and OT (after last scheduled end) ---
                normal_seconds = 0
                ot_seconds = 0
                for ci, co in segs:
                    for seg_start, seg_end in schedule_dt:
                        ov_start = max(ci, seg_start)
                        ov_end = min(co, seg_end)
                        if ov_end > ov_start:
                            normal_seconds += int((ov_end - ov_start).total_seconds())
                    # OT portion
                    if co > last_sched_end:
                        ot_start = max(ci, last_sched_end)
                        if co > ot_start:
                            ot_seconds += int((co - ot_start).total_seconds())

                day_normal_hours = normal_seconds / 3600.0
                day_ot_hours = ot_seconds / 3600.0

                raw_normal = day_normal_hours
                raw_ot = day_ot_hours

                # normalize normal hours
                if raw_normal >= full_day_hrs:
                    day_fraction = 1.0
                    day_normal_hours = full_day_hrs

                elif raw_normal >= half_day_hrs:
                    day_fraction = 0.5
                    day_normal_hours = raw_normal

                else:
                    day_fraction = 0.0
                    day_normal_hours = 0.0

                # accumulate                
                if is_holiday:
                    holiday_worked_days += day_fraction
                    holiday_total_hours += (day_normal_hours + raw_ot)
                    
                elif is_weekend:
                    weekend_worked_days += day_fraction
                    weekend_total_hours += (day_normal_hours + raw_ot)

                else:
                    total_days += day_fraction
                    total_normal_hours += day_normal_hours
                    total_ot_hours += raw_ot

                # ALWAYS accumulate OT and late time
                #total_ot_hours += raw_ot              # OT always in hours
                total_late_minutes += day_late_minutes  # late in *minutes*

            # convert total late minutes to hours for storage/display
            total_late_hours = total_late_minutes / 60.0
            late_after_grace_hours = max(0.0, total_late_hours - (grace_minutes / 60.0))
            slip.total_late_login_minutes = float(total_late_hours)
            slip.total_late_after_grace = float(late_after_grace_hours)
            slip.total_working_days = float(total_days)
            slip.total_worked_hours_excl_ot = float(total_normal_hours)
            slip.total_validated_overtime = float(total_ot_hours)
            slip.weekend_worked = float(weekend_worked_days)
            slip.weekend_hours = float(weekend_total_hours)
            slip.holiday_worked = float(holiday_worked_days)
            slip.holiday_hours = float(holiday_total_hours)


    def get_worked_day_lines(self, contracts, date_from, date_to):
        """Hourly work rows use completed attendance, not scheduled workdays."""
        rows = super().get_worked_day_lines(contracts, date_from, date_to)
        hourly_contracts = contracts.filtered(lambda contract: contract.wage_type == 'hourly')
        hourly_ids = set(hourly_contracts.ids)
        rows = [row for row in rows if not (
            row.get('contract_id') in hourly_ids and row.get('code') in ('WORK100', 'DAYSWORKED'))]
        for contract in hourly_contracts:
            hours, days = self._bambus_hourly_billable_hours(
                contract.employee_id, contract, date_from, date_to)
            rows.append({'name': 'Hourly Attendance', 'sequence': 1, 'code': 'WORK100',
                         'contract_id': contract.id, 'number_of_days': days,
                         'number_of_hours': hours})
        return rows
