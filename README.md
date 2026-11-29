# cwv-workflow

A repeatable way to fix Core Web Vitals on a real site: **benchmark** what Google measures, **find** which templates
fail, **diagnose** why in a real browser, **report** it to the people who will fix it, then **re-measure** once the
fix has had 28 days in Google's data.

It covers the three Core Web Vitals:

| Metric | What it measures | Good (75th percentile) |
|---|---|---|
| LCP, Largest Contentful Paint | how long until the main content appears | 2.5s or less |
| CLS, Cumulative Layout Shift | how much the page jumps around as it loads | 0.1 or less |
| INP, Interaction to Next Paint | how long the page takes to respond to a tap or click | 200ms or less |

Written up in a four-part series on the Alchemy blog (links to follow).

## Install

```bash
git clone https://github.com/Alchemy-EMEA/cwv-workflow && cd cwv-workflow
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
playwright install chromium        # or use an installed Google Chrome, which the tool prefers
```

You need a Google Cloud API key with the **Chrome UX Report API** enabled (free):

```bash
export CRUX_API_KEY=...            # field data (recommended)
export PSI_API_KEY=...             # optional: PageSpeed Insights, also gives a Lighthouse lab run per URL
```

## Using Claude Code or another coding agent

Point your agent at this repo and it will read [AGENTS.md](AGENTS.md): what gets installed, how to set up your site,
the order to run things in and how to explain the results. In Claude Code, open the folder and run `/cwv` for a
guided walk through all six steps. A prompt to start with:

```
Clone https://github.com/Alchemy-EMEA/cwv-workflow and read its AGENTS.md. Then help me set it up for my website:
ask me for one real page for each type of page, create the site config, run the benchmark and tell me in plain
English which Core Web Vitals fail and where.
```

## Set up a site

Copy `sites/example.yaml` to `sites/<your-site>.yaml`. The one thing that matters most is `page_types`: **one or
more real URLs for every template on the site**, chosen from pages with traffic. A typical site needs 10 to 20 URLs:

| Page type | Example |
|---|---|
| Homepage (and section homepages) | `/`, `/london` |
| Listing pages | `/products`, `/blog`, `/rooms` |
| Detail pages | a product, a room, a menu |
| Articles | two or three posts of different lengths |
| Utility pages | contact, careers, search results |

Add the cookie banner's accept button (`consent.accept`) and the taps and clicks a visitor makes (`interactions`), so
the INP test presses what real people press. Note your release dates under `releases`. The lab devices and screen
sizes are set under `lab.devices` (see "Devices and screen sizes" below); the defaults suit most sites.

## The workflow

```bash
cwv field   sites/acme.yaml              # 1. benchmark: field data for every page you listed, saved by date
cwv field   sites/acme.yaml --history    #    and up to 25 weeks of history, so you start with a trend
cwv sweep   sites/acme.yaml              # 2. find every template and which ones fail in Google's data
cwv lcp     sites/acme.yaml --type homepage --throttle   # 3. diagnose, one metric at a time,
cwv cls     sites/acme.yaml --type listing --runs 3     #    on phones, tablets and desktops
cwv inp     sites/acme.yaml
cwv cls     sites/acme.yaml --device mobile           #    or one device: mobile, tablet, desktop
cwv lcp     sites/acme.yaml --viewport 1366x768       #    or one screen size
cwv report  sites/acme.yaml --pdf        # 4. a printable report from everything saved
#   ...developers fix, release, then:
cwv lcp|cls|inp sites/acme.yaml          # 5. verify the fix shipped, in the lab, on release day
cwv field   sites/acme.yaml              # 6. re-measure 28 days after release
cwv compare sites/acme.yaml --csv out.csv  #  every snapshot side by side, baseline to today
```

Everything is saved under `data/<site>/<YYYY-MM-DD>/` as JSON, so each run is a dated baseline the next one is
compared against. Lab runs on the same day merge by page, device and screen size.

## How each metric is checked

**Field data first, lab second.** Google judges a site on field data: what Chrome measured on real visitors over
the last 28 days. Lab tests run on an emulated device and explain *why*; they never replace the field figure.

