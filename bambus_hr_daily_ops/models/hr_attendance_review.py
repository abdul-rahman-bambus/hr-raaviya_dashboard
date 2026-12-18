from collections import defaultdict
from datetime import timedelta

from odoo import api, fields, models


REVIEW_STATES = [
    ("draft", "No Exception"),
    ("submitted", "Needs Review"),
    ("approved", "Updated by HR"),
    ("rejected", "Excluded"),
]

PUNCH_LOG_SUM_FIELDS = (
    "bambus_overtime_amount",
    "bambus_approved_overtime_hours",
    "bambus_approved_overtime_amount",
    "bambus_approved_fine_hours",
    "bambus_approved_fine_amount",
)


class HrAttendance(models.Model):
    _inherit = "hr.attendance"

    bambus_employee_profile_write_date = fields.Datetime(
        related="employee_id.write_date", readonly=True, compute_sudo=False,
    )

    bambus_review_line_id = fields.Many2one(
        "bambus.attendance.day.review",
        string="HR Review",
        compute="_compute_bambus_review_values",
        compute_sudo=True,
    )
    bambus_review_is_daily_summary = fields.Boolean(
        string="Daily Review Row",
        compute="_compute_bambus_review_values",
        compute_sudo=True,
    )
    bambus_overtime_review_state = fields.Selection(
        REVIEW_STATES,
        string="OT Review Status",
        compute="_compute_bambus_review_values",
        compute_sudo=True,
    )
    bambus_fine_review_state = fields.Selection(
        REVIEW_STATES,
        string="Fine Review Status",
        compute="_compute_bambus_review_values",
        compute_sudo=True,
    )
    bambus_approved_overtime_hours = fields.Float(
        string="HR Approved OT",
        compute="_compute_bambus_review_values",
        compute_sudo=True,
        digits=(16, 6),
    )
    bambus_approved_overtime_amount = fields.Monetary(
        string="HR Approved OT Amount",
        currency_field="currency_id",
        compute="_compute_bambus_review_values",
        compute_sudo=True,
    )
    bambus_approved_fine_hours = fields.Float(
        string="HR Approved Fine",
        compute="_compute_bambus_review_values",
        compute_sudo=True,
        digits=(16, 6),
    )
    bambus_approved_fine_amount = fields.Monetary(
        string="HR Approved Fine Amount",
        currency_field="currency_id",
        compute="_compute_bambus_review_values",
        compute_sudo=True,
    )

    @api.model
    def get_views(self, views, options=None):
        result = super().get_views(views, options)
        if "list" in result["views"]:
            list_fields = result["models"][self._name]["fields"]
            for name in PUNCH_LOG_SUM_FIELDS:
                if name in list_fields:
                    list_fields[name]["aggregator"] = "sum"
        return result

    @api.model
    def _web_read_group(self, domain, fields, groupby, limit=None, offset=0, orderby=False, lazy=True):
        sum_fields = [name for name in PUNCH_LOG_SUM_FIELDS if f"{name}:sum" in fields]
        if not sum_fields:
            return super()._web_read_group(domain, fields, groupby, limit, offset, orderby, lazy)

        # SQL can group the punch IDs using the normal access rules and filters.
        # Read the live values in one batch so the existing daily-summary row
        # still determines which punch carries the approval for a split day.
        computed_specs = {f"{name}:sum" for name in sum_fields}
        specs = [spec for spec in fields if spec not in computed_specs]
        groups = super()._web_read_group(
            domain, [*specs, "bambus_group_punches:recordset(id)"],
            groupby, limit, offset, orderby, lazy,
        )
        punches_by_group = [group.pop("bambus_group_punches").ids for group in groups]
        punches = self.browse([punch_id for ids in punches_by_group for punch_id in ids])
        monetary_fields = {name for name in sum_fields if self._fields[name].type == "monetary"}
        read_fields = [*sum_fields, "currency_id"] if monetary_fields else sum_fields
        # These values also depend on review records outside the punch model.
        punches.invalidate_recordset(sum_fields, flush=False)
        values_by_id = {row["id"]: row for row in punches.read(read_fields, load=None)}
        for group, punch_ids in zip(groups, punches_by_group):
            rows = [values_by_id[punch_id] for punch_id in punch_ids]
            currencies = {row["currency_id"] for row in rows} if monetary_fields else set()
            for name in sum_fields:
                if name not in monetary_fields or len(currencies) <= 1:
                    group[name] = sum(row[name] for row in rows)
        return groups

    @api.depends("employee_id", "check_in", "check_out")
    def _compute_bambus_review_values(self):
        for attendance in self:
            attendance.bambus_review_line_id = False
            attendance.bambus_review_is_daily_summary = False
            attendance.bambus_overtime_review_state = "draft"
            attendance.bambus_fine_review_state = "draft"
            attendance.bambus_approved_overtime_hours = 0.0
            attendance.bambus_approved_overtime_amount = 0.0
            attendance.bambus_approved_fine_hours = 0.0
            attendance.bambus_approved_fine_amount = 0.0

        candidates = self.filtered(lambda item: item.employee_id and item.check_in)
        if not candidates:
            return

        records_by_key = defaultdict(lambda: self.env["hr.attendance"])
        requested_keys = set()
        for attendance in candidates:
            day = attendance._bambus_local_day(attendance.check_in)
            key = (attendance.employee_id.id, day)
            records_by_key[key] |= attendance
            requested_keys.add(key)

        days = [day for _employee_id, day in requested_keys]
        search_start = fields.Datetime.to_datetime(min(days)) - timedelta(days=1)
        search_end = fields.Datetime.to_datetime(max(days)) + timedelta(days=2)
        day_records = self.sudo().search([
            ("employee_id", "in", candidates.employee_id.ids),
            ("check_in", ">=", search_start),
            ("check_in", "<", search_end),
        ])
        # During a form onchange ``self`` contains NewId pseudo-records while
        # the search returns their persisted origins. Keep the edited version
        # and do not mix it with the database version of the same attendance.
        candidate_origin_ids = set(candidates._origin.ids)
        for attendance in day_records:
            if attendance.id in candidate_origin_ids:
                continue
            key = (
                attendance.employee_id.id,
                attendance._bambus_local_day(attendance.check_in),
            )
            if key in requested_keys:
                records_by_key[key] |= attendance

        lines = self.env["bambus.attendance.day.review"].sudo().search([
            ("employee_id", "in", candidates.employee_id.ids),
            ("date", ">=", min(days)),
            ("date", "<=", max(days)),
        ])
        line_by_key = {(line.employee_id.id, line.date): line for line in lines}

        for key, records in records_by_key.items():
            line = line_by_key.get(key)
            if not line:
                continue
            # Do not use ``recordset.sorted`` here. During an onchange Odoo
            # can keep an integer database ID and a NewId pseudo-record in the
            # same recordset; recordset.sorted rebuilds the result from those
            # IDs and may try to compare the incompatible ID types. We only
            # need the session with the latest attendance time, so Python's
            # max can return that record directly without sorting record IDs.
            last = max(records, key=lambda item: item.check_out or item.check_in)
            if last not in self:
                continue
            last.bambus_review_line_id = line
            last.bambus_review_is_daily_summary = True
            last.bambus_overtime_review_state = line.overtime_state or "draft"
            last.bambus_fine_review_state = line.fine_state or "draft"
            if line.overtime_state == "approved":
                last.bambus_approved_overtime_hours = line.overtime_hours
                last.bambus_approved_overtime_amount = line.overtime_amount
            if line.fine_state == "approved":
                last.bambus_approved_fine_hours = line.fine_hours
                last.bambus_approved_fine_amount = line.fine_amount
