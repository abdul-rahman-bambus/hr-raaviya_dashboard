# Bambus HR Daily Ops

## Weekly-off hours in payroll

Upgrade **Attendance OT/Fine 18.0.3.48.0**, **Daily Ops 18.0.1.133.0**, and
**Payroll Excel 18.0.4.28.0**. Use **Compute Sheet** on affected draft payslips
and export Payslip Summary again. Worked Days & Inputs and the printed payslip
show the full eligible weekly-off day credit with zero hours. Approved
weekly-off work appears on the overtime row. Punch Logs and daily attendance
detail retain actual hours. Hourly employees continue to use hourly attendance.

## Punch Logs group totals

Daily Ops **18.0.1.132.0** shows grouped totals for overtime amount, HR-approved
overtime hours and amount, and HR-approved fine hours and amount. Upgrade Daily
Ops and reload Punch Logs. Each daily approval contributes through its last
punch, so a split shift contributes the approval once. Group monetary totals
appear when the punches share a currency.

## Attendance Excel Report menu

Upgrade **Daily Ops 18.0.1.131.0** and reload the web client. Open **HRMS →
Attendance → Attendance Excel Report** directly after **Punch Logs** to open
the existing Attendance Report wizard and export XLSX.

## Withhold normal day pay on a regular workday

Upgrade **Attendance OT/Fine 18.0.3.46.0** and **Daily Ops 18.0.1.130.0**.
For an employee with a Monthly or Daily contract, an effective attendance
template and completed punches on a scheduled regular day, mark the card
**Absent**, then choose **Withhold Normal Day Pay**. The reason is optional.
**Compute Sheet** on the draft removes the date's normal worked-day pay and
regular hours from payroll. Punch Logs retain the original times. Approved
paid leave, overtime and fines are handled separately. **Restore Normal Day
Pay** requires a reason and reapplies the current rules when payroll is
recomputed. Both decisions appear in the card's Logs. Deleting the last punch
keeps the manual status and withholding decision, clears live fine and overtime
values and keeps any superseded approval in the audit history.
Upgrade **Attendance Custom Report 18.0.1.13.0** for Excel. A withheld
regular day adds zero to **Regular Worked** in both Excel summaries and shows
**Normal Day Pay Withheld** in the employee detail. **Worked Hours** still shows the hours recorded by punches.
Run **Compute Sheet** on the draft payslip before comparing the same period.

## Paid public holidays for Daily contracts

Upgrade **Attendance OT/Fine 18.0.3.44.0** and **Daily Ops 18.0.1.128.0**.
When the effective template enables **Paid Public Holidays**, an eligible
Daily employee receives one normal day at the contract's daily rate. An
unworked holiday shows **Paid Public Holiday** in Daily Attendance and
**Paid Public Holiday Credit** on the recomputed draft payslip. Approved
holiday work is handled separately by the holiday work rules.

## Late & OT Approvals

In **Daily Ops 18.0.1.115.0**, the Late & OT Approvals filter shows each employee
with a pending Late / Fine or Overtime decision once. The card marks approved
Late / Fine in dark red and approved Overtime in dark blue, with an Approved
label on the relevant action. Approvals still refresh the saved card in place.

## Save from a filtered Daily Attendance card

Upgrade **Daily Ops 18.0.1.114.0** and reload the browser. A save under Late / Fine,
Overtime or another filter refreshes the saved card and the totals in place.
Cards that no longer match leave the list, and scrolling continues from the next
matching employee. After the last pending item, detection is refreshed for the
date before the dashboard switches review filters.

## Save from a Daily Attendance card

Upgrade **Daily Ops 18.0.1.113.0** and reload the browser. With the All attendance
filter selected, a card save refreshes that employee's row and the company-wide
totals. The refresh recalculates detection for the saved employee and uses stored
values for the other employees. Switching dates refreshes detection for the roster.

## Daily Attendance cards without photos

Upgrade **Daily Ops 18.0.1.112.0** and reload the browser to test daily loading
without employee thumbnails. The Logs dialog still opens punch photos on demand.

## HRMS employee profile thumbnails — 18.0.1.119.0

The HRMS Employees directory and bulk list use the employee profile thumbnail
(`image_128`). The directory loads thumbnails lazily and refreshes their URLs
after an employee record changes. After upgrading Daily Ops, compare a staff
row with **View Profile**, update the employee photo, then reopen the list.

## Missing checkout on Daily Attendance — 18.0.1.126.0

Daily Attendance highlights an employee card in amber and shows **Missing
Checkout** when a punch is flagged for HR correction. An open punch from a
previous date also gets highlighted once it has been open for at least 24
hours. To verify the highlight clears, open the flagged date, enter the
missing checkout, and verify the employee card after saving.

## HRMS Punch Logs profile thumbnails — 18.0.1.125.0

The employee column in **HRMS → Attendance → Punch Logs** uses the employee
profile photo. After upgrading Daily Ops, change an employee's profile photo
and reopen Punch Logs to confirm their rows show the updated thumbnail. Open a
row to view the original photos captured at check-in and checkout.

