"""Acceptance checks for payroll/reports without any Attendance History model."""
from datetime import datetime
from unittest.mock import patch

from odoo import Command, fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('-at_install', 'post_install')
class TestIndependentAttendance(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.day = fields.Date.to_date('2026-10-22')
        cls.calendar = cls.env['resource.calendar'].create({
            'name': 'Independent Split Schedule', 'tz': 'UTC',
            'attendance_ids': [Command.clear()] + [Command.create({
                'name': period, 'dayofweek': str(day), 'day_period': period,
                'hour_from': start, 'hour_to': end})
                for day in range(6) for period, start, end in [
                    ('morning', 9.75, 14), ('afternoon', 14.75, 18.75)]],
        })
        cls.template = cls.env['bambus.attendance.automation.template'].create({
            'name': 'Independent Decisions', 'half_day_hours': 3,
            'full_day_basis': 'schedule', 'weekly_off_source': 'weekdays',
            'weekly_off_sunday': True, 'monthly_paid_weekly_off': False,
            'monthly_paid_public_holiday': False, 'late_enabled': False,
            'early_exit_enabled': False, 'break_enabled': False,
            'overtime_enabled': True, 'hourly_pay_enabled': True,
        })
        cls.service = cls.env['bambus.attendance.dashboard'].with_context(tz='UTC')
        rules = []
        for code, category, expression in [
            ('BASIC', 'BASIC', "payslip.total_worker_hours * contract.hourly_rate if contract.wage_type == 'hourly' else payslip.total_regular_pay_amount"),
            ('OT', 'ALW', 'payslip.total_overtime_amount'),
            ('LF', 'DED', '-payslip.total_fine_amount'),
            ('NET', 'NET', 'categories.BASIC + categories.ALW + categories.DED'),
        ]:
            rules.append(cls.env['hr.salary.rule'].create({'name': 'Independent '+code,
                'code': code, 'sequence': len(rules)*10+10,
                'category_id': cls.env.ref('hr_payroll_community.'+category).id,
                'amount_select': 'code', 'amount_python_compute': 'result = '+expression}))
        cls.structure = cls.env['hr.payroll.structure'].create({
            'name': 'Independent Structure', 'code': 'INDEPENDENT',
            'rule_ids': [Command.set([r.id for r in rules])]})

    def person(self, basis='daily'):
        employee = self.env['hr.employee'].create({'name': 'Independent '+basis,
            'company_id': self.env.company.id, 'resource_calendar_id': self.calendar.id,
            'attendance_automation_template_id': self.template.id})
        contract = self.env['hr.contract'].create({'name': 'Independent '+basis,
            'employee_id': employee.id, 'resource_calendar_id': self.calendar.id,
            'date_start': '2026-10-01', 'wage_type': basis, 'wage': 8000,
            'daily_wage': 885, 'hourly_rate': 53, 'struct_id': self.structure.id})
        return employee, contract

    def slip(self, employee, contract):
        slip = self.env['hr.payslip'].create({'name': 'Independent payroll',
            'employee_id': employee.id, 'contract_id': contract.id,
            'date_from': self.day, 'date_to': self.day, 'struct_id': self.structure.id})
        slip.action_compute_sheet()
        return slip

    def row(self, employee):
        return next(row for row in self.service.get_attendance_dashboard(str(self.day))[
            'daily_attendance'] if row['id'] == employee.id)

    def test_salary_hours_daily_fine_detection_and_review_agree(self):
        self.template.write({'late_enabled': True, 'late_grace_minutes': 5,
                             'fine_calculation_type': 'salary_minute'})
        employee, contract = self.person()
        punch = self.env['hr.attendance'].create({'employee_id': employee.id,
            'check_in': datetime(2026, 10, 22, 9, 51), 'check_out': datetime(2026, 10, 22, 14)})
        self.env['hr.attendance'].create({'employee_id': employee.id,
            'check_in': datetime(2026, 10, 22, 14, 45), 'check_out': datetime(2026, 10, 22, 18, 45)})
        for basis, denominator, expected in [('schedule', 8.25, 1.79), ('fixed', 8, 1.84)]:
            self.template.write({'salary_hours_basis': basis, 'salary_calculation_hours': 8})
            payload = self.service.get_dashboard_review(employee.id, self.day)
            wizard = self.env['bambus.hr.attendance.review.wizard'].browse(payload['wizard_id'])
            fine = wizard.fine_line_ids.filtered(lambda item: item.hours > 0)
            self.assertEqual(len(fine), 1)
            self.assertAlmostEqual(fine.hours, 1 / 60, places=5)
            self.assertAlmostEqual(payload['salary_per_minute'], 885 / denominator / 60, places=6)
            self.assertAlmostEqual(fine.amount, expected, places=2)
            self.assertAlmostEqual(sum(wizard.line_id._review_attendances().mapped('bambus_fine_amount')), expected, places=2)
        self.assertEqual(punch.check_in, datetime(2026, 10, 22, 9, 51))
        self.assertAlmostEqual(sum(wizard.line_id._review_attendances().mapped('worked_hours')), 8.15)

    def test_salary_hours_ot_multipliers_fixed_rates_and_hourly_contract(self):
        employee, contract = self.person()
        line = self.env['bambus.attendance.day.review'].create({
            'employee_id': employee.id, 'date': self.day, 'company_id': self.env.company.id})
        for basis, denominator in [('schedule', 8.25), ('fixed', 8)]:
            self.template.write({'salary_hours_basis': basis})
            for calculation, factor in [('salary_1', 1), ('salary_1_5', 1.5), ('salary_2', 2)]:
                wizard = self.env['bambus.hr.overtime.wizard'].new({
                    'line_id': line.id, 'overtime_hours': .5, 'calculation_type': calculation})
                self.assertAlmostEqual(wizard.overtime_amount, self.env.company.currency_id.round(.5 * 885 / denominator * factor))
            fixed = self.env['bambus.hr.overtime.wizard'].new({
                'line_id': line.id, 'overtime_hours': .5, 'calculation_type': 'fixed_hour', 'rate': 120})
            self.assertEqual(fixed.overtime_amount, 60)
        hourly, hourly_contract = self.person('hourly')
        hourly_line = self.env['bambus.attendance.day.review'].create({
            'employee_id': hourly.id, 'date': self.day, 'company_id': self.env.company.id})
        self.assertEqual(self.env['bambus.hr.overtime.wizard']._contract_rates(hourly_line)[1], 53)

    def test_salary_hours_schedule_varies_by_date_and_special_day_fallback(self):
        employee, contract = self.person()
        self.calendar.attendance_ids.filtered(lambda item: item.dayofweek == '4').unlink()
        self.env['resource.calendar.attendance'].create({'calendar_id': self.calendar.id,
            'name': 'Friday short', 'dayofweek': '4', 'day_period': 'morning', 'hour_from': 9, 'hour_to': 16})
        helper = self.template._salary_calculation_day_hours
        self.assertEqual(helper(employee, self.day, contract), 8.25)
        self.assertEqual(helper(employee, fields.Date.to_date('2026-10-23'), contract), 7)
        self.assertEqual(helper(employee, fields.Date.to_date('2026-10-25'), contract), self.calendar.hours_per_day)
        self.template.write({'salary_hours_basis': 'fixed', 'salary_calculation_hours': 8})
        self.assertEqual(helper(employee, fields.Date.to_date('2026-10-23'), contract), 8)
        for invalid in [0, -1, 25]:
            with self.assertRaises(ValidationError), self.cr.savepoint():
                self.template.salary_calculation_hours = invalid

    def test_salary_hours_monthly_30_day_rate_and_saved_decisions_unchanged(self):
        employee, contract = self.person('monthly')
        self.template.write({'salary_hours_basis': 'fixed', 'salary_calculation_hours': 8})
        for date in ('2026-10-22', '2026-11-02', '2027-02-02'):
            line = self.env['bambus.attendance.day.review'].create({
                'employee_id': employee.id, 'date': date, 'company_id': self.env.company.id})
            daily, hourly = self.env['bambus.hr.overtime.wizard']._contract_rates(line)
            self.assertAlmostEqual(daily, 8000 / 30)
            self.assertAlmostEqual(hourly, 8000 / 30 / 8)
        daily_emp, daily_contract, am, pm, review = self.revision_case()
        slip = self.slip(daily_emp, daily_contract)
        saved_lines = sorted((item.id, item.total) for item in slip.line_ids)
        self.template.write({'salary_hours_basis': 'schedule'})
        self.row(daily_emp)
        self.assertEqual((review.fine_state, review.fine_amount), ('approved', 100))
        self.assertEqual((review.overtime_state, review.overtime_amount), ('approved', 120))
        self.assertFalse(review.fine_re_review_required or review.overtime_re_review_required)
        self.assertEqual(sorted((item.id, item.total) for item in slip.line_ids), saved_lines)

    def test_salary_hours_change_requires_reopening_pending_review(self):
        employee, contract, am, pm, review = self.revision_case()
        old = self.service.get_dashboard_review(employee.id, self.day)
        self.template.write({'salary_hours_basis': 'fixed', 'salary_calculation_hours': 8})
        with self.assertRaises(UserError):
            self.env['bambus.hr.attendance.review.wizard'].browse(old['wizard_id']).action_save()
        self.assertEqual((review.fine_state, review.fine_amount), ('approved', 100))
        self.assertEqual((review.overtime_state, review.overtime_amount), ('approved', 120))

    def test_routine_kiosk_audits_are_retained_but_not_duplicated_in_logs(self):
        employee, contract = self.person()
        am = self.env['hr.attendance'].create({'employee_id': employee.id,
            'check_in': datetime(2026, 10, 22, 9, 45), 'in_mode': 'kiosk'})
        am.write({'check_out': datetime(2026, 10, 22, 14), 'out_mode': 'kiosk'})
        self.env['hr.attendance'].with_context(bambus_attendance_event_source='routine').create({
            'employee_id': employee.id, 'check_in': datetime(2026, 10, 22, 14, 45), 'in_mode': 'kiosk'})
        audits = self.env['bambus.hr.attendance.time.audit'].search([('employee_id', '=', employee.id)])
        self.assertEqual(len(audits), 3)
        self.assertEqual(set(audits.mapped('event_source')), {'routine'})
        logs = self.row(employee)['logs']
        self.assertEqual(len(logs), 3)
        self.assertFalse(any(log['type'] == 'hr_update' for log in logs))
        # A manual edit to a kiosk-created record must still be visible.
        am.write({'check_out': datetime(2026, 10, 22, 13, 55)})
        manual = [log for log in self.row(employee)['logs'] if log['type'] == 'hr_update']
        self.assertEqual(len(manual), 1)
        self.assertIn('1:55', manual[0]['details'])
        count = len(audits) + 1
        self.row(employee)
        self.assertEqual(self.env['bambus.hr.attendance.time.audit'].search_count([('employee_id', '=', employee.id)]), count)

    def test_mixed_batch_punch_sources_do_not_hide_manual_creation(self):
        kiosk, contract = self.person()
        manual, contract = self.person()
        self.env['hr.attendance'].create([
            {'employee_id': kiosk.id, 'check_in': datetime(2026, 10, 22, 9, 45), 'in_mode': 'kiosk'},
            {'employee_id': manual.id, 'check_in': datetime(2026, 10, 22, 9, 45)}])
        self.assertFalse(any(item['type'] == 'hr_update' for item in self.row(kiosk)['logs']))
        self.assertEqual(len([item for item in self.row(manual)['logs'] if item['type'] == 'hr_update']), 1)

    def test_routine_source_does_not_bypass_financial_rereview(self):
        employee, contract, am, pm, review = self.revision_case()
        am.with_context(bambus_attendance_event_source='routine').write({'check_in': datetime(2026, 10, 22, 9, 45)})
        self.assertTrue(review.fine_re_review_required)
        self.assertEqual(review.fine_state, 'submitted')
        audit = self.env['bambus.hr.attendance.time.audit'].search([
            ('employee_id', '=', employee.id), ('adjustment_type', '=', 'fine'),
            ('event_source', '=', 'routine')], order='id desc', limit=1)
        self.assertEqual(audit.previous_review['amount'], 100)
        self.assertFalse(any(item['id'] == 'hr-%s' % audit.id for item in self.row(employee)['logs']))
        with self.assertRaises(UserError):
            self.slip(employee, contract)
        payload = self.service.get_dashboard_review(employee.id, self.day)
        self.env['bambus.hr.attendance.review.wizard'].browse(payload['wizard_id']).action_save()
        self.assertFalse(review.fine_re_review_required)
        self.assertTrue(any('re-review completed' in item.get('details', '') for item in self.row(employee)['logs']))

    def test_legacy_kiosk_photo_audit_dedup_keeps_real_corrections(self):
        import base64
        import io
        from PIL import Image
        if 'recognized_face_checkin' not in self.env['hr.attendance']._fields:
            self.skipTest('Face Attendance is required for legacy photo correlation')
        photo = io.BytesIO()
        Image.new('RGB', (4, 4), 'white').save(photo, format='PNG')
        employee, contract = self.person()
        stamp = fields.Datetime.now().replace(microsecond=0)
        punch = self.env['hr.attendance'].create({'employee_id': employee.id,
            'check_in': stamp, 'in_mode': 'kiosk', 'recognized_face_checkin': base64.b64encode(photo.getvalue())})
        audit = self.env['bambus.hr.attendance.time.audit'].create({
            'employee_id': employee.id, 'date': stamp.date(), 'adjustment_type': 'attendance',
            'create_date': stamp, 'event_source': 'legacy',
            'punch_changes': {'operation': 'created', 'before': [], 'after': punch._revision_punches()}})
        self.assertTrue(audit._is_routine_dashboard_event(punch))
        self.assertTrue(audit._is_routine_dashboard_event(list(punch)))
        self.assertFalse(audit._is_routine_dashboard_event([]))
        old = dict(punch._revision_punches()[0], check_in='2026-10-22 09:51:00')
        manual = self.env['bambus.hr.attendance.time.audit'].create({
            'employee_id': employee.id, 'date': stamp.date(), 'adjustment_type': 'attendance',
            'create_date': stamp, 'event_source': 'legacy',
            'punch_changes': {'operation': 'updated', 'before': [old], 'after': punch._revision_punches()}})
        self.assertFalse(manual._is_routine_dashboard_event(punch))
        from datetime import timedelta
        previous = punch._revision_punches()
        punch.write({'check_out': stamp + timedelta(minutes=1), 'out_mode': 'kiosk',
                     'recognized_face_checkout': base64.b64encode(photo.getvalue())})
        checkout = self.env['bambus.hr.attendance.time.audit'].create({
            'employee_id': employee.id, 'date': stamp.date(), 'adjustment_type': 'attendance',
            'event_source': 'legacy',
            'punch_changes': {'operation': 'updated', 'before': previous, 'after': punch._revision_punches()}})
        self.assertTrue(checkout._is_routine_dashboard_event(punch))
        self.assertTrue(checkout._is_routine_dashboard_event(list(punch)))
        # Exercise the real dashboard caller, which groups punches into lists.
        row = next(row for row in self.service.get_attendance_dashboard(str(stamp.date()))[
            'daily_attendance'] if row['id'] == employee.id)
        ids = {item['id'] for item in row['logs']}
        self.assertNotIn('hr-%s' % audit.id, ids)
        self.assertNotIn('hr-%s' % checkout.id, ids)
        self.assertIn('hr-%s' % manual.id, ids)

    def test_history_models_are_not_registered_and_dashboard_read_creates_no_review(self):
        self.assertNotIn('bambus.hr.attendance.sheet', self.env)
        self.assertNotIn('bambus.hr.attendance.sheet.line', self.env)
        self.assertNotIn('sheet_id', self.env['bambus.attendance.day.review']._fields)
        employee, contract = self.person()
        self.row(employee)
        self.assertFalse(self.env['bambus.attendance.day.review'].search([
            ('employee_id', '=', employee.id)]))

    def test_salary_revision_history_actions_show_saved_employee_history(self):
        employee, contract = self.person()
        other, other_contract = self.person()
        self.env['hr.attendance'].create({'employee_id': employee.id,
            'check_in': datetime(2026, 10, 22, 9, 45), 'check_out': datetime(2026, 10, 22, 18, 45)})
        slip = self.slip(employee, contract)
        wizard = self.env['hr.salary.revision.wizard'].with_context(default_payslip_id=slip.id).create({
            'revised_wage': 900, 'reason': 'History visibility test'})
        wizard.action_apply_revision()
        history = contract.salary_revision_ids
        self.assertEqual((history.previous_wage, history.revised_wage, history.difference), (885, 900, 15))
        for action in (employee.action_open_salary_revision_history(), slip.action_open_salary_revision_history()):
            self.assertEqual(action['res_model'], 'hr.salary.revision')
            self.assertEqual(self.env['hr.salary.revision'].search(action['domain']), history)
            self.assertEqual([view[1] for view in action['views']], ['list', 'form'])
            self.assertFalse(action['context']['edit'])
        self.assertFalse(self.env['hr.salary.revision'].search(other.action_open_salary_revision_history()['domain']))
        self.assertEqual(employee.latest_payslip_amount, 0)
        self.assertEqual(employee.year_to_date_pay, 0)
        self.assertEqual(slip.net_pay, 900)
        self.assertEqual(history.reason, 'History visibility test')

    def test_dashboard_refresh_skips_unchanged_metric_writes_but_reads_policy_changes(self):
        self.template.write({'late_enabled': True, 'late_grace_minutes': 5})
        employee, contract = self.person()
        punches = self.env['hr.attendance'].create([
            {'employee_id': employee.id, 'check_in': datetime(2026, 10, 22, 9, 51),
             'check_out': datetime(2026, 10, 22, 14)},
            {'employee_id': employee.id, 'check_in': datetime(2026, 10, 22, 14, 45),
             'check_out': datetime(2026, 10, 22, 20)},
        ])
        before = self.row(employee)
        attendance_model = type(punches)
        overtime_model = type(self.env['hr.attendance.overtime'])
        with patch.object(attendance_model, 'write', autospec=True, side_effect=attendance_model.write) as writes, \
                patch.object(overtime_model, 'write', autospec=True, side_effect=overtime_model.write) as ot_writes:
            after = self.row(employee)
        self.assertEqual(before, after)
        self.assertFalse([call for call in writes.call_args_list if set(call.args[0].ids) & set(punches.ids)
                          and any(key.startswith('bambus_') for key in call.args[1])])
        self.assertFalse([call for call in ot_writes.call_args_list if employee in call.args[0].employee_id])
        # A policy-only edit still refreshes detection immediately; no cached date payload.
        self.template.late_grace_minutes = 0
        self.row(employee)
        self.assertEqual(sum(punches.mapped('bambus_late_minutes')), 6)

    def test_date_load_only_invalidates_payroll_when_attendance_values_change(self):
        self.template.write({'late_enabled': True, 'late_grace_minutes': 5})
        employee, contract = self.person()
        punches = self.env['hr.attendance'].create([
            {'employee_id': employee.id, 'check_in': datetime(2026, 10, 22, 9, 51),
             'check_out': datetime(2026, 10, 22, 14)},
            {'employee_id': employee.id, 'check_in': datetime(2026, 10, 22, 14, 45),
             'check_out': datetime(2026, 10, 22, 20)},
        ])
        self.row(employee)
        slip = self.slip(employee, contract)
        self.env.flush_all()
        original_overtime = sum(punches.mapped('overtime_hours'))
        self.assertGreater(original_overtime, 0)

        payslip_model = type(slip)
        compute = payslip_model._compute_all_stats
        computed = []

        def capture(records):
            computed.extend(records.ids)
            return compute(records)

        with patch.object(payslip_model, '_compute_all_stats', capture):
            self.row(employee)
            self.env.flush_all()
            self.assertNotIn(slip.id, computed)

            self.template.late_grace_minutes = 0
            self.row(employee)
            self.env.flush_all()
            self.assertIn(slip.id, computed)
            self.assertEqual(sum(punches.mapped('overtime_hours')), original_overtime)

            computed.clear()
            self.template.overtime_enabled = False
            self.row(employee)
            self.env.flush_all()
            self.assertIn(slip.id, computed)
            self.assertEqual(sum(punches.mapped('overtime_hours')), 0)

    def test_dashboard_photo_links_do_not_read_filestore_binary(self):
        import base64
        import io
        from PIL import Image
        photo = io.BytesIO()
        Image.new('RGB', (4, 4), 'white').save(photo, format='PNG')
        employee, contract = self.person()
        punch = self.env['hr.attendance'].create({
            'employee_id': employee.id, 'check_in': datetime(2026, 10, 22, 9, 45),
            'check_out': datetime(2026, 10, 22, 18, 45),
            'recognized_face_checkin': base64.b64encode(photo.getvalue()),
        })
        self.env.flush_all()
        self.env.invalidate_all()
        with patch.object(type(self.env['ir.attachment']), '_file_read',
                          side_effect=AssertionError('Date switching must not load photo bytes')):
            logs = self.row(employee)['logs']
        photo_log = next(log for log in logs if log['id'] == '%s-in' % punch.id)
        self.assertEqual(photo_log['image_url'], '/web/image/hr.attendance/%s/recognized_face_checkin' % punch.id)

    def test_manual_time_edits_drive_real_punches_payroll_and_both_exports(self):
        for basis, expected in [('monthly', 133.33), ('daily', 442.5), ('hourly', 159)]:
            with self.subTest(basis=basis):
                employee, contract = self.person(basis)
                self.service.update_dashboard_attendance(employee.id, self.day, {
                    'check_in': '09:45', 'check_out': '12:00', 'status_manual': False})
                punch = self.env['hr.attendance'].search([('employee_id', '=', employee.id)])
                self.assertEqual(len(punch), 1)
                self.assertEqual(punch.worked_hours, 2.25)
                self.service.update_dashboard_attendance(employee.id, self.day, {
                    'check_out': '12:45', 'status_manual': False})
                self.assertEqual(punch.check_out.hour, 12)
                self.assertEqual(punch.worked_hours, 3)
                self.assertEqual(self.row(employee)['worked_hours'], 3)
                slip = self.slip(employee, contract)
                self.assertAlmostEqual(slip.line_ids.filtered(lambda l:l.code=='NET').total, expected, places=2)
                for kind in ('summary', 'review'):
                    wizard = self.env['payslip.excel.wizard'].create({
                        'report_type': kind, 'duration_type': 'custom', 'start_date': self.day,
                        'end_date': self.day, 'employee_ids': [Command.set(employee.ids)]})
                    self.assertTrue(wizard._generate_xlsx().startswith(b'PK'))
                punch.unlink()
                self.assertEqual(self.row(employee)['worked_hours'], 0)
                slip.action_compute_sheet()
                self.assertEqual(slip.line_ids.filtered(lambda l:l.code=='NET').total, 0)

    def test_status_revocation_and_punch_changes_preserve_saved_money(self):
        employee, contract = self.person()
        self.service.update_dashboard_attendance(employee.id,self.day,{
            'check_in':'09:45','check_out':'12:45','status_manual':False})
        review = self.env['bambus.attendance.day.review'].search([('employee_id','=',employee.id)])
        review.write({'fine_state':'approved','fine_hours':.25,'fine_amount':17.88,
            'overtime_state':'approved','overtime_hours':1,'overtime_amount':107.27})
        self.service.update_dashboard_attendance(employee.id,self.day,{'status':'absent'})
        self.service.revoke_dashboard_status(employee.id,self.day,'absent')
        self.service.update_dashboard_attendance(employee.id,self.day,{
            'check_out':'13:45','status_manual':False,'fine_hours':0,'overtime_hours':0})
        self.assertEqual((review.fine_amount,review.overtime_amount),(17.88,107.27))
        self.assertEqual((review.fine_state,review.overtime_state),('approved','approved'))
        self.assertEqual(self.row(employee)['worked_hours'],4)
        slip=self.slip(employee,contract)
        self.assertAlmostEqual(slip.line_ids.filtered(lambda l:l.code=='NET').total,531.89,places=2)

    def test_unchanged_proposal_refresh_does_not_invalidate_open_review(self):
        employee, contract = self.person()
        self.service.update_dashboard_attendance(employee.id, self.day, {
            'check_in': '09:45', 'check_out': '12:45', 'status_manual': False})
        payload = self.service.get_dashboard_review(employee.id, self.day)
        wizard = self.env['bambus.hr.attendance.review.wizard'].browse(payload['wizard_id'])
        review = wizard.line_id
        version = review.write_date
        review._compute_day_data()
        self.assertEqual(review.write_date, version)
        wizard.action_save()

    def test_company_switch_isolates_roster_and_rejects_wrong_company_write(self):
        employee, contract=self.person()
        other=self.env['res.company'].create({'name':'Independent other company'})
        foreign = self.env['hr.employee'].create({
            'name': 'Independent other worker', 'company_id': other.id, 'resource_calendar_id': False,
        })
        both=self.service.with_context(allowed_company_ids=[self.env.company.id,other.id])
        self.env['hr.attendance'].with_context(bambus_skip_recompute=True).create([
            {'employee_id': person.id, 'check_in': '2026-10-22 10:00:00',
             'check_out': f'2026-10-22 {checkout}:00:00'}
            for person, checkout in [(employee, 15), (foreign, 17)]
        ])
        overtime = type(self.env['hr.attendance.overtime'])
        recompute = overtime.bambus_recompute_range
        scopes = []

        def capture(records, employee_ids, start, end):
            scopes.append(set(employee_ids))
            return recompute(records, employee_ids, start, end)

        switched = both.with_company(other)
        with patch.object(overtime, 'bambus_recompute_range', capture):
            original_rows = {row['id']: row for row in both.get_attendance_dashboard(self.day)['daily_attendance']}
            switched_rows = {row['id']: row for row in switched.get_attendance_dashboard(self.day)['daily_attendance']}

        self.assertIn(employee.id, scopes[0])
        self.assertNotIn(foreign.id, scopes[0])
        self.assertEqual(scopes[1], {foreign.id})
        self.assertNotIn(foreign.id, original_rows)
        self.assertNotIn(employee.id, switched_rows)
        self.assertEqual(original_rows[employee.id]['worked_hours'], 5)
        self.assertEqual(switched_rows[foreign.id]['worked_hours'], 7)
        with self.assertRaises(UserError):
            switched.update_dashboard_attendance(employee.id,self.day,{'status':'absent'})

    def test_revoking_status_never_deletes_financial_decisions(self):
        employee,contract=self.person()
        self.service.update_dashboard_attendance(employee.id,self.day,{'status':'absent'})
        review=self.env['bambus.attendance.day.review'].search([('employee_id','=',employee.id)])
        review.write({'fine_state':'rejected','fine_review_data':{'early_pm':{'state':'ignored'}}})
        self.service.revoke_dashboard_status(employee.id,self.day,'absent')
        self.assertTrue(review.exists())
        self.assertFalse(review.attendance_status_manual)
        self.assertEqual(review.fine_review_data,{'early_pm':{'state':'ignored'}})

    def revision_case(self):
        self.template.write({'late_enabled': True, 'late_grace_minutes': 0,
                             'fine_calculation_type': 'salary_minute',
                             'overtime_rate': 120, 'overtime_calculation_type': 'fixed_hour'})
        employee, contract = self.person()
        am = self.env['hr.attendance'].create({'employee_id': employee.id,
            'check_in': datetime(2026, 10, 22, 9, 55), 'check_out': datetime(2026, 10, 22, 14)})
        pm = self.env['hr.attendance'].create({'employee_id': employee.id,
            'check_in': datetime(2026, 10, 22, 14, 45), 'check_out': datetime(2026, 10, 22, 19, 45)})
        payload = self.service.get_dashboard_review(employee.id, self.day)
        wizard = self.env['bambus.hr.attendance.review.wizard'].browse(payload['wizard_id'])
        self.assertTrue(wizard.fine_line_ids)
        wizard.fine_line_ids.write({'calculation_type': 'fixed', 'rate': 100})
        wizard.write({'calculation_type': 'fixed_hour', 'rate': 120})
        wizard.action_save()
        review = wizard.line_id
        self.assertEqual(review.fine_amount, 100)
        self.assertEqual(review.overtime_state, 'approved')
        self.assertEqual(review.overtime_amount, 120)
        return employee, contract, am, pm, review

    def test_punch_correction_supersedes_fine_and_zero_can_be_reapproved(self):
        employee, contract, am, pm, review = self.revision_case()
        slip = self.slip(employee, contract)
        saved_lines = sorted((line.id, line.total) for line in slip.line_ids)
        ot = (review.overtime_state, review.overtime_amount)
        old = self.service.get_dashboard_review(employee.id, self.day)
        am.write({'check_in': datetime(2026, 10, 22, 9, 45)})
        with self.assertRaises(UserError):
            # A pre-edit popup cannot approve a stale proposal.
            self.env['bambus.hr.attendance.review.wizard'].browse(old['wizard_id']).action_save()
        self.assertTrue(review.fine_re_review_required)
        self.assertEqual((review.fine_state, review.fine_hours, review.fine_amount), ('submitted', 0, 0))
        self.assertEqual((review.overtime_state, review.overtime_amount), ot)
        row = self.row(employee)
        self.assertTrue(row['fine_review_pending'])
        self.assertEqual(row['fine_hours'], 0)
        self.assertTrue(any('requires re-review' in log.get('details', '') for log in row['logs']))
        self.assertEqual(sorted((line.id, line.total) for line in slip.line_ids), saved_lines)
        with self.assertRaises(UserError):
            slip.action_compute_sheet()
        with self.assertRaises(UserError):
            slip.action_payslip_done()
        audit = self.env['bambus.hr.attendance.time.audit'].search([
            ('employee_id', '=', employee.id), ('previous_review', '!=', False)], order='id desc', limit=1)
        self.assertEqual(audit.previous_review['amount'], 100)
        self.assertEqual(audit.current_proposal['hours'], 0)
        payload = self.service.get_dashboard_review(employee.id, self.day)
        fresh = self.env['bambus.hr.attendance.review.wizard'].browse(payload['wizard_id'])
        self.assertEqual(len(fresh.fine_line_ids), 1)
        self.assertEqual(fresh.fine_line_ids.amount, 0)
        fresh.action_save()
        self.assertFalse(review.fine_re_review_required)
        slip.action_compute_sheet()
        self.assertEqual(slip.total_fine_amount, 0)
        first_net = slip.line_ids.filtered(lambda row: row.code == 'NET').total
        slip.action_compute_sheet()
        self.assertEqual(slip.line_ids.filtered(lambda row: row.code == 'NET').total, first_net)

    def test_checkout_correction_supersedes_ot_but_preserves_fine(self):
        employee, contract, am, pm, review = self.revision_case()
        fine = (review.fine_state, review.fine_amount, review.fine_review_data)
        pm.write({'check_out': datetime(2026, 10, 22, 18, 45)})
        self.assertTrue(review.overtime_re_review_required)
        self.assertEqual(review.overtime_state, 'submitted')
        self.assertEqual(review.overtime_hours, 0)
        self.assertEqual((review.fine_state, review.fine_amount, review.fine_review_data), fine)
        payload = self.service.get_dashboard_review(employee.id, self.day)
        fresh = self.env['bambus.hr.attendance.review.wizard'].browse(payload['wizard_id'])
        self.assertTrue(fresh.show_overtime)
        self.assertEqual(fresh.overtime_amount, 0)
        fresh.action_save()
        self.assertFalse(review.overtime_re_review_required)
        self.assertEqual(review.overtime_amount, 0)

    def test_dashboard_punch_batch_audits_and_reviews_final_times(self):
        employee, _contract, am, pm, review = self.revision_case()
        original = self.service.get_dashboard_punch_sessions(employee.id, self.day)
        sessions = original['sessions']
        # The first checkout moves past the former afternoon check-in.
        sessions[0].update(check_in='09:45', check_out='14:50')
        sessions[1].update(check_in='15:00', check_out='18:45')
        sessions.append({'id': False, 'check_in': '19:00', 'check_out': '00:30', 'checkout_day_offset': 1})
        result = self.service.save_dashboard_punch_sessions(employee.id, self.day, sessions, original['version'],
                                                            reason='HR verified the punches.')
        self.assertEqual([row['id'] for row in result['daily_attendance']], [employee.id])
        self.assertEqual(result['date'], str(self.day))
        self.assertEqual(am.check_out, datetime(2026, 10, 22, 14, 50))
        self.assertEqual(pm.check_in, datetime(2026, 10, 22, 15))
        saved = self.service.get_dashboard_punch_sessions(employee.id, self.day)
        self.assertEqual(saved['sessions'][2]['checkout_day_offset'], 1)
        self.assertTrue(review.fine_re_review_required)
        self.assertTrue(review.overtime_re_review_required)
        audit = self.env['bambus.hr.attendance.time.audit'].search([
            ('employee_id', '=', employee.id), ('adjustment_type', '=', 'attendance'),
            ('date', '=', self.day), ('change_details', 'ilike', 'HR verified the punches.')])
        self.assertEqual(len(audit), 1)
        self.assertEqual(len(audit.punch_changes['after']), 3)
        self.assertEqual(audit.updated_by_id, self.env.user)
        with self.assertRaisesRegex(UserError, 'punches changed'):
            self.service.save_dashboard_punch_sessions(employee.id, self.day, sessions, original['version'])

    def test_dashboard_punch_batch_closes_open_checkout_and_rolls_back_overlap(self):
        employee, _contract = self.person('monthly')
        attendance = self.env['hr.attendance']
        morning = attendance.create({'employee_id': employee.id, 'check_in': datetime(2026, 10, 22, 9, 45, 3),
                                     'check_out': datetime(2026, 10, 22, 14)})
        afternoon = attendance.create({'employee_id': employee.id, 'check_in': datetime(2026, 10, 22, 14, 45)})
        opening = self.service.get_dashboard_punch_sessions(employee.id, self.day)
        sessions = opening['sessions']
        sessions[0]['check_out'] = '15:00'
        sessions[1]['check_out'] = '21:00'
        with self.assertRaises(ValidationError):
            self.service.save_dashboard_punch_sessions(employee.id, self.day, sessions, opening['version'])
        self.assertEqual(morning.check_out, datetime(2026, 10, 22, 14))
        self.assertFalse(afternoon.check_out)
        sessions[0]['check_out'] = '14:00'
        result = self.service.save_dashboard_punch_sessions(employee.id, self.day, sessions, opening['version'])
        self.assertEqual(morning.check_in.second, 3)
        self.assertEqual(afternoon.check_out, datetime(2026, 10, 22, 21))
        self.assertFalse(result['daily_attendance'][0]['missing_checkout'])

    def test_dashboard_punch_batch_deletes_only_on_save_and_audits_review_changes(self):
        employee, _contract, am, pm, review = self.revision_case()
        data = self.service.get_dashboard_punch_sessions(employee.id, self.day)
        sessions = data['sessions']
        sessions[1]['deleted'] = True
        sessions[0]['check_in'] = '15:00'
        with self.assertRaises(ValidationError):
            self.service.save_dashboard_punch_sessions(employee.id, self.day, sessions, data['version'])
        self.assertTrue(pm.exists())
        sessions[0]['check_in'] = '09:55'
        result = self.service.save_dashboard_punch_sessions(employee.id, self.day, sessions, data['version'])
        self.assertFalse(pm.exists())
        self.assertTrue(am.exists())
        self.assertEqual(result['daily_attendance'][0]['worked_hours'], 4.08)
        self.assertTrue(review.overtime_re_review_required)
        audit = self.env['bambus.hr.attendance.time.audit'].search([
            ('employee_id', '=', employee.id), ('adjustment_type', '=', 'attendance'),
        ], order='id desc', limit=1)
        self.assertEqual(audit.punch_changes['operation'], 'deleted')
        self.assertEqual([row['id'] for row in audit.punch_changes['before']], [pm.id])
        self.assertFalse(audit.punch_changes['after'])

    def test_noop_or_metadata_edit_does_not_supersede_or_duplicate_audit(self):
        employee, contract, am, pm, review = self.revision_case()
        Audit = self.env['bambus.hr.attendance.time.audit']
        domain = [('employee_id', '=', employee.id)]
        count = Audit.search_count(domain)
        am.write({'check_in': am.check_in, 'check_out': am.check_out})
        am.write({'bambus_gap_minutes': am.bambus_gap_minutes})
        self.row(employee)
        self.assertEqual(Audit.search_count(domain), count)
        self.assertFalse(review.fine_re_review_required or review.overtime_re_review_required)

    def test_deleting_punch_supersedes_affected_ot_with_full_punch_audit(self):
        employee, contract, am, pm, review = self.revision_case()
        punch_id = pm.id
        pm.unlink()
        self.assertTrue(review.overtime_re_review_required)
        audit = self.env['bambus.hr.attendance.time.audit'].search([
            ('employee_id', '=', employee.id), ('adjustment_type', '=', 'attendance')], order='id desc', limit=1)
        self.assertEqual(audit.punch_changes['operation'], 'deleted')
        self.assertEqual(audit.punch_changes['before'][0]['id'], punch_id)
        self.assertEqual(audit.punch_changes['after'], [])

    def test_punch_correction_keeps_finalized_salary_snapshot_unchanged(self):
        employee, contract, am, pm, review = self.revision_case()
        slip = self.slip(employee, contract)
        slip.action_payslip_done()
        saved = [(line.id, line.total) for line in slip.line_ids]
        am.write({'check_in': datetime(2026, 10, 22, 9, 45)})
        self.assertEqual(slip.state, 'done')
        self.assertEqual([(line.id, line.total) for line in slip.line_ids], saved)
        self.assertTrue(review.fine_re_review_required)

    def test_excluded_fine_needs_review_if_punch_change_introduces_new_lateness(self):
        employee, contract, am, pm, review = self.revision_case()
        review.write({'fine_state': 'rejected', 'fine_hours': 0, 'fine_amount': 0})
        am.write({'check_in': datetime(2026, 10, 22, 10, 15)})
        self.assertTrue(review.fine_re_review_required)
        self.assertEqual(review.fine_state, 'submitted')
        payload = self.service.get_dashboard_review(employee.id, self.day)
        fresh = self.env['bambus.hr.attendance.review.wizard'].browse(payload['wizard_id'])
        fresh.fine_line_ids.write({'calculation_type': 'fixed', 'rate': 50})
        fresh.action_save()
        self.assertFalse(review.fine_re_review_required)
        self.assertEqual(review.fine_amount, 50)

    def test_extra_session_creation_and_date_move_invalidate_correct_day(self):
        employee, contract, am, pm, review = self.revision_case()
        extra = self.env['hr.attendance'].create({'employee_id': employee.id,
            'check_in': datetime(2026, 10, 22, 20), 'check_out': datetime(2026, 10, 22, 21)})
        self.assertTrue(review.overtime_re_review_required)
        fresh = self.env['bambus.hr.attendance.review.wizard'].browse(
            self.service.get_dashboard_review(employee.id, self.day)['wizard_id'])
        fresh.action_save()
        extra.write({'check_in': datetime(2026, 10, 23, 20), 'check_out': datetime(2026, 10, 23, 21)})
        self.assertTrue(review.overtime_re_review_required)
        audits = self.env['bambus.hr.attendance.time.audit'].search([
            ('employee_id', '=', employee.id), ('adjustment_type', '=', 'attendance'),
            ('date', 'in', [self.day, fields.Date.to_date('2026-10-23')])])
        self.assertEqual(set(audits.mapped('date')), {self.day, fields.Date.to_date('2026-10-23')})

    def test_review_cancel_keeps_correction_pending_and_log_snapshot(self):
        employee, contract, am, pm, review = self.revision_case()
        am.with_context(attendance_change_reason='Corrected mistyped arrival').write({
            'check_in': datetime(2026, 10, 22, 9, 45)})
        payload = self.service.get_dashboard_review(employee.id, self.day)
        self.assertTrue(payload['re_review_required'])
        self.env['bambus.hr.attendance.review.wizard'].browse(payload['wizard_id']).unlink()
        self.assertTrue(review.fine_re_review_required)
        audit = self.env['bambus.hr.attendance.time.audit'].search([
            ('employee_id', '=', employee.id), ('previous_review', '!=', False)], limit=1)
        self.assertEqual(audit.previous_review['amount'], 100)
        self.assertIn('Corrected mistyped arrival', audit.change_details)
        self.assertEqual(audit.updated_by_id, self.env.user)

    def test_audit_evidence_is_append_only(self):
        employee, contract, am, pm, review = self.revision_case()
        audit = self.env['bambus.hr.attendance.time.audit'].search([
            ('employee_id', '=', employee.id)], limit=1)
        with self.assertRaises(UserError):
            audit.write({'adjusted_hours': 100})
        with self.assertRaises(UserError):
            audit.unlink()

    def test_zero_correction_remains_reviewable_when_detection_rule_is_disabled(self):
        employee, contract, am, pm, review = self.revision_case()
        self.template.late_enabled = False
        am.write({'check_in': datetime(2026, 10, 22, 9, 45)})
        self.assertTrue(review.fine_re_review_required)
        self.assertTrue(self.row(employee)['fine_enabled'])
        fresh = self.env['bambus.hr.attendance.review.wizard'].browse(
            self.service.get_dashboard_review(employee.id, self.day)['wizard_id'])
        self.assertEqual(fresh.fine_line_ids.amount, 0)
        fresh.action_save()
        self.assertFalse(review.fine_re_review_required)

    def test_overnight_audit_does_not_appear_on_empty_checkout_day(self):
        employee, contract = self.person()
        self.calendar.tz = 'Asia/Calcutta'
        service = self.service.with_context(tz='Asia/Calcutta')
        punch = self.env['hr.attendance'].create({'employee_id': employee.id,
            'check_in': datetime(2026, 10, 22, 9, 18)})
        # Native 23:59:59 UTC becomes 05:29:59 on the next local day.
        punch.write({'check_out': datetime(2026, 10, 22, 23, 59, 59)})
        punch.write({'check_out': datetime(2026, 10, 22, 14, 30), 'out_mode': 'auto_check_out'})
        audits = self.env['bambus.hr.attendance.time.audit'].search([
            ('employee_id', '=', employee.id)])
        self.assertTrue(audits.filtered(lambda audit: str(audit.date) == '2026-10-23'))
        data = service.get_attendance_dashboard('2026-10-23')
        row = next(value for value in data['daily_attendance'] if value['id'] == employee.id)
        self.assertEqual(row['status'], 'not_marked')
        self.assertEqual(row['logs'], [])
        self.assertTrue(self.row(employee)['logs'])
        self.assertEqual(self.env['bambus.hr.attendance.time.audit'].search_count([
            ('employee_id', '=', employee.id)]), len(audits))

    def test_manual_deletion_and_move_remain_logged_without_current_punch(self):
        employee, contract = self.person()
        punch = self.env['hr.attendance'].create({'employee_id': employee.id,
            'check_in': datetime(2026, 10, 22, 9, 45), 'check_out': datetime(2026, 10, 22, 14)})
        punch.write({'check_in': datetime(2026, 10, 23, 9, 45),
                     'check_out': datetime(2026, 10, 23, 14)})
        self.assertTrue(any(log['type'] == 'hr_update' for log in self.row(employee)['logs']))
        punch.unlink()
        data = self.service.get_attendance_dashboard('2026-10-23')
        row = next(value for value in data['daily_attendance'] if value['id'] == employee.id)
        self.assertEqual(row['status'], 'not_marked')
        self.assertTrue(any(log['type'] == 'hr_update' for log in row['logs']))

    def test_audit_day_projection_uses_request_timezone_and_keeps_financial_events(self):
        employee, contract = self.person()
        audit = self.env['bambus.hr.attendance.time.audit'].create({
            'employee_id': employee.id, 'date': '2026-10-23', 'adjustment_type': 'attendance',
            'check_in': datetime(2026, 10, 22, 20), 'check_out': datetime(2026, 10, 23, 0, 30),
            'event_source': 'manual'})
        self.assertTrue(audit.with_context(tz='Asia/Calcutta')._belongs_to_dashboard_attendance_day('2026-10-23'))
        self.assertFalse(audit.with_context(tz='UTC')._belongs_to_dashboard_attendance_day('2026-10-23'))
        decision = self.env['bambus.hr.attendance.time.audit'].create({
            'employee_id': employee.id, 'date': '2026-10-23', 'adjustment_type': 'fine',
            'adjusted_hours': 0, 'event_source': 'manual'})
        self.assertTrue(decision._belongs_to_dashboard_attendance_day('2026-10-23'))
