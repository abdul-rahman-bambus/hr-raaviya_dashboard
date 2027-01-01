# Attendance Automation Test Checklist

## Configurable monthly basic pay — 18.0.3.50.0

35 standalone arithmetic assertions and Python/XML syntax checks passed. New
Odoo regression tests in `TestCalendarMonthRates` cover all month lengths,
partial contract coverage, policy switching, unchanged actual punches and
worked-day rows, preserved finalized lines, and unchanged Daily/Hourly basic.
The Odoo runtime and installed-browser tests were not available for this change.
Run the relevant tests in an isolated test database before rollout and verify
the company setting renders under Attendance settings. The earlier results below
refer to their original releases, not this change.

## Monthly basic pay on a 30-day basis

114 of 115 targeted Odoo tests passed. The Daily public-holiday expectation
also failed on the unmodified baseline. The tests covered the December payroll
example of 11.5 payable days on an 18,000 salary, partial February and cross-month
periods, full 28–31-day months, paid-day withholding, and saved OT and fine rates.

The salary-derived adjustment checks use the same 30-day divisor for detection,
HR review, and salary-multiplier overtime. On an 18,000 monthly salary and an
eight-hour salary day, 265 fine minutes yield 331.25 and two hours at 1.5× yield
225. Previously approved amounts and finalized salary lines retain their values.
294 of 296 tests passed in the combined Daily Ops and Payroll Excel run. The
native hourly checkout and Daily public-holiday failures also reproduced on
the unmodified baseline.

## Weekly-off payroll hours

181 of 182 targeted Odoo tests passed. The Daily public-holiday expectation
also failed on the unmodified baseline. Weekly-off coverage verified the draft
worked-day rows before and after approval, the rendered payslip, and two
employee rows with filtered Excel totals for hours, OT, and paid weekly offs.
All 14 backend view tests passed after enabling Worked Days & Inputs. Chromium
verified the paid day and approved OT on both payslip tabs.

## Punch Logs group totals

All 23 Attendance Dashboard tests passed on the isolated Odoo 18 test database.
Chromium showed the approved overtime and fine totals at both the month and
employee levels for a split shift. The backend test also checked a filter
limited to the first punch and an excluded fine.

## Missing checkout on Daily Attendance — 18.0.1.126.0

- **23 Odoo dashboard tests** and **39 Chromium component tests** passed.
- In isolated Odoo, a card with an older open punch showed the amber highlight.
  A completed punch on the same date kept the standard styling. The highlight
  cleared after the missing checkout was recorded.

## HRMS Punch Logs profile thumbnails — 18.0.1.125.0

- **13 Odoo backend tests** and **38 Chromium component tests** passed.
- Installed Chromium verified that two punch rows for the same employee show
  the updated profile thumbnail and that the original check-in and checkout
  photos are still available. Verification used an isolated test database.

## Late & OT Approvals — 18.0.1.115.0

- **285 Odoo tests** and **35 Chromium component tests** passed.
- The combined queue counts each employee once, keeps a card while either item
  is pending, and rechecks the selected date before returning to all attendance.
- Installed Chromium verified the one-card approval refresh, retention of another
  pending card, and both Approved labels and colors in Daily Attendance.

## Save from a filtered Daily Attendance card — 18.0.1.114.0

- **284 Odoo tests** and **34 Chromium component tests** passed.
- Filtered approvals preserve matching cards and update the scroll offset
  when a saved card leaves the list. An empty review queue gets a full date
  recheck before navigation.
- Installed Odoo verified a one-card request after a combined approval in
  Late / Fine and preserved the other card in the filtered list.

## Save from a Daily Attendance card — 18.0.1.113.0

- **283 Odoo tests** and **33 Chromium component tests** passed.
- The main roster keeps existing card nodes while attendance edits and approvals
  refresh the saved cards. A later save's counts survive older responses.
- Installed Odoo verified a one-card request after combined approval and a full
  date switch that picked up changed grace rules.
- On a 120-employee local fixture, median backend refresh time was 159 ms for
  the first roster batch and 44 ms for a card, with matching pending counts.

## Large roster date loads and approval paging — 18.0.1.122.0

- In an isolated 160-employee fixture with four populated historical dates,
  median first loads went from 429 ms to 224 ms and 356 to 38 queries.
  Loading the next 25 cards went from 204 ms to 35 ms and 33 to 21 queries.
- Fine totals and the remaining approval count matched after approving three
  employees on each date. Per-record approval times stayed around 70 ms in
  this fixture. Live-server timing is pending.

## Monthly fine lookup on date switches — 18.0.1.120.0

- In an isolated 25-person fixture using the monthly schedule-based fine rate,
  the median backend date load dropped from 271 ms to 48 ms and the median
  query count from 756.5 to 32.5. The total proposed fine stayed at 124.00.
- Production timing and the deployed fine policy still need verification.

## Daily Attendance date loads — 18.0.1.118.0

- Isolated 25-person fixture with punch photos: median backend date load went
  from 38 ms to 34 ms on workdays and 41 ms to 33 ms on paid weekly-off dates.
  Median SQL counts went from 33.5 to 31.5 and 58.5 to 32.5 respectively.
