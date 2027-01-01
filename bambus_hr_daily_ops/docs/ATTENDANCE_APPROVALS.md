# Attendance approvals and weekly-off pay

Eligible paid weekly offs contribute one normal paid day, including worked
weekly offs. The payslip shows this credit with zero hours. Weekly-off punch
hours stay out of regular payroll hours, and only HR-approved weekly-off hours
appear in payroll overtime. Compute Sheet refreshes draft payslips and their
printed attendance rows. Payslip Summary totals regular hours, approved
overtime, and paid weekly-off days per employee and across the filtered rows.

In Daily Ops **18.0.1.132.0**, grouped Punch Logs sum the approved overtime and
fine hours and amounts from the last punch carrying each daily review.
Pending and excluded decisions contribute zero.

With **Daily Ops 18.0.1.115.0**, **Late & OT Approvals** shows one card per
employee with either item pending. A card remains in the queue until both items
are resolved. Approved actions are labeled **Approved**, in dark red for
Late / Fine and dark blue for Overtime.

Daily Ops **18.0.1.114.0** refreshes the saved card and totals within the active
filter. A card whose updated values no longer match drops out. When the active
review type appears complete, the dashboard checks the whole selected date
before moving to the next review type or returning to all attendance.

Daily Ops **18.0.1.111.0** reuses the current fine components when checking and
saving a review. Attendance OT/Fine **18.0.3.40.0** limits the detection query to
the employee calendar dates involved in the dashboard refresh.

With **Daily Ops 18.0.1.110.0**, the dashboard confirms a successful approval
and refreshes the current date in one request. The returned page uses the fresh
company-wide pending counts to keep the review filter, switch to the remaining
type, or return to all attendance.

## Overnight audit date display — 18.0.1.109.0

Attendance corrections are audited for check-in and checkout dates to preserve
financial re-review. Dashboard punch logs now display those copies only on the
old/new check-in dates, matching its attendance cards. This prevents yesterday's
automatic checkout from appearing as an HR update on an empty next day. Native
23:59:59 UTC intermediate checkout corresponds to 05:29:59 next day in India.

Keep deletion logs even without a remaining punch, moved-date logs on both affected
check-in dates, financial decisions and ambiguous legacy evidence. Use the request
timezone for the display. All immutable audits remain unchanged; historical source
labels are not rewritten. New automatic writes keep the existing routine tagging.
Upgrade **Daily Ops 18.0.1.109.0**, restart and refresh. No changes to Face/mobile,
OT/Fine 38.0 or scheduled checkout/absence rules are required.


## Date-switch contract batching — 18.0.1.108.0

The dashboard's live detector now shares a request-scoped batch of date-valid
contracts with nested schedule/fine helpers. Preserve the original selector's
latest start/id ordering, undated starts, cancelled/end-date handling and existing
company/wage guards. No proposal refresh is skipped and no saved approvals,
exclusions, audits or payroll amounts are changed by this optimization. Requests
on the same date still read current contracts, schedules, policy and punches.
No scope object survives into later writes or later requests.


## Hourly auto checkout and batched reads — 13 November 2026

Daily Ops **18.0.1.107.0** and OT/Fine **18.0.3.38.0** add opt-in template checkout
for Hourly employees with no employee/contract calendar. Configure hours after
each check-in or the next daily local cutoff under Hourly Pay. Normal scheduled
checkout remains native. Automatic writes retain detection, financial re-review,
payroll guards and backend audits, with routine source tags on every write,
including the native job's temporary end-of-day checkout. No audit bypass or
historical audit cleanup is used. Manual edits remain manual.

Scroll reads only card/log details for the next 25 matching employees. Global
metrics and review counts still cover the full company; search/status filters
apply before slicing, and exports fetch the full matching set without logs.
Approvals/exclusions retain their existing saved meaning and audit history.
No Face Attendance replacement, mobile API change or automatic approval is needed.


## Dashboard attendance logs (5 November 2026)

