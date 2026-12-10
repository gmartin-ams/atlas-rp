"""Readable PostgreSQL views over immutable study records.

These views expose the same research columns as the Python CSV exporter without
copying data or exposing authentication fields. JSON remains the raw record.
Column-by-column parity tests guard the formulas shared with analysis.py.
"""

QUESTIONNAIRE_FIELDS = (
    'age_group', 'ambient_light', 'brightness', 'colour_vision', 'coloured_lenses',
    'corrective_lenses', 'decompression_experience', 'display_adjustments',
    'display_type', 'fatigue', 'other_vision', 'previous_participation',
    'screen_diagonal_in', 'thermal_experience', 'tod_mrtd_experience',
    'viewing_distance_cm', 'wearing_correction',
)

# Count every recorded outcome, including interruptions, when deciding whether a
# session is complete. Quality flags independently control clean eligibility.
STATUS_CTE = """
WITH response_counts AS (
 SELECT participant_id, count(*) AS saved,
 count(*) FILTER (WHERE trial_id LIKE 'mrtd-%') AS mrtd_trials,
 count(*) FILTER (WHERE trial_id LIKE 'tod-%') AS tod_trials,
 count(*) FILTER (WHERE quality_json::jsonb <> '[]'::jsonb) AS flagged
 FROM atlas_study.responses GROUP BY participant_id
), session_status AS (
 SELECT s.participant_id,
 (s.completed_at IS NOT NULL AND s.withdrawn_at IS NULL
  AND jsonb_array_length(s.schedule_json::jsonb)>0
  AND coalesce(r.saved,0)=jsonb_array_length(s.schedule_json::jsonb)) AS session_complete,
 coalesce(r.flagged,0)=0 AS no_quality_flags,
 coalesce(r.mrtd_trials,0) AS mrtd_trials, coalesce(r.tod_trials,0) AS tod_trials
 FROM atlas_study.sessions s LEFT JOIN response_counts r USING (participant_id)
)
"""


