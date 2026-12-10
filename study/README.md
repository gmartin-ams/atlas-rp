# ATLAS human-observer study

A separate participant website for **questionnaire → MRTD → TOD**, with anonymous session records, researcher settings and linked CSV exports. The Streamlit engineering simulators remain separate. Target geometry, display contrast and deterministic animated grain are adapted from the simulator source revisions recorded in `protocol.py`.

## Run locally

From the repository root with Python 3.12+:

```sh
python3 -m venv study/.venv
study/.venv/bin/pip install -r study/requirements.txt
study/.venv/bin/python -m study
```

Open `http://localhost:3000` for the participant flow or `/researcher` for researcher controls. The launcher preserves a private key in `study/data/admin-key.txt`; paste that key into researcher login. `STUDY_ADMIN_TOKEN` can override it. No researcher key or participant database is included in the source archive.

For Neon, store the pooled `DATABASE_URL` and a stable `STUDY_ADMIN_TOKEN` in ignored `.env.local`. The `python -m study` launcher loads it privately; direct uvicorn and analysis commands require their environment to be set separately. The unpooled URL is optional for administrative backup tools. Never commit either URL.

For HTTPS hosting set `STUDY_SECURE_COOKIE=1`. If a reverse proxy replaces Host with an internal address, set `STUDY_PUBLIC_ORIGIN` to the exact browser-facing origin, e.g. `https://study.example.org`. The server accepts that explicitly configured origin and rejects unrelated origins; it does not trust arbitrary forwarding headers. Access logs are disabled by the launcher.

## Current protocol: v2

| Item | Default behavior |
|---|---|
| Trial budget | 50 per task: ten at each of 5, 4, 3.25, 2.5 and 1 K |
| Order | MRTD then TOD; decreasing contrast blocks |
| MRTD | Subjective resolved / unresolved report. Shutter stays open until an explicit answer; no deadline or countdown. |
| MRTD blanks | One blank replaces one bar target in each block: **45 real targets + 5 blanks**, still 50 exposures. Blank position is shuffled. |
| TOD | Answers accepted immediately at image onset. Target stays visible for the full **2 s**, including after an early answer. If unanswered at closure, **10 extra seconds** remain. |
| First answer | Latched once; later inputs cannot replace it. Early TOD answers are saved after the full exposure finishes. An interruption before closure retains first-input telemetry but invalidates the presentation. |
| Countdown | Appears over the closed TOD shutter only while awaiting an answer; there is no MRTD timer. |
| Noise | 0.75% peak signed full-scale display variation, 36 × 32 nearest-neighbor tile, 12 Hz |
| Display geometry | Both model apertures are 76.2 mm across the same 384 CSS-pixel display. MRTD display multiplier 1; TOD multiplier 0.5. |
| TOD sizes | Nominal 5/10/15/20/25 mm, now rendered at approximately **12.60/25.20/37.80/50.39/62.99 CSS pixels** high. This is a pilot size adjustment, not validated difficulty equivalence. |
| TOD variation | Four orientations and nine phase positions, with quarter-height nominal offsets |
| Practice/breaks | Three practice exposures per task, breaks every ten recorded trials |
| Diagnostic mode | Pilot defaults to readable target details beneath the aperture. Research mode requires masked codes. |

The new timing deliberately retains the two procedures' different exposure rules. Both v2 reaction times start at stimulus onset; the exposure and post-closure intervals are separately recorded. Equal timing origins do not establish equal cognitive task difficulty.

## Researcher settings and mode controls

Log in at `/researcher`. **Collection mode** selects pilot or research. **Target details under aperture** selects readable pilot/debug details or masked codes. Readable mode displays size, orientation and nominal temperature delta, including blank labels; those records receive `debug_target_code` and are excluded from the clean cohort because the answer information was visible. Choose masked codes for blinded pilot collection or research. Selecting Research automatically switches target details to masked codes and disables the readable pilot option, including when applying advanced JSON. Switching back to Pilot keeps masked codes until readable codes are explicitly selected. Save to apply the change to new sessions. The header identifies when debug codes are on.

The settings form edits contrasts, trial counts, deadlines, blank counts, sizes, orientations, phases, scaling, noise, seeds, practice and breaks. The high-contrast **Preview target sizes** panel uses the actual study renderer and fixed CSS display size. A size table lists the dimensions in pixels. The advanced JSON editor exposes all remaining parameters, including the ordered test/contrast settings.

Saving validates the complete configuration and immediately applies it to **new enrollments**. SQLite mode updates the commented **`study/config.toml`** atomically; PostgreSQL mode stores live settings transactionally in Neon and leaves the source defaults file unchanged. Existing sessions retain their original configuration. Concurrent stale edits are rejected; reload saved settings before applying another edit. Every save is logged in `settings_history` with configuration hashes and timestamps. Manual edits to config.toml work after restarting a SQLite server. PostgreSQL reads this file only to initialize settings on first use; use the dashboard to change an existing hosted study. A code hash, dependency versions, full settings snapshot and schedule are stored per session. `STUDY_CONFIG` can select another TOML path.

## Multiple sessions and shared computers

A cookie resumes the current session; it is not treated as proof of a person's identity. **New participant / session** starts a fresh questionnaire without deleting earlier complete or partial data:

- **Same observer · another session:** new `participant_id` (session ID), same anonymous `observer_id`, incremented session index and previous-session linkage.
- **Different participant:** new session and observer IDs, even on the same computer.

The new survey is not skipped. An explicit retake preselects “yes” for previous participation. This grouping is self-declared; clearing cookies or changing computers can break continuity. Do not count repeat sessions as independent people. Summaries within a protocol weight the declared observer groups equally; sequence analysis stays within each session. CSVs retain the group and session fields for later clustered or first-session-only analysis. A new participant does not inherit the previous participant's questionnaire or access to their session.