Upgrade `bambus_hr_daily_ops` to **18.0.1.100.0** and
`face_attendance_custom` to **18.0.0.3**, restart Odoo and refresh the client.
Normal face/kiosk, systray and automatic punch operations retain backend audits
but no longer add a second HR Update entry to the dashboard Logs popup. Kiosk
punch/photo logs remain visible. Manual dashboard edits and native attendance
entry edits/creation/deletion remain visible, including edits to records originally
created by a kiosk. Fine/OT approvals, changes, exclusions and completed re-reviews
remain logged. Source labels affect presentation only: detection, financial
re-review and draft compute guards continue for every source. Refresh/no-op writes
create no new audit.

Old audits are never rewritten or deleted. A legacy first-punch/first-checkout audit
is suppressed only when its source punch, kiosk mode, face photo and timestamp
(within five minutes of capture) corroborate the existing photo event. Ambiguous
historical entries remain visible rather than concealing a possible HR correction.
Mixed bulk operations retain per-record source classification.


## Salary calculation hours (30 October 2026)

Upgrade `bambus_hr_attendance_ot_fine` to **18.0.3.35.0** and
`bambus_hr_daily_ops` to **18.0.1.99.0**, restart Odoo and reload the browser.
In Automation Rules > Late & Early Exit > Salary Rate Conversion, select
**Working Schedule** (default) or **Fixed Hours** and enter e.g. **8**.
Working Schedule uses that date's assigned work sessions, excluding breaks and
respecting date/week restrictions. On a date without sessions (e.g. Sunday), it
uses calendar hours per day, falling back to 8 when unavailable. Fixed Hours must
be greater than zero and at most 24. It affects Monthly/Daily per-minute fines
and salary-multiplier fine/OT/holiday review rates, including 1x, 1.5x and 2x.
Monthly salary-derived adjustment rates use a 30-day divisor. Hourly
contracts retain their explicit hourly rate. Fixed amounts and fixed per-hour
rates, raw punches, full/half-day classification, breaks and OT windows remain
unchanged. Schedule-based salary OT now uses the date's hours rather than a
calendar-wide average when schedules vary by weekday.

For daily wage 885 and 1 fine minute: schedule 8h15 gives 1.79; fixed 8 gives
1.84. Thirty OT minutes at fixed 8 yield 55.31 / 82.97 / 110.63 at 1x/1.5x/2x.
Existing approvals/exclusions and finalized salary lines are snapshots: changing
this setting does not reprice or invalidate them. Close/reopen unapproved review
popups to use the new basis; review intentionally and recompute draft payslips
before exporting changed approved amounts. Never mass-approve to apply a rate.


Current release: approvals use **bambus.attendance.day.review**, independent of
Attendance History. History models/menu/cron are removed; time corrections write
actual punches. Legacy approvals and exclusions are preserved with their IDs.
See [migration and sources of truth](INDEPENDENT_ATTENDANCE_DECISIONS.md).


Attendance Day Classification is under **Late & Early Exit**, directly below
**Day Pay** (Daily Ops **18.0.1.90.0**). Configure **Half Day Hours**, **Full Day
Basis**, and, for a fixed basis, **Full Day Hours** there. This form layout change
preserves saved values and attendance/payroll calculations. Upgrade the module
and reload the client to display the new location.


Open HRMS → Attendance → Attendance Editor. Either the OT or Fine control opens
one review containing every applicable item for that employee and local date:
OT, Late Fine, Break / Gap Fine and Early Exit Fine. Hourly Pay keeps its own
existing review; hourly contracts do not receive additional OT.

Adjust hours, calculation and notes, then choose **Approve Remaining Items**.
**Delete / Ignore** removes an item from this review. Approval saves its exclusion;
Cancel discards unsaved changes. In the native review popup, remove a fine
with the list trash icon or select Ignore Overtime, then approve. Ignored items
remain excluded on attendance refresh, recalculation and reopening. Punches are
retained. Existing aggregate fine approvals are retained as one previously
combined fine instead of being split into guessed amounts.

