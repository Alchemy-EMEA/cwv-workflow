"""Field data: what Google measured on real visitors (Chrome UX Report, 28-day rolling window, 75th percentile).

Two sources:
- crux (default): the CrUX API. Needs a Google Cloud API key with the "Chrome UX Report API" enabled.
  Also offers --history: up to 25 weekly 28-day windows, a ready-made trend for a site you have never measured.
- psi: the PageSpeed Insights API. Same CrUX data plus a Lighthouse lab run per URL, but slower, and Google has said
  it plans to stop including CrUX data in this API, so treat it as a fallback.

Form factors: phone ("mobile"), desktop, tablet and "all-devices" (CrUX's figure for every device combined, the one
Search Console shows when you don't split by device). PSI only offers mobile and desktop. Low-traffic URLs often have
no tablet data; a URL or origin with no data for a form factor is saved as null, as before.

Key from the environment: CRUX_API_KEY (or GOOGLE_API_KEY) for crux, PSI_API_KEY (or GOOGLE_API_KEY) for psi.
"""
import json
import os
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from . import store
from .config import FORM_FACTORS as ALL_FORM_FACTORS

try:
    import certifi
    _CTX = ssl.create_default_context(cafile=certifi.where())
except ImportError:  # pragma: no cover
    _CTX = ssl.create_default_context()

CRUX = "https://chromeuxreport.googleapis.com/v1/records:"
PSI = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"
# Our name -> CrUX formFactor. None means omit formFactor: CrUX then returns all devices combined.
FORM_FACTORS = {"mobile": "PHONE", "desktop": "DESKTOP", "tablet": "TABLET", "all-devices": None}
PSI_FORM_FACTORS = ("mobile", "desktop")   # PSI's "strategy"; it has no tablet or combined figure
CRUX_METRICS = {"lcp_ms": "largest_contentful_paint", "cls": "cumulative_layout_shift", "inp_ms": "interaction_to_next_paint"}
PSI_METRICS = {"lcp_ms": "LARGEST_CONTENTFUL_PAINT_MS", "cls": "CUMULATIVE_LAYOUT_SHIFT_SCORE", "inp_ms": "INTERACTION_TO_NEXT_PAINT"}


def _key(*names):
    for n in names:
        if os.environ.get(n):
            return os.environ[n]
    raise SystemExit(f"Set {' or '.join(names)} in the environment.")


def _post(url, body, timeout=60, retries=4):
    """POST JSON. Retries on 429 (the CrUX API allows 150 queries a minute) with a growing wait."""
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    for attempt in range(retries + 1):
        try:
            return json.load(urllib.request.urlopen(req, timeout=timeout, context=_CTX))
        except urllib.error.HTTPError as e:
            if e.code != 429 or attempt == retries:
                raise
            time.sleep(5 * 2 ** attempt)


def _body(form_factor, url=None, origin=None):
    if form_factor not in FORM_FACTORS:
        raise ValueError(f"form factor {form_factor!r}: use one of {', '.join(FORM_FACTORS)}")
    body = {"metrics": list(CRUX_METRICS.values())}
    if FORM_FACTORS[form_factor]:
        body["formFactor"] = FORM_FACTORS[form_factor]
    body["url" if url else "origin"] = url or origin
    return body


def _num(v):
    return None if v is None else float(v)


def crux_record(key, form_factor, url=None, origin=None):
    """p75 for LCP, CLS, INP from the CrUX API. Returns None when Google has no data for that URL or origin."""
    try:
        rec = _post(f"{CRUX}queryRecord?key={key}", _body(form_factor, url, origin))["record"]
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
    m = rec.get("metrics", {})
    p75 = lambda k: _num(m.get(CRUX_METRICS[k], {}).get("percentiles", {}).get("p75"))
    return {"lcp_ms": p75("lcp_ms"), "cls": p75("cls"), "inp_ms": p75("inp_ms"),
            "period": rec.get("collectionPeriod")}


def crux_history(key, form_factor, url=None, origin=None):
    """Weekly p75 series (one point per 28-day window, up to 25) from the CrUX History API."""
    try:
        rec = _post(f"{CRUX}queryHistoryRecord?key={key}", _body(form_factor, url, origin))["record"]
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
    m = rec.get("metrics", {})
    series = {k: [_num(x) for x in m.get(v, {}).get("percentilesTimeseries", {}).get("p75s", [])]
              for k, v in CRUX_METRICS.items()}
    ends = [p["lastDate"] for p in rec.get("collectionPeriods", [])]
    return {"window_ends": [f"{d['year']}-{d['month']:02d}-{d['day']:02d}" for d in ends], **series}


