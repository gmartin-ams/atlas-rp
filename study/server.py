"""Run from the repository root: python -m uvicorn study.server:app --port 3000 --no-access-log."""
from datetime import datetime
import hmac
import json
import math
import os
from pathlib import Path
import secrets
import threading
from typing import Literal
from urllib.parse import urlsplit
import uuid

from fastapi import Cookie, Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from .protocol import ROOT, canonical, config_id, load_config, prepare_config, schedule, stimulus, target_codes
from .settings import editable, validate_settings, write_settings
from .store import Store, token_hash, utc

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
CONFIG_PATH = Path(os.getenv("STUDY_CONFIG", str(ROOT / "config.toml")))
config = load_config(CONFIG_PATH)
settings_lock = threading.RLock()
store = Store(os.getenv("DATABASE_URL") or os.getenv("STUDY_DATABASE", str(ROOT / "data" / "study.sqlite3")))
if store.backend == "postgres":
    store.bootstrap_configuration(editable(CONFIG_PATH))
SECURE = os.getenv("STUDY_SECURE_COOKIE", "0") == "1"


def current_config():
    # Read shared settings for each new session; existing sessions retain their snapshot.
    return prepare_config(store.configuration()) if store.backend == "postgres" else config


def origin_key(value):
    """Compare exact HTTP origins, including scheme and effective port."""
    try:
        parsed = urlsplit(value)
        if (parsed.scheme not in ("http", "https") or not parsed.hostname or
                parsed.username is not None or parsed.password is not None or
                parsed.path not in ("", "/") or parsed.query or parsed.fragment):
            return None
        port = parsed.port if parsed.port is not None else (443 if parsed.scheme == "https" else 80)
        return parsed.scheme, parsed.hostname.lower(), port
    except ValueError:
        return None


# A reverse proxy may replace Host with its internal upstream address. Explicitly
# configure the public origin instead of trusting caller-supplied forwarding headers.
def deployment_origin():
    """Render provides its assigned HTTPS URL; a custom domain can override it."""
    return os.getenv("STUDY_PUBLIC_ORIGIN") or os.getenv("RENDER_EXTERNAL_URL", "")


PUBLIC_ORIGIN = deployment_origin()
if PUBLIC_ORIGIN and origin_key(PUBLIC_ORIGIN) is None:
    raise ValueError("STUDY_PUBLIC_ORIGIN must be one complete http(s) origin without a path")


@app.middleware("http")
async def protect(request: Request, call_next):
    if request.method == "POST":
        origin = request.headers.get("origin")
        if origin:
            actual = origin_key(origin)
            direct = origin_key(f"{request.url.scheme}://{request.headers.get('host', '')}")
            public = origin_key(PUBLIC_ORIGIN) if PUBLIC_ORIGIN else None
            if actual is None or actual not in {direct, public}:
                return JSONResponse({"detail": "Origin not allowed"}, status_code=403)
        # Bound the streamed body even when no Content-Length is supplied.
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > 32768:
                return JSONResponse({"detail": "Request too large"}, status_code=413)
        request._body = bytes(body)
    response = await call_next(request)
    response.headers.update({"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY",
        "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"})
    return response


def session(study_session: str | None = Cookie(default=None)):
    if not study_session:
        raise HTTPException(401, "No study session")
    with store.connect() as db:
        row = db.execute("SELECT * FROM sessions WHERE token_hash=?", (token_hash(study_session),)).fetchone()
    if not row or row["withdrawn_at"]:
        raise HTTPException(401, "Session unavailable")
    return dict(row)


def admin(authorization: str = Header(default="")):
    key = os.getenv("STUDY_ADMIN_TOKEN", "")
    if len(key) < 24 or not hmac.compare_digest(authorization, "Bearer " + key):
        raise HTTPException(401, "Researcher authentication required")


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Environment(StrictModel):
    viewport_width: int = Field(ge=0, le=20000)
    viewport_height: int = Field(ge=0, le=20000)
    screen_width: int = Field(ge=0, le=20000)
    screen_height: int = Field(ge=0, le=20000)
    device_pixel_ratio: float = Field(ge=.1, le=20)
    browser: Literal["Chrome", "Firefox", "Safari", "Edge", "other"]
    platform: Literal["Windows", "macOS", "Linux", "other"]
    reduced_motion: bool
    fullscreen: bool


