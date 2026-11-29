---
name: cwv
description: Measure and fix Core Web Vitals (LCP, CLS, INP) for a website with this repo's cwv tool. Use when the user wants to benchmark Core Web Vitals, find which page templates fail, diagnose slow LCP, layout shift or slow taps, report fixes, or re-measure after a release.
---

# Core Web Vitals with cwv-workflow

Follow `AGENTS.md` in the repo root for install, guardrails and how to explain results. This skill is the order of
work. Keep the user in the loop at each step: show what you found and ask before moving on.

1. **Explain and install.** Tell the user what will be installed and what the tool touches (AGENTS.md, "Before you
   install"). Install, run `pytest -q`, and check `cwv --help` works.
2. **Configure.** Create `sites/<name>.yaml` from `sites/example.yaml`. Ask the user for the base URL and real pages
   for every template. Confirm they own the site or have permission to test it. Ask for the cookie banner's accept
   button and the taps visitors make, or find them by loading a page.
3. **Benchmark.** If `CRUX_API_KEY` is set, run `cwv field` (and `--history` for a trend). If not, explain how to
   get the key and continue with the lab tests. Summarise which metrics fail, on which device, sitewide and per page.
4. **Find failing templates.** `cwv sweep`. Report which page types Google scores on their own and which fail. If
   every template fails the same metric, say the cause is likely shared code.
5. **Diagnose the failing metric.** `cwv lcp`, `cwv cls` or `cwv inp` on the failing page types and devices (LCP: try
   `--throttle`; CLS: `--runs 3`; INP: check the taps and clicks were found). Each runs on phones, tablets and desktops
   at several sizes; narrow with `--device mobile|tablet|desktop` or `--viewport WxH`, and say which device and size
   each finding comes from. Read `data/<name>/<date>/<metric>.json` for detail.
6. **Write the fixes.** For each cause: what it is, the evidence (figures from the run), the change to make, and who
   owns it (developers, or whoever manages tags and the consent tool). Offer `cwv report --pdf` for the numbers.
7. **Plan the check.** Re-run the same lab test on release day; take `cwv field` again at least 28 days after the
   release and run `cwv compare`. Offer to note the release date in the site config's `releases` list.
