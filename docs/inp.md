# INP: method notes

- **Lighthouse can't measure INP**, because nobody interacts with the page (web.dev/articles/vitals). Total Blocking
  Time is a proxy; `cwv inp` taps the page instead.
- **Emulated phone, CPU 4x slower.** Field INP comes from real devices, many of them mid-range Android phones. The
  lab figure shows causes and relative size, not the field number.
- **Tap during load.** Visitors tap and scroll while the page is still starting up. A tap every 500ms through load
  shows how long early taps wait behind framework start-up and tag initialisation.
- **Tap the cookie banner.** It is the first interaction for nearly every new visitor, and consent tools often switch
  on every tag in the same step.
- **Read the breakdown.** Input delay (main thread busy when the tap arrives), processing (event handlers),
  presentation delay (rendering the next frame). Long Animation Frames (Chrome 123+) attribute the work to scripts;
  attribution covers the main page and same-origin iframes only.
- **When every template fails, the cause is shared.** Look at tags, consent tools and framework start-up before
  individual templates.
