"""Date switching batches policy inputs without caching decisions between reads."""
from datetime import datetime, timedelta
from unittest.mock import patch

from odoo import Command, fields
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

from ..models.attendance_read_scope import DashboardReadScope


@tagged('-at_install', 'post_install')
class TestDashboardReadScope(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.day = fields.Date.to_date('2026-10-22')
        cls.calendar = cls.env['resource.calendar'].create({
            'name': 'Read scope calendar', 'tz': 'UTC',
            'attendance_ids': [Command.clear()] + [Command.create({
                'name': 'Work', 'dayofweek': str(day), 'day_period': 'morning',
                'hour_from': 9.75, 'hour_to': 17}) for day in range(6)]})
        cls.template = cls.env['bambus.attendance.automation.template'].create({
            'name': 'Read scope policy', 'partial_attendance_salary_treatment': 'fine_only',
            'late_enabled': True, 'late_grace_minutes': 5,
            'early_exit_enabled': False, 'break_enabled': False})
        cls.people = cls.env['hr.employee'].create([{
            'name': 'Read scope %s' % number, 'resource_calendar_id': cls.calendar.id,
            'attendance_automation_template_id': cls.template.id} for number in range(4)])
        cls.contracts = cls.env['hr.contract'].create([{
            'name': person.name, 'employee_id': person.id, 'date_start': '2026-10-01',
            'resource_calendar_id': cls.calendar.id, 'wage_type': 'daily',
            'wage': 0, 'daily_wage': 885} for person in cls.people])
        cls.punches = cls.env['hr.attendance'].create([{
            'employee_id': person.id, 'check_in': datetime(2026, 10, 22, 9, 51),
            'check_out': datetime(2026, 10, 22, 17)} for person in cls.people])
        cls.service = cls.env['bambus.attendance.dashboard'].with_context(tz='UTC')

    def read(self):
        return self.service.get_attendance_dashboard(self.day, offset=0, query='Read scope')

    def test_scoped_overtime_matches_native_distribution_on_partial_recordsets(self):
        self.calendar.tz = 'Asia/Kolkata'
        early_punch = self.env['hr.attendance'].create({
            'employee_id': self.people[0].id,
            'check_in': datetime(2026, 10, 21, 20),
            'check_out': datetime(2026, 10, 21, 22),
        })
        overtime = self.env['hr.attendance.overtime']
        for person, duration in zip(self.people[:2], (8, -1)):
            domain = [('employee_id', '=', person.id), ('date', '=', self.day), ('adjustment', '=', False)]
            entry = overtime.search(domain)
            if entry:
                entry.duration = duration
            else:
                overtime.create({'employee_id': person.id, 'date': self.day, 'duration': duration})

        punches = early_punch | self.punches[:2]
        self.env.flush_all()
        punches._compute_overtime_hours()
        self.assertGreater(early_punch.overtime_hours, 0)
        self.assertEqual(self.punches[1].overtime_hours, -1)

        # The last punch for the first employee consumes most of the overtime,
        # even though only the earlier punch is in this recompute.
        scoped = early_punch | self.punches[1]
        expected = scoped.mapped('overtime_hours')
        scoped.write({'overtime_hours': 0})
        scoped._recompute_bambus_overtime_hours()
        self.assertEqual(scoped.mapped('overtime_hours'), expected)

    def test_detection_uses_batch_instead_of_per_employee_contract_queries(self):
        contract_model = type(self.env['hr.contract'])
        original = contract_model.search
        domains = []
        def capture(records, domain, *args, **kwargs):
            domains.append(domain)
            return original(records, domain, *args, **kwargs)
        with patch.object(contract_model, 'search', capture):
            data = self.read()
        self.assertEqual(len(data['daily_attendance']), 4)
        individual = [domain for domain in domains if any(
            isinstance(term, tuple) and term[:2] == ('employee_id', '=')
            and term[2] in self.people.ids for term in domain)]
        self.assertEqual(individual, [], 'Nested fine/schedule detection must share batched contracts')
        self.assertTrue(any(isinstance(term, tuple) and term[:2] == ('employee_id', 'in')
                            and set(self.people.ids).issubset(term[2])
                            for domain in domains for term in domain))

    def test_monthly_fine_reuses_a_batched_contract_read(self):
        self.contracts.write({'wage_type': 'monthly', 'wage': 9000})
        self.template.fine_calculation_type = 'salary_1'
        contract_model = type(self.env['hr.contract'])
        search = contract_model.search
        individual = []

        def capture(records, domain, *args, **kwargs):
            if any(isinstance(term, tuple) and term[:2] == ('employee_id', '=')
                   and term[2] in self.people.ids for term in domain):
                individual.append(domain)
            return search(records, domain, *args, **kwargs)

        with patch.object(contract_model, 'search', capture):
            data = self.read()
        self.assertEqual(len(data['daily_attendance']), 4)
        self.assertGreater(data['metrics']['fine_amount'], 0)
        self.assertFalse(individual)

    def test_date_refresh_batches_identical_punch_updates(self):
        self.template.late_grace_minutes = 0
        model = type(self.punches)
        write = model.write
        written = []

        def capture(records, values):
            if records.env.context.get('bambus_skip_recompute') and 'bambus_fine_hours' in values:
                written.append(set(records.ids) & set(self.punches.ids))
            return write(records, values)

        with patch.object(model, 'write', capture):
            data = self.read()

        self.assertEqual([ids for ids in written if ids], [set(self.punches.ids)])
        self.assertEqual([row['fine_hours'] for row in data['daily_attendance']], [.1] * 4)

    def test_later_reads_see_policy_contract_and_punch_changes(self):
        employee = self.people[0]
        def row():
            return next(value for value in self.read()['daily_attendance'] if value['id'] == employee.id)
        self.assertEqual(row()['fine_hours'], round(1 / 60, 2))
        self.template.late_grace_minutes = 0
        self.contracts[0].daily_wage = 900
        self.assertEqual(row()['fine_hours'], .1)
        self.assertEqual(row()['contract_wage_amount'], 900)
        self.punches[0].write({'check_in': datetime(2026, 10, 22, 9, 55)})
        self.assertEqual(row()['fine_hours'], round(10 / 60, 2))
        self.assertNotIn('_bambus_dashboard_read_scope', self.service.env.context)

    def test_card_refresh_recomputes_only_selected_employee_with_date_wide_totals(self):
        baseline = self.read()
        employee = self.people[0]
        self.template.late_grace_minutes = 0
        overtime_model = type(self.env['hr.attendance.overtime'])
        original = overtime_model.bambus_recompute_range
        recomputed = []

        def capture(records, employee_ids, date_start, date_end):
            recomputed.extend(employee_ids)
            return original(records, employee_ids, date_start, date_end)

        with patch.object(overtime_model, 'bambus_recompute_range', capture):
            refresh = self.service.get_attendance_dashboard(
                self.day, offset=0, limit=1, employee_filter_id=employee.id, refresh_employee_only=True,
            )

        self.assertEqual(recomputed, [employee.id])
        self.assertEqual([row['id'] for row in refresh['daily_attendance']], [employee.id])
        self.assertEqual(refresh['daily_attendance'][0]['fine_hours'], .1)
        self.assertEqual(refresh['metrics']['total'], baseline['metrics']['total'])
        self.assertEqual(refresh['metrics']['fine_review_count'], baseline['metrics']['fine_review_count'])
        self.assertEqual(refresh['metrics']['fine'], round(baseline['metrics']['fine'] + .08, 2))

    def test_combined_approval_queue_counts_each_employee_once(self):
        self.template.overtime_enabled = True
        self.punches[0].check_out = datetime(2026, 10, 22, 18)
        employee_ids = set(self.people.ids)
        options = {'offset': 0, 'query': 'Read scope', 'status_filter': 'approvals'}
        data = self.service.get_attendance_dashboard(self.day, **options)
        self.assertEqual({row['id'] for row in data['daily_attendance']}, employee_ids)
        self.assertEqual(data['paging']['total'], 4)
        self.assertEqual(data['metrics']['approval_review_count'], 4)
        self.assertEqual(data['metrics']['fine_review_count'], 4)
        self.assertEqual(data['metrics']['overtime_review_count'], 1)

        overtime = type(self.env['hr.attendance.overtime'])
        with patch.object(overtime, 'bambus_recompute_range', autospec=True) as recompute:
            filtered = self.service.with_context(
                bambus_reuse_attendance_detection='approval_filter',
            ).get_attendance_dashboard(self.day, **options)
            legacy = self.service.get_attendance_dashboard(self.day, reuse_detection='approval_filter', **options)
        recompute.assert_not_called()
        self.assertEqual(filtered, data)
        self.assertEqual(legacy, data)

        for employee in self.people:
            line = self.service._day_review(employee, self.day, create=True)
            line.write({'fine_state': 'approved', 'fine_hours': .5})
        data = self.service.get_attendance_dashboard(self.day, after_review=True, **options)
        self.assertEqual(data['status_filter'], 'approvals')
        self.assertEqual([row['id'] for row in data['daily_attendance']], [self.people[0].id])
        self.assertEqual(data['daily_attendance'][0]['fine_review_state'], 'approved')
        self.assertEqual(data['metrics']['approval_review_count'], 1)

        line = self.service._day_review(self.people[0], self.day)
        line.write({'overtime_state': 'approved', 'overtime_hours': 1})
        card = self.service.get_attendance_dashboard(
            self.day, limit=1, refresh_employee_id=self.people[0].id, after_review=True, **options,
        )
        self.assertTrue(card['card_refresh']['reload_review_filter'])
        data = self.service.get_attendance_dashboard(self.day, after_review=True, **options)
        self.assertEqual(data['status_filter'], 'all')
        self.assertEqual(data['metrics']['approval_review_count'], 0)
        self.assertEqual(data['daily_attendance'][0]['overtime_review_state'], 'approved')

    def test_outside_scope_uses_normal_historical_contract_resolution(self):
        employee = self.people[0]
        next_day = self.day + timedelta(days=1)
        newer = self.env['hr.contract'].create({
            'name': 'Later dated contract', 'employee_id': employee.id,
            'date_start': next_day, 'wage_type': 'daily', 'wage': 0, 'daily_wage': 999})
        scope = DashboardReadScope(self.day)
        scope.load(employee)
        scoped = employee.with_context(_bambus_dashboard_read_scope=scope)
        self.assertEqual(scoped._get_attendance_contract(self.day), self.contracts[0])
        self.assertEqual(scoped._get_attendance_contract(next_day), newer)
        outside = self.people[1].with_context(_bambus_dashboard_read_scope=scope)
        self.assertEqual(outside._get_attendance_contract(self.day), self.contracts[1])

    def test_client_context_cannot_inject_cached_contracts(self):
        injected = self.people[0].with_context(_bambus_dashboard_read_scope='client supplied')
        self.assertEqual(injected._get_attendance_contract(self.day), self.contracts[0])
        service = self.service.with_context(_bambus_dashboard_read_scope='client supplied')
        self.assertEqual(len(service.get_attendance_dashboard(self.day, query='Read scope')['daily_attendance']), 4)
