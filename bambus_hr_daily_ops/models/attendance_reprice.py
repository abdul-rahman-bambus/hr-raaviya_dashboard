from calendar import monthrange
from copy import deepcopy
from hashlib import sha256
import json

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .hr_sheet_wizards import SALARY_ADJUSTMENT_TYPES, salary_adjustment_amount


class AttendanceRepriceWizard(models.TransientModel):
    _name = "bambus.attendance.reprice.wizard"
    _description = "Recalculate Approved Attendance Amounts"

    company_id = fields.Many2one("res.company", default=lambda self: self.env.company, required=True)
    date_from = fields.Date(required=True)
    date_to = fields.Date(required=True)
    preview = fields.Text(readonly=True)
    preview_signature = fields.Char(readonly=True, copy=False)

    @api.onchange("company_id", "date_from", "date_to")
    def _clear_preview(self):
        self.preview = self.preview_signature = False

    def _approved_reviews(self):
        self.ensure_one()
        if not self.env.user.has_group("hr.group_hr_manager") or self.company_id not in self.env.companies:
            raise UserError(_("Only HR managers can recalculate approvals for the selected company."))
        if not self.date_from or not self.date_to or self.date_from > self.date_to:
            raise UserError(_("Enter a valid date range."))
        return self.env["bambus.attendance.day.review"].search([
            ("company_id", "=", self.company_id.id),
            ("date", ">=", self.date_from),
            ("date", "<=", self.date_to),
            "|", ("fine_state", "=", "approved"), ("overtime_state", "=", "approved"),
        ], order="id")

    def _payslips(self, reviews):
        return self.env["hr.payslip"].sudo().search([
            ("company_id", "=", self.company_id.id),
            ("employee_id", "in", reviews.employee_id.ids),
            ("date_from", "<=", self.date_to),
            ("date_to", ">=", self.date_from),
            ("state", "!=", "cancel"),
        ])

    def _plan(self, reviews, payslips):
        plan = {}
        protected = skipped = 0
        done_dates = {}
        for slip in payslips.filtered(lambda slip: slip.state == "done"):
            done_dates.setdefault(slip.employee_id.id, []).append((slip.date_from, slip.date_to))
        rate_helper = self.env["bambus.hr.overtime.wizard"]
        for review in reviews:
            contract = review.contract_id
            if not contract:
                skipped += 1
                continue
            if contract.wage_type != "monthly":
                continue
            if any(start <= review.date <= end for start, end in done_dates.get(review.employee_id.id, ())):
                protected += 1
                continue
            daily, hourly = rate_helper._contract_rates(review)
            if not daily or not hourly:
                skipped += 1
                continue
            old_factor = 30 / monthrange(review.date.year, review.date.month)[1]
            changes, ambiguous = review._month_rate_updates(daily, hourly, old_factor)
            skipped += ambiguous
            if changes:
                plan[review.id] = changes
        return plan, protected, skipped

    def _signature(self, plan, protected, skipped):
        data = (self.company_id.id, self.date_from, self.date_to, plan, protected, skipped)
        return sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()

    def action_preview(self):
        reviews = self._approved_reviews()
        plan, protected, skipped = self._plan(reviews, self._payslips(reviews))
        self.preview_signature = self._signature(plan, protected, skipped) if plan else False
        delta = {kind: sum(values[kind + "_amount"] - reviews.browse(record_id)[kind + "_amount"]
                           for record_id, values in plan.items() if kind + "_amount" in values)
                 for kind in ("fine", "overtime")}
        self.preview = _(
            "Review dates to update: %(total)s\n"
            "Fine approvals: %(fine)s (deduction change: %(fine_delta).2f %(currency)s)\n"
            "Overtime approvals: %(ot)s (pay change: %(ot_delta).2f %(currency)s)\n"
            "Review dates covered by finalized payslips: %(protected)s\n"
            "Items with missing or unmatched original rates: %(skipped)s",
            total=len(plan),
            fine=sum("fine_amount" in values for values in plan.values()),
            ot=sum("overtime_amount" in values for values in plan.values()),
            fine_delta=delta["fine"], ot_delta=delta["overtime"], currency=self.company_id.currency_id.name,
            protected=protected, skipped=skipped,
        )
        action = self.env["ir.actions.actions"]._for_xml_id("bambus_hr_daily_ops.action_attendance_reprice")
        return dict(action, res_id=self.id)

    def action_apply(self):
        reviews = self._approved_reviews()
        if not self.preview_signature:
            raise UserError(_("Preview the changes before applying them."))
        reviews.check_access("write")
        payslips = self._payslips(reviews)
        # Serialize with approval edits and payslip confirmation for this batch.
        if payslips:
            self.env.cr.execute(
                "SELECT id FROM hr_payslip WHERE id IN %s ORDER BY id FOR UPDATE", [tuple(payslips.ids)]
            )
        if reviews:
            self.env.cr.execute(
                "SELECT id FROM bambus_attendance_day_review WHERE id IN %s ORDER BY id FOR UPDATE",
                [tuple(reviews.ids)],
            )
        payslips.invalidate_recordset(["state"])
        reviews.invalidate_recordset()
        plan, protected, skipped = self._plan(reviews, payslips)
        if self.preview_signature != self._signature(plan, protected, skipped):
            raise UserError(_("The approvals or payroll changed. Preview the updated amounts before applying."))
        audits = []
        for review in reviews.browse(list(plan)):
            values = plan[review.id]
            before = {kind: review._revision_decision(kind) for kind in ("fine", "overtime")
                      if kind + "_amount" in values}
            review.write(values)
            for kind, previous in before.items():
                current = review._revision_decision(kind)
                audits.append({
                    "employee_id": review.employee_id.id, "date": review.date, "adjustment_type": kind,
                    "event_source": "manual", "previous_hours": previous["hours"],
                    "adjusted_hours": current["hours"], "previous_review": previous,
                    "current_proposal": current,
                    "change_details": _("Recalculated with the 30-day monthly salary rate."),
                })
        self.env["bambus.hr.attendance.time.audit"].create(audits)
        return {"type": "ir.actions.client", "tag": "display_notification", "params": {
            "type": "success",
            "message": _("Updated %s approvals. Run Compute Sheet on the affected draft payslips.", len(audits)),
            "next": {"type": "ir.actions.act_window_close"},
        }}


