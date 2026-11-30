from datetime import datetime
from unittest.mock import patch

from odoo import Command, fields
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('-at_install', 'post_install')
class TestScheduledAutoCheckout(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Schedule: Mon-Fri 09:45-14:00, Break 14:00-14:45, 14:45-18:45 (Asia/Kolkata UTC+5:30)
        # Weekend (Sat/Sun) has no entries (off-days).
        lines = []
        for day in range(5):
            lines.extend([
                Command.create({
                    'name': f'Day {day} Morning',
                    'dayofweek': str(day),
                    'day_period': 'morning',
                    'hour_from': 9.75,
                    'hour_to': 14.0,
                }),
                Command.create({
                    'name': f'Day {day} Lunch',
                    'dayofweek': str(day),
                    'day_period': 'lunch',
                    'hour_from': 14.0,
                    'hour_to': 14.75,
                }),
                Command.create({
                    'name': f'Day {day} Afternoon',
                    'dayofweek': str(day),
                    'day_period': 'afternoon',
                    'hour_from': 14.75,
                    'hour_to': 18.75,
                }),
            ])
        cls.calendar = cls.env['resource.calendar'].create({
            'name': 'IST 09:45-18:45',
            'tz': 'Asia/Kolkata',
            'attendance_ids': [Command.clear()] + lines,
        })
        cls.scheduled_employee = cls.env['hr.employee'].create({
            'name': 'Scheduled Employee',
            'tz': 'Asia/Kolkata',
            'resource_calendar_id': cls.calendar.id,
        })
        cls.unscheduled_employee = cls.env['hr.employee'].create({
            'name': 'Unscheduled Employee',
            'tz': 'Asia/Kolkata',
            'resource_calendar_id': False,
        })

    def _run_cron_at(self, utc_dt):
        with patch.object(fields.Datetime, 'now', return_value=utc_dt):
            self.env['hr.attendance']._cron_auto_check_out()

    def test_scheduled_checkout_ignores_prior_punches(self):
        # 2026-11-25 is Wednesday. 18:45 IST = 13:15 UTC; +1h tolerance = 19:45 IST = 14:15 UTC
        self.env.company.write({'auto_check_out': True, 'auto_check_out_tolerance': 1.0})
        self.env['hr.attendance'].create({
            'employee_id': self.scheduled_employee.id,
            'check_in': datetime(2026, 11, 25, 4, 35, 5),   # 10:05:05 IST
            'check_out': datetime(2026, 11, 25, 6, 35, 5),  # 12:05:05 IST
        })
        open_att = self.env['hr.attendance'].create({
            'employee_id': self.scheduled_employee.id,
            'check_in': datetime(2026, 11, 25, 10, 35, 5),  # 16:05:05 IST
        })

        # Before 19:45 IST (14:14 UTC) -> should remain open
        self._run_cron_at(datetime(2026, 11, 25, 14, 14, 0))
        self.assertFalse(open_att.check_out)

        # At/after 19:45 IST (14:15 UTC) -> closes at exactly 19:45:00 IST (14:15:00 UTC)
        self._run_cron_at(datetime(2026, 11, 25, 14, 20, 0))
        self.assertEqual(open_att.check_out, datetime(2026, 11, 25, 14, 15, 0))
        self.assertEqual(open_att.out_mode, 'auto_check_out')

    def test_post_shift_checkin_uses_tolerance_or_one_minute(self):
        # Checked in at 18:50 IST (13:20 UTC), after 18:45 IST shift end
        self.env.company.write({'auto_check_out': True, 'auto_check_out_tolerance': 1.0})
        att_with_tol = self.env['hr.attendance'].create({
            'employee_id': self.scheduled_employee.id,
            'check_in': datetime(2026, 11, 25, 13, 20, 0),  # 18:50 IST
        })
        self._run_cron_at(datetime(2026, 11, 25, 14, 19, 0))
        self.assertFalse(att_with_tol.check_out)
        self._run_cron_at(datetime(2026, 11, 25, 14, 20, 0))  # 19:50 IST
        self.assertEqual(att_with_tol.check_out, datetime(2026, 11, 25, 14, 20, 0))
        self.assertEqual(att_with_tol.out_mode, 'auto_check_out')

        # Tolerance = 0 -> closes with 1 minute duration (18:51 IST = 13:21 UTC)
        self.env.company.auto_check_out_tolerance = 0.0
        att_zero_tol = self.env['hr.attendance'].create({
            'employee_id': self.scheduled_employee.id,
            'check_in': datetime(2026, 11, 26, 13, 20, 0),  # 18:50 IST
        })
        self._run_cron_at(datetime(2026, 11, 26, 13, 20, 30))
        self.assertFalse(att_zero_tol.check_out)
        self._run_cron_at(datetime(2026, 11, 26, 13, 21, 0))
        self.assertEqual(att_zero_tol.check_out, datetime(2026, 11, 26, 13, 21, 0))
        self.assertEqual(att_zero_tol.out_mode, 'auto_check_out')

    def test_ignores_unscheduled_and_offday_attendances(self):
        self.env.company.write({'auto_check_out': True, 'auto_check_out_tolerance': 1.0})
        # Unscheduled employee on weekday
        unsched_att = self.env['hr.attendance'].create({
            'employee_id': self.unscheduled_employee.id,
            'check_in': datetime(2026, 11, 25, 4, 30, 0),
        })
        # Scheduled employee on Sunday (2026-11-29, off-day)
        offday_att = self.env['hr.attendance'].create({
            'employee_id': self.scheduled_employee.id,
            'check_in': datetime(2026, 11, 29, 4, 30, 0),
        })

        self._run_cron_at(datetime(2026, 11, 29, 20, 0, 0))
        self.assertFalse(unsched_att.check_out)
        self.assertFalse(offday_att.check_out)