Only approved attendance adjustments enter template-driven payroll. Detection
remains available for review but does not pay OT or deduct fines automatically.
Previously approved snapshots and ignored items survive detection refresh.
Stale reviews must be reopened before saving; only HR users in the selected
company can approve them.

## Open actual attendance entries

Click the **pencil beside the employee's name** on Daily Attendance to open the
standard attendance list for that employee and the selected date, using the
dashboard user's timezone and local check-in date. An empty date opens an empty
list. Existing attendance access rules apply. **Logs** still shows dashboard
history; opening either view does not approve adjustments or recompute payroll.
After punch corrections, review affected adjustments and Compute Sheet on the
existing draft payslip. Upgrade `bambus_hr_daily_ops` to **18.0.1.87.0** and reload
client assets for this control.

## Pay rules

- Daily and Monthly holiday / weekly-off worked hours receive regular pay plus
  separately approved additional OT. With 8 hours, normal day pay 100 and
  calculation **1.5x Salary**, regular pay is 100 and OT is 150, total 250.
- Configure Weekly Off Policy as All Worked Hours and OT calculation as
  1.5x Salary for that example. Public Holiday Policy must allow all worked hours;
  its independent calculation defaults to 1.5x Salary on newly created templates.
  Existing configured template rates are preserved and HR can review them.
- Hourly contracts receive regular hourly pay, using the existing daily caps and
  approved payable-hour corrections, without an additional OT/holiday earning.
- For Monthly employees, **Paid Weekly Offs** credits one normal day
  on each configured weekly off, with or without attendance. It remains enabled
  by default. **Paid Public Holidays** provides the same normal credit
  for public holidays; it defaults to disabled to preserve existing payroll.
  Enable it on this client's effective template. No leave request is created
  and no leave balance is consumed. Daily/Hourly employees receive no automatic
  paid-off credit. Public-holiday classification wins on overlapping dates, so
  a date receives at most one normal day credit, within contract dates.
- Prorated Monthly basic pay uses wage divided by 30. Fully paid months earn
  the contracted monthly wage. Daily pay uses daily_wage. A paid Monthly
  special day retains its whole normal credit even when only part of the day
  is worked. Approved OT/holiday work is additional pay under its own policy.
  Without the paid-off policy, special-day normal pay retains the existing
  actual worked hours / calendar hours-per-day calculation.
- Worked-day fractions follow actual attendance hours and the template's
  half/full-day thresholds. Scheduled hours no longer cap the comparison and
  prevent reaching a higher fixed full-day target. Editing punches refreshes
  the attendance counters. **Compute Sheet** also rebuilds generated Worked Days
  & Inputs rows before salary evaluation, preserving unrelated custom codes.
  Paid credit rows top up worked fractions to a full paid day; they do not
  duplicate a day already included in WEEKEND/HOLIDAYS. Completed salary lines
  are not refreshed automatically.
- Payslip → Payables shows paid weekly-off and public-holiday days/amounts.
  Both amounts are included in Regular Pay Amount. Public Holiday Amount is
  the separate additional approved earning.

The standard BASIC salary rule uses the new regular-pay total for template-driven
Daily/Monthly payroll and existing billable hours for Hourly payroll. Legacy
Monthly payroll without an effective template retains contract wage. OT and PH
remain separate salary-rule inputs, each paid once. Verify that the employee's
salary structure includes the corresponding OT / PH rules; independent custom
BASIC rules must use total_regular_pay_amount to apply these same rules.

Reports recognize PAID_WEEKLY_OFF and PAID_PUBLIC_HOLIDAY credit rows.
Paid Weekly-off Days and Paid Public Holiday Days count normal paid credits,
including worked dates. Worked-day counts and additional approved earnings
remain separate. Payroll review daily rows explicitly identify worked paid-off
dates, and attendance Monthly Summary exposes both paid-day columns.

## Deployment and verification

Restart Odoo and upgrade bambus_hr_attendance_ot_fine, bambus_hr_daily_ops,
attendance_custom_report and hr_payslip_excel_report. Review template rates and
salary structures, then recompute draft payslips after approving attendance.
Existing finalized salary lines are not rewritten by the upgrade.