- Switch dates with approved Fine and OT, multiple upcoming leave requests,
  and a withheld or restored paid day. Open Logs and check punch photos.
  Live-server timing is pending.

## Daily Attendance cards without photos — 18.0.1.112.0

- **32 Chromium component tests** passed, including the photo-free cards and
  punch images opened from Logs.
- Installed Odoo with a 36-employee fixture requested 12 employee photos on
  initial opening with cards and zero with photo-free cards. Neither build
  requested more employee photos when switching between dates in this fixture.
- Median date switching was 141 ms with card photos and 159 ms without them.
  Combined approval completed in both builds. This local test showed no
  loading improvement from removing the photos.

## Attendance history performance — 18.0.1.111.0

- On a local 120-employee fixture with about 240,000 historical punches, median
  date loading fell from **1.76 s to 0.17 s**. Refresh after approval fell from
  **1.64 s to 0.13 s**. The save itself took about 0.01 s in both builds.
- Scoped overtime matched Odoo's native calculation for split and negative
  overtime, including a punch on the previous UTC date. An independent
  comparison matched attendance totals, approval amounts and audit entries.
- **282 Odoo tests** and **32 Chromium component tests** passed. Installed Chromium verified the
  date switch, rule updates and the refresh after combined approval.

## Date switching and approval refresh — 18.0.1.110.0

- **281 Odoo tests** and **32 OWL Chromium tests** passed.
- Installed Chromium confirmed date switching after a grace rule change and one
  dashboard refresh after saving a combined Late Fine and Overtime approval.
- Against 18.0.3.38.0 and 18.0.1.109.0 on a 120-employee test roster, the median
  date switch fell from **0.42 s to 0.14 s** and the post-approval refresh from
  **0.89 s to 0.13 s**. These measurements cover local server work.

## Overnight audit display — 18.0.1.109.0

**281 Odoo tests** passed across Daily Ops/payroll/attendance and XLSX reporting.
Regressions reproduce an untagged native 23:59 UTC checkout and next-local-day
audit copy; verify an empty next day has no punch log while all audits remain.
Manual deletion/moved-date logs, financial events and request timezone are covered.
Installed browser fixture script: `verify_overnight_audit_day.py`, isolated test DB
only. Reproduces historical adjustment copies for 19 employees and checks zero logs
on the empty next day without removing the original audit rows.


## Small-roster date-switch evidence — 18.0.1.108.0

- **278 Odoo tests** passed, zero failures/errors, across Daily Ops, custom payroll,
  attendance reporting and XLSX reporting. Four new regressions cover batched
  detector contracts, fresh policy/contract/punch inputs on the next read,
  out-of-scope historical/employee fallback and rejection of injected scope data.
- Installed Chromium: **19 populated cards** switch dates while retaining card
  nodes; fine display changes from 1 to 5 minutes on the previous date and to
  6 minutes after a policy change and the next date switch. Fixtures removed.
- Instrumented isolated 19-person roster: **374 -> 214 queries**, **0.324 -> 0.215 s**.
  This is local backend evidence, not a live latency measurement. Global detection
  is retained. Actual live request/browser timings remain an acceptance check.
- Browser check: `python bambus_hr_daily_ops/tests/browser/verify_dashboard_date_switch.py
  --url <local-url> --db <isolated_test_db>` using the existing test login variables.


## Hourly checkout and scroll evidence — 13 November 2026

Candidate Daily Ops **18.0.1.107.0** + OT/Fine **18.0.3.38.0**:

- Full Daily Ops/payroll/attendance-report/XLSX suite: **273 Odoo tests**, zero
  failures/errors. After adding the offscreen-fine case, all **5 paging tests**
  also passed. The full run includes all **6 hourly checkout tests**.
- **31 production OWL Chromium tests** pass, including scroll append, stale date
  and search response rejection, retry, compact autosave and complete CSV export.
- Installed Chromium: template opt-in/conditional fixed-time fields save; a
  populated day loads **25 / 50 / 60** cards on scroll with stable company totals;
  server search finds the last employee. Fixture records removed after the check.
- Backend covers elapsed and local fixed cutoffs, overnight/DST, no early close,
  idempotence, valid-template/schedule/wage boundaries, bounds validation, manual
  correction audit and unchanged native scheduled checkout with routine audits.
- Server batches preserve stable order and full-company metrics, query/status/ID
  filters, batch-only audit reads, full no-log export and offscreen fine reviews.

Local acceptance: upgrade both modules, reload assets, enable checkout only on a
suitable Hourly template, and verify the desired duration/cutoff with test staff.
Confirm scheduled staff retain the configured native tolerance. No production
execution, customer mobile regression test or historical audit cleanup is implied.


This checklist records the automated coverage for attendance automation and the
remaining acceptance checks that require a running Odoo database and browser.

## Current release evidence — 27 October 2026

