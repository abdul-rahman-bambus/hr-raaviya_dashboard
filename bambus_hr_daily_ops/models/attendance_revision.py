"""Invalidate affected financial decisions after real punch changes, retaining evidence."""
from copy import deepcopy

from odoo import api, fields, models, _
from odoo.exceptions import UserError


_DEFER_PUNCH_VALIDATION = object()


class AttendanceRevision(models.Model):
    _inherit = 'hr.attendance'

    @api.constrains('check_in', 'check_out', 'employee_id', 'missing_checkout')
    def _check_validity(self):
        if self.env.context.get('_defer_dashboard_punch_validation') is not _DEFER_PUNCH_VALIDATION:
            super()._check_validity()

    def _save_dashboard_punch_batch(self, updates, additions, deletions, reason):
        """Validate and audit the final set of punches as one manual correction."""
        edited = self.browse(list(updates))
        affected = edited | self.browse(deletions)
        before = affected._revision_punches()
        keys = affected._revision_keys()
        model = self.env['hr.attendance'].with_context(
            attendance_change_reason=reason, bambus_attendance_event_source='manual',
        )
        for values in additions:
            keys |= model.new(values)._revision_keys()
        for punch in edited:
            keys |= model.new(dict({
                'employee_id': punch.employee_id.id,
                'check_in': punch.check_in, 'check_out': punch.check_out,
            }, **updates[punch.id]))._revision_keys()
        snapshots = model._revision_before(keys)
        batch = model.with_context(bambus_skip_recompute=True,
                                   _defer_dashboard_punch_validation=_DEFER_PUNCH_VALIDATION)
        # Adjacent punches can move together across their old boundaries.
        # Native overlap checks must see the final intervals.
        if deletions:
            batch.browse(deletions).unlink()
        for punch_id, values in updates.items():
            batch.browse(punch_id).write(values)
        added = batch.create(additions) if additions else batch.browse()
        changed = model.browse([*updates, *added.ids])
        changed._check_validity()
        model.flush_model(['worked_hours', 'check_in', 'check_out', 'employee_id'])
        model._bambus_recompute_impacted(keys)
        saved = changed.sorted(lambda punch: (punch.check_in, punch.id))
        operation = 'deleted' if not saved else 'updated'
        model._revision_finish(keys, snapshots, before, saved._revision_punches(), operation)

    def _revision_keys(self):
        return {(att.employee_id.id, att._bambus_local_day(value))
                for att in self if att.employee_id
                for value in (att.check_in, att.check_out) if value}

    def _revision_punches(self):
        return [{'id': att.id, 'employee_id': att.employee_id.id,
                 'check_in': fields.Datetime.to_string(att.check_in) or False,
                 'check_out': fields.Datetime.to_string(att.check_out) or False} for att in self]

    def _revision_proposal(self, review):
        punches = review._review_attendances()
        components = review.employee_id._attendance_exception_components(review.date)
        fine = sum(punches.mapped('bambus_fine_hours'))
        if review.employee_id._fine_only_attendance_context(review.date) is not None:
            fine = sum(item['hours'] for item in (components or {}).values())
        return {
            'has_punches': bool(punches),
            'overtime': {'hours': round(max(sum(punches.mapped('overtime_hours')), 0), 6),
                         'amount': round(sum(punches.mapped('bambus_overtime_amount')), 6)},
            'fine': {'hours': round(fine, 6),
                     'amount': round(sum(punches.mapped('bambus_fine_amount')), 6),
                     'components': components,
                     'late': sum(punches.mapped('bambus_late_minutes')),
                     'early': sum(punches.mapped('bambus_early_leave_minutes')),
                     'gap': sum(punches.mapped('bambus_gap_minutes'))},
        }

    def _revision_before(self, keys):
        snapshots = {}
        for employee_id, day in sorted(keys):
            review = self.env['bambus.attendance.day.review'].sudo().search([
                ('employee_id', '=', employee_id), ('date', '=', day)], limit=1)
            if review:
                # Serialize a simultaneous punch edit and HR approval on this day.
                self.env.cr.execute('SELECT id FROM bambus_attendance_day_review WHERE id = %s FOR UPDATE', [review.id])
                review.invalidate_recordset()
                snapshots[(employee_id, day)] = (review, deepcopy(self._revision_proposal(review)))
        return snapshots

    def _revision_event_source(self, values):
        source = self.env.context.get('bambus_attendance_event_source')
        if source in ('manual', 'routine'):
            return source
        # Explicit modes describe this operation; never infer an HR edit's
        # source from the modes already stored on a kiosk-created attendance.
        modes = [values.get(mode) for field, mode in (('check_in', 'in_mode'), ('check_out', 'out_mode'))
                 if field in values]
        return 'routine' if modes and all(mode in ('kiosk', 'systray', 'technical', 'auto_check_out')
                                         for mode in modes) else 'manual'

    def _revision_finish(self, keys, snapshots, previous, current, operation, sources=None):
        if previous == current:
            return
        Audit = self.env['bambus.hr.attendance.time.audit'].sudo()
        reason = self.env.context.get('attendance_change_reason') or _('Punch %s', operation)
        for employee_id, day in sorted(keys):
            old = next((row for row in previous if row['employee_id'] == employee_id), {})
            new = next((row for row in current if row['employee_id'] == employee_id), {})
            before_rows = [row for row in previous if row['employee_id'] == employee_id]
            after_rows = [row for row in current if row['employee_id'] == employee_id]
            event_sources = {(sources or {}).get(row['id'], 'manual') for row in before_rows + after_rows}
            event_source = event_sources.pop() if len(event_sources) == 1 else 'manual'
            details = reason
            if max(len(before_rows), len(after_rows)) > 1:
                details += ' | Before: ' + str(before_rows) + ' | After: ' + str(after_rows)
            Audit.create({'employee_id': employee_id, 'date': day, 'adjustment_type': 'attendance',
                'previous_check_in': old.get('check_in'), 'previous_check_out': old.get('check_out'),
                'check_in': new.get('check_in'), 'check_out': new.get('check_out'),
                'updated_by_id': self.env.uid, 'event_source': event_source, 'change_details': details,
                'punch_changes': {'operation': operation,
                    'before': [row for row in previous if row['employee_id'] == employee_id],
                    'after': [row for row in current if row['employee_id'] == employee_id]}})
            if (employee_id, day) not in snapshots:
                continue
            review, before = snapshots[(employee_id, day)]
            after = self._revision_proposal(review)
            for kind in ('fine', 'overtime'):
                state = review[kind + '_state']
                lost_approved_basis = (
                    before['has_punches'] and not after['has_punches'] and state == 'approved'
                    and (review[kind + '_hours'] or review[kind + '_amount'])
                )
                if state not in ('approved', 'rejected') or (before[kind] == after[kind] and not lost_approved_basis):
                    continue
                saved = review._revision_decision(kind)
                hours = max(after[kind]['hours'], 0)
                Audit.create({'employee_id': employee_id, 'date': day, 'adjustment_type': kind,
                    'previous_hours': saved['hours'], 'adjusted_hours': hours,
                    'updated_by_id': self.env.uid, 'event_source': event_source, 'previous_review': saved,
                    'current_proposal': after[kind],
                    'change_details': _('%s requires re-review after punch correction. Previous %s: %.2f; new calculated proposal: %.2f. Previous reviewer: %s. Reason: %s',
                        kind.title(), saved['state'], saved['amount'], after[kind]['amount'], saved['reviewer'] or '-', reason)})
                values = {kind + '_state': 'submitted', kind + '_re_review_required': True,
                          kind + '_hours': hours, kind + '_detected_hours': hours,
                          kind + '_amount': 0, kind + '_calculation_type': False, kind + '_rate': 0}
                if kind == 'fine':
                    values['fine_review_data'] = {}
                else:
                    values.update(overtime_template_id=False, overtime_slab_id=False,
                        overtime_resolved_rate=0, overtime_salary_basis_amount=0,
                        overtime_rate_override_reason=False)
                review.write(values)
        # Derived attendance review columns may have been cached before invalidation.
        self.env['hr.attendance'].invalidate_model([
            'bambus_fine_review_state', 'bambus_overtime_review_state',
            'bambus_approved_fine_hours', 'bambus_approved_fine_amount',
            'bambus_approved_overtime_hours', 'bambus_approved_overtime_amount'])

    @api.model_create_multi
    def create(self, vals_list):
        if self.env.context.get('bambus_skip_recompute'):
            return super().create(vals_list)
        keys = set()
        defaults = self.default_get(['employee_id', 'check_in', 'check_out'])
        for vals in vals_list:
            keys |= self.new(dict(defaults, **vals))._revision_keys()
        snapshots = self._revision_before(keys)
        records = super().create(vals_list)
        records._revision_finish(keys | records._revision_keys(), snapshots, [], records._revision_punches(), 'created',
                                 {record.id: self._revision_event_source(values) for record, values in zip(records, vals_list)})
        return records

    def write(self, vals):
        if self.env.context.get('bambus_skip_recompute') or not {'check_in', 'check_out', 'employee_id'} & vals.keys():
            return super().write(vals)
        keys = self._revision_keys()
        for att in self:
            keys |= self.new(dict(employee_id=vals.get('employee_id', att.employee_id.id),
                check_in=vals.get('check_in', att.check_in), check_out=vals.get('check_out', att.check_out)))._revision_keys()
        snapshots = self._revision_before(keys)
        previous = self._revision_punches()
        result = super().write(vals)
        self._revision_finish(keys | self._revision_keys(), snapshots, previous, self._revision_punches(), 'updated',
                              {record.id: self._revision_event_source(vals) for record in self})
        return result

    def unlink(self):
        if self.env.context.get('bambus_skip_recompute'):
            return super().unlink()
        keys = self._revision_keys()
        snapshots = self._revision_before(keys)
        previous = self._revision_punches()
        result = super().unlink()
        self.env['hr.attendance']._revision_finish(keys, snapshots, previous, [], 'deleted')
        return result


