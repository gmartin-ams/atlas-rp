# Deploy atlas-rp on Render

Use the root `render.yaml` Blueprint rather than a static site. The app needs Python and durable writable storage. The supplied Dockerfile already starts the service on Render's `PORT` and uses `/data` for responses and settings.

## Review and create

1. Open the repository's **Deploy to Render** button, or create a Blueprint from `https://github.com/gmartin-ams/atlas-rp`, branch `main`, path `render.yaml`.
2. Select the intended Render workspace.
3. Review one **Starter web service**, a **1 GB persistent disk**, and **Ohio, US** as the region. The service and disk are billable. Confirm Render's current estimate before approving; the repository does not charge or deploy anything by itself.
4. Apply the reviewed plan. Wait for the deployment to become live and `/health` to return `{"status":"ok"}`.

The Blueprint also disables deploy-on-push. When deploying through a Render Blueprint connection, leave automatic Blueprint sync disabled until you deliberately want it; a source commit should not silently apply infrastructure changes during data collection.

## Access the study

- **Participant URL:** the HTTPS address shown on the Render service.
- **Researcher URL:** that address plus `/researcher`.
- **Researcher key:** Render generates `STUDY_ADMIN_TOKEN`; retrieve it from the service's Environment page. This is a new key, independent of the Cloud preview key. Keep it private.

Render supplies `RENDER_EXTERNAL_URL`; the backend uses it automatically to accept requests from the assigned public origin. If you attach a custom domain, set `STUDY_PUBLIC_ORIGIN` to its exact HTTPS origin and deploy the change. Do not use wildcard origins.

## Data, settings and backups

The disk is mounted at `/data`, with:

- `/data/study.sqlite3`: participant records;
- `/data/config.toml`: editable settings, initialized from the source defaults only when absent.

Only this mounted directory is durable. Do not remove the disk or change the mount path during the study. Settings saved in the researcher dashboard remain on the disk across app redeployments. Git changes to `study/config.toml` do not overwrite a configuration already saved there.

The public host starts fresh. This repository excludes Cloud pilot data, exports, backups, access keys and local test artifacts. Importing any previous dataset would be a separate explicit step; keep pilot and research cohorts distinct.

Download JSON archives and both CSVs regularly to approved private storage. For a consistent database backup using the Render service shell:

```sh
python -c "from study.store import Store; Store('/data/study.sqlite3').backup('/data/study-backup.sqlite3')"
```

A copy on the same disk is useful for restore testing but is not an off-host backup. Keep a protected external backup and confirm the hosting/data location with the project's requirements.

## Before inviting participants

Check that enrollment works, saved answers survive a service restart, researcher login works, and exports match the live configuration. Defaults intentionally remain **pilot/debug**, with readable target codes. For blinded collection, select masked codes in researcher settings. Research mode rejects readable codes.

Set the study contact, consent/protocol version and sponsor-approved settings. Start a new session after changing the protocol; existing sessions preserve their original settings. Confirm the meaning of repeat-session groups before treating sessions as independent observers.

## Updates

Push tested source changes to GitHub, then deliberately deploy the selected commit from Render during a suitable pause. A deployment briefly interrupts a single-instance SQLite service. The persistent disk preserves records and settings, while active browser presentations may receive interruption flags. Do not enable multiple replicas against the same SQLite database; that requires a storage redesign.
