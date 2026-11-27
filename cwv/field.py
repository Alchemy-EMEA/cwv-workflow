"""Field data: what Google measured on real visitors (Chrome UX Report, 28-day rolling window, 75th percentile).

Two sources:
- crux (default): the CrUX API. Needs a Google Cloud API key with the "Chrome UX Report API" enabled.
  Also offers --history: up to 25 weekly 28-day windows, a ready-made trend for a site you have never measured.
- psi: the PageSpeed Insights API. Same CrUX data plus a Lighthouse lab run per URL, but slower, and Google has said
  it plans to stop including CrUX data in this API, so treat it as a fallback.

Key from the environment: CRUX_API_KEY (or GOOGLE_API_KEY) for crux, PSI_API_KEY (or GOOGLE_API_KEY) for psi.
"""
import json
import os
import ssl
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from . import store

try:
    import certifi
    _CTX = ssl.create_default_context(cafile=certifi.where())
except ImportError:  # pragma: no cover
    _CTX = ssl.create_default_context()

CRUX = "https://chromeuxreport.googleapis.com/v1/records:"
PSI = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"
FORM_FACTORS = {"mobile": "PHONE", "desktop": "DESKTOP"}
CRUX_METRICS = {"lcp_ms": "largest_contentful_paint", "cls": "cumulative_layout_shift", "inp_ms": "interaction_to_next_paint"}
PSI_METRICS = {"lcp_ms": "LARGEST_CONTENTFUL_PAINT_MS", "cls": "CUMULATIVE_LAYOUT_SHIFT_SCORE", "inp_ms": "INTERACTION_TO_NEXT_PAINT"}


def _key(*names):
    for n in names:
        if os.environ.get(n):
            return os.environ[n]
    raise SystemExit(f"Set {' or '.join(names)} in the environment.")


def _post(url, body, timeout=60):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=timeout, context=_CTX))


def _num(v):
    return None if v is None else float(v)


def crux_record(key, form_factor, url=None, origin=None):
    """p75 for LCP, CLS, INP from the CrUX API. Returns None when Google has no data for that URL or origin."""
    body = {"formFactor": FORM_FACTORS[form_factor], "metrics": list(CRUX_METRICS.values())}
    body["url" if url else "origin"] = url or origin
    try:
        rec = _post(f"{CRUX}queryRecord?key={key}", body)["record"]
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
    body = {"formFactor": FORM_FACTORS[form_factor], "metrics": list(CRUX_METRICS.values())}
    body["url" if url else "origin"] = url or origin
    try:
        rec = _post(f"{CRUX}queryHistoryRecord?key={key}", body)["record"]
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


def collect(site, urls, source="crux", workers=4):
    """Field snapshot for [(page_type, path)]. Returns the payload saved as field.json."""
    jobs = [(t, p, ff) for t, p in urls for ff in FORM_FACTORS]
    if source == "crux":
        key = _key("CRUX_API_KEY", "GOOGLE_API_KEY")

        def one(job):
            t, p, ff = job
            try:
                return {"type": t, "path": p, "form_factor": ff, "url": crux_record(key, ff, url=site.url(p))}
            except Exception as e:  # keep the run going; the error is recorded
                return {"type": t, "path": p, "form_factor": ff, "error": repr(e)[:200]}
        origin = {ff: crux_record(key, ff, origin=site.base_url) for ff in FORM_FACTORS}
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
    return {"site": site.name, "date": store.today(), "source": source, "origin": origin, "pages": rows}


def history(site, urls):
    key = _key("CRUX_API_KEY", "GOOGLE_API_KEY")
    out = {"site": site.name, "date": store.today(), "origin": {}, "pages": []}
    for ff in FORM_FACTORS:
        out["origin"][ff] = crux_history(key, ff, origin=site.base_url)
        for t, p in urls:
            out["pages"].append({"type": t, "path": p, "form_factor": ff, "series": crux_history(key, ff, url=site.url(p))})
    return out
