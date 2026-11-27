"""Lab LCP diagnosis: which element is the LCP, how its time splits into the four phases, and what competed with it.

Per page and device: one cold visit (fresh context), optionally throttled. Records the LCP element and its attributes
(lazy loading on the LCP image is a classic mistake), the phases (TTFB, resource load delay, load duration, render
delay), every request that started before the LCP, image preloads and whether they fired, and content that loaded
before the LCP but was not visible: closed menus, hidden pop-ups, off-screen slides and embeds.
"""
from . import lab
from .scoring import lcp_phases

PAGE_FACTS = r"""(lcpT) => {
  const nav = performance.getEntriesByType('navigation')[0] || {};
  const res = performance.getEntriesByType('resource');
  const before = res.filter((r) => r.startTime < lcpT);
  const vh = innerHeight, vw = innerWidth;
  const hidden = (el) => { for (let n = el; n && n !== document.body; n = n.parentElement) { const s = getComputedStyle(n);
      if (s.display === 'none' || s.visibility === 'hidden' || +s.opacity === 0) return true; } return false; };
  const onScreen = (r) => r.width > 0 && r.height > 0 && r.bottom > 0 && r.top < vh && r.right > 0 && r.left < vw;
  const byUrl = new Map(res.map((r) => [r.name, r]));
  const imgs = [...document.images].map((i) => { const r = i.getBoundingClientRect(); const src = i.currentSrc || i.src;
    const t = byUrl.get(src);
    return { src: (src || '').slice(0, 200), loading: i.getAttribute('loading'), fetchpriority: i.getAttribute('fetchpriority'),
      natural: [i.naturalWidth, i.naturalHeight], shown: [Math.round(r.width), Math.round(r.height)],
      visible: onScreen(r) && !hidden(i), started: t ? Math.round(t.startTime) : null, bytes: t ? t.transferSize || t.encodedBodySize : null }; });
  const preloads = [...document.querySelectorAll('link[rel=preload][as=image]')].map((l) => {
    const href = l.href || ''; const t = res.find((r) => r.name === href || (l.imageSrcset && l.imageSrcset.includes(r.name)));
    return { href: href.slice(0, 200), media: l.media || null, fetchpriority: l.getAttribute('fetchpriority'), fired: !!t }; });
  const iframes = [...document.querySelectorAll('iframe')].map((f) => { const r = f.getBoundingClientRect();
    return { src: (f.src || '').slice(0, 200), loading: f.getAttribute('loading'), visible: onScreen(r) && !hidden(f) }; });
  return { ttfb: nav.responseStart || 0, dom_content_loaded: nav.domContentLoadedEventEnd || 0,
    before_lcp: { requests: before.length, bytes: before.reduce((a, r) => a + (r.transferSize || 0), 0),
      images: before.filter((r) => r.initiatorType === 'img' || /\.(jpe?g|png|webp|avif|gif)(\?|$)/i.test(r.name)).length,
      scripts: before.filter((r) => r.initiatorType === 'script').length },
    resources: res.map((r) => ({ url: r.name.slice(0, 300), start: Math.round(r.startTime), end: Math.round(r.responseEnd) })),
    images: imgs, preloads, iframes };
}"""


async def visit(b, site, path, device, throttle):
    if device == "desktop":
        ctx, pg = await lab.desktop_page(b, site, (1440, 900), throttle=throttle)
    else:
        ctx, pg = await lab.mobile_page(b, site, throttle_network=throttle)
    resp = await pg.goto(site.url(path), wait_until="load", timeout=120000)
    await pg.wait_for_timeout(12000 if throttle else 5000)
    main = (await lab.frames_data(pg))[0]["data"] or {"lcp": []}
    lcp = main["lcp"][-1] if main["lcp"] else None
    facts = await pg.evaluate(PAGE_FACTS, lcp["t"] if lcp else 1e12)
    await ctx.close()
    res_entry = None
    if lcp and lcp.get("url"):
        res_entry = next((r for r in facts["resources"] if r["url"] == lcp["url"][:300]), None)
    phases = lcp and lcp_phases(facts["ttfb"], lcp["t"], res_entry and res_entry["start"], res_entry and res_entry["end"])
    lcp_t = lcp["t"] if lcp else None
    flags = []
    if lcp and lcp.get("loading") == "lazy":
        flags.append("LCP image is lazy-loaded")
    if lcp and lcp.get("url") and lcp.get("fetchpriority") != "high" and not any(p["fired"] for p in facts["preloads"]):
        flags.append("LCP image has no preload and no fetchpriority=high")
    # Visibility is read after load, so exclude the LCP image itself (a hero cover image may be hidden later, e.g. by a video).
    lcp_src = (lcp or {}).get("url") or ""
    early_hidden = [i for i in facts["images"] if not i["visible"] and i["started"] is not None and lcp_t and i["started"] < lcp_t
                    and not (lcp_src and i["src"] and lcp_src.startswith(i["src"][:150]))]
    if early_hidden:
        flags.append(f"{len(early_hidden)} images not on screen started loading before the LCP")
    oversized = [i for i in facts["images"] if i["visible"] and i["shown"][0] and i["natural"][0] > 2.5 * i["shown"][0]]
    if oversized:
        flags.append(f"{len(oversized)} visible images served over 2.5x their displayed width")
    hidden_iframes = [f for f in facts["iframes"] if f["src"] and not f["visible"] and f["loading"] != "lazy"]
    if hidden_iframes:
        flags.append(f"{len(hidden_iframes)} hidden iframes loaded with the page")
    if phases and lcp_t and phases["render_delay"] > 0.5 * lcp_t:
        flags.append("most of the LCP is render delay: look for main-thread work or the element being hidden until JS runs")
    return {"path": path, "device": device, "throttled": throttle, "status": resp.status if resp else None,
            "lcp_ms": lcp_t, "element": lcp and lcp["el"], "lcp_url": lcp and lcp.get("url"), "phases": phases,
            "before_lcp": facts["before_lcp"], "preloads": facts["preloads"], "flags": flags,
            "hidden_images_before_lcp": early_hidden[:20], "oversized_images": oversized[:20], "hidden_iframes": hidden_iframes}


async def run(site, targets, devices=("mobile", "desktop"), throttle=False, log=print):
    out = []
    async with lab.browser() as b:
        for t, p in targets:
            for d in devices:
                r = await visit(b, site, p, d, throttle)
                r["type"] = t
                out.append(r)
                ph = r["phases"] or {}
                log(f"{d:7} {p[:60]:60} LCP {r['lcp_ms']}ms  ttfb {ph.get('ttfb')} delay {ph.get('load_delay')} "
                    f"load {ph.get('load_duration')} render {ph.get('render_delay')}  {r['element']}")
                for f in r["flags"]:
                    log(f"        ! {f}")
    return {"site": site.name, "throttled": throttle, "results": out}