class AttendanceReviewReprice(models.Model):
    _inherit = "bambus.attendance.day.review"

    def _month_rate_updates(self, daily, hourly, old_factor):
        self.ensure_one()
        currency = self.currency_id

        def reprice(method, hours, saved):
            new = currency.round(salary_adjustment_amount(method, hours, daily, hourly))
            if currency.compare_amounts(saved, new) == 0:
                return saved
            old = salary_adjustment_amount(method, hours, daily * old_factor, hourly * old_factor)
            return new if currency.compare_amounts(saved, old) == 0 else None

        values = {}
        unmatched = 0
        if (self.overtime_state == "approved" and not self.overtime_re_review_required
                and self.overtime_calculation_type in SALARY_ADJUSTMENT_TYPES):
            amount = reprice(self.overtime_calculation_type, self.overtime_hours, self.overtime_amount)
            if amount is None:
                unmatched += 1
            elif amount != self.overtime_amount:
                values["overtime_amount"] = amount

        if self.fine_state != "approved" or self.fine_re_review_required:
            return values, unmatched
        if self.fine_review_data:
            decisions = deepcopy(self.fine_review_data)
            changed = False
            for component in decisions.values():
                method = component.get("calculation_type")
                if component.get("state") != "approved" or method not in SALARY_ADJUSTMENT_TYPES:
                    continue
                saved = component.get("amount", 0.0)
                amount = reprice(method, component.get("hours", 0.0), saved)
                if amount is None:
                    unmatched += 1
                elif amount != saved:
                    component["amount"] = amount
                    changed = True
            if changed:
                # Preserve fixed components and any unmatched approvals in the total.
                difference = sum(component.get("amount", 0.0) - self.fine_review_data[kind].get("amount", 0.0)
                                 for kind, component in decisions.items())
                amount = currency.round(self.fine_amount + difference)
                values.update(fine_review_data=decisions, fine_amount=amount)
                if self.fine_calculation_type == "fixed":
                    values["fine_rate"] = amount
        elif self.fine_calculation_type in SALARY_ADJUSTMENT_TYPES:
            amount = reprice(self.fine_calculation_type, self.fine_hours, self.fine_amount)
            if amount is None:
                unmatched += 1
            elif amount != self.fine_amount:
                values["fine_amount"] = amount
                if self.fine_calculation_type == "salary_minute":
                    values["fine_rate"] = hourly / 60
        return values, unmatched
