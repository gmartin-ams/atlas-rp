# Deploy atlas-rp: Render Free + Neon Free

The app uses Render for Python/Docker compute and Neon for durable PostgreSQL
storage. The Blueprint requests one **free web service in Ohio, US**, with no
persistent disk and no Render database. Both providers' free quotas apply; review
their current limits before recruitment. Render's free service can sleep after
15 minutes without traffic, so the first visit may take time to wake it. Neon can
also suspend idle compute. Neither idle behavior deletes the stored responses.

## Connect and deploy

1. Use the existing Neon project, and copy its **pooled PostgreSQL connection
   string** from Neon Console → Connect. It must retain Neon's SSL parameters.
   Keep the unpooled string privately for administrative tools if needed.
2. Open the repository's Deploy to Render button or its existing Blueprint:
   `https://github.com/gmartin-ams/atlas-rp`, branch `main`, path `render.yaml`.
3. Select the confirmed workspace and review the **Free** service, **no disk**,
   Ohio region, and manual deployment settings. Supply `DATABASE_URL` privately
   when Render requests it. Never commit the actual value to the Blueprint.
4. Approve the reviewed plan, then wait for the service to become live and
   `/health` to return `{"status":"ok"}`. Application startup checks the database
   and initializes the `atlas_study` schema if absent. It creates no sample users.

Automatic application deployment and Blueprint sync should stay disabled during
collection. Push source changes, then deliberately deploy during a suitable pause.
The database survives app restarts and redeployments. An active browser exposure
may still be interrupted by a deployment or a lost connection.

## Researcher access

- Participant URL: the HTTPS address shown on the Render service.
- Researcher URL: the same address plus `/researcher`.
- Researcher key: the generated `STUDY_ADMIN_TOKEN` in Render → service →
  Environment. Keep this value stable across redeployments. The local/preview key
  is separate. Never put it in GitHub or share it with participants.

Render supplies `RENDER_EXTERNAL_URL`; enrollment accepts that exact origin
without manual configuration. For a custom domain, set `STUDY_PUBLIC_ORIGIN` to
its exact HTTPS origin. Secure cookies are enabled in the Blueprint.

## Durable records and settings

`DATABASE_URL` takes precedence over the optional local `STUDY_DATABASE` SQLite
path. PostgreSQL stores participants, responses, repeat-session linkage, settings
history and active researcher settings in its dedicated `atlas_study` schema.
The application uses bound SQL parameters and serialized transactions to protect
concurrent answers, retries and stale researcher edits.

`study/config.toml` remains a commented, editable defaults file. On the first
PostgreSQL start only, those defaults initialize the database configuration.
Afterward, use `/researcher` to change the live configuration: source-file edits
and redeployments cannot overwrite previously saved settings. Existing sessions
retain their original full protocol snapshot and schedule. New source code adds
its current software/runtime provenance to new enrollments.

The database begins empty. Existing simulator/Cloud pilot data and keys are not
uploaded. Connecting an already initialized Neon database preserves its records.

## Exports and backups

Use the authenticated researcher dashboard to download **MRTD CSV**, **TOD CSV**,
participants, and the full **archive.json** regularly to approved private storage.
CSV exports retain the same participant/session ID across both tests. Anonymous
vision and demographic responses should stay out of a public GitHub repository.
The JSON archive includes current settings and history but no authentication
hashes, pending-session tokens, database credentials or researcher key.

The analysis CLI can use PostgreSQL via the `DATABASE_URL` environment secret:

```sh
python -m study.analysis --out /private/path/atlas-export
```

The CLI does not automatically load `.env.local`; export the environment securely
or use the researcher dashboard. Do not put the connection URL on the command
line or in an issue. A full PostgreSQL backup/restore can additionally use
`pg_dump`/`pg_restore` with Neon's unpooled endpoint. SQLite's `.backup()` applies
only to a local SQLite database. Free-plan recovery history has provider limits;
keep independent protected exports.

## Before recruitment

Confirm the sponsor-approved hosting region, consent/contact and protocol values.
Defaults are **pilot/debug**, with readable target details. Choose masked codes
for blinded collection; research mode rejects readable codes. Test enrollment,
restart persistence, researcher access, and matching exports before sending the
public URL to observers. Free quotas and cold starts must fit the study schedule.


## Browse results directly in Neon

In Neon Tables, choose branch **production**, database **neondb**, and schema
**atlas_study**. The original `sessions`/`responses` tables retain their raw JSON
format. For expanded research columns, open the views `participant_results`,
`mrtd_results` or `tod_results`; `trial_results` combines both tasks. Refresh the
Neon relation list if the new views are not yet visible. You can also query them
from SQL Editor, for example `SELECT * FROM atlas_study.tod_results ORDER BY
participant_id, test_trial;`. All and Complete include diagnostic pilot data;
`WHERE session_clean` selects clean complete sessions. These views are private
research data and do not grant public database access.
