from lxml import html

from odoo.tests.common import TransactionCase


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
