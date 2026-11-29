"""Lab CLS diagnosis on phones, tablets and desktops: a realistic visit at several common screen sizes, scored as
Google scores it.

Why this shape:
- Screen size matters. A late element that pushes text down can score 0.2 on a 1366x768 laptop and 0.02 on a
  1920x1080 monitor, so testing one size can miss the problem. Phones and tablets get their own layout (and often their
  own banners, sticky bars and ad slots), so they are tested too, with touch, a phone or tablet user agent and the
  device's CPU slowdown.
- Google's field data counts layout shifts inside iframes (video players, widgets), but a page's own JavaScript
  cannot see them. Our observers run inside every frame, so iframe shifts are reported separately.
- CLS is the worst session window (shifts under 1s apart, window capped at 5s), not the sum of every shift.
- Scrolling is not "recent input", so shifts during scroll count; we scroll down and back (mouse wheel on desktop,
  finger swipes on phones and tablets).

Each visit: fresh context, load, idle, optional cookie consent (clicked or tapped), scroll down and back, idle
(catches carousels).
"""
from . import lab
from .scoring import session_windows


async def visit(b, site, path, device, consent=True, idle_ms=6000):
    """device: a Device, or a (w, h) desktop viewport as before."""
    dev = device if hasattr(device, "kind") else site.device("desktop", device[0], device[1])
    ctx, pg = await lab.device_page(b, site, dev)
    await pg.goto(site.url(path), wait_until="load", timeout=120000)
    await pg.wait_for_timeout(idle_ms)
    if consent and site.consent_accept:
        try:
            await lab.click_if_visible(pg, site.consent_accept, tap=dev.touch)
        except Exception:
            pass
        await pg.wait_for_timeout(1500)
    await lab.scroll_through(pg, touch=dev.touch)
    await pg.wait_for_timeout(idle_ms)
    frames = await lab.frames_data(pg)
    await ctx.close()
    main = next(f for f in frames if f["main"])
    main_shifts = (main["data"] or {}).get("ls", [])
    iframe_rows = []
    for f in frames:
        if f["main"] or not f["data"] or not f["data"].get("ls"):
            continue
        w = session_windows(f["data"]["ls"])
        iframe_rows.append({"url": f["url"], "box": f["box"], "cls_in_frame": w[0]["score"] if w else 0, "shifts": f["data"]["ls"]})
    # Approximate page CLS with iframe shifts merged into one timeline. Chrome's own weighting of subframe shifts is
    # not exposed, so treat the combined figure as an estimate and compare it with field data.
    combined = session_windows(main_shifts + [dict(s, frame=r["url"]) for r in iframe_rows for s in r["shifts"]])
    main_w = session_windows(main_shifts)
    return {"path": path, "device": dev.kind, "viewport": dev.viewport, "cpu_slowdown": dev.cpu_slowdown,
            "cls_page": main_w[0]["score"] if main_w else 0.0,
            "cls_with_iframes": combined[0]["score"] if combined else 0.0,
            "worst_window": combined[0] if combined else None, "iframes": iframe_rows, "shifts": main_shifts}


async def run(site, targets, devices=None, runs=1, log=print):
    """devices: Device objects, kind names or (w, h) sizes (see Site.resolve_devices); default every configured size
    of every device. Older callers passed desktop (w, h) viewports here, which still works."""
    devices = site.resolve_devices(devices)
    out, errors = [], []
    async with lab.browser() as b:
        for t, p in targets:
            for dev in devices:
                for i in range(runs):
                    try:
                        r = await visit(b, site, p, dev)
                    except Exception as e:   # one failed visit shouldn't lose the rest of the run
                        errors.append({"path": p, "device": dev.kind, "viewport": dev.viewport, "run": i + 1,
                                       "error": repr(e)[:200]})
                        log(f"{p[:50]:50} {dev.name:17} error {errors[-1]['error']}")
                        continue
                    r.update(type=t, run=i + 1)
                    out.append(r)
                    ww = r["worst_window"]
                    parts = "; ".join(f"{s['v']}@{s['t']}ms {_source(s)}"
                                      + (" [iframe]" if s.get("frame") else "") for s in (ww["shifts"] if ww else []))
                    log(f"{p[:50]:50} {dev.name:17} page {r['cls_page']:.3f}  with iframes {r['cls_with_iframes']:.3f}  {parts[:200]}")
    return {"site": site.name, "devices": [d.name for d in devices], "results": out, "summary": summarise(out),
            "errors": errors}


def _source(shift):
    """The element that moved. '?' when Chrome gave none, or the node had gone by the time it was described."""
    return (shift["sources"][0].get("el") if shift.get("sources") else None) or "?"


def device_of(r):
    """Rows saved before phones and tablets were tested have no device: they were desktop."""
    return r.get("device", "desktop")


def key(r):
    """Same-day merge key."""
    return r["path"], device_of(r), r["viewport"], r["run"]


def summarise(results):
    """Per page and device: worst and typical CLS across screen sizes and runs, and the elements behind the worst
    windows."""
    by = {}
    for r in results:
        by.setdefault((r["path"], device_of(r)), []).append(r)
    rows = []
    for (path, device), rs in by.items():
        scores = sorted(r["cls_with_iframes"] for r in rs)
        culprits = {}
        for r in rs:
            for s in (r["worst_window"] or {}).get("shifts", []):
                el = _source(s) + (" [in iframe]" if s.get("frame") else "")
                culprits[el] = max(culprits.get(el, 0), s["v"])
        worst = max(rs, key=lambda r: r["cls_with_iframes"])
        rows.append({"path": path, "device": device, "type": rs[0].get("type"), "visits": len(rs), "worst": scores[-1],
                     "median": scores[len(scores) // 2], "worst_viewport": worst["viewport"],
                     "visits_over_0_1": sum(s > 0.1 for s in scores),
                     "culprits": sorted(culprits.items(), key=lambda x: -x[1])[:5]})
    return rows
