from odoo import api, fields, models
from odoo.exceptions import ValidationError


CALCULATION_TYPES = [
    ("fixed", "Fixed Amount"),
    ("fixed_hour", "Fixed Amount per Hour"),
    ("half_day", "Half Day"),
    ("full_day", "Full Day"),
    ("regularize", "Regularize"),
    ("salary_1", "1x Salary"),
    ("salary_1_5", "1.5x Salary"),
    ("salary_2", "2x Salary"),
]

FINE_CALCULATION_TYPES = CALCULATION_TYPES + [
    ("salary_minute", "Per Minute from Daily Salary"),
]


class AttendanceAutomationTemplate(models.Model):
    _name = "bambus.attendance.automation.template"
    _description = "Attendance Automation Template"
    _order = "company_id, name"

    name = fields.Char(required=True)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one(
        "res.company", required=True, default=lambda self: self.env.company, index=True
    )
    date_from = fields.Date(string="Effective From")
    date_to = fields.Date(string="Effective Until")
    employee_ids = fields.One2many(
        "hr.employee", "attendance_automation_template_id", string="Assigned Employees"
    )
    employee_count = fields.Integer(compute="_compute_employee_count")

    salary_hours_basis = fields.Selection([
        ('schedule', 'Working Schedule'),
        ('fixed', 'Fixed Hours'),
    ], string='Salary Calculation Hours Basis', required=True, default='schedule',
       help='Hours used to convert Monthly/Daily salary into per-hour or per-minute '
            'fines and salary-based overtime. Does not change actual hours or day classification.')
    salary_calculation_hours = fields.Float(
        string='Salary Calculation Hours per Day', default=8.0,
        help='Fixed working hours per day for salary conversion, excluding breaks.')

    def _salary_calculation_day_hours(self, employee, day, contract):
        self.ensure_one()
        if self.salary_hours_basis == 'fixed':
            return self.salary_calculation_hours
        calendar = contract.resource_calendar_id or employee.resource_calendar_id
        periods = employee._get_attendance_work_periods(day) if day else []
        # Non-working dates still need a rate for approved special-day work.
        return sum(max(end - start, 0.0) for start, end in periods) or calendar.hours_per_day or 8.0

    late_enabled = fields.Boolean(string="Late Entry Rule", default=True)
    partial_attendance_salary_treatment = fields.Selection([
        ('thresholds', 'Use Half/Full-Day Thresholds'),
        ('fine_only', 'Normal Day Pay Minus Approved Fines'),
    ], string='Partial Attendance Salary Treatment', required=True, default='thresholds',
       help='Monthly/Daily regular working dates only. Fine-only mode gives normal day pay '
            'for completed positive attendance and deducts saved HR-approved fines separately. '
            'Whole-day absence earns no attendance pay. Existing leave and special-day policies remain applicable.')
    reviewed_exception_day_pay = fields.Selection([
        ('actual', 'Use Actual Worked Hours'),
        ('regularize', 'Regularize Reviewed Exception Time'),
    ], string="Day Pay for Reviewed Attendance Exceptions", required=True, default='actual',
       help="Monthly/Daily only. Regularize adds the scheduled time covered by saved "
            "HR-approved or ignored exceptions to day classification. Approved fines "
            "are still deducted. Actual punches and Hourly pay stay unchanged.")
    late_grace_minutes = fields.Integer(string="Late Entry Grace (Minutes)", default=0)
    post_break_grace_minutes = fields.Integer(
        string="Post-Break Late Grace (Minutes)",
        default=0,
        help="Grace applied when an employee returns for the second or a later "
             "scheduled work session. Use zero to fine every late return minute.",
    )
    early_exit_enabled = fields.Boolean(string="Early Exit Rule", default=True)
    early_exit_grace_minutes = fields.Integer(string="Early Exit Grace (Minutes)", default=0)
    break_enabled = fields.Boolean(string="Break Rule")
    allowed_break_minutes = fields.Integer(string="Allowed Break (Minutes)", default=0)

    overtime_enabled = fields.Boolean(string="Overtime Rule", default=True)
    minimum_overtime_minutes = fields.Integer(string="Minimum Overtime (Minutes)", default=0)
    weekend_overtime = fields.Boolean(string="Weekend / Holiday Overtime")
    weekly_off_source = fields.Selection([
        ("schedule", "Assigned Working Schedule"),
        ("weekdays", "Selected Weekdays"),
    ], string="Weekly Off Source", required=True, default="schedule",
       help="Use dates with no assigned work periods, or only the weekdays selected below.")
    weekly_off_monday = fields.Boolean(string="Monday")
    weekly_off_tuesday = fields.Boolean(string="Tuesday")
    weekly_off_wednesday = fields.Boolean(string="Wednesday")
    weekly_off_thursday = fields.Boolean(string="Thursday")
    weekly_off_friday = fields.Boolean(string="Friday")
    weekly_off_saturday = fields.Boolean(string="Saturday")
    weekly_off_sunday = fields.Boolean(string="Sunday")
    monthly_paid_weekly_off = fields.Boolean(
        string="Paid Weekly Offs", default=True,
        help="Credit one normal paid day on each Monthly employee's weekly off, with "
             "or without attendance. Approved work is paid separately under the "
             "Weekly Off Policy. No leave request or leave balance is created.",
    )
    weekly_off_overtime_policy = fields.Selection([
        ("disabled", "Not Payable"),
        ("all", "All Worked Hours"),
    ], string="Weekly Off Policy", required=True, default="disabled",
       help="Controls additional overtime for worked weekly offs. This is separate "
            "from Paid Weekly Offs, which controls normal paid-day credit for Monthly employees.")
    monthly_paid_public_holiday = fields.Boolean(
        string="Paid Public Holidays", default=False,
        help="Credit one normal paid day for Monthly and Daily employees on public holidays, "
             "with or without attendance. Approved holiday work is paid separately. "
             "No leave request or leave balance is created.",
    )
    public_holiday_overtime_policy = fields.Selection([
        ("all", "All Worked Hours as Overtime"),
        ("disabled", "No Additional Overtime"),
    ], string="Public Holiday Policy", required=True, default="all",
       help="Controls how attendance worked on a configured public holiday is treated. "
            "By default, every worked hour is proposed as overtime for HR review.")
    public_holiday_calculation_type = fields.Selection(
        CALCULATION_TYPES,
        string="Public Holiday Calculation Type",
        required=True,
        default="salary_1_5",
    )
    public_holiday_rate_policy = fields.Selection([
        ("fixed", "Fixed Template Rate"),
        ("salary_slab", "Salary Range / Slab"),
        ("salary_multiplier", "Salary Multiplier"),
    ], string="Public Holiday Rate Policy", required=True, default="salary_multiplier")
    public_holiday_rate = fields.Monetary(
        string="Public Holiday Rate", currency_field="currency_id"
    )
    overtime_start_mode = fields.Selection([
        ("shift_end", "At Shift End"),
        ("offset", "Minutes After Shift End"),
        ("fixed", "Fixed Time"),
    ], required=True, default="shift_end")
    overtime_start_offset_minutes = fields.Integer(string="OT Start Offset (Minutes)")
    overtime_start_hour = fields.Float(string="Fixed OT Start")
    overtime_end_mode = fields.Selection([
        ("none", "No Limit"),
        ("fixed", "Fixed Time"),
        ("duration", "Maximum Duration"),
    ], required=True, default="none")
    overtime_end_hour = fields.Float(string="Fixed OT End")
    maximum_overtime_minutes = fields.Integer(string="Maximum OT (Minutes)")
    overtime_rounding_minutes = fields.Selection([
        ("0", "Exact Minutes"),
        ("15", "15 Minutes"),
        ("30", "30 Minutes"),
        ("60", "60 Minutes"),
    ], required=True, default="0")
    half_day_hours = fields.Float(default=4.0)
    full_day_basis = fields.Selection([
        ("schedule", "Assigned Schedule"),
        ("fixed", "Fixed Worked Hours"),
    ], required=True, default="schedule")
    full_day_hours = fields.Float(default=8.0)
    overtime_calculation_type = fields.Selection(
        CALCULATION_TYPES, required=True, default="fixed_hour"
    )
    overtime_rate_policy = fields.Selection([
        ("fixed", "Fixed Template Rate"),
        ("salary_slab", "Salary Range / Slab"),
        ("salary_multiplier", "Salary Multiplier"),
    ], required=True, default="salary_multiplier")
    overtime_salary_basis = fields.Selection([
        ("monthly", "Monthly Contract Wage"),
        ("daily", "Daily Contract Wage"),
        ("hourly", "Hourly Contract Rate"),
    ], required=True, default="monthly")
    overtime_rate = fields.Monetary(currency_field="currency_id")
    overtime_slab_ids = fields.One2many(
        "bambus.attendance.overtime.rate.slab", "template_id", string="OT Salary Slabs"
    )

    fine_calculation_type = fields.Selection(
        FINE_CALCULATION_TYPES, required=True, default="salary_minute"
    )
    fine_rate = fields.Monetary(currency_field="currency_id")

    hourly_auto_checkout_enabled = fields.Boolean(string="Enable Auto Checkout", default=False,
        help="Only Hourly employees without an employee or contract work schedule. Enabling can close overdue open punches covered by this template.")
    hourly_auto_checkout_basis = fields.Selection([
        ('hours', 'Hours After Check-In'), ('time', 'Fixed Daily Time')],
        string="Auto Checkout Basis", default='hours', required=True)
    hourly_auto_checkout_hours = fields.Float(string="Hours After Each Check-In", default=8)
    hourly_auto_checkout_time = fields.Float(string="Daily Checkout Time", default=20,
        help="Employee timezone. Uses the first occurrence after check-in; a check-in at or after this time closes the next day.")

    @api.constrains('hourly_auto_checkout_enabled', 'hourly_auto_checkout_basis',
                    'hourly_auto_checkout_hours', 'hourly_auto_checkout_time')
    def _check_hourly_auto_checkout(self):
        for template in self.filtered('hourly_auto_checkout_enabled'):
            if template.hourly_auto_checkout_basis == 'hours' and not 0 < template.hourly_auto_checkout_hours <= 24:
                raise ValidationError('Auto checkout hours must be greater than zero and at most 24.')
            if template.hourly_auto_checkout_basis == 'time' and not (0 <= template.hourly_auto_checkout_time < 24 and round(template.hourly_auto_checkout_time * 60) < 1440):
                raise ValidationError('Daily checkout time must be between 00:00 and 23:59.')

    hourly_pay_enabled = fields.Boolean(
        string="Enable Hourly Pay Review",
        help="Allow HR to review payable hours for employees whose contract wage type is Hourly.",
    )
    hourly_pay_use_template_limit = fields.Boolean(
        string="Use Template Hour Limit",
        help="Use this template's per-day billable hour limit instead of the existing contract limit.",
    )
    hourly_wage_hour_limit = fields.Float(
        string="Hourly Wage Hour Limit", default=0.0,
        help="Maximum billable hours per local day. Zero means no limit. Raw punches remain unchanged.",
    )
    hourly_pay_calculation_type = fields.Selection(
        CALCULATION_TYPES,
        string="Hourly Pay Calculation Type",
        required=True,
        default="salary_1",
        help="1x Salary uses the hourly rate configured on the employee's contract.",
    )
    hourly_pay_rate = fields.Monetary(
        string="Hourly Pay Rate / Amount", currency_field="currency_id"
    )
    currency_id = fields.Many2one(related="company_id.currency_id", readonly=True)

    @api.depends("employee_ids")
    def _compute_employee_count(self):
        for template in self:
            template.employee_count = len(template.employee_ids)

    def _salary_basis_amount(self, contract):
        self.ensure_one()
        if not contract:
            return 0.0
        if self.overtime_salary_basis == "daily":
            return float(getattr(contract, "daily_wage", 0.0) or 0.0)
        if self.overtime_salary_basis == "hourly":
            return float(getattr(contract, "hourly_rate", 0.0) or 0.0)
        return float(contract.wage or 0.0)

    def resolve_overtime_rate(self, contract):
        """Return the configured rate, salary basis, and matching slab."""
        self.ensure_one()
        salary_amount = self._salary_basis_amount(contract)
        if self.overtime_rate_policy == "fixed":
            return self.overtime_rate or 0.0, salary_amount, self.env[
                "bambus.attendance.overtime.rate.slab"
            ]
        if self.overtime_rate_policy == "salary_slab":
            slab = self.overtime_slab_ids.filtered(
                lambda item: item.salary_from <= salary_amount
                and (not item.has_maximum or salary_amount <= item.salary_to)
            )[:1]
            return (slab.rate or 0.0) if slab else 0.0, salary_amount, slab
        return 0.0, salary_amount, self.env[
            "bambus.attendance.overtime.rate.slab"
        ]

    def resolve_public_holiday_rate(self, contract):
        """Return the public-holiday rate using its independent default policy."""
        self.ensure_one()
        salary_amount = self._salary_basis_amount(contract)
        empty_slab = self.env["bambus.attendance.overtime.rate.slab"]
        if self.public_holiday_rate_policy == "fixed":
            return self.public_holiday_rate or 0.0, salary_amount, empty_slab
        if self.public_holiday_rate_policy == "salary_slab":
            slab = self.overtime_slab_ids.filtered(
                lambda item: item.salary_from <= salary_amount
                and (not item.has_maximum or salary_amount <= item.salary_to)
            )[:1]
            return (slab.rate or 0.0) if slab else 0.0, salary_amount, slab
        return 0.0, salary_amount, empty_slab

    @api.model
    def _migrate_legacy_contract_rate_policies(self):
        """Replace removed contract-rate policies with template salary rates."""
        self.search([("overtime_rate_policy", "=", "contract")]).write({
            "overtime_rate_policy": "salary_multiplier",
        })
        self.search([("public_holiday_rate_policy", "=", "contract")]).write({
            "public_holiday_rate_policy": "salary_multiplier",
        })
        return True

    @api.constrains(
        "date_from", "date_to", "late_grace_minutes", "post_break_grace_minutes",
        "early_exit_grace_minutes",
        "allowed_break_minutes", "minimum_overtime_minutes", "overtime_rate",
        "public_holiday_rate", "fine_rate", "hourly_pay_rate", "hourly_wage_hour_limit",
        "overtime_start_offset_minutes", "maximum_overtime_minutes", "half_day_hours",
        "full_day_hours", "overtime_start_hour", "overtime_end_hour",
        "salary_hours_basis", "salary_calculation_hours",
    )
    def _check_values(self):
        for template in self:
            if template.salary_hours_basis == 'fixed' and not 0 < template.salary_calculation_hours <= 24:
                raise ValidationError('Salary calculation hours must be greater than zero and no more than 24.')
            if template.date_from and template.date_to and template.date_to < template.date_from:
                raise ValidationError("Effective Until cannot be before Effective From.")
            values = (
                template.late_grace_minutes,
                template.post_break_grace_minutes,
                template.early_exit_grace_minutes,
                template.allowed_break_minutes,
                template.minimum_overtime_minutes,
                template.overtime_rate,
                template.public_holiday_rate,
                template.fine_rate,
                template.hourly_pay_rate,
                template.hourly_wage_hour_limit,
                template.overtime_start_offset_minutes,
                template.maximum_overtime_minutes,
                template.half_day_hours,
                template.full_day_hours,
            )
            if any(value < 0 for value in values):
                raise ValidationError("Automation rule values cannot be negative.")
            if not 0 <= template.overtime_start_hour < 24:
                raise ValidationError("Fixed OT Start must be between 00:00 and 23:59.")
            if not 0 <= template.overtime_end_hour < 24:
                raise ValidationError("Fixed OT End must be between 00:00 and 23:59.")