class Enrollment(StrictModel):
    consent: Literal[True]
    adult: Literal[True]
    questionnaire: dict[str, str | float]
    environment: Environment


QUESTION_OPTIONS = {
    "age_group": ["18–24", "25–34", "35–44", "45–54", "55–64", "65+", "prefer not to say"],
    "corrective_lenses": ["none", "glasses", "contacts", "other", "prefer not to say"],
    "wearing_correction": ["yes", "no", "not applicable", "prefer not to say"],
    "colour_vision": ["none known", "red-green", "blue-yellow", "other or unsure", "prefer not to say"],
    "coloured_lenses": ["no", "yes", "prefer not to say"],
    "thermal_experience": ["none", "some use", "regular use", "testing or research", "prefer not to say"],
    "decompression_experience": ["none", "some", "regular", "unsure", "prefer not to say"],
    "tod_mrtd_experience": ["none", "MRTD", "TOD", "both", "prefer not to say"],
    "other_vision": ["none known", "yes", "unsure", "prefer not to say"],
    "fatigue": ["low", "moderate", "high", "prefer not to say"],
    "ambient_light": ["dim", "normal indoor", "bright", "prefer not to say"],
    "display_type": ["laptop", "desktop monitor", "other"],
    "display_adjustments": ["off", "on", "unsure"],
    "previous_participation": ["no", "yes", "unsure"],
    "brightness": ["low", "medium", "high", "unsure"],
}


def validate_questionnaire(q):
    if set(q) != set(QUESTION_OPTIONS) | {"viewing_distance_cm", "screen_diagonal_in"}:
        raise HTTPException(422, "Please complete the questionnaire")
    for key, choices in QUESTION_OPTIONS.items():
        if q[key] not in choices:
            raise HTTPException(422, f"Invalid questionnaire field: {key}")
    for key, low, high in [("viewing_distance_cm", 20, 200), ("screen_diagonal_in", 8, 100)]:
        if q[key] != "unknown" and (type(q[key]) not in (int, float) or not math.isfinite(q[key]) or not low <= q[key] <= high):
            raise HTTPException(422, f"Invalid {key}")


def state_of(s, db):
    completed = {r[0] for r in db.execute("SELECT trial_id FROM responses WHERE participant_id=?", (s["participant_id"],))}
    rows = json.loads(s["schedule_json"])
    next_row = next((r for r in rows if r["trial_id"] not in completed), None)
    c = json.loads(s["config_json"])
    return dict(participant_id=s["participant_id"], completed=len(completed), total=len(rows),
                done=next_row is None, next_test=next_row["test"] if next_row else None,
                next_trial=next_row["test_trial"] if next_row else None,
                per_test_total=c["trials_per_contrast"] * len(c["contrasts_k"]),
                active_id=s["active_id"], practice=json.loads(s["practice_json"]), config=participant_config(c))


def participant_config(c):
    # Fixed seeds and the future schedule belong only in authenticated research exports.
    # A participant must not be able to reconstruct upcoming targets from public settings.
    return {key: value for key, value in c.items() if key != "fixed_seed"}


@app.get("/api/protocol")
def protocol(study_start: str | None = Cookie(default=None)):
    context = None
    if study_start:
        with store.connect() as db:
            row = db.execute("SELECT session_kind FROM session_starts WHERE token_hash=?", (token_hash(study_start),)).fetchone()
        if row:
            context = {"kind": row[0]}
    return {"config": participant_config(current_config()), "question_options": QUESTION_OPTIONS, "session_context": context}


