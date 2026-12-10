"""Traceable, non-destructive exports and descriptive participant-level comparisons.

Run: python -m study.analysis --database study/data/study.sqlite3 --out study/exports
No individual trial is treated as an independent participant for paired comparisons.
"""
import argparse
from collections import Counter, defaultdict
from datetime import datetime
import csv
from io import StringIO
import json
import math
import os
from pathlib import Path
from statistics import mean, stdev

from .store import Store
from .protocol import display_geometry, target_codes

TRIAL_COLUMNS = ["participant_id", "observer_id", "session_kind", "session_index", "previous_session_id", "data_source", "mode", "protocol_version", "config_id", "renderer_version",
 "seed", "test", "trial_id", "test_trial", "contrast_block", "delta_k", "noise_pct", "noise_rate_hz",
 "noise_seed", "orientation", "blank", "bar_width_in", "spatial_frequency_cyc_mrad", "triangle_height_mm",
 "phase_x", "phase_y", "phase_x_mm", "phase_y_mm", "aperture_diameter_mm", "planned_exposure_ms",
 "planned_response_ms", "outcome", "answer", "correct", "resolved", "response_ms", "exposure_ms",
 "timing_schema", "response_clock", "response_phase", "post_close_response_ms", "first_input_answer", "first_input_onset_ms",
 "target_code_mode", "size_code", "orientation_code", "delta_code", "false_positive", "correct_rejection",
 "display_size_scale", "aperture_css_px", "model_mm_to_css_px", "displayed_bar_width_css_px", "displayed_triangle_height_css_px",
 "onset_to_response_ms", "max_frame_gap_ms", "frame_count", "noise_frames", "input_method",
 "client_onset_utc", "server_started_at", "received_at", "server_elapsed_ms", "quality_flags", "quality_ok", "session_complete", "session_clean",
 "consent_version", "created_at", "completed_at", "practice_json", "questionnaire_json", "environment_json", "trial_environment_json"]


def participant_rows(data):
    by_user = defaultdict(list)
    for r in data["responses"]:
        by_user[r["participant_id"]].append(r)
    rows = []
    for s in data["sessions"]:
        records = by_user[s["participant_id"]]
        qflags = sorted({f for r in records for f in json.loads(r["quality_json"])})
        expected = len(json.loads(s["schedule_json"]))
        complete = bool(s["completed_at"] and not s["withdrawn_at"] and len(records) == expected and expected > 0)
        c = json.loads(s["config_json"])
        counts = Counter(r["trial_id"].split("-")[0] for r in records)
        rows.append(dict(participant_id=s["participant_id"], observer_id=s.get("observer_id", s["participant_id"]),
                         session_kind=s.get("session_kind", "first"), session_index=s.get("session_index", 1), previous_session_id=s.get("previous_session_id"),
                         mode=c["mode"], protocol_version=c["protocol_version"],
                         config_id=s["config_id"], seed=s["seed"], created_at=s["created_at"], completed_at=s["completed_at"],
                         withdrawn_at=s["withdrawn_at"], consent_version=s["consent_version"],
                         mrtd_trials=counts["mrtd"], tod_trials=counts["tod"], expected_total=expected,
                         session_complete=complete, session_clean=complete and not qflags,
                         quality_flags=";".join(qflags), questionnaire_json=s["questionnaire_json"],
                         environment_json=s["environment_json"], practice_json=s["practice_json"]))
    return rows