The independent-attendance candidate passed **254 Odoo tests**, zero failures or
errors, across daily operations, custom payroll, attendance/payroll reports,
loans and salary advances. **17 production OWL Chromium tests** passed.
Installed Chromium scenarios passed for punch editing/navigation, combined
reviews, paid-day labels/credits/withholding, reviewed-exception and fine-only
pay, empty-export warnings, both XLSX formats, bulk confirmation and payroll forms.

A fresh install with no legacy History tables passed all **6 independent
attendance acceptance tests**. These cover Monthly/Daily/Hourly real punch edits,
punch deletion, payroll and exports, retained approvals/exclusions, unchanged
review refreshes and active-company isolation. Dashboard reads create no reviews.

An isolated old-source fixture was upgraded and compared before/after: review
IDs, saved amounts/methods/states, exclusions/coverage, hourly corrections and
all finalized salary lines/states were preserved. Manual-only audited times
blocked migration with rollback; entering verified actual punches allowed it to
complete. Additional duplicate/incomplete/conflicting-table guards and an
already-migrated no-op passed. The old History models and menus are absent.

Dashboard manual time entry now writes actual punches and invokes detection;
the earlier manual-entry blocker is resolved in this candidate. Historical runs
below describe older releases. The upgrade requires all four coordinated modules
and backup/staging validation: see [migration guide](docs/INDEPENDENT_ATTENDANCE_DECISIONS.md)
and [release readiness](docs/GO_LIVE_READINESS.md). Customer deployment and
acceptance remain unverified. Seconds/tolerance policy is unchanged.

The full final backend test log had no WARNING/ERROR entries. Installed browser
runs included handled concurrent-transaction retries and the expected empty-report
UserError warning; all final assertions passed. This is functional validation,
not a production concurrency/load-test result.

## Automated scenarios

Run the module with Odoo's test runner and the `bambus_hr_daily_ops` test tag:

```bash
./odoo-bin -d <test_database> --test-enable --stop-after-init \
  -u bambus_hr_daily_ops --test-tags /bambus_hr_daily_ops
```

The end-to-end test fixture creates its own UTC work calendar, employees,
contracts, automation templates, attendance punches, independent attendance decisions,
and attendance update wizards. It does not depend on production employee data.

### Historical verified run (28 September 2026)

The suite was executed on 28 September 2026 against an Odoo 18 test database
with both integration modules upgraded:

```bash
./odoo-bin -c raaviya_automation_test.conf -d raaviya_automation_test \
  --test-enable --stop-after-init \
  -u bambus_hr_attendance_ot_fine,bambus_hr_daily_ops \
  --test-tags /bambus_hr_daily_ops --log-level=test --workers=0
```

Result: **28 tests, 0 failures, 0 errors**. The database still reported
unrelated migration/configuration warnings for legacy field parameters,
duplicate payslip field labels, and the non-installable `bambus_saas_client`
module; these warnings did not fail the attendance automation suite and should
be resolved separately before production deployment.

- [x] Resolve the company default template when an employee has no template.
- [x] Prefer an effective employee template over the company default.
- [x] Fall back to the company default when the employee template is expired.
- [x] Apply late-entry grace to detected late minutes and fine values.
- [x] Apply an assigned template without requiring legacy company OT mode or
  contract OT/fine switches.
- [x] Suppress overtime below the configured 60-minute minimum.
- [x] Accept exactly 60 minutes as one payable overtime hour.
- [x] Disable overtime and late/fine detection when their rules are disabled.
- [x] Resolve `0–9,000` salary to `75` per overtime hour.
- [x] Resolve `9,000.01–12,000` salary to `100` per overtime hour.
- [x] Resolve salary above `12,000` to `120` per overtime hour.
- [x] Carry the resolved template, salary basis, slab, rate, and amount into the
  HR attendance update.
- [x] Preserve a saved rate/amount snapshot after the contract wage changes.
- [x] Use the changed contract wage for a new overtime update.
- [x] Apply a configurable fixed OT start and end window using exact minutes.
- [x] Propose all worked hours when weekly-off work is configured as payable.
- [x] Propose all worked hours when public-holiday work is configured as payable.
- [x] Reject overlapping salary slabs.
- [x] Assign an automation template to existing employees.
- [x] Allow HR to update proposed overtime and fine hours.
- [x] Open OT and Fine review dialogs directly from filtered dashboard rows,
  populate detected values, and save the resulting rate/amount snapshots.
- [x] Filter OT/Fine metric results in place without launching a nested client
  action or losing the current Odoo action metadata.
- [x] Store HR-saved overtime calculation details.
- [x] Save a regularized fine with a zero deduction.
- [x] Derive a monthly employee's late fine per minute from daily salary and
  date-specific scheduled minutes.
- [x] Create and revoke half-day absence/leave corrections.
- [x] Revoke full-day absence and leave corrections.
- [x] Keep hourly employees out of the absence workflow.
- [x] Verify every OT calculation choice: fixed, per hour, half day, full day,
  regularize, and 1x/1.5x/2x salary.
