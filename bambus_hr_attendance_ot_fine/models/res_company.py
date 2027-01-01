from odoo import fields, models

class ResCompany(models.Model):
    _inherit = "res.company"

    bambus_ot_mode = fields.Selection([
        ("odoo", "Default"),
        ("custom", "Custom (Worked - Scheduled - Late)"),
    ], default="odoo", string="Overtime Mode")

    monthly_basic_pay_policy = fields.Selection([
        ("legacy", "Existing Raaviya calculation"),
        ("calendar", "Calendar Month"),
        ("fixed_30_deduction", "Every Month 30 Days (Deduct Unpaid Days)"),
        ("exclude_weekly_offs", "Exclude Weekly Offs"),
    ], string="Monthly Basic Pay Calculation", default="legacy", required=True,
        help="Monthly basic pay only. Existing behavior is preserved until a new "
             "policy is selected. Recompute draft payslips to apply it.")