class ReviewRevision(models.Model):
    _inherit = 'bambus.attendance.day.review'

    fine_re_review_required = fields.Boolean(readonly=True, copy=False)
    overtime_re_review_required = fields.Boolean(readonly=True, copy=False)

    def _revision_decision(self, kind):
        self.ensure_one()
        return {'state': self[kind + '_state'], 'hours': self[kind + '_hours'],
                'amount': self[kind + '_amount'], 'calculation_type': self[kind + '_calculation_type'],
                'rate': self[kind + '_rate'], 'note': self[kind + '_note'],
                'reviewer': self[kind + '_updated_by_id'].display_name,
                'reviewer_id': self[kind + '_updated_by_id'].id,
                'reviewed_on': fields.Datetime.to_string(self[kind + '_updated_on']) or False,
                'decisions': deepcopy(self.fine_review_data) if kind == 'fine' else {}}

    def write(self, vals):
        vals = dict(vals)
        for kind in ('fine', 'overtime'):
            if vals.get(kind + '_state') in ('approved', 'rejected'):
                vals[kind + '_re_review_required'] = False
        pending = {kind: {record.id: record._revision_decision(kind) for record in self
                          if record[kind + '_re_review_required']}
                   for kind in ('fine', 'overtime') if vals.get(kind + '_state') in ('approved', 'rejected')}
        result = super().write(vals)
        for kind, snapshots in pending.items():
            for record in self.filtered(lambda row: row.id in snapshots):
                before, after = snapshots[record.id], record._revision_decision(kind)
                self.env['bambus.hr.attendance.time.audit'].sudo().create({
                    'employee_id': record.employee_id.id, 'date': record.date, 'adjustment_type': kind,
                    'previous_hours': before['hours'], 'adjusted_hours': after['hours'],
                    'updated_by_id': self.env.uid, 'previous_review': before, 'current_proposal': after,
                    'change_details': _('%s re-review completed: %s; amount %.2f. Note: %s',
                        kind.title(), after['state'], after['amount'], after['note'] or '-')})
        return result