- [x] Verify every fine calculation choice, including salary per minute.
- [x] Verify exact, 15-minute, 30-minute, and 60-minute OT rounding.
- [x] Verify contract, fixed-template, and salary-slab OT rate policies.
- [x] Verify public-holiday all-hours and no-additional-OT policies.
- [x] Verify every public-holiday calculation choice and its saved sheet snapshot.
- [x] Verify contract, fixed-template, salary-multiplier, and salary-slab
  public-holiday rate policies.

The plain-language [user guide](docs/ATTENDANCE_AUTOMATION_USER_GUIDE.md),
[manual scenarios](docs/ATTENDANCE_AUTOMATION_MANUAL_TESTING.md), and
[automated coverage matrix](docs/ATTENDANCE_AUTOMATION_TEST_MATRIX.md) explain
the inputs and expected results without requiring knowledge of the source code.

## Weekly-off regression coverage

The automated suite also covers all seven selected weekdays, schedule-based
fallback, employee/company precedence, effective dates, historical contracts,
date-limited and alternating-week schedules, strict Not Payable behavior,
clearing existing overtime, public-holiday overlap, and payroll bucket refresh.
The `attendance_custom_report` suite compares payroll/report counts and reads a
generated XLSX workbook to verify the selected day is classified as weekly off.
Run the report suite with the attendance automation modules installed to execute
its optional template integration tests:

```bash
./odoo-bin -c <config> -d <isolated_test_database> --http-port=8070 \
  -u custom_hr_payroll,bambus_hr_attendance_ot_fine,bambus_hr_daily_ops,attendance_custom_report \
  --test-enable --test-tags /bambus_hr_daily_ops,/custom_hr_payroll,/attendance_custom_report \
  --stop-after-init --log-level=test --workers=0
```

## Required browser/UAT checks

- [ ] Confirm only employees from the selected company appear in the assignment
  wizard and that the selector cannot create employees.
- [ ] Confirm authorized HR users can update values while employees remain read-only.
- [ ] Confirm the dashboard OT and Fine metrics open the correctly filtered rows
  and each row opens its update dialog without navigating through History.
- [ ] Confirm dates and hours render correctly in the deployment timezone.
- [ ] Confirm saved overtime and fine values appear once in a generated
  payslip and are not duplicated after recomputation.
- [ ] Confirm rejected and regularized entries do not affect net pay.
- [ ] Confirm the employee Salary Overview shows only that employee's payslips.
- [ ] Capture final screenshots after the workflow and labels are signed off.

## Expected client examples

| Contract basic salary | One saved OT hour | Expected amount |
| ---: | ---: | ---: |
| 9,000.00 | 1 hour | 75.00 |
| 10,000.00 | 1 hour | 100.00 |
| 13,000.00 | 1 hour | 120.00 |

For a monthly salary of `12,000` on an eight-hour date, daily salary is `400`
and the per-minute fine rate is `400 / 480`. Ten final fine minutes therefore
produce a deduction of `8.33` before currency rounding.

The optional minimum is inclusive: `59` overtime minutes are suppressed and
`60` overtime minutes become `1.00` payable overtime hour when a 60-minute
minimum is configured. Templates can instead use exact-minute OT windows. Saved records keep
their salary/rate snapshot; a later basic-salary change applies only to new
proposals and saved updates.

## Paid-day dashboard labels

- Eligible Sunday/no attendance: Paid Weekly Off; disable its paid switch: Not Marked.
- Configured Monday holiday: Paid Public Holiday only with its paid switch enabled.
- Overlap: holiday precedence, including when holiday payment is disabled.
- Contractless/Daily/Hourly or out-of-contract dates: no Monthly paid label.
- Existing attendance, leave and explicit HR statuses retain their status.
- Paid labels filter correctly and do not inflate Present/punch/Not Marked counts.
- Removing manual Absent restores the derived paid label.

## Paid-day withholding and restoration

- Withhold accepts an empty reason. Restore requires a reason. Cancel saves nothing.
- Confirm immediately shows Unpaid Weekly Off / Unpaid Public Holiday without
  marking Absent or inflating Not Marked/Present/punch counts.
- Reload preserves the decision; Logs shows the HR actor, timestamp and any reason entered.
- Worked attendance stays Present with hours and Paid-off Credit Withheld.
- Draft normal pay, paid-credit rows and report counts exclude the rejected date;
  approved OT, holiday extra pay and fines remain unchanged.
- A regular day with punches contributes zero Regular Worked days in both Excel
  summaries while normal day pay is withheld. Compare it with the recomputed draft
  Normal Working Days row. Both Excel detail sheets retain the recorded hours.
- Restore follows current settings, including switches disabled after withholding.
- Holiday/weekly-off overlap cannot be rejected/paid through the wrong bucket.
- Other dates/employees remain eligible. Daily/Hourly, out-of-contract or regular
  working dates cannot receive a paid-day rejection.
- Non-HR and other-company requests fail; HR cannot edit/delete audit records.
- Recalculation retains exclusions; finalized salary lines remain unchanged.
- Run the installed `verify_paid_day_withholding.py` scenario on an isolated test DB.

## Standard payroll workflow after preparation rollback

