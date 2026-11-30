from datetime import datetime, time

import pytz

from odoo import api, models, fields


def build_google_maps_route_url(coords_list):
    """Generate official Google Maps walking route URL for coordinate points."""
    if not coords_list:
        return False
    valid_coords = [c for c in coords_list if c and (c[0] != 0 or c[1] != 0)]
    if not valid_coords:
        return False
    if len(valid_coords) == 1:
        lat, lng = valid_coords[0]
        return f"https://www.google.com/maps?q={lat},{lng}"
    
    start_lat, start_lng = valid_coords[0]
    end_lat, end_lng = valid_coords[-1]
    
    if len(valid_coords) == 2:
        return f"https://www.google.com/maps/dir/?api=1&origin={start_lat},{start_lng}&destination={end_lat},{end_lng}&travelmode=walking"
    
    intermediate = valid_coords[1:-1]
    if len(intermediate) <= 8:
        sampled = intermediate
    else:
        step = (len(intermediate) - 1) / 7.0
        sampled = [intermediate[int(round(i * step))] for i in range(8)]
    
    waypoints_str = "|".join([f"{pt[0]},{pt[1]}" for pt in sampled])
    return f"https://www.google.com/maps/dir/?api=1&origin={start_lat},{start_lng}&destination={end_lat},{end_lng}&waypoints={waypoints_str}&travelmode=walking"