def view_statements():
    # Import only when installing views, after Store has finished importing.
    from .analysis import TRIAL_COLUMNS
    columns = {}
    for name in ('participant_id', 'observer_id', 'session_kind', 'session_index',
                 'previous_session_id', 'config_id', 'seed', 'trial_id', 'received_at',
                 'consent_version', 'created_at', 'completed_at', 'practice_json',
                 'questionnaire_json', 'environment_json', 'session_complete'):
        columns[name] = name
    for name in ('mode', 'protocol_version', 'renderer_version'):
        columns[name] = f"c->>'{name}'"
    for name in ('test', 'orientation'):
        columns[name] = f"j->>'{name}'"
    for name in ('test_trial', 'contrast_block', 'noise_seed'):
        columns[name] = f"(j->>'{name}')::bigint"
    for name in ('outcome', 'answer', 'input_method', 'client_onset_utc', 'first_input_answer'):
        columns[name] = f"b->>'{name}'"
    for name in ('response_ms', 'exposure_ms', 'onset_to_response_ms', 'max_frame_gap_ms', 'first_input_onset_ms'):
        columns[name] = f"(b->>'{name}')::double precision"
    for name in ('frame_count', 'noise_frames'):
        columns[name] = f"(b->>'{name}')::bigint"
    columns.update({
        'data_source': "'human_response_to_simulated_stimulus'::text",
        'delta_k': "(j->>'delta_k')::double precision",
        'noise_pct': "(c->'display'->>'noise_pct')::double precision",
        'noise_rate_hz': "(c->'display'->>'noise_rate_hz')::double precision",
        'blank': 'blank_target',
        'bar_width_in': 'CASE WHEN NOT is_tod AND NOT blank_target THEN size_value END',
        'spatial_frequency_cyc_mrad': "CASE WHEN NOT is_tod AND NOT blank_target THEN (t->>'collimator_focal_length_mm')::double precision/(2000*size_value*25.4) END",
        'triangle_height_mm': 'CASE WHEN is_tod THEN size_value END',
        'phase_x': "(j->'phase'->>0)::integer",
        'phase_y': "(j->'phase'->>1)::integer",
        'phase_x_mm': "CASE WHEN is_tod THEN (j->'phase'->>0)::integer*size_value*(t->>'phase_height_fraction')::double precision ELSE 0 END",
        'phase_y_mm': "CASE WHEN is_tod THEN (j->'phase'->>1)::integer*size_value*(t->>'phase_height_fraction')::double precision ELSE 0 END",
        'aperture_diameter_mm': "(t->>'aperture_diameter_mm')::double precision",
        'planned_exposure_ms': "(t->>'exposure_ms')::integer",
        'planned_response_ms': "(t->>'response_ms')::integer",
        # Subjective MRTD correctness is defined only for blank catches.
        'correct': "CASE WHEN is_tod THEN coalesce(b->>'answer'=j->>'orientation',false) WHEN blank_target THEN coalesce(b->>'answer'='unresolved',false) END",
        'resolved': "CASE WHEN NOT is_tod AND NOT blank_target THEN coalesce(b->>'answer'='resolved',false) END",
        'timing_schema': 'schema_timing',
        'response_clock': "CASE WHEN schema_timing>=2 OR NOT is_tod THEN 'stimulus_onset' ELSE 'shutter_closure' END",
        'response_phase': "coalesce(b->>'response_phase',CASE WHEN is_tod AND schema_timing<2 THEN 'post_close' END)",
        # Missing legacy fields and explicit JSON nulls have different meanings.
        'post_close_response_ms': "CASE WHEN jsonb_exists(b,'post_close_response_ms') THEN (b->>'post_close_response_ms')::double precision WHEN is_tod AND schema_timing<2 THEN (b->>'response_ms')::double precision END",
        'target_code_mode': "coalesce(c->>'target_code_mode','none')",
        'false_positive': "CASE WHEN blank_target THEN coalesce(b->>'answer'='resolved',false) END",
        'correct_rejection': "CASE WHEN blank_target THEN coalesce(b->>'answer'='unresolved',false) END",
        'display_size_scale': 'scaling',
        'aperture_css_px': "(c->>'aperture_css_px')::integer",
        'model_mm_to_css_px': "(c->>'aperture_css_px')::double precision/(t->>'aperture_diameter_mm')::double precision",
        'displayed_bar_width_css_px': "CASE WHEN NOT is_tod AND NOT blank_target THEN size_value*25.4*scaling*(c->>'aperture_css_px')::double precision/(t->>'aperture_diameter_mm')::double precision END",
        'displayed_triangle_height_css_px': "CASE WHEN is_tod THEN size_value*scaling*(c->>'aperture_css_px')::double precision/(t->>'aperture_diameter_mm')::double precision END",
        'server_started_at': 'started_at',
        'server_elapsed_ms': 'extract(epoch FROM (received_at::timestamptz-started_at::timestamptz))::double precision*1000',
        'quality_flags': "coalesce((SELECT string_agg(flag,chr(59) ORDER BY ord) FROM jsonb_array_elements_text(quality_json::jsonb) WITH ORDINALITY AS flags(flag,ord)),'')",
        'quality_ok': "quality_json::jsonb='[]'::jsonb",
        'session_clean': 'session_complete AND no_quality_flags',
        'trial_environment_json': "(b->'environment')::text",
    })
    # PostgreSQL's built-in SHA-256 needs no extension or new permissions.
    for column, key in (('size_code', 'size'), ('orientation_code', 'orientation'), ('delta_code', 'delta_k')):
        label = 'delta' if key == 'delta_k' else key
        columns[column] = f"CASE WHEN jsonb_exists(c,'target_code_mode') THEN upper(substr(encode(sha256(convert_to(seed::text||':'||trial_id||':{label}:'||(j->>'{key}'),'UTF8')),'hex'),1,6)) END"
    if set(columns) != set(TRIAL_COLUMNS):
        raise ValueError('Research view columns must match the CSV schema')
    select = [f'{columns[name]} AS {name}' for name in TRIAL_COLUMNS]
    select += [f"q->>'{name}' AS q_{name}" for name in QUESTIONNAIRE_FIELDS]
    trial = """CREATE OR REPLACE VIEW atlas_study.trial_results WITH (security_invoker=true) AS
""" + STATUS_CTE + """, presentations AS (
 SELECT s.participant_id,s.observer_id,s.session_kind,s.session_index,s.previous_session_id,
 s.config_id,s.seed,s.consent_version,s.created_at,s.completed_at,
 s.practice_json,s.questionnaire_json,s.environment_json,
 r.trial_id,r.started_at,r.received_at,r.quality_json,
 s.config_json::jsonb AS c,s.questionnaire_json::jsonb AS q,
 r.payload_json::jsonb AS b,target AS j,
 s.config_json::jsonb->(target->>'test') AS t,
 status.session_complete,status.no_quality_flags
 FROM atlas_study.sessions s JOIN atlas_study.responses r USING (participant_id)
 JOIN session_status status USING (participant_id)
 CROSS JOIN LATERAL jsonb_array_elements(s.schedule_json::jsonb) target
 WHERE s.withdrawn_at IS NULL AND target->>'trial_id'=r.trial_id
), geometry AS (
 SELECT *,j->>'test'='tod' AS is_tod,(j->>'blank')::boolean AS blank_target,
 (j->>'size')::double precision AS size_value,
 coalesce((c->>'timing_schema')::integer,1) AS schema_timing,
 coalesce((t->>'display_size_scale')::double precision,1) AS scaling
 FROM presentations
)
SELECT """ + ',\n'.join(select) + ' FROM geometry'
    participant = """CREATE OR REPLACE VIEW atlas_study.participant_results WITH (security_invoker=true) AS
""" + STATUS_CTE + """
SELECT s.participant_id,s.observer_id,s.session_kind,s.session_index,s.previous_session_id,
 s.config_json::jsonb->>'mode' AS mode,s.config_json::jsonb->>'protocol_version' AS protocol_version,
 s.config_id,s.seed,s.created_at,s.completed_at,s.withdrawn_at,s.consent_version,
 status.mrtd_trials,status.tod_trials,jsonb_array_length(s.schedule_json::jsonb) AS expected_total,
 status.session_complete,status.session_complete AND status.no_quality_flags AS session_clean,
 coalesce((SELECT string_agg(flag,chr(59) ORDER BY flag) FROM
 (SELECT DISTINCT jsonb_array_elements_text(quality_json::jsonb) AS flag
  FROM atlas_study.responses WHERE participant_id=s.participant_id) flags),'') AS quality_flags,
 s.questionnaire_json,s.environment_json,s.practice_json,
""" + ',\n'.join(f"s.questionnaire_json::jsonb->>'{name}' AS q_{name}" for name in QUESTIONNAIRE_FIELDS) + """
FROM atlas_study.sessions s JOIN session_status status USING (participant_id)"""
    return [trial, participant,
            "CREATE OR REPLACE VIEW atlas_study.mrtd_results WITH (security_invoker=true) AS SELECT * FROM atlas_study.trial_results WHERE test='mrtd'",
            "CREATE OR REPLACE VIEW atlas_study.tod_results WITH (security_invoker=true) AS SELECT * FROM atlas_study.trial_results WHERE test='tod'"]
