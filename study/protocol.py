"""Validate editable settings and generate replayable, concealed trial schedules."""
from copy import deepcopy
import hashlib
from importlib.metadata import version
import json
import math
from pathlib import Path
import platform
import random
import tomllib

ROOT = Path(__file__).resolve().parent
RENDERER_VERSION = "atlas-study-canvas-v2"
SOURCES = {"atlas": "9664a7f215662160cd1e55d8b0abf7608cb8fac0",
           "mrtd": "8cb18b60bc1bb37906365d8dec11af06d32b3874"}


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def load_config(path=None):
    with open(path or ROOT / "config.toml", "rb") as f:
        c = tomllib.load(f)
    return prepare_config(c)


def prepare_config(settings):
    """Attach current software provenance to file or database settings."""
    c = deepcopy(settings)
    validate(c)
    c["renderer_version"] = RENDERER_VERSION
    c["simulator_source_commits"] = SOURCES
    # Hash the actual study code, not just a manually edited version label.
    sources = sorted(ROOT.glob("*.py")) + sorted((ROOT / "static").glob("*"))
    digest = hashlib.sha256()
    for source in sources:
        digest.update(str(source.relative_to(ROOT)).encode())
        digest.update(source.read_bytes())
    c["software_sha256"] = digest.hexdigest()
    c["runtime_versions"] = {"python": platform.python_version(), **{name: version(name) for name in ("fastapi", "uvicorn", "pydantic")}}
    return c


def validate(c):
    """Fail on startup instead of silently changing an invalid research protocol."""
    assert c["mode"] in ("pilot", "research")
    assert c.get("timing_schema", 1) in (1, 2), "Unsupported timing schema"
    assert c.get("target_code_mode", "masked") in ("masked", "readable_pilot"), "Unknown target code mode"
    assert c.get("target_code_mode") != "readable_pilot" or c["mode"] == "pilot", "Readable target codes are only available in pilot mode"
    for key in ("protocol_version", "title", "researcher_contact", "consent_version"):
        assert isinstance(c[key], str) and 0 < len(c[key]) <= 500, key
    assert c["seed_mode"] in ("random", "fixed")
    assert c["contrast_order"] in ("blocked", "shuffled")
    assert sorted(c["test_order"]) == ["mrtd", "tod"]
    assert len(c["contrasts_k"]) == len(set(c["contrasts_k"])) > 0
    assert all(math.isfinite(x) and 0 < x <= 100 for x in c["contrasts_k"])
    for key, low, high in [("trials_per_contrast", 1, 200), ("practice_trials", 1, 10),
                           ("break_every", 1, 200), ("fixation_ms", 200, 5000),
                           ("intertrial_ms", 100, 5000), ("aperture_css_px", 256, 600),
                           ("minimum_viewport_width", 800, 3000), ("minimum_viewport_height", 600, 2000)]:
        assert type(c[key]) is int and low <= c[key] <= high, key
    for key in ("timing_tolerance_ms", "maximum_frame_gap_ms"):
        assert 0 < c[key] < 2000
    assert type(c["fixed_seed"]) is int and 0 <= c["fixed_seed"] < 2**53
    d = c["display"]
    assert 0 <= d["noise_pct"] <= 5 and 1 <= d["noise_rate_hz"] <= 60
    assert 1 <= d["noise_width"] <= 128 and 1 <= d["noise_height"] <= 128
    assert 0 < d["background_luminance"] < 1
    assert d["reference_temp_c"] > d["background_temp_c"]
    assert 0 < d["reference_opacity_pct"] <= 100 and d["contrast_scale_c"] > 0
    for test in ("mrtd", "tod"):
        t = c[test]
        assert .05 <= t.get("display_size_scale", 1.) <= 3, "Display size scale must be 0.05–3"
        assert (test == "mrtd" and t["response_ms"] == 0) or 500 <= t["response_ms"] <= 120000
        assert 10 <= t["aperture_diameter_mm"] <= 200
        allowed = {"vertical", "horizontal"} if test == "mrtd" else {"up", "right", "down", "left"}
        assert t["orientations"] and set(t["orientations"]) <= allowed
        assert len(t["orientations"]) == len(set(t["orientations"]))
    assert 0 <= c["mrtd"]["blank_trials_per_contrast"] < c["trials_per_contrast"]
    assert type(c["mrtd"]["blank_trials_per_contrast"]) is int
    assert c["mrtd"]["collimator_focal_length_mm"] > 0
    assert c["mrtd"]["bar_widths_in"] and all(0 < x * 25.4 * 7 * math.sqrt(2) * c["mrtd"].get("display_size_scale", 1.) < c["mrtd"]["aperture_diameter_mm"] - 1 for x in c["mrtd"]["bar_widths_in"]), "Four-bar corners clip the aperture"
    assert 200 <= c["tod"]["exposure_ms"] <= 10000
    assert c["tod"]["triangle_heights_mm"] and all(0 < x < c["tod"]["aperture_diameter_mm"] for x in c["tod"]["triangle_heights_mm"])
    assert 0 <= c["tod"]["phase_height_fraction"] <= 1
    for phase in c["tod"]["phases"]:
        assert len(phase) == 2 and all(x in (-1, 0, 1) for x in phase)
    assert c["tod"]["phases"]
    # Reject phase/size combinations that would clip a triangle and change the visual task.
    for height in c["tod"]["triangle_heights_mm"]:
        for px, py in c["tod"]["phases"]:
            for direction in c["tod"]["orientations"]:
                angle = {"up": 0, "right": 90, "down": 180, "left": 270}[direction]
                for vertex in range(3):
                    radians = math.radians(angle + 120 * vertex)
                    x = px * height * c["tod"]["phase_height_fraction"] + 2 * height / 3 * math.sin(radians)
                    y = py * height * c["tod"]["phase_height_fraction"] + 2 * height / 3 * math.cos(radians)
                    assert math.hypot(x, y) * c["tod"].get("display_size_scale", 1.) < c["tod"]["aperture_diameter_mm"] / 2 - .5, "TOD target clips aperture; reduce phase or size"


