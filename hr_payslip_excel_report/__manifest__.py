
{
    "name": "HR Payslip Excel Report",
    "version": "18.0.4.29.0",
    'description': 'Payroll Review, Payslip Summary, Deduction and Punch Logs Excel reports.',
    "summary": "HR Payslip Excel Report",
    "author": "Bambus Technologies LLP",
    "license": "LGPL-3",
    "category": "Human Resources",
    "depends": [
        "hr_payroll_community",
        "custom_hr_payroll",
        "hr_attendance",
        "hr_timesheet",
        "hr_contract",
        "report_xlsx",
        "attendance_custom_report",
        "bambus_hr_daily_ops",
    ],
    "data": [
        "security/ir.model.access.csv",
        "wizard/payroll_excel_wizard.xml",
        "wizard/hrms_reports.xml",
    ],
    "installable": True,
    "application": False
}
