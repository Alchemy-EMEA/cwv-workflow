"""Dated snapshots on disk: <data_dir>/<YYYY-MM-DD>/<kind>.json. Each run of a command writes one file."""
import datetime
import json
from pathlib import Path


def today():
    return datetime.date.today().isoformat()


def save(site, kind, payload, date=None):
    d = Path(site.data_dir) / (date or today())
    d.mkdir(parents=True, exist_ok=True)
    out = d / f"{kind}.json"
    out.write_text(json.dumps(payload, indent=1, ensure_ascii=False))
    return out


def snapshots(site, kind):
    """[(date, payload)] for every saved snapshot of a kind, oldest first."""
    root = Path(site.data_dir)
    if not root.exists():
        return []
    return [(f.parent.name, json.loads(f.read_text())) for f in sorted(root.glob(f"*/{kind}.json"))]


def latest(site, kind):
    s = snapshots(site, kind)
    return s[-1] if s else (None, None)


def save_merged(site, kind, payload, key, date=None):
    """Save a lab payload, keeping same-day results for other pages: a result with the same key replaces the old one.
    Lets you run `cwv cls --type homepage` then `--type listing` and keep both."""
    d = Path(site.data_dir) / (date or today())
    f = d / f"{kind}.json"
    if f.exists():
        old = json.loads(f.read_text())
        new_keys = {key(r) for r in payload["results"]}
        payload["results"] = [r for r in old.get("results", []) if key(r) not in new_keys] + payload["results"]
    return save(site, kind, payload, date)