@app.post("/api/enroll")
def enroll(body: Enrollment, response: Response, study_session: str | None = Cookie(default=None), study_start: str | None = Cookie(default=None)):
    # A settings save atomically swaps the object. Freeze one reference for this enrollment.
    c = current_config()
    validate_questionnaire(body.questionnaire)
    e = body.environment
    if e.viewport_width < c["minimum_viewport_width"] or e.viewport_height < c["minimum_viewport_height"]:
        raise HTTPException(422, "Please use a larger browser window on a laptop or desktop")
    if e.reduced_motion:
        raise HTTPException(422, "This protocol requires animated noise. Ask the researcher about participation with reduced motion enabled.")
    with store.connect() as db:
        # A lost enrollment response can be recovered with the cookie on retry.
        if study_session:
            old = db.execute("SELECT * FROM sessions WHERE token_hash=? AND withdrawn_at IS NULL", (token_hash(study_session),)).fetchone()
            if old:
                return state_of(old, db)
        pid, token = str(uuid.uuid4()), secrets.token_urlsafe(32)
        pending = db.execute("SELECT * FROM session_starts WHERE token_hash=?", (token_hash(study_start),)).fetchone() if study_start else None
        observer = pending["observer_id"] if pending else pid
        previous = pending["previous_session_id"] if pending else None
        kind = pending["session_kind"] if pending else "first"
        index = db.execute("SELECT COUNT(*)+1 FROM sessions WHERE observer_id=?", (observer,)).fetchone()[0]
        seed = c["fixed_seed"] if c["seed_mode"] == "fixed" else secrets.randbits(52)
        db.execute("INSERT INTO sessions(participant_id,token_hash,created_at,consent_version,config_id,config_json,seed,schedule_json,questionnaire_json,environment_json,observer_id,previous_session_id,session_kind,session_index) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (pid, token_hash(token), utc(), c["consent_version"], config_id(c), canonical(c), seed,
                    canonical(schedule(c, seed)), canonical(body.questionnaire), body.environment.model_dump_json(), observer, previous, kind, index))
        if pending:
            db.execute("DELETE FROM session_starts WHERE token_hash=?", (token_hash(study_start),))
        s = db.execute("SELECT * FROM sessions WHERE participant_id=?", (pid,)).fetchone()
        result = state_of(s, db)
    response.set_cookie("study_session", token, httponly=True, secure=SECURE, samesite="strict", max_age=60*60*24*30)
    response.delete_cookie("study_start")
    return result


@app.get("/api/session")
def get_session(s=Depends(session)):
    with store.connect() as db:
        return state_of(s, db)


class Practice(StrictModel):
    test: Literal["mrtd", "tod"]


@app.post("/api/practice-complete")
def practice_complete(body: Practice, s=Depends(session)):
    with store.connect() as db:
        current = db.execute("SELECT * FROM sessions WHERE participant_id=?", (s["participant_id"],)).fetchone()
        state = state_of(current, db)
        if state["next_test"] != body.test or current["active_id"]:
            raise HTTPException(409, "Practice is unavailable at this stage")
        p = json.loads(current["practice_json"])
        p[body.test] = {"completed_at": utc(), "trials": state["config"]["practice_trials"]}
        db.execute("UPDATE sessions SET practice_json=? WHERE participant_id=?", (canonical(p), s["participant_id"]))
    return {"ok": True}


@app.post("/api/start")
def start(s=Depends(session)):
    with store.connect() as db:
        s = db.execute("SELECT * FROM sessions WHERE participant_id=?", (s["participant_id"],)).fetchone()
        state = state_of(s, db)
        if state["done"]:
            raise HTTPException(409, "Study completed")
        if s["active_id"]:
            raise HTTPException(409, "An exposure was interrupted; record it before continuing")
        if state["next_test"] not in state["practice"]:
            raise HTTPException(409, "Complete practice first")
        row = next(r for r in json.loads(s["schedule_json"]) if r["trial_id"] == f"{state['next_test']}-{state['next_trial']:03d}")
        db.execute("UPDATE sessions SET active_id=?, active_started_at=? WHERE participant_id=?", (row["trial_id"], utc(), s["participant_id"]))
    payload = stimulus(state["config"], row)
    payload["target_codes"] = target_codes(s["seed"], row)
    return payload


class TrialResponse(StrictModel):
    trial_id: str = Field(pattern=r"^(mrtd|tod)-\d{3}$")
    outcome: Literal["answered", "timeout", "interrupted"]
    answer: Literal["resolved", "unresolved", "up", "right", "down", "left", "pass"] | None = None
    response_ms: float | None = Field(default=None, ge=0)
    exposure_ms: float | None = Field(default=None, ge=0)
    onset_to_response_ms: float | None = Field(default=None, ge=0)
    response_phase: Literal["exposure", "post_close"] | None = None
    post_close_response_ms: float | None = Field(default=None, ge=0)
    first_input_answer: Literal["resolved", "unresolved", "up", "right", "down", "left", "pass"] | None = None
    first_input_onset_ms: float | None = Field(default=None, ge=0)
    max_frame_gap_ms: float | None = Field(default=None, ge=0, le=3600000)
    frame_count: int = Field(default=0, ge=0, le=1000000)
    noise_frames: int = Field(default=0, ge=0, le=1000000)
    flags: list[Literal["hidden", "blur", "resize", "fullscreen_exit", "reload", "frame_gap", "small_viewport", "reduced_motion", "user_stop"]] = Field(default_factory=list, max_length=20)
    input_method: Literal["keyboard", "pointer", "timer", "recovery"]
    client_onset_utc: str | None = Field(default=None, max_length=40)
    environment: Environment


