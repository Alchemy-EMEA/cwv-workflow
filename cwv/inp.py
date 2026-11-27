"""Lab INP diagnosis on mobile: an emulated mid-range phone (CPU slowed 4x by default) and the taps real visitors make.

Lighthouse cannot measure INP because nobody taps the page, so we tap it:
1. During load: a tap at a neutral spot every 500ms for the first seconds. Shows how long an early tap waits while
   the page starts up (frameworks hydrating, tags initialising).
2. After load: the cookie consent button (almost every new visitor taps it), then the interactions listed in the
   site config (menu, gallery arrows, filters, accordions).

Each interaction is timed with the Event Timing API and split into input delay, processing and presentation delay.
Long Animation Frames overlapping it name the scripts responsible.
"""
from . import lab
from .scoring import interactions


def _attribute(evs, loaf):
    out = []
    for e in interactions(evs):
        end = e["t"] + e["dur"]
        frames = [f for f in loaf if f["t"] < end and f["t"] + f["dur"] > e["t"] - 200]
        scripts = sorted((s for f in frames for s in f["scripts"]), key=lambda s: -s["dur"])[:5]
        out.append({**e, "scripts": scripts})
    return out


async def during_load(b, site, path, taps=18, every_ms=500, at=(0.5, 0.96)):
    ctx, pg = await lab.mobile_page(b, site)
    await pg.goto(site.url(path), wait_until="commit", timeout=120000)
    m = site.mobile
    for _ in range(taps):
        await pg.wait_for_timeout(every_ms)
        try:
            await pg.touchscreen.tap(m["width"] * at[0], m["height"] * at[1])
        except Exception:
            pass
    await pg.wait_for_timeout(2000)
    d = (await lab.frames_data(pg))[0]["data"] or {"ev": [], "loaf": []}
    await ctx.close()
    return _attribute(d["ev"], d["loaf"])


async def _locate(pg, spec):
    if "selector" in spec:
        return pg.locator(spec["selector"]).first
    return pg.get_by_role(spec.get("role", "button"), name=spec["label"]).first


async def scripted(b, site, path):
    ctx, pg = await lab.mobile_page(b, site)
    await pg.goto(site.url(path), wait_until="load", timeout=120000)
    await pg.wait_for_timeout(4000)
    steps = ([{"name": "cookie consent", "selector": site.consent_accept}] if site.consent_accept else []) + site.interactions
    log = []
    for spec in steps:
        try:
            loc = await _locate(pg, spec)
            if not await loc.count():
                log.append((spec["name"], "not found"))
                continue
            await loc.scroll_into_view_if_needed(timeout=3000)
            await pg.wait_for_timeout(500)
            box = await loc.bounding_box()
            await pg.touchscreen.tap(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            log.append((spec["name"], "tapped"))
            await pg.wait_for_timeout(1800)
            if spec.get("then") == "escape":
                await pg.keyboard.press("Escape")
                await pg.wait_for_timeout(600)
        except Exception as e:
            log.append((spec["name"], "error: " + repr(e)[:80]))
    d = (await lab.frames_data(pg))[0]["data"] or {"ev": [], "loaf": []}
    await ctx.close()
    return {"steps": log, "interactions": _attribute(d["ev"], d["loaf"]),
            "loaf_blocking_ms": sum(f["blocking"] for f in d["loaf"])}


def _script_totals(interactions_list, top=8):
    totals = {}
    for i in interactions_list:
        for s in i["scripts"]:
            k = s["src"] or s["invoker"] or "unattributed"
            totals[k] = totals.get(k, 0) + s["dur"]
    return sorted(totals.items(), key=lambda x: -x[1])[:top]


async def run(site, targets, log=print):
    out = []
    async with lab.browser() as b:
        for t, p in targets:
            early = await during_load(b, site, p)
            after = await scripted(b, site, p)
            worst = max(early + after["interactions"], key=lambda i: i["dur"], default=None)
            r = {"type": t, "path": p, "during_load": early, **after,
                 "worst_ms": worst and worst["dur"], "worst": worst,
                 "scripts": _script_totals(early + after["interactions"])}
            out.append(r)
            log(f"\n{p}  worst {r['worst_ms']}ms  steps {after['steps']}")
            for label, rows in (("during load", early), ("after load", after["interactions"])):
                for i in sorted(rows, key=lambda i: -i["dur"])[:3]:
                    top = i["scripts"][0] if i["scripts"] else None
                    log(f"  {label:11} {i['dur']:5.0f}ms at {i['t']}ms  delay {i['delay']} proc {i['proc']} pres {i['pres']}  "
                        f"{i['target']}  <- {top and (top['src'] or top['invoker'])}")
    return {"site": site.name, "cpu_slowdown": site.cpu_slowdown, "results": out}
