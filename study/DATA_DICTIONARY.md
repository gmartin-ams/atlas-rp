# Study data dictionary

All clocks are milliseconds unless explicitly labeled otherwise. CSV booleans are `True`/`False`; unavailable measurements are empty cells, not zero. An explicit pass, an unresolved answer, a timeout and an interruption are different outcomes.

| Field | Meaning |
| --- | --- |
| participant_id | Random UUID shared by MRTD, TOD and participant status; not a name or authentication secret |
| data_source | `human_response_to_simulated_stimulus`; never a bench measurement or a synthetic observer prediction |
| mode, protocol_version, consent_version | Pilot/research mode and versioned procedure/consent |
| config_id | SHA-256 of complete enrollment settings, runtime versions, source provenance and study software hash |
| renderer_version | Human-readable rendering algorithm label |
| seed | Session schedule seed, recorded even for random-seed enrollment |
| test, trial_id, test_trial | Task and unique trial key within the participant; join using **participant_id + trial_id** |
| contrast_block, delta_k | Original contrast group and temperature difference; block ID stays attached if sequence is shuffled |
| noise_pct, noise_rate_hz, noise_seed | Nominal display-noise amplitude, update rate and trial texture seed; not sensor NETD or RMS noise |
| orientation | Ground-truth target direction or bar orientation; for blank trials the scheduled bar orientation is unused |
| blank | Optional MRTD catch trial with no four-bar target |
| bar_width_in | MRTD individual bar width in model inches; empty for TOD and blank trials |
| spatial_frequency_cyc_mrad | MRTD configured focal length / (2000 × bar width in mm); model value, not calibrated screen angular frequency |
| triangle_height_mm | TOD equilateral triangle altitude in model millimetres |
| phase_x, phase_y | TOD phase codes -1, 0, 1; positive X right, positive Y up |
| phase_x_mm, phase_y_mm | Phase code × height × configured phase fraction; not measured physical positioning error |
| aperture_diameter_mm | Task-specific model aperture; displayed at the configured fixed CSS pixel size |
| planned_exposure_ms | TOD target interval; empty for MRTD because MRTD closes at answer/deadline |
| planned_response_ms | Allowed response duration: from image onset in MRTD, from image closure in TOD |
| outcome | `answered`, `timeout` (no answer at deadline), or `interrupted` (invalidated presentation) |
| answer | MRTD `resolved`/`unresolved`; TOD `up`/`right`/`down`/`left`/`pass`; empty on timeout/interruption |
| correct | TOD direction match; pass/timeout score false. MRTD empty except optional blank catches (correct = explicit unresolved report). Interpret interruptions through cohort/quality filters. |
| resolved | MRTD explicit resolved response; unresolved/timeouts false; empty for TOD and blank catches |
| response_ms | MRTD onset-to-input/deadline; TOD closure-to-input/deadline. Observed timeout callback may exceed deadline. Timeouts are censored, not ordinary answered latency. |
| exposure_ms | Browser monotonic onset-to-closure interval, with MRTD closure triggered by input/deadline. Empty when onset/closure cannot be recovered. |
| onset_to_response_ms | Time from first target draw to outcome; includes TOD exposure and post-closure latency |
| max_frame_gap_ms, frame_count | Maximum callback gap and number of animation callbacks over fixation/exposure/answer window |
| noise_frames | Number of distinct texture frames actually drawn; practice is excluded. A gap can skip nominal noise frames. |
| input_method | `keyboard`, `pointer`, `timer`, or interruption `recovery` |
| client_onset_utc | Client wall clock corresponding to initial target draw; device clocks may be inaccurate |
| server_started_at, received_at | Server UTC trial activation and outcome receipt; separate from client clocks |
| server_elapsed_ms | Server activation-to-receipt interval, including network, fixation and browser delays; not isolated response latency |
| quality_flags | Semicolon-separated reasons: hidden, blur, resize, fullscreen_exit, reload, frame_gap, small_viewport, reduced_motion, user_stop, interrupted, exposure_timing, deadline_delay |
| quality_ok | No flags on this individual record |
| session_complete | Every scheduled trial has an outcome, confirmed by the session completion timestamp |
| session_clean | Complete session and no quality flags on any trial in either task |
| created_at, completed_at | Server enrollment and final response timestamps; elapsed duration includes instructions, practice, pauses and network time. The questionnaire is completed before enrollment, so its duration is not included. |
| q_* | Flattened questionnaire choices. `unknown` for omitted distance/screen-size estimates; personal questions offer `prefer not to say`. Labels in server.py define allowed categories. |
| questionnaire_json | Original structured questionnaire |
| environment_json | Enrollment viewport/screen CSS dimensions, DPR, broad browser/platform family, reduced-motion state and fullscreen state |
| trial_environment_json | Same measurements at the outcome; do not assume CSS pixels equal physical pixels or visual angle |
| practice_json | Practice-completion timestamps and configured practice counts for both tasks; practice answer details are not exported as research observations |

