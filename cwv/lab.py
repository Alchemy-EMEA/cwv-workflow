"""Shared browser plumbing for the lab commands: Chrome via Playwright, fresh context per visit, observers injected
before any page script runs, in every frame (so shifts inside iframes such as video embeds are visible too)."""
from contextlib import asynccontextmanager
from dataclasses import replace

from playwright.async_api import async_playwright

# Lighthouse-style throttling profiles (latency ms, throughput bytes/s).
NETWORK = {
    "desktop": {"latency": 40, "down": 10 * 1024 * 1024 / 8, "up": 10 * 1024 * 1024 / 8},
    "mobile": {"latency": 150, "down": 1.6 * 1024 * 1024 / 8, "up": 750 * 1024 / 8},
}

# Runs once per frame at document start. Records layout shifts, LCP candidates, interactions (Event Timing) and
# long animation frames (with the scripts behind them) onto window.__cwv for the harness to read back.
OBSERVERS = r"""
if (!window.__cwv) {
  const S = window.__cwv = { ls: [], lcp: [], ev: [], loaf: [] };
  const describe = (n) => {
    if (!n) return null;
    if (n.nodeType !== 1) return n.nodeName;
    const cls = (typeof n.className === 'string' ? n.className : '').trim().split(/\s+/).filter(Boolean).slice(0, 3);
    return (n.tagName.toLowerCase() + (n.id ? '#' + n.id : '') + (cls.length ? '.' + cls.join('.') : '')).slice(0, 100);
  };
  const rect = (r) => [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)];
  const obs = (type, fn, opts = {}) => { try { new PerformanceObserver((l) => l.getEntries().forEach(fn)).observe({ type, buffered: true, ...opts }); } catch (e) {} };
  obs('layout-shift', (e) => S.ls.push({ t: Math.round(e.startTime), v: +e.value.toFixed(4), input: e.hadRecentInput,
    scroll_y: Math.round(scrollY), sources: (e.sources || []).slice(0, 3).map((s) => ({ el: describe(s.node), from: rect(s.previousRect), to: rect(s.currentRect) })) }));
  obs('largest-contentful-paint', (e) => S.lcp.push({ t: Math.round(e.startTime), size: e.size, url: (e.url || '').slice(0, 300),
    el: describe(e.element), loading: e.element && e.element.getAttribute && e.element.getAttribute('loading'),
    fetchpriority: e.element && e.element.getAttribute && e.element.getAttribute('fetchpriority') }));
  obs('event', (e) => { if (e.interactionId) S.ev.push({ id: e.interactionId, name: e.name, t: Math.round(e.startTime), dur: e.duration,
    delay: Math.round(e.processingStart - e.startTime), proc: Math.round(e.processingEnd - e.processingStart),
    pres: Math.round(e.startTime + e.duration - e.processingEnd), target: describe(e.target) }); }, { durationThreshold: 16 });
  obs('long-animation-frame', (e) => S.loaf.push({ t: Math.round(e.startTime), dur: Math.round(e.duration), blocking: Math.round(e.blockingDuration),
    scripts: (e.scripts || []).map((s) => ({ src: (s.sourceURL || '').split('?')[0].slice(-120), fn: (s.sourceFunctionName || '').slice(0, 60),
      invoker: (s.invoker || '').slice(0, 100), type: s.invokerType, dur: Math.round(s.duration) })).sort((a, b) => b.dur - a.dur).slice(0, 5) }));
}
"""


@asynccontextmanager
async def browser(headless=True):
    async with async_playwright() as p:
        try:
            b = await p.chromium.launch(channel="chrome", headless=headless)   # real Chrome where installed
        except Exception:
            b = await p.chromium.launch(headless=headless)                    # Playwright's Chromium otherwise
        try:
            yield b
        finally:
            await b.close()


async def device_page(b, site, dev, throttle_network=False):
    """A fresh context and page for one lab Device: its screen size, pixel density, touch, user agent and CPU slowdown.
    throttle_network adds Lighthouse's network profile (desktop for desktops, mobile for phones and tablets)."""
    ctx = await b.new_context(viewport={"width": dev.width, "height": dev.height}, device_scale_factor=dev.dpr,
                              is_mobile=dev.touch, has_touch=dev.touch, user_agent=dev.user_agent)
    await ctx.add_init_script(OBSERVERS)
    pg = await ctx.new_page()
    network = ("desktop" if dev.kind == "desktop" else "mobile") if throttle_network else None
    if network or (dev.cpu_slowdown or 1) > 1:
        await _throttle(ctx, pg, network, cpu=dev.cpu_slowdown)
    return ctx, pg


