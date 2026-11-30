"""Compare every saved field snapshot side by side: the baseline, each re-measure, and today.

Output is one table per form factor and metric: rows are pages, columns are snapshot dates, with a pass count per
column. Form factors: mobile and desktop, then tablet and all devices combined when a snapshot has data for them
(snapshots taken before those were collected, or sites with too few tablet visits, have none). Written as
Markdown (for notes and pull requests) and CSV (for spreadsheets).
"""
import csv
import io

from . import store
from .config import FORM_FACTORS
from .scoring import rate

LABELS = {"mobile": "mobile", "desktop": "desktop", "tablet": "tablet", "all-devices": "all devices"}

METRICS = {"lcp_ms": ("LCP", lambda v: f"{v / 1000:.2f}s"), "cls": ("CLS", lambda v: f"{v:.2f}"),
           "inp_ms": ("INP", lambda v: f"{v:.0f}ms")}


def matrix(site, metric, form_factor):
    snaps = store.snapshots(site, "field")
    dates = [d for d, _ in snaps]
    rows, order = {}, []
    for d, s in snaps:
        for r in s["pages"]:
            if r["form_factor"] != form_factor:
                continue
            key = (r["type"], r["path"])
            if key not in rows:
                rows[key] = {}
                order.append(key)
            rows[key][d] = (r.get("url") or {}).get(metric)
    origin = {d: ((s.get("origin") or {}).get(form_factor) or {}).get(metric) for d, s in snaps}
    return dates, order, rows, origin


def has_data(site, form_factor):
    """True if any saved snapshot has a figure for this form factor (page or whole site, any metric)."""
    for _, s in store.snapshots(site, "field"):
        if any(v is not None for v in ((s.get("origin") or {}).get(form_factor) or {}).values()):
            return True
        if any(r["form_factor"] == form_factor and r.get("url") for r in s["pages"]):
            return True
    return False


def available_form_factors(site):
    """Mobile and desktop always (as before), then tablet and all devices when any snapshot has data for them."""
    return [ff for ff in FORM_FACTORS if ff in ("mobile", "desktop") or has_data(site, ff)]


def markdown(site, metrics=("lcp_ms", "cls", "inp_ms"), form_factors=None):
    if not store.snapshots(site, "field"):
        return "No field snapshots yet. Run `cwv field` first.\n"
    out = io.StringIO()
    for ff in (form_factors or available_form_factors(site)):
        for m in metrics:
            name, fmt = METRICS[m]
            dates, order, rows, origin = matrix(site, m, ff)
            out.write(f"\n### {name}, {LABELS.get(ff, ff)} (28-day p75; a * marks a value outside 'good')\n\n")
            out.write("| Page | " + " | ".join(dates) + " |\n|---|" + "---:|" * len(dates) + "\n")
            cell = lambda v: "-" if v is None else fmt(v) + ("" if rate(m, v) == "good" else " *")
            out.write("| **Origin (whole site)** | " + " | ".join(cell(origin.get(d)) for d in dates) + " |\n")
            for key in order:
                out.write(f"| {key[1]} | " + " | ".join(cell(rows[key].get(d)) for d in dates) + " |\n")
            passing = [sum(1 for k in order if rows[k].get(d) is not None and rate(m, rows[k][d]) == "good") for d in dates]
            measured = [sum(1 for k in order if rows[k].get(d) is not None) for d in dates]
            out.write("| *Passing* | " + " | ".join(f"{p} of {n}" for p, n in zip(passing, measured)) + " |\n")
    return out.getvalue()


def to_csv(site, path):
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["form_factor", "metric", "type", "path", "date", "p75", "rating"])
        for ff in available_form_factors(site):
            for m in METRICS:
                dates, order, rows, origin = matrix(site, m, ff)
                for d in dates:
                    w.writerow([ff, m, "origin", site.base_url, d, origin.get(d), rate(m, origin.get(d))])
                for key in order:
                    for d in dates:
                        v = rows[key].get(d)
                        w.writerow([ff, m, key[0], key[1], d, v, rate(m, v)])