- The Prepare Draft Payroll menu and added batch shortcuts are absent after upgrade.
- The original Generate Payslips action computes Draft salary lines.
- Payroll Reports > Payslip Summary includes Draft and separates wage types.
- Report values match saved computed salary; exporting does not mark payroll paid.
- Existing draft/finalized batches, payslips and salary lines survive upgrade.
- Recompute existing drafts after attendance/HR changes; do not regenerate duplicates.

## Hourly payroll corrections

- Edit a completed punch by seconds, recompute its existing draft and compare
  salary/hours with a fresh test payslip; preserve precision before money rounding.
- Add/delete/move/close punches and check refreshed work rows, hours and days.
  Multiple punches on one local date count once; open/zero-hour entries count zero.
- Check per-date caps, local month boundaries, employee/worker contract types,
  unrelated custom work codes, and unchanged finalized/cancelled salary lines.
- Check Hourly Present/Payable Days in both exports against attended dates, even
  for short shifts. Export must not update saved salary. Recompute after edits.
- Recheck Monthly/Daily normal pay and approved special-day earnings.

## Restored staging acceptance

Follow [three-wage manual acceptance](docs/MANUAL_PAYROLL_TEST.md). Verify typed
BASIC header totals, both deduction sign conventions/refunds, separate Other
Allowances, Daily worked special-day base pay, and saved-line preservation during
upgrade. Confirm changing template flags alone does not rewrite saved salaries.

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

Candidate validation (22 October): **204 backend tests**, **14 OWL Chromium tests**
and both installed combined-review/reviewed-day-pay checks passed. The final
focused exception suite passed **37 cases** after the last interval guard change.
See the linked guide for entries, expected amounts and deferred tolerance work.

### Daily Attendance return navigation

Version **18.0.1.85.0** adds a **Daily Attendance** button beside the date/History
controls whenever a filter or search is active. It clears that filter/search and
resets the page while preserving the selected date. After the last review is
saved, automatic return now covers **Late / Fine** and **Overtime**, as well as
the **To Review** filters. Remaining reviews still take priority. Upgrade the
daily-operations module and reload the web client to load the new assets.

Navigation follow-up validation: **16 production OWL Chromium tests** and
**12 backend asset checks** passed. Installed-browser verification confirmed
auto-return from the broader Late / Fine filter, the Daily Attendance button,
selected-date retention, and the existing payroll/leave/export workflow.

## Partial attendance salary policy

See [the configuration/manual guide](docs/PARTIAL_ATTENDANCE_SALARY.md). Verify
Daily 885 with 09:45–12:00 attendance gives Basic 885, approved six-hour fine
643.64 and Net 241.36; one day and 2.25 actual hours must reach Worked Days.
Repeat pending, ignored and HR-edited fines, Monthly calendar-month pricing,
Hourly unchanged, whole absence/open/zero/outside-schedule punches, missing FN/AN,
explicit paid/unpaid leave, special-day policies, mode changes and saved approvals.
Compare both payroll XLSX exports and wage-specific BASIC rules/header amounts.

Local validation: **224 backend tests** and **16 production OWL Chromium tests**
passed. Installed-browser scripts passed sequentially with and without
`--fine-only`, including native salary/deduction views and both XLSX downloads.

## Worked withheld weekly off/public holiday: payable-day count

See [the upgrade and reproduction](docs/WITHHELD_PAYABLE_DAYS.md). Withhold normal
credit on a worked Monthly special date, recompute its draft and verify zero
normal paid-day contribution while actual hours and saved approved OT/fines
remain. Restore and verify one credit without duplication. Repeat with disabled
OT policy and a public holiday. Both exports must use the saved generated day
rows; finalized rows/amounts are retained. The supplied October example is
**11 Payable Days**, Basic 2,838.71, OT 773.75, Fine 294.55, Net 3,317.91.

Validation: **228 backend tests**, zero failures/errors; installed Chromium
passed the decision/audit workflow, zero paid days with eight actual hours and
approved money, and both XLSX downloads. No client assets changed in this fix.


## Daily-card attendance pencil navigation

In **18.0.1.138.0**, verify that an Hourly card with punches shows a compact
green punch tile. Click each time and verify that the Hourly punch editor
opens with the saved check-in and checkout.

Validation passed in 41 OWL Chromium tests and the installed Hourly editor
workflow.

In **18.0.1.137.0**, verify that Monthly and Daily punch tiles are green when
punches exist and the status label remains readable on the card. Delete a
saved session, undo the deletion, then delete it again and save. Check that
hours and any affected fine or overtime review are updated, and that Logs
records the deletion. Add and remove an unsaved row. Verify that checkout
uses the selected date unless **Next day** is checked.

Validation passed in 52 Odoo tests, 41 OWL Chromium tests and the installed
Monthly and Daily punch editor workflow.

In **18.0.1.136.0**, open **Update Punch Times** from a Monthly or Daily card.
Correct a recorded time, close a missing checkout, and add a session. Verify
that **Next day** closes an overnight punch on the following date, and that
entering a reason is optional. Save once. Check that the same card and totals
refresh, with the date, search, filters and scroll position retained.
Confirm that an overlapping correction rolls back all changes and the popup
keeps the entered values on failure.