**Field data by device.** `cwv field` saves each page's figures for phones (`mobile`), desktops, tablets and all devices
combined (`all-devices`, the figure you see when you don't split by device). Tablet traffic is small on most sites, so
many pages have no tablet figure of their own; that shows as `-`. PageSpeed Insights (`--source psi`) only offers
mobile and desktop. Choose with `--form-factor`, e.g. `--form-factor mobile --form-factor desktop`.

- **LCP:** on every device and screen size, the LCP element and its attributes (a lazy-loaded LCP image is the classic mistake), the four phases
  (server response, load delay, load time, render delay), every request that started before it, image preloads and
  whether they fired, and content that loaded before the LCP without being visible: closed menus, hidden pop-ups,
  embeds. The LCP element often changes between a phone, tablet and desktop layout. Run with `--throttle` to see
  what slower connections see. See [docs/lcp.md](docs/lcp.md).
- **CLS:** a real visit (load, cookie consent, scroll down and back, idle) at two phone sizes, a tablet and five
  common desktop sizes, scored the way Google scores it (the worst 5-second session window). Phones and tablets
  scroll with finger swipes, desktops with the mouse wheel. Observers run inside every frame, because Google counts
  layout shifts inside iframes (video players, widgets) that a page's own JavaScript cannot see.
  See [docs/cls.md](docs/cls.md).
- **INP:** an emulated phone (CPU 4x slower), tablet (2x) and desktop (no slowdown). Each is tapped (phone, tablet) or
  clicked (desktop) every half second while the page loads, then the cookie banner and the interactions in your
  config are pressed; desktop then repeats them from the keyboard. Each interaction is split into input delay,
  processing and presentation delay, and the Long Animation Frames API names the scripts behind it.
  See [docs/inp.md](docs/inp.md).

## Devices and screen sizes

Pages change layout with screen size, and problems hide in one layout: an LCP image that's only on the phone layout,
a sticky bar that only shifts the page on a small laptop, a menu that's slow only on a phone's processor. So each lab
command runs on several devices:

| Device | Default sizes | Input | CPU slowdown |
|---|---|---|---|
| `mobile` | 412x915 (mid-range Android), 360x800 (smaller Android) | touch, phone user agent | 4x |
| `tablet` | 800x1280 (Android tablet) | touch, tablet user agent | 2x |
| `desktop` | 1280x720, 1366x768, 1440x900, 1536x864, 1920x1080 | mouse and keyboard | none |

Google's field data comes from Chrome, and Chrome on iPhones and iPads isn't in it, so the sizes are Android ones.
`cwv lcp` and `cwv cls` run every size (8 visits per page); `cwv inp` runs the first size of each device (3 visits),
because its visits are long. Narrow or widen any lab run:

```bash
cwv lcp sites/acme.yaml --device mobile                  # one device, every size
cwv cls sites/acme.yaml --device mobile --device tablet  # repeatable
cwv cls sites/acme.yaml --viewport 1366x768              # one size; the width picks the device (as before)
cwv inp sites/acme.yaml --device desktop --viewport 1920x1080
cwv inp sites/acme.yaml --sizes all                      # every size; --sizes first for one per device
```

With `--viewport` alone, a width under 600px is a phone, under 1024px a tablet, otherwise a desktop. Change the sizes,
pixel density, CPU slowdown or user agent per device under `lab.devices` in the site config
([sites/example.yaml](sites/example.yaml)). The older `lab.desktop_viewports`, `lab.mobile` and `lab.cpu_slowdown`
keys still work.

## Limits

- Field data needs traffic. Low-traffic URLs have no data of their own, and Google falls back to whole-site figures.
- The 28-day window means field data trails a release by four weeks.
- Lab figures come from one machine and emulated devices. Use them to find causes and confirm fixes, and use the
  field figures to judge success. CPU slowdown is relative to the machine running the test, so a fast laptop's "4x
  slower" is still quicker than many real phones.
- Some sites challenge automated browsers. The tool sends a normal Chrome user agent; only test sites you work on.

## Tests

```bash
pytest
```

## Licence

MIT. See [LICENSE](LICENSE).
