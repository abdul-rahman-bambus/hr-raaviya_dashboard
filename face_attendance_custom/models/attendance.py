from datetime import datetime, time, timedelta
import pytz

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import create_index, format_datetime
from .employee import build_google_maps_route_url


_MARK_MISSING_CHECKOUT = object()


class HrAttendanceInherit(models.Model):
    _inherit = "hr.attendance"
    
    recognized_face_checkin=fields.Image("Recognized Face Check-In",max_width=320,max_height=240)
    recognized_face_checkout=fields.Image("Recognized Face Check-Out",max_width=320,max_height=240)
    attendance_client_id=fields.Char("Attendance client ID")
    checkin_address = fields.Char("Check-In Address")
    checkout_address = fields.Char("Check-Out Address")
    track_employee = fields.Boolean(related="employee_id.track_employee", string="Track Employee")
    location_track_logs = fields.Text("Location Track Logs")
    tracking_route_url = fields.Char("Open tracking route", compute="_compute_tracking_route_url")

    expected_checkout_time = fields.Datetime("Expected Checkout Time", compute="_compute_expected_checkout_time")
    missing_checkout = fields.Boolean("Missing Checkout", readonly=True, copy=False)

    def init(self):
        super().init()
        create_index(
            self.env.cr, "face_attendance_missing_checkout_idx", self._table,
            ["employee_id", "check_in"], where="missing_checkout IS TRUE",
        )

    @api.model
    def _lock_punch_employee(self, employee):
        # A concurrent punch retries with a fresh snapshot under Odoo's
        # repeatable-read isolation, even when it started before this punch committed.
        self.env.cr.execute("UPDATE hr_employee SET id = id WHERE id = %s", [employee.id])

    @api.model
    def _open_attendance_at(self, employee, at):
        return self.search([
            ('employee_id', '=', employee.id), ('check_in', '<=', at),
            ('check_out', '=', False), ('missing_checkout', '=', False),
        ], order='check_in desc, id desc', limit=1)

    def _is_new_attendance_day(self, at):
        """An overnight checkout belongs to the prior shift until its scheduled end."""
        self.ensure_one()
        employee = self.employee_id
        if not employee.company_id.manual_checkout_required or at <= self.check_in:
            return False
        calendar = employee.resource_calendar_id
        tz = pytz.timezone(calendar.tz or employee._get_tz())
        local_in = pytz.UTC.localize(self.check_in).astimezone(tz)
        local_at = pytz.UTC.localize(at).astimezone(tz)
        if local_at.date() == local_in.date():
            return False

        next_day = local_in.date() + timedelta(days=1)
        midnight = tz.localize(datetime.combine(next_day, time.min), is_dst=False)
        if not calendar or employee.is_flexible:
            return True
        next_midnight = tz.localize(datetime.combine(next_day + timedelta(days=1), time.min), is_dst=False)
        intervals = calendar.sudo()._attendance_intervals_batch(
            local_in, next_midnight, resources=employee.resource_id.sudo(), tz=tz,
        )[employee.resource_id.id]
        # Odoo represents 24:00 as the last microsecond of the day.
        edge = timedelta(microseconds=1)
        if not any(start < midnight <= stop + edge for start, stop, _rules in intervals):
            return True
        shift_end = midnight
        for start, stop, _rules in intervals:
            if start <= shift_end + edge and stop > shift_end:
                shift_end = stop
        if shift_end == midnight:
            return True
        grace = timedelta(hours=max(employee.company_id.auto_check_out_tolerance, 0))
        return local_at > shift_end + grace

    def _mark_missing_checkout(self):
        self.filtered(lambda record: not record.check_out and not record.missing_checkout).with_context(
            _mark_missing_checkout=_MARK_MISSING_CHECKOUT,
        ).write({'missing_checkout': True})

    @api.constrains('check_in', 'check_out', 'employee_id', 'missing_checkout')
    def _check_validity(self):
        """Retain standard overlap checks and count only live records as open."""
        open_records = self.filtered(lambda attendance: not attendance.check_out)
        missing = self.search([
            ('employee_id', 'in', open_records.employee_id.ids), ('missing_checkout', '=', True),
        ]) if open_records else self.browse()
        special = open_records.filtered(lambda attendance: attendance.employee_id in missing.employee_id)
        super(HrAttendanceInherit, self - special)._check_validity()
        for attendance in special:
            domain = [('employee_id', '=', attendance.employee_id.id), ('id', '!=', attendance.id)]
            if self.search_count(domain + [
                '|', ('check_in', '=', attendance.check_in),
                '&', ('check_in', '<', attendance.check_in), ('check_out', '>', attendance.check_in),
            ], limit=1):
                raise ValidationError(_("This check-in overlaps another attendance for %s.", attendance.employee_id.name))
            if not attendance.missing_checkout and self.search_count(domain + [
                ('check_out', '=', False), ('missing_checkout', '=', False),
            ], limit=1):
                raise ValidationError(_("%s already has an active attendance.", attendance.employee_id.name))

    @api.depends("location_track_logs", "in_latitude", "in_longitude", "out_latitude", "out_longitude")
    def _compute_tracking_route_url(self):
        import json
        for record in self:
            coords = []
            if record.location_track_logs:
                try:
                    data = json.loads(record.location_track_logs)
                    if isinstance(data, list):
                        for item in data:
                            c = item.get("coordinates") if isinstance(item, dict) else item
                            if isinstance(c, (list, tuple)) and len(c) >= 2:
                                if c[0] or c[1]:
                                    coords.append((c[0], c[1]))
                except Exception:
                    pass
            if not coords:
                if record.in_latitude and record.in_longitude:
                    coords.append((record.in_latitude, record.in_longitude))
                if record.out_latitude and record.out_longitude and (record.out_latitude != record.in_latitude or record.out_longitude != record.in_longitude):
                    coords.append((record.out_latitude, record.out_longitude))

            record.tracking_route_url = build_google_maps_route_url(coords)

    def _summarize_location_track_logs(self):
        import json
        import pytz
        for record in self:
            if not record.employee_id or not record.check_in or not record.check_out:
                continue

            logs = self.env["hr.employee.location.log"].sudo().search([
                ("employee_id", "=", record.employee_id.id),
                ("timestamp", ">=", record.check_in),
                ("timestamp", "<=", record.check_out),
            ], order="timestamp asc, id asc")

            if not logs and not record.employee_id.track_employee:
                continue

            if not logs and record.location_track_logs:
                try:
                    existing_data = json.loads(record.location_track_logs)
                    if isinstance(existing_data, list) and len(existing_data) > 2:
                        # Rich route with intermediate waypoints already provided by offline-first mobile app! Preserve it!
                        continue
                except Exception:
                    pass

            tz_name = record.employee_id.resource_calendar_id.tz or self.env.user.tz or "UTC"
            try:
                tz = pytz.timezone(tz_name)
            except Exception:
                tz = pytz.utc

            summary = []
            if logs:
                for log in logs:
                    log_utc = log.timestamp.replace(tzinfo=pytz.utc)
                    local_time = log_utc.astimezone(tz).strftime("%d-%m-%Y %H:%M:%S")
                    summary.append({
                        "timestamp": local_time,
                        "coordinates": [log.latitude, log.longitude]
                    })
            else:
                if record.in_latitude and record.in_longitude:
                    in_time = record.check_in.replace(tzinfo=pytz.utc).astimezone(tz).strftime("%d-%m-%Y %H:%M:%S")
                    summary.append({
                        "timestamp": in_time,
                        "coordinates": [record.in_latitude, record.in_longitude]
                    })
                if record.out_latitude and record.out_longitude and (record.out_latitude != record.in_latitude or record.out_longitude != record.in_longitude):
                    out_time = record.check_out.replace(tzinfo=pytz.utc).astimezone(tz).strftime("%d-%m-%Y %H:%M:%S")
                    summary.append({
                        "timestamp": out_time,
                        "coordinates": [record.out_latitude, record.out_longitude]
                    })

            if summary:
                record.location_track_logs = json.dumps(summary)

    def write(self, vals):
        if 'missing_checkout' in vals and self.env.context.get('_mark_missing_checkout') is not _MARK_MISSING_CHECKOUT:
            raise ValidationError(_("Missing Checkout is set by the attendance workflow. Enter the actual checkout to resolve it."))
        if vals.get('check_out') and any(self.mapped('missing_checkout')):
            vals = dict(vals, missing_checkout=False)
        res = super().write(vals)
        if "check_out" in vals and vals.get("check_out"):
            self._summarize_location_track_logs()
        return res

    @api.constrains('check_in', 'check_out', 'employee_id')
    def _check_validity(self):
        """Allow creating a new open check-in on a new day even if a previous day's attendance has no check_out,
        while still enforcing same-day single open attendance and no overlapping time slices."""
        for attendance in self:
            last_attendance_before_check_in = self.env['hr.attendance'].search([
                ('employee_id', '=', attendance.employee_id.id),
                ('check_in', '<=', attendance.check_in),
                ('id', '!=', attendance.id),
            ], order='check_in desc', limit=1)
            if (
                last_attendance_before_check_in
                and last_attendance_before_check_in.check_out
                and last_attendance_before_check_in.check_out > attendance.check_in
            ):
                raise ValidationError(_(
                    "Cannot create new attendance record for %(empl_name)s, the employee was already checked in on %(datetime)s",
                    empl_name=attendance.employee_id.name,
                    datetime=format_datetime(self.env, attendance.check_in, dt_format=False),
                ))

            if not attendance.check_out:
                timezone = pytz.timezone(attendance.employee_id._get_tz())
                local_day = pytz.UTC.localize(attendance.check_in).astimezone(timezone).date()
                local_start = timezone.localize(datetime.combine(local_day, time.min), is_dst=False)
                local_end = timezone.localize(datetime.combine(local_day + timedelta(days=1), time.min), is_dst=False)
                same_day_open = self.env['hr.attendance'].search([
                    ('employee_id', '=', attendance.employee_id.id),
                    ('check_out', '=', False),
                    ('check_in', '>=', local_start.astimezone(pytz.UTC).replace(tzinfo=None)),
                    ('check_in', '<', local_end.astimezone(pytz.UTC).replace(tzinfo=None)),
                    ('id', '!=', attendance.id),
                ], order='check_in desc', limit=1)
                if same_day_open:
                    raise ValidationError(_(
                        "Cannot create new attendance record for %(empl_name)s, the employee hasn't checked out since %(datetime)s",
                        empl_name=attendance.employee_id.name,
                        datetime=format_datetime(self.env, same_day_open.check_in, dt_format=False),
                    ))
            else:
                last_attendance_before_check_out = self.env['hr.attendance'].search([
                    ('employee_id', '=', attendance.employee_id.id),
                    ('check_in', '<', attendance.check_out),
                    ('id', '!=', attendance.id),
                ], order='check_in desc', limit=1)
                if last_attendance_before_check_out and last_attendance_before_check_in != last_attendance_before_check_out:
                    raise ValidationError(_(
                        "Cannot create new attendance record for %(empl_name)s, the employee was already checked in on %(datetime)s",
                        empl_name=attendance.employee_id.name,
                        datetime=format_datetime(self.env, last_attendance_before_check_out.check_in, dt_format=False),
                    ))

    @api.model_create_multi
    def create(self, vals_list):
        if any(values.get('missing_checkout') for values in vals_list):
            raise ValidationError(_("Missing Checkout is set by the attendance workflow."))
        records = super().create(vals_list)
        for rec in records:
            if rec.check_out:
                rec._summarize_location_track_logs()
        return records

    def _compute_expected_checkout_time(self):
        import pytz
        from datetime import timedelta
        for record in self:
            if not record.check_in or not record.employee_id:
                record.expected_checkout_time = False
                continue
            
            calendar = record.employee_id.resource_calendar_id
            if not calendar:
                record.expected_checkout_time = record.check_in + timedelta(hours=8)
                continue
                
            fallback_hours = calendar.hours_per_day if hasattr(calendar, 'hours_per_day') and calendar.hours_per_day else 8.0
            
                
            tz_name = calendar.tz or self.env.user.tz or 'UTC'
            tz = pytz.timezone(tz_name)
            
            check_in_utc = record.check_in.replace(tzinfo=pytz.utc)
            check_in_local = check_in_utc.astimezone(tz)
            
            day_of_week = str(check_in_local.weekday())
            day_attendances = calendar.attendance_ids.filtered(lambda a: a.dayofweek == day_of_week)
            
            if not day_attendances:
                record.expected_checkout_time = record.check_in + timedelta(hours=fallback_hours)
                continue
                
            max_hour_to = max(day_attendances.mapped('hour_to'))
            hours = int(max_hour_to)
            minutes = int((max_hour_to - hours) * 60)
            
            checkout_local = check_in_local.replace(hour=hours, minute=minutes, second=0, microsecond=0)
            if checkout_local <= check_in_local:
                # Checked in after shift ends, fallback to standard daily hours
                record.expected_checkout_time = record.check_in + timedelta(hours=fallback_hours)
            else:
                record.expected_checkout_time = checkout_local.astimezone(pytz.utc).replace(tzinfo=None)

    def _get_scheduled_auto_checkout_deadline(self):
        """Return naive UTC auto-checkout deadline for scheduled days, or False to ignore."""
        self.ensure_one()
        if not self.check_in or not self.employee_id or self.employee_id.is_flexible:
            return False

        calendar = self.employee_id.resource_calendar_id
        if not calendar:
            return False

        tz_name = calendar.tz or self.employee_id.tz or self.env.user.tz or "UTC"
        tz = pytz.timezone(tz_name)
        check_in_local = pytz.UTC.localize(self.check_in).astimezone(tz)
        local_date = check_in_local.date()

        day_attendances = calendar.attendance_ids.filtered(
            lambda att: att.dayofweek == str(local_date.weekday())
            and (not att.two_weeks_calendar or att.week_type == str(att.get_week_type(local_date)))
        )
        if not day_attendances:
            return False

        max_hour_to = max(day_attendances.mapped("hour_to"))
        scheduled_end_naive = datetime.combine(local_date, time.min) + timedelta(minutes=round(max_hour_to * 60))
        tolerance = max(self.employee_id.company_id.auto_check_out_tolerance or 0.0, 0.0)

        if check_in_local.replace(tzinfo=None) >= scheduled_end_naive:
            # Post-shift check-in: close after tolerance, or 1 minute if tolerance is 0
            if tolerance > 0:
                return self.check_in + timedelta(hours=tolerance)
            return self.check_in + timedelta(minutes=1)

        deadline_naive = scheduled_end_naive + timedelta(hours=tolerance)
        return tz.localize(deadline_naive, is_dst=False).astimezone(pytz.UTC).replace(tzinfo=None)

    @api.model
    def _cron_auto_check_out(self):
        """Close open scheduled-day attendances at scheduled end + tolerance; ignore unscheduled/off-days."""
        to_verify = self.search([
            ("check_out", "=", False),
            ("missing_checkout", "=", False),
            ("employee_id.company_id.manual_checkout_required", "=", False),
            ("employee_id.company_id.auto_check_out", "=", True),
        ])
        if not to_verify:
            return

        now = fields.Datetime.now()
        body = _("This attendance was automatically checked out because the employee exceeded the allowed time for their scheduled work hours.")
        for att in to_verify:
            deadline = att._get_scheduled_auto_checkout_deadline()
            if deadline and now >= deadline:
                att.write({
                    "check_out": deadline,
                    "out_mode": "auto_check_out",
                })
                att.message_post(body=body)
