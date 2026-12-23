import io

import xlsxwriter

from odoo import _, models

from .payroll_review import IDENTITY


PAYSLIP_COLUMNS = IDENTITY + [
    ('payslip', 'Payslip', 'text'), ('date_from', 'Period From', 'date'), ('date_to', 'Period To', 'date'),
    ('state', 'Payslip Status', 'text'), ('credit', 'Credit Note', 'text'),
]
SUMMARY_COLUMNS = IDENTITY + [
    ('fine', 'Attendance Fine', 'money'), ('advance', 'Loan / Salary Advance', 'money'),
    ('other', 'Other Deductions', 'money'), ('deduction', 'Total Deductions', 'money'),
]
RULE_COLUMNS = PAYSLIP_COLUMNS + [
    ('rule_code', 'Deduction Code', 'text'), ('rule', 'Deduction', 'text'), ('deduction', 'Amount', 'money'),
]
FINE_COLUMNS = PAYSLIP_COLUMNS + [
    ('date', 'Fine Date', 'date'), ('description', 'Saved Fine Description', 'text'),
    ('hours', 'Fine Hours', 'duration'), ('review', 'Saved Review Status', 'text'),
    ('fine', 'Saved Fine Amount', 'money'),
]


class DeductionReport(models.AbstractModel):
    _name = 'report.hr_payslip_excel_report.deduction'
    _description = 'Payroll Deduction Workbook'

    def _generate(self, wizard):
        report = self.env['report.hr_payslip_excel_report.payroll_review']
        slips, excluded = report._resolve_duplicate_periods(wizard._report_payslips())
        states = dict(slips._fields['state']._description_selection(self.env))
        details = self.env['bambus.hr.payslip.attendance.detail']
        review_states = dict(details._fields['review_state']._description_selection(self.env))
        summary, rules, fines = {}, [], []
        for slip in slips:
            worker = report._identity(slip.employee_id, slip.contract_id)
            reference = slip.number or slip.name or str(slip.id)
            base = {**worker, 'payslip': reference, 'date_from': slip.date_from, 'date_to': slip.date_to,
                    'state': states[slip.state], 'credit': _('Yes') if slip.credit_note else ''}
            deduction_lines = slip.line_ids.filtered(lambda line: line.total and report._category(line, 'DED'))
            if deduction_lines:
                multiplier = report._deduction_multiplier(slip)
                employee = summary.setdefault(slip.employee_id.id,
                    {**worker, 'fine': 0.0, 'advance': 0.0, 'other': 0.0, 'deduction': 0.0})
                for line in deduction_lines:
                    amount = multiplier * line.total
                    bucket = 'fine' if line.code in ('LATE', 'LF') else 'advance' if line.code in ('LO', 'SAR') else 'other'
                    employee[bucket] += amount
                    employee['deduction'] += amount
                    rules.append({**base, 'rule_code': line.code, 'rule': line.name, 'deduction': amount})
            for detail in slip.attendance_deduction_detail_ids:
                if detail.detail_type == 'fine':
                    fines.append({**base, 'date': detail.date, 'description': detail.description,
                                  'hours': detail.hours, 'review': review_states[detail.review_state],
                                  'fine': -detail.amount if slip.credit_note else detail.amount})
        notes = (_('Source: saved deduction lines. Credit notes reverse amounts. Exact duplicate payslips excluded: %s.', len(excluded)),
                 _('Only employees with deduction lines appear in the summary. Review overlapping periods in Payroll Review.'))
        fine_notes = (_('Source: saved attendance fine details. Older slips may have no recorded daily breakdown.'),
                      _('These rows explain the payroll fine and are already represented in the saved payroll deduction lines.'))
        output = io.BytesIO()
        with xlsxwriter.Workbook(output, {'in_memory': True}) as workbook:
            workbook.set_properties({'title': 'Deduction Report', 'company': wizard.company_id.name})
            for name, columns, rows, messages in (
                ('Deduction Summary', SUMMARY_COLUMNS, list(summary.values()), notes),
                ('Deduction Lines', RULE_COLUMNS, rules, notes),
                ('Fine Details', FINE_COLUMNS, fines, fine_notes),
            ):
                report._write_sheet(workbook, name, columns, rows, wizard, totals=True, empty_totals=True,
                                    notes=messages).freeze_panes(6, 0)
        return output.getvalue()
