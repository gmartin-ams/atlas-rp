"""Fast researcher UI check with isolated synthetic complete/incomplete sessions.

Run: python study/tests/researcher_browser_check.py. Never connects to Neon.
Requires Playwright and Chromium. Exercises pagination, filters and downloads.
"""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.request import urlopen

from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from study.tests.test_study import StudyTest,ENV
from study import server
from study.protocol import load_config
from study.settings import editable,write_settings

fixture=StudyTest();fixture.setUp();process=None
try:
    config=editable(server.CONFIG_PATH);config['target_code_mode']='readable_pilot';config['protocol_version']='qa-complete-debug'
    write_settings(server.CONFIG_PATH,config);server.config=load_config(server.CONFIG_PATH)
    first=fixture.finish_all(timeout_at=60)['participant_id']
    first_config=server.store.snapshot()['sessions'][0]['config_id']
    fixture.client.post('/api/new-session',json={'same_observer':False})
    config['protocol_version']='qa-incomplete';write_settings(server.CONFIG_PATH,config);server.config=load_config(server.CONFIG_PATH)
    second=fixture.enroll()['participant_id'];fixture.practice('mrtd');target=fixture.start()
    assert fixture.client.post('/api/respond',json={'trial_id':target['trial_id'],'outcome':'interrupted','input_method':'recovery','environment':ENV,'flags':['reload']}).status_code==200
    with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    key='researcher-browser-test-token-32chars'
    env=os.environ|{'DATABASE_URL':'','STUDY_DATABASE':server.store.path,'STUDY_CONFIG':str(server.CONFIG_PATH),'STUDY_ADMIN_TOKEN':key,'STUDY_SECURE_COOKIE':'0','STUDY_PUBLIC_ORIGIN':''}
    process=subprocess.Popen([sys.executable,'-m','uvicorn','study.server:app','--host','127.0.0.1','--port',str(port),'--no-access-log'],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    base=f'http://127.0.0.1:{port}'
    for _ in range(100):
        try:
            if urlopen(base+'/health').status==200:break
        except OSError:time.sleep(.1)
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.getenv('CHROMIUM_EXECUTABLE','/usr/bin/chromium'),headless=True,args=['--no-sandbox'])
        page=browser.new_page(viewport={'width':1280,'height':900});errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(base+'/researcher')
        assert page.request.get(base+'/api/admin/results/tod').status==401
        page.get_by_label('Researcher access key').fill('incorrect-researcher-key-32chars')
        page.get_by_role('button',name='Load overview').click()
        page.get_by_text('Researcher authentication required',exact=True).wait_for()
        assert not page.locator('#dashboard').is_visible()
        page.get_by_label('Researcher access key').fill(key);page.get_by_role('button',name='Load overview').click()
        page.get_by_role('button',name='MRTD results',exact=True).click()
        page.get_by_text('MRTD · 1–50 of 51 rows',exact=False).wait_for()
        page.get_by_label('Rows per page',exact=True).select_option('25')
        page.get_by_text('MRTD · 1–25 of 51 rows',exact=False).wait_for()
        page.get_by_role('button',name='Next page',exact=True).click()
        page.get_by_text('MRTD · 26–50 of 51 rows',exact=False).wait_for()
        page.get_by_role('button',name='Previous page',exact=True).click()
        page.get_by_text('MRTD · 1–25 of 51 rows',exact=False).wait_for()
        page.get_by_label('Cohort',exact=True).select_option('complete')
        page.get_by_text('MRTD · 1–25 of 50 rows',exact=False).wait_for()
        page.get_by_label('Cohort',exact=True).select_option('clean')
        page.get_by_text('No matching saved records. Try All records or another session/configuration.',exact=True).wait_for()
        page.get_by_label('Cohort',exact=True).select_option('all')
        page.get_by_label('Participant session',exact=True).select_option(second)
        page.get_by_text('MRTD · 1–1 of 1 rows',exact=False).wait_for()
        assert page.get_by_role('button',name='Next page',exact=True).is_disabled()
        page.get_by_label('Show every column',exact=True).check()
        page.locator('#result-table').get_by_role('columnheader',name='q_age_group',exact=True).wait_for()
        page.locator('#result-table').get_by_role('button',name='Full record').click()
        assert page.locator('#record-fields').get_by_text('noise_pct',exact=True).is_visible()
        page.get_by_label('Participant session',exact=True).select_option(first)
        page.get_by_label('Configuration',exact=True).select_option(first_config)
        page.get_by_role('button',name='Paired MRTD / TOD',exact=True).click()
        page.get_by_text('PAIRED · 1–5 of 5 rows',exact=False).wait_for()
        with page.expect_download() as download:page.get_by_role('button',name='Download analysis JSON',exact=True).click()
        analysis=json.loads(Path(download.value.path()).read_text())
        assert analysis['selected_trials']==100 and analysis['selected_sessions']==1
        assert len(analysis['protocols'][0]['paired_summary'])==5
        with page.expect_download() as csv_download:page.get_by_role('button',name='Paired comparison CSV',exact=False).click()
        assert len(Path(csv_download.value.path()).read_text().splitlines())==6
        page.get_by_role('button',name='MRTD results',exact=True).click()
        page.get_by_label('Show every column',exact=True).uncheck()
        page.get_by_text('MRTD · 1–25 of 50 rows',exact=False).wait_for()
        page.locator('#record-details').evaluate('(element)=>element.open=false')
        page.locator('#research-results').screenshot(path=str(ROOT/'study/test-results/researcher-tables.png'))
        page.locator('#research-analysis').screenshot(path=str(ROOT/'study/test-results/researcher-analysis.png'))
        # Selecting Research is one action: readable target codes must switch to
        # masked before saving, while existing session snapshots remain intact.
        mode=page.get_by_label('Collection mode',exact=True)
        codes=page.get_by_label('Target details under aperture',exact=True)
        assert mode.input_value()=='pilot' and codes.input_value()=='readable_pilot'
        mode.select_option('research')
        assert codes.input_value()=='masked'
        assert codes.locator('option[value=readable_pilot]').evaluate('(option)=>option.disabled')
        assert json.loads(page.get_by_label('Complete study settings JSON').input_value())['target_code_mode']=='masked'
        page.get_by_role('button',name='Save settings for new sessions',exact=True).click()
        page.get_by_text('Saved for new sessions',exact=False).wait_for()
        headers={'Authorization':'Bearer '+key}
        saved=page.request.get(base+'/api/admin/settings',headers=headers).json()
        assert saved['config']['mode']=='research' and saved['config']['target_code_mode']=='masked'
        archive=page.request.get(base+'/api/admin/export/archive.json',headers=headers).json()
        assert all(json.loads(s['config_json'])['mode']=='pilot' for s in archive['sessions'])
        invalid=saved['config']|{'target_code_mode':'readable_pilot'}
        assert page.request.post(base+'/api/admin/settings',headers=headers,data={'expected_config_id':saved['config_id'],'config':invalid}).status==422
        page.reload();page.get_by_label('Researcher access key').fill(key);page.get_by_role('button',name='Load overview').click()
        page.get_by_label('Collection mode',exact=True).wait_for()
        assert page.get_by_label('Collection mode',exact=True).input_value()=='research'
        codes=page.get_by_label('Target details under aperture',exact=True)
        assert codes.input_value()=='masked' and codes.locator('option[value=readable_pilot]').evaluate('(option)=>option.disabled')
        page.get_by_label('Collection mode',exact=True).select_option('pilot')
        assert codes.input_value()=='masked' and not codes.locator('option[value=readable_pilot]').evaluate('(option)=>option.disabled')
        codes.select_option('readable_pilot')
        candidate=json.loads(page.get_by_label('Complete study settings JSON').input_value())
        candidate['mode']='research';candidate['target_code_mode']='readable_pilot'
        page.get_by_text('All parameters (advanced JSON editor)',exact=True).click()
        page.get_by_label('Complete study settings JSON').fill(json.dumps(candidate))
        page.get_by_role('button',name='Apply JSON to form',exact=True).click()
        assert page.get_by_label('Target details under aperture',exact=True).input_value()=='masked'
        assert json.loads(page.get_by_label('Complete study settings JSON').input_value())['target_code_mode']=='masked'
        assert not errors,errors
        print(json.dumps({'authentication_enforced':True,'pagination_verified':True,'cohort_and_session_filters_verified':True,'all_research_columns_available':True,'analysis_and_paired_csv_downloads_verified':True,'research_mode_automatically_masks_codes':True,'legacy_pilot_sessions_preserved':True,'browser_errors':errors}))
        browser.close()
finally:
    if process:process.terminate();process.wait(timeout=10)
    fixture.tearDown()
