# CLS: method notes

- **Score like Google.** CLS is the largest session window of unexpected layout shifts: shifts less than 1 second
  apart, window capped at 5 seconds (web.dev/articles/cls). A carousel shifting 0.025 every few seconds scores 0.025,
  not the sum. Shifts within 500ms of a tap, click or key press don't count; scrolling isn't such input, so shifts
  during scroll do.
- **Test several screen sizes, on phones and tablets too.** The impact of a shift depends on how much of the viewport
  the moved content covers. A bar inserted above text can score 0.25 at 1366x768 and 0.02 at 1920x1080. Phones and
  tablets get a different layout, often with their own banners, sticky bars and ad slots. `cwv cls` defaults to two
  phone sizes (412x915, 360x800), a tablet (800x1280) and five common desktop sizes (1280x720 to 1920x1080). Choose
  with `--device mobile|tablet|desktop` and `--viewport WxH`; change the sizes under `lab.devices`.
- **Phones and tablets are visited like a phone.** Touch screen, phone or tablet user agent and pixel density, the
  device's CPU slowdown (4x phone, 2x tablet), the cookie banner tapped and the page scrolled with finger swipes rather
  than a mouse wheel. Chrome marks a shift as recent input when it lands in the instant between a finger touching the
  screen and the scroll starting, so it doesn't count; each shift in the JSON has Chrome's `input` flag, so you can see
  any it left out.
- **Look inside iframes.** Chrome's field CLS includes shifts inside iframes, but JavaScript on the page can't see
  them, same-origin iframes included (web.dev/articles/crux-and-rum-differences). Tools that only observe the main
  page under-report pages with video embeds and widgets. `cwv cls` injects its observer into every frame and reports
  page-only and combined figures. Chrome's exact weighting of iframe shifts isn't exposed, so treat the combined figure
  as an estimate and check it against field data.
- **Repeat runs.** Late-loading elements race the first paint, so a shift may appear on some visits and not others.
  Use `--runs 3` and look at how many visits exceed 0.1. The summary is per page and device: worst and median CLS, the
  screen size of the worst visit, and the elements that moved.
- **Usual fixes.** Reserve space for anything inserted after first paint (min-height, aspect-ratio, server-render
  it); animate with `transform`, not width, height or top; keep embeds hidden until ready.