`participants.csv` adds `mrtd_trials`, `tod_trials`, `expected_total`, `withdrawn_at` and combined quality flags. Withdrawn participants have no questionnaire or response records. `archive.json` retains full settings, actual study code hash, package versions and schedules, plus raw payloads. Treat these as research data, keep them private, and retain original files alongside any derived analysis.

Latency reports exclude timeouts and interruptions from **answered-only** means and report their counts separately. For inferential latency analysis, use an appropriate censored-data model with the configured response deadline. Never replace missing responses with zero latency, discard low accuracy solely because it is low, or pool trials across people as independent subjects.

## Version 2 additions and changed timing

The `participant_id` remains the join key between MRTD and TOD **within one session**. A retake gets a new value; `observer_id` links self-declared repeat sessions. `session_kind` is first/repeat/different_participant; `session_index` counts the declared observer's sessions and `previous_session_id` links a declared retake. Different people sharing a computer receive separate observer groups. Existing records are assigned their original participant ID as their first observer-group ID. This does not verify a person's real identity.

For **timing_schema = 2**, `response_ms` starts at stimulus onset in both tasks and equals `onset_to_response_ms`. TOD may receive the answer during exposure; its `exposure_ms` must still cover the full configured duration. `response_phase` identifies exposure versus post_close. `post_close_response_ms` is empty for an early answer and measures closure-to-input for a later answer. A TOD timeout is approximately exposure + extra allowance from onset, not ten seconds from onset. MRTD's planned_response_ms of **0 means no deadline**, not a zero-length answer window.

`first_input_answer` and `first_input_onset_ms` preserve the earliest answer even when a subsequent interruption invalidates an unfinished exposure. The main outcome/answer and quality flags determine whether that presentation is usable. Answers are latched and cannot be changed.

`target_code_mode` identifies none (legacy), masked or readable_pilot. `size_code`, `orientation_code` and `delta_code` map masked per-trial tokens to the actual parameters in that row. A masked token is not a stable direction label. Readable diagnostic sessions carry `debug_target_code`; they are retained in raw/complete exports and excluded from clean analysis. Research configuration cannot enable readable codes.

`display_size_scale` records the display multiplier, `aperture_css_px` the aperture width, and `model_mm_to_css_px` the base mapping before the multiplier. `displayed_bar_width_css_px` and `displayed_triangle_height_css_px` record the rendered feature dimension. Nominal target dimensions and phase coordinates remain model-space quantities; changing a display multiplier does not change the physical simulator model or establish a thermal angular-resolution measurement.

On MRTD blank rows `false_positive` means an explicit resolved answer and `correct_rejection` means an explicit unresolved answer. Ordinary nonblank rows leave both fields empty. Blank trials are excluded from genuine-target resolution rates. Catch summaries include count, answered count, false reports, correct rejections, timeout count and false-positive rate among answered blanks.

Historical v1 snapshots still use the earlier timing definitions in the table above; their raw records are not rewritten. Always inspect timing_schema/response_clock before combining columns across versions. Settings save history is included in archive.json. Repeat sessions must be clustered by observer_id or analyzed separately under a declared policy.