Automated checks cover real salary lines for 100 + 150 = 250, both wage types,
public holidays, Hourly exclusion, unworked weekly offs, paid leave, ignored
items after refresh/recompute, stale reviews, invalid hours and HR/company access.
The Chromium suite renders the production OWL editor, deletes an individual fine,
approves remaining items and verifies that employee rows stay mounted.

For the installed popup check, run:

```
python bambus_hr_daily_ops/tests/browser/verify_combined_review.py \
  --url http://localhost:8071 --db raaviya_weekly_off_test
```

This check requires an isolated database with `test` in its name and removes its
employee, contract, attendance and review fixtures when finished.

### Monthly paid-off switches and contract wages

The effective employee template wins, followed by the company template.
Inactive or out-of-date templates fall back as usual. Without an effective
template the existing weekly-off credit remains and the new public-holiday
credit is disabled. Contract start/end dates and public-holiday precedence
still apply. Recompute draft payslips after changing a policy; completed salary
lines and approved attendance snapshots are not rewritten automatically.

The daily attendance employee row and combined review show the contract's
**Daily Wage**, **Hourly Rate**, or **Monthly Wage** for that date. These are the
configured contract values, separate from the derived rates used to calculate
adjustments. The native review form shows the same wage information.

Upgrade `custom_hr_payroll`, `bambus_hr_attendance_ot_fine`,
`bambus_hr_daily_ops`, `attendance_custom_report`, and `hr_payslip_excel_report`
(where installed). The dashboard review overlay mounts on the document body;
its content scrolls within bounded rows while the header and approval buttons
stay visible. Installed-browser verification covers desktop, narrow mobile, and
short landscape viewports using actual wheel input and the full asset bundle.

### Client verification example

Use a September Monthly wage of 9,000 (30 calendar days, 300/day), a calendar
of 8 hours/day, and a full-day
template threshold of 9 hours for the threshold regression check. Enable both
paid-off switches. For one weekly off and one public holiday, test separately:

| Attendance | Worked days | Normal day credit | Extra earning |
| --- | --- | --- | --- |
| No punches | 0 | 1 day / 300 | 0 before an HR approval |
| 4 hours | 0.5 | 1 day / 300 | Approved amount under the day policy |
| 9 hours | 1 | 1 day / 300 | Approved amount under the day policy |

Change the punches from 8 hours (0.5 day) to 9 hours (1 day) and back.
The displayed worked-day fraction must follow the change. Compute Sheet must
refresh Worked Days & Inputs and salary totals. With 1.5x Salary and a 300/8
hourly salary, 4 approved hours add 225 to the normal 300, totaling 525 before
other earnings/deductions. Check the payroll review and attendance Monthly
Summary exports against the payslip. Disable each paid-off switch to verify
no-punch credits disappear while approved extra earnings stay separate.

### Monthly basic and salary-derived adjustment rates

