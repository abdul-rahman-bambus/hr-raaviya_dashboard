from collections import defaultdict
from datetime import datetime, time, timedelta

import pytz

from odoo import api, _, models, fields


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    employee_number = fields.Char(string="Employee ID", copy=False, index=True)
    blood_group = fields.Char(string="Blood Group")

    def _get_attendance_contract(self, day):
        """Contract valid on the attendance date, including historical contracts."""
        self.ensure_one()
        day = fields.Date.to_date(day)
        return self.env["hr.contract"].sudo().search([
            ("employee_id", "=", self.id),
            ("state", "!=", "cancel"),
            "|", ("date_start", "=", False), ("date_start", "<=", day),
            "|", ("date_end", "=", False), ("date_end", ">=", day),
        ], order="date_start desc, id desc", limit=1)

    def _get_attendance_work_periods(self, day):
        """Assigned work periods on a date, before holidays or personal leave."""
        self.ensure_one()
        day = fields.Date.to_date(day)
        contract = self._get_attendance_contract(day)
        calendar = contract.resource_calendar_id or self.resource_calendar_id
        if not calendar:
            return []
        week_type = str(self.env["resource.calendar.attendance"].get_week_type(day))
        rules = calendar.attendance_ids.filtered(
            lambda rule: not rule.display_type
            and rule.day_period not in ("lunch", "break")
            and rule.dayofweek == str(day.weekday())
            and (not rule.date_from or rule.date_from <= day)
            and (not rule.date_to or rule.date_to >= day)
            and (not calendar.two_weeks_calendar or rule.week_type == week_type)
        )
        return sorted((rule.hour_from, rule.hour_to) for rule in rules)

    def _is_attendance_weekly_off(self, day):
        """Schedule-based fallback when no automation template is effective."""
        self.ensure_one()
        return not self._get_attendance_work_periods(day)

    def _get_attendance_report_holidays(self, first, last, calendar, tz):
        """Match attendance reports to local dates covered by a public holiday."""
        self.ensure_one()
        start = tz.localize(datetime.combine(first, time.min)).astimezone(pytz.UTC).replace(tzinfo=None)
        stop = tz.localize(datetime.combine(last + timedelta(days=1), time.min)).astimezone(pytz.UTC).replace(tzinfo=None)
        holidays = self.env['resource.calendar.leaves'].sudo().search([
            ('resource_id', '=', False), ('company_id', 'in', [False, self.company_id.id]),
            ('calendar_id', 'in', [False, calendar.id]), ('date_from', '<', stop), ('date_to', '>', start),
        ])
        dates = set()
        for holiday in holidays:
            start_day = pytz.UTC.localize(holiday.date_from).astimezone(tz).date()
            # An interval ending at midnight does not cover the following date.
            end_day = pytz.UTC.localize(holiday.date_to - timedelta(microseconds=1)).astimezone(tz).date()
            day = max(first, start_day)
            while day <= min(last, end_day):
                dates.add(day)
                day += timedelta(days=1)
        return dates

    def _get_report_absence_by_day(self, first, last, calendar, tz, holiday_dates, punched_dates):
        """Scheduled days without punches or marked Absent, net of approved leave."""
        self.ensure_one()
        if first > last or not (calendar and self.resource_id):
            return {}
        employee = self.sudo()
        calendar = calendar.sudo()
        resource = employee.resource_id
        start = tz.localize(datetime.combine(first, time.min))
        stop = tz.localize(datetime.combine(last + timedelta(days=1), time.min))
        schedule = calendar._attendance_intervals_batch(start, stop, resources=resource, tz=tz)[resource.id]
        leave = calendar._leave_intervals_batch(start, stop, resources=resource, tz=tz, domain=[
            ('time_type', '=', 'leave'), ('company_id', 'in', [False, employee.company_id.id]),
            ('resource_id', '=', resource.id), ('holiday_id.state', '=', 'validate'),
        ])[resource.id]
        marked_absent = set()
        if 'bambus.attendance.day.review' in self.env:
            marked_absent = set(self.env['bambus.attendance.day.review'].sudo().search([
                ('employee_id', '=', employee.id), ('company_id', '=', employee.company_id.id),
                ('date', '>=', first), ('date', '<=', last),
                ('attendance_status_manual', '=', True), ('status', '=', 'absent'),
            ]).mapped('date'))
        scheduled_seconds = defaultdict(float)
        for begin, end, _records in schedule:
            scheduled_seconds[begin.date()] += (end - begin).total_seconds()
        uncovered_seconds = defaultdict(float)
        for begin, end, _records in schedule - leave:
            uncovered_seconds[begin.date()] += (end - begin).total_seconds()
        return {
            day: uncovered_seconds[day] / seconds
            for day, seconds in scheduled_seconds.items()
            if seconds > 0 and uncovered_seconds[day] and day not in holiday_dates
            and (day not in punched_dates or day in marked_absent) and not employee._is_attendance_weekly_off(day)
        }

    def _get_attendance_day_pay_hours(self, day, worked_hours):
        """Classification hours; extensions may add explicitly excused time.

        Actual attendance/hourly billable hours must never use this value.
        """
        self.ensure_one()
        return float(worked_hours or 0.0)

    def _attendance_exception_components(self, day):
        """Optional session review engine supplied by the HR dashboard module."""
        return None

    def _get_attendance_day_fraction(self, day, worked_hours, half_day_hours, full_day_hours):
        hours = self._get_attendance_day_pay_hours(day, worked_hours)
        return 1.0 if hours >= full_day_hours else .5 if hours >= half_day_hours else 0.0

    def _is_paid_attendance_weekly_off(self, day, contract):
        """Normal day credit; callers exclude overlapping public holidays."""
        self.ensure_one()
        day = fields.Date.to_date(day)
        return bool(contract and contract.wage_type == 'monthly'
                    and (not contract.date_start or day >= contract.date_start)
                    and (not contract.date_end or day <= contract.date_end)
                    and self._is_attendance_weekly_off(day))

    def _is_paid_attendance_public_holiday(self, day, contract):
        """Legacy behavior has no automatic unworked public-holiday credit."""
        self.ensure_one()
        return False

    def _get_attendance_hourly_limit(self, day, contract):
        self.ensure_one()
        return float(contract.hourly_wage_hour_limit or 0.0) if contract else 0.0

    _sql_constraints = [
        ("employee_number_unique", "unique(employee_number)", "Employee ID must be unique."),
    ]

    @api.model_create_multi
    def create(self, vals_list):
        sequence = self.env["ir.sequence"]
        for values in vals_list:
            if not values.get("employee_number"):
                values["employee_number"] = sequence.next_by_code("hr.employee.number")
        return super().create(vals_list)
