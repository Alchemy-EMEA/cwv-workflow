# Instructions for coding agents

You are helping someone measure and fix Core Web Vitals (LCP, CLS, INP) on a website with this tool. Read this file
before running anything. The README explains the method for people; this file tells you how to drive it.

## Before you install, tell the user what will happen

Say this in plain words and wait for a go-ahead:

- A Python virtual environment in `.venv/` inside this folder, with this package and its dependencies: Playwright
  (browser automation, includes a browser driver), PyYAML and certifi. Plus pytest if they want the tests.
- A Chromium download of about 150MB (`playwright install chromium`), **only if Google Chrome isn't installed**. The
  tool uses an installed Google Chrome first.
- Network calls go only to Google's Chrome UX Report API and PageSpeed Insights API, and to the pages in the user's
  site config.
- Files are written only inside this folder: site configs in `sites/`, results in `data/`.

## Install

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
python -c "import shutil, sys; sys.exit(0 if shutil.which('google-chrome') or __import__('pathlib').Path('/Applications/Google Chrome.app').exists() else 1)" || playwright install chromium
pytest -q            # 11 tests, a few seconds
```

Field data needs a Google Cloud API key with the **Chrome UX Report API** enabled. Ask the user to create one
(Google Cloud console > APIs and Services > Library > "Chrome UX Report API" > Enable; then Credentials > Create
credentials > API key) and set it themselves: `export CRUX_API_KEY=...`. Never ask them to paste the key into chat,
never write it to a file, never commit it. Lab commands (`lcp`, `cls`, `inp`) need no key.

## Set up a site

Copy `sites/example.yaml` to `sites/<name>.yaml` (git-ignored). Then **ask the user** for:

1. The site's base URL.
2. One or more real URLs for every page template: homepage, listing pages, detail pages, articles, other pages. Ask
   for busy pages; Google only reports field data for URLs with enough visits. Don't invent paths. If they don't know
   the templates, run `cwv sweep` first and show them the page types it finds.
3. The cookie banner's accept button (CSS selector). Find it by loading the page if they don't know it.
4. For INP: the controls visitors tap most (menu, gallery arrows, filters). Use selectors or role plus accessible name.
5. Release dates, if any, for the `releases` list.

Only test sites the user owns or has permission to test. The tool sends a normal Chrome user agent; if a site blocks
it, stop and tell the user rather than working around the block.

## Run, in this order

```bash
cwv field   sites/<name>.yaml             # benchmark (needs CRUX_API_KEY); add --history for 25 weeks of trend
cwv sweep   sites/<name>.yaml             # which page types Google scores, and which fail
cwv lcp     sites/<name>.yaml [--type T] [--throttle] [--device mobile|desktop]
cwv cls     sites/<name>.yaml [--type T] [--runs 3] [--viewport 1366x768]
cwv inp     sites/<name>.yaml [--type T]
cwv compare sites/<name>.yaml             # every saved field snapshot side by side
cwv report  sites/<name>.yaml --pdf       # printable summary
```

Run the lab test for the metric that fails in the field data, on the page types that fail. Results are saved in
`data/<name>/<YYYY-MM-DD>/<command>.json`; read the JSON for detail the console summary leaves out.

## How to explain results

- **Field vs lab.** Google judges sites on field data (`cwv field`, `cwv sweep`): real Chrome visitors, 28-day window,
  75th percentile. Lab results (`lcp`, `cls`, `inp`) explain causes. Never present a lab figure as Google's score.
- **Thresholds (p75).** LCP good at 2.5s or less, poor above 4s. CLS good at 0.1 or less, poor above 0.25. INP good at
  200ms or less, poor above 500ms.
- **LCP:** name the longest of the four stages (ttfb, delay, load, render) and the flags. Images or iframes that
  aren't visible but load before the LCP are the most common hidden cause.
- **CLS:** compare `page` with `with iframes`; a big gap means shifts inside an embed (video player, widget). Note the
  screen size of the worst result. CLS is the worst burst of shifts (session window), not the total.
- **INP:** name the largest part (delay, proc, pres) and the script after the arrow. Delay early in load points to
  start-up code or tags; slow cookie-banner taps point to the consent tool. Group fixes by owner: developers vs
  whoever manages tags and consent.
- **Re-measuring.** Field data only fully reflects a release 28 days after it ships. Don't tell the user a fix failed
  from a reading taken sooner.
- Say how sure you are. Lab runs vary, mobile lab runs most. Repeat a test before calling a small difference real.

## Don't

- Commit `sites/*.yaml` (other than the example), `data/`, `.env` or any key.
- Change thresholds, scoring or session-window logic to make a result look better.
- Run the tool against sites the user hasn't confirmed they may test, or in tight loops.
