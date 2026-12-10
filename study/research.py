"""Authenticated researcher tables and descriptive analysis, using CSV semantics."""
from collections import Counter, defaultdict
import json
from statistics import mean

from .analysis import (TRIAL_COLUMNS, aggregate, paired_rows, participant_rows,
                       report, sequence_summary, stats, trial_rows)
from .research_views import QUESTIONNAIRE_FIELDS

COHORTS = ('all', 'complete', 'clean')
DATASETS = ('participants', 'mrtd', 'tod', 'paired')


def selected_snapshot(data, participant_id=None, config_id=None):
    sessions = [s for s in data['sessions'] if
                (not participant_id or s['participant_id'] == participant_id) and
                (not config_id or s['config_id'] == config_id)]
    ids = {s['participant_id'] for s in sessions}
    return {**data, 'sessions': sessions,
            'responses': [r for r in data['responses'] if r['participant_id'] in ids]}


def cohort_people(data, cohort):
    return [p for p in participant_rows(data) if
            cohort == 'all' or p['session_clean' if cohort == 'clean' else 'session_complete']]


def paired_results(data, cohort):
    """Different timing origins cannot be subtracted as comparable reaction times."""
    clocks = defaultdict(set)
    for row in trial_rows(data, cohort=cohort):
        clocks[row['participant_id'], row['test']].add(row['response_clock'])
    people = {p['participant_id']: p for p in participant_rows(data)}
    rows = paired_rows(data, cohort)
    for row in rows:
        pid = row['participant_id']
        for test in ('mrtd', 'tod'):
            row[test + '_response_clock'] = ', '.join(sorted(clocks[pid, test]))
        comparable = clocks[pid, 'mrtd'] == clocks[pid, 'tod'] and len(clocks[pid, 'mrtd']) == 1
        row['latency_comparable_clocks'] = comparable
        if not comparable:
            row['tod_minus_mrtd_answered_latency_ms'] = None
        row['session_complete'] = people[pid]['session_complete']
        row['session_clean'] = people[pid]['session_clean']
    return rows


def browse_results(store, dataset, cohort='all', participant_id=None, config_id=None, limit=50, offset=0):
    if dataset not in DATASETS or cohort not in COHORTS:
        raise ValueError('Unknown dataset or cohort')
    if store.backend == 'postgres' and dataset != 'paired':
        # View names and sort columns are fixed, and every filter value is bound.
        view = {'participants': 'participant_results', 'mrtd': 'mrtd_results', 'tod': 'tod_results'}[dataset]
        conditions, values = [], []
        if cohort != 'all':
            conditions.append('session_clean' if cohort == 'clean' else 'session_complete')
        for key, value in (('participant_id', participant_id), ('config_id', config_id)):
            if value:
                conditions.append(key + '=?'); values.append(value)
        where = ' WHERE ' + ' AND '.join(conditions) if conditions else ''
        order = 'created_at,participant_id' + (',test_trial' if dataset != 'participants' else '')
        with store.connect() as db:
            total = db.execute('SELECT count(*) FROM ' + view + where, tuple(values)).fetchone()[0]
            cursor = db.execute('SELECT * FROM ' + view + where + ' ORDER BY ' + order + ' LIMIT ? OFFSET ?',
                                tuple(values + [limit, offset]))
            columns = [column.name for column in cursor.description]
            rows = [dict(row) for row in cursor.fetchall()]
    else:
        data = selected_snapshot(store.snapshot(), participant_id, config_id)
        if dataset == 'participants':
            rows = cohort_people(data, cohort)
            for row in rows:
                q = json.loads(row['questionnaire_json'])
                row.update({'q_' + key: q.get(key) for key in QUESTIONNAIRE_FIELDS})
        else:
            rows = paired_results(data, cohort) if dataset == 'paired' else trial_rows(data, dataset, cohort)
        if rows:
            columns = list(rows[0])
        elif dataset in ('mrtd', 'tod'):
            columns = TRIAL_COLUMNS + ['q_' + key for key in QUESTIONNAIRE_FIELDS]
        else:
            columns = ['participant_id', 'config_id', 'session_complete', 'session_clean']
        rows.sort(key=lambda row: (row.get('created_at', ''), row['participant_id'], row.get('test_trial', 0), -row.get('delta_k', 0)))
        total = len(rows); rows = rows[offset:offset + limit]
    return dict(dataset=dataset, cohort=cohort, columns=columns, rows=rows, total=total, limit=limit, offset=offset)


