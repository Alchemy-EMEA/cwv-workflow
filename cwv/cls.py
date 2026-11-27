"""Lab CLS diagnosis on desktop: a realistic visit at several common screen sizes, scored as Google scores it.

Why this shape:
- Screen size matters. A late element that pushes text down can score 0.2 on a 1366x768 laptop and 0.02 on a
  1920x1080 monitor, so testing one size can miss the problem.
- Google's field data counts layout shifts inside iframes (video players, widgets), but a page's own JavaScript
  cannot see them. Our observers run inside every frame, so iframe shifts are reported separately.
- CLS is the worst session window (shifts under 1s apart, window capped at 5s), not the sum of every shift.
- Scrolling is not "recent input", so shifts during scroll count; we scroll down and back.

Each visit: fresh context, load, idle, optional cookie consent, scroll down and back, idle (catches carousels).
"""
from . import lab
from .scoring import session_windows


async def visit(b, site, path, viewport, consent=True, idle_ms=6000):
    ctx, pg = await lab.desktop_page(b, site, viewport)
    await pg.goto(site.url(path), wait_until="load", timeout=120000)
    await pg.wait_for_timeout(idle_ms)
    if consent and site.consent_accept:
        try:
            await lab.click_if_visible(pg, site.consent_accept)
        except Exception:
            pass
        await pg.wait_for_timeout(1500)
    await lab.scroll_through(pg)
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
    return {"path": path, "viewport": f"{viewport[0]}x{viewport[1]}",
            "cls_page": main_w[0]["score"] if main_w else 0.0,
            "cls_with_iframes": combined[0]["score"] if combined else 0.0,
            "worst_window": combined[0] if combined else None, "iframes": iframe_rows, "shifts": main_shifts}


async def run(site, targets, viewports=None, runs=1, log=print):
    viewports = viewports or site.desktop_viewports
    out = []
    async with lab.browser() as b:
        for t, p in targets:
            for vp in viewports:
                for i in range(runs):
                    r = await visit(b, site, p, vp)
                    r.update(type=t, run=i + 1)
                    out.append(r)
                    ww = r["worst_window"]
                    parts = "; ".join(f"{s['v']}@{s['t']}ms {(s['sources'][0]['el'] if s.get('sources') else '?')}"
                                      + (" [iframe]" if s.get("frame") else "") for s in (ww["shifts"] if ww else []))
                    log(f"{p[:50]:50} {r['viewport']:9} page {r['cls_page']:.3f}  with iframes {r['cls_with_iframes']:.3f}  {parts[:200]}")
    return {"site": site.name, "results": out, "summary": summarise(out)}


def summarise(results):
    """Per page: worst and typical CLS across viewports and runs, and the elements behind the worst windows."""
    by = {}
    for r in results:
        by.setdefault(r["path"], []).append(r)
    rows = []
    for path, rs in by.items():
        scores = sorted(r["cls_with_iframes"] for r in rs)
        culprits = {}
        for r in rs:
            for s in (r["worst_window"] or {}).get("shifts", []):
                el = (s["sources"][0]["el"] if s.get("sources") else "?") + (" [in iframe]" if s.get("frame") else "")
                culprits[el] = max(culprits.get(el, 0), s["v"])
        worst = max(rs, key=lambda r: r["cls_with_iframes"])
        rows.append({"path": path, "type": rs[0].get("type"), "visits": len(rs), "worst": scores[-1],
                     "median": scores[len(scores) // 2], "worst_viewport": worst["viewport"],
                     "visits_over_0_1": sum(s > 0.1 for s in scores),
                     "culprits": sorted(culprits.items(), key=lambda x: -x[1])[:5]})
    return rows
