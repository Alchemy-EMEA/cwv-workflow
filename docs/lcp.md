# LCP: method notes

LCP time splits into four phases (web.dev/articles/optimize-lcp):

| Phase | What it is | Usual cause when large |
|---|---|---|
| TTFB | server response | slow backend, no caching, redirects |
| Load delay | from TTFB until the LCP resource starts downloading | image found late (CSS background, JS-inserted, lazy-loaded), no preload |
| Load duration | downloading the LCP resource | oversized image, wrong format, bandwidth shared with other requests |
| Render delay | from download to paint | main thread busy, element hidden until JS runs, fonts |

`cwv lcp` flags:
- LCP image lazy-loaded, or with no preload and no `fetchpriority="high"`.
- Images that started downloading before the LCP but weren't on screen. Closed menus, carousels and pop-ups loaded
  eagerly compete with the hero image for bandwidth.
- Hidden iframes loaded with the page (embeds behind a button or in a closed modal).
- Visible images served at more than 2.5x their displayed width.
- Render delay over half the LCP, which points at main-thread work rather than the image.

Run `--throttle` too. Unthrottled runs on a fast connection hide competition between requests that slower visitors
see. Throttled runs use Lighthouse's desktop network profile on desktop and its mobile profile on phones and tablets.

## Devices and screen sizes

The LCP element often changes with screen size: a hero image on the phone layout, a headline on a wide desktop, a
cookie banner's text on a small laptop. Images that load off-screen also depend on the layout (a desktop menu that's
hidden on phones, a carousel that shows one slide on a phone and three on a desktop). So `cwv lcp` runs every
configured size by default: two phones (412x915, 360x800), a tablet (800x1280) and five desktops (1280x720 to
1920x1080), each with its own user agent, pixel density and CPU slowdown (4x phone, 2x tablet, none on desktop). Use
`--device mobile|tablet|desktop` for one device, `--viewport WxH` for one size, or `--sizes first` for one size per
device. Each result records its `device` and `viewport`.

## Comparing Lighthouse lab runs over time

PageSpeed Insights doesn't report the network throttling it used; it applies Lighthouse's defaults for the device.
It does report the Lighthouse version and the test machine's speed score (`benchmarkIndex`), and both change between
runs. `cwv field --source psi` saves them with each lab figure. Mobile lab figures can vary severalfold between runs on
the same page, so compare mobile over time with field data, and treat lab comparisons as meaningful only when the
change is much larger than the run-to-run spread.