def analysis_report(data, cohort='all', participant_id=None, config_id=None):
    """Describe all saved outcomes, retaining protocol and observer boundaries.

    No trial-level significance tests or hardware/automation claims are inferred.
    Repeated sessions are averaged within observer before paired summaries.
    """
    catalog_people = participant_rows(data)
    catalog = dict(participants=[{k: p[k] for k in ('participant_id', 'observer_id', 'created_at', 'session_complete', 'session_clean', 'config_id')} for p in catalog_people],
                   configurations=sorted({s['config_id'] for s in data['sessions']}))
    data = selected_snapshot(data, participant_id, config_id)
    people = cohort_people(data, cohort)
    rows = trial_rows(data, cohort=cohort)
    all_pairs = paired_results(data, cohort)
    ids = {p['participant_id'] for p in people}
    protocols = []
    for cid in sorted({s['config_id'] for s in data['sessions']}):
        group = [r for r in rows if r['config_id'] == cid]
        sessions = [s for s in data['sessions'] if s['config_id'] == cid and s['participant_id'] in ids]
        snapshot = json.loads(next(s['config_json'] for s in data['sessions'] if s['config_id'] == cid))
        size_groups = defaultdict(list)
        for row in group:
            if not row['blank']:
                size_groups[row['test'], row['bar_width_in'] if row['test'] == 'mrtd' else row['triangle_height_mm']].append(row)
        by_size = []
        for (test, size), subset in sorted(size_groups.items()):
            for record in aggregate(subset):
                by_size.append(record | {'target_size': size, 'size_unit': 'in bar width' if test == 'mrtd' else 'mm triangle height'})
        pairs = [p for p in all_pairs if p['config_id'] == cid]
        paired_summary = []
        for delta in sorted({p['delta_k'] for p in pairs}, reverse=True):
            observers = defaultdict(list)
            for pair in pairs:
                if pair['delta_k'] == delta:
                    observers[pair['observer_id']].append(pair)
            def observer_means(key):
                return [mean(p[key] for p in values if p[key] is not None) for values in observers.values()
                        if any(p[key] is not None for p in values)]
            paired_summary.append(dict(delta_k=delta, observer_groups=len(observers), matched_sessions=sum(len(v) for v in observers.values()),
                mrtd_resolution_rate=stats(observer_means('mrtd_resolution_rate')),
                tod_accuracy=stats(observer_means('tod_accuracy')),
                latency_difference_ms=stats(observer_means('tod_minus_mrtd_answered_latency_ms')),
                excluded_clock_mismatches=sum(not p['latency_comparable_clocks'] for p in pairs if p['delta_k'] == delta)))
        confusion = Counter((r['orientation'], r['answer'] or r['outcome']) for r in group if r['test'] == 'tod')
        timing = []
        for test in ('mrtd', 'tod'):
            subset = [r for r in group if r['test'] == test]
            if not subset: continue
            timing.append(dict(test=test, trials=len(subset),
                response_clocks=sorted({r['response_clock'] for r in subset}),
                answered_latency_ms=stats([r['response_ms'] for r in subset if r['outcome'] == 'answered']),
                exposure_ms=stats([r['exposure_ms'] for r in subset]),
                exposure_error_ms=stats([r['exposure_ms']-r['planned_exposure_ms'] for r in subset
                    if test == 'tod' and r['outcome'] != 'interrupted' and r['exposure_ms'] is not None]),
                frame_gap_ms=stats([r['max_frame_gap_ms'] for r in subset]),
                response_phases=dict(Counter(r['response_phase'] or 'legacy/unavailable' for r in subset)),
                outcomes=dict(Counter(r['outcome'] for r in subset))))
        protocols.append(dict(config_id=cid, protocol_version=snapshot['protocol_version'], mode=snapshot['mode'],
            target_code_mode=snapshot.get('target_code_mode', 'none'), timing_schema=snapshot.get('timing_schema', 1),
            selected_sessions=len(sessions), trials=len(group), summary=aggregate(group), by_size=by_size,
            paired_summary=paired_summary, timing=timing,
            tod_confusion=[dict(target=a, answer=b, count=n) for (a,b),n in sorted(confusion.items())],
            mrtd_sequence=sequence_summary([r for r in group if r['test']=='mrtd']),
            tod_sequence=sequence_summary([r for r in group if r['test']=='tod']),
            trial_quality_flags=dict(Counter(flag for r in group for flag in r['quality_flags'].split(';') if flag)),
            input_methods=dict(Counter(r['input_method'] for r in group)),
            # The full settings snapshot remains available for reproducible analysis.
            configuration=snapshot))
    # One questionnaire per declared observer: repeats do not inflate these counts.
    first = {}
    for p in sorted(people,key=lambda p:p['created_at']):
        if not p['withdrawn_at']: first.setdefault(p['observer_id'],p)
    demographics = {key: dict(Counter(str(json.loads(p['questionnaire_json']).get(key,'unavailable')) for p in first.values()))
                    for key in QUESTIONNAIRE_FIELDS}
    return dict(cohort=cohort, catalog=catalog, overview=report(data), selected_sessions=len(people),
        selected_observer_groups=len({p['observer_id'] for p in people}), selected_trials=len(rows),
        selected_mrtd_trials=sum(r['test']=='mrtd' for r in rows), selected_tod_trials=sum(r['test']=='tod' for r in rows),
        protocols=protocols, questionnaire_distributions=demographics,
        interpretation=[
            'Descriptive, exploratory analysis of human responses to simulated images. It does not isolate automation benefits or measure physical hardware performance.',
            'MRTD is subjective resolution on genuine targets. TOD is direction accuracy, with passes and timeouts counted incorrect. These rates measure different outcomes.',
            'Per-contrast rates weight declared observer groups equally. Paired summaries first average repeat sessions within each observer and configuration.',
            'Paired latency differences are shown only when timing origins match. The exposure rules and cognitive tasks still differ. Timeouts are censored deadlines, not observed decision times.',
            'Readable pilot/debug target codes reveal answer information. Those sessions are retained in All/Complete and excluded from Clean complete.',
            'Questionnaire distributions use the earliest selected session per declared observer. Observer IDs are anonymous, self-declared groups, not verified identities.',
            'One observer cannot support population conclusions. Orientation entropy is descriptive and sample-biased; it is not evidence of hardware randomness.',
        ])
