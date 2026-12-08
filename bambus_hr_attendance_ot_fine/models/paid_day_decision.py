from odoo import fields, models


class AttendancePaidDayDecision(models.Model):
    _name = 'bambus.attendance.paid.day.decision'
    _description = 'Paid-day decision history'
    _order = 'id desc'

    employee_id = fields.Many2one('hr.employee', required=True, index=True, ondelete='cascade')
    company_id = fields.Many2one(related='employee_id.company_id', store=True, index=True)
    date = fields.Date(required=True, index=True)
    kind = fields.Selection([
        ('weekly_off', 'Weekly Off'), ('public_holiday', 'Public Holiday'),
        ('regular', 'Regular Workday'),
    ], required=True)
    action = fields.Selection([
        ('withhold', 'Withhold Paid Day'), ('restore', 'Restore Paid Day'),
    ], required=True)
    reason = fields.Text()
    actor_id = fields.Many2one('res.users', required=True, ondelete='restrict')
    regular_revision = fields.Integer(readonly=True, copy=False)

    def init(self):
        # An employee row lock does not refresh an already open transaction's
        # snapshot. Only one concurrent decision may follow the same revision.
        self.env.cr.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS bambus_regular_pay_revision_uniq
            ON bambus_attendance_paid_day_decision (employee_id, date, regular_revision)
            WHERE kind = 'regular'
        """)


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    paid_day_decision_ids = fields.One2many(
        'bambus.attendance.paid.day.decision', 'employee_id', groups='hr.group_hr_user')

    def _get_paid_day_decision(self, day, kind):
        self.ensure_one()
        return self.env['bambus.attendance.paid.day.decision'].sudo().search([
            ('employee_id', '=', self.id), ('date', '=', day), ('kind', '=', kind),
        ], order='id desc', limit=1)

    def _is_paid_day_withheld(self, day, kind):
        return self._get_paid_day_decision(day, kind).action == 'withhold'

    def _get_withheld_paid_day_decisions(self, date_from, date_to, kinds):
        """Latest, still-active HR withholding by date and type."""
        self.ensure_one()
        decisions = self.env['bambus.attendance.paid.day.decision'].sudo().search([
            ('employee_id', '=', self.id), ('company_id', '=', self.company_id.id),
            ('kind', 'in', kinds), ('date', '>=', date_from), ('date', '<=', date_to),
        ], order='id desc')
        latest = {}
        for decision in decisions:
            latest.setdefault((decision.date, decision.kind), decision)
        return {key: decision for key, decision in latest.items() if decision.action == 'withhold'}

    def _get_withheld_regular_pay_dates(self, date_from, date_to):
        return {day for day, _kind in self._get_withheld_paid_day_decisions(date_from, date_to, ['regular'])}