def trial_rows(data, test=None, cohort="all"):
    if cohort not in ("all", "complete", "clean"):
        raise ValueError("Invalid cohort")
    sessions = {s["participant_id"]: s for s in data["sessions"]}
    subjects = {p["participant_id"]: p for p in participant_rows(data)}
    schedules = {pid: {r["trial_id"]: r for r in json.loads(s["schedule_json"])} for pid, s in sessions.items()}
    rows = []
    for record in data["responses"]:
        pid = record["participant_id"]
        s, p = sessions[pid], subjects[pid]
        if s["withdrawn_at"] or (cohort == "complete" and not p["session_complete"]) or (cohort == "clean" and not p["session_clean"]):
            continue
        trial = schedules[pid][record["trial_id"]]
        if test and trial["test"] != test:
            continue
        c, b = json.loads(s["config_json"]), json.loads(record["payload_json"])
        kind = trial["test"]
        t = c[kind]
        is_tod = kind == "tod"
        # MRTD is subjective resolution: correctness exists only for optional blank catch trials.
        correct = (b["answer"] == trial["orientation"]) if is_tod else ((b["answer"] == "unresolved") if trial["blank"] else None)
        row = {key: None for key in TRIAL_COLUMNS}
        row.update({k: p[k] for k in ("participant_id", "mode", "protocol_version", "config_id", "seed", "consent_version", "created_at", "completed_at", "practice_json", "questionnaire_json", "environment_json", "session_complete", "session_clean")})
        row.update({k: p[k] for k in ("observer_id", "session_kind", "session_index", "previous_session_id")})
        row.update({k: trial[k] for k in ("test", "trial_id", "test_trial", "contrast_block", "delta_k", "noise_seed", "orientation", "blank")})
        row.update({k: b[k] for k in ("outcome", "answer", "response_ms", "exposure_ms", "onset_to_response_ms", "max_frame_gap_ms", "frame_count", "noise_frames", "input_method", "client_onset_utc")})
        phase = trial["phase"]
        row.update(data_source="human_response_to_simulated_stimulus", renderer_version=c["renderer_version"],
                   noise_pct=c["display"]["noise_pct"], noise_rate_hz=c["display"]["noise_rate_hz"],
                   bar_width_in=None if is_tod or trial["blank"] else trial["size"],
                   spatial_frequency_cyc_mrad=None if is_tod or trial["blank"] else t["collimator_focal_length_mm"] / (2000 * trial["size"] * 25.4),
                   triangle_height_mm=trial["size"] if is_tod else None,
                   phase_x=phase[0], phase_y=phase[1],
                   phase_x_mm=phase[0] * trial["size"] * t["phase_height_fraction"] if is_tod else 0,
                   phase_y_mm=phase[1] * trial["size"] * t["phase_height_fraction"] if is_tod else 0,
                   aperture_diameter_mm=t["aperture_diameter_mm"], planned_exposure_ms=t.get("exposure_ms"),
                   planned_response_ms=t["response_ms"], correct=correct,
                   resolved=b["answer"] == "resolved" if kind == "mrtd" and not trial["blank"] else None,
                   server_started_at=record["started_at"], received_at=record["received_at"],
                   server_elapsed_ms=(datetime.fromisoformat(record["received_at"])-datetime.fromisoformat(record["started_at"])).total_seconds()*1000,
                   quality_flags=";".join(json.loads(record["quality_json"])),
                   quality_ok=not json.loads(record["quality_json"]), trial_environment_json=json.dumps(b["environment"], sort_keys=True))
        v2 = c.get("timing_schema", 1) >= 2
        row.update(timing_schema=c.get("timing_schema", 1), response_clock="stimulus_onset" if v2 or kind == "mrtd" else "shutter_closure",
                   response_phase=b.get("response_phase") or ("post_close" if is_tod and not v2 else None),
                   post_close_response_ms=b.get("post_close_response_ms", b["response_ms"] if is_tod and not v2 else None),
                   first_input_answer=b.get("first_input_answer"), first_input_onset_ms=b.get("first_input_onset_ms"),
                   target_code_mode=c.get("target_code_mode", "none"),
                   false_positive=b["answer"] == "resolved" if trial["blank"] else None,
                   correct_rejection=b["answer"] == "unresolved" if trial["blank"] else None,
                   **display_geometry(c, trial))
        if "target_code_mode" in c:
            codes = target_codes(s["seed"], trial)
            row.update(size_code=codes["size"], orientation_code=codes["orientation"], delta_code=codes["delta"])
        # Flatten questionnaire fields for direct analysis in Excel/R; retain the original JSON too.
        row.update({"q_" + k: v for k, v in json.loads(s["questionnaire_json"]).items()})
        rows.append(row)
    return rows


def csv_text(rows, columns=None):
    columns = columns or list(dict.fromkeys([k for r in rows for k in r] or TRIAL_COLUMNS))
    out = StringIO(newline="")
    writer = csv.DictWriter(out, columns, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        # Defensive against spreadsheet formulas if future versions add text responses.
        writer.writerow({k: "'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@", "\t", "\r")) else v for k, v in row.items()})
    return out.getvalue()


def stats(values):
    values = sorted(v for v in values if v is not None)
    return dict(n=len(values), mean=mean(values) if values else None,
                sd=stdev(values) if len(values) > 1 else None,
                min=values[0] if values else None, max=values[-1] if values else None,
                p95=values[max(0, math.ceil(.95 * len(values))-1)] if values else None)