During an active exposure use Stop before switching sessions. Starting another session leaves prior records in the database, so they remain available to the researcher. Withdrawal erases the current session's questionnaire and responses from the active database; separately exported copies, backups and earlier sessions require researcher handling under the approved retention policy.

## Exports and analysis

PostgreSQL is the source of truth when `DATABASE_URL` is set; otherwise SQLite is used at `study/data/study.sqlite3`. Responses are transactional, exact retries idempotent and conflicting answers rejected. The researcher dashboard exports:

- `mrtd.csv` and `tod.csv`, linked by `participant_id` for one session;
- `participants.csv` with session status and repeat-observer linkage;
- `archive.json` with schedules, full snapshots, active database settings, settings history and raw payloads, excluding authentication hashes and pending-start tokens.

Choose **All**, **Complete** or **Clean complete** for trial exports. Complete means every scheduled trial has an outcome, including timeouts and interruptions. Clean additionally excludes any session with a quality flag; readable diagnostic codes are intentionally flagged. Blank targets never enter the genuine-target MRTD resolution denominator. Blank “resolved” answers are false reports; blank “unresolved” answers are correct rejections. The false-positive rate uses answered blank trials, with blank timeout counts reported separately. A real target reported unresolved is not automatically classified as a false negative.

```sh
study/.venv/bin/python -m study.analysis \
  --database study/data/study.sqlite3 --out study/exports
```

The CLI writes raw, complete and clean MRTD/TOD CSVs, participant status, paired session × contrast summaries, a descriptive JSON report and the archive. Filtering never deletes raw records. Changed configurations and code versions are kept separate. Historical v1 sessions preserve their original timing: MRTD onset-based and TOD closure-based response_ms. V2 exports include `response_clock`, `response_phase`, post-closure latency, actual rendered dimensions and code mappings. See `DATA_DICTIONARY.md`.

## Hosting later

See [the deployment guide](../DEPLOY_RENDER.md) for Render Free plus Neon Free. PostgreSQL mode stores responses and settings durably without an app disk. Use HTTPS and a stable private admin key. For local SQLite containers, use a persistent disk and one application instance. Set the public origin and private admin key. Define participant information, consent, institutional review and retention before research recruitment. This is a simulated-image study, not a clinical vision test, calibrated thermal imager assessment or hardware validation.

```sh
docker build -f study/Dockerfile -t atlas-study .
docker run --rm -p 3000:3000 --env STUDY_ADMIN_TOKEN --env STUDY_PUBLIC_ORIGIN \
  -v atlas-study-data:/data atlas-study
```

The container initializes editable settings at `/data/config.toml` only when absent, and preserves settings edits and its generated key on the persistent volume. The source tree remains read-only to the application user. It enables secure cookies and expects an HTTPS reverse proxy. Add `--env STUDY_SECURE_COOKIE=0` only for a local HTTP container pilot. Set `STUDY_DATABASE` to override the database path. Serve from the domain root. PostgreSQL supports multiple application workers through serialized database transactions; do not share a SQLite network file.

Use SQLite's online backup API rather than copying only the main file while WAL mode is active:

```sh
study/.venv/bin/python -c "from study.store import Store; Store('study/data/study.sqlite3').backup('/private/path/study-backup.sqlite3')"
```

## Verify

```sh
study/.venv/bin/python -m unittest discover -s study/tests -v
# Optional real Chromium workflow checks in an isolated temporary database:
study/.venv/bin/pip install playwright
CHROMIUM_EXECUTABLE=/path/to/chromium study/.venv/bin/python study/tests/browser_check.py
```

Checks cover the full linked sequence, untimed MRTD, early/late TOD latency, full exposure after an early answer, timeout/countdown behavior, blanks, settings validation/persistence, legacy clocks, authentication, repeat-session grouping and shared-computer enrollment. Browser callback timing does not independently establish physical light onset/offset.


## Researcher tables and descriptive analysis

After logging in at `/researcher`, use the Result tables section to browse
Participants, MRTD, TOD or paired session-by-contrast comparisons. The default
columns are compact; **Show every column** exposes the same research fields as
the CSV export, and **Full record** displays every saved/derived field. Tables
are paginated and can be filtered by cohort, participant session and configuration.
CSV downloads follow those filters. The full JSON archive always remains an
unfiltered backup. No data is deleted by filtering.

Data analysis includes observer-weighted performance by contrast, performance
by size and contrast, blank false reports, paired MRTD–TOD summaries, timing and
exposure diagnostics, TOD confusion counts, target sequence variability, quality
flags and questionnaire distributions. Configurations remain separate. Repeat
sessions are averaged within their declared observer group for paired summaries.
Latency differences are excluded when timing origins differ. Raw timing
diagnostics are labeled trial-level; timeouts are censored deadlines. The page
provides the full analysis JSON for download. These are descriptive exploratory
results, not proof of automation benefits, physical hardware performance or
population effects from a single observer. Readable pilot/debug sessions remain
available in All/Complete and are excluded from Clean complete.

PostgreSQL also provides live, read-only views in the `atlas_study` schema:

- `participant_results`: session status and flattened questionnaire answers.
- `trial_results`: the full research columns across both tasks.
- `mrtd_results` and `tod_results`: separate task views with the same schema.

`research_views.py` installs the views during PostgreSQL startup. They read the
original immutable snapshots and responses without duplicating records or
exposing session authentication hashes. View values are tested column by column
against the Python CSV exporter, including historical v1 timing semantics.


For the focused researcher browser checks (isolated synthetic records, no Neon
connection), run `python study/tests/researcher_browser_check.py`. These exercise
login rejection, full-column records, pagination, cohort/session/configuration
filters, paired CSV export and analysis JSON download.
