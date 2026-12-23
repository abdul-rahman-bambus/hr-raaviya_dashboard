from datetime import datetime, time, timedelta

import pytz

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, ValidationError


class PunchLogReportWizard(models.TransientModel):
    _name = 'hr.punch.log.report.wizard'
    _description = 'Punch Logs Report'

    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    start_date = fields.Date(required=True, default=lambda self: fields.Date.context_today(self).replace(day=1))
    end_date = fields.Date(required=True, default=fields.Date.context_today)
    employee_ids = fields.Many2many('hr.employee', string='Employees')

    @api.onchange('company_id')
    def _onchange_company(self):
        self.employee_ids = False

    @api.constrains('start_date', 'end_date')
    def _check_date_range(self):
        for wizard in self:
            wizard._period_dates()

    def _period_dates(self):
        self.ensure_one()
        if not self.start_date or not self.end_date or self.start_date > self.end_date:
            raise ValidationError(_('Choose a valid start and end date.'))
        return self.start_date, self.end_date

    def _validate_scope(self):
        self.ensure_one()
        self.check_access('read')
        if not self.env.user.has_group('hr.group_hr_user'):
            raise AccessError(_('Only HR officers can export punch logs.'))
        if self.company_id not in self.env.companies:
            raise AccessError(_('Select a company enabled in your current session.'))
        if any(employee.company_id != self.company_id for employee in self.employee_ids):
            raise ValidationError(_('All selected employees must belong to the report company.'))
        self.env['hr.attendance'].check_access('read')
        self._period_dates()

    def _punches(self):
        self._validate_scope()
        tz = pytz.timezone(self.env.context.get('tz') or self.env.user.tz or 'UTC')
        start, end = self._period_dates()
        domain = [
            ('employee_id.company_id', '=', self.company_id.id),
            ('check_in', '>=', tz.localize(datetime.combine(start, time.min)).astimezone(pytz.UTC).replace(tzinfo=None)),
            ('check_in', '<', tz.localize(datetime.combine(end + timedelta(days=1), time.min)).astimezone(pytz.UTC).replace(tzinfo=None)),
        ]
        if self.employee_ids:
            domain.append(('employee_id', 'in', self.employee_ids.ids))
        return self.env['hr.attendance'].search(domain, order='employee_id, check_in, id'), tz

    def action_download_punch_logs(self):
        self._validate_scope()
        return self.env.ref('hr_payslip_excel_report.action_punch_log_xlsx').report_action(self, config=False)