class RevisionAudit(models.Model):
    _inherit = 'bambus.hr.attendance.time.audit'

    event_source = fields.Selection([
        ('legacy', 'Source not recorded'), ('manual', 'Manual HR change'),
        ('routine', 'Routine punch event'),
    ], required=True, default='legacy', readonly=True, copy=False)

    def _belongs_to_dashboard_attendance_day(self, day):
        """Project punch audits onto check-in dates, as dashboard cards do.

        Revision keys also include checkout days for financial invalidation.
        Those immutable audit copies must not look like new punches/HR edits
        on an otherwise empty next day. Keep both old/new check-in dates for
        moves, and retain deletion history even when no live punch remains.
        """
        self.ensure_one()
        if self.adjustment_type != 'attendance':
            return True
        changes = self.punch_changes or {}
        rows = changes.get('before', []) + changes.get('after', [])
        stamps = [row['check_in'] for row in rows
                  if row.get('employee_id') == self.employee_id.id and row.get('check_in')]
        if not stamps:
            stamps = [stamp for stamp in (self.previous_check_in, self.check_in) if stamp]
        if not stamps:
            return True  # Preserve ambiguous legacy evidence, never guess.
        return any(fields.Datetime.context_timestamp(
            self, fields.Datetime.to_datetime(stamp)).date() == fields.Date.to_date(day)
            for stamp in stamps)

    def _is_routine_dashboard_event(self, attendances):
        self.ensure_one()
        if self.event_source == 'routine':
            return True
        if self.event_source != 'legacy' or self.adjustment_type != 'attendance':
            return False
        # Only suppress an old event when it corroborates a kiosk photo punch
        # at the same time. Ambiguous historical corrections stay visible.
        changes = self.punch_changes or {}
        before, after = changes.get('before', []), changes.get('after', [])
        if len(after) != 1:
            return False
        old, new = before[0] if len(before) == 1 else {}, after[0]
        if changes.get('operation') == 'created' and not before:
            field, mode, photo = 'check_in', 'in_mode', 'recognized_face_checkin'
        elif (changes.get('operation') == 'updated' and len(before) == 1
              and old.get('id') == new.get('id') and old.get('employee_id') == new.get('employee_id')
              and old.get('check_in') == new.get('check_in') and not old.get('check_out')):
            field, mode, photo = 'check_out', 'out_mode', 'recognized_face_checkout'
        else:
            return False
        punch_time = fields.Datetime.to_datetime(new.get(field))
        # Dashboard grouping uses lists; direct callers may supply recordsets.
        attendance = next((row for row in attendances if row.id == new.get('id')), None)
        return bool(attendance and punch_time and attendance[field] == punch_time
                    and attendance[mode] == 'kiosk' and photo in attendance._fields
                    and attendance.with_context(bin_size=True)[photo]
                    and abs((self.create_date - punch_time).total_seconds()) <= 300)

    previous_review = fields.Json(readonly=True, copy=False)
    current_proposal = fields.Json(readonly=True, copy=False)
    punch_changes = fields.Json(readonly=True, copy=False)
    change_details = fields.Text(readonly=True)

    def write(self, vals):
        raise UserError(_('Attendance audit entries cannot be edited. Record a new correction instead.'))

    def unlink(self):
        raise UserError(_('Attendance audit entries cannot be deleted.'))


class RevisionPayslip(models.Model):
    _inherit = 'hr.payslip'

    def action_compute_sheet(self):
        for slip in self.filtered(lambda item: item.state in ('draft', 'verify')):
            pending = self.env['bambus.attendance.day.review'].sudo().search([
                ('employee_id', '=', slip.employee_id.id), ('company_id', '=', slip.company_id.id),
                ('date', '>=', slip.date_from), ('date', '<=', slip.date_to), '|',
                ('fine_re_review_required', '=', True), ('overtime_re_review_required', '=', True)], limit=1)
            if pending:
                raise UserError(_('Review corrected attendance for %s on %s before recomputing or confirming this payslip.',
                                  slip.employee_id.name, pending.date))
        return super().action_compute_sheet()
