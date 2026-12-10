"""Validated settings edits preserve the commented TOML and apply atomically."""
import json
import os
from pathlib import Path
import re
import tempfile
import tomllib

from .protocol import validate


def editable(path):
    with Path(path).open("rb") as file:
        return tomllib.load(file)


def trailing_comment(text):
    quoted, escaped = False, False
    for index, char in enumerate(text):
        if char == '"' and not escaped:
            quoted = not quoted
        if char == "#" and not quoted:
            return " " + text[index:]
        escaped = char == "\\" and not escaped
    return ""


def validate_settings(original, candidate):
    """Use the same editable fields and validation for SQLite and PostgreSQL."""
    if set(candidate) != set(original):
        raise ValueError("Settings must contain exactly the editable configuration fields")
    for key, value in original.items():
        if isinstance(value, dict) and (not isinstance(candidate[key], dict) or set(candidate[key]) != set(value)):
            raise ValueError(f"Unknown or missing settings in {key}")
    validate(candidate)


def write_settings(path, candidate):
    """Only known fields can be changed; keep explanations and colour strings intact."""
    path = Path(path)
    validate_settings(editable(path), candidate)
    section = None
    lines = []
    for line in path.read_text().splitlines():
        table = re.fullmatch(r"\s*\[(\w+)\]\s*", line)
        if table:
            section = table[1]
        assignment = re.match(r"^(\s*)(\w+)\s*=\s*(.*)$", line)
        if assignment:
            values = candidate[section] if section else candidate
            value = json.dumps(values[assignment[2]], ensure_ascii=False, allow_nan=False)
            line = f"{assignment[1]}{assignment[2]} = {value}{trailing_comment(assignment[3])}"
        lines.append(line)
    output = "\n".join(lines) + "\n"
    if tomllib.loads(output) != candidate:
        raise ValueError("Settings could not be represented safely as TOML")
    fd, temporary = tempfile.mkstemp(prefix=".study-settings-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as file:
            file.write(output)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
