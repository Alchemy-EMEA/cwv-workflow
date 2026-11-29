"""Field data with the Google APIs mocked: no key or network needed."""
import io
import urllib.error
from pathlib import Path

import pytest

from cwv import config, field

EXAMPLE = Path(__file__).parent.parent / "sites" / "example.yaml"


def record(lcp, cls="0.05", inp=150):
    return {"record": {"metrics": {"largest_contentful_paint": {"percentiles": {"p75": lcp}},
                                   "cumulative_layout_shift": {"percentiles": {"p75": cls}},
                                   "interaction_to_next_paint": {"percentiles": {"p75": inp}}},
                       "collectionPeriod": {"lastDate": {"year": 2026, "month": 11, "day": 28}}}}


def not_found():
    return urllib.error.HTTPError("u", 404, "Not Found", {}, io.BytesIO(b"{}"))


@pytest.fixture
def crux(monkeypatch):
    """Fake CrUX: records every request; no tablet data for URLs; a fixed LCP per form factor."""
    calls = []
    lcp = {"PHONE": 3000, "DESKTOP": 1800, "TABLET": 2600, None: 2700}

    def post(url, body, timeout=60):
        calls.append(body)
        ff = body.get("formFactor")
        if ff == "TABLET" and "url" in body:
            raise not_found()
        return record(lcp[ff])
    monkeypatch.setattr(field, "_post", post)
    monkeypatch.setenv("CRUX_API_KEY", "test")
    return calls


def test_request_bodies_per_form_factor(crux):
    for ff in ("mobile", "desktop", "tablet", "all-devices"):
        field.crux_record("k", ff, origin="https://example.com")
    assert [b.get("formFactor") for b in crux] == ["PHONE", "DESKTOP", "TABLET", None]
    assert "formFactor" not in crux[-1]           # omitted: CrUX returns every device combined
    with pytest.raises(ValueError):
        field.crux_record("k", "watch", origin="https://example.com")


def test_collect_all_form_factors_and_missing_tablet(crux):
    s = config.load(EXAMPLE)
    p = field.collect(s, [("homepage", "/")])
    assert p["form_factors"] == ["mobile", "desktop", "tablet", "all-devices"]
    got = {r["form_factor"]: r["url"] for r in p["pages"]}
    assert got["mobile"]["lcp_ms"] == 3000 and got["desktop"]["lcp_ms"] == 1800
    assert got["all-devices"]["lcp_ms"] == 2700
    assert got["tablet"] is None                  # 404: no data for this URL, saved as null as before
    assert p["origin"]["tablet"]["lcp_ms"] == 2600
    assert not any("error" in r for r in p["pages"])


def test_collect_chosen_form_factors(crux):
    s = config.load(EXAMPLE)
    p = field.collect(s, [("homepage", "/")], form_factors=["tablet", "mobile"])
    assert p["form_factors"] == ["mobile", "tablet"] and sorted(p["origin"]) == ["mobile", "tablet"]


def test_psi_has_no_tablet_or_combined():
    assert field.form_factors_for("psi") == ["mobile", "desktop"]
    assert field.form_factors_for("psi", ["tablet"]) == []
    assert field.form_factors_for("crux", ["all-devices"]) == ["all-devices"]


def test_history_series(monkeypatch):
    def post(url, body, timeout=60):
        assert "queryHistoryRecord" in url
        if body.get("formFactor") == "TABLET":
            raise not_found()
        return {"record": {"metrics": {"largest_contentful_paint": {"percentilesTimeseries": {"p75s": [2600, 2400]}}},
                           "collectionPeriods": [{"lastDate": {"year": 2026, "month": 11, "day": d}} for d in (21, 28)]}}
    monkeypatch.setattr(field, "_post", post)
    monkeypatch.setenv("CRUX_API_KEY", "test")
    h = field.history(config.load(EXAMPLE), [("homepage", "/")])
    assert h["origin"]["tablet"] is None
    assert h["origin"]["all-devices"]["lcp_ms"] == [2600.0, 2400.0]
    assert h["origin"]["mobile"]["window_ends"] == ["2026-11-21", "2026-11-28"]


def test_post_retries_on_rate_limit(monkeypatch):
    attempts = []

    def urlopen(req, timeout, context):
        attempts.append(1)
        if len(attempts) < 3:
            raise urllib.error.HTTPError("u", 429, "Too Many Requests", {}, io.BytesIO(b"{}"))
        return io.BytesIO(b'{"ok": true}')
    monkeypatch.setattr(field.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(field.time, "sleep", lambda s: None)
    assert field._post("https://x", {}) == {"ok": True} and len(attempts) == 3