def config_id(c):
    return hashlib.sha256(canonical(c).encode()).hexdigest()


def stream(seed, label):
    # Named streams keep noise, schedule and practice independent and replayable.
    return random.Random(int.from_bytes(hashlib.sha256(f"{seed}:{label}".encode()).digest(), "big"))


def schedule(c, seed):
    result = []
    for test in c["test_order"]:
        rng, noise = stream(seed, test), stream(seed, test + ":noise")
        t = c[test]
        sizes = t["bar_widths_in"] if test == "mrtd" else t["triangle_heights_mm"]
        rows = []
        for block, delta in enumerate(c["contrasts_k"], 1):
            # Sizes are approximately balanced per contrast; orientations/phase are IID draws.
            # Shuffle the size list first so excess draws do not always favor the largest size.
            shuffled = list(sizes)
            rng.shuffle(shuffled)
            blanks = t["blank_trials_per_contrast"] if test == "mrtd" else 0
            real_count = c["trials_per_contrast"] - blanks
            # Balance real targets separately so a blank never removes a unique bar size.
            pool = (shuffled * math.ceil(real_count / len(sizes)))[:real_count]
            rng.shuffle(pool)
            for j, size in enumerate(pool + [0] * blanks):
                blank = j >= real_count
                rows.append(dict(test=test, contrast_block=block, delta_k=delta,
                                 orientation="none" if blank else rng.choice(t["orientations"]), size=size,
                                 phase=rng.choice(t["phases"]) if test == "tod" else [0, 0],
                                 blank=blank, noise_seed=noise.getrandbits(32)))
        # Shuffle each block to conceal catch positions without changing contrast order.
        n = c["trials_per_contrast"]
        rows = sum([rng.sample(rows[i:i+n], len(rows[i:i+n])) for i in range(0, len(rows), n)], [])
        if c["contrast_order"] == "shuffled":
            rng.shuffle(rows)
        for index, row in enumerate(rows, 1):
            row["test_trial"] = index
            row["trial_id"] = f"{test}-{index:03d}"
        result.extend(rows)
    return result


def target_codes(seed, row):
    """Per-trial opaque tokens; no stable orientation label a participant can learn."""
    values = {"size": row["size"], "orientation": row["orientation"], "delta": row["delta_k"]}
    return {key: hashlib.sha256(f"{seed}:{row['trial_id']}:{key}:{value}".encode()).hexdigest()[:6].upper()
            for key, value in values.items()}


def display_geometry(c, row):
    """Record the rendered geometry explicitly, separately from model target sizes."""
    t = c[row["test"]]
    scale = t.get("display_size_scale", 1.)
    px_per_mm = c["aperture_css_px"] / t["aperture_diameter_mm"]
    feature = row["size"] * (25.4 if row["test"] == "mrtd" else 1) * scale * px_per_mm
    return dict(display_size_scale=scale, aperture_css_px=c["aperture_css_px"],
                model_mm_to_css_px=px_per_mm,
                displayed_bar_width_css_px=feature if row["test"] == "mrtd" and not row["blank"] else None,
                displayed_triangle_height_css_px=feature if row["test"] == "tod" else None)


def stimulus(c, row):
    """Only the active stimulus goes to the browser, never the upcoming schedule."""
    d = c["display"]
    fraction = row["delta_k"] / (d["reference_temp_c"] - d["background_temp_c"])
    ref = d["reference_opacity_pct"] / 100
    opacity = (ref * (1.2 * fraction - .6 * min(max(fraction - 1/3, 0), 1/3)) if fraction <= 1
               else ref + (1-ref) * -math.expm1(-(row["delta_k"] + d["background_temp_c"] - d["reference_temp_c"]) / d["contrast_scale_c"]))
    return {**deepcopy(row), "opacity": opacity, "display": d, "settings": c[row["test"]],
            "aperture_css_px": c["aperture_css_px"], "fixation_ms": c["fixation_ms"],
            "timing_schema": c.get("timing_schema", 1), "target_code_mode": c.get("target_code_mode", "masked"),
            "geometry": display_geometry(c, row)}
