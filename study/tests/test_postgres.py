"""Repeat the real API suite against an explicitly isolated local PostgreSQL.

Set STUDY_TEST_POSTGRES_URL to a localhost database named atlas_test. Never point
this suite at Neon: each test recreates only the atlas_study schema in atlas_test.
"""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
import os
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from study.tests import test_study as base
from study import server
from study.protocol import canonical
from study.store import Store
from study.analysis import participant_rows, trial_rows

TEST_URL = os.getenv("STUDY_TEST_POSTGRES_URL", "")


@unittest.skipUnless(TEST_URL, "Local PostgreSQL integration database not configured")
class PostgresStudyTest(base.StudyTest):
    def make_store(self):
        import psycopg
        target = urlsplit(TEST_URL)
        if target.hostname not in ("127.0.0.1", "localhost") or target.path != "/atlas_test":
            raise ValueError("Tests require the dedicated local atlas_test database")
        with psycopg.connect(TEST_URL, autocommit=True) as db:
            db.execute("DROP SCHEMA IF EXISTS atlas_study CASCADE")
        return Store(TEST_URL)

    def assert_view_parity(self):
        snapshot = server.store.snapshot()
        expected = {(r['participant_id'], r['trial_id']): r for r in trial_rows(snapshot)}
        with server.store.connect() as db:
            actual = [dict(r) for r in db.execute('SELECT * FROM trial_results')]
            participants = [dict(r) for r in db.execute('SELECT * FROM participant_results')]
        self.assertEqual(len(actual), len(expected))
        for row in actual:
            reference = expected[row['participant_id'], row['trial_id']]
            self.assertEqual(set(row), set(reference))
            self.assertNotIn('token_hash', row)
            for key, value in reference.items():
                with self.subTest(trial=row['trial_id'], column=key):
                    if value is None:
                        self.assertIsNone(row[key])
                    elif key.endswith('_json'):
                        self.assertEqual(json.loads(row[key]), json.loads(value))
                    elif type(value) in (int,float):
                        self.assertAlmostEqual(float(row[key]), value, places=6)
                    else:
                        self.assertEqual(row[key], value)
        reference = {p['participant_id']:p for p in participant_rows(snapshot)}
        for row in participants:
            for key,value in reference[row['participant_id']].items():
                self.assertEqual(row[key], value)

    def test_readable_views_match_every_csv_column_for_complete_debug_session(self):
        server.config['target_code_mode']='readable_pilot';self.persist_config()
        self.finish_all(timeout_at=60)
        self.assert_view_parity()
        key='readable-views-test-admin-key-32chars'
        with patch.dict('os.environ',{'STUDY_ADMIN_TOKEN':key}):
            headers={'Authorization':'Bearer '+key}
            all_rows=self.client.get('/api/admin/results/tod?limit=7&offset=7',headers=headers).json()
            self.assertEqual((all_rows['total'],len(all_rows['rows'])),(50,7))
            clean=self.client.get('/api/admin/results/tod?cohort=clean',headers=headers).json()
            self.assertEqual(clean['total'],0)
        self.assertEqual(len(server.store.snapshot()['responses']),100)

    def test_readable_views_preserve_legacy_clock_and_null_semantics(self):
        self.test_legacy_snapshot_keeps_its_tod_clock_and_retry_semantics()
        self.assert_view_parity()

    def test_settings_and_responses_survive_reconnection_and_competing_saves(self):
        self.enroll(); self.practice("mrtd"); target = self.start()
        payload = self.payload(target)
        # Concurrent identical retries commit exactly one response across connections.
        cookie = self.client.cookies.get("study_session")
        def answer(_):
            with base.TestClient(server.app) as client:
                client.cookies.set("study_session", cookie)
                return client.post("/api/respond", json=payload).status_code
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(list(pool.map(answer, range(4))), [200] * 4)
        self.assertEqual(len(server.store.snapshot()["responses"]), 1)
        key = "local-postgres-researcher-key-32chars"
        headers = {"Authorization": "Bearer " + key}
        original_file = server.CONFIG_PATH.read_text()
        with patch.dict("os.environ", {"STUDY_ADMIN_TOKEN": key}):
            original = self.client.get("/api/admin/settings", headers=headers).json()
            changed = deepcopy(original["config"])
            changed["display"]["noise_pct"] = .9
            request = {"expected_config_id": original["config_id"], "config": changed}
            def save(_):
                with base.TestClient(server.app) as client:
                    return client.post("/api/admin/settings", headers=headers, json=request).status_code
            with ThreadPoolExecutor(max_workers=2) as pool:
                self.assertEqual(sorted(pool.map(save, range(2))), [200, 409])
            # A new Store represents a restarted worker; source defaults cannot reset edits.
            server.store = Store(TEST_URL)
            server.store.bootstrap_configuration(original["config"])
            self.assertEqual(self.client.get("/api/admin/settings", headers=headers).json()["config"], changed)
            self.assertEqual(self.client.get("/api/protocol").json()["config"]["display"]["noise_pct"], .9)
            self.assertEqual(self.client.get("/api/session").json()["config"]["display"]["noise_pct"], .75)
        self.assertEqual(server.CONFIG_PATH.read_text(), original_file)
        self.assertEqual(len(server.store.snapshot()["settings_history"]), 1)
        self.assertEqual(len(server.store.snapshot()["responses"]), 1)
        self.assertEqual(self.client.post("/api/respond", json=payload).status_code, 200)

    def test_failed_transaction_rolls_back_configuration_and_history(self):
        before = server.store.snapshot()
        with self.assertRaises(RuntimeError):
            with server.store.connect() as db:
                db.execute("UPDATE study_configuration SET settings_json=? WHERE singleton=1", (canonical({}),))
                raise RuntimeError("Simulate worker failure")
        self.assertEqual(server.store.snapshot(), before)
