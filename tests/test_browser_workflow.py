import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from test_contract_workflows import EVIDENCE, HTTPTestCase, IMAGE
from workbench import ai_provider, ai_review


class BrowserWorkflow(HTTPTestCase):
    def test_import_preflight_and_contract_tools(self):
        if os.getenv('IW_BROWSER_TEST') != '1':
            self.skipTest('Set IW_BROWSER_TEST=1 to run browser smoke tests')
        from playwright.sync_api import expect, sync_playwright

        with sync_playwright() as browser_api:
            browser = browser_api.chromium.launch(channel=os.getenv('IW_BROWSER_CHANNEL') or None)
            context = browser.new_context(viewport={'width': 1200, 'height': 800},
                                          accept_downloads=True, permissions=['clipboard-read','clipboard-write'])
            page = context.new_page()
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            cancel_next = []
            def handle_dialog(dialog):
                if cancel_next:
                    cancel_next.pop()
                    dialog.dismiss()
                else:
                    dialog.accept()
            page.on('dialog',handle_dialog)
            context.route('**/*',lambda route: route.continue_() if route.request.url.startswith(self.origin+'/') else route.abort())
            page.set_default_timeout(6000)
            page.goto(self.origin)
            page.click('#import-launch')
            page.click('#copy-extraction')
            expect(page.locator('#toast')).to_contain_text('کپی')
            expected_prompt=self.request('/api/extraction-kit?schema_version=1.7')['instructions']
            self.assertEqual(expected_prompt,page.evaluate('navigator.clipboard.readText()').replace('\r\n','\n'))
            page.click('#import-text-tab')
            invalid = dict(self.fixture,requirements=self.fixture['requirements'] * 2)
            page.fill('#import-text',json.dumps(invalid))
            page.click('#do-import')
            expect(page.locator('#import-feedback')).to_contain_text('duplicate')
            self.assertEqual([],self.request('/api/projects'))
            page.fill('#import-text',json.dumps(self.fixture))
            cancel_next.append(True)
            page.click('#do-import')
            expect(page.locator('#import-feedback')).to_contain_text('Verification Project')
            self.assertEqual([],self.request('/api/projects'))
            page.click('#do-import')
            expect(page.locator('#heading')).to_have_text('Verification Project')
            project = self.request('/api/projects')[0]
            base = '/api/projects/' + project['id']

            def nav(name):
                if page.locator('.mobile-menu').is_visible():
                    page.locator('.mobile-menu').click()
                page.locator(f'[data-nav="{name}"]').click()

            nav('review')
            page.click('#audit')
            expect(page.locator('#audit-results')).not_to_be_empty()
            nav('trace')
            expect(page.locator('#trace-result tbody tr')).to_have_count(2)
            page.select_option('#trace-gap','journeys')
            expect(page.locator('#trace-result tbody tr')).to_have_count(1)
            page.select_option('#trace-gap','')
            if os.getenv('IW_QA_SCREENSHOT'):
                page.screenshot(path=os.environ['IW_QA_SCREENSHOT'])
            page.locator('[data-trace-id="UI-001"]').focus()
            page.keyboard.press('Enter')
            expect(page.locator('#visual')).to_be_visible()
            nav('history')
            page.fill('#history-label','Before')
            page.click('#history-create')
            expect(page.locator('#history-from option')).to_have_count(1)
            nav('intent')
            page.fill('[data-field="title"]','Browser revision')
            page.click('#save')
            expect(page.locator('#save')).to_be_disabled()
            nav('history')
            page.click('#history-restore')
            expect(page.locator('#history-diff')).to_contain_text('/title')
            page.locator('#history-diff button').click()
            expect(page.locator('#heading')).to_have_text('Verification Project')
            expect(page.locator('#history-from option')).to_have_count(3)

            nav('handoff')
            page.select_option('#handoff-profile','claude')
            expect(page.locator('#handoff-manifest')).to_contain_text('CLAUDE.md')
            expect(page.locator('#handoff-manifest')).to_contain_text('external_url_only')
            with page.expect_download() as download:
                page.click('#handoff-export')
            self.assertEqual('intent-claude.zip',download.value.suggested_filename)

            with patch.dict(os.environ, {'IW_AI_MODEL':'','IW_AI_API_KEY':'',
                                        'IW_AI_BASE_URL':'http://127.0.0.1:9999/v1'}):
                nav('ai-review')
                expect(page.locator('#ai-provider')).to_contain_text('غیرفعال')
                expect(page.locator('#ai-send')).to_be_disabled()
            self.request(base + '/references',IMAGE,headers={'Content-Type':'image/png'})
            page.reload()
            page.locator('[data-pid]').first.click()
            expect(page.locator('#heading')).to_have_text('Verification Project')
            ratings = {name:{'score':72,'reason':'Mock provider explanation'} for name in ai_review.REVIEW_DIMENSIONS}
            result = {'ratings':ratings,'findings':[{'id':'REQ-001','severity':'medium',
                                                   'detail':'Fixture detail','recommendation':'Fixture suggestion'}],
                      'limitations':[]}
            with patch.dict(os.environ, {'IW_AI_MODEL':'fixture','IW_AI_API_KEY':'browser-fixture-key',
                                        'IW_AI_BASE_URL':'http://127.0.0.1:9999/v1'}):
                with patch.object(ai_provider, 'ask_provider',return_value=result) as provider:
                    nav('ai-review')
                    page.check('#ai-vision')
                    page.check('#ai-images input[value="REF-002"]')
                    page.click('#ai-preview')
                    expect(page.locator('#ai-preview-data')).to_contain_text('image/png')
                    provider.assert_not_called()
                    page.click('#ai-send')
                    expect(page.locator('#ai-report')).to_contain_text('Mock provider explanation')
                    page.locator('[data-review-decision="rejected"]').click()
                    expect(page.locator('#ai-report')).to_contain_text('rejected')
                    provider.assert_called_once()

            nav('evidence')
            page.locator('#evidence-file').set_input_files({
                'name':'evidence.json','mimeType':'application/json','buffer':json.dumps(EVIDENCE).encode()
            })
            page.click('#evidence-preview')
            expect(page.locator('#evidence-preview-data')).to_contain_text('TASK-001')
            page.click('#evidence-apply')
            expect(page.locator('#evidence-report')).to_contain_text('Observed visible result')
            expect(page.locator('#evidence-report')).to_contain_text('unverified')
            page.select_option('#evidence-format','csv')
            with page.expect_download() as download:
                page.click('#evidence-export')
            self.assertEqual('acceptance-coverage.csv',download.value.suggested_filename)

            page.click('#import-launch')
            expect(page.locator('#import-heading')).to_have_text('ساخت پروژهٔ جدید از JSON')
            page.press('#import-dialog','Escape')
            nav('intent')
            page.click('#update-open-project')
            expect(page.locator('#import-heading')).to_have_text('به‌روزرسانی این پروژه با JSON')
            expect(page.locator('#import-description')).to_contain_text('Verification Project')
            page.click('#import-text-tab')
            page.fill('#import-text',json.dumps({'schema_version':'1.6','requirements':[
                {'id':'REQ-003','title':'Draft update requirement','reference_ids':['REF-001']}
            ]}))
            cancel_next.append(True)
            page.click('#do-import')
            expect(page.locator('#import-feedback')).to_contain_text('REQ-003')
            self.assertEqual(2,len(self.request(base)['requirements']))
            page.click('#do-import')
            expect(page.locator('#import-dialog')).to_be_hidden()
            expect(page.locator('#toast')).to_contain_text('پیش‌نویس')
            self.assertEqual(3,len(self.request(base)['requirements']))
            self.assertEqual(1,len(self.request('/api/projects')))

            page.evaluate("""() => {
                const files = new Map([['PROJECT_INTENT.md','previous contract']]);
                const folder = (path = '') => ({
                    getDirectoryHandle: async name => folder(path + name + '/'),
                    getFileHandle: async (name, {create}) => {
                        const key = path + name;
                        if (!create && !files.has(key)) throw new DOMException('Missing','NotFoundError');
                        return {
                            getFile: async () => new Blob([files.get(key)]),
                            createWritable: async () => ({
                                write: async data => files.set(key,data),
                                close: async () => {}
                            })
                        };
                    }
                });
                window.showDirectoryPicker = async () => folder();
                window.backupPaths = () => [...files.keys()].filter(name => name.startsWith('.intent-workbench-backups/'));
                window.installedContract = async () => JSON.parse(await new Blob([files.get('PROJECT_CONTEXT.json')]).text());
            }""")
            page.click('#install-project')
            expect(page.locator('#toast')).to_contain_text('نسخه پشتیبان')
            backups=page.evaluate('window.backupPaths()')
            self.assertTrue(any('update-v' in path and path.endswith('/PROJECT_INTENT.md') for path in backups))
            installed=page.evaluate('window.installedContract()')
            self.assertEqual(3,len(installed['requirements']))

            cancel_next.append(True)
            page.click('#trash-open-project')
            self.assertEqual(1,len(self.request('/api/projects')))
            page.click('#trash-open-project')
            expect(page.locator('#editor')).to_be_hidden()
            expect(page.locator('[data-pid]')).to_have_count(0)
            page.click('#open-trash')
            expect(page.locator('#trash-list')).to_contain_text('Verification Project')
            page.locator('#trash-list button').click()
            expect(page.locator('#trash-status')).to_contain_text('خالی')
            page.press('#project-trash','Escape')
            page.locator('[data-pid]').first.click()
            expect(page.locator('#heading')).to_have_text('Verification Project')
            self.assertEqual(3,len(self.request(base)['requirements']))

            page.set_viewport_size({'width':390,'height':844})
            nav('trace')
            expect(page.locator('.tool-scroll').first).to_be_visible()
            self.assertLessEqual(page.locator('body').evaluate('node => node.scrollWidth'),390)
            nav('history')
            expect(page.locator('#history-from')).to_be_visible()
            self.assertEqual([],errors)
            browser.close()

    def test_import_source_folder_then_update_and_reopen_packaged_contract(self):
        if os.getenv('IW_BROWSER_TEST') != '1':
            self.skipTest('Set IW_BROWSER_TEST=1 to run browser smoke tests')
        from playwright.sync_api import expect, sync_playwright

        with TemporaryDirectory() as temporary, sync_playwright() as browser_api:
            base_folder = Path(temporary)
            existing = base_folder/'existing-project'
            existing.mkdir()
            (existing/'README.md').write_text('# Existing Web Project\n\nCurrent project documentation.','utf-8')
            (existing/'REQUIREMENTS.md').write_text(
                '# Requirements\n\n'+('Background paragraph.\n'*320)+'\n'
                '| ID | Requirement | Acceptance |\n| --- | --- | --- |\n'
                '| REQ-002 | Retain saved text | Text is still present after reload. |\n'
                '| REQ-002 | Duplicate | Alternate criterion |\n'
                '| AC-001 | An acceptance record | Must not become a requirement |\n\n'
                '| ID | Requirement | Status | Evidence |\n| --- | --- | --- | --- |\n'
                '| FR-010 | Show an empty state | VERIFIED | Fixture report |\n'
                '| FR-011 | Update an entry | VERIFIED | Fixture report |\n\n'
                '```md\n| ID | Requirement | Acceptance |\n| --- | --- | --- |\n'
                '| REQ-999 | Fenced example | Ignored |\n```\n','utf-8')
            (existing/'ACCEPTANCE_TESTS.md').write_text(
                '# Acceptance\n\n## FR-011 — Update an entry\n\n'
                '- **Acceptance:** The updated entry is visible after save.\n'
                '- **Verification:** Not run.\n','utf-8')
            (existing/'package.json').write_text('{"name":"existing-web-project"}','utf-8')
            (existing/'.env').write_text('PRIVATE_LOCAL_FIXTURE=excluded','utf-8')
            (existing/'src').mkdir()
            (existing/'src'/'main.js').write_text('// source fixture excluded','utf-8')

            package = base_folder/'contract-package'
            references = package/'references'
            images = references/'images'
            images.mkdir(parents=True)
            asset = 'a'*32+'.png'
            (images/asset).write_bytes(IMAGE)
            (references/'REFERENCE_MAP.md').write_text(
                f'## REF-001: Sample\n\n- Image file: `references/images/{asset}`\n','utf-8')
            data = dict(self.fixture, project={'title':'Existing Workbench Contract'})
            (package/'PROJECT_CONTEXT.json').write_text(json.dumps(data),'utf-8')
            latest = base_folder/'latest-contract'
            latest.mkdir()
            latest_data={**data,'schema_version':'1.7','project':{
                'title':'Latest Workbench Contract','summary':'An authored portable contract'}}
            (latest/'Workspace_Intent_1.7.json').write_text(json.dumps(latest_data),'utf-8')

            browser = browser_api.chromium.launch(channel=os.getenv('IW_BROWSER_CHANNEL') or None)
            page = browser.new_page()
            page.set_default_timeout(6000)
            page.on('dialog',lambda dialog:dialog.accept())
            page.goto(self.origin)
            page.click('#import-folder')
            page.locator('#folder-import-files').set_input_files(str(existing))
            expect(page.locator('#folder-import-preview')).to_contain_text('README.md')
            expect(page.locator('#folder-import-preview')).not_to_contain_text('.env')
            expect(page.locator('#folder-import-preview')).to_contain_text('Current project documentation.')
            expect(page.locator('#folder-import-preview')).to_contain_text('معیار پذیرش 1 نیازمندی')
            self.assertEqual([],self.request('/api/projects'))
            page.press('#folder-import-dialog','Escape')
            self.assertEqual([],self.request('/api/projects'))

            page.click('#import-folder')
            page.locator('#folder-import-files').set_input_files(str(existing))
            page.click('#folder-import-apply')
            expect(page.locator('#heading')).to_have_text('Existing Web Project')
            project,=self.request('/api/projects')
            path='/api/projects/'+project['id']
            draft=self.request(path)
            self.assertEqual('draft',draft['status'])
            self.assertEqual('Current project documentation.',draft['summary'])
            self.assertEqual(['REQ-002','FR-010','FR-011'],[row['id'] for row in draft['requirements']])
            self.assertEqual('Text is still present after reload.',draft['requirements'][0]['acceptance'])
            self.assertTrue(draft['requirements'][0]['source_note'].startswith('REQUIREMENTS.md:'))
            self.assertEqual('',draft['requirements'][1]['acceptance'])
            self.assertEqual('The updated entry is visible after save.',draft['requirements'][2]['acceptance'])
            self.assertIn('ACCEPTANCE_TESTS.md:',draft['requirements'][2]['source_note'])
            blockers=[issue['code'] for issue in self.request(path+'/audit')['issues'] if issue['severity']=='blocker']
            self.assertEqual(['MISSING_ACCEPTANCE'],blockers)
            self.assertIn('Current project documentation.',draft['notes'])
            self.assertIn('package.json',draft['technical'])
            self.assertNotIn('PRIVATE_LOCAL_FIXTURE',json.dumps(draft))
            self.assertNotIn('source fixture excluded',json.dumps(draft))

            page.click('#update-open-project')
            page.click('#import-text-tab')
            page.fill('#import-text',json.dumps({'schema_version':'1.6','requirements':[
                {'id':'REQ-001','title':'Follow-up requirement'}
            ]}))
            page.click('#do-import')
            expect(page.locator('#import-dialog')).to_be_hidden()
            self.assertEqual(2,self.request(path)['version'])
            self.assertEqual('Follow-up requirement',next(row['title'] for row in self.request(path)['requirements']
                                                         if row['id']=='REQ-001'))

            page.click('#import-folder')
            page.locator('#folder-import-files').set_input_files(str(package))
            expect(page.locator('#folder-import-preview')).to_contain_text('references/images/'+asset)
            page.click('#folder-import-apply')
            expect(page.locator('#heading')).to_have_text('Existing Workbench Contract')
            restored=next(p for p in self.request('/api/projects') if p['title']=='Existing Workbench Contract')
            target='/api/projects/'+restored['id']
            contract=self.request(target)
            self.assertEqual(len(self.fixture['requirements']),len(contract['requirements']))
            filename=contract['references'][0]['filename']
            self.assertEqual(IMAGE,self.request(target+'/images/'+filename))
            page.click('#import-folder')
            page.locator('#folder-import-files').set_input_files(str(latest))
            expect(page.locator('#folder-import-preview')).to_contain_text('Workspace_Intent_1.7.json')
            page.click('#folder-import-apply')
            expect(page.locator('#heading')).to_have_text('Latest Workbench Contract')
            restored=next(p for p in self.request('/api/projects') if p['title']=='Latest Workbench Contract')
            self.assertEqual('1.7',self.request('/api/projects/'+restored['id']+'/json')['schema_version'])
            browser.close()

    def test_home_actions_open_all_projects_and_live_tools(self):
        if os.getenv('IW_BROWSER_TEST') != '1':
            self.skipTest('Set IW_BROWSER_TEST=1 to run browser smoke tests')
        from playwright.sync_api import expect, sync_playwright

        project=self.request('/api/import',self.fixture)
        for number in range(6):
            self.request('/api/projects',{'title':f'Extra project {number}'})

        with sync_playwright() as browser_api:
            browser=browser_api.chromium.launch(channel=os.getenv('IW_BROWSER_CHANNEL') or None)
            page=browser.new_page()
            page.set_default_timeout(6000)
            page.on('dialog',lambda dialog:dialog.accept())
            page.goto(self.origin)
            page.locator('.home-actions-grid [data-home-action="projects"]').click()
            expect(page.locator('#project-picker-list button')).to_have_count(7)
            page.fill('#project-picker-search','Verification')
            expect(page.locator('#project-picker-list button')).to_have_count(1)
            page.locator('#project-picker-list button').click()
            expect(page.locator('#heading')).to_have_text('Verification Project')
            sidebar_targets=page.locator('#workspace-sidebar [data-nav]').evaluate_all(
                'buttons => buttons.map(button => button.dataset.nav)')
            project_tabs=page.locator('#editor .tabs [data-tab]')
            tab_targets=project_tabs.evaluate_all('buttons => buttons.map(button => button.dataset.tab)')
            self.assertCountEqual([target for target in sidebar_targets if target not in ('home','projects')],
                                  tab_targets)
            for target in tab_targets:
                tab=page.locator(f'#editor .tabs [data-tab="{target}"]')
                tab.press('Enter')
                expect(page.locator(f'#editor > .panel[id="{target}"]')).to_be_visible()
                expect(tab).to_have_attribute('aria-current','page')

            page.reload()
            page.locator('[data-quick="trace"]').click()
            expect(page.locator('#project-picker-title')).to_contain_text('ردیابی نیازمندی‌ها')
            page.fill('#project-picker-search','Verification')
            page.locator('#project-picker-list button').click()
            expect(page.locator('#trace-result tbody tr')).to_have_count(2)
            page.locator('[data-nav="home"]').click()
            page.locator('[data-quick="handoff"]').click()
            expect(page.locator('#handoff')).to_be_visible()
            expect(page.locator('#handoff-manifest')).to_contain_text('codex')

            page.locator('[data-nav="home"]').click()
            page.locator('[data-quick="engineering"]').click()
            expect(page.locator('#engineering')).to_be_visible()
            page.fill('#atlas-query','SQLite')
            page.locator('#atlas-catalog-form button').click()
            expect(page.locator('#atlas-catalog-result')).to_contain_text('storage-sqlite')
            profile={'classes':['web'],'facts':{'ui':True,'web_ui':True,'custom_server':False,
                     'public_api':False,'persistent_data':False}}
            page.fill('#atlas-profile',json.dumps(profile))
            page.click('#atlas-preview')
            expect(page.locator('#atlas-report')).to_contain_text('Static delivery')
            page.click('#atlas-save')
            expect(page.locator('#atlas-report')).to_contain_text('گزارش ذخیره‌شده')
            stored=self.request('/api/projects/'+project['id']+'/engineering')
            self.assertEqual(['web'],stored['current']['contract']['classification'])
            self.assertFalse(stored['current']['stale'])
            browser.close()

    def test_mobile_rtl_drawer_and_project_navigation(self):
        if os.getenv('IW_BROWSER_TEST') != '1':
            self.skipTest('Set IW_BROWSER_TEST=1 to run browser smoke tests')
        from playwright.sync_api import expect, sync_playwright

        self.request('/api/import', self.fixture)
        with sync_playwright() as browser_api:
            browser = browser_api.chromium.launch(channel=os.getenv('IW_BROWSER_CHANNEL') or None)
            page = browser.new_page(viewport={'width': 390, 'height': 844})
            page.set_default_timeout(6000)
            page.goto(self.origin)
            sidebar = page.locator('#workspace-sidebar')
            menu = page.locator('#mobile-menu')
            dismiss = page.locator('#drawer-dismiss')
            expect(sidebar).to_be_hidden()

            menu.click()
            expect(menu).to_have_attribute('aria-expanded', 'true')
            expect(dismiss).to_be_focused()
            expect(page.locator('.main')).to_have_attribute('inert', '')
            dismiss.click()
            expect(menu).to_be_focused()

            menu.click()
            page.keyboard.press('Escape')
            expect(menu).to_be_focused()
            expect(sidebar).to_be_hidden()

            menu.click()
            sidebar.evaluate("el => Promise.all(el.getAnimations().map(animation => animation.finished))")
            bounds = sidebar.bounding_box()
            self.assertAlmostEqual(bounds['x'] + bounds['width'], 390, delta=1)
            page.locator('#drawer-backdrop').click(position={'x': 12, 'y': 80})
            expect(menu).to_be_focused()

            menu.click()
            page.locator('[data-nav="trace"]').click()
            expect(menu).to_have_attribute('aria-expanded', 'false')
            expect(page.locator('#project-picker-search')).to_be_focused()
            page.locator('#project-picker-list button').click()
            expect(page.locator('#trace-result tbody tr')).to_have_count(2)
            expect(page.locator('[data-nav="trace"]')).to_have_attribute('aria-current', 'page')
            expect(page.locator('#contract-version')).to_have_text('v1')
            project_tabs=page.locator('#editor .tabs')
            self.assertTrue(project_tabs.evaluate('nav => nav.scrollWidth <= nav.clientWidth'))
            atlas_tab=project_tabs.locator('[data-tab="engineering"]')
            atlas_tab.click()
            expect(page.locator('#engineering')).to_be_visible()
            expect(atlas_tab).to_have_attribute('aria-current','page')
            expect(sidebar).to_be_hidden()

            menu.click()
            page.set_viewport_size({'width': 1440, 'height': 940})
            expect(menu).to_be_hidden()
            expect(sidebar).to_be_visible()
            expect(page.locator('.main')).not_to_have_attribute('inert', '')
            expect(sidebar).not_to_have_attribute('inert', '')
            self.assertGreater(sidebar.bounding_box()['x'], page.locator('.main').bounding_box()['x'])
            browser.close()

    def test_workspace_ai_setup_before_project_evaluation(self):
        if os.getenv('IW_BROWSER_TEST') != '1':
            self.skipTest('Set IW_BROWSER_TEST=1 to run browser smoke tests')
        from playwright.sync_api import expect, sync_playwright

        with sync_playwright() as browser_api, patch.object(ai_provider, 'AI_SESSION_PROVIDER',None):
            browser=browser_api.chromium.launch(channel=os.getenv('IW_BROWSER_CHANNEL') or None)
            page=browser.new_page()
            page.set_default_timeout(6000)
            page.on('dialog',lambda dialog:dialog.accept())
            page.goto(self.origin)
            page.locator('.sidebar [data-ai-settings]').click()
            expect(page.locator('#ai-settings-dialog')).to_be_visible()
            page.fill('#ai-settings-base','http://127.0.0.1:9999/v1')
            page.fill('#ai-settings-model','workspace-fixture')
            page.fill('#ai-settings-key','workspace-fixture-key')
            page.locator('#ai-settings-form button[type=submit]').click()
            expect(page.locator('#ai-settings-feedback')).to_contain_text('ذخیره شد')
            expect(page.locator('#ai-settings-key')).to_have_value('')
            self.assertEqual([],self.request('/api/projects'))
            with patch.object(ai_provider, 'ask_provider',return_value={'ok':True}) as provider:
                page.click('#ai-settings-test')
                expect(page.locator('#ai-settings-feedback')).to_contain_text('پاسخ معتبر')
                self.assertEqual(ai_provider.AI_TEST_REQUEST,json.loads(provider.call_args.args[2])['messages'][0]['content'])
            page.press('#ai-settings-dialog','Escape')

            project=self.request('/api/import',self.fixture)
            page.reload()
            page.locator('[data-pid]').first.click()
            page.locator('[data-nav="ai-review"]').click()
            expect(page.locator('#ai-provider')).to_contain_text('workspace-fixture')
            page.fill('#ai-focus','Review data boundaries')
            page.check('#ai-include-evidence')
            page.click('#ai-preview')
            expect(page.locator('#ai-preview-data')).to_contain_text('Review data boundaries')
            expect(page.locator('#ai-preview-data')).to_contain_text('reported_evidence_counts')
            expect(page.locator('#ai-preview-data')).not_to_contain_text('workspace-fixture-key')
            self.assertEqual([],self.request('/api/projects/'+project['id']+'/ai-review')['reports'])
            browser.close()