def entropy(items):
    counts = Counter(items)
    n = len(items)
    return -sum((v/n) * math.log2(v/n) for v in counts.values()) if n else None


def sequence_summary(rows):
    sequences = defaultdict(list)
    for r in rows:
        if not r["blank"] and r["client_onset_utc"] is not None:
            sequences[r["participant_id"]].append(r)
    transitions = Counter()
    orientations, configurations = [], set()
    repeats, pairs = 0, 0
    for seq in sequences.values():
        seq.sort(key=lambda r: r["test_trial"])
        orientations.extend(r["orientation"] for r in seq)
        configurations.update((r["triangle_height_mm"] or r["bar_width_in"], r["orientation"], r["phase_x"], r["phase_y"]) for r in seq)
        for a, b in zip(seq, seq[1:]):
            # Never bridge missing trials or participant boundaries.
            if b["test_trial"] != a["test_trial"] + 1:
                continue
            transitions[a["orientation"], b["orientation"]] += 1
            repeats += a["orientation"] == b["orientation"]
            pairs += 1
    previous = Counter()
    for (a, _), n in transitions.items():
        previous[a] += n
    conditional = -sum(n/pairs * math.log2(n/previous[a]) for (a, b), n in transitions.items()) if pairs else None
    return dict(orientation_counts=dict(Counter(orientations)), marginal_entropy_bits=entropy(orientations),
                lag_one_conditional_entropy_bits=conditional, consecutive_repeat_fraction=repeats/pairs if pairs else None,
                distinct_presented_configurations=len(configurations), adjacent_pairs=pairs)


def aggregate(rows):
    groups = defaultdict(list)
    for r in rows:
        groups[r["test"], r["delta_k"]].append(r)
    result = []
    for (test, delta), group in sorted(groups.items()):
        by_person = defaultdict(list)
        for r in group:
            by_person[r["observer_id"]].append(r)
        rates, latencies = [], []
        for trials in by_person.values():
            scored = [r for r in trials if test == "tod" or not r["blank"]]
            metric = "correct" if test == "tod" else "resolved"
            if scored:
                rates.append(mean(float(bool(r[metric])) for r in scored))
            answered = [r["response_ms"] for r in trials if r["outcome"] == "answered"]
            if answered:
                latencies.append(mean(answered))
        result.append(dict(test=test, delta_k=delta, participants=len(by_person), trials=len(group),
            timeouts=sum(r["outcome"] == "timeout" for r in group), passes=sum(r["answer"] == "pass" for r in group),
            interruptions=sum(r["outcome"] == "interrupted" for r in group),
            metric="TOD accuracy (passes/timeouts incorrect)" if test == "tod" else "MRTD reported resolution (blank trials excluded)",
            participant_rate=stats(rates), participant_answered_latency_ms=stats(latencies),
            exposure_ms=stats([r["exposure_ms"] for r in group]),
            catch_trials=sum(bool(r["blank"]) for r in group),
            catch_false_alarms=sum(bool(r["blank"]) and r["answer"] == "resolved" for r in group),
            catch_correct_rejections=sum(bool(r["blank"]) and r["answer"] == "unresolved" for r in group),
            catch_answered=sum(bool(r["blank"]) and r["outcome"] == "answered" for r in group),
            catch_timeouts=sum(bool(r["blank"]) and r["outcome"] == "timeout" for r in group),
            catch_false_positive_rate=(sum(bool(r["blank"]) and r["answer"] == "resolved" for r in group) /
                                      sum(bool(r["blank"]) and r["outcome"] == "answered" for r in group))
                                     if any(r["blank"] and r["outcome"] == "answered" for r in group) else None))
    return result


