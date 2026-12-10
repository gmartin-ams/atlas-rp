"""SQLite is the source of truth; CSVs are reproducible exports, not concurrent writes."""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


class Store:
    def __init__(self, path):
        self.path = str(path)
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS sessions (
                  participant_id TEXT PRIMARY KEY, token_hash TEXT UNIQUE NOT NULL,
                  created_at TEXT NOT NULL, completed_at TEXT, withdrawn_at TEXT,
                  consent_version TEXT NOT NULL, config_id TEXT NOT NULL,
                  config_json TEXT NOT NULL, seed INTEGER NOT NULL, schedule_json TEXT NOT NULL,
                  questionnaire_json TEXT NOT NULL, environment_json TEXT NOT NULL,
                  practice_json TEXT NOT NULL DEFAULT '{}', active_id TEXT, active_started_at TEXT);
                CREATE TABLE IF NOT EXISTS responses (
                  participant_id TEXT NOT NULL REFERENCES sessions(participant_id),
                  trial_id TEXT NOT NULL, received_at TEXT NOT NULL, started_at TEXT NOT NULL,
                  payload_json TEXT NOT NULL, quality_json TEXT NOT NULL,
                  PRIMARY KEY(participant_id, trial_id));
                CREATE TABLE IF NOT EXISTS settings_history (
                  changed_at TEXT NOT NULL, previous_config_id TEXT NOT NULL,
                  config_id TEXT NOT NULL, config_json TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS session_starts (
                  token_hash TEXT PRIMARY KEY, observer_id TEXT NOT NULL,
                  previous_session_id TEXT, session_kind TEXT NOT NULL, created_at TEXT NOT NULL);
            """)
            # Add linkage to existing pilot databases without rewriting their trial records.
            existing = {r[1] for r in db.execute("PRAGMA table_info(sessions)")}
            for name, declaration in {"observer_id": "TEXT", "previous_session_id": "TEXT",
                                      "session_kind": "TEXT NOT NULL DEFAULT 'first'", "session_index": "INTEGER NOT NULL DEFAULT 1"}.items():
                if name not in existing:
                    db.execute(f"ALTER TABLE sessions ADD COLUMN {name} {declaration}")
            db.execute("UPDATE sessions SET observer_id=participant_id WHERE observer_id IS NULL")

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            # Serialize session transitions and guarantee retries cannot add duplicate responses.
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def snapshot(self):
        with self.connect() as db:
            sessions = [dict(r) for r in db.execute("SELECT * FROM sessions ORDER BY created_at")]
            responses = [dict(r) for r in db.execute("SELECT * FROM responses ORDER BY received_at")]
            history = [dict(r) for r in db.execute("SELECT * FROM settings_history ORDER BY changed_at")]
        # Never include authentication hashes in exports, even for the researcher.
        for row in sessions:
            row.pop("token_hash")
        return {"sessions": sessions, "responses": responses, "settings_history": history}

    def backup(self, destination):
        """Online SQLite backup includes committed WAL data, unlike copying the .sqlite file."""
        source = sqlite3.connect(self.path)
        target = sqlite3.connect(destination)
        try:
            source.backup(target)
        finally:
            source.close()
            target.close()