## Date navigation and unchanged payroll totals

**Attendance OT/Fine 18.0.3.43.0** only invalidates dependent payslip
calculations when overtime changes. Actual changes to detected fines, late
minutes, early exits, and gaps are tracked by their own dependencies.
Existing attendance approvals and payroll calculations use the same values.

Upgrade Attendance OT/Fine on the test database and compare repeated date
switches with the server log. Test that a real punch or policy change still
updates attendance statistics and that approvals retain their usual checks.

## Attendance loading compatibility — 18.0.1.124.0

The dashboard sends its saved-detection hint through Odoo's RPC context.
Older workers accept the request and use their regular calculation. Upgraded
workers use the faster approval filter and scroll paths. After upgrading Daily
Ops, restart the Odoo workers and reload the browser so they all use the
current backend and assets.

## Late & OT Approvals on the current date — 18.0.1.123.0

Opening the combined approvals filter on the loaded date uses the saved
detection from that date. Changing dates or retrying a failed load runs
the fresh calculation. If a filter fails, the dashboard retains the last successful response
and disables editing until the next successful load.

In an isolated fixture with 160 employees, the median approval filter read
went from 197 ms to 35 ms, with the same pending counts. Upgrade **Daily Ops**
and test the approvals filter and date navigation on the test server.

## Daily Attendance for large rosters — 18.0.1.122.0

Daily Attendance batches identical overtime and fine updates. Loading the
first page still checks the entire active company on the selected date.
Additional scroll pages reuse detection from that refresh and display the
latest saved approval decisions. Review actions keep their normal validation.

Upgrade **Bambus HR Daily Ops 18.0.1.122.0** and **Attendance OT/Fine 18.0.3.42.0**.
Test the approvals filter across multiple populated dates with more than
one page of employees, and confirm the pending totals after each save.

## Rapid date switches — 18.0.1.121.0

Daily Attendance allows one date load at a time per open dashboard. Rapid
navigation keeps the newest date and skips intermediate queued selections.
Switching companies drops pending date loads from the previous company.
The selected date still receives a fresh calculation under the active company.

Upgrade **Bambus HR Daily Ops**, reload the browser, and try multiple quick
date clicks. Then switch between two enabled companies with punches on the
same date and verify that each shows its own employees and totals.

## Monthly fine lookup on date switches — 18.0.1.120.0

Daily Attendance batches contracts for fine methods that calculate scheduled
hours across the selected month. Each lookup still uses the contract valid on
that day, including mid-month changes. The batch is local to one request.

Upgrade **Bambus HR Daily Ops**, then compare populated dates with Monthly
employees and schedule-based fine rates. Check that the proposed fine amounts
and approved amounts match the previous build.

## Daily Attendance date loads — 18.0.1.118.0

Date loads reuse the punches already read during recalculation, combine the
date's leave reads, and count upcoming leave by employee. Paid-day decisions
and visible punch photo sizes are batched for the current request. Each date
load still reads current policy, punches, and approvals. Open **Logs** to
view the original punch photos as usual.

Upgrade **Bambus HR Daily Ops** on a test database, restart Odoo, and switch
between dates with attendance, approved Fine or OT, and paid days. Confirm
that the totals, approval filter, and punch logs reflect the selected date.

## Attendance lookups with long punch history

Upgrade **Attendance OT/Fine 18.0.3.40.0** and **Daily Ops 18.0.1.111.0**.
The upgrade adds a punch lookup index. The detector allocates overtime across
all punches on each affected employee's local calendar date. Review open and
save reuse the current fine components for stale-review validation and coverage.
Restart Odoo and reload the browser before testing.

## Date switching and approval refresh

Upgrade **Attendance OT/Fine 18.0.3.39.0** and **Daily Ops 18.0.1.110.0**,
restart Odoo and refresh the browser. Date loads batch punch, leave and overtime
reads. Pending review counts and the next review page are returned in one
refresh after a save. The confirmation appears as soon as the save succeeds.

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


## Faster date switching for small rosters — 18.0.1.108.0

Date changes still need current fine/OT calculations even when all employees fit
inside one scroll batch. Repeated nested contract lookups made this unnecessarily
expensive. Batch the date-valid contract inputs once per dashboard request and
share them with its detector/schedule helpers. Keep contract ordering, historical
dates, company checks and normal detection/re-review unchanged. Every subsequent
request gets fresh inputs; no dashboard results or financial decisions are cached
between requests. Outside this read/date/employee scope use the original helpers.

An instrumented isolated 19-person roster reduced SQL queries from **374 to 214**
and backend time from **0.324 s to 0.215 s**. These are local fixture measurements,
not live latency or a guarantee about network/server/image loading. Installed
Chromium verified 19 populated cards switch dates without replacing card nodes
and reflect a changed late-grace policy on the next read.

