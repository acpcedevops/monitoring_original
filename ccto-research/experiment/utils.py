import hashlib
import json
import os
import statistics
from datetime import datetime, timezone
from pathlib import Path


def utc_now():
    return datetime.now(timezone.utc)


def utc_iso(value=None):
    if value is None:
        value = utc_now()
    if isinstance(value, (int, float)):
        value = datetime.fromtimestamp(value, timezone.utc)
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    return str(value)


def parse_iso(value):
    if not value:
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, timezone.utc)
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def to_unix_ms(value):
    parsed = parse_iso(value)
    return int(parsed.timestamp() * 1000) if parsed else None


def ensure_dir(path):
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    return path


def write_text(path, text):
    path = Path(path)
    ensure_dir(path.parent)
    path.write_text(str(text), encoding="utf-8")
    return path


def write_json(path, value):
    return write_text(path, json.dumps(value, indent=2, sort_keys=True) + "\n")


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_text(text):
    return hashlib.sha256(str(text).encode("utf-8")).hexdigest()


def write_csv(path, fieldnames, rows):
    import csv

    path = Path(path)
    ensure_dir(path.parent)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({name: row.get(name, "") for name in fieldnames})
    return path


def append_csv(path, fieldnames, rows):
    import csv

    path = Path(path)
    ensure_dir(path.parent)
    exists = path.exists() and path.stat().st_size > 0
    with path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        if not exists:
            writer.writeheader()
        for row in rows:
            writer.writerow({name: row.get(name, "") for name in fieldnames})
    return path


def percentile(values, percent):
    data = sorted(float(value) for value in values if value is not None)
    if not data:
        return ""
    if len(data) == 1:
        return round(data[0], 6)
    position = (len(data) - 1) * percent / 100.0
    lower = int(position)
    upper = min(lower + 1, len(data) - 1)
    weight = position - lower
    result = data[lower] * (1 - weight) + data[upper] * weight
    return round(result, 6)


def mean(values):
    data = [float(value) for value in values if value is not None]
    return round(statistics.fmean(data), 6) if data else ""


def safe_float(value, default=""):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def safe_int(value, default=""):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def env_without_secrets():
    hidden = {"PASSWORD", "TOKEN", "SECRET", "KEY", "CREDENTIAL"}
    result = {}
    for name, value in os.environ.items():
        if any(part in name.upper() for part in hidden):
            continue
        if name.startswith("AWS_") and name not in {"AWS_REGION", "AWS_DEFAULT_REGION"}:
            continue
        result[name] = value
    return result
