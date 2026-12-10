"""Isolated Chromium check: native MRTD, early/late TOD, countdown, settings and retakes.
Run from repository root: python study/tests/browser_check.py
Requires Playwright and Chromium (CHROMIUM_EXECUTABLE overrides /usr/bin/chromium).
"""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[2]
(ROOT/'study/test-results').mkdir(exist_ok=True)
with tempfile.TemporaryDirectory() as temp:
    temp=Path(temp)
    conf=(ROOT/'study/config.toml').read_text().replace('trials_per_contrast = 10','trials_per_contrast = 4').replace('practice_trials = 3','practice_trials = 1').replace('contrasts_k = [5.0, 4.0, 3.25, 2.5, 1.0]','contrasts_k = [5.0]').replace('break_every = 10','break_every = 1')
    (temp/'config.toml').write_text(conf)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    env=os.environ|{'DATABASE_URL':'','STUDY_CONFIG':str(temp/'config.toml'),'STUDY_DATABASE':str(temp/'study.sqlite3'),'STUDY_ADMIN_TOKEN':'browser-test-admin-key-32-characters','STUDY_PUBLIC_ORIGIN':'https://atlas-study.example','STUDY_SECURE_COOKIE':'0'}
    process=subprocess.Popen([sys.executable,'-m','uvicorn','study.server:app','--host','127.0.0.1','--port',str(port),'--no-access-log'],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    base=f'http://127.0.0.1:{port}'
    try:
        for _ in range(100):
            try:
                if urlopen(base+'/health').status==200:break
            except OSError:time.sleep(.1)
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=os.getenv('CHROMIUM_EXECUTABLE','/usr/bin/chromium'),headless=True,args=['--no-sandbox'])
            page=browser.new_page(viewport={'width':1000,'height':900});errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            enrollment_attempts=0
            def proxy_route(route):
                global enrollment_attempts
                if route.request.url.endswith('/api/enroll'):
                    enrollment_attempts+=1
                    if enrollment_attempts==1:
                        route.fulfill(status=503,content_type='application/json',body=json.dumps({'detail':'Temporary connection error; retry enrollment.'}));return
                route.continue_(headers=route.request.headers|({'origin':env['STUDY_PUBLIC_ORIGIN']} if route.request.method=='POST' else {}))
            page.route('**/api/**',proxy_route)
            def questionnaire():
                page.get_by_role('button',name='Read about participation').click()
                page.locator('#adult').check();page.locator('#consent').check()
                page.get_by_role('button',name='Continue to questionnaire').click()
            def fill_and_enroll():
                for group in page.locator('#questionnaire fieldset').all():
                    if not group.locator('input:checked').count():group.get_by_role('radio').first.check()
                page.get_by_role('button',name='Check my setup').click()
                page.get_by_role('button',name='Start my session').click()
            def next_group(test):
                page.get_by_role('heading',name='Take a moment.').wait_for()
                page.get_by_role('button',name='Continue',exact=False).click()
                page.get_by_role('button',name=f'Begin {test} next group').click()
            page.goto(base);questionnaire()
            assert page.locator('#questionnaire section').count()==4
            assert page.locator('#questionnaire fieldset').count()==15
            assert page.locator('#questionnaire select').count()==0
            page.get_by_role('button',name='Check my setup').click()
            assert page.get_by_role('heading',name='A little about your vision').is_visible()
            assert not page.locator('#questionnaire').evaluate('(form)=>form.checkValidity()')
            age=page.get_by_role('group',name='Age group',exact=True)
            age.get_by_role('radio',name='25–34',exact=True).check()
            page.keyboard.press('ArrowRight')
            assert age.get_by_role('radio',name='35–44',exact=True).is_checked()
            page.keyboard.press('ArrowLeft')
            assert age.locator('input:checked').count()==1
            assert age.get_by_role('radio',name='25–34',exact=True).is_checked()
            page.get_by_role('group',name='Known colour vision condition',exact=True).get_by_role('radio',name='Prefer not to say',exact=True).check()
            page.locator('input[name=viewing_distance_cm]').fill('65')
            page.set_viewport_size({'width':375,'height':812})
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
            page.screenshot(path=str(ROOT/'study/test-results/questionnaire-mobile.png'),full_page=True)
            page.set_viewport_size({'width':1000,'height':900})
            page.screenshot(path=str(ROOT/'study/test-results/questionnaire-sections.png'),full_page=True)
            fill_and_enroll()
            page.get_by_text('Temporary connection error; retry enrollment.',exact=True).wait_for()
            assert page.get_by_role('button',name='Start my session').is_enabled()
            page.get_by_role('button',name='Start my session').click()
            page.get_by_role('heading',name='Can you resolve all four bars?').wait_for()
            assert 'No time limit' in page.locator('#look-title').inner_text()
            page.get_by_role('button',name='Begin practice').click()
            page.get_by_text('Image visible · can you resolve all four bars?',exact=True).wait_for();page.keyboard.press('y')
            page.get_by_role('button',name='Finish practice').click()
            page.get_by_role('button',name='Begin MRTD test').click()
            page.get_by_text('Image visible · can you resolve all four bars?',exact=True).wait_for()
            # Preserve more than the old 10 s limit: native MRTD never closes by itself.
            page.wait_for_timeout(10200)
            assert page.get_by_role('button',name='Resolved',exact=False).is_enabled()
            assert not page.locator('.shutter-countdown').is_visible()
            assert 'PILOT / DEBUG' in page.locator('.target-code').inner_text()
            page.keyboard.press('y')
            for _ in range(3):
                next_group('MRTD');page.get_by_text('Image visible · can you resolve all four bars?',exact=True).wait_for();page.keyboard.press('y')
            page.get_by_role('heading',name='Which way does the triangle point?').wait_for()
            page.get_by_role('button',name='Begin practice').click()
            page.get_by_text('Image visible · you may answer now',exact=True).wait_for()
            assert page.get_by_role('button',name='↑ Up',exact=False).is_enabled()
            page.keyboard.press('ArrowUp')
            page.get_by_text('Answer recorded · target remains visible for the full exposure',exact=True).wait_for()
            page.get_by_role('button',name='Finish practice').click()
            page.get_by_role('button',name='Begin TOD test').click()
            page.get_by_text('Image visible · you may answer now',exact=True).wait_for()
            page.keyboard.press('ArrowRight')
            page.get_by_text('Answer recorded · target remains visible for the full exposure',exact=True).wait_for()
            next_group('TOD')
            # No answer during exposure: closed shutter exposes the extra-time countdown.
            page.locator('.shutter-countdown').wait_for(state='visible')
            page.wait_for_timeout(700)
            remaining=float(page.locator('.shutter-countdown strong').inner_text().split()[0])
            assert 8.5<remaining<10
            assert page.get_by_role('button',name='Can’t resolve / pass',exact=False).bounding_box()['y']<900
            page.screenshot(path=str(ROOT/'study/test-results/tod-countdown.png'),full_page=True)
            page.keyboard.press('Space')
            next_group('TOD');page.locator('.shutter-countdown').wait_for(state='visible')
            page.get_by_role('heading',name='Take a moment.').wait_for(timeout=15000)
            page.get_by_role('button',name='Continue',exact=False).click()
            page.get_by_role('button',name='Begin TOD next group').click()
            page.get_by_text('Image visible · you may answer now',exact=True).wait_for();page.reload()
            page.locator('h1').wait_for()
            if page.get_by_role('heading',name='An exposure was interrupted.').count():
                page.get_by_role('button',name='Record interruption & continue').click()
            page.get_by_role('heading',name='Thank you for taking part.').wait_for()
            headers={'Authorization':'Bearer '+env['STUDY_ADMIN_TOKEN']}
            data=page.request.get(base+'/api/admin/export/archive.json',headers=headers).json()
            assert len(data['responses'])==8
            survey=json.loads(data['sessions'][0]['questionnaire_json'])
            assert survey['age_group']=='25–34' and survey['colour_vision']=='prefer not to say'
            assert survey['viewing_distance_cm']==65 and survey['screen_diagonal_in']=='unknown'
            assert len(survey)==17
            bodies=[json.loads(r['payload_json']) for r in data['responses']]
            tod=[r for r in bodies if r['trial_id'].startswith('tod')]
            assert [r['outcome'] for r in tod]==['answered','answered','timeout','interrupted'],tod
            assert tod[0]['response_ms']<2000 and tod[0]['response_phase']=='exposure'
            assert tod[0]['post_close_response_ms'] is None
            assert tod[1]['answer']=='pass' and tod[1]['response_phase']=='post_close'
            assert 1990<=tod[0]['exposure_ms']<=2150
            assert 12000<=tod[2]['response_ms']<=12200 and tod[2]['post_close_response_ms']>=10000
            assert bodies[0]['response_ms']>10000
            report=page.request.get(base+'/api/admin/summary',headers=headers).json()
            assert report['completed']==1 and report['clean_complete']==0
            catch=[r for r in report['protocols'][0]['summary_all'] if r['test']=='mrtd'][0]
            assert catch['catch_false_alarms']==1 and catch['catch_answered']==1
            first_pid=data['sessions'][0]['participant_id']
            page.goto(base+'/researcher');page.get_by_label('Researcher access key').fill(env['STUDY_ADMIN_TOKEN'])
            page.get_by_role('button',name='Load overview').click();page.get_by_text('Overview loaded.',exact=False).wait_for()
            page.get_by_role('button',name='MRTD results',exact=True).click()
            page.get_by_text('MRTD · 1–4 of 4 rows',exact=False).wait_for()
            page.get_by_label('Show every column',exact=True).check()
            page.locator('#result-table').get_by_role('columnheader',name='q_age_group',exact=True).wait_for()
            page.locator('#result-table').get_by_role('button',name='Full record').first.click()
            assert page.locator('#record-details').is_visible()
            assert page.locator('#record-fields').get_by_text('delta_k',exact=True).is_visible()
            page.get_by_label('Cohort',exact=True).select_option('clean')
            page.get_by_text('No matching saved records. Try All records or another session/configuration.',exact=True).wait_for()
            page.get_by_label('Cohort',exact=True).select_option('complete')
            page.get_by_text('MRTD · 1–4 of 4 rows',exact=False).wait_for()
            page.get_by_role('button',name='TOD results',exact=True).click()
            page.get_by_text('TOD · 1–4 of 4 rows',exact=False).wait_for()
            with page.expect_download() as analysis_download:
                page.get_by_role('button',name='Download analysis JSON',exact=True).click()
            analysis_path=analysis_download.value.path()
            detailed=json.loads(Path(analysis_path).read_text())
            assert detailed['selected_trials']==8 and detailed['protocols'][0]['by_size']
            page.locator('#record-details').evaluate('(element)=>element.open=false')
            page.locator('#research-results').screenshot(path=str(ROOT/'study/test-results/researcher-results.png'))
            page.get_by_label('Cohort',exact=True).select_option('all')
            assert page.get_by_label('Collection mode',exact=True).input_value()=='pilot'
            assert page.get_by_label('Target details under aperture').input_value()=='readable_pilot'
            page.get_by_role('button',name='Preview target sizes').click()
            page.get_by_label('TOD size preview').wait_for()
            page.screenshot(path=str(ROOT/'study/test-results/researcher-settings.png'),full_page=True)
            page.get_by_label('Animated noise (%)',exact=True).fill('0.9')
            page.get_by_role('button',name='Save settings for new sessions').click()
            page.get_by_text('Saved for new sessions',exact=False).wait_for()
            persisted=page.request.get(base+'/api/admin/settings',headers=headers).json()['config']
            assert persisted['display']['noise_pct']==.9
            with page.expect_download() as download:page.get_by_role('button',name='TOD CSV').click()
            assert 'tod.csv' in download.value.suggested_filename
            page.goto(base);page.get_by_role('button',name='New participant / session',exact=True).click()
            page.get_by_role('button',name='Different participant',exact=True).click()
            questionnaire();assert page.locator('input[name=age_group]:checked').count()==0
            fill_and_enroll();page.get_by_role('heading',name='Can you resolve all four bars?').wait_for()
            second_pid=page.request.get(base+'/api/session').json()['participant_id'];assert second_pid!=first_pid
            page.get_by_role('button',name='New participant / session',exact=True).click()
            page.get_by_role('button',name='Same observer · another session',exact=True).click()
            questionnaire();assert page.locator('input[name=previous_participation][value=yes]').is_checked()
            fill_and_enroll();page.get_by_role('heading',name='Can you resolve all four bars?').wait_for()
            final=page.request.get(base+'/api/admin/export/archive.json',headers=headers).json()
            subjects={r['participant_id']:r for r in final['sessions']}
            last_pid=page.request.get(base+'/api/session').json()['participant_id']
            assert subjects[second_pid]['observer_id']==subjects[last_pid]['observer_id']
            assert subjects[first_pid]['observer_id']!=subjects[second_pid]['observer_id']
            assert subjects[last_pid]['session_index']==2
            assert len(final['responses'])==8
            assert json.loads(subjects[first_pid]['config_json'])['display']['noise_pct']==.75
            assert not errors,errors
            print(json.dumps({'browser_errors':errors,'completed_trials':len(bodies),'MRTD_untimed_response_ms':bodies[0]['response_ms'],'TOD_early_answer_ms':tod[0]['response_ms'],'TOD_full_exposure_ms':tod[0]['exposure_ms'],'countdown_observed_seconds':remaining,'timeout_onset_ms':tod[2]['response_ms'],'settings_saved':True,'shared_computer_new_participant':True,'same_observer_linked_retake':True}))
            browser.close()
    finally:
        process.terminate();process.wait(timeout=10)
