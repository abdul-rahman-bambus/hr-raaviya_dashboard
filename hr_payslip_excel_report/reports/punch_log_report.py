import pytz

from odoo import _, models

from .payroll_review import IDENTITY


PUNCH_IDENTITY = IDENTITY[:3]
PUNCH_TOTALS = [
    ('worked', 'Worked Hours', 'duration'),
    ('ot_detected', 'System OT Hours', 'duration'),
    ('ot_proposal', 'System OT Amount', 'money'),
    ('ot_approved', 'Approved OT Hours', 'duration'),
    ('ot_amount', 'Approved OT Amount', 'money'),
    ('fine_detected', 'System Fine Hours', 'duration'),
    ('fine_proposal', 'System Fine Amount', 'money'),
    ('fine_approved', 'Approved Fine Hours', 'duration'),
    ('fine_amount', 'Approved Fine Amount', 'money'),
]
PUNCH_COLUMNS = PUNCH_IDENTITY + [
    ('date', 'Date', 'date'), ('check_in', 'Check In', 'datetime'),
    ('check_out', 'Check Out', 'datetime'), ('status', 'Punch Status', 'text'),
] + PUNCH_TOTALS + [('ot_state', 'OT Review Status', 'text'), ('fine_state', 'Fine Review Status', 'text')]
DAILY_COLUMNS = PUNCH_IDENTITY + [
    ('date', 'Date', 'date'), ('sessions', 'Punch Sessions', 'number'),
    ('open', 'Open Sessions', 'number'),
] + PUNCH_TOTALS


class PunchLogReport(models.AbstractModel):
    _name = 'report.hr_payslip_excel_report.punch_logs'
    _inherit = 'report.report_xlsx.abstract'
    _description = 'Punch Logs Workbook'

    def generate_xlsx_report(self, workbook, data, wizard):
        punches, timezone = wizard._punches()
        states = {
            field: dict(punches._fields[field]._description_selection(self.env))
            for field in ('bambus_overtime_review_state', 'bambus_fine_review_state')
        }
        report = self.env['report.hr_payslip_excel_report.payroll_review']
        identities = {employee.id: report._identity(employee) for employee in punches.employee_id}
        rows, daily = [], {}
        for punch in punches:
            # Stored timestamps are UTC. Excel uses timezone-free local datetimes.
            check_in = self._local_time(punch.check_in, timezone)
            check_out = self._local_time(punch.check_out, timezone) if punch.check_out else None
            identity = identities[punch.employee_id.id]
            status = _('Closed') if check_out else _('Missing Checkout') if punch.missing_checkout else _('Open')
            values = {
                'worked': punch.worked_hours, 'ot_detected': punch.overtime_hours,
                'ot_proposal': punch.bambus_overtime_amount,
                'ot_approved': punch.bambus_approved_overtime_hours, 'ot_amount': punch.bambus_approved_overtime_amount,
                'fine_detected': punch.bambus_fine_hours, 'fine_proposal': punch.bambus_fine_amount,
                'fine_approved': punch.bambus_approved_fine_hours, 'fine_amount': punch.bambus_approved_fine_amount,
            }
            day = check_in.date()
            rows.append({**identity, **values, 'date': day, 'check_in': check_in, 'check_out': check_out, 'status': status,
                         'ot_state': states['bambus_overtime_review_state'][punch.bambus_overtime_review_state],
                         'fine_state': states['bambus_fine_review_state'][punch.bambus_fine_review_state]})
            aggregate = daily.setdefault((punch.employee_id.id, day), {**identity, 'date': day, 'sessions': 0, 'open': 0})
            aggregate['sessions'] += 1
            aggregate['open'] += not check_out
            for key, value in values.items():
                aggregate[key] = aggregate.get(key, 0.0) + value
        notes = (_('Dates are grouped by check-in in %s. Overnight checkouts retain their date.', timezone.zone),
                 _('Approved hours and amounts appear once on the punch that carries the daily review.'))
        report._write_sheet(workbook, 'Punch Logs', PUNCH_COLUMNS, rows, wizard, totals=True, notes=notes).freeze_panes(6, 0)
        report._write_sheet(workbook, 'Daily Totals', DAILY_COLUMNS, list(daily.values()), wizard, totals=True,
                            notes=notes).freeze_panes(6, 0)

    def _local_time(self, timestamp, timezone):
        return pytz.UTC.localize(timestamp).astimezone(timezone).replace(tzinfo=None)
