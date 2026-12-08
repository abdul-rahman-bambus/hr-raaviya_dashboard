from datetime import date
from unittest.mock import patch
from types import SimpleNamespace
from zipfile import ZipFile
from io import BytesIO

from lxml import html

from odoo import Command, fields
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install")
class TestEmployeePayslip(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.employee = cls.env['hr.employee'].create({'name': 'Employee Payslip Fixture'})
        cls.categories = {
            code: cls.env.ref(f'hr_payroll_community.{code}')
            for code in ('BASIC', 'ALW', 'DED', 'GROSS', 'NET')
        }
        cls.structure = cls.env['hr.payroll.structure'].create({
            'name': 'Employee payslip fixture', 'code': 'EMPLOYEE_PDF_TEST',
        })
        cls.rules = {}
        for code, name, category in [
            ('BASIC_MONTHLY', 'Monthly Basic Salary', 'BASIC'),
            ('BASIC_DAILY', 'Daily Wage', 'BASIC'),
            ('BASIC_HOURLY', 'Hourly Pay', 'BASIC'),
            ('LF', 'Late / Attendance Fine', 'DED'),
            ('OT', 'Overtime', 'ALW'),
            ('GROSS', 'Gross', 'GROSS'),
            ('NET', 'Net Salary', 'NET'),
        ]:
            cls.rules[code] = cls.env['hr.salary.rule'].create({
                'name': name, 'code': code, 'category_id': cls.categories[category].id,
            })

    def slip(self, basis):
        contract = self.env['hr.contract'].create({
            'name': f'Fixture {basis}', 'employee_id': self.employee.id,
            'wage_type': basis, 'wage': 18000, 'daily_wage': 885, 'hourly_rate': 53,
            'date_start': '2026-11-01', 'struct_id': self.structure.id,
        })
        return self.env['hr.payslip'].create({
            'employee_id': self.employee.id, 'contract_id': contract.id,
            'struct_id': self.structure.id, 'name': 'November fixture',
            'date_from': '2026-11-01', 'date_to': '2026-11-30',
        })

    def save_lines(self, slip, amounts):
        self.env['hr.payslip.line'].create([
            {'slip_id': slip.id, 'salary_rule_id': self.rules[code].id,
             'category_id': self.rules[code].category_id.id, 'name': self.rules[code].name,
             'code': code, 'amount': amount, 'appears_on_payslip': True}
            for code, amount in amounts.items()
        ])

    def test_existing_print_action_renders_three_wage_bases_from_saved_data(self):
        slips = self.env['hr.payslip']
        for basis, days, hours, gross, fine in (
            ('monthly', 28, 196, 16800, 50),
            ('daily', 24, 168, 21240, -70),
            ('hourly', 20, 88.25, 4677.25, 0),
        ):
            slip = self.slip(basis)
            slip.write({'total_worker_days': days, 'total_worker_hours': hours})
            self.env['hr.payslip.worked.days'].create({
                'payslip_id': slip.id, 'contract_id': slip.contract_id.id, 'code': 'DAYSWORKED',
                'name': 'Normal Working Days', 'number_of_days': days, 'number_of_hours': hours,
            })
            self.save_lines(slip, {
                f'BASIC_{basis.upper()}': gross, 'LF': fine, 'OT': 0,
                'GROSS': gross, 'NET': gross - abs(fine),
            })
            self.assertEqual(slip._employee_payslip_print_data()['payable_days'], days)
            slips |= slip

        saved_lines = slips.line_ids.read(['amount', 'total', 'write_date'])
        report = self.env.ref('hr_payroll_community.hr_payslip_report_action')
        rendered, _format = report._render_qweb_html(report.report_name, slips.ids)
        pages = html.fromstring(rendered).xpath("//div[contains(@class, 'employee-payslip')]")
        self.assertEqual(len(pages), 3)
        for page, label in zip(pages, ('Monthly salary', 'Daily rate', 'Hourly rate')):
            rendered_text = ' '.join(page.text_content().split())
            self.assertIn(label, rendered_text)
            self.assertIn('Payable days', rendered_text)
            self.assertEqual(rendered_text.count('Net payable'), 1)
            self.assertNotIn('Contribution Register', rendered_text)
            self.assertNotIn('BASIC_', rendered_text)
            self.assertNotIn('Overtime', rendered_text)
        self.assertIn('88:15', pages[2].text_content())
        self.assertEqual(slips.line_ids.read(['amount', 'total', 'write_date']), saved_lines)
        self.assertEqual(slips.mapped('state'), ['draft'] * 3)
        self.assertEqual(slips[0]._employee_payslip_print_data()['deductions'], [
            ('Late / Attendance Fine', 50),
        ])
        self.assertEqual(slips[1]._employee_payslip_print_data()['deductions'], [
            ('Late / Attendance Fine', 70),
        ])

    def test_uncomputed_and_credit_notes_keep_saved_amount_semantics(self):
        slip = self.slip('monthly')
        self.assertIsNone(slip._employee_payslip_print_data()['net'])
        slip.credit_note = True
        self.save_lines(slip, {'BASIC_MONTHLY': 600, 'LF': -20, 'GROSS': 600, 'NET': 580})
        summary = slip._employee_payslip_print_data()
        self.assertEqual((summary['gross'], summary['total_deductions'], summary['net']), (-600, -20, -580))

    def test_printed_absences_and_leave_keep_saved_pay_unchanged(self):
        slip = self.slip('daily')
        slip.write({'date_from': '2026-11-02', 'date_to': '2026-11-09'})
        calendar = self.env['resource.calendar'].create({
            'name': 'Payslip absence fixture', 'tz': 'UTC',
            'attendance_ids': [
                Command.create({'name': period, 'dayofweek': str(weekday),
                                'day_period': period, 'hour_from': start, 'hour_to': end})
                for weekday in range(5)
                for period, start, end in (('morning', 9, 13), ('afternoon', 13, 17))
            ],
        })
        slip.contract_id.resource_calendar_id = calendar
        self.employee.resource_calendar_id = calendar
        self.env['hr.attendance'].create([
            {'employee_id': self.employee.id, 'check_in': '2026-11-02 09:00:00',
             'check_out': '2026-11-02 11:00:00'},
            {'employee_id': self.employee.id, 'check_in': '2026-11-09 09:00:00'},
        ])
        self.env['resource.calendar.leaves'].create({
            'name': 'Payslip fixture public holiday', 'calendar_id': calendar.id,
            'company_id': slip.company_id.id,
            'date_from': '2026-11-05 00:00:00', 'date_to': '2026-11-06 00:00:00',
        })
        for code, name, is_unpaid, leave_date, days in (
            ('PDF_PAID', 'Annual Leave', False, '2026-11-04', 0.5),
            ('PDF_UNPAID', 'Personal Leave', True, '2026-11-06', 1),
        ):
            leave_type = self.env['hr.leave.type'].create({
                'name': name, 'code': code, 'unpaid': is_unpaid,
                'requires_allocation': 'no', 'leave_validation_type': 'no_validation',
                'request_unit': 'half_day' if days == 0.5 else 'day',
            })
            leave = self.env['hr.leave'].create({
                'employee_id': self.employee.id, 'holiday_status_id': leave_type.id,
                'request_date_from': leave_date, 'request_date_to': leave_date,
                'request_unit_half': days == 0.5,
            })
            self.assertEqual(leave.state, 'validate')
            self.env['hr.payslip.worked.days'].create({
                'payslip_id': slip.id, 'contract_id': slip.contract_id.id, 'code': code,
                'name': name, 'number_of_days': days, 'number_of_hours': days * 8,
            })
        self.save_lines(slip, {'BASIC_DAILY': 442.5, 'GROSS': 442.5, 'NET': 442.5})

        with patch.object(fields.Date, 'context_today', return_value=date(2026, 11, 10)):
            self.assertEqual(slip._get_printed_absence_days(), 1.5)
            if 'bambus.attendance.day.review' in self.env:
                self.env['bambus.attendance.day.review'].create({
                    'employee_id': self.employee.id, 'company_id': slip.company_id.id,
                    'date': '2026-11-02', 'status': 'absent', 'attendance_status_manual': True,
                })
                self.assertEqual(slip._get_printed_absence_days(), 2.5)
            report = self.env.ref('hr_payroll_community.hr_payslip_report_action')
            rendered, _format = report._render_qweb_html(report.report_name, slip.ids)
        document = html.fromstring(rendered)
        self.assertEqual(document.xpath("//td[normalize-space()='Absent days']/text()"), ['Absent days'])
        report_text = ' '.join(document.text_content().split())
        self.assertNotIn('Current attendance', report_text)
        self.assertIn('Annual Leave · Paid leave', report_text)
        self.assertIn('Personal Leave · Unpaid leave', report_text)
        self.assertEqual(slip._get_saved_payable_days(), 0.5)
        self.assertEqual(slip.net_pay, 442.5)

    def test_monthly_print_and_excel_agree_on_absences_and_withholding(self):
        if 'bambus.attendance.paid.day.decision' not in self.env:
            self.skipTest('The withholding module is needed for this test.')
        slip = self.slip('monthly')
        calendar = self.env['resource.calendar'].create({
            'name': 'Monthly schedule fixture', 'tz': 'UTC',
            'attendance_ids': [
                Command.create({'name': 'Work', 'dayofweek': str(day), 'day_period': 'morning',
                                'hour_from': 9, 'hour_to': 17}) for day in range(6)
            ],
        })
        slip.contract_id.resource_calendar_id = calendar
        self.employee.resource_calendar_id = calendar
        self.env['hr.attendance'].create([
            {'employee_id': self.employee.id, 'check_in': f'2026-11-{day:02d} 09:00:00',
             'check_out': f'2026-11-{day:02d} 17:00:00'} for day in (2, 3, 4, 5, 10, 11, 12, 13, 14)
        ])
        self.env['resource.calendar.leaves'].create([
            {'name': 'Holiday fixture', 'calendar_id': calendar.id, 'company_id': slip.company_id.id,
             'date_from': f'2026-11-{day:02d} 00:00:00', 'date_to': f'2026-11-{day:02d} 23:59:59'}
            for day in (6, 7, 9)
        ])
        self.env['hr.payslip.worked.days'].create([
            {'payslip_id': slip.id, 'contract_id': slip.contract_id.id,
             'code': code, 'name': name, 'number_of_days': days}
            for code, name, days in (
                ('DAYSWORKED', 'Normal Working Days', 9), ('PAID_WEEKLY_OFF', 'Paid Weekly Off Credit', 3),
                ('PAID_PUBLIC_HOLIDAY', 'Paid Public Holiday Credit', 3),
            )
        ])
        decisions = self.env['bambus.attendance.paid.day.decision']
        base = {'employee_id': self.employee.id, 'actor_id': self.env.uid}
        decisions.create([
            {**base, 'date': '2026-11-22', 'kind': 'weekly_off', 'action': 'withhold', 'reason': 'HR decision'},
            {**base, 'date': '2026-11-29', 'kind': 'weekly_off', 'action': 'withhold'},
        ])
        self.save_lines(slip, {'BASIC_MONTHLY': 20000, 'GROSS': 20000, 'NET': 20000})

        with patch.object(fields.Date, 'context_today', return_value=date(2026, 12, 1)):
            summary = slip._employee_payslip_print_data()
            self.assertEqual((summary['payable_days'], summary['absence_days']), (15, 15))
            self.assertEqual(summary['net'], 20000)
            report = self.env.ref('hr_payroll_community.hr_payslip_report_action')
            rendered, _format = report._render_qweb_html(report.report_name, slip.ids)
            document = html.fromstring(rendered)
            self.assertEqual(document.xpath(
                "//td[normalize-space()='Absent days']/following-sibling::td[1]/span/text()"
            ), ['15.00'])
            self.assertNotIn('Withheld weekly offs', document.text_content())
            self.assertNotIn('Withheld public holidays', document.text_content())
            self.assertNotIn('Other days without day credit', document.text_content())
            if 'report.attendance_custom_report.attendance_xlsx' in self.env:
                xlsx = self.env['report.attendance_custom_report.attendance_xlsx']
                period = SimpleNamespace(date_start=slip.date_from, date_end=slip.date_to)
                totals = xlsx._totals_for_emp(self.employee, period)
                self.assertEqual((len(totals['daily']), totals['absent_days']), (30, 15))
                self.assertEqual(totals['daily'][date(2026, 11, 22)]['note'], 'Withheld weekly off · HR decision')
                self.assertEqual(totals['daily'][date(2026, 11, 29)]['note'], 'Withheld weekly off')
                action = self.env.ref('attendance_custom_report.action_attendance_xlsx')
                for report_type in ('attendance', 'monthly'):
                    wizard = self.env['attendance.report.wizard'].create({
                        'date_start': slip.date_from, 'date_end': slip.date_to,
                        'employee_ids': [Command.set(self.employee.ids)], 'report_type': report_type,
                    })
                    content, _format = action._render_xlsx(action.report_name, wizard.ids, data={})
                    with ZipFile(BytesIO(content)) as archive:
                        self.assertIn('Withheld weekly off · HR decision'.encode(), archive.read('xl/sharedStrings.xml'))


            decisions.create({
                **base, 'date': '2026-11-22', 'kind': 'weekly_off', 'action': 'restore', 'reason': 'Restored',
            })
            self.assertEqual(slip._get_printed_absence_days(), 14)
            decisions.create({
                **base, 'date': '2026-11-09', 'kind': 'public_holiday', 'action': 'withhold', 'reason': 'HR decision',
            })
            self.assertEqual(slip._get_printed_absence_days(), 15)
            if 'report.attendance_custom_report.attendance_xlsx' in self.env:
                daily = xlsx._compute_employee_daily(self.employee, period, contract=slip.contract_id)
                self.assertFalse(daily[date(2026, 11, 22)]['note'].startswith('Withheld'))
                self.assertEqual(daily[date(2026, 11, 9)]['note'], 'Withheld public holiday · HR decision')
                self.assertEqual(sum(info['absence_days'] for info in daily.values()), 15)