Upgrade **bambus_hr_daily_ops 18.0.1.108.0**, restart Odoo and refresh the client.
Keep the prior **bambus_hr_attendance_ot_fine 18.0.3.38.0** dependency. This patch
changes Daily Ops only; Face Attendance/mobile and auto-checkout rules are intact.


## Hourly template checkout and dashboard scroll — 13 November 2026

Upgrade **bambus_hr_attendance_ot_fine 18.0.3.38.0** and
**bambus_hr_daily_ops 18.0.1.107.0** together, restart Odoo and reload assets.
Keep the customer's Face Attendance module and mobile features intact; this
release does not modify that module or its API.

In Attendance Template > Hourly Pay, enable **Auto Checkout — Hourly Without
Schedule** only if required. It defaults off and applies only to a date-valid
Hourly contract where both the employee and contract have no work calendar.
Choose elapsed **Hours After Each Check-In** (0 < hours <= 24), or **Fixed Daily
Time** (00:00–23:59). Hours restart at each punch; fixed time uses the first
cutoff strictly after check-in in the employee's timezone, including the next
day. At DST changes use the later repeated time or move a nonexistent time
forward through the gap. The effective template is resolved on the local
check-in date, with the existing company-template fallback.

The scheduled job runs every five minutes and writes the calculated cutoff to
the actual punch. Enabling a template may close already-overdue qualifying
punches. It does not grant pay or approve reviews. Native Odoo checkout continues
for scheduled employees; unscheduled Hourly employees use the template switch
independently of the company's calendar fallback. Both automatic checkout paths
retain normal detection/re-review hooks and routine immutable audits. The native
job's intermediate write is also tagged routine, avoiding a false HR Update log.
Manual corrections still log as manual. Historical audits are not rewritten.

The daily dashboard now fetches 25 employee cards at a time and appends the next
batch near the bottom, with a retry button if loading fails. Search and status
filters apply on the server before paging. Summary metrics remain company-wide;
CSV downloads fetch every matching employee. Time autosave refreshes only the
changed card and global totals. No full browser reload is needed. Company-wide
source detection still runs for accurate totals; paging limits card/log work,
not that calculation, and creates no persistent history or cache.


## Read-only employee attendance with daily parity — 18.0.1.106.0

Employee > Attendance now presents read-only daily results for the selected
employee/month. Daily Attendance and this view share the helper that selects live
Fine/OT detection or saved HR approval/exclusion hours. Draft/submitted review
values cannot replace current proposals with stale zeros. Display Needs Review,
Approved or Excluded explicitly, including zero-value re-reviews. Refresh detection
once for the selected employee's month; keep saved approvals and salaries intact.

Use **Open Daily Dashboard** on a date for corrections and approvals. This link
is available to HR officers in the employee's active company and filters the
editable dashboard to that employee/date. Daily Attendance clears that filter.
Leave creation controls are removed from the employee view. Punch Logs remain
read-only; HR review/change audits are available through the daily dashboard.

Use the request timezone consistently. Next-day checkouts show (+1 day), retain
their actual date in punch logs and add Check Out Date to the CSV. A split day
with a still-open punch shows that state without changing actual completed hours.
Only validated leave determines leave/half-day status; manual HR status remains
an explicit override. Monthly paid/withheld off dates use shared eligibility rules.
**Dates Shown** counts displayed records/derived dates; it is not the month's
calendar-day count. Unrecorded ordinary dates remain Not Marked in the calendar,
and no absence, leave or review is created by opening this screen.

Upgrade Daily Ops to **18.0.1.106.0**, restart Odoo and reload the browser assets.
No Face Attendance/mobile API changes, automatic approvals or salary recomputation
are included. Actual punch timestamps and saved financial decisions remain intact.


## Salary Overview readable table — 18.0.1.105.0

The Salary Overview payslip section now uses a dedicated read-only table instead
of the embedded native list. It avoids notebook/list negative margins, sticky
headers, filler rows and forced minimum widths. Pay-period names wrap, saved
amounts use the employee company currency, and statuses and totals remain visible.
Use the pay-period link to open a payslip. The standard relational pager loads
further records; totals say **Total shown** when only part of the history is shown.
**View All Payslips** and **Salary Revision History** remain available.

Upgrade Daily Ops to **18.0.1.105.0**, restart Odoo and hard-refresh the browser
so the new field widget, template and styles load together. This changes display
only: saved salary lines, revision history, approval decisions and confirmed-only
summary calculations are unchanged. No salary recomputation is required.


## Salary revision history and overview — 18.0.1.104.0

Employee > Salary Overview now provides **Salary Revision History**, and payslips
provide **Revision History**. Both open saved revisions for that employee across
contracts, with a read-only list and before/after detail showing wage type/rate,
working schedule, automation template, effective date, source payslip, reason,
changed-by user and recorded timestamp. The original contract history tab remains.
Existing revision records are used without rewriting history or salary lines.

