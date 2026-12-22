# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError
from datetime import datetime, time, timedelta
import pytz

from .attendance_read_scope import DashboardReadScope


_DASHBOARD_PUNCHES_RECOMPUTED = object()


class AttendanceDashboard(models.AbstractModel):
    _name = 'bambus.attendance.dashboard'
    _description = 'Daily Attendance Service'

    @api.model
    def _paid_day_info(self, employee, day, contract, holidays_by_schedule=None):
        info = {"kind": False, "eligible": False, "withheld": False, "reason": ""}
        if not contract or contract.wage_type not in ("monthly", "daily"):
            return info
        tzname = contract.resource_calendar_id.tz or self.env.user.tz or "UTC"
        if holidays_by_schedule is None:
            holidays_by_schedule = {}
        key = (contract.resource_calendar_id.id, tzname, day)
        if key not in holidays_by_schedule:
            holidays_by_schedule[key] = self.env["hr.payslip"]._get_public_holiday_dates(contract, day, day, tzname)
        if day in holidays_by_schedule[key]:
            kind = "public_holiday"
            eligible = employee._is_paid_attendance_public_holiday(day, contract, ignore_withholding=True)
        elif contract.wage_type == "monthly" and employee._is_attendance_weekly_off(day):
            kind = "weekly_off"
            eligible = employee._is_paid_attendance_weekly_off(day, contract, ignore_withholding=True)
        else:
            return info
        decision = employee._get_paid_day_decision(day, kind)
        return {"kind": kind, "eligible": eligible,
                "withheld": decision.action == "withhold", "reason": decision.reason or ""}

    @api.model
    def _can_withhold_normal_day_pay(self, employee, day, contract, review, punches, special_kind):
        return bool(
            review and review.attendance_status_manual and review.status == "absent"
            and contract and contract.company_id == employee.company_id
            and contract.wage_type in ("monthly", "daily")
            and not special_kind and not employee._is_attendance_weekly_off(day)
            and employee._get_attendance_automation_template(day)
            and employee._get_attendance_work_periods(day)
            and any(punch.check_out and punch.worked_hours > 0 for punch in punches)
        )

    @api.model
    def set_dashboard_paid_day(self, employee_id, selected_date, kind, action, reason=None, compact_response=False,
                               card_filters=None):
        """Append an audited exception; never alter punches or saved extra pay."""
        if not self.env.user.has_group("hr.group_hr_user"):
            raise UserError(_("Only HR officers can change paid-day credit."))
        if kind not in ("weekly_off", "public_holiday", "regular") or action not in ("withhold", "restore"):
            raise ValidationError(_("Invalid paid-day decision."))
        reason = (reason or "").strip()
        if action == "restore" and not reason:
            raise ValidationError(_("Enter a reason to restore paid-day credit."))
        day = fields.Date.to_date(selected_date)
        if not day:
            raise ValidationError(_("Select an attendance date."))
        employee = self.env["hr.employee"].browse(employee_id).exists()
        if not employee:
            raise UserError(_("The employee is not available."))
        employee.check_access("read")
        if employee.company_id not in self.env.companies:
            raise UserError(_("The employee is outside your allowed companies."))
        if kind == "regular" and employee.company_id != self.env.company:
            raise UserError(_("Select the employee's company before changing normal day pay."))
        # Serialize decisions for this employee so concurrent clicks cannot
        # replace one another silently. Audit records are append-only for HR.
        self.env.cr.execute("SELECT id FROM hr_employee WHERE id = %s FOR UPDATE", [employee.id])
        latest = employee._get_paid_day_decision(day, kind)
        if action == "withhold":
            if latest.action == "withhold":
                raise UserError(_("This paid-day credit is already withheld. Refresh the dashboard."))
            contract = employee._get_attendance_contract(day)
            info = self._paid_day_info(employee, day, contract)
            if kind == "regular":
                review = self._day_review(employee, day)
                if review:
                    review._check_review_access()
                    self.env.cr.execute("SELECT id FROM bambus_attendance_day_review WHERE id = %s FOR UPDATE", [review.id])
                if not self._can_withhold_normal_day_pay(
                    employee, day, contract, review, review._review_attendances() if review else (), info["kind"],
                ):
                    raise UserError(_("Mark the scheduled workday Absent before withholding normal pay. "
                                      "A completed punch and a Monthly or Daily contract with an effective attendance template are required."))
            elif info["kind"] != kind or not info["eligible"]:
                raise UserError(_("This date is not eligible for this paid-day credit."))
        elif latest.action != "withhold":
            raise UserError(_("There is no withheld paid-day credit to restore."))
        self.env["bambus.attendance.paid.day.decision"].sudo().create({
            "employee_id": employee.id, "date": day, "kind": kind,
            "action": action, "reason": reason, "actor_id": self.env.uid,
            "regular_revision": latest.regular_revision + 1 if kind == "regular" else 0,
        })
        if compact_response and card_filters is not None:
            return self.get_attendance_dashboard(
                day, offset=0, limit=1, refresh_employee_id=employee.id,
                query=card_filters.get('query', ''), status_filter=card_filters.get('status_filter', 'all'),
                employee_filter_id=card_filters.get('employee_filter_id', False),
            )
        return self.get_attendance_dashboard(day, **(
            {'offset': 0, 'limit': 1, 'employee_filter_id': employee.id, 'refresh_employee_only': True}
            if compact_response else {}
        ))

    @api.model
    def _dashboard_punch_domain(self, employee, day, timezone):
        start = timezone.localize(datetime.combine(day, time.min))
        end = timezone.localize(datetime.combine(day + timedelta(days=1), time.min))
        return [('employee_id', '=', employee.id),
                ('check_in', '>=', start.astimezone(pytz.UTC).replace(tzinfo=None)),
                ('check_in', '<', end.astimezone(pytz.UTC).replace(tzinfo=None))]

    @api.model
    def open_dashboard_attendance_entries(self, employee_id, selected_date):
        """Open actual punches using the dashboard's local check-in date."""
        self.env['hr.attendance'].check_access('read')
        employee = self.env['hr.employee'].browse(employee_id).exists()
        if not employee:
            raise UserError(_("The employee is not available."))
        employee.check_access('read')
        day = fields.Date.to_date(selected_date)
        if not day:
            raise ValidationError(_("Select an attendance date."))
        timezone = pytz.timezone(self.env.context.get('tz') or self.env.user.tz or 'UTC')
        return {
            'type': 'ir.actions.act_window',
            'name': _("Attendance Entries: %(employee)s (%(date)s)", employee=employee.name, date=day),
            'res_model': 'hr.attendance',
            'views': [(False, 'list'), (False, 'form')],
            'target': 'current',
            'domain': [(field, op, fields.Datetime.to_string(value) if field == 'check_in' else value)
                       for field, op, value in self._dashboard_punch_domain(employee, day, timezone)],
            'context': {'default_employee_id': employee.id},
        }

    @api.model
    def _dashboard_punch_employee(self, employee_id, selected_date):
        if not self.env.user.has_group('hr.group_hr_user'):
            raise UserError(_('Only HR officers can update employee attendance.'))
        employee = self.env['hr.employee'].browse(employee_id).exists()
        day = fields.Date.to_date(selected_date)
        if not employee or not day:
            raise UserError(_('Select an employee and attendance date.'))
        employee.check_access('read')
        if employee.company_id != self.env.company:
            raise UserError(_('Select the employee company before updating attendance.'))
        if employee._get_attendance_contract(day).wage_type not in ('monthly', 'daily'):
            raise UserError(_('This punch editor requires a Monthly or Daily contract on the selected date.'))
        timezone = pytz.timezone(self.env.context.get('tz') or self.env.user.tz or 'UTC')
        return employee, day, timezone

    @api.model
    def _dashboard_punch_times(self, punch, day, timezone):
        start = pytz.UTC.localize(punch.check_in).astimezone(timezone)
        end = pytz.UTC.localize(punch.check_out).astimezone(timezone) if punch.check_out else None
        return {
            'id': punch.id, 'check_in': start.strftime('%H:%M'),
            'check_out': end.strftime('%H:%M') if end else '',
            'checkout_day_offset': (end.date() - day).days if end else 0,
        }

    @api.model
    def get_dashboard_punch_sessions(self, employee_id, selected_date):
        employee, day, timezone = self._dashboard_punch_employee(employee_id, selected_date)
        punches = self.env['hr.attendance'].search(self._dashboard_punch_domain(employee, day, timezone),
                                                  order='check_in, id')
        punches.check_access('write')
        return {'sessions': [self._dashboard_punch_times(punch, day, timezone) for punch in punches],
                'version': punches._revision_punches()}

    @api.model
    def save_dashboard_punch_sessions(self, employee_id, selected_date, sessions, version,
                                      reason='', card_filters=None):
        employee, day, timezone = self._dashboard_punch_employee(employee_id, selected_date)
        attendance = self.env['hr.attendance']
        if not isinstance(sessions, list) or any(
            not isinstance(row, dict) or (row.get('id') is not False and
                                          (type(row.get('id')) is not int or row['id'] <= 0))
            or type(row.get('deleted', False)) is not bool
            or (row.get('deleted') and not row['id'])
            for row in sessions
        ):
            raise ValidationError(_('Invalid attendance sessions.'))
        if not isinstance(reason, str):
            raise ValidationError(_('Enter the reason as text.'))
        with self.env.cr.savepoint():
            # Update the row version without changing employee data. Concurrent
            # saves, including two inserts on an empty day, then retry with a
            # fresh database snapshot before comparing the punches.
            self.env.cr.execute('UPDATE hr_employee SET write_date = write_date WHERE id = %s', [employee.id])
            punches = attendance.search(self._dashboard_punch_domain(employee, day, timezone), order='check_in, id')
            punches.check_access('write')
            if punches:
                self.env.cr.execute('SELECT id FROM hr_attendance WHERE id IN %s ORDER BY id FOR UPDATE',
                                    [tuple(punches.ids)])
                punches.invalidate_recordset(['check_in', 'check_out'])
            existing_ids = [row['id'] for row in sessions if row['id']]
            if sorted(existing_ids) != sorted(punches.ids) or version != punches._revision_punches():
                raise UserError(_('The punches changed while you were editing. Reopen the editor to see the latest times.'))

            def parse(value, date):
                try:
                    local = timezone.localize(datetime.combine(date, datetime.strptime(value, '%H:%M').time()),
                                              is_dst=None)
                except (TypeError, ValueError, pytz.InvalidTimeError):
                    raise ValidationError(_('Enter a valid local time in HH:MM format.'))
                return local.astimezone(pytz.UTC).replace(tzinfo=None)

            updates, additions, deletions = {}, [], []
            for row in sessions:
                punch_id = row['id']
                if row.get('deleted'):
                    deletions.append(punch_id)
                    continue
                punch = punches.browse(punch_id) if punch_id else attendance.browse()
                original = self._dashboard_punch_times(punch, day, timezone) if punch else {}
                check_in, check_out = row.get('check_in'), row.get('check_out')
                next_day = row.get('checkout_day_offset', 0)
                if type(next_day) is not int or next_day not in (0, 1, original.get('checkout_day_offset')):
                    raise ValidationError(_('Select a valid checkout day.'))
                if not punch and not check_in and not check_out:
                    continue
                values = {}
                if check_in != original.get('check_in'):
                    values['check_in'] = parse(check_in, day)
                if check_out != original.get('check_out', '') or next_day != original.get('checkout_day_offset', 0):
                    if not check_out and punch and punch.check_out:
                        raise ValidationError(_('Enter a checkout time to correct this completed session.'))
                    values['check_out'] = parse(check_out, day + timedelta(days=next_day)) if check_out else False
                if punch and values:
                    updates[punch.id] = values
                elif not punch:
                    additions.append(dict(values, employee_id=employee.id, check_out=values.get('check_out', False)))
            changed = updates or additions or deletions
            if changed:
                punches._save_dashboard_punch_batch(updates, additions, deletions, reason.strip())

            filters = card_filters or {}
            dashboard = self.with_context(_dashboard_punches_recomputed=_DASHBOARD_PUNCHES_RECOMPUTED) \
                if changed else self
            return dashboard.get_attendance_dashboard(
                day, offset=0, limit=1, refresh_employee_id=employee.id,
                query=filters.get('query', ''), status_filter=filters.get('status_filter', 'all'),
                employee_filter_id=filters.get('employee_filter_id', False),
            )

    @api.model
    def _employee_day_adjustments(self, employee, day, attendances, review, automation=None):
        """Shared display of live detection and saved HR decisions; no approval."""
        if automation is None:
            automation = employee._get_attendance_automation_template(day)
        fine = sum(a.bambus_fine_hours or 0.0 for a in attendances)
        # Callers refresh the detector first; its stored fine buckets already
        # include whole-day and session components. Do not query them twice.
        result = {}
        empty_absence = not attendances and review and review.attendance_status_manual and review.status == 'absent'
        for kind, detected, enabled in (
            ('fine', fine, bool(automation and (automation.late_enabled or automation.early_exit_enabled or automation.break_enabled))),
            ('overtime', sum(a.overtime_hours or 0.0 for a in attendances), bool(automation and automation.overtime_enabled)),
        ):
            state = review[kind + '_state'] if review else 'draft'
            if empty_absence and state == 'approved':
                state = 'draft'
            re_review = bool(review and review[kind + '_re_review_required'])
            hours = review[kind + '_hours'] if state == 'approved' else 0.0 if state == 'rejected' else detected
            hours = max(hours, 0.0)
            pending = re_review or bool(enabled and hours > 0 and state not in ('approved', 'rejected'))
            result.update({kind + '_hours': hours, kind + '_enabled': enabled or re_review,
                           kind + '_review_pending': pending,
                           kind + '_review_state': 'submitted' if pending else state})
        return result

    @api.model
    def get_attendance_dashboard(self, selected_date=None, offset=None, limit=25,
                                 query='', status_filter='all', employee_filter_id=False,
                                 include_logs=True, after_review=False, refresh_employee_only=False,
                                 refresh_employee_id=False, reuse_detection=False):
        """Read one day's metrics from employees, attendances and time off."""
        day = fields.Date.to_date(selected_date) if selected_date else fields.Date.context_today(self)
        scope = self.env.context.get('_bambus_dashboard_read_scope')
        if not isinstance(scope, DashboardReadScope):
            # All nested schedule/fine helpers share this read's contract batch.
            # A later request gets a fresh scope, even for the same date.
            return self.with_context(_bambus_dashboard_read_scope=DashboardReadScope(day)).get_attendance_dashboard(
                selected_date=day, offset=offset, limit=limit, query=query,
                status_filter=status_filter, employee_filter_id=employee_filter_id,
                include_logs=include_logs, after_review=after_review,
                refresh_employee_only=refresh_employee_only, refresh_employee_id=refresh_employee_id,
                reuse_detection=reuse_detection)
        company = self.env.company
        paged = offset is not None
        if paged and (type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 100):
            raise ValidationError(_('Invalid attendance batch. Use an offset of zero or greater and a limit from 1 to 100.'))
        valid_filters = {'all', 'present', 'absent', 'halfday', 'leave', 'not_marked',
                         'overtime', 'fine', 'overtime_review', 'fine_review', 'approvals',
                         'paid_weekly_off', 'unpaid_weekly_off', 'paid_public_holiday', 'unpaid_public_holiday'}
        if status_filter not in valid_filters:
            raise ValidationError(_('Invalid attendance filter.'))
        query = (query or '').strip().lower()
        try:
            employee_filter_id = int(employee_filter_id or 0)
            refresh_employee_id = int(refresh_employee_id or 0)
        except (TypeError, ValueError):
            raise ValidationError(_('Invalid employee filter.'))
        if refresh_employee_only and (not paged or employee_filter_id <= 0 or after_review or status_filter != 'all'):
            raise ValidationError(_('A card refresh requires one employee and the All attendance filter.'))
        if refresh_employee_id and (offset != 0 or limit != 1 or refresh_employee_id < 0):
            raise ValidationError(_('A card refresh requires one employee and a one-row batch.'))
        detection_employee_id = refresh_employee_id or (employee_filter_id if refresh_employee_only else 0)
        # Use the same employee population as the employee directory. Employee
        # record rules already limit this query to companies the HR user may
        # access; attendance punches must never determine roster membership.
        employee_model = self.env["hr.employee"].with_context(active_test=False)
        all_employees = employee_model.search([('company_id', '=', company.id)])
        employees = all_employees.filtered("active")
        scope.load(employees)

        def employee_department(employee):
            """Return the department linked to an already accessible employee.

            Some existing employee records have a department whose company does
            not match the employee company. Department record rules hide that
            relation after a company switch, even though the employee itself is
            correctly visible. Elevated access is limited to resolving this
            employee's linked department for the dashboard.
            """
            return employee.sudo().department_id

        timezone = pytz.timezone(self.env.context.get("tz") or self.env.user.tz or "UTC")
        local_start = timezone.localize(datetime.combine(day, time.min))
        local_end = timezone.localize(datetime.combine(day + timedelta(days=1), time.min))
        utc_start = local_start.astimezone(pytz.UTC).replace(tzinfo=None)
        utc_end = local_end.astimezone(pytz.UTC).replace(tzinfo=None)
        attendances = self.env["hr.attendance"].search([
            ("employee_id", "in", employees.ids),
            ("check_in", ">=", fields.Datetime.to_string(utc_start)),
            ("check_in", "<", fields.Datetime.to_string(utc_end)),
        ])
        # Date-wide reads pick up policy-only edits. A card refresh recalculates
        # the saved employee and uses the saved detection for the rest.
        detected_attendances = (
            attendances.filtered(lambda punch: punch.employee_id.id == detection_employee_id)
            if detection_employee_id else attendances
        )
        # Odoo accepts context on both old and new workers. Keep the keyword
        # argument for browsers that still have the previous asset bundle.
        reuse_detection = self.env.context.get('bambus_reuse_attendance_detection', reuse_detection)
        # The browser can reuse detection from the loaded date for scrolling
        # and when it opens the combined approval filter on that date.
        use_saved_detection = paged and not (detection_employee_id or after_review) and (
            (reuse_detection is True and offset > 0)
            or (reuse_detection == 'approval_filter' and offset == 0 and status_filter == 'approvals')
        )
        if (detected_attendances and not use_saved_detection
                and self.env.context.get('_dashboard_punches_recomputed') is not _DASHBOARD_PUNCHES_RECOMPUTED):
            self.env["hr.attendance.overtime"].sudo().bambus_recompute_range(
                detected_attendances.employee_id.ids, day, day
            )

        day_leave_requests = self.env["hr.leave"].search([
            ("employee_id", "in", employees.ids),
            ("state", "in", ["confirm", "validate1", "validate"]),
            ("request_date_from", "<=", day),
            ("request_date_to", ">=", day),
        ], order="id desc")
        leaves = day_leave_requests.filtered(lambda leave: leave.state == "validate")
        leave_by_employee = {}
        for leave in day_leave_requests:
            leave_by_employee.setdefault(leave.employee_id.id, leave)
        upcoming_leave_count = len(self.env["hr.leave"]._read_group([
            ("employee_id", "in", employees.ids),
            ("state", "=", "validate"),
            ("request_date_from", ">", day),
        ], ["employee_id"]))
        attendance_employee_ids = set(attendances.employee_id.ids)
        halfday_employee_ids = {
            leave.employee_id.id for leave in leaves
            if "request_unit_half" in leave._fields and leave.request_unit_half
        }
        leave_employee_ids = set(leaves.employee_id.ids) - halfday_employee_ids
        present_employee_ids = attendance_employee_ids - leave_employee_ids
        unmarked_employee_ids = (
            set(employees.ids) - attendance_employee_ids
            - leave_employee_ids - halfday_employee_ids
        )
        absent_employee_ids = set()
        day_reviews = self.env['bambus.attendance.day.review'].search([
            ('date', '=', day), ('company_id', '=', company.id),
            ('employee_id', 'in', employees.ids),
        ])
        review_by_employee = {line.employee_id.id: line for line in day_reviews}
        # Only an explicit manager status takes precedence. Merely opening an
        # OT/Fine dialog creates a review and must not turn an employee
        # with no punches into Absent/Present.
        for line in day_reviews:
            if not line.attendance_status_manual:
                continue
            employee_id = line.employee_id.id
            present_employee_ids.discard(employee_id)
            unmarked_employee_ids.discard(employee_id)
            halfday_employee_ids.discard(employee_id)
            leave_employee_ids.discard(employee_id)
            absent_employee_ids.discard(employee_id)
            if line.status == "present":
                present_employee_ids.add(employee_id)
            elif line.status == "halfday":
                halfday_employee_ids.add(employee_id)
            elif line.status == "leave":
                leave_employee_ids.add(employee_id)
            else:
                absent_employee_ids.add(employee_id)
        fine_hours = sum(attendances.mapped("bambus_fine_hours")) if "bambus_fine_hours" in attendances._fields else 0.0
        fine_amount = sum(attendances.mapped("bambus_fine_amount")) if "bambus_fine_amount" in attendances._fields else 0.0
        overtime_employee_ids = set(
            attendances.filtered(lambda attendance: attendance.overtime_hours > 0).employee_id.ids
        )
        fine_employee_ids = set()
        if "bambus_fine_hours" in attendances._fields:
            fine_employee_ids = set(
                attendances.filtered(
                    lambda attendance: attendance.bambus_fine_hours > 0
                ).employee_id.ids
            )
        for line in day_reviews:
            has_attendance_basis = (
                line.employee_id.id in attendance_employee_ids
                or (line.attendance_status_manual and line.status != 'absent'))
            for kind, selected in [('overtime', overtime_employee_ids), ('fine', fine_employee_ids)]:
                if line[kind + '_state'] in ('approved', 'rejected'):
                    selected.discard(line.employee_id.id)
                    if has_attendance_basis and line[kind + '_state'] == 'approved' and line[kind + '_hours'] > 0:
                        selected.add(line.employee_id.id)
        contracts = self.env["hr.contract"].search([
            ("employee_id", "in", employees.ids),
            ("state", "!=", "cancel"),
            ("date_start", "<=", day),
            "|",
            ("date_end", "=", False),
            ("date_end", ">=", day),
        ], order="date_start desc, id desc")
        contract_by_employee = {}
        for contract in contracts:
            contract_by_employee.setdefault(contract.employee_id.id, contract)
        # Derived display statuses only: never create a punch or a leave request.
        paid_status_by_employee = {}
        paid_info_by_employee = {}
        holidays_by_schedule = {}
        for employee in employees:
            info = self._paid_day_info(employee, day, contract_by_employee.get(employee.id), holidays_by_schedule)
            paid_info_by_employee[employee.id] = info
            if employee.id not in unmarked_employee_ids or not info["kind"]:
                continue
            if info["withheld"]:
                paid_status_by_employee[employee.id] = "unpaid_" + info["kind"]
            elif info["eligible"]:
                paid_status_by_employee[employee.id] = "paid_" + info["kind"]
        unmarked_employee_ids.difference_update(paid_status_by_employee)
        departments = []
        department_groups = {}
        for employee in employees:
            department = employee_department(employee)
            key = department.id or 0
            group = department_groups.setdefault(key, {
                "id": key,
                "name": department.display_name or _("No Department"),
                "employee_ids": set(),
            })
            group["employee_ids"].add(employee.id)
        for group in department_groups.values():
            group_employee_ids = group.pop("employee_ids")
            departments.append({
                **group,
                "present": len(group_employee_ids & present_employee_ids),
                "absent": len(group_employee_ids & absent_employee_ids),
                "not_marked": len(group_employee_ids & unmarked_employee_ids),
                "halfday": len(group_employee_ids & halfday_employee_ids),
                "overtime": len(group_employee_ids & overtime_employee_ids),
                "fine": len(group_employee_ids & fine_employee_ids),
                "leave": len(group_employee_ids & leave_employee_ids),
            })
        departments.sort(key=lambda department: department["name"].lower())

        shift_groups = {}
        for employee in employees:
            contract = contract_by_employee.get(employee.id)
            calendar = contract.resource_calendar_id if contract else False
            key = calendar.id if calendar else 0
            group = shift_groups.setdefault(key, {
                "id": key,
                "name": calendar.display_name if calendar else _("No Work Schedule"),
                "employee_ids": set(),
            })
            group["employee_ids"].add(employee.id)
        shifts = []
        for group in shift_groups.values():
            group_employee_ids = group.pop("employee_ids")
            shifts.append({
                **group,
                "present": len(group_employee_ids & present_employee_ids),
                "absent": len(group_employee_ids & absent_employee_ids),
                "not_marked": len(group_employee_ids & unmarked_employee_ids),
                "halfday": len(group_employee_ids & halfday_employee_ids),
                "overtime": len(group_employee_ids & overtime_employee_ids),
                "fine": len(group_employee_ids & fine_employee_ids),
                "leave": len(group_employee_ids & leave_employee_ids),
            })
        shifts.sort(key=lambda shift: shift["name"].lower())

        attendances_by_employee = {}
        for attendance in attendances:
            attendances_by_employee.setdefault(attendance.employee_id.id, []).append(attendance)

        adjustments_by_employee = {
            employee.id: self._employee_day_adjustments(employee, day,
                attendances_by_employee.get(employee.id, []), review_by_employee.get(employee.id))
            for employee in employees
        }

        overtime_review_count = sum(row['overtime_review_pending'] for row in adjustments_by_employee.values())
        fine_review_count = sum(row['fine_review_pending'] for row in adjustments_by_employee.values())
        approval_review_count = sum(
            row['overtime_review_pending'] or row['fine_review_pending']
            for row in adjustments_by_employee.values()
        )
        reload_review_filter = False
        if after_review and status_filter in ('overtime', 'fine', 'overtime_review', 'fine_review', 'approvals'):
            pending = (approval_review_count if status_filter == 'approvals' else
                       overtime_review_count if status_filter.startswith('overtime') else fine_review_count)
            if not pending and refresh_employee_id:
                # Confirm that the queue is really empty with a fresh date-wide
                # detection pass before we navigate away from this filter.
                reload_review_filter = True
            elif not pending:
                status_filter = ('all' if status_filter == 'approvals' else
                                 'overtime_review' if overtime_review_count else
                                 'fine_review' if fine_review_count else 'all')

        def employee_matches(employee):
            if employee_filter_id and employee.id != employee_filter_id:
                return False
            if status_filter == 'all' and not query:
                return True
            employee_id = employee.id
            status = ('leave' if employee_id in leave_employee_ids else
                      'halfday' if employee_id in halfday_employee_ids else
                      'present' if employee_id in attendance_employee_ids else 'not_marked')
            if status == 'not_marked':
                status = paid_status_by_employee.get(employee_id, status)
            review = review_by_employee.get(employee_id)
            if review and review.attendance_status_manual:
                status = review.status
            adjustment = adjustments_by_employee[employee_id]
            matches_status = (status_filter == 'all' or status_filter == status or
                (status_filter == 'approvals' and (adjustment['fine_review_pending'] or adjustment['overtime_review_pending'])) or
                (status_filter in ('fine', 'overtime') and (adjustment[status_filter + '_hours'] > 0 or adjustment[status_filter + '_review_pending'])) or
                (status_filter in ('fine_review', 'overtime_review') and adjustment[status_filter + '_pending']))
            if not query:
                return matches_status
            contract = contract_by_employee.get(employee_id)
            texts = (employee.display_name, employee_department(employee).display_name or _('No Department'),
                     contract.resource_calendar_id.display_name if contract and contract.resource_calendar_id else _('No Work Schedule'),
                     contract.contract_type_id.display_name if contract and contract.contract_type_id else _('No Contract Type'))
            return matches_status and (not query or any(query in (value or '').lower() for value in texts))

        matching_employees = employees.sorted(key=lambda employee: ((employee.name or '').lower(), employee.id)).filtered(employee_matches)
        visible_employees = matching_employees[offset:offset + limit] if paged else matching_employees
        if refresh_employee_id:
            visible_employees = matching_employees.filtered(lambda employee: employee.id == refresh_employee_id)

        audits_by_employee = {}
        audits = self.env["bambus.hr.attendance.time.audit"].search([
            ("employee_id", "in", visible_employees.ids), ("date", "=", day),
        ], order="create_date, id") if include_logs else self.env['bambus.hr.attendance.time.audit']
        for audit in audits:
            if audit._belongs_to_dashboard_attendance_day(day):
                audits_by_employee.setdefault(audit.employee_id.id, []).append(audit)
        paid_decisions = {}
        if include_logs and visible_employees:
            visible_ids = set(visible_employees.ids)
            visible_punches = attendances.filtered(lambda punch: punch.employee_id.id in visible_ids)
            # Load attachment sizes once per field for the displayed batch.
            # The log still uses the existing photo URL without reading its bytes.
            visible_punches.with_context(bin_size=True).fetch([
                field_name for field_name in ("recognized_face_checkin", "recognized_face_checkout")
                if field_name in visible_punches._fields
            ])
            paid_decisions = self.env["bambus.attendance.paid.day.decision"].search([
                ("employee_id", "in", visible_employees.ids), ("date", "=", day),
            ], order="id").grouped(lambda decision: decision.employee_id.id)

        def format_time(value):
            if not value:
                return ""
            local_value = fields.Datetime.context_timestamp(self, value)
            return local_value.strftime("%I:%M %p").lstrip("0")

        def optional_value(attendance, field_name, default=""):
            """Read fields supplied by optional attendance integrations safely."""
            if field_name not in attendance._fields:
                return default
            return getattr(attendance, field_name, default) or default

        def attendance_mode(attendance, field_name):
            field = attendance._fields.get(field_name)
            if not field:
                return _("Attendance")
            value = getattr(attendance, field_name, False)
            return field.convert_to_export(value, attendance) or _("Attendance")

        def attendance_image_url(attendance, field_name):
            # Only need existence to build a URL; reading full images loads
            # every face photo from the filestore on each date switch.
            if not optional_value(attendance.with_context(bin_size=True), field_name):
                return ""
            return f"/web/image/hr.attendance/{attendance.id}/{field_name}"

        now = fields.Datetime.now()
        # Give an unflagged overnight punch a full day to close.
        unclosed_cutoff = now - timedelta(days=1)
        daily_attendance = []
        for employee in visible_employees:
            employee_attendances = attendances_by_employee.get(employee.id, [])
            override = review_by_employee.get(employee.id)
            day_leave = (
                override.leave_id
                if override and override.leave_id
                else leave_by_employee.get(employee.id, self.env["hr.leave"])
            )
            check_ins = [attendance.check_in for attendance in employee_attendances if attendance.check_in]
            check_outs = [attendance.check_out for attendance in employee_attendances if attendance.check_out]
            if employee.id in leave_employee_ids:
                status = "leave"
                status_label = _("Leave")
            elif employee.id in halfday_employee_ids:
                status = "halfday"
                status_label = _("Half Day")
            elif employee.id in attendance_employee_ids:
                status = "present"
                status_label = _("Present")
            else:
                status = "not_marked"
                status_label = _("Not Marked")
            if status == "not_marked" and employee.id in paid_status_by_employee:
                status = paid_status_by_employee[employee.id]
                status_label = {
                    "paid_public_holiday": _("Paid Public Holiday"),
                    "paid_weekly_off": _("Paid Weekly Off"),
                    "unpaid_public_holiday": _("Unpaid Public Holiday"),
                    "unpaid_weekly_off": _("Unpaid Weekly Off"),
                }[status]
            if override and override.attendance_status_manual:
                status = override.status
                status_label = dict(override._fields["status"].selection).get(status, status)
            contract = contract_by_employee.get(employee.id)
            calendar = contract.resource_calendar_id if contract else False
            contract_type = contract.contract_type_id if contract else False
            wage_type = contract.wage_type if contract and "wage_type" in contract._fields else ""
            automation = employee._get_attendance_automation_template(day)
            adjustments = adjustments_by_employee[employee.id]
            employee_fine_hours = adjustments['fine_hours']
            employee_overtime_hours = adjustments['overtime_hours']
            display_check_in = min(check_ins) if check_ins else False
            display_check_out = max(check_outs) if check_outs else False
            display_worked_hours = sum(a.worked_hours for a in employee_attendances)
            attendance_logs = []
            if include_logs:
                for attendance in sorted(employee_attendances, key=lambda item: item.check_in):
                    local_in = fields.Datetime.context_timestamp(self, attendance.check_in)
                    attendance_logs.append({
                        "id": f"{attendance.id}-in",
                        "type": "check_in",
                        "label": _("Punched In"),
                        "time": local_in.strftime("%I:%M %p").lstrip("0"),
                        "mode": attendance_mode(attendance, "in_mode"),
                        "address": optional_value(attendance, "checkin_reverse_address"),
                        "image_url": attendance_image_url(attendance, "recognized_face_checkin"),
                        "actor": employee.name,
                    })
                    if attendance.check_out:
                        local_out = fields.Datetime.context_timestamp(self, attendance.check_out)
                        attendance_logs.append({
                            "id": f"{attendance.id}-out",
                            "type": "check_out",
                            "label": _("Punched Out"),
                            "time": local_out.strftime("%I:%M %p").lstrip("0"),
                            "mode": attendance_mode(attendance, "out_mode"),
                            "address": optional_value(attendance, "checkout_reverse_address"),
                            "image_url": attendance_image_url(attendance, "recognized_face_checkout"),
                            "actor": employee.name,
                        })
                hr_updates = audits_by_employee.get(employee.id, [])
                logged_adjustment_types = {update.adjustment_type for update in hr_updates}
                for update in hr_updates:
                    if update._is_routine_dashboard_event(employee_attendances):
                        continue
                    adjusted_times = []
                    if update.adjustment_type == "attendance":
                        if update.previous_check_in or update.check_in:
                            adjusted_times.append(_(
                                "In %s → %s",
                                format_time(update.previous_check_in) or _("Not set"),
                                format_time(update.check_in) or _("Not set"),
                            ))
                        if update.previous_check_out or update.check_out:
                            adjusted_times.append(_(
                                "Out %s → %s",
                                format_time(update.previous_check_out) or _("Not set"),
                                format_time(update.check_out) or _("Not set"),
                            ))
                        label = _("Attendance time adjusted")
                    else:
                        hours = max(update.adjusted_hours or 0.0, 0.0)
                        total_minutes = round(hours * 60)
                        previous_minutes = round(max(update.previous_hours or 0.0, 0.0) * 60)
                        adjusted_times.append(_(
                            "%02d:%02d → %02d:%02d hrs",
                            previous_minutes // 60, previous_minutes % 60,
                            total_minutes // 60, total_minutes % 60,
                        ))
                        label = dict(
                            update._fields["adjustment_type"]._description_selection(self.env)
                        ).get(update.adjustment_type)
                    if update.change_details:
                        adjusted_times.append(update.change_details)
                    attendance_logs.append({
                        "id": f"hr-{update.id}",
                        "type": "hr_update",
                        "label": label,
                        "time": fields.Datetime.context_timestamp(
                            self, update.create_date
                        ).strftime("%I:%M %p").lstrip("0"),
                        "mode": _("HR Update"),
                        "details": " · ".join(adjusted_times),
                        "address": "",
                        "image_url": False,
                        "actor": update.updated_by_id.name,
                    })
                # Lines approved before the audit model was introduced still have
                # updater metadata. Surface their latest adjustment once so an
                # existing HR update does not disappear from the Logs popup.
                legacy_updates = (
                    ("overtime", _("Overtime adjusted"), "overtime_detected_hours", "overtime_hours",
                     "overtime_updated_by_id", "overtime_updated_on"),
                    ("fine", _("Late / Fine adjusted"), "fine_detected_hours", "fine_hours",
                     "fine_updated_by_id", "fine_updated_on"),
                    ("hourly_pay", _("Hourly pay adjusted"), "hourly_pay_detected_hours", "hourly_pay_hours",
                     "hourly_pay_updated_by_id", "hourly_pay_updated_on"),
                )
                for kind, label, detected_field, hours_field, user_field, date_field in legacy_updates:
                    updated_on = override and override[date_field]
                    if not updated_on or kind in logged_adjustment_types:
                        continue
                    total_minutes = round(max(override[hours_field] or 0.0, 0.0) * 60)
                    detected_minutes = round(max(override[detected_field] or 0.0, 0.0) * 60)
                    attendance_logs.append({
                        "id": f"hr-line-{override.id}-{kind}",
                        "type": "hr_update",
                        "label": label,
                        "time": fields.Datetime.context_timestamp(
                            self, updated_on
                        ).strftime("%I:%M %p").lstrip("0"),
                        "mode": _("HR Update"),
                        "details": _(
                            "%02d:%02d → %02d:%02d hrs",
                            detected_minutes // 60, detected_minutes % 60,
                            total_minutes // 60, total_minutes % 60,
                        ),
                        "address": "",
                        "image_url": False,
                        "actor": override[user_field].name,
                    })
            overtime_enabled = adjustments['overtime_enabled']
            fine_enabled = adjustments['fine_enabled']
            wage_label, wage_amount = self.env['bambus.hr.attendance.review.wizard']._contract_wage(contract)
            for decision in paid_decisions.get(employee.id, ()):
                if decision.kind == "regular":
                    label = (_("Normal Day Pay Withheld") if decision.action == "withhold"
                             else _("Normal Day Pay Restored"))
                else:
                    label = (_("Paid-off Credit Withheld") if decision.action == "withhold"
                             else _("Paid-off Credit Restored"))
                attendance_logs.append({
                    "id": f"paid-day-{decision.id}", "type": "hr_update",
                    "label": label,
                    "time": fields.Datetime.context_timestamp(self, decision.create_date).strftime("%I:%M %p").lstrip("0"),
                    "actor": decision.actor_id.name, "mode": _("HR Decision"),
                    "details": decision.reason, "address": "", "image_url": False,
                })
            paid_info = paid_info_by_employee[employee.id]
            normal_pay = employee._get_paid_day_decision(day, "regular")
            if normal_pay.action == "withhold" or self._can_withhold_normal_day_pay(
                employee, day, contract, override, employee_attendances, paid_info["kind"],
            ):
                paid_info = {"kind": "regular", "eligible": True,
                             "withheld": normal_pay.action == "withhold", "reason": normal_pay.reason or ""}
            daily_attendance.append({
                "id": employee.id,
                "name": employee.display_name,
                "employee_code": employee.barcode or "",
                "department": employee_department(employee).display_name or _("No Department"),
                "shift": calendar.display_name if calendar else _("No Work Schedule"),
                "contract_type_id": contract_type.id if contract_type else 0,
                "contract_type": contract_type.display_name if contract_type else _("No Contract Type"),
                "contract_wage_label": wage_label,
                "contract_wage_amount": wage_amount,
                "currency_symbol": employee.company_id.currency_id.symbol or "",
                "wage_type": wage_type,
                "is_hourly": wage_type == "hourly",
                "fine_enabled": fine_enabled,
                "overtime_enabled": overtime_enabled,
                "overtime_review_pending": adjustments['overtime_review_pending'],
                "fine_review_pending": adjustments['fine_review_pending'],
                "overtime_review_state": adjustments['overtime_review_state'],
                "fine_review_state": adjustments['fine_review_state'],
                "hourly_pay_enabled": bool(
                    wage_type == "hourly"
                    and automation.hourly_pay_enabled
                ),
                "hourly_pay_hours": round(
                    override.hourly_pay_hours
                    if override and override.hourly_pay_state == "approved"
                    else display_worked_hours,
                    2,
                ),
                "status": status,
                "status_label": status_label,
                "paid_day_kind": paid_info["kind"],
                "paid_day_eligible": paid_info["eligible"],
                "paid_day_withheld": paid_info["withheld"],
                "paid_day_reason": paid_info["reason"],
                "check_in": format_time(display_check_in),
                "check_out": format_time(display_check_out),
                "check_in_value": fields.Datetime.context_timestamp(self, display_check_in).strftime("%H:%M") if display_check_in else "",
                "check_out_value": fields.Datetime.context_timestamp(self, display_check_out).strftime("%H:%M") if display_check_out else "",
                "overtime_hours": round(employee_overtime_hours, 2),
                "fine_hours": round(employee_fine_hours, 2),
                "worked_hours": round(display_worked_hours, 2),
                "has_attendance": bool(employee_attendances),
                "missing_checkout": any(
                    optional_value(attendance, "missing_checkout", False)
                    or (not attendance.check_out and utc_end <= now
                        and attendance.check_in <= unclosed_cutoff)
                    for attendance in employee_attendances
                ),
                "line_id": override.id if override else False,
                "leave_id": day_leave.id or False,
                "leave_is_half_day": bool(day_leave and getattr(day_leave, "request_unit_half", False)),
                "logs": attendance_logs,
            })
        return {
            "date": fields.Date.to_string(day),
            "company": company.display_name,
            "departments": departments,
            "shifts": shifts,
            "daily_attendance": daily_attendance,
            **({'card_refresh': {'total': len(matching_employees),
                                'reload_review_filter': reload_review_filter}} if refresh_employee_id else {}),
            **({'status_filter': status_filter} if after_review else {}),
            **({'paging': {'offset': offset, 'limit': limit, 'total': len(matching_employees),
                          'next_offset': offset + len(visible_employees),
                          'has_more': offset + len(visible_employees) < len(matching_employees)}} if paged else {}),
            "metrics": {
                "total": len(employees),
                "present": len(present_employee_ids),
                "absent": len(absent_employee_ids),
                "halfday": len(halfday_employee_ids),
                "leave": len(leave_employee_ids),
                "punched_in": len(attendance_employee_ids),
                "punched_out": len(set(attendances.filtered("check_out").employee_id.ids)),
                "not_marked": len(unmarked_employee_ids),
                "upcoming_leaves": upcoming_leave_count,
                "overtime": round(sum(round(value['overtime_hours'], 2) for value in adjustments_by_employee.values()), 2),
                "fine": round(sum(round(value['fine_hours'], 2) for value in adjustments_by_employee.values()), 2),
                "overtime_review_count": overtime_review_count,
                "fine_review_count": fine_review_count,
                "approval_review_count": approval_review_count,
                "fine_amount": round(fine_amount, 2),
                "on_duty": 0,
                "upcoming_on_duty": 0,
                "deactivated": len(all_employees - employees),
                "daily_work_entries": len(attendances),
            },
        }

    @api.model
    def _day_review(self, employee, day, create=False):
        employee.check_access('read')
        if employee.company_id != self.env.company:
            raise UserError(_('Select the employee company before updating attendance.'))
        model = self.env['bambus.attendance.day.review']
        review = model.search([('employee_id', '=', employee.id),
            ('company_id', '=', employee.company_id.id), ('date', '=', day)], limit=1)
        if create and not review:
            review = model.create({'employee_id': employee.id,
                'company_id': employee.company_id.id, 'date': day})
        return review

    @api.model
    def update_dashboard_attendance(self, employee_id, selected_date, values):
        """Persist time edits as real punches and status decisions independently."""
        if not self.env.user.has_group('hr.group_hr_user'):
            raise UserError(_('Only HR officers can update employee attendance.'))
        employee = self.env['hr.employee'].browse(employee_id).exists()
        day = fields.Date.to_date(selected_date)
        if not employee or not day:
            raise UserError(_('Select an employee and attendance date.'))
        line = self._day_review(employee, day, create=True)
        line._check_review_access()
        status = values.get('status', 'not_marked')
        if status not in {'present', 'absent', 'halfday', 'leave', 'not_marked'}:
            raise UserError(_('Select a valid attendance status.'))
        status_manual = bool(values.get('status_manual', 'status' in values))
        if 'status' in values or 'status_manual' in values:
            line.write({'status': status if status != 'not_marked' else 'absent',
                'attendance_status_manual': status_manual})
        previous_check_in, previous_check_out = line.check_in, line.check_out
        if 'check_in' in values or 'check_out' in values:
            tz = pytz.timezone(self.env.context.get('tz') or self.env.user.tz or 'UTC')
            def parse(value):
                if not value:
                    return False
                try:
                    local = tz.localize(datetime.combine(day, datetime.strptime(value, '%H:%M').time()))
                except (ValueError, TypeError):
                    raise UserError(_('Enter time in HH:MM format.'))
                return local.astimezone(pytz.UTC).replace(tzinfo=None)
            check_in = parse(values['check_in']) if 'check_in' in values else previous_check_in
            check_out = parse(values['check_out']) if 'check_out' in values else previous_check_out
            if check_out and not check_in:
                raise UserError(_('Enter a check-in before setting checkout.'))
            if check_in and check_out and check_out < check_in:
                check_out += timedelta(days=1)
            punches = line._review_attendances()
            if punches:
                first = punches[0]
                last = max(punches, key=lambda att: att.check_out or att.check_in)
                if not check_in:
                    raise UserError(_('Use the pencil attendance list to remove punch records.'))
                if first == last:
                    first.write({'check_in': check_in, 'check_out': check_out})
                else:
                    # Keep lunch/session gaps and all intermediate punches intact.
                    if 'check_in' in values:
                        first.write({'check_in': check_in})
                    if 'check_out' in values:
                        last.write({'check_out': check_out})
            elif check_in:
                self.env['hr.attendance'].create({'employee_id': employee.id,
                    'check_in': check_in, 'check_out': check_out})
        # Money and final adjustment hours are saved only by their review
        # wizards, never incidentally by a status/time change.
        line._compute_day_data()
        return {'line_id': line.id, 'status': line.status if line.attendance_status_manual else 'not_marked',
            'worked_hours': line.worked_hours}

    @api.model
    def open_dashboard_adjustment(self, employee_id, selected_date, adjustment):
        """Open an overtime, fine, or hourly-pay review from the dashboard."""
        if not self.env.user.has_group("hr.group_hr_user"):
            raise UserError(_("Only HR officers can update employee attendance."))
        if adjustment not in {"overtime", "fine", "hourly_pay"}:
            raise UserError(_("Select overtime, late/fine, or hourly pay."))

        day = fields.Date.to_date(selected_date)
        employee = self.env["hr.employee"].browse(employee_id).exists()
        if not employee or employee.company_id != self.env.company:
            raise UserError(_("The employee is not available for the selected company."))
        contract = self.env["hr.contract"].search([
            ("employee_id", "=", employee.id),
            ("state", "!=", "cancel"),
            ("date_start", "<=", day),
            "|", ("date_end", "=", False), ("date_end", ">=", day),
        ], order="date_start desc, id desc", limit=1)
        template = employee._get_attendance_automation_template(day)

        line = self._day_review(employee, day, create=True)
        self.env['hr.attendance.overtime'].sudo().bambus_recompute_range(employee.ids, day, day)
        line._compute_day_data()

        if adjustment == "overtime":
            return line.action_edit_overtime()
        if adjustment == "fine":
            return line.action_edit_fine()
        if not contract or contract.wage_type != "hourly":
            raise UserError(_("Hourly pay review is only available for hourly contracts."))
        if not template.hourly_pay_enabled:
            raise UserError(_("Enable Hourly Pay Review on the employee's automation template."))
        return line.action_edit_hourly_pay()

    @api.model
    def get_dashboard_adjustment(self, employee_id, selected_date, adjustment):
        """Return the small dashboard-facing adjustment editor payload."""
        action = self.open_dashboard_adjustment(
            employee_id, selected_date, adjustment
        )
        wizard_model = action.get("res_model")
        wizard = self.env[wizard_model].with_context(
            **action.get("context", {})
        ).create({})
        if not wizard:
            raise UserError(_("The attendance adjustment could not be prepared."))

        prefix = {"overtime": "overtime", "fine": "fine", "hourly_pay": "hourly_pay"}[adjustment]
        hours_field = f"{prefix}_hours"
        detected_field = f"detected_{prefix}_hours"
        amount_field = f"{prefix}_amount"
        note_field = "reason" if adjustment == "fine" else "note"
        currency = wizard.currency_id
        rate_helper = self.env["bambus.hr.overtime.wizard"]
        daily_rate, hourly_rate = rate_helper._contract_rates(wizard.line_id)
        wage_label, wage_amount = self.env['bambus.hr.attendance.review.wizard']._contract_wage(wizard.line_id.contract_id)
        return {
            "wizard_id": wizard.id,
            "adjustment": adjustment,
            "employee": wizard.employee_id.name,
            "contract_wage_label": wage_label,
            "contract_wage_amount": wage_amount,
            "date": fields.Date.to_string(wizard.date),
            "detected_hours": wizard[detected_field],
            "hours": wizard[hours_field],
            "calculation_type": wizard.calculation_type,
            "calculation_options": wizard._fields["calculation_type"]._description_selection(
                self.env
            ),
            "rate": wizard.rate,
            "resolved_rate": wizard.resolved_rate if adjustment == "overtime" else 0.0,
            "salary_per_minute": (
                wizard.salary_per_minute if adjustment == "fine" else 0.0
            ),
            "daily_rate": daily_rate,
            "hourly_rate": hourly_rate,
            "amount": wizard[amount_field],
            "note": wizard[note_field] or "",
            "currency": {
                "symbol": currency.symbol or "",
                "position": currency.position or "before",
                "decimal_places": currency.decimal_places,
            },
        }

    @api.model
    def save_dashboard_adjustment(self, wizard_id, adjustment, values):
        """Validate and save a dashboard adjustment through its existing wizard."""
        if not self.env.user.has_group("hr.group_hr_user"):
            raise UserError(_("Only HR officers can update employee attendance."))
        if adjustment not in {"overtime", "fine", "hourly_pay"}:
            raise UserError(_("Select overtime, late/fine, or hourly pay."))

        model_name = {
            "overtime": "bambus.hr.overtime.wizard",
            "fine": "bambus.hr.fine.wizard",
            "hourly_pay": "bambus.hr.hourly.pay.wizard",
        }[adjustment]
        wizard = self.env[model_name].browse(wizard_id).exists()
        if not wizard or wizard.create_uid != self.env.user:
            raise UserError(_("This attendance adjustment has expired. Open it again."))

        hours_field = {
            "overtime": "overtime_hours", "fine": "fine_hours",
            "hourly_pay": "hourly_pay_hours",
        }[adjustment]
        note_field = "reason" if adjustment == "fine" else "note"
        allowed_types = dict(
            wizard._fields["calculation_type"]._description_selection(self.env)
        )
        calculation_type = values.get("calculation_type")
        if calculation_type not in allowed_types:
            raise UserError(_("Select a valid calculation type."))
        try:
            hours = float(values.get("hours", 0.0))
            rate = float(values.get("rate", 0.0))
        except (TypeError, ValueError):
            raise UserError(_("Enter valid hours and rate values."))

        wizard.write({
            hours_field: hours,
            "calculation_type": calculation_type,
            "rate": rate,
            note_field: values.get("note") or False,
        })
        wizard.action_save()
        return {
            "hours": wizard[hours_field],
            "amount": (
                wizard.overtime_amount
                if adjustment == "overtime"
                else wizard.fine_amount if adjustment == "fine"
                else wizard.hourly_pay_amount
            ),
        }

    @api.model
    def create_half_day_leave(self, employee_id, selected_date):
        """Compatibility endpoint: open confirmation, never silently create AM leave."""
        return self.prepare_half_day_leave(employee_id, selected_date)

    @api.model
    def revoke_dashboard_status(self, employee_id, selected_date, status):
        """Remove an HR override and cancel its one-day leave, when applicable."""
        if not self.env.user.has_group("hr.group_hr_user"):
            raise UserError(_("Only HR officers can revoke employee attendance statuses."))
        if status not in {"absent", "halfday", "leave"}:
            raise UserError(_("Only absent and leave statuses can be revoked."))

        day = fields.Date.to_date(selected_date)
        employee = self.env["hr.employee"].browse(employee_id).exists()
        if not employee:
            raise UserError(_("The employee is not available."))
        leave = self.env["hr.leave"].sudo().search([
            ("employee_id", "=", employee.id),
            ("state", "not in", ["refuse", "cancel"]),
            ("request_date_from", "<=", day),
            ("request_date_to", ">=", day),
        ], order="id desc", limit=1)
        if status in {"halfday", "leave"} and leave:
            is_half_day = bool(getattr(leave, "request_unit_half", False))
            if (status == "halfday") != is_half_day:
                raise UserError(_("The selected status does not match the existing time off request."))
            if leave.request_date_from != day or leave.request_date_to != day:
                raise UserError(_("Open Time Off to modify a request that covers multiple days."))
            if leave.state not in {"draft", "refuse", "cancel"}:
                leave.action_refuse()
            if leave.state != "cancel":
                # Odoo 18 has no draft state for hr.leave and refuses to unlink
                # refused requests. Keep the audit record and mark it Cancelled;
                # the refusal above already removes its calendar allocation.
                leave.with_context(mail_notrack=True).write({"state": "cancel"})

        line = self._day_review(employee, day)
        if line:
            line.write({'attendance_status_manual': False})
        return True
