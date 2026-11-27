"""Pure scoring helpers, kept free of browser and network code so they can be unit tested.

Thresholds and definitions follow web.dev (articles/lcp, articles/cls, articles/inp), assessed at the 75th percentile.
"""

THRESHOLDS = {
    # metric: (good_max, needs_improvement_max); above the second value is "poor"
    "lcp_ms": (2500, 4000),
    "cls": (0.1, 0.25),
    "inp_ms": (200, 500),
}


def rate(metric, value):
    """'good' | 'needs-improvement' | 'poor' | None for a p75 value."""
    if value is None:
        return None
    good, ni = THRESHOLDS[metric]
    if value <= good:
        return "good"
    return "needs-improvement" if value <= ni else "poor"


def session_windows(shifts, gap_ms=1000, cap_ms=5000):
    """Group layout shifts into CLS session windows.

    A window keeps growing while each shift is less than `gap_ms` after the previous one and the window has lasted
    less than `cap_ms`. Shifts with had_recent_input (within 500ms of a tap, click or key press) are excluded, as
    Chrome does. Returns windows sorted largest first; CLS is the first window's score.

    Each shift is a dict with at least t (ms) and v (score); `input` marks hadRecentInput.
    """
    windows, cur = [], None
    for s in sorted((s for s in shifts if not s.get("input")), key=lambda s: s["t"]):
        if cur and s["t"] - cur["last"] < gap_ms and s["t"] - cur["start"] < cap_ms:
            cur["score"] += s["v"]
            cur["last"] = s["t"]
            cur["shifts"].append(s)
        else:
            cur = {"start": s["t"], "last": s["t"], "score": s["v"], "shifts": [s]}
            windows.append(cur)
    for w in windows:
        w["score"] = round(w["score"], 4)
    return sorted(windows, key=lambda w: -w["score"])


def cls_score(shifts):
    w = session_windows(shifts)
    return w[0]["score"] if w else 0.0


def interactions(events):
    """Collapse Event Timing entries into interactions (one per interactionId, longest entry wins), in time order.

    Each event: id, name, t, dur, delay, proc, pres, target. INP for a visit is roughly the worst interaction
    (Chrome ignores one outlier per 50 interactions; lab visits rarely reach that).
    """
    best = {}
    for e in events:
        if not e.get("id"):
            continue
        if e["id"] not in best or e["dur"] > best[e["id"]]["dur"]:
            best[e["id"]] = e
    return sorted(best.values(), key=lambda e: e["t"])


def lcp_phases(ttfb, lcp, resource_start=None, resource_end=None):
    """Split LCP into the four web.dev phases. Text LCP (no resource) puts everything after TTFB in render delay."""
    if resource_start is None or resource_end is None:
        return {"ttfb": round(ttfb), "load_delay": 0, "load_duration": 0, "render_delay": round(max(0, lcp - ttfb))}
    start = max(resource_start, ttfb)
    end = max(resource_end, start)
    return {
        "ttfb": round(ttfb),
        "load_delay": round(start - ttfb),
        "load_duration": round(end - start),
        "render_delay": round(max(0, lcp - end)),
    }
