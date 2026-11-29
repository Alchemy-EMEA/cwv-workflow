"""Sweep: find every page type on the site, sample a few of each, and pull their field data.

The pages you list in the config are the ones you know about. The sweep finds the ones you don't: it opens each seed
page in Chrome (many sites refuse plain HTTP clients), collects same-site links, groups them into page types (your
classify rules, else the first path segment) and keeps a sample per type. Then it asks Google which of them fail.
Most low-traffic URLs have no data of their own; the ones that do show you which templates are failing.
"""
import random

from . import field, lab


async def discover(site, log=print):
    found = {}
    async with lab.browser() as b:
        for seed in site.sweep_seeds:
            ctx, pg = await lab.desktop_page(b, site, (1440, 900))
            try:
                await pg.goto(site.url(seed), wait_until="load", timeout=90000)
                await pg.wait_for_timeout(2500)
                links = await pg.eval_on_selector_all(
                    "a[href]", "els => [...new Set(els.map(e => e.href.split('#')[0].split('?')[0]))]")
            except Exception as e:
                log(f"seed {seed}: {e!r}"[:160])
                links = []
            await ctx.close()
            for link in links:
                if not link.startswith(site.base_url):
                    continue
                path = link[len(site.base_url):].rstrip("/") or "/"
                found.setdefault(site.type_of(path), set()).add(path)
    return {t: sorted(p) for t, p in found.items()}


def sample(discovered, per_type, seed=1):
    rng = random.Random(seed)   # fixed seed: the same sample next time, so sweeps compare like for like
    out = []
    for t, paths in sorted(discovered.items()):
        pick = paths if len(paths) <= per_type else sorted(rng.sample(paths, per_type))
        out += [(t, p) for p in pick]
    return out


def summarise(field_payload):
    """Per page type and form factor: pages with their own data, and how many fail each metric."""
    from .scoring import rate
    by = {}
    for r in field_payload["pages"]:
        u = r.get("url")
        k = (r["type"], r["form_factor"])
        row = by.setdefault(k, {"type": r["type"], "form_factor": r["form_factor"], "sampled": 0, "with_data": 0,
                                "fail": {"lcp_ms": 0, "cls": 0, "inp_ms": 0}, "worst": {}})
        row["sampled"] += 1
        if not u:
            continue
        row["with_data"] += 1
        for m in ("lcp_ms", "cls", "inp_ms"):
            v = u.get(m)
            if v is not None and rate(m, v) != "good":
                row["fail"][m] += 1
            if v is not None and v > row["worst"].get(m, (-1, ""))[0]:
                row["worst"][m] = (v, r["path"])
    return sorted(by.values(), key=lambda r: (r["form_factor"], r["type"]))


async def run(site, source="crux", log=print, form_factors=None):
    discovered = await discover(site, log)
    picks = sample(discovered, site.sweep_per_type)
    log(f"{sum(len(v) for v in discovered.values())} links in {len(discovered)} page types; sampling {len(picks)}")
    payload = field.collect(site, picks, source=source, form_factors=form_factors)
    payload["discovered"] = discovered
    payload["summary"] = summarise(payload)
    return payload
