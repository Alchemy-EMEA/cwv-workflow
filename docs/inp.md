# INP: method notes

- **Lighthouse can't measure INP**, because nobody interacts with the page (web.dev/articles/vitals). Total Blocking
  Time is a proxy; `cwv inp` taps the page instead.
- **Phone, tablet and desktop.** Field INP comes from real devices, many of them mid-range Android phones, and Google
  reports it separately for phones and desktops. `cwv inp` runs an emulated phone (412x915, CPU 4x slower, taps), a
  tablet (800x1280, CPU 2x, taps) and a desktop (1280x720, no CPU slowdown, mouse clicks and key presses). The lab
  figure shows causes and relative size, not the field number.
- **CPU slowdown per device.** INP depends on the visitor's processor. 4x for phones follows Lighthouse's mobile
  setting; desktop uses none, as Lighthouse desktop does. 2x on desktop is a fair stand-in for an older office laptop,
  and tablets sit between. The slowdown is relative to the machine running the test. Set it per device with
  `lab.devices.<device>.cpu_slowdown`; each result records the slowdown it ran with.
- **Screen sizes.** By default each device runs at its first configured size, because INP visits are long; `--sizes
  all` runs every size, and `--viewport WxH` a size of your choice. Menus, filters and galleries often work
  differently at phone and desktop widths, so a control that's slow on one may not exist on the other. Controls hidden
  at a size are skipped and logged as "hidden at this size".
- **Tap or click during load.** Visitors tap, click and scroll while the page is still starting up. A tap (phone,
  tablet) or click (desktop) every 500ms through load shows how long early interactions wait behind framework start-up
  and tag initialisation.
- **Press the cookie banner.** It is the first interaction for nearly every new visitor, and consent tools often switch
  on every tag in the same step.
- **Keyboard on desktop.** After the clicks, the desktop run presses each configured control again from the keyboard
  (focus, then Enter, or the step's `key`). Keyboard handlers often run different code from click handlers, and key
  presses count towards INP too.
- **Read the breakdown.** Input delay (main thread busy when the tap arrives), processing (event handlers),
  presentation delay (rendering the next frame). Long Animation Frames (Chrome 123+) attribute the work to scripts;
  attribution covers the main page and same-origin iframes only.
- **When every template fails, the cause is shared.** Look at tags, consent tools and framework start-up before
  individual templates.
