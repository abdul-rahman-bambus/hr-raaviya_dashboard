# -*- coding: utf-8 -*-
from odoo import models, fields
from datetime import datetime, timedelta, time
import math
import pytz
from collections import defaultdict


class AttendanceXlsxReport(models.AbstractModel):
    _name = "report.attendance_custom_report.attendance_xlsx"
    _description = "Attendance XLSX Report"
    _inherit = "report.report_xlsx.abstract"

    # ---------------- utilities ----------------
    def minutes_to_time(self, minutes):
        minutes = int(minutes or 0)
        hh, mm = divmod(minutes, 60)
        return f"{hh:02d}:{mm:02d}"

    def float_to_time(self, value):
        """Convert float hours into HH:MM."""
        if value is None:
            return "00:00"
        hours = int(math.floor(value))
        minutes = int(round((value - hours) * 60))
        if minutes >= 60:
            hours += minutes // 60
            minutes = minutes % 60
        return f"{hours:02d}:{minutes:02d}"

    def _date_list(self, start_date, end_date):
        res = []
        cur = fields.Date.from_string(start_date) if isinstance(start_date, str) else start_date
        end = fields.Date.from_string(end_date) if isinstance(end_date, str) else end_date
        while cur <= end:
            res.append(cur)
            cur = cur + timedelta(days=1)
        return res

    def _get_emp_tzname(self, emp, contract=None):
        contract = contract or emp.contract_id or emp.contract_ids[:1]
        cal = contract.resource_calendar_id or emp.resource_calendar_id
        return (cal.tz if cal and cal.tz else False) or (self.env.user.tz or "UTC")

    def _ctx_ts(self, tzname, dt_utc):
        return fields.Datetime.context_timestamp(self.with_context(tz=tzname), dt_utc)

    def _last_attendance(self, day_att):
        return day_att.sorted(key=lambda a: ((a.check_out or a.check_in), a.id))[-1] if day_att else False

    # ---------------- attendance fetch/group ----------------
    def _search_attendances(self, emp, start_date, end_date, tzname=None):
        Attendance = self.env["hr.attendance"].sudo()
        tz = pytz.timezone(tzname or self._get_emp_tzname(emp))
        start_dt = tz.localize(datetime.combine(start_date, time.min)).astimezone(pytz.UTC).replace(tzinfo=None)
        end_dt = tz.localize(datetime.combine(end_date, time.max)).astimezone(pytz.UTC).replace(tzinfo=None)
        return Attendance.search([
            ("employee_id", "=", emp.id),
            ("check_in", "<=", fields.Datetime.to_string(end_dt)),
            "|",
                ("check_out", "=", False),
                ("check_out", ">=", fields.Datetime.to_string(start_dt)),
        ], order="check_in asc")

    def _group_by_local_day(self, atts, tzname, start_date, end_date):
        Attendance = self.env["hr.attendance"].sudo()
        by_day = {}
        for a in atts:
            if not a.check_in:
                continue
            d = self._ctx_ts(tzname, a.check_in).date()
            if start_date <= d <= end_date:
                by_day.setdefault(d, Attendance.browse())
                by_day[d] |= a
        return by_day

    def _get_public_holidays_for_emp(self, emp, start_date, end_date, tzname, contract=None):
        contract = contract or emp.contract_id or emp.contract_ids[:1]
        calendar = contract.resource_calendar_id or emp.resource_calendar_id
        return emp._get_attendance_report_holidays(start_date, end_date, calendar, pytz.timezone(tzname))

    # ---------------- core daily computation (READ ONLY from attendance) ----------------
    def _compute_employee_daily(self, emp, wizard, contract=None):
        Attendance = self.env["hr.attendance"].sudo()
        start_date = wizard.date_start
        end_date = wizard.date_end

        tzname = self._get_emp_tzname(emp, contract)
        public_holidays = self._get_public_holidays_for_emp(emp, start_date, end_date, tzname, contract)

        # config: half/full day thresholds
        Param = self.env["ir.config_parameter"].sudo()
        half_day_hrs = float(Param.get_param("hr_payroll.half_day_hours", 4) or 4)
        full_day_hrs = float(Param.get_param("hr_payroll.full_day_hours", 8) or 8)

        atts = self._search_attendances(emp, start_date, end_date, tzname)
        by_day = self._group_by_local_day(atts, tzname, start_date, end_date)
        schedule_contract = contract or emp.contract_id or emp.contract_ids[:1]
        calendar = schedule_contract.resource_calendar_id or emp.resource_calendar_id
        today = fields.Date.context_today(self.with_context(tz=tzname))
        absences = emp._get_report_absence_by_day(
            max(start_date, schedule_contract.date_start or start_date),
            min(end_date, schedule_contract.date_end or end_date, today - timedelta(days=1)),
            calendar, pytz.timezone(tzname), public_holidays, by_day,
        )
        reviewed_by_day = {}
        if "bambus.attendance.day.review" in self.env:
            reviewed = self.env["bambus.attendance.day.review"].sudo().search([
                ("employee_id", "=", emp.id), ("company_id", "=", emp.company_id.id),
                ("date", ">=", start_date), ("date", "<=", end_date),
                "|", ("overtime_state", "in", ("approved", "rejected")),
                ("fine_state", "in", ("approved", "rejected")),
            ])
            reviewed_by_day = {line.date: line for line in reviewed}

        withholding = (
            emp._get_withheld_paid_day_decisions(start_date, end_date, ['regular', 'weekly_off', 'public_holiday'])
            if hasattr(emp, '_get_withheld_paid_day_decisions') else {}
        )

        has_ot_amount = ("bambus_overtime_amount" in Attendance._fields)
        has_fine = ("bambus_fine_hours" in Attendance._fields and "bambus_fine_amount" in Attendance._fields)
        has_late = ("bambus_late_minutes" in Attendance._fields)
        has_sched = ("bambus_scheduled_hours" in Attendance._fields)
        has_short = ("bambus_shortfall_hours" in Attendance._fields)
        has_early = ("bambus_early_leave_minutes" in Attendance._fields)
        has_gap = ("bambus_gap_minutes" in Attendance._fields)

        dates = self._date_list(start_date, end_date)
        result = {}

        show_withholding_reason = self.env.user.has_group('hr.group_hr_user')

        for d in dates:
            automation = (
                emp._get_attendance_automation_template(d)
                if hasattr(emp, "_get_attendance_automation_template") else False
            )
            shifts = emp._get_attendance_work_periods(d)
            day_half_hours = automation.half_day_hours if automation else half_day_hrs
            day_full_hours = (
                (sum(end - start for start, end in shifts) or automation.full_day_hours)
                if automation and automation.full_day_basis == "schedule"
                else automation.full_day_hours if automation else full_day_hrs
            )
            day_att = by_day.get(d, Attendance.browse())

            worked = sum(day_att.mapped("worked_hours")) if day_att else 0.0

            ot = 0.0
            ot_amount = 0.0
            if emp.employee_type != "worker" and day_att:
                ot = sum(max(0.0, (a.overtime_hours or 0.0)) for a in day_att)
                if has_ot_amount:
                    ot_amount = sum((a.bambus_overtime_amount or 0.0) for a in day_att)

            # last-attendance fields
            late_mins = 0
            early_mins = 0
            gap_mins = 0

            fine_hours = 0.0
            fine_amount = 0.0
            scheduled_hours = 0.0
            shortfall_hours = 0.0

            last = self._last_attendance(day_att) if day_att else False
            if last:
                if has_late:
                    late_mins = int(last.bambus_late_minutes or 0)
                if has_early:
                    early_mins = int(last.bambus_early_leave_minutes or 0)
                if has_gap:
                    gap_mins = int(last.bambus_gap_minutes or 0)

                if has_fine:
                    fine_hours = float(last.bambus_fine_hours or 0.0)
                    fine_amount = float(last.bambus_fine_amount or 0.0)
                if has_sched:
                    scheduled_hours = float(last.bambus_scheduled_hours or 0.0)
                if has_short:
                    shortfall_hours = float(last.bambus_shortfall_hours or 0.0)

            # Match payroll: saved HR values override proposals, once per day.
            review = reviewed_by_day.get(d)
            if not day_att and review and review.attendance_status_manual and review.status == 'absent':
                review = False
            if review:
                if review.overtime_state == "approved":
                    ot, ot_amount = review.overtime_hours or 0.0, review.overtime_amount or 0.0
                elif review.overtime_state == "rejected":
                    ot, ot_amount = 0.0, 0.0
                if review.fine_state == "approved":
                    fine_hours, fine_amount = review.fine_hours or 0.0, review.fine_amount or 0.0
                elif review.fine_state == "rejected":
                    fine_hours, fine_amount = 0.0, 0.0

            if contract and contract.wage_type == 'hourly':
                ot, ot_amount = 0.0, 0.0
            elif automation and not (review and review.overtime_state == 'approved'):
                ot_amount = 0.0
            if automation and not (review and review.fine_state == 'approved'):
                fine_amount = 0.0

            # Keep punch-level detection intact while reporting final HR amounts.
            worked_excl_ot = max(0.0, worked - ot)

            is_weekend = emp._is_attendance_weekly_off(d) and d not in public_holidays
            is_holiday = d in public_holidays
            # OT on special days must not erase the worked-day classification.
            day_count_hours = worked if automation or is_weekend or is_holiday else worked_excl_ot
            actual_day_count_hours = day_count_hours
            day_count_hours = emp._get_attendance_day_pay_hours(d, day_count_hours)
            day_fraction = emp._get_attendance_day_fraction(
                d, actual_day_count_hours, day_half_hours, day_full_hours)
            base_hours = min(day_count_hours, day_full_hours) if day_fraction else 0.0

            day_contract = contract
            if not day_contract and ((d, 'regular') in withholding or is_weekend or is_holiday):
                day_contract = emp._get_attendance_contract(d)
            covered_wage_type = False
            if (day_contract and day_contract.company_id == emp.company_id
                    and (not day_contract.date_start or day_contract.date_start <= d)
                    and (not day_contract.date_end or day_contract.date_end >= d)):
                covered_wage_type = day_contract.wage_type
            regular_pay_withheld = (
                covered_wage_type in ('monthly', 'daily') and (d, 'regular') in withholding
                and not is_weekend and not is_holiday
            )
            if regular_pay_withheld:
                day_fraction = base_hours = 0.0

            paid_weekly_off = bool(is_weekend and emp._is_paid_attendance_weekly_off(d, day_contract))
            paid_public_holiday = bool(is_holiday and emp._is_paid_attendance_public_holiday(d, day_contract))
            absence_days = absences.get(d, 0.0)
            decision = False
            if is_holiday:
                if covered_wage_type in ('monthly', 'daily'):
                    decision = withholding.get((d, 'public_holiday'))
                note = "Paid public holiday" if paid_public_holiday else "Public Holiday"
                if decision:
                    note = "Withheld public holiday"
            elif is_weekend:
                if covered_wage_type == 'monthly':
                    decision = withholding.get((d, 'weekly_off'))
                note = "Paid weekly off" if paid_weekly_off else "Weekend"
                if decision:
                    note = "Withheld weekly off"
            elif regular_pay_withheld:
                note = "Normal Day Pay Withheld"
            else:
                note = "Absent" if absence_days else ""
            if decision and show_withholding_reason and decision.reason:
                note += " · " + decision.reason

            # HR-edited/post-grace fine hours and raw late/early/gap minutes
            # describe different measures. Keep both without asserting equality.

            result[d] = {
                "attendances": day_att,
                "worked": worked,
                "regularized_hours": max(0.0, day_count_hours - actual_day_count_hours),
                "worked_excl_ot": worked_excl_ot,
                "scheduled_hours": scheduled_hours,
                "shortfall_hours": shortfall_hours,  # should equal Fine if your OT/Fine code aligned it
                "ot": ot,
                "ot_amount": ot_amount,

                "late_minutes": late_mins,
                "uses_template": bool(automation),
                "early_leave_minutes": early_mins,
                "gap_minutes": gap_mins,

                "fine_hours": fine_hours,
                "fine_amount": fine_amount,

                "day_fraction": day_fraction,
                "base_hours": base_hours,
                "paid_weekly_off": paid_weekly_off,
                "paid_public_holiday": paid_public_holiday,
                "is_weekend": is_weekend,
                "is_holiday": is_holiday,
                "is_absent": bool(absence_days or regular_pay_withheld),
                "absence_days": 1.0 if decision and d < today else absence_days,
                "note": note,
                "regular_pay_withheld": regular_pay_withheld,
            }

        return result

    def _totals_for_emp(self, emp, wizard):
        daily = self._compute_employee_daily(emp, wizard)
        dates = sorted(daily.keys())

        Param = self.env["ir.config_parameter"].sudo()
        grace_minutes = int(Param.get_param("custom_hr_payroll.late_login_grace_minutes", 0) or 0)

        # calendar day counts
        regular_days = sum(1 for d in dates if (not daily[d]["is_weekend"] and not daily[d]["is_holiday"]))
        weekend_days = sum(1 for d in dates if daily[d]["is_weekend"])
        holiday_days = sum(1 for d in dates if daily[d]["is_holiday"])

        # worked day fractions
        regular_worked = sum(daily[d]["day_fraction"] for d in dates if (not daily[d]["is_weekend"] and not daily[d]["is_holiday"]))
        weekend_worked = sum(daily[d]["day_fraction"] for d in dates if daily[d]["is_weekend"])
        holiday_worked = sum(daily[d]["day_fraction"] for d in dates if daily[d]["is_holiday"])

        # totals from attendance fields
        total_worked = sum(daily[d]["worked"] for d in dates)
        total_scheduled = sum(daily[d]["scheduled_hours"] for d in dates)
        total_shortfall = sum(daily[d]["shortfall_hours"] for d in dates)

        total_ot = sum(daily[d]["ot"] for d in dates)
        total_ot_amount = sum(daily[d]["ot_amount"] for d in dates)

        total_fine_hours = sum(daily[d]["fine_hours"] for d in dates)
        total_fine_amount = sum(daily[d]["fine_amount"] for d in dates)

        total_late_mins = sum(int(daily[d]["late_minutes"] or 0) for d in dates)
        total_early_mins = sum(int(daily[d]["early_leave_minutes"] or 0) for d in dates)
        total_gap_mins = sum(int(daily[d]["gap_minutes"] or 0) for d in dates)

        template_late = sum(info["late_minutes"] for info in daily.values() if info["uses_template"])
        legacy_late = sum(info["late_minutes"] for info in daily.values() if not info["uses_template"])
        # Template detection has already subtracted its session-specific grace.
        total_late_after_grace_mins = template_late + max(0, legacy_late - grace_minutes)
        for info in daily.values():
            info["late_after_grace_minutes"] = (
                info["late_minutes"] if info["uses_template"]
                else max(0, info["late_minutes"] - grace_minutes)
            )


        return {
            "daily": daily,
            "regular_days": float(regular_days),
            "weekend_days": float(weekend_days),
            "paid_weekly_off_days": float(sum(info["paid_weekly_off"] for info in daily.values())),
            "paid_public_holiday_days": float(sum(info["paid_public_holiday"] for info in daily.values())),
            "holiday_days": float(holiday_days),
            "regular_worked_days": float(regular_worked),
            "weekend_worked_days": float(weekend_worked),
            "holiday_worked_days": float(holiday_worked),
            "absent_days": sum(info["absence_days"] for info in daily.values()),

            "total_worked_hours": float(total_worked),
            "total_scheduled_hours": float(total_scheduled),
            "total_shortfall_hours": float(total_shortfall),  # display as Shortfall vs Schedule

            "total_overtime_hours": float(total_ot),
            "total_overtime_amount": float(total_ot_amount),

            "total_fine_hours": float(total_fine_hours),
            "total_fine_amount": float(total_fine_amount),

            "total_late_minutes": int(total_late_mins),
            "total_early_leave_minutes": int(total_early_mins),
            "total_gap_minutes": int(total_gap_mins),

            "total_late_after_grace_minutes": int(total_late_after_grace_mins),
            "total_fine_after_grace_minutes": int(total_late_after_grace_mins + total_early_mins + total_gap_mins),
            "grace_minutes": int(grace_minutes),
        }

    # ---------------- top header builder ----------------
    def _write_report_header(self, workbook, sheet, wizard, employees):
        hdr_bold = workbook.add_format({'bold': True, 'font_size': 11})
        hdr_val = workbook.add_format({'font_size': 10})
        gen_dt = fields.Datetime.context_timestamp(self, fields.Datetime.now()).strftime('%Y-%m-%d %H:%M:%S')
        company = ''
        try:
            company = employees[0].company_id.name if employees and employees[0].company_id else (self.env.company.name or '')
        except Exception:
            company = self.env.company.name or ''
        report_name = wizard._get_report_name() if hasattr(wizard, '_get_report_name') else ''
        period_text = "From: %s   To: %s" % (wizard.date_start or '', wizard.date_end or '')

        # widen header (we have more columns)
        sheet.merge_range(0, 0, 0, 14, f"Company: {company}", hdr_bold)
        sheet.write(1, 0, "Report:", hdr_bold)
        sheet.write(1, 1, report_name, hdr_val)
        sheet.write(2, 0, "Period:", hdr_bold)
        sheet.write(2, 1, period_text, hdr_val)
        sheet.write(1, 13, "Generated On:", hdr_bold)
        sheet.write(1, 14, gen_dt, hdr_val)
        return 4

    # ---------------- main entry (dispatcher) ----------------
    def generate_xlsx_report(self, workbook, data, wizard):
        employees = wizard._get_employees()
        rpt = wizard.report_type or 'attendance'
        if rpt == 'attendance':
            return self._report_attendance_summary(workbook, data, wizard, employees)
        if rpt == 'overtime':
            return self._report_overtime_summary(workbook, data, wizard, employees)
        if rpt == 'late':
            return self._report_fine_breakdown_summary(workbook, data, wizard, employees)
        if rpt == 'monthly':
            return self._report_monthly_summary(workbook, data, wizard, employees)
        return self._report_attendance_summary(workbook, data, wizard, employees)

    # -------------------------------------------------------------------------
    # Attendance report
    # -------------------------------------------------------------------------
    def _report_attendance_summary(self, workbook, data, wizard, employees):
        header_format = workbook.add_format({'bold': True, 'bg_color': '#F2F2F2', 'border': 1})
        alert_fmt = workbook.add_format({'font_color': 'red'})
        weekend_fmt = workbook.add_format({'bg_color': '#FFE5CC'})
        holiday_fmt = workbook.add_format({'bg_color': '#FFF5CC'})
        absent_fmt = workbook.add_format({'bg_color': '#FFECEC'})

        sheet = workbook.add_worksheet("Attendance Summary"[:31])
        header_row = self._write_report_header(workbook, sheet, wizard, employees)

        headers = [
            "S.No", "Staff",
            "Worked Hours", "Scheduled Hours", "Shortfall vs Schedule",
            "OT Hours", "OT Amount",
            "Fine Hours",
            "Late", "Early Leave", "Gap",
            "Fine After Grace",
            "Fine Amount", "Regular Worked",
        ]
        for c, h in enumerate(headers):
            sheet.write(header_row, c, h, header_format)
        sheet.freeze_panes(header_row + 1, 0)

        row = header_row + 1
        idx = 1
        for emp in employees:
            tot = self._totals_for_emp(emp, wizard)
            fmt = alert_fmt if (tot["total_fine_amount"] > 0 or tot["total_fine_hours"] > 0 or tot["total_late_minutes"] > 0) else None

            sheet.write(row, 0, idx, fmt)
            sheet.write(row, 1, emp.name, fmt)
            sheet.write(row, 2, self.float_to_time(tot["total_worked_hours"]), fmt)
            sheet.write(row, 3, self.float_to_time(tot["total_scheduled_hours"]), fmt)
            sheet.write(row, 4, self.float_to_time(tot["total_shortfall_hours"]), fmt)

            # OT/Fine hidden for worker (as your original behavior)
            sheet.write(row, 5, self.float_to_time(tot["total_overtime_hours"]) if emp.employee_type != "worker" else "00:00", fmt)
            sheet.write(row, 6, tot["total_overtime_amount"] if emp.employee_type != "worker" else 0.0, fmt)

            sheet.write(row, 7, self.float_to_time(tot["total_fine_hours"]) if emp.employee_type != "worker" else "00:00", fmt)

            sheet.write(row, 8, self.minutes_to_time(tot["total_late_minutes"]) if emp.employee_type != "worker" else "00:00", fmt)
            sheet.write(row, 9, self.minutes_to_time(tot["total_early_leave_minutes"]) if emp.employee_type != "worker" else "00:00", fmt)
            sheet.write(row, 10, self.minutes_to_time(tot["total_gap_minutes"]) if emp.employee_type != "worker" else "00:00", fmt)

            sheet.write(row, 11, self.minutes_to_time(tot["total_fine_after_grace_minutes"]) if emp.employee_type != "worker" else "00:00", fmt)

            sheet.write(row, 12, tot["total_fine_amount"] if emp.employee_type != "worker" else 0.0, fmt)

            sheet.write(row, 13, tot["regular_worked_days"], fmt)

            row += 1
            idx += 1

        sheet.set_column(0, 0, 6)
        sheet.set_column(1, 1, 26)
        sheet.set_column(2, 4, 18)
        sheet.set_column(5, 5, 14)
        sheet.set_column(6, 6, 14)
        sheet.set_column(7, 7, 14)
        sheet.set_column(8, 11, 14)
        sheet.set_column(12, 13, 16)

        # Per-employee detailed sheets
        for emp in employees:
            sheet_name = f"{emp.name[:20]}"
            sheet_e = workbook.add_worksheet(sheet_name[:31])
            header_row = self._write_report_header(workbook, sheet_e, wizard, employees)

            headers = [
                "Date", "Day",
                "Worked Hours", "Scheduled Hours", "Shortfall vs Schedule",
                "OT Hours", "OT Amount",
                "Late", "Early Leave", "Gap",
                "Fine Hours", "Fine After Grace",
                "Fine Amount",
                "Day Type", "Note"
            ]
            for c, h in enumerate(headers):
                sheet_e.write(header_row, c, h, header_format)
            sheet_e.freeze_panes(header_row + 1, 0)

            tot = self._totals_for_emp(emp, wizard)
            daily = tot["daily"]
            grace_minutes = int(tot["grace_minutes"] or 0)

            r = header_row + 1

            for d in sorted(daily.keys()):
                info = daily[d]
                row_fmt = None
                if info["is_holiday"]:
                    row_fmt = holiday_fmt
                elif info["is_weekend"]:
                    row_fmt = weekend_fmt
                elif info["is_absent"]:
                    row_fmt = absent_fmt

                sheet_e.write(r, 0, d.strftime('%d-%b-%Y'), row_fmt)
                sheet_e.write(r, 1, d.strftime('%A'), row_fmt)

                sheet_e.write(r, 2, self.float_to_time(info["worked"]), row_fmt)
                sheet_e.write(r, 3, self.float_to_time(info["scheduled_hours"]), row_fmt)
                sheet_e.write(r, 4, self.float_to_time(info["shortfall_hours"]), row_fmt)

                if emp.employee_type == "worker":
                    sheet_e.write(r, 5, "00:00", row_fmt)
                    sheet_e.write(r, 6, 0.0, row_fmt)
                    sheet_e.write(r, 7, "00:00", row_fmt)
                    sheet_e.write(r, 8, "00:00", row_fmt)
                    sheet_e.write(r, 9, "00:00", row_fmt)
                    sheet_e.write(r, 10, "00:00", row_fmt)
                    sheet_e.write(r, 11, "00:00", row_fmt)
                    sheet_e.write(r, 12, 0.0, row_fmt)
                else:
                    sheet_e.write(r, 5, self.float_to_time(info["ot"]), row_fmt)
                    sheet_e.write(r, 6, info["ot_amount"], row_fmt)

                    sheet_e.write(r, 7, self.minutes_to_time(info["late_minutes"]), row_fmt)
                    sheet_e.write(r, 8, self.minutes_to_time(info["early_leave_minutes"]), row_fmt)
                    sheet_e.write(r, 9, self.minutes_to_time(info["gap_minutes"]), row_fmt)

                    sheet_e.write(r, 10, self.float_to_time(info["fine_hours"]), row_fmt)

                    late_after = info["late_after_grace_minutes"]
                    sheet_e.write(r, 11, "-", row_fmt)


                    sheet_e.write(r, 12, info["fine_amount"], row_fmt)

                day_type = "Public Holiday" if info["is_holiday"] else ("Weekend" if info["is_weekend"] else ("Absent" if info["is_absent"] else "Working Day"))
                sheet_e.write(r, 13, day_type, row_fmt)
                sheet_e.write(r, 14, info["note"], row_fmt)
                r += 1

            sheet_e.set_column(0, 0, 14)
            sheet_e.set_column(1, 1, 12)
            sheet_e.set_column(2, 4, 18)
            sheet_e.set_column(5, 5, 14)
            sheet_e.set_column(6, 6, 14)
            sheet_e.set_column(7, 12, 14)
            sheet_e.set_column(13, 13, 18)
            sheet_e.set_column(14, 14, 36)

    # -------------------------------------------------------------------------
    # Overtime report
    # -------------------------------------------------------------------------
    def _report_overtime_summary(self, workbook, data, wizard, employees):
        header_format = workbook.add_format({'bold': True, 'bg_color': '#F2F2F2', 'border': 1})

        sheet = workbook.add_worksheet("Overtime Report"[:31])
        header_row = self._write_report_header(workbook, sheet, wizard, employees)

        headers = ["S.No", "Staff", "OT Hours", "OT Amount", "Note"]
        for c, h in enumerate(headers):
            sheet.write(header_row, c, h, header_format)
        sheet.freeze_panes(header_row + 1, 0)

        row = header_row + 1
        idx = 1

        for emp in employees:
            if emp.employee_type == "worker":
                continue

            tot = self._totals_for_emp(emp, wizard)
            if tot["total_overtime_hours"] <= 0:
                continue

            note = ""
            daily = tot["daily"]
            if any(info["is_weekend"] and info["ot"] > 0 for info in daily.values()):
                note = "Weekend"

            sheet.write(row, 0, idx)
            sheet.write(row, 1, emp.name)
            sheet.write(row, 2, self.float_to_time(tot["total_overtime_hours"]))
            sheet.write(row, 3, tot["total_overtime_amount"])
            sheet.write(row, 4, note)
            row += 1
            idx += 1

        sheet.set_column(0, 0, 6)
        sheet.set_column(1, 1, 28)
        sheet.set_column(2, 2, 14)
        sheet.set_column(3, 3, 16)
        sheet.set_column(4, 4, 14)

    # -------------------------------------------------------------------------
    # Fine Breakdown report (report_type == 'late' kept, but content is clean)
    # -------------------------------------------------------------------------
    def _report_fine_breakdown_summary(self, workbook, data, wizard, employees):
        header_format = workbook.add_format({'bold': True, 'bg_color': '#F2F2F2', 'border': 1})
        alert_fmt = workbook.add_format({'font_color': 'red'})

        sheet = workbook.add_worksheet("Fine Breakdown"[:31])
        header_row = self._write_report_header(workbook, sheet, wizard, employees)

        headers = [
            "S.No", "Staff",
            "Fine Hours", "Fine After Grace", "Penalty Amount",
            "Late", "Early Leave", "Gap",
            "Scheduled Hours", "Shortfall vs Schedule",
        ]
        for c, h in enumerate(headers):
            sheet.write(header_row, c, h, header_format)
        sheet.freeze_panes(header_row + 1, 0)

        row = header_row + 1
        idx = 1

        for emp in employees:
            if emp.employee_type == "worker":
                continue

            tot = self._totals_for_emp(emp, wizard)
            if tot["total_fine_hours"] <= 0 and tot["total_late_minutes"] <= 0 and tot["total_fine_amount"] <= 0:
                continue

            row_fmt = alert_fmt if (tot["total_fine_hours"] > 0 or tot["total_fine_amount"] > 0) else None

            sheet.write(row, 0, idx, row_fmt)
            sheet.write(row, 1, emp.name, row_fmt)

            sheet.write(row, 2, self.float_to_time(tot["total_fine_hours"]), row_fmt)
            sheet.write(row, 3, self.minutes_to_time(tot["total_late_after_grace_minutes"]), row_fmt)
            sheet.write(row, 4, tot["total_fine_amount"], row_fmt)

            sheet.write(row, 5, self.minutes_to_time(tot["total_late_minutes"]), row_fmt)
            sheet.write(row, 6, self.minutes_to_time(tot["total_early_leave_minutes"]), row_fmt)
            sheet.write(row, 7, self.minutes_to_time(tot["total_gap_minutes"]), row_fmt)

            sheet.write(row, 8, self.float_to_time(tot["total_scheduled_hours"]), row_fmt)
            sheet.write(row, 9, self.float_to_time(tot["total_shortfall_hours"]), row_fmt)

            row += 1
            idx += 1

        sheet.set_column(0, 0, 6)
        sheet.set_column(1, 1, 28)
        sheet.set_column(2, 2, 14)
        sheet.set_column(3, 3, 16)
        sheet.set_column(4, 4, 16)
        sheet.set_column(5, 7, 14)
        sheet.set_column(8, 9, 18)

    # -------------------------------------------------------------------------
    # Monthly summary
    # -------------------------------------------------------------------------
    def _report_monthly_summary(self, workbook, data, wizard, employees):
        header_format = workbook.add_format({'bold': True, 'bg_color': '#F2F2F2', 'border': 1})
        alert_fmt = workbook.add_format({'font_color': 'red'})
        absent_fmt = workbook.add_format({'bg_color': '#FFECEC'})
        weekend_fmt = workbook.add_format({'bg_color': '#FFE5CC'})
        holiday_fmt = workbook.add_format({'bg_color': '#FFF5CC'})

        sheet = workbook.add_worksheet("Monthly Summary"[:31])
        header_row = self._write_report_header(workbook, sheet, wizard, employees)

        headers = [
            "S.No", "Staff",
            "Regular Days", "Weekend Days", "Public Holidays",
            "Regular Worked", "Weekend Worked", "Holiday Worked", "Absent Days",
            "Scheduled Hours", "Shortfall vs Schedule",
            "Total Worked Hours",
            "OT Hours", "OT Amount",
            "Fine Hours",
            "Late", "Early Leave", "Gap",
            "Fine After Grace",
            "Fine Amount", "Paid Weekly-off Days", "Paid Public Holiday Days"
        ]
        for c, h in enumerate(headers):
            sheet.write(header_row, c, h, header_format)
        sheet.freeze_panes(header_row + 1, 0)

        row = header_row + 1
        idx = 1

        for emp in employees:
            tot = self._totals_for_emp(emp, wizard)
            row_fmt = alert_fmt if (tot["total_fine_amount"] > 0 or tot["total_fine_hours"] > 0 or tot["total_shortfall_hours"] > 0) else None

            sheet.write(row, 0, idx, row_fmt)
            sheet.write(row, 1, emp.name, row_fmt)
            sheet.write(row, 2, tot["regular_days"], row_fmt)
            sheet.write(row, 3, tot["weekend_days"], row_fmt)
            sheet.write(row, 4, tot["holiday_days"], row_fmt)

            sheet.write(row, 5, tot["regular_worked_days"], row_fmt)
            sheet.write(row, 6, tot["weekend_worked_days"], row_fmt)
            sheet.write(row, 7, tot["holiday_worked_days"], row_fmt)
            sheet.write(row, 8, tot["absent_days"], row_fmt)

            sheet.write(row, 9, self.float_to_time(tot["total_scheduled_hours"]), row_fmt)
            sheet.write(row, 10, self.float_to_time(tot["total_shortfall_hours"]), row_fmt)

            sheet.write(row, 11, self.float_to_time(tot["total_worked_hours"]), row_fmt)

            sheet.write(row, 12, self.float_to_time(tot["total_overtime_hours"]) if emp.employee_type != "worker" else "00:00", row_fmt)
            sheet.write(row, 13, tot["total_overtime_amount"] if emp.employee_type != "worker" else 0.0, row_fmt)

            sheet.write(row, 14, self.float_to_time(tot["total_fine_hours"]) if emp.employee_type != "worker" else "00:00", row_fmt)

            sheet.write(row, 15, self.minutes_to_time(tot["total_late_minutes"]) if emp.employee_type != "worker" else "00:00", row_fmt)
            sheet.write(row, 16, self.minutes_to_time(tot["total_early_leave_minutes"]) if emp.employee_type != "worker" else "00:00", row_fmt)
            sheet.write(row, 17, self.minutes_to_time(tot["total_gap_minutes"]) if emp.employee_type != "worker" else "00:00", row_fmt)

            sheet.write(row, 18, self.minutes_to_time(tot["total_fine_after_grace_minutes"]) if emp.employee_type != "worker" else "00:00", row_fmt)

            sheet.write(row, 20, tot["paid_weekly_off_days"], row_fmt)
            sheet.write(row, 21, tot["paid_public_holiday_days"], row_fmt)
            sheet.write(row, 19, tot["total_fine_amount"] if emp.employee_type != "worker" else 0.0, row_fmt)

            row += 1
            idx += 1

        sheet.set_column(0, 0, 6)
        sheet.set_column(1, 1, 26)
        sheet.set_column(2, 8, 16)
        sheet.set_column(9, 11, 18)
        sheet.set_column(12, 12, 14)
        sheet.set_column(13, 13, 14)
        sheet.set_column(14, 14, 14)
        sheet.set_column(15, 18, 14)
        sheet.set_column(19, 19, 16)
        sheet.set_column(20, 21, 24)

        # Per-employee day-wise sheets (same as your original)
        for emp in employees:
            sheet_name = f"{emp.name[:20]} {fields.Date.from_string(wizard.date_start).strftime('%b')}"
            sheet_e = workbook.add_worksheet(sheet_name[:31])
            hdr = self._write_report_header(workbook, sheet_e, wizard, employees)

            cols = [
                "Date", "Day",
                "Worked Hours", "Scheduled Hours", "Shortfall vs Schedule",
                "OT Hours", "OT Amount",
                "Late", "Early Leave", "Gap",
                "Fine Hours", "Fine After Grace",
                "Fine Amount",
                "Day Type", "Note"
            ]
            for c, h in enumerate(cols):
                sheet_e.write(hdr, c, h, header_format)
            sheet_e.freeze_panes(hdr + 1, 0)

            tot = self._totals_for_emp(emp, wizard)
            daily = tot["daily"]
            grace_minutes = int(tot["grace_minutes"] or 0)

            r = hdr + 1
            for d in sorted(daily.keys()):
                info = daily[d]
                row_fmt = None
                if info["is_holiday"]:
                    row_fmt = holiday_fmt
                elif info["is_weekend"]:
                    row_fmt = weekend_fmt
                elif info["is_absent"]:
                    row_fmt = absent_fmt

                sheet_e.write(r, 0, d.strftime('%d-%b-%Y'), row_fmt)
                sheet_e.write(r, 1, d.strftime('%A'), row_fmt)

                sheet_e.write(r, 2, self.float_to_time(info["worked"]), row_fmt)
                sheet_e.write(r, 3, self.float_to_time(info["scheduled_hours"]), row_fmt)
                sheet_e.write(r, 4, self.float_to_time(info["shortfall_hours"]), row_fmt)

                if emp.employee_type == "worker":
                    sheet_e.write(r, 5, "00:00", row_fmt)
                    sheet_e.write(r, 6, 0.0, row_fmt)
                    sheet_e.write(r, 7, "00:00", row_fmt)
                    sheet_e.write(r, 8, "00:00", row_fmt)
                    sheet_e.write(r, 9, "00:00", row_fmt)
                    sheet_e.write(r, 10, "00:00", row_fmt)
                    sheet_e.write(r, 11, "00:00", row_fmt)
                    sheet_e.write(r, 12, 0.0, row_fmt)
                else:
                    sheet_e.write(r, 5, self.float_to_time(info["ot"]), row_fmt)
                    sheet_e.write(r, 6, info["ot_amount"], row_fmt)

                    sheet_e.write(r, 7, self.minutes_to_time(info["late_minutes"]), row_fmt)
                    sheet_e.write(r, 8, self.minutes_to_time(info["early_leave_minutes"]), row_fmt)
                    sheet_e.write(r, 9, self.minutes_to_time(info["gap_minutes"]), row_fmt)

                    sheet_e.write(r, 10, self.float_to_time(info["fine_hours"]), row_fmt)

                    late_after = info["late_after_grace_minutes"]
                    sheet_e.write(r, 11, "-", row_fmt)

                    sheet_e.write(r, 12, info["fine_amount"], row_fmt)

                day_type = "Public Holiday" if info["is_holiday"] else ("Weekend" if info["is_weekend"] else ("Absent" if info["is_absent"] else "Working Day"))
                sheet_e.write(r, 13, day_type, row_fmt)
                sheet_e.write(r, 14, info["note"], row_fmt)
                r += 1

            sheet_e.set_column(0, 0, 14)
            sheet_e.set_column(1, 1, 12)
            sheet_e.set_column(2, 4, 18)
            sheet_e.set_column(5, 5, 14)
            sheet_e.set_column(6, 6, 14)
            sheet_e.set_column(7, 12, 14)
            sheet_e.set_column(13, 13, 18)
            sheet_e.set_column(14, 14, 36)
