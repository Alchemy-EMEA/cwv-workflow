# The workflow

1. **Inputs.** A site config with real URLs for every template, the cookie banner's accept button, the taps
   visitors make, and release dates. A Google Cloud key with the Chrome UX Report API enabled.
2. **Benchmark.** `cwv field` saves today's field data (28-day p75 per URL and for the whole site, mobile and
   desktop). `--history` adds up to 25 weekly windows from the CrUX History API, so a new engagement starts with a
   trend, not a single point.
3. **Find the failing templates.** `cwv sweep` collects links from seed pages, groups them into page types and samples
   a few of each. Most URLs have no field data of their own; the ones that do show which templates fail. If every
   template fails the same metric, look for shared code (tags, consent tools, the framework) before templates.
4. **Diagnose.** `cwv lcp`, `cwv cls`, `cwv inp`. One metric at a time, on the failing templates.
5. **Report.** `cwv report --pdf` gives the numbers. Add the narrative by hand: for each cause, what it is, the
   evidence, the fix, who owns it, and what result to expect. Keep it to two pages; developers need the fix,
   stakeholders need the result.
6. **Verify on release day.** Re-run the lab command for each fixed template. A fix that doesn't show in the lab will
   not show in the field.
7. **Re-measure.** Field data is a 28-day rolling window, so a release is only fully reflected 28 days later.
   Measuring earlier mixes old and new traffic. `cwv field`, then `cwv compare` and `cwv report` against the baseline.