class AttendanceOvertimeRateSlab(models.Model):
    _name = "bambus.attendance.overtime.rate.slab"
    _description = "Attendance Overtime Salary Slab"
    _order = "salary_from, id"

    template_id = fields.Many2one(
        "bambus.attendance.automation.template", required=True, ondelete="cascade", index=True
    )
    company_id = fields.Many2one(related="template_id.company_id", store=True, readonly=True)
    currency_id = fields.Many2one(related="template_id.currency_id", readonly=True)
    salary_from = fields.Monetary(required=True, currency_field="currency_id")
    has_maximum = fields.Boolean(string="Has Maximum", default=True)
    salary_to = fields.Monetary(currency_field="currency_id")
    rate = fields.Monetary(string="OT Rate / Hour", required=True, currency_field="currency_id")

    @api.constrains("salary_from", "salary_to", "has_maximum", "rate", "template_id")
    def _check_salary_ranges(self):
        for slab in self:
            if slab.salary_from < 0 or slab.rate < 0:
                raise ValidationError("Salary limits and overtime rates cannot be negative.")
            if slab.has_maximum and slab.salary_to < slab.salary_from:
                raise ValidationError("To Salary cannot be lower than From Salary.")
            siblings = slab.template_id.overtime_slab_ids.sorted("salary_from")
            open_ended = siblings.filtered(lambda item: not item.has_maximum)
            if len(open_ended) > 1:
                raise ValidationError("Only one open-ended overtime salary slab is allowed.")
            previous = False
            for item in siblings:
                if previous and (
                    not previous.has_maximum or item.salary_from <= previous.salary_to
                ):
                    raise ValidationError("Overtime salary slabs cannot overlap.")
                previous = item


