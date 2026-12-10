"""Integration checks use isolated temporary databases; no pilot data is created."""
from collections import Counter
from copy import deepcopy
import csv
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from study import server
from study.analysis import csv_text, paired_rows, participant_rows, report, trial_rows
from study.protocol import config_id, load_config, schedule, stimulus, validate
from study.store import Store
from study.settings import editable, write_settings

ENV = dict(viewport_width=1280, viewport_height=900, screen_width=1440, screen_height=900,
           device_pixel_ratio=1, browser="Chrome", platform="Linux", reduced_motion=False, fullscreen=False)


class StudyTest(unittest.TestCase):
    def make_store(self):
        return Store(Path(self.tmp.name) / "study.sqlite3")

    def persist_config(self):
        """Historical fixtures can explicitly seed either storage backend."""
        if server.store.backend == "postgres":
            fields = set(editable(server.CONFIG_PATH))
            fixture = {key: value for key, value in server.config.items() if key in fields}
            with server.store.connect() as db:
                db.execute("UPDATE study_configuration SET settings_json=? WHERE singleton=1", (json.dumps(fixture),))

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_store, self.old_config, self.old_path = server.store, server.config, server.CONFIG_PATH
        server.store = self.make_store()
        server.CONFIG_PATH = Path(self.tmp.name) / "config.toml"
        server.CONFIG_PATH.write_text(self.old_path.read_text())
        settings = editable(server.CONFIG_PATH)
        settings["target_code_mode"] = "masked"
        write_settings(server.CONFIG_PATH, settings)
        server.config = load_config(server.CONFIG_PATH)
        if server.store.backend == "postgres":
            server.store.bootstrap_configuration(settings)
        self.client = TestClient(server.app)

    def tearDown(self):
        self.client.close()
        server.store, server.config, server.CONFIG_PATH = self.old_store, self.old_config, self.old_path
        self.tmp.cleanup()

    def enroll(self):
        q = {k: choices[0] for k, choices in server.QUESTION_OPTIONS.items()}
        q.update(viewing_distance_cm=60., screen_diagonal_in="unknown")
        result = self.client.post("/api/enroll", json=dict(consent=True, adult=True, questionnaire=q, environment=ENV))
        self.assertEqual(result.status_code, 200, result.text)
        return result.json()

    def practice(self, test):
        result = self.client.post("/api/practice-complete", json={"test": test})
        self.assertEqual(result.status_code, 200, result.text)

    def start(self):
        result = self.client.post("/api/start", json={})
        self.assertEqual(result.status_code, 200, result.text)
        return result.json()

    def payload(self, p, outcome="answered", **kwargs):
        # Browser-like v2 timing: early answers are measured at onset, exposure remains full length.
        exposure = p["settings"]["exposure_ms"] + 8 if p["test"] == "tod" else 400
        rt = exposure + p["settings"]["response_ms"] + 8 if outcome == "timeout" else 400
        answer = (p["orientation"] if p["test"] == "tod" else "resolved") if outcome == "answered" else None
        phase = "post_close" if p["test"] == "tod" and rt >= exposure else "exposure"
        return dict(trial_id=p["trial_id"], outcome=outcome, answer=answer, response_ms=rt, exposure_ms=exposure,
            onset_to_response_ms=rt, response_phase=phase, post_close_response_ms=rt-exposure if phase=="post_close" else None,
            max_frame_gap_ms=17, frame_count=150, noise_frames=24, flags=[],
            input_method="timer" if outcome == "timeout" else "keyboard",
            client_onset_utc="2026-12-10T00:00:00.000Z", environment=ENV) | kwargs

    def finish_all(self, timeout_at=None):
        state = self.enroll()
        for i in range(100):
            test = state["next_test"]
            if test not in state["practice"]:
                self.practice(test)
            p = self.start()
            result = self.client.post("/api/respond", json=self.payload(p, "timeout" if i == timeout_at else "answered"))
            self.assertEqual(result.status_code, 200, result.text)
            state = result.json()
        return state

    def test_default_schedule_replay_balance_and_geometry(self):
        c = server.config
        rows = schedule(c, 316)
        self.assertEqual(rows, schedule(c, 316))
        self.assertNotEqual(rows, schedule(c, 317))
        self.assertEqual(len(rows), 100)
        self.assertEqual(Counter((r["test"], r["delta_k"]) for r in rows), Counter({(t,d):10 for t in ("mrtd","tod") for d in (5.,4.,3.25,2.5,1.)}))
        self.assertEqual(len({r["trial_id"] for r in rows}), 100)
        for test in ("mrtd", "tod"):
            for delta in c["contrasts_k"]:
                counts = Counter(r["size"] for r in rows if r["test"] == test and r["delta_k"] == delta and not r["blank"])
                self.assertLessEqual(max(counts.values())-min(counts.values()), 1)
        payload = stimulus(c, rows[0])
        self.assertAlmostEqual(payload["opacity"], .02)
        self.assertEqual(payload["display"]["noise_pct"], .75)
        self.assertEqual(payload["settings"]["aperture_diameter_mm"], 76.2)
        bad = deepcopy(c)
        bad["tod"]["phase_height_fraction"] = 1
        bad["tod"]["display_size_scale"] = 3
        with self.assertRaises(AssertionError):
            validate(bad)
        for key,value in [("noise_pct",-1),("reference_temp_c",20)]:
            bad=deepcopy(c);bad["display"][key]=value
            with self.assertRaises(AssertionError): validate(bad)

    def test_enrollment_validation_cookie_and_no_identity(self):
        self.assertEqual(self.client.get("/api/session").status_code,401)
        state=self.enroll()
        self.assertEqual(state["total"],100)
        self.assertNotIn("fixed_seed",state["config"])
        self.assertNotIn("fixed_seed",self.client.get("/api/protocol").json()["config"])
        self.assertIsNone(state["active_id"])
        s=server.store.snapshot()["sessions"][0]
        self.assertNotIn("token_hash",s)
        self.assertNotIn("user_agent",s["environment_json"])
        self.assertEqual(self.enroll()["participant_id"],state["participant_id"])
        self.assertEqual(self.client.post("/api/start",json={}).status_code,409)
        self.assertEqual(self.client.post("/api/practice-complete",json={"test":"tod"}).status_code,409)
        self.assertEqual(self.client.post("/api/start",json={},headers={"Origin":"https://elsewhere.example"}).status_code,403)
        self.assertEqual(self.client.post("/api/start",content=b'x'*32769).status_code,413)

    def test_retry_recovery_frozen_config_and_filtering(self):
        enrolled=self.enroll();cid=config_id(server.config)
        self.practice("mrtd");p=self.start()
        self.assertEqual(self.client.post("/api/start",json={}).status_code,409)
        self.assertEqual(self.client.get("/api/session").json()["active_id"],p["trial_id"])
        server.config["display"]["noise_pct"]=2.
        self.assertEqual(self.client.get("/api/session").json()["config"]["display"]["noise_pct"],.75)
        bad=self.payload(p,answer="up")
        self.assertEqual(self.client.post("/api/respond",json=bad).status_code,422)
        body=self.payload(p)
        first=self.client.post("/api/respond",json=body)
        again=self.client.post("/api/respond",json=body)
        self.assertEqual(first.json(),again.json())
        self.assertEqual(self.client.post("/api/respond",json=body|{"answer":"unresolved"}).status_code,409)
        data=server.store.snapshot()
        self.assertEqual(len(data["responses"]),1)
        self.assertEqual(trial_rows(data)[0]["config_id"],cid)
        self.assertEqual(len(trial_rows(data,cohort="clean")),0)
        self.assertEqual(report(data)["incomplete"],1)
        self.assertEqual(first.json()["participant_id"],enrolled["participant_id"])

    def test_explicit_public_origin_allows_proxy_enrollment_and_blocks_other_sites(self):
        public="https://atlas-study.example"
        q={k: values[0] for k,values in server.QUESTION_OPTIONS.items()}
        q.update(viewing_distance_cm="unknown", screen_diagonal_in="unknown")
        body=dict(consent=True, adult=True, questionnaire=q, environment=ENV)
        # Reproduce the preview: browser Origin is public, upstream Host is internal.
        with patch.object(server,"PUBLIC_ORIGIN", ""):
            denied=self.client.post("/api/enroll",json=body,headers={"Origin":public})
            self.assertEqual(denied.status_code,403)
        with patch.object(server,"PUBLIC_ORIGIN",public):
            accepted=self.client.post("/api/enroll",json=body,headers={"Origin":public})
            self.assertEqual(accepted.status_code,200,accepted.text)
            self.assertEqual(self.client.get("/api/session").json()["participant_id"],accepted.json()["participant_id"])
            headers={"Origin":public}
            self.assertEqual(self.client.post("/api/practice-complete",json={"test":"mrtd"},headers=headers).status_code,200)
            self.assertEqual(self.client.post("/api/start",json={},headers=headers).status_code,200)
            for bad in ("https://evil.example", "https://atlas-study.example.evil.example", "http://atlas-study.example", "https://atlas-study.example:8443", "https://atlas-study.example:0", "null", "https://atlas-study.example@evil.example", "https://atlas-study.example/path"):
                r=self.client.post("/api/withdraw",json={},headers={"Origin":bad,"X-Forwarded-Host":"atlas-study.example","X-Forwarded-Proto":"https"})
                self.assertEqual(r.status_code,403,bad)
            self.assertEqual(self.client.post("/api/withdraw",json={},headers={"Origin":"https://ATLAS-STUDY.example:443"}).status_code,200)
        self.assertIsNone(server.origin_key("https://atlas-study.example:invalid"))

    def test_full_linked_session_timeout_and_statistics(self):
        state=self.finish_all(timeout_at=60)
        self.assertTrue(state["done"])
        self.assertEqual(state["completed"],100)
        data=server.store.snapshot()
        mrt,tod=trial_rows(data,"mrtd","clean"),trial_rows(data,"tod","clean")
        self.assertEqual((len(mrt),len(tod)),(50,50))
        self.assertEqual({r["participant_id"] for r in mrt},{r["participant_id"] for r in tod})
        self.assertTrue(all(r["correct"] is None for r in mrt if not r["blank"]))
        self.assertEqual(sum(r["blank"] for r in mrt),5)
        self.assertEqual(sum(r["correct"] for r in tod),49)
        self.assertEqual(sum(r["outcome"]=="timeout" for r in tod),1)
        self.assertEqual(len(paired_rows(data)),5)
        summary=report(data)
        self.assertEqual(summary["clean_complete"],1)
        self.assertEqual(summary["protocols"][0]["tod_sequence"]["adjacent_pairs"],49)
        parsed=list(csv.DictReader(StringIO(csv_text(tod))))
        self.assertEqual(len(parsed),50)
        self.assertIn("q_age_group",parsed[0])
        self.assertIn("server_elapsed_ms",parsed[0])
        self.assertIsNone(summary["protocols"][0]["summary_clean"][0]["participant_rate"]["sd"])

    def test_interruption_and_withdrawal_admin_security(self):
        self.enroll();self.practice("mrtd");p=self.start()
        result=self.client.post("/api/respond",json=dict(trial_id=p["trial_id"],outcome="interrupted",input_method="recovery",environment=ENV,flags=["reload"]))
        self.assertEqual(result.status_code,200,result.text)
        data=server.store.snapshot()
        self.assertEqual(trial_rows(data)[0]["quality_flags"],"interrupted;reload")
        self.assertEqual(report(data)["protocols"][0]["mrtd_sequence"]["adjacent_pairs"],0)
        self.assertEqual(self.client.get("/api/admin/summary").status_code,401)
        with patch.dict("os.environ",{"STUDY_ADMIN_TOKEN":"a"*32}):
            headers={"Authorization":"Bearer "+"a"*32}
            export=self.client.get("/api/admin/export/mrtd.csv",headers=headers)
            self.assertEqual(export.status_code,200)
            self.assertEqual(len(list(csv.DictReader(StringIO(export.text)))),1)
            self.assertEqual(self.client.get("/api/admin/export/mrtd.csv?cohort=clean",headers=headers).text.count('\n'),1)
        self.assertTrue(self.client.post("/api/withdraw",json={}).json()["withdrawn"])
        self.assertEqual(self.client.get("/api/session").status_code,401)
        data=server.store.snapshot()
        self.assertEqual(data["responses"],[])
        self.assertEqual(data["sessions"][0]["questionnaire_json"],"{}")
        self.assertEqual(report(data)["withdrawn"],1)
        self.assertEqual(report(data)["completed"],0)

    def test_deadline_and_timing_validation(self):
        self.enroll();self.practice("mrtd");p=self.start()
        self.assertEqual(self.client.post("/api/respond",json=self.payload(p,response_ms=10001)).status_code,422)
        self.assertEqual(self.client.post("/api/respond",json=self.payload(p,"timeout",response_ms=100)).status_code,422)
        self.assertEqual(self.client.post("/api/respond",json=self.payload(p,client_onset_utc="not-a-date")).status_code,422)
        self.assertEqual(self.client.post("/api/respond",json=self.payload(p,onset_to_response_ms=None)).status_code,422)
        self.assertEqual(self.client.post("/api/respond",json=self.payload(p,frame_count=0)).status_code,422)
        body=self.payload(p,max_frame_gap_ms=400)
        self.assertEqual(self.client.post("/api/respond",json=body).status_code,200)
        self.assertEqual(trial_rows(server.store.snapshot())[0]["quality_flags"],"frame_gap")

    def test_catch_trials_fixed_seed_and_shuffle(self):
        c=deepcopy(server.config)
        c["mrtd"]["orientations"]=["horizontal"]
        c["mrtd"]["blank_trials_per_contrast"]=2
        c["contrast_order"]="shuffled"
        rows=schedule(c,5)
        self.assertEqual(sum(r["blank"] for r in rows),10)
        self.assertEqual({r["orientation"] for r in rows if r["test"]=="mrtd" and not r["blank"]},{"horizontal"})
        self.assertGreater(len({r["delta_k"] for r in rows[:10]}),1)

    def test_multiple_participants_are_isolated_and_backup_is_consistent(self):
        from concurrent.futures import ThreadPoolExecutor
        def create_subject(_):
            with TestClient(server.app) as client:
                q={k: values[0] for k,values in server.QUESTION_OPTIONS.items()}
                q.update(viewing_distance_cm="unknown",screen_diagonal_in="unknown")
                r=client.post("/api/enroll",json=dict(consent=True,adult=True,questionnaire=q,environment=ENV))
                self.assertEqual(r.status_code,200,r.text)
                self.assertIn("HttpOnly",r.headers["set-cookie"])
                pid=r.json()["participant_id"]
                self.assertEqual(client.get("/api/session").json()["participant_id"],pid)
                return pid
        with ThreadPoolExecutor(max_workers=4) as pool:
            ids=list(pool.map(create_subject,range(8)))
        self.assertEqual(len(set(ids)),8)
        self.assertEqual(report(server.store.snapshot())["started"],8)
        backup=Path(self.tmp.name)/"backup.sqlite3"
        if server.store.backend == "sqlite":
            server.store.backup(backup)
            self.assertEqual(server.store.snapshot(),Store(backup).snapshot())
        else:
            with self.assertRaises(ValueError):
                server.store.backup(backup)

    def test_untimed_mrtd_allows_long_explicit_answers(self):
        self.enroll();self.practice("mrtd");p=self.start()
        body=self.payload(p,response_ms=15000,exposure_ms=15000,onset_to_response_ms=15000)
        result=self.client.post("/api/respond",json=body)
        self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(trial_rows(server.store.snapshot())[0]["response_ms"],15000)
        p=self.start()
        self.assertEqual(self.client.post("/api/respond",json=self.payload(p,"timeout")).status_code,422)

    def test_new_sessions_keep_records_and_group_only_declared_retakes(self):
        first=self.enroll()["participant_id"]
        self.practice("mrtd");p=self.start()
        self.assertEqual(self.client.post("/api/respond",json=self.payload(p)).status_code,200)
        result=self.client.post("/api/new-session",json={"same_observer":True})
        self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(self.client.get("/api/session").status_code,401)
        self.assertEqual(self.client.get("/api/protocol").json()["session_context"]["kind"],"repeat")
        second=self.enroll()["participant_id"]
        self.assertNotEqual(first,second)
        self.assertEqual(self.client.post("/api/new-session",json={"same_observer":False}).status_code,200)
        third=self.enroll()["participant_id"]
        data=server.store.snapshot();people={p["participant_id"]:p for p in participant_rows(data)}
        self.assertEqual(people[first]["observer_id"],people[second]["observer_id"])
        self.assertNotEqual(people[first]["observer_id"],people[third]["observer_id"])
        self.assertEqual(people[second]["session_index"],2)
        self.assertEqual(people[third]["session_index"],1)
        self.assertEqual(len(data["responses"]),1)
        self.assertEqual(report(data)["observer_groups"],2)
        self.assertEqual(report(data)["started"],3)
        self.assertEqual(report(data)["repeated_sessions"],1)

    def test_settings_validation_persistence_and_session_freezing(self):
        key="settings-researcher-token-123456"
        headers={"Authorization":"Bearer "+key}
        self.assertEqual(self.client.get("/api/admin/settings").status_code,401)
        original=self.enroll()["config"]
        with patch.dict("os.environ",{"STUDY_ADMIN_TOKEN":key}):
            before=self.client.get("/api/admin/settings",headers=headers).json()
            changed=deepcopy(before["config"])
            changed["protocol_version"]="pilot-custom-contrasts"
            changed["contrasts_k"]=[5.,3.,1.]
            changed["trials_per_contrast"]=12
            changed["tod"]["display_size_scale"]=.4
            result=self.client.post("/api/admin/settings",headers=headers,json={"expected_config_id":before["config_id"],"config":changed})
            self.assertEqual(result.status_code,200,result.text)
            self.assertEqual(server.store.configuration() if server.store.backend == "postgres" else editable(server.CONFIG_PATH),changed)
            self.assertIn("# EDIT THIS FILE",server.CONFIG_PATH.read_text())
            self.assertEqual(editable(server.CONFIG_PATH)["display"]["target_color"],"#edf4fa")
            self.assertEqual(self.client.get("/api/session").json()["config"],original)
            self.assertEqual(self.client.get("/api/protocol").json()["config"]["contrasts_k"],[5.,3.,1.])
            self.assertEqual(self.client.post("/api/admin/settings",headers=headers,json={"expected_config_id":before["config_id"],"config":changed}).status_code,409)
            invalid=deepcopy(changed);invalid["mode"]="research";invalid["target_code_mode"]="readable_pilot"
            rejected=self.client.post("/api/admin/settings",headers=headers,json={"expected_config_id":result.json()["config_id"],"config":invalid})
            self.assertEqual(rejected.status_code,422,rejected.text)
            self.assertEqual(server.store.configuration() if server.store.backend == "postgres" else editable(server.CONFIG_PATH),changed)
        self.assertEqual(len(server.store.snapshot()["settings_history"]),1)

    def test_debug_details_and_blank_false_positive_statistics(self):
        server.config["target_code_mode"]="readable_pilot"
        self.persist_config()
        self.finish_all()
        data=server.store.snapshot();rows=trial_rows(data,"mrtd")
        self.assertEqual(sum(r["false_positive"] is True for r in rows),5)
        self.assertTrue(all("debug_target_code" in r["quality_flags"] for r in rows))
        self.assertEqual(len(trial_rows(data,cohort="clean")),0)
        summaries=report(data)["protocols"][0]["summary_all"]
        mrt=[s for s in summaries if s["test"]=="mrtd"]
        self.assertTrue(all(s["catch_false_positive_rate"]==1 and s["catch_answered"]==1 for s in mrt))
        self.assertTrue(all(r["size_code"] and r["orientation_code"] and r["delta_code"] for r in rows))
        tod=trial_rows(data,"tod")[0]
        self.assertAlmostEqual(tod["displayed_triangle_height_css_px"],tod["triangle_height_mm"]*.5*384/76.2)

    def test_legacy_snapshot_keeps_its_tod_clock_and_retry_semantics(self):
        server.config.pop("timing_schema")
        server.config.pop("target_code_mode")
        server.config["test_order"]=["tod","mrtd"]
        self.persist_config()
        self.enroll();self.practice("tod");p=self.start()
        body=self.payload(p,response_ms=400,onset_to_response_ms=2408,response_phase="post_close",post_close_response_ms=400)
        result=self.client.post("/api/respond",json=body)
        self.assertEqual(result.status_code,200,result.text)
        row=trial_rows(server.store.snapshot())[0]
        self.assertEqual(row["response_clock"],"shutter_closure")
        self.assertEqual(row["onset_to_response_ms"],2408)
        # A historical payload omitted fields introduced by this release.
        with server.store.connect() as db:
            r=db.execute("SELECT participant_id,payload_json FROM responses").fetchone()
            payload=json.loads(r["payload_json"])
            for k in ("first_input_answer","first_input_onset_ms"):
                payload.pop(k,None)
            db.execute("UPDATE responses SET payload_json=? WHERE participant_id=?",(json.dumps(payload,sort_keys=True,separators=(",",":")),r["participant_id"]))
        self.assertEqual(self.client.post("/api/respond",json=body).status_code,200)

    def test_container_launcher_initializes_persistent_settings_without_overwriting(self):
        from study.__main__ import main
        config_path=Path(self.tmp.name)/"persistent"/"config.toml"
        database=config_path.with_name("study.sqlite3")
        env={"DATABASE_URL":"","STUDY_DATABASE":str(database),"STUDY_CONFIG":str(config_path),"STUDY_INITIALIZE_CONFIG":"1","STUDY_ADMIN_TOKEN":""}
        with patch.dict("os.environ",env), patch("uvicorn.run") as run:
            main()
            self.assertTrue(config_path.exists())
            self.assertGreaterEqual(len(config_path.with_name("admin-key.txt").read_text().strip()),24)
            original=config_path.read_text()
            config_path.write_text(original+"# retained local settings\n")
            main()
            self.assertTrue(config_path.read_text().endswith("# retained local settings\n"))
            self.assertEqual(run.call_count,2)

    def test_render_origin_is_automatic_and_custom_domain_takes_precedence(self):
        with patch.dict("os.environ", {"RENDER_EXTERNAL_URL":"https://assigned-host.onrender.com", "STUDY_PUBLIC_ORIGIN":""}):
            self.assertEqual(server.deployment_origin(),"https://assigned-host.onrender.com")
            with patch.dict("os.environ", {"STUDY_PUBLIC_ORIGIN":"https://study.example.org"}):
                self.assertEqual(server.deployment_origin(),"https://study.example.org")

    def test_researcher_tables_analysis_filters_and_exports(self):
        key='research-data-test-admin-key-32chars'
        headers={'Authorization':'Bearer '+key}
        self.assertEqual(self.client.get('/api/admin/results/mrtd').status_code,401)
        self.assertEqual(self.client.get('/api/admin/analysis').status_code,401)
        with patch.dict('os.environ',{'STUDY_ADMIN_TOKEN':key}):
            empty=self.client.get('/api/admin/analysis',headers=headers).json()
            self.assertEqual(empty['selected_trials'],0)
            state=self.finish_all(timeout_at=60)
            data=self.client.get('/api/admin/analysis',headers=headers).json()
            self.assertEqual((data['selected_sessions'],data['selected_mrtd_trials'],data['selected_tod_trials']),(1,50,50))
            self.assertEqual(len(data['protocols'][0]['paired_summary']),5)
            self.assertEqual(len(data['protocols'][0]['timing']),2)
            self.assertTrue(data['protocols'][0]['by_size'])
            self.assertEqual(sum(r['count'] for r in data['protocols'][0]['tod_confusion']),50)
            rows=self.client.get('/api/admin/results/tod?limit=7&offset=7',headers=headers).json()
            self.assertEqual((rows['total'],len(rows['rows'])),(50,7))
            self.assertIn('q_age_group',rows['columns'])
            self.assertNotIn('token_hash',rows['columns'])
            pairs=self.client.get('/api/admin/results/paired',headers=headers).json()['rows']
            self.assertEqual(len(pairs),5)
            self.assertTrue(all(p['latency_comparable_clocks'] for p in pairs))
            self.assertEqual(self.client.get('/api/admin/results/mrtd?participant_id=unknown',headers=headers).json()['total'],0)
            self.assertEqual(self.client.get('/api/admin/analysis?cohort=complete',headers=headers).json()['selected_sessions'],1)
            self.assertEqual(self.client.get('/api/admin/results/tod?limit=0',headers=headers).status_code,422)
            exported=self.client.get('/api/admin/export/paired.csv',headers=headers)
            self.assertEqual(len(list(csv.DictReader(StringIO(exported.text)))),5)
            self.assertEqual(self.client.get('/api/admin/export/tod.csv?participant_id=unknown',headers=headers).text.count('\n'),1)
            self.assertEqual(len(server.store.snapshot()['responses']),100)


if __name__ == "__main__":
    unittest.main()
