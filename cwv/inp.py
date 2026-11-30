"""Lab INP diagnosis on phones, tablets and desktops, with the taps, clicks and key presses real visitors make.

Lighthouse cannot measure INP because nobody interacts with the page, so we do:
1. During load: a tap (phone, tablet) or mouse click (desktop) at a neutral spot every 500ms for the first seconds.
   Shows how long an early interaction waits while the page starts up (frameworks hydrating, tags initialising).
2. After load: the cookie consent button (almost every new visitor presses it), then the interactions listed in the
   site config (menu, gallery arrows, filters, accordions): tapped on phones and tablets, clicked on desktop. Desktop
   then repeats the configured interactions from the keyboard (focus, then Enter, or the step's `key`), because
   keyboard handlers often run different code from click handlers.

Each device has its own CPU slowdown (default 4x phone, 2x tablet, none on desktop; set per device in the site config),
since INP depends on how fast the visitor's processor is. By default each device runs at its first configured size;
`--sizes all` runs every size.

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


async def _press(pg, dev, x, y):
    """A tap on a touch device, a mouse click on desktop."""
    if dev.touch:
        await pg.touchscreen.tap(x, y)
    else:
        await pg.mouse.click(x, y)


def _device(site, device):
    return site.device("mobile") if device is None else site.device(device) if isinstance(device, str) else device


async def during_load(b, site, path, device=None, taps=18, every_ms=500, at=(0.5, 0.96)):
    dev = _device(site, device)
    ctx, pg = await lab.device_page(b, site, dev)
    await pg.goto(site.url(path), wait_until="commit", timeout=120000)
    for _ in range(taps):
        await pg.wait_for_timeout(every_ms)
        try:
            await _press(pg, dev, dev.width * at[0], dev.height * at[1])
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


async def _step(pg, dev, spec, log, keyboard=False):
    name = spec["name"] + (" (keyboard)" if keyboard else "")
    try:
        loc = await _locate(pg, spec)
        if not await loc.count():
            log.append((name, "not found"))
            return
        if not await loc.is_visible():   # e.g. a phone menu button on desktop, or a desktop dropdown on a phone
            log.append((name, "hidden at this size"))
            return
        await loc.scroll_into_view_if_needed(timeout=3000)
        await pg.wait_for_timeout(500)
        if keyboard:
            key = spec.get("key", "Enter")
            await loc.focus(timeout=3000)
            await pg.keyboard.press(key)
            log.append((name, f"pressed {key}"))
        else:
            box = await loc.bounding_box()
            await _press(pg, dev, box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            log.append((name, "tapped" if dev.touch else "clicked"))
        await pg.wait_for_timeout(1800)
        if spec.get("then") == "escape":
            await pg.keyboard.press("Escape")
            await pg.wait_for_timeout(600)
    except Exception as e:
        log.append((name, "error: " + repr(e)[:80]))


async def scripted(b, site, path, device=None):
    dev = _device(site, device)
    ctx, pg = await lab.device_page(b, site, dev)
    await pg.goto(site.url(path), wait_until="load", timeout=120000)
    await pg.wait_for_timeout(4000)
    steps = ([{"name": "cookie consent", "selector": site.consent_accept}] if site.consent_accept else []) + site.interactions
    log = []
    for spec in steps:
        await _step(pg, dev, spec, log)
    if not dev.touch:   # desktop visitors also use the keyboard; the consent banner has gone by now
        for spec in site.interactions:
            await _step(pg, dev, spec, log, keyboard=True)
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


async def run(site, targets, devices=None, log=print):
    """devices: Device objects, kind names or (w, h) sizes (see Site.resolve_devices); default the first size of each
    device (a phone, a tablet and a desktop)."""
    devices = site.resolve_devices(devices, sizes="first")
    out, errors = [], []
    async with lab.browser() as b:
        for t, p in targets:
            for dev in devices:
                try:
                    early = await during_load(b, site, p, dev)
                    after = await scripted(b, site, p, dev)
                except Exception as e:   # one failed visit shouldn't lose the rest of the run
                    errors.append({"path": p, "device": dev.kind, "viewport": dev.viewport, "error": repr(e)[:200]})
                    log(f"\n{p}  {dev.name}  error {errors[-1]['error']}")
                    continue
                worst = max(early + after["interactions"], key=lambda i: i["dur"], default=None)
                r = {"type": t, "path": p, "device": dev.kind, "viewport": dev.viewport,
                     "input": "touch" if dev.touch else "mouse and keyboard", "cpu_slowdown": dev.cpu_slowdown,
                     "during_load": early, **after, "worst_ms": worst and worst["dur"], "worst": worst,
                     "scripts": _script_totals(early + after["interactions"])}
                out.append(r)
                _log_result(r, early, after, log)
    return {"site": site.name, "cpu_slowdown": site.cpu_slowdown,
            "cpu_slowdown_by_device": {k: site.device(k).cpu_slowdown for k in sorted({d.kind for d in devices})},
            "devices": [d.name for d in devices], "results": out, "errors": errors}


def device_of(r):
    """Rows saved before tablets and desktops were tested have no device: they were the phone."""
    return r.get("device", "mobile")


def key(r):
    """Same-day merge key. Older rows (one phone run per page) have no device or viewport."""
    return r["path"], device_of(r), r.get("viewport")


def _log_result(r, early, after, log):
    log(f"\n{r['path']}  {r['device']} {r['viewport']} (CPU {r['cpu_slowdown']}x)  worst {r['worst_ms']}ms  "
        f"steps {after['steps']}")
    for label, rows in (("during load", early), ("after load", after["interactions"])):
        for i in sorted(rows, key=lambda i: -i["dur"])[:3]:
            top = i["scripts"][0] if i["scripts"] else None
            log(f"  {label:11} {i['dur']:5.0f}ms at {i['t']}ms  delay {i['delay']} proc {i['proc']} pres {i['pres']}  "
                f"{i['target']}  <- {top and (top['src'] or top['invoker'])}")