Validated with 51 Odoo tests, 41 OWL Chromium tests and the installed Monthly
and Daily browser workflow. A local benchmark with 300 synthetic employees
returned one card per save. Three server-side samples with the ORM cache
cleared between calls took 4–7 ms to open and 67–80 ms to save and return the
card and totals. These timings exclude the network and browser.

In **18.0.1.135.0**, select a past date, open an employee's Punch Logs with the
pencil, edit a checkout, and return using the Attendance breadcrumb or browser
Back. The dashboard should show the selected date and refreshed worked hours.
Opening Daily Attendance from its menu should show today's date.

Validation passed in 17 backend tests, 40 OWL Chromium tests, and the installed
Chromium workflow for Monthly, Daily, and Hourly employees. The installed check
covered both return paths and verified that the saved fine was preserved.

Upgrade `bambus_hr_daily_ops` to **18.0.1.87.0** and reload the client. Verify the
pencil beside each employee name opens the native Punch Logs list for that
employee and selected dashboard date. Split punches must all appear; other
employees and adjacent local dates must not. An unmarked/absent date opens an
empty list. Existing attendance access rules and Logs history remain in effect.

Validation: **15 backend tests** (navigation and asset checks), **17 production
OWL Chromium tests**, and the installed Monthly/Daily/Hourly/empty-date browser
check passed. Backend cases include local-midnight and DST bounds and denied
access. This navigation does not modify punches, approvals or payroll.


## Bulk payslip confirmation

Upgrade `custom_hr_payroll` to **18.0.4.16.0**. In Employee Payslips select computed
Draft/Waiting records from one company and choose Actions > Confirm Payslips.
Check count, periods and total Net; Cancel must preserve Draft and salary. Confirm
must move all selected slips to Done with reviewed amounts unchanged. Verify the
Done report, since Draft excludes confirmed records. Uncomputed, Done, Rejected
and mixed-company selections must fail; changed salary or any normal confirmation
error must roll back the entire selection. Bank/cash payment is a separate step.
**237 backend tests** and the installed native-list/Cancel/three-wage confirmation/
Done-download check passed. See `custom_hr_payroll/README.md` for the workflow.


## Odoo 18 warning/startup cleanup

Follow [the coordinated module upgrade](docs/RUNTIME_WARNINGS.md). Recheck the
actual upgrade and normal HTTP logs; warning logging must remain enabled.
Validate payroll company defaults/precision, the four native payroll kanban
cards opening forms, HR-approved fines differing from raw minutes, and both
Excel exports. Report tests must remain discoverable without being imported at
normal startup. Existing salary calculations and saved approvals remain.
Final local evidence: **237 tests passed**, zero WARNING/ERROR entries during
upgrade/tests and fresh normal HTTP/browser checks. Exact 1,234.56 salary,
all four cards and both downloads passed. Check other local-only messages
separately; this does not establish production deployment.


## Additional local backend warnings (SaaS client excluded)

Follow [the six-module follow-up](docs/ADDITIONAL_RUNTIME_WARNINGS.md). Include
Employee Info, Loan and Salary Advance dependencies in the isolated test registry.
Check family fields/document labels, single/list creates with unique sequences,
pending-loan validation and advance status chatter. Force rendering of the three
custom Apps descriptions, then check normal startup and employee/loan/advance
forms plus both Excel downloads. Do not modify bambus_saas_client or suppress
warning logging. Expanded 85-module validation passed **243 tests** with clean
upgrade/test and fresh sequential normal-browser logs.

## Attendance classification placement — Daily Ops 18.0.1.90.0

Attendance Day Classification moved from Overtime to Late & Early Exit, directly
below Day Pay. Fields, visibility conditions, stored values and calculations are
unchanged. Upgrade Daily Ops and reload the client. Isolated test validation:
12 targeted TestBackendAssets tests passed with zero failures/errors; installed
Chromium check confirmed both tab placement and schedule/fixed field visibility,
with half-day/full-day values retained. Test and runtime logs contained no
warnings/errors. This evidence does not establish customer deployment.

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

Validation: reproduced the original 2.25 vs 8.25 stale snapshot for all three wage
types before the fix. Then 59 dashboard/unified-review Odoo tests passed with zero
failures/errors, including split-punch edits, removing a session, open checkout,
manual status preservation and unchanged saved fines. Installed Chromium verified
Monthly/Daily/Hourly pencil navigation and refreshed values after action-stack
return, with the selected date and approved fine amounts retained. No WARNING or
ERROR entries in the passing test/runtime logs. Customer deployment remains pending.

## Empty payroll Summary warning — report 18.0.4.18.0

Payslip Summary now validates its selected company, period and filters before
returning the download URL. An empty selection shows an Odoo warning explaining
how to generate payslips or correct filters (Done/All for confirmed slips), without
requesting a file or navigating to the controller's Bad Request page. Direct
stale download URLs retain server validation. Payroll Review still permits
missing-payslip exception reporting for matching employees; no matching employees
also produces a warning. Existing salary/export/approval behaviour is unchanged.