class ResCompany(models.Model):
    _inherit = "res.company"

    attendance_automation_template_id = fields.Many2one(
        "bambus.attendance.automation.template",
        string="Default Attendance Automation",
        domain="[('company_id', '=', id)]",
    )


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    attendance_automation_template_id = fields.Many2one(
        "bambus.attendance.automation.template",
        string="Attendance Automation",
        domain="[('company_id', '=', company_id)]",
        groups="hr.group_hr_user",
    )

    def _is_attendance_weekly_off(self, day):
        self.ensure_one()
        day = fields.Date.to_date(day)
        template = self._get_attendance_automation_template(day)
        if template and template.weekly_off_source == "weekdays":
            field_names = (
                "weekly_off_monday", "weekly_off_tuesday", "weekly_off_wednesday",
                "weekly_off_thursday", "weekly_off_friday", "weekly_off_saturday",
                "weekly_off_sunday",
            )
            return bool(template[field_names[day.weekday()]])
        return super()._is_attendance_weekly_off(day)

    def _is_paid_attendance_weekly_off(self, day, contract, ignore_withholding=False):
        if not super()._is_paid_attendance_weekly_off(day, contract):
            return False
        template = self._get_attendance_automation_template(day)
        return ((not template or template.monthly_paid_weekly_off)
                and (ignore_withholding or not self._is_paid_day_withheld(day, "weekly_off")))

    def _is_paid_attendance_public_holiday(self, day, contract, ignore_withholding=False):
        self.ensure_one()
        day = fields.Date.to_date(day)
        if not (contract and contract.employee_id == self and contract.company_id == self.company_id
                and contract.wage_type in ('monthly', 'daily')
                and (not contract.date_start or day >= contract.date_start)
                and (not contract.date_end or day <= contract.date_end)):
            return False
        template = self._get_attendance_automation_template(day)
        return bool(template and template.monthly_paid_public_holiday
                    and (ignore_withholding or not self._is_paid_day_withheld(day, "public_holiday")))

    def _get_attendance_hourly_limit(self, day, contract):
        template = self._get_attendance_automation_template(day)
        if template and template.hourly_pay_use_template_limit:
            return template.hourly_wage_hour_limit
        return super()._get_attendance_hourly_limit(day, contract)

    def _get_attendance_automation_template(self, day=None):
        self.ensure_one()
        day = fields.Date.to_date(day or fields.Date.context_today(self))
        candidates = (
            self.attendance_automation_template_id,
            self.company_id.attendance_automation_template_id,
        )
        for template in candidates:
            if (
                template
                and template.active
                and (not template.date_from or template.date_from <= day)
                and (not template.date_to or template.date_to >= day)
            ):
                return template
        return self.env["bambus.attendance.automation.template"]