def quality(c, row, b):
    flags = set(b.flags)
    if c.get("target_code_mode") == "readable_pilot":
        flags.add("debug_target_code")
    if b.outcome == "interrupted":
        flags.add("interrupted")
    else:
        required = (b.response_ms, b.exposure_ms, b.onset_to_response_ms, b.max_frame_gap_ms, b.client_onset_utc)
        if any(x is None for x in required) or b.frame_count < 1 or b.noise_frames < 1:
            raise HTTPException(422, "Missing timing telemetry")
        try:
            if datetime.fromisoformat(b.client_onset_utc.replace("Z", "+00:00")).tzinfo is None:
                raise ValueError()
        except ValueError:
            raise HTTPException(422, "Invalid onset timestamp")
        t = c[row["test"]]
        v2 = c.get("timing_schema", 1) >= 2
        # v2 TOD latency starts at onset, while its deadline is exposure + post-close allowance.
        deadline = t["response_ms"] + (t["exposure_ms"] if v2 and row["test"] == "tod" else 0)
        if not deadline and b.outcome == "timeout":
            raise HTTPException(422, "Untimed MRTD trials cannot time out")
        if deadline and b.outcome == "answered" and b.response_ms > deadline + (c["timing_tolerance_ms"] if v2 else 0):
            raise HTTPException(422, "Response exceeded deadline")
        if b.outcome == "timeout" and b.response_ms < deadline:
            raise HTTPException(422, "Timeout before deadline")
        if deadline and b.response_ms > deadline + c["timing_tolerance_ms"]:
            flags.add("deadline_delay")
        if row["test"] == "tod" and abs(b.exposure_ms - t["exposure_ms"]) > c["timing_tolerance_ms"]:
            flags.add("exposure_timing")
        expected_elapsed = b.exposure_ms + b.response_ms if row["test"] == "tod" and not v2 else b.response_ms
        if abs(b.onset_to_response_ms - expected_elapsed) > c["timing_tolerance_ms"]:
            raise HTTPException(422, "Inconsistent response timing")
        if row["test"] == "mrtd" and abs(b.exposure_ms - b.response_ms) > c["timing_tolerance_ms"]:
            raise HTTPException(422, "Inconsistent MRTD exposure timing")
        if v2:
            expected_phase = "exposure" if row["test"] == "mrtd" or b.response_ms < b.exposure_ms else "post_close"
            if b.response_phase != expected_phase:
                raise HTTPException(422, "Response phase does not match the onset and closure times")
            if expected_phase == "post_close":
                if b.post_close_response_ms is None or abs(b.post_close_response_ms - (b.response_ms - b.exposure_ms)) > c["timing_tolerance_ms"]:
                    raise HTTPException(422, "Missing or inconsistent post-closure latency")
                if b.outcome == "answered" and b.post_close_response_ms > t["response_ms"]:
                    raise HTTPException(422, "Response exceeded post-closure deadline")
                if b.outcome == "timeout" and b.post_close_response_ms < t["response_ms"]:
                    raise HTTPException(422, "Timeout before post-closure deadline")
            elif b.post_close_response_ms is not None:
                raise HTTPException(422, "An answer during exposure has no post-closure latency")
        if b.max_frame_gap_ms > c["maximum_frame_gap_ms"]:
            flags.add("frame_gap")
    e = b.environment
    if e.viewport_width < c["minimum_viewport_width"] or e.viewport_height < c["minimum_viewport_height"]:
        flags.add("small_viewport")
    if e.reduced_motion:
        flags.add("reduced_motion")
    return sorted(flags)


