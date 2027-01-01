"""Fixed 30-day monthly basic proration and attendance adjustment rates."""
from calendar import monthrange
from datetime import date, datetime, time, timedelta

from odoo import fields
from odoo.tests.common import TransactionCase
from odoo.addons.bambus_hr_attendance_ot_fine.monthly_basic import monthly_basic_amount


class TestCalendarMonthRates(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.calendar = cls.env['resource.calendar'].create({
            'name': 'Calendar-month 8h schedule', 'tz': 'UTC',
            'attendance_ids': [(5, 0, 0)] + [(0, 0, {
                'name': 'Work', 'dayofweek': str(day), 'day_period': 'morning',
                'hour_from': 9, 'hour_to': 17,
            }) for day in range(6)],
        })
        cls.template = cls.env['bambus.attendance.automation.template'].create({
            'name': 'Calendar-month rules', 'weekly_off_source': 'weekdays',
            'weekly_off_sunday': True, 'monthly_paid_weekly_off': True,
            'monthly_paid_public_holiday': True, 'full_day_basis': 'fixed',
            'full_day_hours': 8, 'half_day_hours': 4, 'late_grace_minutes': 5,
            'early_exit_enabled': False, 'break_enabled': False,
            'weekly_off_overtime_policy': 'all', 'overtime_rate_policy': 'salary_multiplier',
            'overtime_calculation_type': 'salary_1_5', 'fine_calculation_type': 'salary_minute',
        })
        cls.env['hr.salary.rule']._bambus_use_automation_amounts()
        cls.structure = cls.env['hr.payroll.structure'].create({
            'name': 'Calendar-month payroll', 'code': 'CAL_MONTH_TEST', 'parent_id': False,
            'rule_ids': [(6, 0, [cls.env.ref(ref).id for ref in (
                'hr_payroll_community.hr_rule_basic', 'hr_payroll_community.hr_rule_taxable',
                'hr_payroll_community.hr_rule_net')])],
        })

        for code, category, expression in (
            ('OT', 'ALW', 'payslip.total_overtime_amount'),
            ('PH', 'ALW', 'payslip.total_public_holiday_amount'),
            ('LF', 'DED', '-payslip.total_fine_amount'),
        ):
            cls.structure.rule_ids |= cls.env['hr.salary.rule'].create({
                'name': 'Calendar-month ' + code, 'code': code, 'sequence': 35,
                'category_id': cls.env.ref('hr_payroll_community.' + category).id,
                'condition_select': 'none', 'amount_select': 'code',
                'amount_python_compute': 'result = ' + expression,
            })

    def worker(self, basis='monthly', start='2023-01-01', end=False, calendar=None):
        calendar = calendar if calendar is not None else self.calendar
        employee = self.env['hr.employee'].create({
            'name': 'Calendar-month ' + basis, 'resource_calendar_id': calendar.id,
            'attendance_automation_template_id': self.template.id,
        })
        contract = self.env['hr.contract'].create({
            'name': 'Calendar-month contract', 'employee_id': employee.id,
            'resource_calendar_id': calendar.id, 'date_start': start, 'date_end': end,
            'wage_type': basis, 'wage': 12000, 'daily_wage': 100, 'hourly_rate': 50,
            'hourly_wage_hour_limit': 0, 'struct_id': self.structure.id,
        })
        return employee, contract

    def punches(self, employee, start, end, excluded=()):
        start, end = fields.Date.to_date(start), fields.Date.to_date(end)
        dates = (start + timedelta(days=i) for i in range((end - start).days + 1))
        return self.env['hr.attendance'].create([{
            'employee_id': employee.id, 'check_in': datetime.combine(day, time(9)),
            'check_out': datetime.combine(day, time(17)),
        } for day in dates if day.weekday() != 6 and day not in excluded])

    def slip(self, employee, contract, start, end):
        slip = self.env['hr.payslip'].create({
            'employee_id': employee.id, 'contract_id': contract.id,
            'struct_id': self.structure.id, 'date_from': start, 'date_to': end,
        })
        slip.action_compute_sheet()
        return slip

    def line(self, employee, contract, day):
        line = self.env['bambus.attendance.day.review'].create({
            'date': day, 'employee_id': employee.id, 'contract_id': contract.id})
        line._compute_day_data()
        return line

    def test_full_28_29_30_31_day_months_pay_exact_monthly_wage(self):
        for year, month in ((2023, 2), (2024, 2), (2026, 4), (2026, 7)):
            with self.subTest(year=year, month=month):
                start = date(year, month, 1)
                end = date(year, month, monthrange(year, month)[1])
                employee, contract = self.worker()
                self.punches(employee, start, end)
                slip = self.slip(employee, contract, start, end)
                self.assertAlmostEqual(slip.total_regular_pay_amount, 12000, places=2)
                self.assertAlmostEqual(slip.basic_pay, 12000, places=2)
                self.assertAlmostEqual(slip.net_pay, 12000, places=2)
                self.assertEqual(sum(slip.worked_days_line_ids.mapped('number_of_days')), end.day)

    def test_partial_february_uses_30_day_basic_divisor(self):
        employee, contract = self.worker(start='2024-02-15', end='2024-02-29')
        self.punches(employee, '2024-02-15', '2024-02-29')
        slip = self.slip(employee, contract, '2024-02-01', '2024-02-29')
        self.assertAlmostEqual(slip.total_regular_pay_amount, 12000 * 15 / 30)
        self.assertAlmostEqual(slip.basic_pay, 12000 * 15 / 30, places=2)

    def test_december_basic_matches_30_day_payroll_example(self):
        employee, contract = self.worker()
        contract.wage = 18000
        self.punches(employee, '2026-12-01', '2026-12-13',
                     excluded={date(2026, 12, 1), date(2026, 12, 2)})
        self.env['hr.attendance'].create({
            'employee_id': employee.id, 'check_in': '2026-12-02 09:00:00',
            'check_out': '2026-12-02 13:00:00',
        })
        slip = self.slip(employee, contract, '2026-12-01', '2026-12-13')
        self.assertEqual(slip._get_saved_payable_days(), 11.5)
        self.assertEqual(slip.paid_weekly_off_days, 2)
        self.assertEqual(slip.paid_weekly_off_amount, 1200)
        self.assertEqual(slip.basic_pay, 6900)
        line = self.line(employee, contract, date(2026, 12, 2))
        fine = self.env['bambus.hr.fine.wizard'].new({
            'line_id': line.id, 'fine_hours': 265 / 60, 'calculation_type': 'salary_minute',
        })
        overtime = self.env['bambus.hr.overtime.wizard'].new({
            'line_id': line.id, 'overtime_hours': 2, 'calculation_type': 'salary_1_5',
        })
        self.assertEqual(fine.fine_amount, 331.25)
        self.assertEqual(overtime.overtime_amount, 225)

    def test_cross_month_partial_period_uses_30_day_basic_divisor(self):
        employee, contract = self.worker()
        self.punches(employee, '2024-01-30', '2024-02-02')
        slip = self.slip(employee, contract, '2024-01-30', '2024-02-02')
        self.assertAlmostEqual(slip.total_regular_pay_amount, 4 * 12000 / 30)

    def test_absence_paid_leave_and_unpaid_leave_apply_basic_proration(self):
        employee, contract = self.worker()
        excluded = date(2024, 2, 7)
        self.punches(employee, '2024-02-01', '2024-02-29', excluded={excluded})
        slip = self.slip(employee, contract, '2024-02-01', '2024-02-29')
        self.assertAlmostEqual(slip.total_regular_pay_amount, 12000 * 28 / 30)
        leave_type = self.env['hr.leave.type'].create({
            'name': 'Calendar-month paid leave', 'requires_allocation': 'no',
            'code': 'CAL_PAID_TEST'})
        leave = self.env['hr.leave'].create({
            'employee_id': employee.id, 'holiday_status_id': leave_type.id,
            'request_date_from': excluded, 'request_date_to': excluded})
        leave.action_approve()
        if leave.state != 'validate':
            leave.action_validate()
        slip.action_compute_sheet()
        self.assertAlmostEqual(slip.total_regular_pay_amount, 12000)
        leave_type.unpaid = True
        slip.action_compute_sheet()
        self.assertAlmostEqual(slip.total_regular_pay_amount, 12000 * 28 / 30)

    def test_special_day_basic_and_approval_rates_use_30_day_basis(self):
        # Use a Sunday in each target calendar month.
        for year, month, day in ((2023, 2, 5), (2024, 2, 4), (2026, 4, 5), (2026, 7, 5)):
            work_date = date(year, month, day)
            with self.subTest(date=work_date):
                employee, contract = self.worker()
                slip = self.slip(employee, contract, work_date, work_date)
                self.assertAlmostEqual(slip.paid_weekly_off_amount, 400)
                self.assertAlmostEqual(slip.total_regular_pay_amount, 400)
                self.env['resource.calendar.leaves'].create({
                    'name': 'Calendar-month holiday', 'calendar_id': self.calendar.id,
                    'date_from': datetime.combine(work_date, time.min),
                    'date_to': datetime.combine(work_date, time.max)})
                slip.action_compute_sheet()
                self.assertEqual(slip.paid_weekly_off_amount, 0)
                self.assertAlmostEqual(slip.paid_public_holiday_amount, 400)
                self.assertAlmostEqual(slip.total_regular_pay_amount, 400)
                line = self.line(employee, contract, work_date)
                wizard = self.env['bambus.hr.overtime.wizard'].new({
                    'line_id': line.id, 'overtime_hours': 8, 'calculation_type': 'salary_2'})
                self.assertAlmostEqual(wizard.overtime_amount, 800)

    def test_detected_fines_and_review_amounts_use_30_days_in_every_month(self):
        for work_date in (date(2023, 2, 6), date(2024, 2, 5), date(2026, 4, 6), date(2026, 7, 6)):
            with self.subTest(date=work_date):
                employee, contract = self.worker()
                attendance = self.env['hr.attendance'].create({
                    'employee_id': employee.id, 'check_in': datetime.combine(work_date, time(9, 10)),
                    'check_out': datetime.combine(work_date, time(17))})
                self.env['hr.attendance.overtime'].bambus_recompute_range(employee.ids, work_date, work_date)
                daily = 400
                expected_fine = daily * 5 / 480
                self.assertAlmostEqual(attendance.bambus_fine_hours, 5 / 60)
                self.assertAlmostEqual(attendance.bambus_fine_amount, contract.company_id.currency_id.round(expected_fine))
                line = self.line(employee, contract, work_date)
                fine = self.env['bambus.hr.fine.wizard'].new({
                    'line_id': line.id, 'fine_hours': 5 / 60, 'calculation_type': 'salary_minute'})
                self.assertAlmostEqual(fine.fine_amount, fine.currency_id.round(expected_fine))
                review = self.env['bambus.hr.attendance.review.wizard'].with_context(default_line_id=line.id).create({})
                self.assertAlmostEqual(sum(review.fine_line_ids.mapped('amount')), fine.currency_id.round(expected_fine))
                overtime = self.env['bambus.hr.overtime.wizard'].new({
                    'line_id': line.id, 'overtime_hours': 8, 'calculation_type': 'salary_1_5'})
                self.assertAlmostEqual(overtime.overtime_amount, overtime.currency_id.round(daily * 1.5))
                overtime.write({'calculation_type': 'fixed_hour', 'rate': 75})
                self.assertEqual(overtime.overtime_amount, 600)

    def test_review_switch_between_months_keeps_30_day_rate(self):
        employee, contract = self.worker()
        january = self.line(employee, contract, date(2024, 1, 31))
        february = self.line(employee, contract, date(2024, 2, 1))
        wizard = self.env['bambus.hr.overtime.wizard'].with_context(default_line_id=january.id).create({
            'line_id': january.id, 'overtime_hours': 8, 'calculation_type': 'salary_1'})
        self.assertAlmostEqual(wizard.overtime_amount, wizard.currency_id.round(12000 / 30))
        wizard.line_id = february
        self.assertAlmostEqual(wizard.overtime_amount, wizard.currency_id.round(12000 / 30))

    def test_local_attendance_date_determines_month_at_utc_boundary(self):
        calendar = self.calendar.copy({'name': 'Calendar-month Kolkata', 'tz': 'Asia/Kolkata'})
        employee, contract = self.worker(calendar=calendar)
        self.env['hr.attendance'].create({
            'employee_id': employee.id, 'check_in': '2024-02-29 20:00:00',
            'check_out': '2024-03-01 04:00:00'})
        slip = self.slip(employee, contract, '2024-03-01', '2024-03-01')
        self.assertAlmostEqual(slip.total_regular_pay_amount, 12000 / 30)

    def test_daily_and_hourly_contracts_keep_explicit_rates(self):
        for basis, expected in (('daily', 100), ('hourly', 400)):
            with self.subTest(basis=basis):
                employee, contract = self.worker(basis=basis)
                self.punches(employee, '2024-02-01', '2024-02-01')
                slip = self.slip(employee, contract, '2024-02-01', '2024-02-01')
                self.assertAlmostEqual(slip.total_regular_pay_amount, expected)
                self.assertAlmostEqual(slip.basic_pay, expected)

    def test_approved_adjustments_and_final_salary_lines_are_not_repriced(self):
        employee, contract = self.worker()
        work_date = date(2026, 7, 6)
        self.env['hr.attendance'].create({
            'employee_id': employee.id, 'check_in': datetime.combine(work_date, time(9, 10)),
            'check_out': datetime.combine(work_date, time(17))})
        line = self.line(employee, contract, work_date)
        fine = self.env['bambus.hr.fine.wizard'].with_context(default_line_id=line.id).create({
            'fine_hours': 5 / 60, 'calculation_type': 'salary_minute'})
        fine.action_save()
        overtime = self.env['bambus.hr.overtime.wizard'].with_context(default_line_id=line.id).create({
            'overtime_hours': 8, 'calculation_type': 'salary_1_5'})
        overtime.action_save()
        expected_ot = line.currency_id.round(12000 / 30 * 1.5)
        expected_fine = line.currency_id.round(12000 / 30 * 5 / 480)
        self.assertEqual((line.overtime_amount, line.fine_amount), (expected_ot, expected_fine))
        slip = self.slip(employee, contract, work_date, work_date)
        self.assertEqual(slip.line_ids.filtered(lambda row: row.code == 'OT').total, expected_ot)
        self.assertEqual(slip.line_ids.filtered(lambda row: row.code == 'LF').total, -expected_fine)
        slip.state = 'done'
        salary_lines = [(row.id, row.total) for row in slip.line_ids]
        contract.company_id.monthly_basic_pay_policy = 'fixed_30_deduction'
        contract.wage = 24000
        self.env['hr.attendance.overtime'].bambus_recompute_range(employee.ids, work_date, work_date)
        line.action_refresh()
        self.assertEqual((line.overtime_amount, line.fine_amount), (expected_ot, expected_fine))
        self.assertEqual([(row.id, row.total) for row in slip.line_ids], salary_lines)

    def test_configurable_basic_policy_preserves_punches_and_saved_salary(self):
        employee, contract = self.worker()
        start, end = date(2026, 7, 1), date(2026, 7, 31)
        punches = self.punches(employee, start, end, excluded={date(2026, 7, 6)})
        slip = self.slip(employee, contract, start, end)
        company = contract.company_id
        self.assertEqual(company.monthly_basic_pay_policy, 'legacy')
        self.assertAlmostEqual(slip.basic_pay, 12000, places=2)
        saved_days = slip._get_saved_payable_days()
        self.assertEqual(saved_days, 30)
        raw_punches = [(p.id, p.check_in, p.check_out, p.worked_hours) for p in punches]
        prior_lines = [(row.id, row.total) for row in slip.line_ids]

        company.monthly_basic_pay_policy = 'fixed_30_deduction'
        self.assertEqual([(row.id, row.total) for row in slip.line_ids], prior_lines)
        self.assertEqual([(p.id, p.check_in, p.check_out, p.worked_hours) for p in punches],
                         raw_punches)
        slip.action_compute_sheet()
        self.assertAlmostEqual(slip.basic_pay, 11600, places=2)
        self.assertEqual(slip._get_saved_payable_days(), saved_days)
        self.assertEqual(contract._get_monthly_daily_rate(), 400)

        company.monthly_basic_pay_policy = 'calendar'
        slip.action_compute_sheet()
        self.assertAlmostEqual(slip.basic_pay, 12000 * 30 / 31, places=2)
        self.assertEqual(slip._get_saved_payable_days(), saved_days)
        company.monthly_basic_pay_policy = 'exclude_weekly_offs'
        slip.action_compute_sheet()
        # Four Sundays are not salary units in this policy; one workday missed.
        self.assertAlmostEqual(slip.basic_pay, 12000 * 26 / 27, places=2)
        self.assertEqual(slip._get_saved_payable_days(), saved_days)

        slip.state = 'done'
        prior_lines = [(row.id, row.total) for row in slip.line_ids]
        company.monthly_basic_pay_policy = 'legacy'
        slip.action_compute_sheet()
        self.assertEqual([(row.id, row.total) for row in slip.line_ids], prior_lines)
        self.assertEqual([(p.id, p.check_in, p.check_out, p.worked_hours) for p in punches],
                         raw_punches)

    def test_fixed_30_deductions_all_month_lengths_and_partial_joiner(self):
        self.env.company.monthly_basic_pay_policy = 'fixed_30_deduction'
        for year, month in ((2023, 2), (2024, 2), (2026, 4), (2026, 7)):
            with self.subTest(year=year, month=month):
                start = date(year, month, 1)
                end = date(year, month, monthrange(year, month)[1])
                employee, contract = self.worker()
                missed = next(start + timedelta(days=i) for i in range(7)
                              if (start + timedelta(days=i)).weekday() != 6)
                self.punches(employee, start, end, excluded={missed})
                slip = self.slip(employee, contract, start, end)
                self.assertAlmostEqual(slip.basic_pay, 11600, places=2)
                self.punches(employee, missed, missed)
                slip.action_compute_sheet()
                self.assertAlmostEqual(slip.basic_pay, 12000, places=2)
        employee, contract = self.worker(start='2024-02-15', end='2024-02-29')
        self.punches(employee, '2024-02-15', '2024-02-29')
        slip = self.slip(employee, contract, '2024-02-01', '2024-02-29')
        self.assertAlmostEqual(slip.basic_pay, 6000, places=2)

    def test_new_policy_does_not_change_daily_or_hourly_rates(self):
        for policy in ('fixed_30_deduction', 'calendar', 'exclude_weekly_offs'):
            self.env.company.monthly_basic_pay_policy = policy
            for basis, expected in (('daily', 100), ('hourly', 400)):
                with self.subTest(policy=policy, basis=basis):
                    employee, contract = self.worker(basis=basis)
                    self.punches(employee, '2024-02-01', '2024-02-01')
                    slip = self.slip(employee, contract, '2024-02-01', '2024-02-01')
                    self.assertAlmostEqual(slip.basic_pay, expected, places=2)

    def test_monthly_policy_arithmetic_edge_cases(self):
        for days in (28, 29, 30, 31):
            for policy, paid, covered, expected in (
                ('fixed_30_deduction', days, days, 30000),
                ('fixed_30_deduction', days - 1, days, 29000),
                ('fixed_30_deduction', days - 0.5, days, 29500),
                ('fixed_30_deduction', 0, days, 0),
                ('fixed_30_deduction', 10, 10, 10000),
                ('calendar', days, days, 30000),
                ('calendar', days - 1, days, 30000 * (days - 1) / days),
            ):
                with self.subTest(days=days, policy=policy, paid=paid, covered=covered):
                    amount, rate = monthly_basic_amount(30000, policy, days, covered, paid)
                    self.assertAlmostEqual(amount, expected, places=2)
                    self.assertGreaterEqual(rate, 0)
        for paid, covered, scheduled, expected in (
            (26, 31, 27, 30000 * 26 / 27),
            (27, 31, 27, 30000),
            (7, 10, 27, 30000 * 7 / 27),
            (0, 31, 0, 0),
        ):
            amount, _rate = monthly_basic_amount(
                30000, 'exclude_weekly_offs', 31, covered, paid, scheduled
            )
            self.assertAlmostEqual(amount, expected, places=2)
