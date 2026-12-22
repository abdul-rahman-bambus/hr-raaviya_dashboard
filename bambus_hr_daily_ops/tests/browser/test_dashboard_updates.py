"""Render the production OWL components in Chromium with delayed ORM responses.

Run: ODOO_SOURCE=/path/to/odoo python -m unittest discover \
    -s bambus_hr_daily_ops/tests/browser -v
Requires: pip install playwright; Chromium (or CHROMIUM_BIN).
No running Odoo server or database is needed for these UI regression tests.
"""
import os
from pathlib import Path
import re
import unittest

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2] / 'static/src'
OWL = Path(os.environ['ODOO_SOURCE']) / 'addons/web/static/lib/owl/owl.js'


class DashboardUpdates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch(
            executable_path=os.environ.get('CHROMIUM_BIN', '/usr/bin/chromium'),
            args=['--no-sandbox'],
        )

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()

    def setUp(self):
        self.page = self.browser.new_page()
        self.errors = []
        self.page.on('pageerror', lambda error: self.errors.append(str(error)))
        self.page.route('http://dashboard.test/**', lambda route: route.fulfill(
            body='<html><body><div id="app"></div></body></html>', content_type='text/html'))
        self.page.goto('http://dashboard.test/')
        self.page.add_script_tag(path=str(OWL))
        self.page.add_script_tag(content='''
            const { Component, onWillStart, onWillUnmount, useEffect, useRef, useState } = owl;
            const useService = name => owl.useEnv().services[name];
            const useSetupAction = () => {};
            const _t = (text, ...args) => args.reduce((value, arg) => value.replace('%s', arg), text);
            const registry = { category: () => ({ add() {} }) };
            const user = { context: { allowed_company_ids: [1, 2] } };
            window.requests = []; window.notifications = [];
            const pending = (...args) => new Promise((resolve, reject) => {
                requests.push({ args, resolve, reject });
            });
            window.services = {
                orm: { call: pending, searchRead: pending },
                action: { doAction() {} },
                notification: { add: (...args) => notifications.push(args) },
            };
            services.orm.silent = {call: (...args) => {
                window.silentCalls = (window.silentCalls || 0) + 1;
                return pending(...args);
            }};
            window.employee = id => ({id, name: `Employee ${id}`, department: 'Factory',
                contract_type: 'Monthly', shift: 'Day', status: 'present', logs: [],
                check_in_value: '08:00', check_out_value: '17:00', worked_hours: 8,
                has_attendance: true, fine_enabled: true, overtime_enabled: true});
            window.dailyData = date => ({date, company: 'Test Company', metrics: {},
                daily_attendance: Array.from({length: 25}, (_, i) => employee(i + 1)),
                departments: [], shifts: []});
            window.monthlyData = month => ({month, month_label: month,
                employee: {id: 1, name: 'Employee 1'}, metrics: {}, rows: []});
        ''')
        for name in ('attendance_dashboard', 'attendance_editor', 'employee_attendance', 'employee_dashboard'):
            source = (ROOT / f'js/{name}.js').read_text()
            source = re.sub(r'^import .*;\n', '', source, flags=re.MULTILINE)
            source = source.replace('export class ', 'class ')
            component = {'attendance_dashboard': 'AttendanceDashboard',
                         'attendance_editor': 'AttendanceEditor',
                         'employee_attendance': 'EmployeeAttendance',
                         'employee_dashboard': 'EmployeeDashboard'}[name]
            self.page.add_script_tag(content=source + f'\nwindow.{component} = {component};')
        templates = ''.join((ROOT / f'xml/{name}.xml').read_text().split('<templates xml:space="preserve">')[1].split('</templates>')[0]
                            for name in ('attendance_dashboard', 'attendance_editor', 'employee_attendance', 'employee_dashboard'))
        self.page.evaluate('(templates) => window.templates = templates', '<templates>' + templates + '</templates>')

    def tearDown(self):
        self.page.close()
        self.assertEqual(self.errors, [], 'OWL component should render without browser errors')

    def mount(self, component, result):
        self.page.evaluate('''component => {
            window.app = new owl.App(window[component], {templates, env: {services},
                props: {action: {params: {employee_id: 1, selected_date: '2026-10-07'}}}});
            window.mounted = app.mount(document.querySelector('#app')).then(c => window.component = c);
        }''', component)
        self.page.wait_for_function('requests.length === 1')
        self.page.evaluate(f'requests[0].resolve({result})')
        self.page.wait_for_function('window.component && !component.state.loading')
        self.tick()

    def tick(self):
        self.page.evaluate('() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))')

    def mount_salary_table(self, empty=False):
        self.page.add_style_tag(path=str(ROOT / 'css/employee_dashboard.css'))
        self.page.add_script_tag(content="""
            const standardFieldProps = {name: {type: String}, record: {type: Object}, readonly: {type: Boolean, optional: true}};
            const formatDate = value => value;
            const formatMonetary = value => value.toFixed(2);
            class SalaryPager extends Component { static template = 'SalaryPager'; static props = ['*']; }
            const Pager = SalaryPager;
            window.openedSlips = [];
            services.action.doAction = action => openedSlips.push(action);
            window.salaryRow = (id, amount) => ({resId:id, fields:{state:{selection:[['draft','Draft']]}},
                data:{name:'Salary <test> ' + id,date_from:'10/01/2026',date_to:'10/31/2026',
                    basic_pay:amount,gross_pay:amount,net_pay:amount,state:'draft'}});
            window.salaryList = {offset:0,limit:2,count:3,records:[salaryRow(10,900),salaryRow(11,-15)],
                load: async ({offset,limit}) => {salaryList.offset=offset;salaryList.limit=limit;
                    salaryList.records=[salaryRow(12,500)];}};
        """)
        source = (ROOT / 'js/salary_payslip_table.js').read_text()
        source = re.sub(r'^import .*;\n', '', source, flags=re.MULTILINE).replace('export class ', 'class ')
        self.page.add_script_tag(content=source + '\nwindow.SalaryPayslipTable = SalaryPayslipTable;')
        template = (ROOT / 'xml/salary_payslip_table.xml').read_text().split('<templates xml:space="preserve">')[1].split('</templates>')[0]
        self.page.evaluate("""template => window.salaryTemplates = "<templates><t t-name='SalaryPager'><span>Pager</span></t>" + template + "</templates>" """, template)
        if empty:
            self.page.evaluate('salaryList.records=[];salaryList.count=0')
        self.page.evaluate("""() => {
            document.querySelector('#app').style.width='700px';
            window.app = new owl.App(SalaryPayslipTable, {templates:salaryTemplates,env:{services},
                props:{name:'slip_ids',readonly:true,record:{data:{slip_ids:salaryList,payslip_currency_id:[1,'USD']}}}});
            window.mounted = app.mount(document.querySelector('#app')).then(c => window.component=c);
        }""")
        self.page.wait_for_function('window.component')
        self.tick()

    def test_salary_table_wraps_names_opens_saved_slips_and_paginates_totals(self):
        self.mount_salary_table()
        self.assertEqual(self.page.locator('.o_bso_payslip_row').count(), 2)
        self.assertEqual(self.page.locator('tbody img').count(), 0)
        self.assertIn('885.00', self.page.locator('tfoot').inner_text())
        self.assertIn('Total shown', self.page.locator('tfoot').inner_text())
        self.assertTrue(self.page.locator('.o_bso_payslips').evaluate('(el) => el.scrollWidth <= el.clientWidth'))
        self.page.locator('.o_bso_payslip_link').first.click()
        self.assertEqual(self.page.evaluate('openedSlips[0].res_id'), 10)
        self.page.evaluate('component.pagerProps.onUpdate({offset:2,limit:2})')
        self.tick()
        self.assertEqual(self.page.locator('.o_bso_payslip_row').count(), 1)
        self.assertIn('500.00', self.page.locator('tfoot').inner_text())
        self.assertEqual(self.page.evaluate('salaryList.offset'), 2)
        self.assertEqual(self.page.locator('.o_list_renderer').count(), 0)

    def test_empty_salary_table_has_explicit_message_without_filler_or_totals(self):
        self.mount_salary_table(empty=True)
        self.assertIn('No payslips yet.', self.page.locator('tbody').inner_text())
        self.assertEqual(self.page.locator('tbody tr').count(), 1)
        self.assertEqual(self.page.locator('tfoot').count(), 0)

    def test_employee_attendance_is_readonly_and_routes_hr_to_filtered_daily_dashboard(self):
        self.mount('EmployeeAttendance', "({...monthlyData('2026-10'), can_manage_attendance:true, rows:[{date:'2026-10-07',status:'present',status_label:'Present',check_in:'9:57 AM',check_out:'12:16 AM',check_out_day_offset:1,worked_hours:9.25,fine_hours:7/60,overtime_hours:0,fine_review_state:'submitted',overtime_review_state:'rejected',logs:[],leave_id:false}]})")
        self.assertIn('(+1 day)', self.page.locator('.o_bea_status').inner_text())
        self.assertIn('Needs Review', self.page.locator('.o_bea_detail.fine').inner_text())
        self.assertIn('Excluded', self.page.locator('.o_bea_detail').first.inner_text())
        self.assertEqual(self.page.get_by_role('button', name='Leave', exact=True).count(), 0)
        self.page.evaluate('() => {window.openedActions=[]; services.action.doAction=action=>openedActions.push(action);}')
        self.page.get_by_role('button', name='Open Daily Dashboard', exact=True).click()
        self.assertEqual(self.page.evaluate('openedActions[0].params.selected_date'), '2026-10-07')
        self.assertEqual(self.page.evaluate('openedActions[0].params.filter_employee_id'), 1)
        self.page.evaluate('component.state.data.can_manage_attendance=false')
        self.tick()
        self.assertEqual(self.page.get_by_role('button', name='Open Daily Dashboard', exact=True).count(), 0)

    def test_employee_filter_limits_daily_navigation_and_clears_with_daily_attendance(self):
        self.mount('AttendanceEditor', "dailyData('2026-10-07')")
        self.page.evaluate('component.state.employeeFilterId=2;component.state.query="Employee 2"')
        self.tick()
        self.assertEqual(self.page.locator('.o_bae_employee').count(), 1)
        self.page.get_by_role('button', name='Daily Attendance', exact=True).click()
        self.tick()
        self.assertEqual(self.page.locator('.o_bae_employee').count(), 25)

    def test_daily_attendance_highlights_only_missing_checkout_cards(self):
        self.mount('AttendanceEditor', """(() => {
            const data = dailyData('2026-10-07');
            data.daily_attendance[0].missing_checkout = true;
            return data;
        })()""")
        highlighted = self.page.locator('.o_bae_employee.o_bae_missing_checkout')
        self.assertEqual(highlighted.count(), 1)
        self.assertEqual(
            highlighted.locator('.o_bae_missing_checkout_label').inner_text(),
            'Missing Checkout',
        )
        self.page.evaluate('component.state.data.daily_attendance[0].missing_checkout = false')
        self.tick()
        self.assertEqual(highlighted.count(), 0)

    def test_daily_attendance_omits_card_photos_and_keeps_photos_in_logs(self):
        photos = []
        self.page.on('request', lambda request: photos.append(request.url) if '/web/image/' in request.url else None)
        self.mount('AttendanceEditor', "dailyData('2026-10-07')")
        self.assertEqual(self.page.locator('.o_bae_employee').count(), 25)
        self.assertEqual(self.page.locator('.o_bae_employee img').count(), 0)
        self.page.get_by_title('Next day').click()
        self.page.evaluate("""() => {
            const data = dailyData('2026-10-08');
            data.daily_attendance[0].logs = [{
                id: '1-in', type: 'check_in', label: 'Punched In',
                image_url: '/web/image/hr.attendance/1/recognized_face_checkin',
            }];
            requests[1].resolve(data);
        }""")
        self.tick()
        self.assertEqual(self.page.locator('.o_bae_employee img').count(), 0)
        self.assertEqual(photos, [])
        self.page.get_by_role('button', name='Logs').first.click()
        photo = self.page.locator('.o_bea_log img')
        self.assertEqual(photo.get_attribute('src'), '/web/image/hr.attendance/1/recognized_face_checkin')

    def test_zero_correction_stays_visible_in_fine_filter_and_explains_re_review(self):
        self.mount('AttendanceEditor', "(() => { const data = dailyData('2026-10-07'); "
                   "data.daily_attendance = [{...employee(1), fine_hours: 0, fine_review_pending: true}]; "
                   "return data; })()")
        self.page.evaluate("component.state.statusFilter = 'fine'")
        self.tick()
        self.assertEqual(self.page.locator('.o_bae_employee').count(), 1)
        self.page.locator('.o_bae_action.fine').click()
        self.page.evaluate("""requests[1].resolve({wizard_id: 1, adjustment: 'review', employee: 'Employee 1',
            date: '2026-10-07', re_review_required: true, items: [{id: 1, label: 'Late Fine', hours: 0,
            detected_hours: 0, rate: 0, calculation_type: 'fixed', calculation_options: [['fixed', 'Fixed Amount']]}],
            currency: {symbol: '₹', position: 'before', decimal_places: 2}})""")
        self.tick()
        self.assertIn('Attendance was corrected', self.page.locator('.o_baa_body .alert-warning').inner_text())
        self.assertIn('0.00', self.page.locator('.o_baa_total').inner_text())
        self.assertTrue(self.page.get_by_role('button', name='Approve Remaining Items').is_enabled())

    def test_daily_wage_badges_use_contract_wage_type_without_grouping(self):
        self.page.add_style_tag(path=str(ROOT / 'css/attendance_dashboard.css'))
        self.mount('AttendanceEditor', "(() => { const data = dailyData('2026-10-07'); "
                   "data.daily_attendance = ['monthly', 'daily', 'hourly', ''].map((wage_type, i) => "
                   "({...employee(i + 1), wage_type, contract_type: 'Unrelated contract label'})); "
                   "return data; })()")
        self.assertEqual(self.page.locator('.o_bae_group_title').count(), 0)
        badges = self.page.locator('.o_bae_wage_badge')
        self.assertEqual(badges.all_text_contents(), ['Monthly', 'Daily', 'Hourly', 'Wage type unavailable'])
        self.assertEqual(self.page.locator('.o_bae_employee').count(), 4)
        colours = []
        for index, kind in enumerate(('monthly', 'daily', 'hourly', 'unknown')):
            self.assertIn('o_bae_wage_' + kind, badges.nth(index).get_attribute('class'))
            colours.append(badges.nth(index).evaluate('(node) => getComputedStyle(node).backgroundColor'))
        self.assertEqual(len(set(colours)), 4)

    def test_daily_roster_is_flat_and_paginates_across_departments(self):
        self.mount('AttendanceEditor', "(() => { const data = dailyData('2026-10-07'); "
                   "data.daily_attendance.forEach((e, i) => e.department = i % 2 ? 'Office' : 'Factory'); "
                   "return data; })()")
        self.assertEqual(self.page.locator('.o_bae_group_title').count(), 0)
        self.assertEqual(self.page.locator('#o_bae_page_size').input_value(), '50')
        self.assertEqual(self.page.locator('.o_bae_employee').count(), 25)
        self.page.locator('#o_bae_page_size').select_option('10')
        self.tick()
        self.assertEqual(self.page.locator('.o_bae_employee').count(), 10)
        self.page.evaluate("component.state.currentPage = 2")
        self.tick()
        self.assertEqual(self.page.locator('.o_bae_employee').count(), 10)
        self.assertEqual(self.page.locator('.o_bae_employee strong').first.inner_text(), 'Employee 11')
        self.page.evaluate("component.state.currentPage = 3")
        self.tick()
        self.assertEqual(self.page.locator('.o_bae_employee').count(), 5)
        self.page.evaluate("component.state.query = 'Employee 25'; component.state.currentPage = 1")
        self.tick()
        self.assertEqual(self.page.locator('.o_bae_employee').count(), 1)
        self.assertEqual(self.page.locator('.o_bae_employee strong').first.inner_text(), 'Employee 25')

    def test_pencil_opens_selected_employee_day_and_reports_access_errors(self):
        self.mount('AttendanceEditor', "dailyData('2026-10-07')")
        self.page.evaluate('() => { window.openedActions = []; services.action.doAction = action => openedActions.push(action); }')
        buttons = self.page.get_by_role('button', name='Open attendance entries', exact=True)
        self.assertEqual(buttons.count(), 25)
        buttons.nth(1).click()
        self.assertEqual(self.page.evaluate('requests[1].args'),
                         ['bambus.attendance.dashboard', 'open_dashboard_attendance_entries', [2, '2026-10-07']])
        self.page.evaluate("requests[1].resolve({type: 'ir.actions.act_window', res_model: 'hr.attendance', domain: [['employee_id', '=', 2]]})")
        self.tick()
        self.assertEqual(self.page.evaluate('openedActions[0].res_model'), 'hr.attendance')
        buttons.first.click()
        self.page.evaluate('requests[2].reject(new Error("Access denied"))')
        self.tick()
        self.assertEqual(self.page.evaluate('openedActions.length'), 1)
        self.assertEqual(self.page.evaluate('notifications[0][0]'), 'Access denied')

    def test_daily_screens_keep_nodes_focus_and_filters_during_date_change(self):
        for name in ('AttendanceDashboard', 'AttendanceEditor'):
            with self.subTest(component=name):
                if name != 'AttendanceDashboard':
                    self.page.evaluate('app.destroy(); requests.length = 0')
                self.mount(name, "dailyData('2026-10-07')")
                self.page.evaluate('''() => {
                    window.search = document.querySelector('input[type=search]');
                    search.focus(); component.state.query = 'Employee';
                    component.moveDate(1); component.moveDate(1); component.moveDate(1);
                }''')
                self.tick()
                self.assertTrue(self.page.evaluate('search.isConnected && document.activeElement === search'))
                self.assertEqual(self.page.locator('input[type=date]').input_value(), '2026-10-10')
                self.assertEqual(self.page.locator('[role=status]').count(), 1)
                self.assertEqual(self.page.evaluate('requests.length'), 2)
                self.page.evaluate("requests[1].resolve(dailyData('2026-10-08'))")
                self.tick()
                self.assertEqual(self.page.evaluate('component.state.data.date'), '2026-10-07')
                self.assertEqual(self.page.evaluate('requests[2].args[3].selected_date'), '2026-10-10')
                self.assertEqual(self.page.evaluate('silentCalls'), 3 if name == 'AttendanceDashboard' else 6)
                self.page.evaluate("requests[2].resolve(dailyData('2026-10-10'))")
                self.tick()
                self.assertEqual(self.page.evaluate('component.state.data.date'), '2026-10-10')
                self.assertTrue(self.page.evaluate('search.isConnected && document.activeElement === search'))
                self.assertEqual(self.page.evaluate('component.state.query'), 'Employee')

    def test_company_switch_discards_old_company_response_and_queued_date(self):
        self.mount('AttendanceEditor', "dailyData('2026-10-07')")
        self.page.evaluate('''() => {
            component.moveDate(1);
            component.moveDate(1);
            user.context.allowed_company_ids = [2, 1];
            requests[1].resolve({...dailyData('2026-10-08'), company: 'Old company'});
        }''')
        self.tick()
        self.assertEqual(self.page.evaluate('requests.length'), 2)
        self.assertEqual(self.page.evaluate('component.state.data.date'), '2026-10-07')
        self.page.evaluate('() => { app.destroy(); requests.length = 0; }')
        self.mount('AttendanceEditor', "{...dailyData('2026-10-07'), company: 'New company'}")
        self.assertEqual(self.page.evaluate('component.state.data.company'), 'New company')

    def test_same_date_updates_keep_page_and_errors_keep_content(self):
        self.mount('AttendanceDashboard', "dailyData('2026-10-07')")
        self.page.evaluate('() => { component.state.currentPage = 2; component.load(); }')
        self.page.evaluate("requests[1].resolve(dailyData('2026-10-07'))")
        self.tick()
        self.assertEqual(self.page.evaluate('component.state.currentPage'), 2)
        self.page.evaluate('() => { window.search = document.querySelector("input[type=search]"); component.moveDate(1); }')
        self.page.evaluate('requests[2].reject(new Error("Network unavailable"))')
        self.tick()
        self.assertTrue(self.page.evaluate('search.isConnected'))
        self.assertIn('Showing 2026-10-07', self.page.locator('.alert').inner_text())
        self.page.get_by_text('Try Again', exact=True).click()
        self.assertEqual(self.page.evaluate('requests[3].args[3].selected_date'), '2026-10-08')
        self.page.evaluate("requests[3].resolve(dailyData('2026-10-08'))")
        self.tick()
        self.assertEqual(self.page.evaluate('component.state.currentPage'), 1)

    def test_editor_autosaves_without_rebuilding_rows_and_locks_date(self):
        self.mount('AttendanceEditor', "dailyData('2026-10-07')")
        self.page.evaluate('window.row = document.querySelector(".o_bae_employee")')
        self.page.locator('input[title="Punch In"]').first.fill('09:00')
        self.tick()
        self.assertTrue(self.page.locator('input[type=date]').is_disabled())
        self.assertEqual(self.page.evaluate('requests[1].args[2][1]'), '2026-10-07')
        self.assertEqual(self.page.evaluate('requests[1].args[2][2].check_in'), '09:00')
        self.page.evaluate('requests[1].resolve({line_id: 1, worked_hours: 7, status: "present"})')
        self.tick()
        self.assertTrue(self.page.evaluate('row.isConnected'))
        self.assertFalse(self.page.locator('input[type=date]').is_disabled())
        self.assertEqual(self.page.evaluate('requests.length'), 2, 'Autosave should not reload the action')
        self.page.locator('input[type=date]').fill('2026-10-08')
        self.tick()
        self.assertTrue(self.page.locator('input[title="Punch In"]').first.is_disabled())
        self.page.evaluate("requests[2].resolve(dailyData('2026-10-08'))")
        self.tick()
        self.assertFalse(self.page.locator('input[title="Punch In"]').first.is_disabled())

    def test_old_leave_and_adjustment_responses_cannot_update_new_date(self):
        self.mount('AttendanceEditor', "dailyData('2026-10-07')")
        self.page.evaluate("() => { component.syncEmployee(component.state.data.daily_attendance[0]); component.openAdjustment(component.state.data.daily_attendance[0], 'overtime'); component.moveDate(1); }")
        self.page.evaluate("requests[3].resolve(dailyData('2026-10-08'))")
        self.tick()
        self.page.evaluate("requests[1].resolve({...dailyData('2026-10-07'), metrics: {total: 999}}); requests[2].resolve({wizard_id: 1})")
        self.tick()
        self.assertEqual(self.page.evaluate('component.state.data.date'), '2026-10-08')
        self.assertIsNone(self.page.evaluate('component.state.adjustment'))
        self.assertIsNone(self.page.evaluate('component.state.data.metrics.total ?? null'))

    def test_month_changes_preserve_calendar_and_ignore_old_responses(self):
        self.mount('EmployeeAttendance', "monthlyData('2026-10')")
        self.page.evaluate('component.state.activeView = "calendar"')
        self.tick()
        self.page.evaluate('window.tabs = document.querySelector(".o_bea_tabs"); component.moveMonth(1); component.moveMonth(1)')
        self.tick()
        self.assertTrue(self.page.evaluate('tabs.isConnected'))
        self.assertEqual(self.page.locator('input[type=month]').input_value(), '2026-12')
        self.page.evaluate("requests[2].resolve(monthlyData('2026-12'))")
        self.tick()
        self.page.evaluate('requests[1].reject(new Error("Old request failed"))')
        self.tick()
        self.assertEqual(self.page.evaluate('component.state.data.month'), '2026-12')
        self.assertEqual(self.page.evaluate('component.state.activeView'), 'calendar')
        self.assertEqual(self.page.evaluate('component.state.error'), '')
        self.assertTrue(self.page.evaluate('tabs.isConnected'))

    def test_employee_list_refresh_keeps_filters_selection_and_groups(self):
        self.mount('EmployeeDashboard', '[{id:1, name:"Employee 1", department_id:[1,"Factory"]}]')
        self.page.evaluate('''() => {
            component.state.query = 'Employee'; component.state.selectedIds = [1];
            window.groups = document.querySelector('.o_bed_groups'); component.load();
        }''')
        self.tick()
        self.assertTrue(self.page.evaluate('groups.isConnected'))
        self.page.evaluate('requests[1].reject(new Error("Network unavailable"))')
        self.tick()
        self.assertTrue(self.page.evaluate('groups.isConnected'))
        self.assertEqual(self.page.evaluate('component.state.selectedIds'), [1])
        self.assertEqual(self.page.evaluate('component.state.query'), 'Employee')

    def test_employee_list_uses_current_profile_thumbnail(self):
        self.mount('EmployeeDashboard', """[{id:1, name:"Employee 1",
            write_date:"2026-12-01 10:11:00"}]""")
        image = self.page.locator('.o_bed_avatar')
        self.assertEqual(image.get_attribute('src'),
                         '/web/image/hr.employee/1/image_128?unique=2026-12-01%2010%3A11%3A00')
        self.assertEqual(image.get_attribute('loading'), 'lazy')
        self.page.evaluate('() => { component.load(); }')
        self.page.evaluate("""requests[1].resolve([{id:1, name:"Employee 1",
            write_date:"2026-12-01 10:14:00"}])""")
        self.tick()
        self.assertEqual(image.get_attribute('src'),
                         '/web/image/hr.employee/1/image_128?unique=2026-12-01%2010%3A14%3A00')

    def test_combined_review_deletes_one_item_and_saves_without_refresh(self):
        self.mount('AttendanceEditor', "dailyData('2026-10-07')")
        self.page.evaluate('''() => {
            window.row = document.querySelector('.o_bae_employee');
            component.openAdjustment(component.state.data.daily_attendance[0], 'overtime');
        }''')
        self.assertEqual(self.page.evaluate('requests[1].args[1]'), 'get_dashboard_review')
        self.page.evaluate('''requests[1].resolve({wizard_id: 7, adjustment: 'review',
            employee: 'Employee 1', date: '2026-10-07', daily_rate: 100, hourly_rate: 12.5,
            salary_per_minute: 100/480, currency: {symbol: '₹', position: 'before', decimal_places: 2},
            items: [
                {id: 'overtime', label: 'Overtime', hours: 8, detected_hours: 8,
                 calculation_type: 'salary_1_5', rate: 0, note: '', calculation_options: [['salary_1_5','1.5x Salary']]},
                {id: 1, label: 'Late Fine', hours: 1, detected_hours: 1,
                 calculation_type: 'salary_minute', rate: 0, note: '', calculation_options: [['salary_minute','Per Minute']]},
                {id: 2, label: 'Break / Gap Fine', hours: 1, detected_hours: 1,
                 calculation_type: 'salary_minute', rate: 0, note: '', calculation_options: [['salary_minute','Per Minute']]}
            ]})''')
        self.tick()
        dialog = self.page.get_by_role('dialog')
        self.assertIn('₹ 150.00', dialog.inner_text())
        self.assertEqual(dialog.get_by_role('button', name='Delete / Ignore').count(), 3)
        dialog.get_by_role('button', name='Delete / Ignore').nth(2).click()
        self.tick()
        self.assertEqual(dialog.get_by_role('button', name='Delete / Ignore').count(), 2)
        dialog.get_by_role('button', name='Approve Remaining Items').click()
        self.tick()
        self.assertEqual(self.page.evaluate('requests[2].args[1]'), 'save_dashboard_review')
        self.assertEqual(self.page.evaluate('requests[2].args[2][1].map(item => item.id)'), ['overtime', 1])
        self.page.evaluate('requests[2].resolve({})')
        self.tick()
        self.page.evaluate("requests[3].resolve(dailyData('2026-10-07'))")
        self.tick()
        self.assertTrue(self.page.evaluate('row.isConnected'))
        self.assertEqual(self.page.get_by_role('dialog').count(), 0)

    def test_main_roster_updates_only_saved_cards_and_keeps_latest_counts(self):
        self.mount('AttendanceEditor', """Object.assign(dailyData('2026-10-07'),
            {paging: {total: 25, next_offset: 25, has_more: false}})""")
        self.page.evaluate("""() => {
            window.originalRows = [...document.querySelectorAll('.o_bae_employee')];
            const person = component.state.data.daily_attendance[0];
            component.state.adjustment = {wizard_id: 1, adjustment: 'review', date: '2026-10-07',
                employee: person.name, items: [], employeeRecord: person};
            component.saveAdjustment();
        }""")
        self.page.evaluate('requests[1].resolve({})')
        self.page.wait_for_function('requests.length === 3')
        first_options = self.page.evaluate('requests[2].args[3]')
        self.assertEqual(first_options, {
            'selected_date': '2026-10-07', 'offset': 0, 'limit': 1,
            'refresh_employee_id': 1, 'employee_filter_id': False,
            'status_filter': 'all', 'query': '', 'after_review': True,
        })
        self.assertFalse(self.page.evaluate('component.state.loading'))
        cards = self.page.locator('.o_bae_employee')
        self.assertTrue(cards.nth(1).get_by_title('Review overtime').is_enabled())
        self.page.evaluate("() => { component.setStatus(component.state.data.daily_attendance[1], 'absent'); }")
        self.page.evaluate("requests[3].resolve({status: 'absent'})")
        self.page.wait_for_function('requests.length === 5')
        self.assertEqual(self.page.evaluate("requests[4].args[3].refresh_employee_id"), 2)
        self.page.evaluate("""requests[4].resolve({metrics: {fine_review_count: 2},
            daily_attendance: [{...employee(2), status: 'absent'}]})""")
        self.tick()
        self.page.evaluate("""requests[2].resolve({metrics: {fine_review_count: 3},
            daily_attendance: [{...employee(1), fine_review_state: 'approved'}]})""")
        self.tick()
        self.assertTrue(self.page.evaluate("""originalRows.every(
            (row, index) => document.querySelectorAll('.o_bae_employee')[index] === row)"""))
        self.assertEqual(self.page.evaluate('component.state.totalRows'), 25)
        self.assertEqual(self.page.evaluate('component.state.data.metrics.fine_review_count'), 2)
        self.assertEqual(self.page.evaluate('component.state.data.daily_attendance[0].fine_review_state'), 'approved')
        self.assertEqual(self.page.evaluate('requests.length'), 5)

    def test_filtered_approval_keeps_matching_cards_and_updates_scroll_offset(self):
        self.mount_paged_editor()
        self.page.evaluate("""() => {
            component.state.data.daily_attendance.forEach(person => person.fine_hours = .5);
            component.state.statusFilter = 'fine';
        }""")
        self.tick()
        self.page.evaluate("""() => {
            window.firstCard = document.querySelector('.o_bae_employee');
            window.secondCard = document.querySelectorAll('.o_bae_employee')[1];
            window.saveFirstCard = () => {
                const person = component.state.data.daily_attendance[0];
                component.state.adjustment = {wizard_id: 1, adjustment: 'review', date: '2026-10-07',
                    employee: person.name, items: [], employeeRecord: person};
                component.saveAdjustment();
            };
            saveFirstCard();
        }""")
        self.page.evaluate('requests[1].resolve({})')
        self.page.wait_for_function('requests.length === 3')
        self.assertEqual(self.page.evaluate('requests[2].args[3].refresh_employee_id'), 1)
        self.assertEqual(self.page.evaluate('requests[2].args[3].status_filter'), 'fine')
        self.page.evaluate("""requests[2].resolve({metrics: {fine_review_count: 8},
            daily_attendance: [{...employee(1), fine_hours: .5, fine_review_state: 'approved'}],
            card_refresh: {total: 60}})""")
        self.page.wait_for_function('!component.state.savingIds[1]')
        self.assertTrue(self.page.evaluate('firstCard.isConnected && secondCard.isConnected'))
        self.assertEqual(self.page.evaluate('component.state.nextOffset'), 25)
        self.assertFalse(self.page.evaluate('component.state.loading'))

        self.page.evaluate('saveFirstCard()')
        self.page.evaluate('requests[3].resolve({})')
        self.page.wait_for_function('requests.length === 5')
        self.page.evaluate("""requests[4].resolve({metrics: {fine_review_count: 8},
            daily_attendance: [], card_refresh: {total: 59}})""")
        self.page.wait_for_function('!component.state.savingIds[1]')
        self.tick()
        self.assertFalse(self.page.evaluate('firstCard.isConnected'))
        self.assertTrue(self.page.evaluate('secondCard.isConnected'))
        self.assertEqual(self.page.evaluate('component.state.statusFilter'), 'fine')
        self.assertEqual(self.page.evaluate('component.state.totalRows'), 59)
        self.assertEqual(self.page.evaluate('requests.length'), 5)
        self.page.evaluate("() => { component.loadMore(); }")
        self.page.wait_for_function('requests.length === 6')
        self.assertEqual(self.page.evaluate('requests[5].args[3].offset'), 24)

    def test_combined_approval_filter_and_per_action_approved_colors(self):
        self.page.add_style_tag(path=str(ROOT / 'css/attendance_dashboard.css'))
        self.mount('AttendanceEditor', """({...dailyData('2026-10-07'),
            metrics: {approval_review_count: 3},
            daily_attendance: [
                {...employee(1), fine_review_state: 'approved', overtime_review_pending: true},
                {...employee(2), overtime_review_state: 'approved', fine_review_pending: true},
                {...employee(3), fine_review_pending: true, overtime_review_pending: true},
                {...employee(4), fine_review_state: 'approved', overtime_review_state: 'approved'},
            ]})""")
        cards = self.page.locator('.o_bae_employee')
        fine = cards.nth(0).get_by_title('Review late / fine')
        overtime = cards.nth(1).get_by_title('Review overtime')
        self.assertIn('Approved', fine.inner_text())
        self.assertIn('Approved', overtime.inner_text())
        self.assertEqual(fine.evaluate('(button) => getComputedStyle(button).backgroundColor'), 'rgb(133, 35, 42)')
        self.assertEqual(overtime.evaluate('(button) => getComputedStyle(button).backgroundColor'), 'rgb(32, 60, 102)')
        self.assertEqual(cards.nth(2).get_by_text('Approved').count(), 0)

        dropdown = self.page.locator('.o_bad_filter_control select')
        self.assertEqual(dropdown.locator("option[value='approvals']").inner_text(), 'Late & OT Approvals')
        self.assertEqual(dropdown.locator("option[value='fine_review'], option[value='overtime_review']").count(), 0)
        self.page.get_by_role('button', name='3 to review').click()
        self.tick()
        self.assertEqual(dropdown.input_value(), 'approvals')
        self.assertEqual(cards.count(), 3)
        self.assertEqual(self.page.get_by_text('Employee 3', exact=True).count(), 1)
        self.assertEqual(self.page.get_by_text('Employee 4', exact=True).count(), 0)

    def test_same_day_approvals_reuse_detection_and_failed_filter_locks_edits(self):
        self.mount_paged_editor()
        self.page.locator('.o_bad_filter_control select').select_option('approvals')
        self.page.wait_for_function('requests.length === 2')
        self.assertEqual(self.page.evaluate(
            'requests[1].args[3].context.bambus_reuse_attendance_detection'), 'approval_filter')
        self.assertFalse(self.page.evaluate("'reuse_detection' in requests[1].args[3]"))
        self.page.evaluate("""requests[1].reject(Object.assign(new Error('Odoo Server Error'), {
            exceptionName: 'odoo.exceptions.ValidationError', data: {message: 'Invalid attendance filter.'},
        }))""")
        self.tick()
        self.assertIn('Invalid attendance filter.', self.page.locator('.alert').inner_text())
        self.assertFalse(self.page.evaluate("component.canEditAttendance"))
        self.page.get_by_text('Try Again', exact=True).click()
        self.page.wait_for_function('requests.length === 3')
        self.assertFalse(self.page.evaluate("Boolean(requests[2].args[3].context)"))
        self.page.evaluate("requests[2].resolve(pagedData('2026-10-07'))")
        self.tick()

        self.page.evaluate('() => { component.moveDate(1); }')
        self.page.wait_for_function('requests.length === 4')
        self.assertFalse(self.page.evaluate("Boolean(requests[3].args[3].context)"))
        self.page.evaluate("requests[3].resolve(pagedData('2026-10-08'))")
        self.tick()

    def test_last_paged_approval_rechecks_date_before_switching_filter(self):
        self.mount('AttendanceEditor', """Object.assign(dailyData('2026-10-07'),
            {paging: {total: 25, next_offset: 25, has_more: false}})""")
        self.page.evaluate("""() => {
            component.state.statusFilter = 'overtime_review';
            component.state.adjustment = {wizard_id: 1, adjustment: 'review', date: '2026-10-07',
                employee: 'Employee 1', items: [], employeeRecord: component.state.data.daily_attendance[0]};
            component.saveAdjustment();
        }""")
        self.page.evaluate('requests[1].resolve({})')
        self.page.wait_for_function('requests.length === 3')
        options = self.page.evaluate('requests[2].args[3]')
        self.assertTrue(options['after_review'])
        self.assertEqual(options['status_filter'], 'overtime_review')
        self.assertEqual(options['refresh_employee_id'], 1)
        self.assertIn('Attendance adjustments saved', self.page.evaluate('notifications[0][0]'))
        self.page.evaluate("""requests[2].resolve({metrics: {overtime_review_count: 0, fine_review_count: 1},
            daily_attendance: [], card_refresh: {total: 0, reload_review_filter: true}})""")
        self.page.wait_for_function('requests.length === 4')
        self.assertTrue(self.page.evaluate('requests[3].args[3].after_review'))
        self.assertEqual(self.page.evaluate('requests[3].args[3].refresh_employee_id ?? null'), None)
        self.page.evaluate("""() => {
            const data = dailyData('2026-10-07');
            data.daily_attendance = [{...employee(2), fine_review_pending: true}];
            requests[3].resolve({...data, status_filter: 'fine_review',
                paging: {total: 1, next_offset: 1, has_more: false}});
        }""")
        self.tick()
        self.assertEqual(self.page.evaluate('requests.length'), 4)
        self.assertEqual(self.page.evaluate('component.state.statusFilter'), 'fine_review')
        self.assertEqual(self.page.evaluate('component.state.selectedDate'), '2026-10-07')
        self.assertIn('Employee 2', self.page.locator('.o_bae_employee').inner_text())

    def test_last_approval_clears_review_filter_and_preserves_date(self):
        self.mount('AttendanceEditor', "dailyData('2026-10-07')")
        self.page.evaluate("""() => {
            component.state.statusFilter = 'overtime_review';
            component.state.data.daily_attendance[0].overtime_review_pending = true;
            component.state.adjustment = {wizard_id: 1, adjustment: 'review', date: '2026-10-07',
                employee: 'Employee 1', items: [], employeeRecord: component.state.data.daily_attendance[0]};
            component.saveAdjustment();
        }""")
        self.page.evaluate('requests[1].resolve({})')
        self.tick()
        self.page.evaluate("requests[2].resolve(dailyData('2026-10-07'))")
        self.tick()
        self.assertEqual(self.page.evaluate('component.state.statusFilter'), 'all')
        self.assertEqual(self.page.evaluate('component.state.selectedDate'), '2026-10-07')
        self.assertGreater(self.page.locator('.o_bae_employee').count(), 0)

    def test_broad_fine_and_overtime_filters_return_after_last_approval(self):
        for metric in ('fine', 'overtime'):
            with self.subTest(metric=metric):
                if metric == 'overtime':
                    self.page.evaluate('app.destroy(); requests.length = 0')
                self.mount('AttendanceEditor', "dailyData('2026-10-07')")
                self.page.evaluate("""metric => {
                    component.openMetric(metric);
                    const employee = component.state.data.daily_attendance[0];
                    employee[metric + '_hours'] = .25;
                    employee[metric + '_review_pending'] = true;
                    component.state.adjustment = {wizard_id: 1, adjustment: 'review', date: '2026-10-07',
                        employee: 'Employee 1', items: [], employeeRecord: employee};
                    component.saveAdjustment();
                }""", metric)
                self.page.evaluate('requests[1].resolve({})')
                self.tick()
                self.page.evaluate("""metric => {
                    const data = dailyData('2026-10-07');
                    data.daily_attendance[0][metric + '_hours'] = .25;
                    requests[2].resolve(data);
                }""", metric)
                self.tick()
                self.assertEqual(self.page.evaluate('component.state.statusFilter'), 'all')
                self.assertEqual(self.page.evaluate('component.state.selectedDate'), '2026-10-07')
                self.assertEqual(self.page.locator('.o_bae_employee').count(), 25)

    def test_daily_attendance_button_clears_filters_without_changing_date(self):
        self.mount('AttendanceEditor', "dailyData('2026-10-07')")
        self.page.evaluate("""() => {
            component.openMetric('fine'); component.state.query = 'Employee 1';
            component.state.currentPage = 2;
        }""")
        self.tick()
        self.page.get_by_role('button', name='Daily Attendance', exact=True).click()
        self.tick()
        self.assertEqual(self.page.evaluate('component.state.statusFilter'), 'all')
        self.assertEqual(self.page.evaluate('component.state.query'), '')
        self.assertEqual(self.page.evaluate('component.state.currentPage'), 1)
        self.assertEqual(self.page.evaluate('component.state.selectedDate'), '2026-10-07')
        self.assertEqual(self.page.evaluate('requests.length'), 1)
        self.assertEqual(self.page.get_by_role('button', name='Daily Attendance', exact=True).count(), 0)

    def test_review_moves_to_remaining_fines_instead_of_empty_ot_filter(self):
        self.mount('AttendanceEditor', "dailyData('2026-10-07')")
        self.page.evaluate("""() => {
            component.state.statusFilter = 'overtime_review';
            component.syncEmployee(component.state.data.daily_attendance[0], '2026-10-07', true);
        }""")
        self.page.evaluate("""() => {
            const data = dailyData('2026-10-07'); data.daily_attendance[0].fine_review_pending = true;
            requests[1].resolve(data);
        }""")
        self.tick()
        self.assertEqual(self.page.evaluate('component.state.statusFilter'), 'fine_review')
        self.assertEqual(self.page.locator('.o_bae_employee').count(), 1)

    def test_half_day_button_opens_confirmation_without_optimistic_leave(self):
        self.mount('AttendanceEditor', "dailyData('2026-10-07')")
        self.page.evaluate("""() => {
            window.openedActions = [];
            services.action.doAction = (action, options) => openedActions.push({action, options});
            component.createHalfDayLeave(component.state.data.daily_attendance[0]);
        }""")
        self.assertEqual(self.page.evaluate('requests[1].args[1]'), 'create_half_day_leave')
        self.page.evaluate("requests[1].resolve({type: 'ir.actions.act_window', res_model: 'bambus.hr.half.day.leave.wizard', context: {default_period: 'pm'}})")
        self.tick()
        self.assertEqual(self.page.evaluate('openedActions[0].action.context.default_period'), 'pm')
        self.assertEqual(self.page.evaluate('component.state.data.daily_attendance[0].status'), 'present')

    def test_legacy_session_review_opens_proposals_without_saving(self):
        self.mount('AttendanceEditor', "dailyData('2026-10-07')")
        self.page.evaluate("""() => {
            component.state.adjustment = {wizard_id: 1, adjustment: 'review', date: '2026-10-07',
                employee: 'Employee 1', employeeRecord: component.state.data.daily_attendance[0],
                can_review_sessions: true, items: []};
        }""")
        self.tick()
        self.page.get_by_role('button', name='Review Session Exceptions', exact=True).click()
        self.assertEqual(self.page.evaluate('requests[1].args[2]'), [1, '2026-10-07', True])
        self.page.evaluate("""requests[1].resolve({wizard_id: 2, adjustment: 'review', date: '2026-10-07',
            employee: 'Employee 1', resplit_fines: true, previous_fine_amount: 10, items: [],
            currency: {symbol: '₹', position: 'before', decimal_places: 2}})""")
        self.tick()
        self.assertIn('replaces the previous fine decisions', self.page.get_by_role('dialog').inner_text())
        self.page.get_by_role('button', name='Cancel', exact=True).click()
        self.assertEqual(self.page.evaluate('requests.length'), 2)

    def test_combined_review_scrolls_body_and_keeps_buttons_visible(self):
        self.page.add_style_tag(path=str(ROOT / 'css/attendance_dashboard.css'))
        self.mount('AttendanceEditor', "dailyData('2026-10-07')")
        self.page.evaluate("""() => {
            component.state.adjustment = {wizard_id: 7, adjustment: 'review',
                employee: 'Employee 1', date: '2026-10-07', daily_rate: 100, hourly_rate: 12.5,
                currency: {symbol: '₹', position: 'before', decimal_places: 2},
                contract_wage_label: 'Monthly Wage', contract_wage_amount: 3000,
                items: ['Overtime', 'Late Fine', 'Break / Gap Fine', 'Early Exit Fine'].map((label, id) => ({
                    id, label, hours: 1, detected_hours: 1, rate: 100, note: '',
                    calculation_type: 'salary_1_5', calculation_options: [['fixed', 'Fixed Amount'], ['salary_1_5', '1.5x Salary']]
                }))};
        }""")
        self.assertIn('Monthly Wage: ₹ 3000.00', self.page.locator('.o_baa_contract_wage').inner_text())
        self.assertTrue(self.page.evaluate("document.querySelector('.o_baa_modal_backdrop').parentElement === document.body"))
        for width, height in ((1366, 600), (1024, 768), (390, 640), (800, 320)):
            with self.subTest(viewport=(width, height)):
                self.page.set_viewport_size({'width': width, 'height': height})
                self.tick()
                bounds = self.page.evaluate("""() => {
                    const modal = document.querySelector('.o_baa_modal');
                    const body = modal.querySelector('.o_baa_body');
                    const header = modal.querySelector('.o_baa_header');
                    const footer = modal.querySelector('.o_baa_footer');
                    const before = [header.getBoundingClientRect().top, footer.getBoundingClientRect().bottom];
                    body.scrollTop = body.scrollHeight;
                    return {top: modal.getBoundingClientRect().top, bottom: modal.getBoundingClientRect().bottom,
                        scrollable: body.scrollHeight > body.clientHeight, scroll: body.scrollTop,
                        overflow: getComputedStyle(body).overflowY,
                        before, after: [header.getBoundingClientRect().top, footer.getBoundingClientRect().bottom]};
                }""")
                self.assertGreaterEqual(bounds['top'], 0)
                self.assertLessEqual(bounds['bottom'], height)
                self.assertEqual(self.page.get_by_role('dialog').locator('select').first.input_value(), 'salary_1_5')
                self.assertTrue(bounds['scrollable'])
                self.assertGreater(bounds['scroll'], 0)
                self.assertEqual(bounds['overflow'], 'auto')
                self.assertEqual(bounds['before'], bounds['after'])
                self.page.get_by_role('button', name='Approve Remaining Items').click(trial=True)

    def test_paid_special_day_labels_render_and_filter_in_editor(self):
        self.mount('AttendanceEditor', "dailyData('2026-10-18')")
        self.page.evaluate('''() => {
            const rows = component.state.data.daily_attendance;
            rows[0].status = 'paid_weekly_off'; rows[0].status_label = 'Paid Weekly Off'; rows[0].has_attendance = false;
            rows[1].status = 'paid_public_holiday'; rows[1].status_label = 'Paid Public Holiday'; rows[1].has_attendance = false;
            component.state.statusFilter = 'paid_weekly_off';
        }''')
        self.tick()
        self.assertEqual(self.page.locator('.o_bae_employee').count(), 1)
        self.assertIn('Paid Weekly Off', self.page.locator('.o_bae_employee_info').inner_text())
        self.assertNotIn('Not Marked', self.page.locator('.o_bae_employee_info').inner_text())
        self.page.evaluate("component.state.statusFilter = 'paid_public_holiday'")
        self.tick()
        self.assertIn('Paid Public Holiday', self.page.locator('.o_bae_employee_info').inner_text())

    def test_withhold_paid_day_accepts_blank_reason_updates_immediately_and_can_cancel(self):
        self.mount('AttendanceEditor', "dailyData('2026-10-07')")
        self.page.evaluate("""() => {
            const employee = component.state.data.daily_attendance[0];
            Object.assign(employee, {status: 'paid_weekly_off', status_label: 'Paid Weekly Off',
                has_attendance: false, paid_day_kind: 'weekly_off', paid_day_eligible: true,
                paid_day_withheld: false});
        }""")
        self.tick()
        self.page.get_by_role('button', name='Withhold Paid Day', exact=True).click()
        modal = self.page.get_by_role('dialog')
        self.assertTrue(modal.get_by_role('button', name='Confirm').is_enabled())
        self.assertTrue(self.page.locator('input[type=date]').is_disabled())
        modal.get_by_role('button', name='Cancel').click()
        self.tick()
        self.assertEqual(self.page.evaluate('requests.length'), 1)
        self.page.get_by_role('button', name='Withhold Paid Day', exact=True).click()
        modal.get_by_role('button', name='Confirm').click()
        self.tick()
        self.assertEqual(self.page.evaluate('requests[1].args[1]'), 'set_dashboard_paid_day')
        self.assertEqual(self.page.evaluate('requests[1].args[2]'),
                         [1, '2026-10-07', 'weekly_off', 'withhold', ''])
        self.page.evaluate("""() => {
            const data = dailyData('2026-10-07');
            Object.assign(data.daily_attendance[0], {status: 'unpaid_weekly_off',
                status_label: 'Unpaid Weekly Off', has_attendance: false,
                paid_day_kind: 'weekly_off', paid_day_eligible: true, paid_day_withheld: true});
            requests[1].resolve(data);
        }""")
        self.tick()
        self.assertEqual(self.page.get_by_role('dialog').count(), 0)
        self.assertIn('Unpaid Weekly Off', self.page.locator('.o_bae_employee_info').first.inner_text())
        self.page.get_by_role('button', name='Restore Paid Day', exact=True).click()
        self.tick()
        self.assertEqual(self.page.evaluate('component.state.paidDayDecision.action'), 'restore')
        self.assertTrue(self.page.get_by_role('dialog').get_by_role('button', name='Confirm').is_disabled())
        self.page.get_by_role('dialog').get_by_role('button', name='Cancel').click()

    def test_absence_and_normal_pay_decision_keep_recorded_punches_visible(self):
        self.mount('AttendanceEditor', "dailyData('2026-10-07')")
        self.page.evaluate("() => { component.setStatus(component.state.data.daily_attendance[0], 'absent'); }")
        self.assertEqual(self.page.evaluate('requests[1].args[2][2]'),
                         {'status': 'absent', 'status_manual': True})
        self.page.evaluate("requests[1].resolve({status: 'absent', worked_hours: 2})")
        self.tick()
        self.page.evaluate("""() => {
            const data = dailyData('2026-10-07');
            Object.assign(data.daily_attendance[0], {status: 'absent', status_label: 'Absent',
                paid_day_kind: 'regular', paid_day_eligible: true, worked_hours: 2});
            requests[2].resolve(data);
        }""")
        self.tick()
        self.page.get_by_role('button', name='Withhold Normal Day Pay', exact=True).click()
        modal = self.page.get_by_role('dialog')
        self.assertIn('Regular worked hours on payslip', modal.inner_text())
        self.assertIn('2h 00m', modal.inner_text())
        self.assertIn('0h 00m', modal.inner_text())
        modal.locator('textarea').fill('HR exception')
        modal.get_by_role('button', name='Confirm').click()
        self.tick()
        self.assertEqual(self.page.evaluate('requests[3].args[2]'),
                         [1, '2026-10-07', 'regular', 'withhold', 'HR exception'])
        self.page.evaluate("""() => {
            const data = dailyData('2026-10-07');
            Object.assign(data.daily_attendance[0], {status: 'absent', status_label: 'Absent',
                paid_day_kind: 'regular', paid_day_withheld: true, worked_hours: 2});
            requests[3].resolve(data);
        }""")
        self.tick()
        card = self.page.locator('.o_bae_employee_info').first
        self.assertIn('Normal Day Pay Withheld', card.inner_text())
        self.assertIn('2h 00m', card.inner_text())
        card.get_by_role('button', name='Restore Normal Day Pay', exact=True).click()
        self.assertEqual(self.page.evaluate('component.state.paidDayDecision.action'), 'restore')


    def mount_paged_editor(self):
        self.page.evaluate("""() => {
            window.IntersectionObserver = class {
                constructor(callback) { window.intersect = callback; }
                observe() {} disconnect() {}
            };
            window.pagedData = (date, offset=0, total=60) => {
                const data = dailyData(date);
                data.daily_attendance = Array.from({length:Math.min(25,total-offset)},
                    (_,index) => employee(offset+index+1));
                data.metrics = {employee_count:100, fine_review_count:9};
                data.paging = {offset,limit:25,total,next_offset:offset+data.daily_attendance.length,
                    has_more:offset+data.daily_attendance.length<total};
                return data;
            };
        }""")
        self.mount('AttendanceEditor', "pagedData('2026-10-07')")

    def test_paged_autosave_refreshes_only_target_card(self):
        self.mount_paged_editor()
        self.page.evaluate('window.savedRow = document.querySelector(".o_bae_employee")')
        self.page.locator('input[title="Punch In"]').first.fill('09:00')
        self.page.wait_for_function('requests.length === 2')
        self.tick()
        self.assertTrue(self.page.locator('input[type=date]').is_disabled())
        self.page.evaluate('requests[1].resolve({line_id:1,worked_hours:7,status:"present"})')
        self.page.wait_for_function('requests.length === 3')
        self.assertEqual(self.page.evaluate('requests[2].args[3].refresh_employee_id'), 1)
        self.assertEqual(self.page.evaluate('requests[2].args[3].limit'), 1)
        self.page.evaluate("""() => {
            const data=pagedData('2026-10-07',0,1);
            data.daily_attendance[0].check_in_value='09:00';
            requests[2].resolve(data);
        }""")
        self.page.wait_for_function('!component.state.savingIds[1]')
        self.assertTrue(self.page.evaluate('savedRow.isConnected'))
        self.assertEqual(self.page.locator('.o_bae_employee').count(), 25)
        self.assertEqual(self.page.locator('input[title="Punch In"]').first.input_value(), '09:00')
        self.assertEqual(self.page.evaluate('component.state.totalRows'), 60)

    def test_split_punch_editor_keeps_entered_times_and_refreshes_only_the_card(self):
        self.mount_paged_editor()
        self.page.add_style_tag(path=str(ROOT / 'css/attendance_dashboard.css'))
        self.page.add_style_tag(content='.o_bambus_attendance_dashboard { height: 420px; }')
        self.page.evaluate("""() => {
            const employee = component.state.data.daily_attendance[0];
            Object.assign(employee, {wage_type: 'monthly', missing_checkout: true});
            component.state.statusFilter = 'present';
            window.savedCard = document.querySelector('.o_bae_employee');
        }""")
        missing_checkout = self.page.get_by_role('button', name='Missing Checkout', exact=True)
        missing_checkout.evaluate('(button) => button.scrollIntoView({block: "start"})')
        self.assertEqual(self.page.locator('.o_bae_employee').first.get_by_role('button', name='Present', exact=True).count(), 0)
        self.assertEqual(self.page.locator('.o_bae_employee').first.locator('.o_bae_punch_tile.active').count(), 1)
        missing_checkout.click()
        scroll_top = self.page.locator('.o_bambus_attendance_dashboard').evaluate('(el) => el.scrollTop')
        self.assertGreater(scroll_top, 0)
        self.assertEqual(self.page.evaluate('requests[1].args.slice(1, 3)'), [
            'get_dashboard_punch_sessions', [1, '2026-10-07']])
        self.page.evaluate("""requests[1].resolve({version: [], sessions: [
            {id: 1, check_in: '09:50', check_out: '13:00', checkout_day_offset: 0},
            {id: 2, check_in: '19:00', check_out: '', checkout_day_offset: 0},
        ]})""")
        dialog = self.page.get_by_role('dialog', name='Update Punch Times')
        checkout = dialog.get_by_label('Check Out', exact=True).nth(1)
        checkout.wait_for()
        self.tick()
        self.assertTrue(checkout.evaluate('(input) => document.activeElement === input'))
        checkout.fill('00:30')
        dialog.get_by_role('checkbox', name='Next day').nth(1).check()
        dialog.get_by_role('button', name='+ Add Session').click()
        dialog.get_by_role('button', name='Delete session 3', exact=True).click()
        self.assertEqual(dialog.get_by_role('button', name='Undo').count(), 0)
        dialog.get_by_role('button', name='+ Add Session').click()
        dialog.get_by_label('Check In', exact=True).nth(2).fill('13:45')
        dialog.get_by_label('Check Out', exact=True).nth(2).fill('18:45')
        dialog.get_by_role('button', name='Delete session 1', exact=True).click()
        dialog.get_by_text('Will be deleted when you save').wait_for()
        dialog.get_by_role('button', name='Undo').click()
        dialog.get_by_role('button', name='Delete session 1', exact=True).click()
        self.assertEqual(self.page.evaluate('requests.length'), 2)
        dialog.get_by_role('button', name='Save All Changes').click()
        self.assertEqual(self.page.evaluate('requests[2].args[2][2][0]'), {'id': 1, 'deleted': True})
        self.assertEqual(self.page.evaluate('requests[2].args[2][2][1].checkout_day_offset'), 1)
        self.assertEqual(self.page.evaluate('requests[2].args[3].reason'), '')
        self.page.evaluate("requests[2].reject(new Error('Times overlap.'))")
        dialog.get_by_role('alert').get_by_text('Times overlap.').wait_for()
        self.assertEqual(dialog.get_by_label('Check Out', exact=True).first.input_value(), '00:30')
        self.assertEqual(dialog.get_by_role('button', name='Undo').count(), 1)
        dialog.get_by_role('button', name='Save All Changes').click()
        self.page.evaluate("""requests[3].resolve({
            daily_attendance: [{id: 1, check_out: '12:30 AM', worked_hours: 13.65, missing_checkout: false}],
            metrics: {punched_out: 25}, departments: [], shifts: [], card_refresh: {total: 60},
        })""")
        dialog.wait_for(state='hidden')
        self.assertTrue(self.page.evaluate('savedCard === document.querySelector(".o_bae_employee")'))
        self.assertEqual(self.page.locator('input[type=date]').input_value(), '2026-10-07')
        self.assertEqual(self.page.locator('.o_bambus_attendance_dashboard').evaluate('(el) => el.scrollTop'), scroll_top)
        self.assertEqual(self.page.evaluate('component.state.statusFilter'), 'present')
        self.assertEqual(self.page.evaluate('component.state.data.metrics.punched_out'), 25)
        self.assertEqual(self.page.evaluate('requests.length'), 4)

    def test_scroll_batch_appends_without_replacing_existing_rows(self):
        self.mount_paged_editor()
        self.page.evaluate("window.firstRow = component.state.data.daily_attendance[0]; intersect([{isIntersecting:true}])")
        self.page.wait_for_function('requests.length === 2')
        self.assertEqual(self.page.evaluate('requests[1].args[3].offset'), 25)
        self.assertTrue(self.page.evaluate('requests[1].args[3].context.bambus_reuse_attendance_detection'))
        self.assertFalse(self.page.evaluate("'reuse_detection' in requests[1].args[3]"))
        self.page.evaluate("requests[1].resolve(pagedData('2026-10-07',25))")
        self.page.wait_for_function('component.state.data.daily_attendance.length === 50')
        self.assertTrue(self.page.evaluate('firstRow === component.state.data.daily_attendance[0]'))
        self.assertEqual(self.page.evaluate('component.state.data.metrics.fine_review_count'), 9)
        self.assertEqual(self.page.locator('.o_bae_employee').count(), 50)
        self.assertIn('50 of 60', self.page.locator('.o_bad_scroll_sentinel').inner_text())

    def test_old_scroll_response_cannot_replace_new_date(self):
        self.mount_paged_editor()
        self.page.evaluate("() => {component.loadMore(); component.load('2026-10-08');}")
        self.page.wait_for_function('requests.length === 3')
        self.page.evaluate("requests[2].resolve(pagedData('2026-10-08')); requests[1].resolve(pagedData('2026-10-07',25))")
        self.page.wait_for_function("!component.state.loading && component.state.data.date === '2026-10-08'")
        self.assertEqual(self.page.evaluate('component.state.data.daily_attendance.length'), 25)
        self.assertFalse(self.page.evaluate('component.state.loadingMore'))

    def test_server_search_invalidates_old_batch(self):
        self.mount_paged_editor()
        self.page.evaluate("component.loadMore(); component.updateQuery({target:{value:'Employee 59'}})")
        self.page.wait_for_function('requests.length === 3')
        self.assertEqual(self.page.evaluate('requests[2].args[3].query'), 'Employee 59')
        self.assertEqual(self.page.evaluate('requests[2].args[3].offset'), 0)
        self.page.evaluate("""() => {
            const data=pagedData('2026-10-07',0,1); data.daily_attendance=[employee(59)];
            requests[2].resolve(data); requests[1].resolve(pagedData('2026-10-07',25));
        }""")
        self.page.wait_for_function('!component.state.loading')
        self.assertEqual(self.page.evaluate('component.state.data.daily_attendance.map(row=>row.id)'), [59])

    def test_failed_scroll_preserves_rows_and_can_retry(self):
        self.mount_paged_editor()
        self.page.evaluate("component.loadMore(); requests[1].reject(new Error('Batch unavailable'))")
        self.page.wait_for_function('Boolean(component.state.moreError)')
        self.assertEqual(self.page.evaluate('component.state.data.daily_attendance.length'), 25)
        self.page.evaluate('() => {component.loadMore();}')
        self.page.wait_for_function('requests.length === 3')
        self.assertEqual(self.page.evaluate('requests[2].args[3].offset'), 25)
        self.page.evaluate("requests[2].resolve(pagedData('2026-10-07',25))")
        self.page.wait_for_function('component.state.data.daily_attendance.length === 50')
        self.assertEqual(self.page.evaluate('component.state.moreError'), '')

    def test_paged_csv_explicitly_fetches_all_matching_rows(self):
        self.mount_paged_editor()
        self.page.evaluate("""() => {
            URL.createObjectURL = blob => {window.exportedBlob=blob;return 'blob:test';};
            URL.revokeObjectURL = () => {};
            HTMLAnchorElement.prototype.click = () => {};
            component.downloadDailyAttendance();
        }""")
        self.page.wait_for_function('requests.length === 2')
        self.assertFalse(self.page.evaluate('requests[1].args[3].include_logs'))
        self.assertFalse(self.page.evaluate("'offset' in requests[1].args[3]"))
        self.page.evaluate("""() => {
            const data=pagedData('2026-10-07',0,60);
            data.daily_attendance=Array.from({length:60},(_,i)=>employee(i+1));
            delete data.paging;requests[1].resolve(data);
        }""")
        self.page.wait_for_function('Boolean(window.exportedBlob)')
        csv = self.page.evaluate('exportedBlob.text()')
        self.assertIn('Employee 60', csv)
        self.assertEqual(len(csv.splitlines()), 61)


if __name__ == '__main__':
    unittest.main()