@app.post("/api/respond")
def respond(body: TrialResponse, s=Depends(session)):
    with store.connect() as db:
        s = db.execute("SELECT * FROM sessions WHERE participant_id=?", (s["participant_id"],)).fetchone()
        old = db.execute("SELECT payload_json FROM responses WHERE participant_id=? AND trial_id=?", (s["participant_id"], body.trial_id)).fetchone()
        payload = canonical(body.model_dump())
        if old:
            # Normalize missing optional v2 fields when retrying an already saved v1 response.
            if canonical(TrialResponse.model_validate_json(old[0]).model_dump()) != payload:
                raise HTTPException(409, "A different response is already recorded")
            return state_of(s, db)
        if s["active_id"] != body.trial_id:
            raise HTTPException(409, "This trial is not active")
        row = next(r for r in json.loads(s["schedule_json"]) if r["trial_id"] == body.trial_id)
        allowed = ("resolved", "unresolved") if row["test"] == "mrtd" else ("up", "right", "down", "left", "pass")
        if (body.outcome == "answered" and body.answer not in allowed) or (body.outcome != "answered" and body.answer is not None):
            raise HTTPException(422, "Answer does not match outcome")
        flags = quality(json.loads(s["config_json"]), row, body)
        db.execute("INSERT INTO responses VALUES(?,?,?,?,?,?)", (s["participant_id"], body.trial_id, utc(), s["active_started_at"], payload, canonical(flags)))
        db.execute("UPDATE sessions SET active_id=NULL,active_started_at=NULL WHERE participant_id=?", (s["participant_id"],))
        fresh = db.execute("SELECT * FROM sessions WHERE participant_id=?", (s["participant_id"],)).fetchone()
        state = state_of(fresh, db)
        if state["done"]:
            db.execute("UPDATE sessions SET completed_at=COALESCE(completed_at,?) WHERE participant_id=?", (utc(), s["participant_id"]))
    return state


@app.post("/api/withdraw")
def withdraw(response: Response, s=Depends(session)):
    with store.connect() as db:
        db.execute("DELETE FROM responses WHERE participant_id=?", (s["participant_id"],))
        # Keep a minimal tombstone solely to count withdrawals; no response or health data remains.
        db.execute("UPDATE sessions SET questionnaire_json='{}',environment_json='{}',schedule_json='[]',practice_json='{}',active_id=NULL,withdrawn_at=?,completed_at=NULL WHERE participant_id=?", (utc(), s["participant_id"]))
    response.delete_cookie("study_session")
    return {"withdrawn": True}


class SessionStart(StrictModel):
    same_observer: bool


@app.post("/api/new-session")
def new_session(body: SessionStart, response: Response, s=Depends(session)):
    """Explicit retakes or a different person sharing the device start a fresh questionnaire."""
    token = secrets.token_urlsafe(32)
    with store.connect() as db:
        current = db.execute("SELECT * FROM sessions WHERE participant_id=?", (s["participant_id"],)).fetchone()
        if current["active_id"]:
            raise HTTPException(409, "Stop the active exposure before starting another session")
        observer = current["observer_id"] if body.same_observer else str(uuid.uuid4())
        kind = "repeat" if body.same_observer else "different_participant"
        # Do not expose observer linkage in a browser-readable cookie or overwrite earlier data.
        db.execute("INSERT INTO session_starts VALUES(?,?,?,?,?)", (token_hash(token), observer,
                   s["participant_id"] if body.same_observer else None, kind, utc()))
    response.delete_cookie("study_session")
    response.set_cookie("study_start", token, httponly=True, secure=SECURE, samesite="strict", max_age=60*60*24*30)
    return {"ok": True, "session_kind": kind}


class SettingsUpdate(StrictModel):
    expected_config_id: str
    config: dict


@app.get("/api/admin/settings", dependencies=[Depends(admin)])
def get_settings():
    with settings_lock:
        if store.backend == "postgres":
            settings = store.configuration()
            return {"config": settings, "config_id": config_id(prepare_config(settings))}
        return {"config": editable(CONFIG_PATH), "config_id": config_id(config)}


