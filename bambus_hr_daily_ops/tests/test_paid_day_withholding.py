"""Paid-day exceptions must agree across dashboard, payroll and reports."""
from datetime import datetime
from types import SimpleNamespace

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import TransactionCase, new_test_user


class TestPaidDayWithholding(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.calendar = cls.env['resource.calendar'].create({
            'name': 'Withholding calendar', 'tz': 'UTC', 'attendance_ids': [(5, 0, 0)] + [
                (0, 0, {'name': 'Work', 'dayofweek': str(day), 'day_period': 'morning',
                        'hour_from': 9, 'hour_to': 17}) for day in range(6)],
        })
        cls.template = cls.env['bambus.attendance.automation.template'].create({
            'name': 'Withholding rules', 'weekly_off_source': 'weekdays',
            'weekly_off_sunday': True, 'monthly_paid_weekly_off': True,
            'monthly_paid_public_holiday': True, 'full_day_basis': 'fixed',
            'full_day_hours': 8, 'half_day_hours': 4, 'weekly_off_overtime_policy': 'all',
        })
        cls.employee = cls.env['hr.employee'].create({
            'name': 'Withholding employee', 'resource_calendar_id': cls.calendar.id,
            'attendance_automation_template_id': cls.template.id,
        })
        cls.contract = cls.env['hr.contract'].create({
            'name': 'Withholding contract', 'employee_id': cls.employee.id,
            'date_start': '2026-10-01', 'date_end': '2026-10-31',
            'wage_type': 'monthly', 'wage': 12000, 'resource_calendar_id': cls.calendar.id,
        })
        cls.env['resource.calendar.leaves'].create({
            'name': 'Withholding holiday', 'calendar_id': cls.calendar.id,
            'date_from': '2026-10-19 00:00:00', 'date_to': '2026-10-19 23:59:59',
        })
        cls.sheet_model = cls.env['bambus.attendance.dashboard']
        cls.officer = new_test_user(cls.env, login='paid_day_hr', groups='hr.group_hr_user,hr_contract.group_hr_contract_manager')
        cls.basic_user = new_test_user(cls.env, login='paid_day_basic', groups='base.group_user')

    def decide(self, day='2026-10-18', kind='weekly_off', action='withhold', reason='HR exception'):
        return self.sheet_model.with_user(self.officer).set_dashboard_paid_day(
            self.employee.id, day, kind, action, reason)

    def row(self, day):
        return next(row for row in self.sheet_model.get_attendance_dashboard(day)['daily_attendance']
                    if row['id'] == self.employee.id)

    def slip(self):
        return self.env['hr.payslip'].create({
            'employee_id': self.employee.id, 'contract_id': self.contract.id,
            'date_from': '2026-10-18', 'date_to': '2026-10-19',
        })

    def test_unworked_days_withhold_restore_payroll_report_and_audit(self):
        slip = self.slip()
        self.assertAlmostEqual(slip.total_regular_pay_amount, 2 * 12000 / 31)
        for day, kind in [('2026-10-18', 'weekly_off'), ('2026-10-19', 'public_holiday')]:
            self.assertEqual(self.row(day)['status'], 'paid_' + kind)
            self.decide(day, kind)
            row = self.row(day)
            self.assertEqual(row['status'], 'unpaid_' + kind)
            self.assertTrue(row['paid_day_withheld'])
            self.assertEqual(row['paid_day_reason'], 'HR exception')
            self.assertFalse(row['has_attendance'])
            self.assertTrue(any(log['label'] == 'Paid-off Credit Withheld' for log in row['logs']))
        # Stored totals react to the audit relation; draft computation refreshes rows.
        self.assertEqual(slip.total_regular_pay_amount, 0)
        slip.action_compute_sheet()
        self.assertEqual((slip.paid_weekly_off_days, slip.paid_public_holiday_days), (0, 0))
        self.assertFalse(slip.worked_days_line_ids.filtered(lambda line: line.code.startswith('PAID_')))
        if 'report.attendance_custom_report.attendance_xlsx' in self.env:
            wizard = self.env['attendance.report.wizard'].create({
                'date_start': '2026-10-18', 'date_end': '2026-10-19',
                'employee_ids': [(6, 0, self.employee.ids)], 'report_type': 'monthly'})
            report = self.env['report.attendance_custom_report.attendance_xlsx']
            totals = report._totals_for_emp(self.employee, wizard)
            self.assertEqual((totals['paid_weekly_off_days'], totals['paid_public_holiday_days']), (0, 0))
        self.decide(action='restore', reason='Credit reinstated')
        self.assertEqual(self.row('2026-10-18')['status'], 'paid_weekly_off')
        self.assertAlmostEqual(slip.total_regular_pay_amount, 12000 / 31)
        decisions = self.employee._get_paid_day_decision('2026-10-18', 'weekly_off')
        self.assertEqual(decisions.actor_id, self.officer)
        history = self.env['bambus.attendance.paid.day.decision'].search([
            ('employee_id', '=', self.employee.id), ('date', '=', '2026-10-18')])
        self.assertEqual(len(history), 2)
        self.assertEqual(set(history.mapped('action')), {'withhold', 'restore'})
        self.assertFalse(self.env['hr.leave'].search([('employee_id', '=', self.employee.id)]))

    def test_filtered_paid_day_save_returns_the_card_only_if_it_still_matches(self):
        data = self.sheet_model.with_user(self.officer).set_dashboard_paid_day(
            self.employee.id, '2026-10-18', 'weekly_off', 'withhold', 'HR exception',
            compact_response=True, card_filters={'status_filter': 'paid_weekly_off',
                                                 'employee_filter_id': self.employee.id},
        )
        self.assertEqual(data['daily_attendance'], [])
        self.assertEqual(data['card_refresh']['total'], 0)
        self.assertEqual(self.row('2026-10-18')['status'], 'unpaid_weekly_off')

    def test_worked_day_keeps_punches_and_approved_ot_fine(self):
        attendance = self.env['hr.attendance'].create({
            'employee_id': self.employee.id, 'check_in': datetime(2026, 10, 18, 9),
            'check_out': datetime(2026, 10, 18, 17),
        })
        line = self.env['bambus.attendance.day.review'].create({
            'date': '2026-10-18', 'employee_id': self.employee.id, 'contract_id': self.contract.id,
            'overtime_state': 'approved', 'overtime_hours': 8, 'overtime_amount': 250,
            'fine_state': 'approved', 'fine_hours': 0.1, 'fine_amount': 10,
        })
        slip = self.slip()
        self.decide()
        row = self.row('2026-10-18')
        self.assertEqual(row['status'], 'present')
        self.assertTrue(row['paid_day_withheld'])
        self.assertEqual(attendance.worked_hours, 8)
        slip.action_compute_sheet()
        self.assertAlmostEqual(slip.total_regular_pay_amount, 12000 / 31)  # Monday only
        self.assertEqual((slip.total_overtime_amount, slip.total_fine_amount), (250, 10))
        self.assertEqual((line.overtime_amount, line.fine_amount), (250, 10))
        self.assertEqual(slip.weekend_worked, 1)
        self.assertEqual(slip.withheld_weekly_off_worked_days, 1)
        weekend = slip.worked_days_line_ids.filtered(lambda row: row.code == 'WEEKEND')
        self.assertEqual((weekend.number_of_days, weekend.number_of_hours), (0, 8))
        self.assertEqual(sum(slip.worked_days_line_ids.mapped('number_of_days')), 1)
        # Detection/recalculation must not undo the decision.
        self.env['hr.attendance.overtime'].bambus_recompute_range(
            self.employee.ids, fields.Date.to_date('2026-10-18'), fields.Date.to_date('2026-10-19'))
        self.assertTrue(self.employee._is_paid_day_withheld('2026-10-18', 'weekly_off'))
        self.decide(action='restore')
        slip.action_compute_sheet()
        self.assertAlmostEqual(slip.total_regular_pay_amount, 2 * 12000 / 31)
        self.assertEqual(slip.withheld_weekly_off_worked_days, 0)
        self.assertEqual(sum(slip.worked_days_line_ids.mapped('number_of_days')), 2)

    def test_worked_withheld_holiday_has_hours_but_no_paid_day(self):
        self.env['hr.attendance'].create({'employee_id': self.employee.id,
            'check_in': '2026-10-19 09:00:00', 'check_out': '2026-10-19 17:00:00'})
        self.decide('2026-10-19', 'public_holiday')
        slip = self.slip()
        slip.action_compute_sheet()
        holiday = slip.worked_days_line_ids.filtered(lambda row: row.code == 'HOLIDAYS')
        self.assertEqual((holiday.number_of_days, holiday.number_of_hours), (0, 8))
        self.assertEqual((slip.holiday_worked, slip.withheld_public_holiday_worked_days), (1, 1))
        self.assertEqual(sum(slip.worked_days_line_ids.mapped('number_of_days')), 1)
        self.decide('2026-10-19', 'public_holiday', 'restore')
        slip.action_compute_sheet()
        self.assertEqual(sum(slip.worked_days_line_ids.mapped('number_of_days')), 2)

    def test_regular_pay_withholding_preserves_punches_and_other_pay(self):
        self.officer.groups_id |= self.env.ref('hr_attendance.group_hr_attendance_officer')
        self.employee.attendance_manager_id = self.officer
        day = '2026-12-05'
        self.contract.write({'wage': 8000, 'date_start': '2026-12-01', 'date_end': '2026-12-31'})
        self.template.partial_attendance_salary_treatment = 'fine_only'
        self.env['resource.calendar.leaves'].create({
            'name': 'December holiday', 'calendar_id': self.calendar.id,
            'date_from': '2026-12-03 00:00:00', 'date_to': '2026-12-03 23:59:59',
        })
        punch = self.env['hr.attendance'].create({
            'employee_id': self.employee.id,
            'check_in': f'{day} 09:45:24', 'check_out': f'{day} 11:45:24',
        })
        slip = self.slip()
        slip.write({'date_from': '2026-12-01', 'date_to': '2026-12-06'})
        before = (punch.check_in, punch.check_out, punch.worked_hours)
        with self.assertRaises(UserError):
            self.decide(day, 'regular')
        self.sheet_model.update_dashboard_attendance(self.employee.id, day, {'status': 'absent'})
        card = self.row(day)
        self.assertEqual((card['status'], card['worked_hours'], card['paid_day_kind']), ('absent', 2, 'regular'))
        slip.action_compute_sheet()
        self.assertEqual((slip._get_saved_payable_days(), slip.total_worked_hours_excl_ot), (3, 2))
        self.assertAlmostEqual(slip.total_regular_pay_amount, 8000 * 3 / 31)
        self.assert_attendance_export(slip, day, worked_hours=2, withheld=False)

        self.decide(day, 'regular', reason='')
        self.assertFalse(self.employee._get_paid_day_decision(day, 'regular').reason)
        with self.assertRaises(UserError):
            self.decide(day, 'regular')
        slip.action_compute_sheet()
        self.assertEqual((slip._get_saved_payable_days(), slip.total_worked_hours_excl_ot), (2, 0))
        self.assertAlmostEqual(slip.total_regular_pay_amount, 8000 * 2 / 31)
        self.assert_attendance_export(slip, day, worked_hours=2, withheld=True)
        self.assertEqual((slip.paid_weekly_off_days, slip.paid_public_holiday_days), (1, 1))
        self.assertEqual((punch.check_in, punch.check_out, punch.worked_hours), before)
        card = self.row(day)
        self.assertTrue(card['paid_day_withheld'])
        self.assertIn('Normal Day Pay Withheld', [log['label'] for log in card['logs']])
        self.decide(day, 'regular', 'restore')
        slip.action_compute_sheet()
        self.assertEqual((slip._get_saved_payable_days(), slip.total_worked_hours_excl_ot), (3, 2))
        self.assertIn('Normal Day Pay Restored', [log['label'] for log in self.row(day)['logs']])
        self.assert_attendance_export(slip, day, worked_hours=2, withheld=False)

    def assert_attendance_export(self, slip, day, worked_hours, withheld):
        if 'report.attendance_custom_report.attendance_xlsx' not in self.env:
            return
        report = self.env['report.attendance_custom_report.attendance_xlsx']
        period = SimpleNamespace(date_start=slip.date_from, date_end=slip.date_to)
        totals = report._totals_for_emp(self.employee, period)
        normal = slip.worked_days_line_ids.filtered(lambda row: row.code == 'DAYSWORKED')
        detail = totals['daily'][fields.Date.to_date(day)]
        self.assertEqual(totals['regular_worked_days'], sum(normal.mapped('number_of_days')))
        self.assertEqual((detail['worked'], detail['regular_pay_withheld']), (worked_hours, withheld))
        if withheld:
            self.assertTrue(detail['is_absent'])
            self.assertEqual((detail['day_fraction'], detail['base_hours']), (0, 0))

    def test_withholding_regular_daily_pay_uses_actual_worked_day_rows(self):
        self.officer.groups_id |= self.env.ref('hr_attendance.group_hr_attendance_officer')
        self.employee.attendance_manager_id = self.officer
        day = '2026-10-17'
        self.template.write({'monthly_paid_public_holiday': False, 'weekly_off_overtime_policy': 'disabled'})
        self.contract.write({'wage_type': 'daily', 'daily_wage': 885})
        self.env['hr.attendance'].create({
            'employee_id': self.employee.id, 'check_in': f'{day} 09:00:00', 'check_out': f'{day} 17:00:00',
        })
        self.sheet_model.update_dashboard_attendance(self.employee.id, day, {'status': 'absent'})
        self.decide(day, 'regular')
        slip = self.slip()
        slip.write({'date_from': day, 'date_to': day})
        slip.action_compute_sheet()
        self.assertEqual((slip._get_saved_payable_days(), slip.total_worked_hours_excl_ot, slip.total_regular_pay_amount), (0, 0, 0))
        self.assertEqual(slip.worked_days_line_ids.code, 'DAYSWORKED')
        self.assert_attendance_export(slip, day, worked_hours=8, withheld=True)

    def test_deleted_last_punch_removes_live_approved_fine_on_absent_card(self):
        day = '2026-10-17'
        self.template.write({'late_enabled': False, 'early_exit_enabled': False, 'break_enabled': False})
        punch = self.env['hr.attendance'].create({
            'employee_id': self.employee.id, 'check_in': f'{day} 09:00:00', 'check_out': f'{day} 11:00:00',
        })
        self.sheet_model.update_dashboard_attendance(self.employee.id, day, {'status': 'absent'})
        line = self.sheet_model._day_review(self.employee, day)
        fine = {'fine_state': 'approved', 'fine_hours': 6.25, 'fine_amount': 100}
        line.write(fine)
        self.assertEqual(self.row(day)['fine_hours'], 6.25)

        punch.unlink()
        card = self.row(day)
        self.assertEqual((card['status'], card['has_attendance'], card['fine_hours']), ('absent', False, 0))
        self.assertNotEqual(card['fine_review_state'], 'approved')
        self.assertTrue(line.fine_re_review_required)
        audit = self.env['bambus.hr.attendance.time.audit'].search([
            ('employee_id', '=', self.employee.id), ('date', '=', day), ('adjustment_type', '=', 'fine'),
        ], limit=1)
        self.assertEqual(audit.previous_review['amount'], 100)

        # An older empty absence can still have an approved snapshot.
        line.write(fine)
        data = self.sheet_model.get_attendance_dashboard(day)
        self.assertEqual(data['metrics']['fine'], 0)
        self.assertEqual(self.row(day)['fine_review_state'], 'draft')
        slip = self.slip()
        slip.write({'date_from': day, 'date_to': day})
        slip.action_compute_sheet()
        self.assertEqual((slip.total_fine_hours, slip.total_fine_amount), (0, 0))
        if 'report.attendance_custom_report.attendance_xlsx' in self.env:
            report = self.env['report.attendance_custom_report.attendance_xlsx']
            period = SimpleNamespace(date_start=slip.date_from, date_end=slip.date_to)
            totals = report._totals_for_emp(self.employee, period)
            self.assertEqual((totals['total_fine_hours'], totals['total_fine_amount']), (0, 0))
        self.assertEqual(line.fine_amount, 100)

    def test_daily_public_holidays_credit_and_withhold_one_day_at_the_daily_rate(self):
        self.contract.write({'wage_type': 'daily', 'daily_wage': 885})
        for day in ('2026-10-17', '2026-10-20'):
            self.env['resource.calendar.leaves'].create({
                'name': 'Additional paid holiday', 'calendar_id': self.calendar.id,
                'date_from': f'{day} 00:00:00', 'date_to': f'{day} 23:59:59',
            })
        other_company = self.env['res.company'].create({'name': 'Other holiday company'})
        self.env['resource.calendar.leaves'].with_company(other_company).create({
            'name': 'Other company holiday',
            'date_from': '2026-10-21 00:00:00', 'date_to': '2026-10-21 23:59:59',
        })
        slip = self.slip()
        slip.write({'date_from': '2026-10-17', 'date_to': '2026-10-21'})
        slip.action_compute_sheet()
        credit = slip.worked_days_line_ids.filtered(lambda row: row.code == 'PAID_PUBLIC_HOLIDAY')
        self.assertEqual((credit.number_of_days, credit.number_of_hours), (3, 0))
        self.assertEqual((slip._get_saved_payable_days(), slip.total_regular_pay_amount), (3, 2655))
        self.assertEqual(self.row('2026-10-19')['status'], 'paid_public_holiday')
        self.assertEqual(self.row('2026-10-21')['status'], 'not_marked')
        self.assertEqual(self.row('2026-10-18')['status'], 'not_marked')
        self.decide('2026-10-19', 'public_holiday')
        slip.action_compute_sheet()
        self.assertEqual(self.row('2026-10-19')['status'], 'unpaid_public_holiday')
        self.assertEqual((slip._get_saved_payable_days(), slip.total_regular_pay_amount), (2, 1770))
        self.decide('2026-10-19', 'public_holiday', 'restore')
        slip.action_compute_sheet()
        self.assertEqual((slip._get_saved_payable_days(), slip.total_regular_pay_amount), (3, 2655))

    def test_withheld_work_without_ot_policy_does_not_fall_back_to_calendar_days(self):
        self.template.write({'overtime_enabled': False, 'weekly_off_overtime_policy': 'disabled',
                             'monthly_paid_public_holiday': False})
        self.env['hr.attendance'].create({'employee_id': self.employee.id,
            'check_in': '2026-10-18 09:00:00', 'check_out': '2026-10-18 17:00:00'})
        self.decide()
        slip = self.slip()
        slip.action_compute_sheet()
        self.assertEqual(slip.total_regular_pay_amount, 0)
        self.assertEqual(sum(slip.worked_days_line_ids.mapped('number_of_days')), 0)
        self.assertEqual(slip.weekend_worked, 1)

    def test_restore_obeys_current_template_overlap_and_contract(self):
        self.template.weekly_off_monday = True
        with self.assertRaises(UserError):
            self.decide('2026-10-19', 'weekly_off')
        self.decide('2026-10-19', 'public_holiday')
        self.template.monthly_paid_public_holiday = False
        self.decide('2026-10-19', 'public_holiday', 'restore')
        self.assertEqual(self.row('2026-10-19')['status'], 'not_marked')
        self.assertFalse(self.employee._is_paid_attendance_public_holiday('2026-10-19', self.contract))
        for day in ['2026-10-20', '2026-11-01']:
            with self.assertRaises(UserError):
                self.decide(day)
        for basis in ['daily', 'hourly']:
            self.contract.wage_type = basis
            with self.assertRaises(UserError):
                self.decide()

    def test_reason_permissions_company_scope_and_append_only_history(self):
        for day, kind in [('2026-10-18', 'weekly_off'), ('2026-10-19', 'public_holiday')]:
            self.decide(day, kind, reason='   ')
            self.assertFalse(self.employee._get_paid_day_decision(day, kind).reason)
            self.decide(day, kind, 'restore')
        self.decide()
        with self.assertRaises(ValidationError):
            self.decide(action='restore', reason='   ')
        self.decide(action='restore')
        with self.assertRaises(UserError):
            self.sheet_model.with_user(self.basic_user).set_dashboard_paid_day(
                self.employee.id, '2026-10-18', 'weekly_off', 'withhold', 'Not HR')
        company = self.env['res.company'].create({'name': 'Other withholding company'})
        other = self.env['hr.employee'].create({'name': 'Other employee', 'company_id': company.id})
        with self.assertRaises(AccessError):
            self.sheet_model.with_user(self.officer).set_dashboard_paid_day(
                other.id, '2026-10-18', 'weekly_off', 'withhold', 'Wrong company')
        self.decide()
        decision = self.employee._get_paid_day_decision('2026-10-18', 'weekly_off').with_user(self.officer)
        with self.assertRaises(AccessError):
            decision.write({'reason': 'Tamper'})
        with self.assertRaises(AccessError):
            decision.unlink()
        with self.assertRaises(AccessError):
            self.env['bambus.attendance.paid.day.decision'].with_user(self.officer).create({
                'employee_id': self.employee.id, 'date': '2026-10-20', 'kind': 'weekly_off',
                'action': 'restore', 'reason': 'Bypass', 'actor_id': self.officer.id})
        with self.assertRaises(UserError):
            self.decide()

    def test_withholding_does_not_rewrite_finalized_salary_lines(self):
        self.env['hr.salary.rule']._bambus_use_automation_amounts()
        structure = self.env['hr.payroll.structure'].create({
            'name': 'Withholding salary structure', 'code': 'WITHHOLD_TEST', 'parent_id': False,
            'rule_ids': [(6, 0, [self.env.ref('hr_payroll_community.hr_rule_basic').id,
                                self.env.ref('hr_payroll_community.hr_rule_net').id])],
        })
        slip = self.slip()
        slip.struct_id = structure
        slip.action_compute_sheet()
        basic = slip.line_ids.filtered(lambda line: line.code == 'BASIC')
        self.assertAlmostEqual(basic.total, 2 * 12000 / 31, places=2)
        saved = [(line.id, line.total) for line in slip.line_ids]
        slip.state = 'done'
        self.decide()
        self.assertEqual([(line.id, line.total) for line in slip.line_ids], saved)
        self.decide(action='restore')
        self.assertEqual([(line.id, line.total) for line in slip.line_ids], saved)
