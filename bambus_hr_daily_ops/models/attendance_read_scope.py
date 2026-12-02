"""Batch inputs for one dashboard read; never retain results across RPCs."""
from calendar import monthrange

from odoo import fields, models


class DashboardReadScope:
    """An internal, request-owned object; JSON contexts cannot supply this type."""

    def __init__(self, day):
        self.day = fields.Date.to_date(day)
        self.contracts = None
        self.month_contracts = None
        self.paid_day_decisions = None

    def load(self, employees):
        if self.contracts is not None:
            return
        # Match the shared date-specific helper exactly, including undated
        # starts and its deliberate sudo. Financial callers retain their own
        # company/wage checks; do not silently select a different contract.
        contracts = employees.env['hr.contract'].sudo().search([
            ('employee_id', 'in', employees.ids), ('state', '!=', 'cancel'),
            '|', ('date_start', '=', False), ('date_start', '<=', self.day),
            '|', ('date_end', '=', False), ('date_end', '>=', self.day),
        ], order='date_start desc, id desc')
        empty = contracts.browse()
        self.contracts = dict.fromkeys(employees.ids, empty)
        for contract in contracts:
            if not self.contracts[contract.employee_id.id]:
                self.contracts[contract.employee_id.id] = contract

    def covers(self, employee, day):
        return (self.contracts is not None and fields.Date.to_date(day) == self.day
                and employee.id in self.contracts)

    def contract_in_selected_month(self, employee, day):
        Contract = employee.env['hr.contract'].sudo()
        if self.month_contracts is None:
            first = self.day.replace(day=1)
            last = self.day.replace(day=monthrange(self.day.year, self.day.month)[1])
            contracts = Contract.search([
                ('employee_id', 'in', list(self.contracts)), ('state', '!=', 'cancel'),
                '|', ('date_start', '=', False), ('date_start', '<=', last),
                '|', ('date_end', '=', False), ('date_end', '>=', first),
            ], order='date_start desc, id desc')
            self.month_contracts = {
                person.id: entries for person, entries in contracts.grouped('employee_id').items()
            }
        for contract in self.month_contracts.get(employee.id, Contract):
            if ((not contract.date_start or contract.date_start <= day)
                    and (not contract.date_end or contract.date_end >= day)):
                return contract
        return Contract

    def latest_paid_day_decision(self, employee, kind):
        decisions = employee.env['bambus.attendance.paid.day.decision'].sudo()
        if self.paid_day_decisions is None:
            self.paid_day_decisions = {}
            records = decisions.search([
                ('date', '=', self.day),
                ('employee_id', 'in', list(self.contracts)),
            ], order='id desc')
            for decision in records:
                self.paid_day_decisions.setdefault((decision.employee_id.id, decision.kind), decision)
        return self.paid_day_decisions.get((employee.id, kind), decisions)


class DashboardReadEmployee(models.Model):
    _inherit = 'hr.employee'

    def _get_attendance_contract(self, day):
        self.ensure_one()
        scope = self.env.context.get('_bambus_dashboard_read_scope')
        if isinstance(scope, DashboardReadScope) and scope.contracts is not None and self.id in scope.contracts:
            day = fields.Date.to_date(day)
            if day == scope.day:
                return scope.contracts[self.id].with_env(self.sudo().env)
            # Monthly fine rates iterate every date in the selected month.
            if day and day.replace(day=1) == scope.day.replace(day=1):
                return scope.contract_in_selected_month(self, day).with_env(self.sudo().env)
        return super()._get_attendance_contract(day)

    def _get_paid_day_decision(self, day, kind):
        self.ensure_one()
        scope = self.env.context.get('_bambus_dashboard_read_scope')
        if isinstance(scope, DashboardReadScope) and scope.covers(self, day):
            return scope.latest_paid_day_decision(self, kind)
        return super()._get_paid_day_decision(day, kind)


class DashboardReadOvertime(models.Model):
    _inherit = 'hr.attendance.overtime'

    def _get_contract_on_date(self, employee, day):
        scope = self.env.context.get('_bambus_dashboard_read_scope')
        if isinstance(scope, DashboardReadScope) and scope.covers(employee, day):
            return employee._get_attendance_contract(day)
        return super()._get_contract_on_date(employee, day)