def paired_rows(data, cohort="clean"):
    groups = defaultdict(dict)
    for r in trial_rows(data, cohort=cohort):
        key = r["participant_id"], r["config_id"], r["delta_k"]
        groups[key].setdefault(r["test"], []).append(r)
    result = []
    for (pid, cid, delta), tests in groups.items():
        if set(tests) != {"mrtd", "tod"}:
            continue
        mrtd = [r for r in tests["mrtd"] if not r["blank"]]
        tod = tests["tod"]
        a = [r["response_ms"] for r in mrtd if r["outcome"] == "answered"]
        b = [r["response_ms"] for r in tod if r["outcome"] == "answered"]
        result.append(dict(participant_id=pid, observer_id=tod[0]["observer_id"], session_index=tod[0]["session_index"], config_id=cid, delta_k=delta,
            mrtd_resolution_rate=mean(float(r["resolved"]) for r in mrtd) if mrtd else None,
            tod_accuracy=mean(float(r["correct"]) for r in tod),
            mrtd_answered_latency_ms=mean(a) if a else None, tod_answered_latency_ms=mean(b) if b else None,
            tod_minus_mrtd_answered_latency_ms=mean(b)-mean(a) if a and b else None,
            mrtd_timeouts=sum(r["outcome"] == "timeout" for r in tests["mrtd"]),
            tod_timeouts=sum(r["outcome"] == "timeout" for r in tod)))
    return result


def report(data):
    people = participant_rows(data)
    protocols = []
    for cid in sorted({p["config_id"] for p in people}):
        subjects = [p for p in people if p["config_id"] == cid]
        raw = [r for r in trial_rows(data) if r["config_id"] == cid]
        clean = [r for r in raw if r["session_clean"]]
        confusion = Counter((r["orientation"], r["answer"] or r["outcome"]) for r in clean if r["test"] == "tod")
        snapshot = json.loads(next(s["config_json"] for s in data["sessions"] if s["config_id"] == cid))
        protocols.append(dict(config_id=cid, mode=subjects[0]["mode"], protocol_version=subjects[0]["protocol_version"],
            target_code_mode=snapshot.get("target_code_mode", "none"), timing_schema=snapshot.get("timing_schema", 1),
            participants=len({p["observer_id"] for p in subjects}), sessions=len(subjects), complete=sum(p["session_complete"] for p in subjects), clean=sum(p["session_clean"] for p in subjects),
            summary_clean=aggregate(clean), summary_all=aggregate(raw),
            mrtd_sequence=sequence_summary([r for r in raw if r["test"] == "mrtd"]),
            tod_sequence=sequence_summary([r for r in raw if r["test"] == "tod"]),
            tod_confusion_clean=[dict(target=a, answer=b, count=n) for (a, b), n in sorted(confusion.items())]))
    return dict(started=len(people), observer_groups=len({p["observer_id"] for p in people}), repeated_sessions=sum(p["session_kind"] == "repeat" for p in people),
        completed=sum(p["session_complete"] for p in people),
        clean_complete=sum(p["session_clean"] for p in people), withdrawn=sum(bool(p["withdrawn_at"]) for p in people),
        incomplete=sum(not p["session_complete"] and not p["withdrawn_at"] for p in people),
        quality_flag_counts=dict(Counter(f for p in people for f in p["quality_flags"].split(";") if f)), protocols=protocols,
        interpretation="Exploratory human responses to simulated images. Protocols are kept separate. Repeated sessions share a self-declared observer_id; these are not independently verified identities. Rate/latency summaries weight observer groups equally within each configuration. MRTD resolution and TOD accuracy are different outcomes. response_clock identifies timing semantics; timeouts are deadline-censored. Entropy is descriptive, sample-biased and not evidence of human unpredictability or hardware performance.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", help="SQLite file; omit to use the DATABASE_URL environment secret")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    database = args.database or os.getenv("DATABASE_URL")
    if not database:
        parser.error("Supply --database for SQLite or set DATABASE_URL for PostgreSQL")
    if args.database and not Path(args.database).is_file():
        parser.error("Database does not exist")
    db = Store(database)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    data = db.snapshot()
    for cohort in ("all", "complete", "clean"):
        for test in ("mrtd", "tod"):
            (out / f"{test}_{cohort}.csv").write_text(csv_text(trial_rows(data, test, cohort)), encoding="utf-8")
    people = participant_rows(data)
    (out / "participants.csv").write_text(csv_text(people, list(people[0]) if people else ["participant_id", "session_complete", "session_clean"]), encoding="utf-8")
    paired = paired_rows(data)
    (out / "paired_clean.csv").write_text(csv_text(paired, list(paired[0]) if paired else ["participant_id", "config_id", "delta_k"]), encoding="utf-8")
    (out / "report.json").write_text(json.dumps(report(data), indent=2), encoding="utf-8")
    (out / "archive.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(f"Exported {len(people)} participants to {out}. Raw database unchanged.")


if __name__ == "__main__":
    main()
