import json
from base64 import b64encode
from datetime import datetime
from io import BytesIO
from unittest.mock import patch

from PIL import Image

from odoo import Command, fields
from odoo.exceptions import ValidationError
from odoo.tests import HttpCase, TransactionCase, tagged


@tagged('-at_install', 'post_install')
class TestMissingCheckout(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.company.write({
            'manual_checkout_required': True,
            'auto_check_out': True,
            'auto_check_out_tolerance': 1,
        })
        cls.employee = cls._employee_with_schedule('Day Shift', [(0, 9, 17), (1, 9, 17)])
        cls.overnight_employee = cls._employee_with_schedule('Night Shift', [(0, 22, 24), (1, 0, 6)])

    @classmethod
    def _employee_with_schedule(cls, name, hours):
        calendar = cls.env['resource.calendar'].create({
            'name': name, 'tz': 'Asia/Kolkata',
            'attendance_ids': [Command.clear()] + [
                Command.create({
                    'name': name, 'dayofweek': str(day), 'day_period': 'morning',
                    'hour_from': start, 'hour_to': end,
                }) for day, start, end in hours
            ],
        })
        return cls.env['hr.employee'].create({
            'name': name, 'tz': 'Asia/Kolkata', 'resource_calendar_id': calendar.id,
        })

    def _punch(self, employee, at):
        with patch.object(fields.Datetime, 'now', return_value=at):
            return employee._attendance_action_change()

    def test_new_local_day_then_hr_correction(self):
        first_at = datetime(2026, 11, 23, 4)
        next_at = datetime(2026, 11, 23, 20)  # Tuesday at 01:30 IST.
        first = self._punch(self.employee, first_at)
        with patch.object(fields.Datetime, 'now', return_value=next_at):
            self.employee.invalidate_recordset(['attendance_state', 'last_attendance_id', 'hours_today'])
            self.assertEqual(self.employee.attendance_state, 'checked_out')
            self.assertEqual(self.employee.hours_today, 0)
        second = self._punch(self.employee, next_at)
        self.assertNotEqual(first, second)
        self.assertEqual(second.check_in, next_at)
        self.assertFalse(second.check_out)
        self.assertTrue(first.missing_checkout)
        self.assertFalse(first.check_out)
        self.assertFalse(first.worked_hours)

        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            first.check_out = datetime(2026, 11, 23, 21)
        first.check_out = datetime(2026, 11, 23, 11, 30)
        self.assertFalse(first.missing_checkout)
        self.assertFalse(second.check_out)
        self.assertEqual(first.worked_hours, 7.5)
        self.assertEqual(self._punch(self.employee, datetime(2026, 11, 24, 11)), second)

    def test_punch_logs_create_uses_manual_checkin_timestamp(self):
        Attendance = self.env['hr.attendance']
        first = Attendance.create({
            'employee_id': self.employee.id,
            'check_in': '2026-11-23 04:15:00',
        })
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            Attendance.create({'employee_id': self.employee.id, 'check_in': '2026-11-23 05:00:00'})
        self.assertFalse(first.missing_checkout)

        second = Attendance.create({
            'employee_id': self.employee.id,
            'check_in': '2026-11-24 04:15:09',
        })
        self.assertTrue(first.missing_checkout)
        self.assertFalse(first.check_out)
        self.assertFalse(second.check_out)
        first.write({'check_out': '2026-11-23 11:30:00'})
        self.assertFalse(first.missing_checkout)
        self.assertFalse(second.check_out)

    def test_punch_logs_respects_overnight_window_and_company_opt_in(self):
        Attendance = self.env['hr.attendance']
        first = Attendance.create({
            'employee_id': self.overnight_employee.id,
            'check_in': '2026-11-23 16:30:00',
        })
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            Attendance.create({
                'employee_id': self.overnight_employee.id,
                'check_in': '2026-11-24 00:45:00',
            })
        self.assertFalse(first.missing_checkout)

        self.env.company.manual_checkout_required = False
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            Attendance.create({
                'employee_id': self.overnight_employee.id,
                'check_in': '2026-11-24 02:00:00',
            })
        self.assertFalse(first.missing_checkout)
        self.assertFalse(first.check_out)

    def test_overnight_checkout_and_rollover_after_grace(self):
        first = self._punch(self.overnight_employee, datetime(2026, 11, 23, 16, 30))
        end = datetime(2026, 11, 24, 0, 45)  # 06:15 IST, within grace.
        self.assertEqual(self._punch(self.overnight_employee, end), first)
        self.assertEqual(first.check_out, end)
        self.assertFalse(first.missing_checkout)

        second = self._punch(self.overnight_employee, datetime(2026, 11, 30, 17))
        next_at = datetime(2026, 12, 1, 2)  # 07:30 IST, after grace.
        self.assertNotEqual(self._punch(self.overnight_employee, next_at), second)
        self.assertTrue(second.missing_checkout)
        self.assertFalse(second.check_out)

    def test_auto_checkout_skips_opted_in_company(self):
        first = self._punch(self.employee, datetime(2026, 11, 23, 4))
        with patch.object(fields.Datetime, 'now', return_value=datetime(2026, 11, 23, 13)):
            first._cron_auto_check_out()
        self.assertFalse(first.check_out)
        self.assertFalse(first.missing_checkout)

    def test_company_setting_off_preserves_normal_toggle(self):
        self.env.company.manual_checkout_required = False
        first = self._punch(self.employee, datetime(2026, 11, 23, 4))
        next_at = datetime(2026, 11, 24, 4)
        self.assertEqual(self._punch(self.employee, next_at), first)
        self.assertEqual(first.check_out, next_at)
        self.assertFalse(first.missing_checkout)


@tagged('-at_install', 'post_install')
class TestMissingCheckoutMobile(HttpCase):
    def test_stale_checkout_becomes_new_checkin_and_retries_are_safe(self):
        self.env.company.manual_checkout_required = True
        user = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Mobile Employee', 'login': 'mobile_checkout_test', 'password': 'mobile_checkout_test',
            'groups_id': [Command.set([self.env.ref('base.group_user').id])],
        })
        employee = self.env['hr.employee'].create({
            'name': 'Mobile Check-In', 'tz': 'Asia/Kolkata', 'user_id': user.id,
        })
        Attendance = self.env['hr.attendance']
        old = Attendance.create({
            'employee_id': employee.id, 'check_in': '2026-11-23 04:00:00',
            'attendance_client_id': 'old-client-punch',
        })
        self.authenticate(user.login, 'mobile_checkout_test')

        def submit(params):
            response = self.url_open('/face_attendance', data=json.dumps({
                'jsonrpc': '2.0', 'method': 'call', 'id': 1, 'params': params,
            }), headers={'Content-Type': 'application/json'}).json()
            self.assertIn('result', response, response)
            return response['result']

        next_at = '2026-11-24 04:00:00'
        image = BytesIO()
        Image.new('RGB', (2, 2), 'blue').save(image, format='PNG')
        photo = b64encode(image.getvalue()).decode()
        update = {'update_attendance': [{
            'odoo_id': old.id, 'check_out': next_at,
            'out_latitude': 11, 'out_longitude': 77, 'out_mode': 'manual',
            'checkout_address': 'Factory gate', 'recognized_face_checkout': photo,
        }]}
        result = submit(update)
        self.assertEqual(len(result['new_attendance_ids']), 1)
        new = Attendance.browse(result['new_attendance_ids'])
        self.assertEqual(submit(update)['new_attendance_ids'], new.ids)
        replay = submit({'create_attendance': [{
            'employee_id': employee.id, 'attendance_client_id': 'old-client-punch',
            'check_in': next_at,
        }]})
        self.assertEqual(replay['new_attendance_ids_by_client_id']['old-client-punch'], new.id)
        self.env.invalidate_all()
        self.assertTrue(old.missing_checkout)
        self.assertFalse(old.check_out)
        self.assertFalse(old.checkout_address)
        self.assertFalse(old.recognized_face_checkout)
        self.assertTrue(new.recognized_face_checkin)
        self.assertEqual(new.check_in, fields.Datetime.to_datetime(next_at))
        self.assertEqual((new.in_latitude, new.in_longitude, new.checkin_address), (11, 77, 'Factory gate'))
        self.assertFalse(new.check_out)

        later_punch = {'create_attendance': [{
            'employee_id': employee.id, 'attendance_client_id': 'next-client-punch',
            'check_in': '2026-11-25 04:00:00',
        }]}
        later = submit(later_punch)['new_attendance_ids_by_client_id']['next-client-punch']
        self.assertNotIn(later, [old.id, new.id])
        self.assertEqual(submit(later_punch)['new_attendance_ids'], [later])
        self.env.invalidate_all()
        self.assertTrue(new.missing_checkout)
        self.assertFalse(new.check_out)