The overview table uses normal non-sticky headers inside the embedded list,
readable row spacing and no filler rows. Overview cards explicitly say **Latest
Confirmed Net** and **Year-to-date Confirmed Net**; draft payslips remain visible
in the table but do not contribute to those cards. Confirmed does not mean paid.
Upgrade Daily Ops to **18.0.1.104.0**, restart and reload the browser. No salary
recomputation or Face Attendance update is required for this UI change.


## Late arrivals before checkout — 6 November 2026

Upgrade Daily Ops to **18.0.1.103.0** and Attendance OT/Fine to
**18.0.3.37.0**, restart Odoo and reload the browser. In Normal Day Pay Minus
Approved Fines mode, an open punch now exposes known session late arrival after
its configured grace. Until checkout, do not forecast early exits, internal gaps
or whole missing sessions. Open punches still give no completed worked hours or
attendance-day pay. Existing minute rounding, salary conversion and enabled-rule
settings remain authoritative.

The stored attendance detector now accepts both whole-day fine keys (`late`,
`early`, `break`) and session keys, so attendance list values, dashboard and HR
review agree. Detection remains an unapproved proposal. An unchanged late decision
survives an ordinary checkout; changed fine components trigger normal re-review.
Saved approvals and finalized salaries are not repriced by opening the dashboard.
No Face Attendance/mobile API changes are included.


## Faster attendance date switching — 6 November 2026

Upgrade `bambus_hr_daily_ops` to **18.0.1.102.0** and
`bambus_hr_attendance_ot_fine` to **18.0.3.36.0**, restart Odoo and reload the
browser. Date changes use a silent RPC with the existing inline Updating indicator;
rows and search stay mounted, and edits remain disabled until the selected date
has loaded. Latest-date response protection and retry behavior remain in place.

Photo presence checks read binary sizes rather than full filestore images. Audit
logs are fetched once for the roster. Detection still runs against current policy,
but unchanged custom day metrics/base OT durations are not rewritten, and native
OT distribution runs once for the affected punches. Approvals, correction re-review,
manual autosave and finalized payroll retain their existing rules. No Face
Attendance files or mobile API changes are included.


## Legacy audit dashboard loading fix — 18.0.1.101.0

The dashboard groups attendance records into Python lists. Legacy kiosk audit
correlation now accepts those lists as well as Odoo recordsets, preventing an
AttributeError when loading dates containing older audit records. Upgrade
Daily Ops, restart every Odoo worker and reload. Face Attendance stays 18.0.0.3;
no salary recomputation or audit cleanup is needed. Source filtering, manual
correction visibility and financial re-review behavior remain unchanged.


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


**18.0.1.98.0** opens Daily Attendance with **50 rows per page**. Users can
still select 10 or 25; filters and page navigation retain their existing behavior.
Upgrade Daily Ops and reload. No payroll recomputation is needed.

**18.0.1.97.0** flags affected approved/excluded Fine and OT decisions for
re-review after punch corrections, with old/new audit evidence and explicit
review of zero proposals. Draft computation/confirmation waits for this review;
finalized salary lines stay saved. See [the correction workflow](docs/PUNCH_CORRECTIONS_RE_REVIEW.md).

Daily Ops **18.0.1.96.0** enlarges employee thumbnails from 56px to 126px on
mouse hover or keyboard focus without shifting cards. It reuses the same image
and adds no image requests. Reduced-motion preferences disable the transition.
Upgrade the module and reload the browser.

Daily Ops **18.0.1.95.0** displays a 56px employee avatar on the right of each
card’s employee details. It uses Odoo’s 128px avatar endpoint with lazy loading
and asynchronous decoding; no image binary is added to the dashboard RPC. Only
current-page cards contain image elements. Odoo supplies an avatar when no photo
is set. Initial image requests add network work, but cards do not wait for photos;
actual latency depends on the server, connection and selected page size.
Upgrade this module and reload the browser.

Daily Ops **18.0.1.94.0** adds labelled wage-type badges to the flat attendance
list. Upgrade this module and reload the browser; no payroll recomputation is
needed for this display change.

Daily Ops **18.0.1.93.0** displays Daily Attendance as a flat employee list, with
10/25/50 employees per page and existing search/status filters. Department headings
are removed. The Payables summary above the payslip tabs is hidden; Attendance
Details, Salary Computation, Earnings and Deductions remain available.


Current attendance flow: **no Attendance History dependency**. Current punches
supply times/hours; independent employee/date/company review records retain HR
decisions. History models/menu/cron are removed after a transactional preservation
migration. Dashboard time edits now write actual punches. See
[independent attendance decisions](docs/INDEPENDENT_ATTENDANCE_DECISIONS.md)
for coordinated upgrade versions, migration guards and testing scope.


Attendance Day Classification is under **Late & Early Exit**, directly below
**Day Pay** (Daily Ops **18.0.1.90.0**). Configure **Half Day Hours**, **Full Day
Basis**, and, for a fixed basis, **Full Day Hours** there. This form layout change
preserves saved values and attendance/payroll calculations. Upgrade the module
and reload the client to display the new location.


## Current delivered flow and release readiness