Monthly salary-derived OT and fines still use wage divided by 30. Monthly
basic uses the company's Monthly Basic Pay Calculation in Settings > Attendances
> Monthly Payroll. The default retains existing proration. See the
[root README](../../README.md#monthly-salary-basis) for the opt-in policies,
partial-period handling and exact denominators. Compute Sheet refreshes draft
regular pay; the setting does not change actual attendance or worked-day rows.
Approved OT and fines retain their saved amounts, and finalized salary lines
retain their stored values.

### Paid-day dashboard labels

On dates without punches, leave or an explicit HR status, the attendance dashboard
shows **Paid Weekly Off** for eligible Monthly contracts and **Paid Public Holiday**
for eligible Monthly and Daily contracts.
It uses payroll's effective employee/company template, paid-day switches, contract
dates and holiday calendar. A public holiday takes precedence over a weekly off;
if holiday payment is disabled, an overlapping Sunday does not become a paid
weekly off. Disabled/ineligible dates retain **Not Marked**. Filters support both
paid labels, and these dates are excluded from Not Marked counts. Present and
punch counters stay unchanged. These are derived display statuses: no attendance,
leave allocation or approval is created. Removing an HR status refreshes the label.
Upgrade `bambus_hr_daily_ops` to `18.0.1.82.0` and reload the web client.

### Regular-day withholding in Attendance Excel

For Monthly and Daily contracts, **Withhold Normal Day Pay** removes the date
from **Regular Worked** in the Attendance and Monthly Summary Excel exports.
This matches **Normal Working Days** on the recomputed draft payslip. The Attendance and
Monthly Summary employee detail sheets show **Normal Day Pay Withheld** and
retain recorded **Worked Hours**. Restore pay and recompute the draft to compare
the restored worked-day credit for the same period.

### Withhold or restore one employee's paid day

On **Attendance**, find the employee and date, then select **Withhold Paid Day**.
Select **Confirm** to withhold the credit. The reason is optional. The action
applies to eligible Monthly weekly offs and eligible Monthly or Daily public holidays.
The exception is scoped to the selected employee and date.

- No punches: the status immediately becomes **Unpaid Weekly Off** or
  **Unpaid Public Holiday**, rather than Not Marked.
- Worked date: attendance and worked hours remain visible with
  **Paid-off Credit Withheld**. Actual worked-day statistics are retained.
- **Restore Paid Day** requires a reason and reapplies the current template,
  contract and calendar rules. If payment is now disabled, restoration removes
  the exception but the date remains Not Marked instead of becoming paid.
- **Logs** retains each withhold/restore action, the HR user, timestamp and any reason
  entered. HR cannot edit/delete individual decision records or create them outside the
  validated action. Company access and the dashboard's existing HR/contract
  permissions still apply.

Withholding removes the date's normal special-day credit, including the normal
worked-hours fallback on that date. It does **not** reject approved OT or fines,
change punches, mark Absent, create leave, or consume a leave balance. Use the
existing review to reject additional earnings/deductions separately. A holiday
on a weekly off uses the holiday decision only; it never falls back to weekly-off
payment. Decisions are scoped to employee, date and special-day type and survive
attendance recalculation. Restoring never overrides a disabled template switch.

Paid-day counters and normal-pay statistics reflect the decision; attendance
reports use the same eligibility helpers and payroll exports use payslip totals.
Run **Compute Sheet** on draft payslips to refresh generated credit rows and
salary lines. Already finalized salary lines are not automatically rewritten.
For example, on a prorated 12,000 Monthly payslip, removing one eligible paid
day reduces normal pay by 400. Separately approved
extra pay and fines retain their saved amounts.

Restart Odoo, upgrade `bambus_hr_attendance_ot_fine` to `18.0.3.27.0` and
`bambus_hr_daily_ops` to `18.0.1.83.0`, then reload the client. Existing employees
have no withheld dates on upgrade. This feature does not fix the separate manual
dashboard punch/detection gap documented below.

## Hourly attendance refresh

For Hourly contracts, **Compute Sheet** refreshes stored billable hours and
attendance days before computing draft/verification salary and generated work
rows. After adding, editing, deleting or closing actual punches, recompute the
existing draft; do not generate duplicate payslips. Completed punches with
positive worked time count once per local check-in date, including short shifts.
Open and zero-hour entries do not count. Daily caps apply after summing that
date’s punches; raw attendance and time precision are preserved.

Hourly **Payable Days** uses the last-computed attendance-date count. Report
**Present Days** reads current completed attendance dates, without half-day
fractions. If attendance changed, recompute the draft before exporting to align
the saved salary/payable totals and current attendance. Exports do not recompute
salary. Finalized/cancelled salary lines remain untouched. Monthly and Daily
classification and paid-off rules retain their existing behavior.

## Staging reconciliation correction (21 October 2026)

Upgrade `custom_hr_payroll` to **18.0.4.13.0**,
`bambus_hr_attendance_ot_fine` to **18.0.3.29.0**, and
`hr_payslip_excel_report` to **18.0.4.13.0**, then restart/reload as appropriate.
The custom payroll migration repairs saved header aggregates using BASIC-category
line totals, including wage-specific rule codes. It does not rewrite salary lines
or states. The attendance upgrade adapts supported BASIC_MONTHLY/BASIC_DAILY/
BASIC_HOURLY code rules to shared template normal pay while retaining conditions
and the original non-template fallback. Review these rule changes before rollout;
unrelated custom codes are untouched. Recompute affected existing drafts after
attendance/template changes. Existing finalized salary lines remain saved.

Reports now support both positive and negative deduction conventions through
saved GROSS/NET reconciliation. **Other Allowances** excludes OT and holiday pay
already shown separately. Day units remain attendance classifications/credits;
special-day base pay can use worked hours divided by calendar hours per day.
Manual dashboard Present overrides can also differ from payroll work fractions.
The export does not infer that every displayed day unit is an equal salary unit.

The restored staging investigation confirmed a Daily rule reading DAYSWORKED
only, wage-specific BASIC codes hidden by the old header, an explicit manual
Present override, changed paid-holiday configuration with older saved draft pay,
and multi-day hourly punches. These are separate causes; a blanket rounding
change would not resolve them. Correct actual punches through HR review, retain
approved snapshots, and recompute drafts instead of creating duplicates.

See `bambus_hr_daily_ops/docs/MANUAL_PAYROLL_TEST.md` for the three-wage
manual test entries and expected results.

## Reviewed attendance exceptions (22 October 2026)

Monthly/Daily templates now offer **Day Pay for Reviewed Attendance Exceptions**.
The default keeps actual-hours classification. Opting into **Regularize Reviewed
Exception Time** lets saved session-specific HR decisions cover missing scheduled
time for day pay, while approved fines remain separate and punches stay intact.
Hourly rules retain their own payable-hour review. Half Day Leave now suggests
the missing half and asks HR to confirm the half and paid/unpaid Time Off type.
The last approval clears the review filter; rate displays include correct units.
No threshold tolerance change is included.

See [configuration, manual cases and upgrade versions](REVIEWED_EXCEPTION_DAY_PAY.md).

### Daily Attendance return navigation

Version **18.0.1.85.0** adds a **Daily Attendance** button beside the date/History
controls whenever a filter or search is active. It clears that filter/search and
resets the page while preserving the selected date. After the last review is
saved, automatic return now covers **Late / Fine** and **Overtime**, as well as
the **To Review** filters. Remaining reviews still take priority. Upgrade the
daily-operations module and reload the web client to load the new assets.

## Partial attendance salary treatment

Templates now offer **Use Half/Full-Day Thresholds** (existing behaviour) or
**Normal Day Pay Minus Approved Fines** for Monthly/Daily regular working dates.
The latter gives normal attendance-day pay for completed positive scheduled work
and deducts only saved approved fines, including a missing session. Actual work
hours, Hourly calculations, paid special-day policies and explicit leave remain
separate. Recompute existing drafts after selecting the option.

See [configuration, upgrade versions and expected payslip amounts](PARTIAL_ATTENDANCE_SALARY.md).

## Dashboard refresh after actual punch corrections — 18.0.1.91.0

When actual punches exist for the selected employee/local date, Daily Attendance
shows their earliest check-in, latest available checkout and summed worked hours.
A saved daily-sheet snapshot no longer overrides those times. Unapproved hourly
pay preview follows current worked hours; explicitly approved hourly pay, manual
statuses, fine/OT approvals and exclusions remain saved HR decisions. Manual-only
dates without punches keep their existing snapshot fallback; this does not fix
the separate dashboard manual-time-to-punch synchronization gap.

After editing Punch Logs through the pencil, return to Daily Attendance (or reload
its selected date). Review/reassess any old fine approval explicitly: fixing punches
does not automatically cancel a previously approved deduction. Recompute draft
payslips before exporting; finalized payslips are not rewritten. Upgrade Daily Ops
and restart Odoo to apply the server fix.

## Customer layout update (29 October 2026)

Upgrade Daily Ops 18.0.1.93.0 and Payslip Excel Report 18.0.4.20.0. Reload the
client. Verify flat Daily Attendance pagination and filters, hidden payslip
Payables summary with detail tabs available, and one Payslip Summary sheet
containing Monthly/Daily/Hourly rows and matching saved payroll totals.
No salary recomputation or SaaS changes are required for these layout changes.

Daily Attendance wage badges identify Monthly (blue), Daily (amber) and Hourly
(purple) contracts without grouping cards. Missing wage type uses a neutral
label. Badges read the date-specific contract wage type supplied by the dashboard;
attendance status colours and saved payroll/approval values are unchanged.

Upgrade Daily Ops **18.0.1.94.0** and reload for the wage badges.

Daily Ops **18.0.1.95.0** adds lazy-loaded employee thumbnails beside card
details. This is a display-only change; no approval or salary recomputation is
required. Reload the client after upgrading.

Daily Ops **18.0.1.96.0** adds a hover/keyboard-focus photo preview without
changing attendance, approvals or salaries. No second image is downloaded.

## Punch corrections after approval (18.0.1.97.0)

Affected approved/excluded Fine and OT decisions become Needs Review when their
calculated punch proposal changes. Previous decisions and punch updates remain
in Logs, including explicit zero-value replacement reviews. Draft payroll waits
for re-review; finalized salary is not changed. See
[the correction workflow](PUNCH_CORRECTIONS_RE_REVIEW.md).

## Date switching (18.0.1.102.0)

Daily Attendance and dashboard date changes refresh in place using silent RPC.
The inline Updating indicator remains visible while loading. Time/status edits
wait for the selected date's response; pending autosaves and open review dialogs
continue to lock date navigation. A slow earlier response cannot replace the
latest selected date. Detection refreshes policy changes while avoiding redundant
custom metric writes. Photo links no longer require loading full photo bytes.

## Open-punch lateness (18.0.1.103.0)

Fine-only day pay now shows known late arrivals before checkout, using the normal
morning/post-break grace and existing minute rounding. The open punch does not
produce worked-hour pay, future early-exit/internal-gap or missing-session fines.
Attendance list, dashboard and review use the same components. HR can review the
known late proposal; checkout preserves an unchanged decision and a changed
proposal still requires re-review. No automatic financial approval occurs.

## Finding salary revision history (18.0.1.104.0)

Use payslip **Revision History** or employee **Salary Overview > Salary Revision
History**. Open a row to inspect saved before/after wage terms, effective date,
reason and recorded user/time. History is read-only in these views and includes
all of that employee's contracts. The contract Salary Revision History tab remains
available. Overview summary cards count confirmed payslips only; draft payslips
remain visible in the table. These views do not recompute or approve payroll.

Salary Overview **18.0.1.105.0** renders saved payslip amounts in a separate
read-only table with wrapping names, status labels and pagination. Page-only totals
are labeled Total shown. Pay-period links open existing payslips; neither table
rendering nor history navigation recomputes or approves salary.

## Employee attendance is read-only (18.0.1.106.0)

The employee monthly browser uses the daily dashboard's Fine/OT display helper:
unreviewed dates show current detection, saved approvals show their hours, exclusions
show zero, and corrected decisions show Needs Review. It does not approve, exclude,
edit punches or create Time Off. HR can use Open Daily Dashboard for the exact
employee/date; ordinary readers remain in the read-only view. Pending leave is not
an approved absence/half day, Monthly paid-day/withholding statuses remain derived,
and actual overnight checkouts are labeled with their day offset.

## Correcting split punches

On Daily Attendance, click a Monthly or Daily employee's check-in, checkout,
or **Missing Checkout** to edit the selected day's sessions. Enter the actual
times, use **Next day** for an overnight checkout, and add a session if both
punches are missing. Use the row's trash icon to mark an existing session for
deletion. **Save All Changes** applies the edits and deletions together,
accepts an optional reason, and records them in Logs. If the resulting fine or
overtime proposal changes, review the affected item using the existing approval
flow.