async def desktop_page(b, site, viewport, throttle=False):
    """Older entry point: a desktop at this viewport, no CPU slowdown."""
    dev = replace(site.device("desktop", viewport[0], viewport[1]), cpu_slowdown=1)
    return await device_page(b, site, dev, throttle_network=throttle)


async def mobile_page(b, site, throttle_network=False):
    """Older entry point: the first configured phone size, with the phone CPU slowdown."""
    return await device_page(b, site, site.device("mobile"), throttle_network)


async def _throttle(ctx, pg, network, cpu):
    cdp = await ctx.new_cdp_session(pg)
    if cpu and cpu > 1:
        await cdp.send("Emulation.setCPUThrottlingRate", {"rate": cpu})
    if network:
        n = NETWORK[network]
        await cdp.send("Network.emulateNetworkConditions", {"offline": False, "latency": n["latency"],
                                                            "downloadThroughput": n["down"], "uploadThroughput": n["up"]})


async def frames_data(pg):
    """window.__cwv from every frame, with each iframe's position on the page."""
    out = []
    for f in pg.frames:
        try:
            data = await f.evaluate("window.__cwv || null")
        except Exception:
            data = None
        box = None
        if f.parent_frame:
            try:
                el = await f.frame_element()
                bb = await el.bounding_box()
                box = bb and [round(bb["x"]), round(bb["y"]), round(bb["width"]), round(bb["height"])]
            except Exception:
                pass
        out.append({"url": f.url[:200], "main": f.parent_frame is None, "box": box, "data": data})
    return out


async def scroll_through(pg, step=300, pause_ms=350, touch=False):
    """Scroll to the bottom and back, like a reader: mouse wheel on desktop, finger swipes on a touch screen.
    Scrolling is not 'recent input', so shifts it causes count."""
    vw = pg.viewport_size or {"width": 800, "height": 600}
    height = await pg.evaluate("document.documentElement.scrollHeight")
    if touch and await _swipe_through(pg, vw, height, pause_ms):
        return
    await pg.mouse.move(vw["width"] // 2, vw["height"] // 2)
    for _ in range(int(height / step) + 2):
        await pg.mouse.wheel(0, step)
        await pg.wait_for_timeout(pause_ms)
    await pg.wait_for_timeout(2000)
    for _ in range(int(height / step) + 2):
        await pg.mouse.wheel(0, -step)
        await pg.wait_for_timeout(pause_ms // 2)


async def _swipe_through(pg, vw, height, pause_ms):
    """Touch swipes of about half a screen, down to the bottom and back up. False if Chrome refuses the gesture."""
    try:
        cdp = await pg.context.new_cdp_session(pg)
    except Exception:
        return False
    swipe = int(vw["height"] * 0.5)
    x = vw["width"] // 2

    async def gesture(distance, y):
        await cdp.send("Input.synthesizeScrollGesture", {"x": x, "y": y, "yDistance": distance, "speed": 1500,
                                                         "gestureSourceType": "touch", "preventFling": True})
    try:
        for _ in range(int(height / swipe) + 2):
            await gesture(-swipe, int(vw["height"] * 0.75))   # finger moves up: the page scrolls down
            await pg.wait_for_timeout(pause_ms)
        await pg.wait_for_timeout(2000)
        for _ in range(int(height / swipe) + 2):
            await gesture(swipe, int(vw["height"] * 0.25))
            await pg.wait_for_timeout(pause_ms // 2)
    except Exception:
        return False
    finally:
        try:
            await cdp.detach()
        except Exception:
            pass
    return True


async def click_if_visible(pg, selector, tap=False):
    loc = pg.locator(selector).first
    if await loc.count() and await loc.is_visible():
        if tap:
            box = await loc.bounding_box()
            await pg.touchscreen.tap(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        else:
            await loc.click()
        return True
    return False