The original planned go-live was **Monday 19 October 2026**. The calendar-month
salary rule was selected on **20 October 2026**. Read the
[release readiness review](docs/GO_LIVE_READINESS.md) before rollout; automated
checks do not establish production deployment or client acceptance.

The changes delivered through PRs #113–#116 include:

- Viewport-bounded combined review scrolling and visible mobile approval controls.
- Contract Daily Wage / Hourly Rate / Monthly Wage display on attendance rows and reviews.
- Separate normal paid special-day credits and approved additional work earnings.
- Paid Weekly Offs (enabled by default) and Paid Public Holidays (disabled by default).
  Both apply only to Monthly contracts even though the labels omit “(Monthly)”.
- Whole normal-day credit on paid special days, with or without attendance;
  approved worked hours add earnings under the applicable OT/holiday policy.
- Actual-hour day classification, refreshed draft worked-day rows on Compute Sheet,
  and paid-credit rows that top up rather than duplicate worked-day fractions.
- Matching Weekly Off / Public Holiday Payroll Treatment sections, persistent
  Ignore/Delete decisions, and reconciled paid-day columns in reporting.

### Open an employee's actual attendance entries

Each employee card on Daily Attendance has a **pencil icon beside the name**.
Select the date, then click **Open attendance entries** to open the standard
Punch Logs list for that employee and date. The date follows the dashboard user's
timezone and local check-in date, including all split punches. Dates without
punches open an empty list. Normal attendance access and editing permissions apply.
The existing Logs button continues to show the dashboard's time/audit history.

With Daily Ops **18.0.1.135.0**, use the **Attendance** breadcrumb or browser
**Back** to return from Punch Logs. The dashboard reloads the selected date
and shows the updated punches. A fresh visit opens on today's date.
Upgrade the module and reload the web client.

### Correct split punches from Daily Attendance

Click a Monthly or Daily employee's check-in, checkout,
or **Missing Checkout** badge to open **Update Punch Times**. Each session
has its own times. Use **Add Session** when both punches for a session are
missing. In **18.0.1.137.0**, the card shows a compact green punch tile when
punches exist. The small **Mark Present** action is available when the
employee's status needs an explicit HR update.

In **18.0.1.138.0**, Hourly cards also use the compact punch tile. Either
time opens the Hourly punch editor.

Use the trash icon to remove a session. A saved punch is marked for deletion
until you save. Select **Undo** to keep it. Checkout uses the selected date by
default. Tick **Next day** when the checkout happened after midnight, for
example a 23:45 check-in followed by a 00:30 checkout. A reason is optional.

**Save All Changes** saves the corrected punches together, records the changes
in Logs and refreshes the employee card and dashboard totals in place. The
selected date, search, filters and scroll position are preserved. A card leaves
the list if its updated status no longer matches the active filter. Existing
fine and overtime rules determine whether HR needs to review a changed amount.
The pencil opens the full Punch Logs list.

### Why keep Weekly Off Policy?

| Control | Purpose |
| --- | --- |
| Paid Weekly Offs | Normal paid-day credit for eligible Monthly employees |
| Weekly Off Policy | Additional earnings proposed for actual weekly-off work |
| Paid Public Holidays | Normal paid-holiday credit for eligible Monthly and Daily employees |
| Public Holiday Policy | Additional earnings proposed for actual holiday work |

The booleans and work policies are independent. Not Payable suppresses additional
weekly-off OT, not normal paid-day credit. All Worked Hours uses the Overtime
tab's calculation/rate and requires the Overtime Rule and HR approval. Public
holidays have independent calculation/rate settings. Public-holiday precedence
prevents duplicate normal credit on an overlapping weekly off.

In a 30-day month, a Monthly wage of 12,000 gives daily pay of 400. With 8 scheduled
hours/day, 8 approved special-day hours at 1x add 400 to normal credit (800 total);
at 2x they add 800 (1,200 total). Confirm whether a client means double **extra**
pay or double **total** pay before selecting a multiplier. No leave allocation,
leave request or leave balance is created by these paid-day booleans.

### Monthly salary basis

