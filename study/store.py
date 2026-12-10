"""Transactional storage: SQLite locally, PostgreSQL/Neon on shared hosting.

CSV files are reproducible exports. PostgreSQL uses a dedicated schema and a
transaction-level advisory lock to preserve SQLite's serialized session changes
across processes, including duplicate submission and researcher settings checks.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3


SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
  participant_id TEXT PRIMARY KEY, token_hash TEXT UNIQUE NOT NULL,
  created_at TEXT NOT NULL, completed_at TEXT, withdrawn_at TEXT,
  consent_version TEXT NOT NULL, config_id TEXT NOT NULL,
  config_json TEXT NOT NULL, seed BIGINT NOT NULL, schedule_json TEXT NOT NULL,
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
CREATE TABLE IF NOT EXISTS study_configuration (
  singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
  settings_json TEXT NOT NULL, changed_at TEXT NOT NULL);
"""


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


class Record(dict):
    """Match sqlite3.Row's named and numeric access for the shared queries."""
    def __getitem__(self, key):
        return tuple(self.values())[key] if isinstance(key, int) else super().__getitem__(key)


def record_factory(cursor):
    names = [column.name for column in cursor.description] if cursor.description else []
    return lambda values: Record(zip(names, values))


class PostgresConnection:
    def __init__(self, connection):
        self.connection = connection

    def execute(self, statement, parameters=()):
        # Only fixed internal SQL uses this adapter; all values stay bound parameters.
        return self.connection.execute(statement.replace("?", "%s"), parameters or None)

    def executescript(self, script):
        for statement in script.split(";"):
            if statement.strip():
                self.execute(statement)


class Store:
    def __init__(self, database):
        self.backend = "postgres" if str(database).startswith(("postgres://", "postgresql://")) else "sqlite"
        self._database = str(database)
        # Never expose a credential-bearing URL as a path or in the object's repr.
        self.path = self._database if self.backend == "sqlite" else None
        if self.backend == "sqlite":
            Path(database).parent.mkdir(parents=True, exist_ok=True)
            with sqlite3.connect(self.path) as db:
                db.execute("PRAGMA journal_mode=WAL")
        with self.connect() as db:
            if self.backend == "postgres":
                db.execute("CREATE SCHEMA IF NOT EXISTS atlas_study")
            db.executescript(SCHEMA)
            # Add linkage to existing databases without rewriting their trial records.
            existing = ({r[1] for r in db.execute("PRAGMA table_info(sessions)")}
                        if self.backend == "sqlite" else set())
            for name, declaration in {"observer_id": "TEXT", "previous_session_id": "TEXT",
                                      "session_kind": "TEXT NOT NULL DEFAULT 'first'", "session_index": "INTEGER NOT NULL DEFAULT 1"}.items():
                if name not in existing:
                    optional = "IF NOT EXISTS " if self.backend == "postgres" else ""
                    db.execute(f"ALTER TABLE sessions ADD COLUMN {optional}{name} {declaration}")
            db.execute("UPDATE sessions SET observer_id=participant_id WHERE observer_id IS NULL")
            if self.backend == "postgres":
                from .research_views import view_statements
                for statement in view_statements():
                    db.execute(statement)

    @contextmanager
    def connect(self):
        if self.backend == "postgres":
            import psycopg
            # Neon poolers use transaction pooling; avoid session state and prepared
            # statements. Short-lived connections also permit idle compute suspension.
            try:
                db = psycopg.connect(self._database, connect_timeout=15,
                    application_name="atlas-rp", prepare_threshold=None, row_factory=record_factory)
            except psycopg.Error:
                raise RuntimeError("PostgreSQL connection failed; check DATABASE_URL and database availability") from None
            try:
                with db.transaction():
                    db.execute("SELECT pg_advisory_xact_lock(704831029587)")
                    db.execute("SET LOCAL search_path TO atlas_study")
                    yield PostgresConnection(db)
            finally:
                db.close()
        else:
            db = sqlite3.connect(self.path, timeout=15)
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            try:
                db.execute("BEGIN IMMEDIATE")
                yield db
                db.commit()
            except Exception:
                db.rollback()
                raise
            finally:
                db.close()

    def bootstrap_configuration(self, defaults):
        """Seed once; future source deploys must not overwrite researcher settings."""
        with self.connect() as db:
            db.execute("INSERT INTO study_configuration VALUES(1,?,?) ON CONFLICT(singleton) DO NOTHING",
                       (json.dumps(defaults, allow_nan=False), utc()))

    def configuration(self, db=None):
        if db is None:
            with self.connect() as connection:
                return self.configuration(connection)
        row = db.execute("SELECT settings_json FROM study_configuration WHERE singleton=1").fetchone()
        if row is None:
            raise RuntimeError("Study configuration has not been initialized")
        return json.loads(row[0])

    def snapshot(self):
        with self.connect() as db:
            sessions = [dict(r) for r in db.execute("SELECT * FROM sessions ORDER BY created_at")]
            responses = [dict(r) for r in db.execute("SELECT * FROM responses ORDER BY received_at")]
            history = [dict(r) for r in db.execute("SELECT * FROM settings_history ORDER BY changed_at")]
            active = db.execute("SELECT settings_json,changed_at FROM study_configuration WHERE singleton=1").fetchone()
        for row in sessions:
            row.pop("token_hash")
        return {"sessions": sessions, "responses": responses, "settings_history": history,
                "active_configuration": dict(active) if active else None}

    def backup(self, destination):
        """SQLite online backup; PostgreSQL uses authenticated archive.json or pg_dump."""
        if self.backend != "sqlite":
            raise ValueError("For PostgreSQL, download the researcher archive.json or use pg_dump")
        source = sqlite3.connect(self.path)
        target = sqlite3.connect(destination)
        try:
            source.backup(target)
        finally:
            source.close()
            target.close()