Validation: 59 payroll-report Odoo tests passed with zero failures/errors.
Installed Chromium verified the warning, no download request/new page, preserved
web client and wizard, and successful normal Payroll Review and Summary XLSX
exports. Expected UserError warning logging remains enabled. This does not
establish customer deployment. Upgrade hr_payslip_excel_report and restart Odoo.

## Customer layout update (29 October 2026)

Upgrade Daily Ops 18.0.1.93.0 and Payslip Excel Report 18.0.4.20.0. Reload the
client. Verify flat Daily Attendance pagination and filters, hidden payslip
Payables summary with detail tabs available, and one Payslip Summary sheet
containing Monthly/Daily/Hourly rows and matching saved payroll totals.
No salary recomputation or SaaS changes are required for these layout changes.

Validation on isolated `raaviya_independent_fresh_test`: 71 Odoo tests passed
(report suite and BackendAssets); 18 production OWL Chromium tests passed, plus
the strengthened mixed-department pagination case. Installed Chromium report
wizard/download and reviewed-day-pay flows passed, including the hidden Payables
summary with Salary Computation/Attendance Details/Deductions still available.
These checks do not establish customer deployment.

Daily Attendance wage badges identify Monthly (blue), Daily (amber) and Hourly
(purple) contracts without grouping cards. Missing wage type uses a neutral
label. Badges read the date-specific contract wage type supplied by the dashboard;
attendance status colours and saved payroll/approval values are unchanged.

Wage badge validation (18.0.1.94.0): all 19 production OWL Chromium tests passed,
including rendered Monthly/Daily/Hourly/unknown labels and distinct CSS colours,
flat pagination, search, attendance edits and review navigation.

## Employee thumbnails (18.0.1.95.0)

Upgrade Daily Ops and reload. Check the 56px photo at the right of employee
details; an employee without a photo shows the standard Odoo avatar. Verify
search/page changes and approval actions remain usable while images load.
All 20 production OWL Chromium tests passed, including deliberately pending
image requests, current-page-only image elements, fixed dimensions and search.
An installed isolated Odoo browser check loaded the avatar endpoint and rendered
the card successfully. No customer-server timing benchmark was performed.

Employee photo preview (18.0.1.96.0): all 20 production OWL browser tests passed.
The photo test verifies 56px normal size, 126px hover size, keyboard Tab focus,
unchanged card bounds and usable search while images are pending. The preview
reuses the existing avatar source; upgrade Daily Ops and reload the browser.

## Re-review after punch corrections — 18.0.1.97.0

- Approve a fixed fine, correct arrival to on time: show zero and Needs Review.
- Verify Logs show prior amount/reviewer, old/new punches and the correcting user.
- Cancel keeps the correction pending; a pre-edit popup cannot approve.
- Approve zero, recompute the existing draft and export: remove the fine once.
- Correct OT checkout: re-review changed OT while unchanged fines stay saved.
- Add/delete/move punches: flag the affected existing review date; retain audits.
- No-op/metadata writes and refreshes do not invalidate approvals.
- Draft compute/confirmation waits for corrected reviews; finalized salary lines
  and states remain saved. Audit records reject edits/deletion.

Validation: **239 Odoo tests passed**, **21 production OWL Chromium tests passed**,
and the installed correction -> Logs -> zero reapproval -> payroll -> XLSX flow
passed on an isolated test database. No live deployment or SaaS changes.
See [workflow and installed test command](docs/PUNCH_CORRECTIONS_RE_REVIEW.md).

Daily Attendance default pagination (18.0.1.98.0): all 21 production OWL browser
tests passed. The dropdown starts at 50, remains switchable to 10/25, and flat
pagination, search, pending review navigation and thumbnails retain their behavior.

### Salary Rate Conversion (18.0.1.99.0 / Attendance OT-Fine 18.0.3.35.0)

- [x] Working Schedule default and date-specific work sessions.
- [x] Fixed 8-hour daily fine and 1x/1.5x/2x OT rates.
- [x] Monthly calendar-day divisor, explicit Hourly rates, fixed-rate isolation.
- [x] Invalid fixed hours rejected; no-session date fallback.
- [x] Saved approvals/salary lines retained; stale rate popup requires reopening.
- [x] Installed Chromium conditional fields and saved review rate payload.
- [ ] Client acceptance on Basha (09:51 arrival, 5-minute grace, Fixed 8: fine 1.84).

247 combined attendance/payroll-report Odoo tests passed on the isolated test DB.

### Kiosk versus manual attendance logs

- [x] Routine kiosk check-in/out and split sessions show one log per punch event.
- [x] Backend routine audits retained; mixed bulk creation keeps manual events.
- [x] Manual edit of an existing kiosk punch produces one HR update.
- [x] Refresh/no-op does not add logs.
- [x] Routine-source corrections still invalidate affected approvals and block draft compute.
- [x] Approval/reapproval events remain visible.
- [x] Legacy photo-correlated capture duplicates hidden; genuine corrections retained.
- [ ] Client validation of kiosk photos and manual HR edit on staging.