Monthly basic pay can now be configured per company in Settings > Attendances >
Monthly Payroll (upgrade `bambus_hr_attendance_ot_fine` to **18.0.3.50.0**).
Existing Raaviya calculation remains the default. Calendar Month, Every Month
30 Days (Deduct Unpaid Days), and Exclude Weekly Offs apply only to monthly
normal basic. See the [root README](../README.md#monthly-salary-basis) for exact
coverage and weekly-off semantics. No setting change writes raw attendance or
saved salary lines; recompute existing drafts explicitly. Do not alter attendance
day classifications to normalize the salary divisor.

Monthly salary-derived fine and overtime rates still use a 30-day divisor:
for a monthly salary of 12,000 the rate is 400/day in every month.
Saved approved adjustments and finalized salaries retain their existing amounts.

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

For worked dates, upgrade `bambus_hr_attendance_ot_fine` to **18.0.3.32.0** and
recompute drafts so withheld worked fractions also leave generated payable-day
rows. Actual special-day work statistics/hours and approved amounts remain.
Both payroll workbooks use those saved rows. See the
[withheld Payable Days correction](docs/WITHHELD_PAYABLE_DAYS.md).

Restart Odoo, upgrade `bambus_hr_attendance_ot_fine` to `18.0.3.27.0` and
`bambus_hr_daily_ops` to `18.0.1.83.0`, then reload the client. Existing employees
have no withheld dates on upgrade. This feature does not fix the separate manual
dashboard punch/detection gap documented below.

### Standard payroll batches and draft reports

Create/open **Payroll > Payslip Batches**, fill in the name and period, then use
**Generate Payslips** to select employees and compute their payslips. Keep them
Draft for this customer's review workflow. Open **Payroll Reports**, choose
**Payslip Summary**, the period/employees and **Draft** (or **All Except Rejected**),
then download Excel. Monthly, Hourly and Daily sheets remain separate.

Recompute draft payslips after attendance or approvals change. Downloading a
report reads saved salary lines; it does not recompute or record cash payment.
The separate Prepare Draft Payroll wizard has been withdrawn. Upgrade
`hr_payslip_excel_report` to `18.0.4.11.0` and reload Odoo to remove its shortcuts.
The upgrade retains existing payroll data. See the
[payroll guide](../hr_payslip_excel_report/README.md).

### Manual dashboard time entry: current limitation

`update_dashboard_attendance` currently writes the HR daily sheet snapshot and
time-audit log, not `hr.attendance`. Therefore Present status, displayed times
and HR Update logs can exist while Punched In / Punched Out and automatic fines
remain zero. Editing those displayed times is not yet a complete punch correction
workflow. Correct actual attendance records through the standard Attendances /
existing punch-management flow, review detected adjustments, and recompute draft
payroll. Do not duplicate a punch that already exists. The intended dashboard
repair still needs implementation and acceptance testing.

### Verification commands

Use a disposable test database, never live employee records. From an Odoo checkout
with this repository on `addons_path`:

```sh
python odoo-bin -c <test.conf> -d <test_database> --test-enable --stop-after-init \
  -u custom_hr_payroll,bambus_hr_attendance_ot_fine,bambus_hr_daily_ops,attendance_custom_report,hr_payslip_excel_report \
  --test-tags /custom_hr_payroll,/bambus_hr_daily_ops,/attendance_custom_report,/hr_payslip_excel_report
```

From this repository, with Playwright and Chromium installed (the withholding
download check also requires `openpyxl`):

```sh
ODOO_SOURCE=/path/to/odoo python -m unittest discover -s bambus_hr_daily_ops/tests/browser -v
python bambus_hr_daily_ops/tests/browser/verify_combined_review.py --url http://localhost:8071 --db <test_database>
python bambus_hr_daily_ops/tests/browser/verify_reviewed_day_pay.py --url http://localhost:8071 --db <test_database>
python bambus_hr_daily_ops/tests/browser/verify_reviewed_day_pay.py --fine-only --url http://localhost:8071 --db <test_database>
python bambus_hr_daily_ops/tests/browser/verify_paid_special_days.py --url http://localhost:8071 --db <test_database>
python bambus_hr_daily_ops/tests/browser/verify_paid_day_labels.py --url http://localhost:8071 --db <test_database>
python bambus_hr_daily_ops/tests/browser/verify_paid_day_withholding.py --url http://localhost:8071 --db <test_database>
python bambus_hr_daily_ops/tests/browser/verify_attendance_entry_navigation.py --url http://localhost:8071 --db <test_database>
```

Browser fixtures verify actual records and the full installed asset bundle; they
remove their own fixtures. `ODOO_TEST_LOGIN` / `ODOO_TEST_PASSWORD` select test
credentials (default admin/admin); do not put real credentials into documentation.

## Attendance automation templates

HR Managers maintain reusable rule masters under **HRMS > Configuration >
Automation Rules**. A template contains effective dates, late-entry and
early-exit grace periods, break allowance, minimum overtime, weekend/holiday
overtime, and the default calculation methods and rates.

A template can be assigned to multiple employees. Resolution is deliberately
simple: the employee template is used first; otherwise the employee's company
default template is used. Expired, future, inactive, or missing templates fall
back to the legacy company/contract settings. Shift start, end, and work periods
continue to come from the employee's work schedule, while employee-specific
wage and statutory rates continue to come from the contract.

The resolved template affects automatic detection and supplies defaults to the
HR update dialogs. The system proposes values; authorized HR users may correct
the hours, method, and rate before saving the final attendance result.
Assigning an active template is sufficient to activate its OT and fine rules;
legacy company OT-mode and contract eligibility switches remain fallbacks only
for employees without a template.

Overtime can start at shift end, after a configurable offset, or at a fixed
clock time. It can have no end, a fixed end time, or a maximum duration, with
exact-minute or block rounding. Half-day hours and full-day classification are
also template driven so schedules of different lengths remain valid full days.
Weekly-off and public-holiday policies are independent and can either suppress
overtime or propose every valid worked hour for HR review.

### Attendance settings now live on templates

With the attendance automation module installed, global Day Allocations, Work
Hour Rules, and Overtime Mode controls are hidden in Settings. Keep using
**Default Automation Rules** to select the company template. Configure late
and post-break grace, half/full-day thresholds, and overtime on the template.
Day-classification fields remain editable even when overtime is disabled.

Payroll and XLSX summaries use the effective template's day thresholds.
Stored template late minutes already include per-session grace; summaries no
longer deduct the legacy global grace a second time. Existing saved global
values remain available only to compatibility paths without an effective template.
The standalone custom payroll module retains its original settings view.

In **Hourly Pay**, enable **Use Template Hour Limit** to override the existing
contract cap. Set **Hourly Wage Hour Limit** to the maximum billable hours per
local day; zero means no cap. Raw punches remain unchanged. Existing templates
keep their contract caps until this override is enabled, avoiding a silent pay
change during upgrade. The same cap applies to detected and HR-reviewed hours.

Upgrade all four affected modules: `custom_hr_payroll`,
`bambus_hr_attendance_ot_fine`, `bambus_hr_daily_ops`, and
`attendance_custom_report` (if installed).

### Template-driven weekly off

Configure **Weekly Off** on each attendance automation template:

- **Assigned Working Schedule** classifies dates without assigned work periods
  as weekly off. It uses the contract valid for the date, including alternating
  weeks and date-limited work periods, and falls back to the employee schedule.
  Public holidays and personal leave do not change the weekly-off classification.
- **Selected Weekdays** uses only the selected Monday–Sunday checkboxes,
  even when the working schedule contains a shift on a selected day. An empty
  selection means no weekly-off days.
- **Not Payable** proposes no weekly-off overtime. **All Worked Hours** proposes
  every worked hour for HR review when the Overtime Rule is enabled, subject
  to the template's minimum overtime threshold.

The effective employee template takes precedence over the company template.
Inactive or out-of-date templates fall back to the effective company template,
then to the assigned working schedule when neither is effective. Attendance,
payslip statistics, and attendance XLSX reports use this same date classification.
A public holiday that overlaps weekly off uses the public-holiday policy and
bucket, so the day is counted once.

Upgrade `custom_hr_payroll`, `bambus_hr_attendance_ot_fine`,
`bambus_hr_daily_ops`, and `attendance_custom_report` (if installed). The legacy
Weekend Configuration and OT for Weekend and Festival controls are removed
from settings; their stored global values no longer determine attendance or
reporting. Existing templates default to Assigned Working Schedule and retain
their explicit Weekly Off Policy. Configure Selected Weekdays on the relevant
company/employee templates if the old global weekday selections must be kept.
The hidden legacy weekend-overtime toggle no longer overrides Not Payable.
Review and recompute draft attendance/payroll after changing a template;
HR-approved attendance snapshots remain the authoritative payroll amounts.

### Salary-based overtime rates

Set **OT Rate Policy** to **Salary Range / Slab** to derive the hourly overtime
rate from the contract salary valid for the attendance date. Monthly, daily,
and hourly contract values are supported as salary bases. Slabs use inclusive
lower and upper limits; an unchecked **Has Maximum** creates the final
open-ended range. Overlapping ranges and multiple open-ended slabs are rejected.
Salary-slab rates are always applied per OT hour, so the template hides the
otherwise redundant calculation-method choice and the daily update defaults to
**Fixed Amount per Hour**.

Example: `0–9,000 = 75/hour`, `9,000.01–12,000 = 100/hour`, and
`12,000.01–No Limit = 120/hour`. Saved entries keep a snapshot of the
template, salary basis, matched slab, rate, hours, and amount, so later contract
salary changes affect new proposals without changing historical saved updates.

Use **Assign Existing Employees** on the template to select active employees
from the template company. The assigned list is read-only and never creates an
employee; employee creation remains in the Employees workflow.

## Overtime and late/fine update flow

Attendance punches and the employee's work schedule produce proposed overtime
and late/fine hours.  These proposals do not become authoritative payroll
amounts until HR reviews and saves them.

1. The attendance engine calculates overtime and late/fine hours.
2. The daily attendance sheet marks the proposal as `Needs Review`.
3. HR clicks the dashboard **Overtime** or **Late / Fine** metric to list only
   affected employees, then opens **OT** or **Fine** directly on the employee row.
4. The update dialog shows the system-calculated hours separately from the
   editable final hours.
5. HR selects a calculation method, adjusts the rate when applicable, reviews
   the automatically calculated amount, and clicks **Save Changes**.
6. Payroll uses the saved attendance-sheet hours and amount.

This is attendance maintenance, not a request/approval chain. Template
configuration remains restricted to HR managers, while authorized HR users can
correct and save daily attendance values.

### Calculation methods

| Method | Calculation |
| --- | --- |
| Fixed Amount | The entered amount is used once. |
| Fixed Amount per Hour | Final hours multiplied by the entered rate. |
| Half Day | Half of the employee's daily salary. |
| Full Day | The employee's daily salary. |
| Regularize | Zero payment or deduction. |
| 1x Salary | Final hours multiplied by the derived hourly salary. |
| 1.5x Salary | Final hours multiplied by 1.5 times hourly salary. |
| 2x Salary | Final hours multiplied by 2 times hourly salary. |

For hourly contracts, the configured hourly rate is used. For daily contracts,
the daily wage is divided by scheduled hours. For monthly contracts, daily pay
is monthly wage divided by 30, and hourly pay is that result divided by the
configured salary calculation hours. Existing contract overtime and late-fine rates provide the defaults for
fixed-per-hour updates.

The default **Per Minute from Daily Salary** fine method divides the applicable
daily salary by the employee's scheduled working minutes for that date, then
multiplies that rate by the final fine minutes after grace. Monthly salary uses
a 30-day daily-rate basis. Daily contracts use their daily wage.
Hourly contracts produce no late fine under this method.

### State meanings

- **No Exception**: no calculated value is awaiting review.
- **Needs Review**: the system has proposed hours for HR review.
- **Updated**: the HR-saved hours, method, rate, and amount are final
  for payroll.
- **Excluded**: the proposal must not affect payroll.

### Audit principle

The attendance calculation supplies a recommendation; the saved update stores
the HR correction. The update saves the selected method and rate
along with the final hours and amount so the payroll result can be explained
later.

## Testing

For a step-by-step Sunday example and automated regression command, see
[Weekly Off Verification](docs/WEEKLY_OFF_VERIFICATION.md).

The automated suite creates isolated employees, contracts, schedules,
attendance punches, templates, salary slabs, and saved attendance records for
the main company-default and employee-override scenarios. See
[`TESTING_CHECKLIST.md`](TESTING_CHECKLIST.md) for automated coverage, expected
client examples, and the browser/UAT checks to complete before release.

## Plain-language documentation

- [Attendance Automation User Guide](docs/ATTENDANCE_AUTOMATION_USER_GUIDE.md)
- [Attendance Automation Manual Testing](docs/ATTENDANCE_AUTOMATION_MANUAL_TESTING.md)
- [Attendance Automation Automated Test Matrix](docs/ATTENDANCE_AUTOMATION_TEST_MATRIX.md)

### Generate DOCX and PDF with embedded screenshots

1. Save the approved screenshots in `docs/screenshots/` using the names in the
   manual testing guide.
2. Install `pandoc` and `libreoffice`.
3. Run `python3 docs/generate_documentation.py --require-screenshots` from the
   module directory.
4. Collect the finished DOCX and PDF files from `docs/output/`. Screenshots are
   embedded in those files; recipients do not need the source image folder.

## Approved values in Attendances and payroll

The standard Attendances list keeps punch-level detected OT/Fine values and now
also shows read-only **HR Approved** columns. Because one day can contain several
punch sessions, the approved daily result is displayed only on the final
attendance row for that employee and date. This prevents list totals and exports
from multiplying one daily approval across multiple punches.

The daily attendance sheet line remains the authoritative HR snapshot. With an effective template, payroll uses approved OT/fine amounts and excludes
pending or ignored amounts. Legacy paths retain their compatibility behavior.
Reports follow the same precedence and use the review-line link shown on the
final attendance row.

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

See [configuration, manual cases and upgrade versions](docs/REVIEWED_EXCEPTION_DAY_PAY.md).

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

See [configuration, upgrade versions and expected payslip amounts](docs/PARTIAL_ATTENDANCE_SALARY.md).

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

Daily Attendance wage badges identify Monthly (blue), Daily (amber) and Hourly
(purple) contracts without grouping cards. Missing wage type uses a neutral
label. Badges read the date-specific contract wage type supplied by the dashboard;
attendance status colours and saved payroll/approval values are unchanged.

Validation for Salary Rate Conversion: 247 Odoo attendance/payroll-report tests
passed on the isolated raaviya_independent_fresh_test database. Installed Chromium
verified schedule default, conditional Fixed Hours field, saving 8 hours and the
dashboard review rates (daily wage 885: 1.84375/minute and 110.625/hour).
Client testing/deployment remains pending.


Validation: 252 Odoo attendance/payroll-report tests passed with Face Attendance
installed on raaviya_independent_fresh_test. Installed Chromium exercised the real
face sync create/checkout/split-session route (three visible punches, three retained
backend audits) and a manual dashboard edit (exactly one visible HR Update).
No client database was changed; staging acceptance remains pending.

Legacy audit hotfix validation (18.0.1.101.0): reproduced the original list.filtered
AttributeError, then passed 252 attendance/payroll-report tests. Installed Chromium
confirmed routine kiosk logs, one manual update and a successful real dashboard
request containing an ambiguous legacy audit. No client data changed.
