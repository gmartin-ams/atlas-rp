"""Check the built Docker app and volume persistence without touching participant data.
Usage: python scripts/check_container.py [image-tag]
Requires Docker and httpx. Creates and removes only its own temporary container/volume.
"""
import json
import subprocess
import sys
import time
import uuid

import httpx

image=sys.argv[1] if len(sys.argv)>1 else 'atlas-rp:deployment-check'
name='atlas-rp-check-'+uuid.uuid4().hex[:10]
volume=name+'-data'

def docker(*args):
    return subprocess.check_output(['docker',*args],text=True).strip()

def ready(base):
    for _ in range(200):
        try:
            if httpx.get(base+'/health',timeout=1).status_code==200:return
        except httpx.HTTPError:pass
        time.sleep(.1)
    raise RuntimeError('Container did not become ready')

try:
    docker('volume','create',volume)
    docker('run','-d','--name',name,'-p','127.0.0.1::3000','-e','STUDY_SECURE_COOKIE=0',
           '-e','RENDER_EXTERNAL_URL=https://render-smoke.example','-v',volume+':/data',image)
    address=docker('port',name,'3000/tcp').splitlines()[0]
    base='http://'+address
    ready(base)
    # The launcher generates this secret inside the disposable volume; never print it.
    key=docker('exec',name,'cat','/data/admin-key.txt')
    with httpx.Client(base_url=base,headers={'Origin':'https://render-smoke.example'},timeout=10) as client:
        public=client.get('/api/protocol').json()
        q={k:choices[0] for k,choices in public['question_options'].items()}
        q.update(viewing_distance_cm='unknown',screen_diagonal_in='unknown')
        environment=dict(viewport_width=1440,viewport_height=900,screen_width=1440,screen_height=900,
                         device_pixel_ratio=1,browser='Chrome',platform='Linux',reduced_motion=False,fullscreen=False)
        enrolled=client.post('/api/enroll',json=dict(consent=True,adult=True,questionnaire=q,environment=environment))
        enrolled.raise_for_status()
        pid=enrolled.json()['participant_id']
        client.post('/api/practice-complete',json={'test':'mrtd'}).raise_for_status()
        p=client.post('/api/start',json={}).json()
        payload=dict(trial_id=p['trial_id'],outcome='answered',answer='resolved',response_ms=500,
                     onset_to_response_ms=500,exposure_ms=500,response_phase='exposure',max_frame_gap_ms=17,
                     frame_count=30,noise_frames=6,input_method='keyboard',client_onset_utc='2026-12-10T00:00:00Z',environment=environment)
        client.post('/api/respond',json=payload).raise_for_status()
        headers={'Authorization':'Bearer '+key}
        saved=client.get('/api/admin/settings',headers=headers).json()
        saved['config']['title']='Disposable persistence verification'
        update=client.post('/api/admin/settings',headers=headers,json={'expected_config_id':saved['config_id'],'config':saved['config']})
        update.raise_for_status()
        assert client.get('/api/admin/summary').status_code==401
        docker('restart',name)
        # Docker may choose a new ephemeral host port when restarting a container.
        base='http://'+docker('port',name,'3000/tcp').splitlines()[0]
        client.base_url=base
        ready(base)
        assert docker('exec',name,'cat','/data/admin-key.txt')==key
        resumed=client.get('/api/session');resumed.raise_for_status()
        assert resumed.json()['participant_id']==pid and resumed.json()['completed']==1
        latest=client.get('/api/admin/settings',headers=headers).json()
        assert latest['config']['title']=='Disposable persistence verification'
        assert resumed.json()['config']['title']!=latest['config']['title']
        assert client.get('/api/admin/summary',headers=headers).json()['started']==1
        assert client.get('/data/study.sqlite3').status_code==404
        print(json.dumps({'container_health':True,'assigned_Render_origin_accepted':True,
              'response_survives_restart':True,'settings_survive_restart':True,
              'original_session_settings_frozen':True,'researcher_key_survives_restart':True,
              'unauthenticated_exports_blocked':True,'database_not_public':True}))
finally:
    subprocess.run(['docker','rm','-f',name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    subprocess.run(['docker','volume','rm',volume],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