### Legacy audit list regression — 18.0.1.101.0

- [x] Reproduced the reported list.filtered AttributeError before the fix.
- [x] Legacy audit helper accepts recordsets, lists and empty lists.
- [x] Real dashboard with photo-correlated legacy check-in/checkout suppresses
  routine duplicates and retains the manual correction.
- [ ] Staging/live acceptance after upgrade and all-worker restart.

## Date-switch performance validation — 6 November 2026

Daily Ops **18.0.1.102.0** and Attendance OT/Fine **18.0.3.36.0** passed
**191 Odoo tests**, zero failures/errors, on the isolated
`raaviya_independent_fresh_test` database. All **21 production OWL Chromium tests**
passed. The installed Chromium scenario switched between populated/empty dates,
retained the mounted search input and refreshed the saved punch time; kiosk,
manual and legacy audit checks also passed. Regression checks verify photo links
without filestore binary reads, unchanged custom metrics/base OT without redundant
writes, and immediate detection refresh after a policy-only edit.

A synthetic 12-employee/two-punch-per-employee profile reduced dashboard queries
from 449 to 404. This fixture does not measure customer database/network latency.
Client acceptance remains: switch several populated dates in the restored local
DB, confirm inline Updating with no global loading overlay, then verify a manual
time autosave and a review still remain tied to the selected date. No deployment
or customer database changes were performed.

## Open check-in late visibility — 6 November 2026

Daily Ops **18.0.1.103.0** and Attendance OT/Fine **18.0.3.37.0** passed
**194 Odoo tests**, zero failures/errors, on `raaviya_independent_fresh_test`.
New coverage checks Daily/Monthly open late arrivals across stored attendance,
dashboard and review, morning grace, post-break return, no forecast missing
sessions/early/gap, no pay from an open punch, disabled late rules, unchanged
approval after checkout and re-review after a newly introduced early exit.

Installed Chromium script `tests/browser/verify_open_checkin_late.py` passed:
09:57 check-in against 09:45 start with five-minute grace displays seven fine
minutes before checkout, including the combined review popup. It verifies zero
worked/early/gap hours and leaves approval untouched. Automated fixtures use an
isolated test database; local customer acceptance and deployment remain pending.

## Salary history and overview visibility — 6 November 2026

Daily Ops **18.0.1.104.0** passed **40 targeted Odoo tests**, zero failures/errors
(backend assets and independent attendance), plus all **21 production OWL Chromium
tests**. Installed Chromium verified the native payslip Revision History button,
read-only saved 885-to-900 before/after detail, the employee Salary Overview history
button, explicit confirmed-only summary labels and table geometry at 1920px with
chatter visible. Header/row bounds stay inside the bordered panel without overlap.
The scoped margin reset removes native notebook negative margins; filler rows are
hidden only in this embedded read-only payslip list.

History actions use existing employee revisions across contracts, with normal
ACL/company rules and no sudo. Existing salary calculation, revision application,
contracts, approval snapshots and finalized salaries remain unchanged. Upgrade
Daily Ops and reload; customer local acceptance and deployment remain pending.

## Dedicated salary overview table — 6 November 2026

Daily Ops **18.0.1.105.0** passed **40 targeted Odoo tests**, zero failures/errors,
and **23 production OWL Chromium tests**. New OWL cases exercise wrapped/escaped
names, saved payslip navigation, negative values and page totals, pagination and
an explicit empty state without filler rows. Installed Chromium verified native
field loading/formatting, both history buttons and the saved 885-to-900 revision.
It checked full header/row bounds with chatter visible at 1920px and no horizontal
overflow at the natural form width or a constrained 700px section. The widget no
longer renders a native o_list_renderer inside Salary Overview.

The prior native-list CSS fix did not resolve the customer's local screenshot.
This release replaces that renderer instead of relying on further margin overrides.
Customer theme/deployment acceptance still requires upgrading and loading the new
assets locally. No customer records or production deployment were changed.

## Read-only employee daily parity — 6 November 2026

Daily Ops **18.0.1.106.0** completed **200 Odoo tests**, zero failures/errors.
After the final summary-count adjustment, all **29 partial-attendance tests** also
completed with zero failures/errors. All **25 production OWL Chromium tests**
passed. Installed Chromium confirmed live monthly/daily Fine/OT equality with a
stale draft review, preserved exclusion labels and money, known open-punch late
minutes, next-day checkout labels, no leave-creation button and navigation to
exactly one employee on the selected daily-dashboard date. Source punch times,
worked hours and saved review financial fields were compared before/after reads.

New backend coverage includes policy-only proposal refresh, saved approvals and
exclusions, manual status without fabricated punches, a context timezone different
from the user timezone, overnight checkout dates, pending versus validated half-day
leave, Monthly paid/withheld statuses and coherent displayed-date summary counts.
The employee browser refreshes just that employee's range and shares display
selection with the daily service; it does not run the whole-company dashboard for
every date. Remaining acceptance: compare the customer's actual November dates,
particularly the original 2 November source punches. No customer timestamps,
financial decisions or finalized salaries were changed or automatically approved.