class HrAEmployeeInherit(models.Model):
    _inherit = "hr.employee"
    
    is_enrolled=fields.Boolean("Is Enrolled")
    last_photo_update_time=fields.Datetime("Last photo update time",default=fields.Datetime.now())
    has_employee_tracking = fields.Boolean(related="company_id.employee_tracking", string="Employee Tracking Enabled")
    track_employee = fields.Boolean("Track Employee", default=False)
    track_latitude = fields.Float("Track Latitude", digits=(10, 7))
    track_longitude = fields.Float("Track Longitude", digits=(10, 7))
    track_last_updated_at = fields.Datetime("Last Location Update")
    track_map_url = fields.Char("Open in Maps", compute="_compute_track_map_url")
    tracking_route_url = fields.Char("Open tracking route", compute="_compute_tracking_route_url")
    location_log_ids = fields.One2many("hr.employee.location.log", "employee_id", string="Location Logs")

    @api.depends('last_attendance_id.check_in', 'last_attendance_id.check_out',
                 'last_attendance_id.missing_checkout', 'company_id.manual_checkout_required')
    def _compute_attendance_state(self):
        super()._compute_attendance_state()
        now = fields.Datetime.now()
        for employee in self.filtered(lambda employee: employee.attendance_state == 'checked_in'):
            attendance = employee.last_attendance_id.sudo()
            if attendance.missing_checkout or attendance._is_new_attendance_day(now):
                employee.attendance_state = 'checked_out'

    def _attendance_action_change(self, geo_information=None):
        self.ensure_one()
        if not self.company_id.manual_checkout_required:
            return super()._attendance_action_change(geo_information)

        Attendance = self.env['hr.attendance']
        Attendance._lock_punch_employee(self)
        now = fields.Datetime.now()
        previous = Attendance._open_attendance_at(self, now)
        if previous and not previous._is_new_attendance_day(now):
            previous.write({'check_out': now, **{
                f'out_{key}': value for key, value in (geo_information or {}).items()
            }})
            return previous
        if previous:
            previous._mark_missing_checkout()
        return Attendance.create({'employee_id': self.id, 'check_in': now, **{
            f'in_{key}': value for key, value in (geo_information or {}).items()
        }})

    def _compute_hours_today(self):
        Attendance = self.env['hr.attendance']
        missing = Attendance.search([
            ('employee_id', 'in', self.ids), ('missing_checkout', '=', True),
        ])
        manual = self.filtered('company_id.manual_checkout_required') | missing.employee_id
        super(HrAEmployeeInherit, self - manual)._compute_hours_today()
        now = fields.Datetime.now()
        for employee in manual:
            timezone = pytz.timezone(employee.tz or 'UTC')
            local_now = pytz.UTC.localize(now).astimezone(timezone)
            start = timezone.localize(datetime.combine(local_now.date(), time.min), is_dst=False)
            start = start.astimezone(pytz.UTC).replace(tzinfo=None)
            attendances = Attendance.search([
                ('employee_id', '=', employee.id), ('check_in', '<=', now),
                ('missing_checkout', '=', False),
                '|', ('check_out', '>=', start), ('check_out', '=', False),
            ], order='check_in, id')
            hours = [
                ((attendance.check_out or now) - max(attendance.check_in, start)).total_seconds() / 3600
                for attendance in attendances
                if attendance.check_out or not attendance._is_new_attendance_day(now)
            ]
            employee.hours_today = sum(hours)
            employee.last_attendance_worked_hours = hours[-1] if hours else 0
            employee.hours_previously_today = sum(hours[:-1])

    @api.depends("track_latitude", "track_longitude")
    def _compute_track_map_url(self):
        for record in self:
            if record.track_latitude and record.track_longitude:
                record.track_map_url = f"https://www.google.com/maps?q={record.track_latitude},{record.track_longitude}"
            else:
                record.track_map_url = False

    @api.depends("location_log_ids.latitude", "location_log_ids.longitude", "track_latitude", "track_longitude")
    def _compute_tracking_route_url(self):
        import json
        for record in self:
            coords = []
            today_start = fields.Datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
            logs = record.location_log_ids.filtered(lambda l: l.timestamp and l.timestamp >= today_start)
            if not logs:
                logs = record.location_log_ids
            if logs:
                for log in sorted(logs, key=lambda l: l.timestamp or fields.Datetime.now()):
                    if log.latitude or log.longitude:
                        coords.append((log.latitude, log.longitude))
            
            if not coords:
                latest_att = self.env["hr.attendance"].sudo().search([
                    ("employee_id", "=", record.id)
                ], order="check_in desc", limit=1)
                if latest_att and latest_att.location_track_logs:
                    try:
                        data = json.loads(latest_att.location_track_logs)
                        if isinstance(data, list):
                            for item in data:
                                c = item.get("coordinates") if isinstance(item, dict) else item
                                if isinstance(c, (list, tuple)) and len(c) >= 2:
                                    if c[0] or c[1]:
                                        coords.append((c[0], c[1]))
                    except Exception:
                        pass
            
            if not coords and record.track_latitude and record.track_longitude:
                coords.append((record.track_latitude, record.track_longitude))

            record.tracking_route_url = build_google_maps_route_url(coords)

    @api.model
    def get_today_location_logs(self, employee_id):
        employee = self.browse(employee_id)
        if not employee.exists():
            return {
                "status": "error",
                "message": "Employee not found",
                "points": [],
                "is_checked_in": False,
                "attendance_state": "checked_out",
            }
        now = fields.Datetime.now()
        open_attendance = self.env["hr.attendance"].sudo()._open_attendance_at(employee, now)
        if open_attendance and open_attendance._is_new_attendance_day(now):
            open_attendance = open_attendance.browse()
        is_checked_in = bool(open_attendance)
        today_start = fields.Datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        logs = employee.location_log_ids.filtered(lambda l: l.timestamp and l.timestamp >= today_start)
        points = []
        for log in sorted(logs, key=lambda l: l.timestamp or fields.Datetime.now()):
            if log.latitude or log.longitude:
                points.append({
                    "latitude": log.latitude,
                    "longitude": log.longitude,
                    "timestamp": fields.Datetime.to_string(log.timestamp),
                })
        return {
            "status": "success",
            "is_checked_in": is_checked_in,
            "attendance_state": employee.attendance_state or ("checked_in" if is_checked_in else "checked_out"),
            "track_latitude": employee.track_latitude,
            "track_longitude": employee.track_longitude,
            "track_last_updated_at": fields.Datetime.to_string(employee.track_last_updated_at) if employee.track_last_updated_at else False,
            "track_map_url": employee.track_map_url,
            "tracking_route_url": employee.tracking_route_url,
            "points": points,
        }

    work_schedule_json = fields.Char("Work Schedule JSON", compute="_compute_work_schedule_json")
    
    def _compute_work_schedule_json(self):
        import json
        for record in self:
            calendar = record.resource_calendar_id
            if not calendar:
                record.work_schedule_json = "{}"
                continue
            
            schedule_data = {
                "tz": calendar.tz or self.env.user.tz or "UTC",
                "hours_per_day": calendar.hours_per_day if hasattr(calendar, 'hours_per_day') else 8.0,
                "attendances": []
            }
            
            for att in calendar.attendance_ids:
                schedule_data["attendances"].append({
                    "dayofweek": int(att.dayofweek),
                    "hour_from": att.hour_from,
                    "hour_to": att.hour_to
                })
                
            record.work_schedule_json = json.dumps(schedule_data)


class HrEmployeeLocationLog(models.Model):
    _name = "hr.employee.location.log"
    _description = "Employee Location Log"
    _order = "timestamp desc, id desc"

    employee_id = fields.Many2one("hr.employee", string="Employee", required=True, ondelete="cascade", index=True)
    latitude = fields.Float("Latitude", digits=(10, 7), required=True)
    longitude = fields.Float("Longitude", digits=(10, 7), required=True)
    timestamp = fields.Datetime("Timestamp", default=fields.Datetime.now, required=True, index=True)
    map_url = fields.Char("Map URL", compute="_compute_map_url")

    @api.depends("latitude", "longitude")
    def _compute_map_url(self):
        for record in self:
            if record.latitude and record.longitude:
                record.map_url = f"https://www.google.com/maps?q={record.latitude},{record.longitude}"
            else:
                record.map_url = False

    @api.model
    def _cron_cleanup_old_location_logs(self):
        """Remove location logs that do not belong to today."""
        today_start = fields.Datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        old_logs = self.sudo().search([('timestamp', '<', today_start)])
        if old_logs:
            old_logs.unlink()