@app.post("/api/admin/settings", dependencies=[Depends(admin)])
def save_settings(body: SettingsUpdate):
    global config
    with settings_lock:
        if store.backend == "postgres":
            # Compare-and-save in one database transaction, even with multiple workers.
            # Do not write the ephemeral container filesystem on free hosting.
            with store.connect() as db:
                original = store.configuration(db)
                previous = config_id(prepare_config(original))
                if body.expected_config_id != previous:
                    raise HTTPException(409, "Settings changed in another window. Reload them before saving.")
                try:
                    validate_settings(editable(CONFIG_PATH), body.config)
                    if body.config.get("timing_schema") != 2:
                        raise ValueError("New protocols must use timing_schema = 2")
                    updated = prepare_config(body.config)
                except (AssertionError, ValueError, KeyError, TypeError) as error:
                    raise HTTPException(422, f"Invalid study settings: {error}")
                changed_at = utc()
                db.execute("UPDATE study_configuration SET settings_json=?,changed_at=? WHERE singleton=1",
                           (canonical(body.config), changed_at))
                db.execute("INSERT INTO settings_history VALUES(?,?,?,?)",
                           (changed_at, previous, config_id(updated), canonical(updated)))
            return {"config": body.config, "config_id": config_id(updated), "applies_to": "new_sessions_only"}
        if body.expected_config_id != config_id(config):
            raise HTTPException(409, "Settings changed in another window. Reload them before saving.")
        if body.config.get("timing_schema") != 2:
            raise HTTPException(422, "New protocols must use timing_schema = 2; historical sessions remain unchanged")
        try:
            write_settings(CONFIG_PATH, body.config)
            updated = load_config(CONFIG_PATH)
        except (AssertionError, ValueError, KeyError, TypeError) as error:
            raise HTTPException(422, f"Invalid study settings: {error}")
        previous = config_id(config)
        with store.connect() as db:
            db.execute("INSERT INTO settings_history VALUES(?,?,?,?)", (utc(), previous, config_id(updated), canonical(updated)))
        config = updated
        return {"config": editable(CONFIG_PATH), "config_id": config_id(config), "applies_to": "new_sessions_only"}


@app.get("/api/admin/summary", dependencies=[Depends(admin)])
def admin_summary():
    from .analysis import report
    return report(store.snapshot())


@app.get("/api/admin/results/{dataset}", dependencies=[Depends(admin)])
def results(dataset: Literal['participants', 'mrtd', 'tod', 'paired'],
            cohort: Literal['all', 'complete', 'clean'] = 'all',
            participant_id: str | None = Query(default=None, max_length=80),
            config_id: str | None = Query(default=None, max_length=64),
            limit: int = Query(default=50, ge=1, le=200), offset: int = Query(default=0, ge=0)):
    from .research import browse_results
    return browse_results(store, dataset, cohort, participant_id, config_id, limit, offset)


@app.get("/api/admin/analysis", dependencies=[Depends(admin)])
def detailed_analysis(cohort: Literal['all', 'complete', 'clean'] = 'all',
                      participant_id: str | None = Query(default=None, max_length=80),
                      config_id: str | None = Query(default=None, max_length=64)):
    from .research import analysis_report
    return analysis_report(store.snapshot(), cohort, participant_id, config_id)


@app.get("/api/admin/export/{filename}", dependencies=[Depends(admin)])
def export(filename: str, cohort: Literal["all", "complete", "clean"] = "all",
           participant_id: str | None = Query(default=None, max_length=80),
           config_id: str | None = Query(default=None, max_length=64)):
    from .analysis import csv_text, trial_rows, participant_rows
    from .research import cohort_people, paired_results, selected_snapshot
    data = store.snapshot()
    # Full archives remain complete backups, independent of presentation filters.
    if filename != 'archive.json':
        data = selected_snapshot(data, participant_id, config_id)
    if filename in ("mrtd.csv", "tod.csv"):
        text = csv_text(trial_rows(data, filename[:-4], cohort))
        media = "text/csv"
    elif filename == "participants.csv":
        people = cohort_people(data, cohort)
        text, media = csv_text(people, list(people[0]) if people else ["participant_id", "session_complete", "session_clean"]), "text/csv"
    elif filename == 'paired.csv':
        pairs = paired_results(data, cohort)
        text, media = csv_text(pairs, list(pairs[0]) if pairs else ['participant_id', 'config_id', 'delta_k']), 'text/csv'
    elif filename == "archive.json":
        text, media = canonical(data), "application/json"
    else:
        raise HTTPException(404, "Unknown export")
    return Response(text, media_type=media, headers={"Content-Disposition": f'attachment; filename="{cohort}-{filename}"'})


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/")
def index():
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/researcher")
def researcher():
    return FileResponse(ROOT / "static" / "researcher.html")


app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