def psi_record(key, form_factor, url):
    """URL-level and origin p75 from PageSpeed Insights, plus headline lab figures from its Lighthouse run."""
    q = urllib.parse.urlencode({"url": url, "strategy": form_factor, "category": "performance", "key": key})
    d = json.load(urllib.request.urlopen(f"{PSI}?{q}", timeout=180, context=_CTX))

    def metrics(le):
        if not le or "metrics" not in le:
            return None
        g = lambda k: le["metrics"].get(PSI_METRICS[k], {}).get("percentile")
        cls = g("cls")
        return {"lcp_ms": _num(g("lcp_ms")), "cls": None if cls is None else cls / 100, "inp_ms": _num(g("inp_ms"))}

    le = d.get("loadingExperience") or {}
    own = None if le.get("origin_fallback") else metrics(le)   # PSI falls back to origin data when a URL has none
    lr = d.get("lighthouseResult", {})
    audits = lr.get("audits", {})
    nv = lambda a: audits.get(a, {}).get("numericValue")
    # PSI doesn't report its network throttling settings, so keep what it does report about the run: the Lighthouse
    # version and the test machine's speed score (benchmarkIndex). Both vary between runs and affect lab figures.
    return {"url": own, "origin": metrics(d.get("originLoadingExperience")),
            "lab": {"lcp_ms": nv("largest-contentful-paint"), "cls": nv("cumulative-layout-shift"),
                    "tbt_ms": nv("total-blocking-time"), "lighthouse_version": lr.get("lighthouseVersion"),
                    "benchmark_index": (lr.get("environment") or {}).get("benchmarkIndex"),
                    "fetch_time": lr.get("fetchTime")}}


def form_factors_for(source, form_factors=None):
    """The form factors to request, in report order. PSI drops tablet and all-devices, which it doesn't offer."""
    wanted = [ff for ff in ALL_FORM_FACTORS if ff in (form_factors or ALL_FORM_FACTORS)]
    return [ff for ff in wanted if ff in PSI_FORM_FACTORS] if source == "psi" else wanted


def collect(site, urls, source="crux", workers=4, form_factors=None):
    """Field snapshot for [(page_type, path)]. Returns the payload saved as field.json.
    form_factors: any of mobile, desktop, tablet, all-devices (default all four; PSI: mobile and desktop only)."""
    ffs = form_factors_for(source, form_factors)
    jobs = [(t, p, ff) for t, p in urls for ff in ffs]
    if source == "crux":
        key = _key("CRUX_API_KEY", "GOOGLE_API_KEY")

        def one(job):
            t, p, ff = job
            try:
                return {"type": t, "path": p, "form_factor": ff, "url": crux_record(key, ff, url=site.url(p))}
            except Exception as e:  # keep the run going; the error is recorded
                return {"type": t, "path": p, "form_factor": ff, "error": repr(e)[:200]}
        origin = {ff: crux_record(key, ff, origin=site.base_url) for ff in ffs}
    else:
        key = _key("PSI_API_KEY", "GOOGLE_API_KEY")

        def one(job):
            t, p, ff = job
            for _ in range(3):
                try:
                    r = psi_record(key, ff, site.url(p))
                    return {"type": t, "path": p, "form_factor": ff, "url": r["url"], "lab": r["lab"], "_origin": r["origin"]}
                except Exception as e:
                    err = repr(e)[:200]
            return {"type": t, "path": p, "form_factor": ff, "error": err}
        origin = {}
    with ThreadPoolExecutor(workers) as ex:
        rows = list(ex.map(one, jobs))
    for r in rows:   # PSI returns the origin with every URL; keep one copy
        o = r.pop("_origin", None)
        if o and r["form_factor"] not in origin:
            origin[r["form_factor"]] = o
    skipped = [ff for ff in (form_factors or ALL_FORM_FACTORS) if ff not in ffs]
    return {"site": site.name, "date": store.today(), "source": source, "form_factors": ffs,
            **({"skipped_form_factors": skipped} if skipped else {}), "origin": origin, "pages": rows}


def history(site, urls, form_factors=None):
    key = _key("CRUX_API_KEY", "GOOGLE_API_KEY")
    ffs = form_factors_for("crux", form_factors)
    out = {"site": site.name, "date": store.today(), "form_factors": ffs, "origin": {}, "pages": []}
    for ff in ffs:
        out["origin"][ff] = crux_history(key, ff, origin=site.base_url)
        for t, p in urls:
            out["pages"].append({"type": t, "path": p, "form_factor": ff, "series": crux_history(key, ff, url=site.url(p))})
    return out
