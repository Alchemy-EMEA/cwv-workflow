"""cwv: benchmark, diagnose, report and re-measure Core Web Vitals for one site.

    cwv field   sites/acme.yaml [--source crux|psi] [--history] [--form-factor mobile|desktop|tablet|all-devices]
    cwv sweep   sites/acme.yaml [--source crux|psi] [--form-factor ...]
    cwv lcp     sites/acme.yaml [--type homepage] [--throttle] [DEVICES]
    cwv cls     sites/acme.yaml [--type homepage] [--runs 3] [DEVICES]
    cwv inp     sites/acme.yaml [--type homepage] [DEVICES]
    cwv compare sites/acme.yaml [--csv out.csv]
    cwv report  sites/acme.yaml [--title "..."] [--pdf]

DEVICES (lab commands): --device mobile|tablet|desktop|all (repeatable), --viewport WxH (repeatable),
--sizes all|first. By default lcp and cls run every configured size of every device (two phone sizes, a tablet and
five desktop sizes), inp the first size of each. With --viewport alone, the width picks the device (under 600px a
phone, under 1024px a tablet, otherwise a desktop); with --device too, each size runs on each device named.
"""
import argparse
import asyncio
import json
import sys

from . import cls, compare, config, field, inp, lcp, report, store, sweep


def lab_devices(site, a, default_sizes):
    """The Device list for a lab command's --device, --viewport and --sizes flags."""
    vps = [config.parse_viewport(v) for v in a.viewport] if a.viewport else None
    return site.devices(a.device, vps, a.sizes or default_sizes)


def build_parser():
    ap = argparse.ArgumentParser(prog="cwv", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add(name, help_):
        p = sub.add_parser(name, help=help_)
        p.add_argument("site", help="path to the site's YAML config")
        p.add_argument("--type", help="only this page type")
        return p

    def form_factor(p):
        p.add_argument("--form-factor", action="append", choices=list(config.FORM_FACTORS), dest="form_factor",
                       help="repeatable; default all four (PSI: mobile and desktop only). all-devices is every device combined")

    def lab_flags(p, sizes_help):
        p.add_argument("--device", action="append", choices=[*config.KINDS, "all"],
                       help="repeatable; default all (mobile, tablet, desktop)")
        p.add_argument("--viewport", action="append", metavar="WxH",
                       help="repeatable; instead of the configured sizes. Alone, the width picks the device")
        p.add_argument("--sizes", choices=["all", "first"], help=sizes_help)

    p = add("field", "save a field-data snapshot (the benchmark) for every configured page")
    p.add_argument("--source", choices=["crux", "psi"], default="crux")
    p.add_argument("--history", action="store_true", help="CrUX History API: up to 25 weekly windows (crux only)")
    form_factor(p)
    p = add("sweep", "discover page types across the site and find which have failing field data")
    p.add_argument("--source", choices=["crux", "psi"], default="crux")
    form_factor(p)
    p = add("lcp", "lab: LCP element, phases and what competed with it, on phones, tablets and desktops")
    p.add_argument("--throttle", action="store_true")
    lab_flags(p, "every configured size of each device (default) or the first only")
    p = add("cls", "lab: layout shifts on phones, tablets and desktops across screen sizes, including inside iframes")
    lab_flags(p, "every configured size of each device (default) or the first only")
    p.add_argument("--runs", type=int, default=1, help="visits per page and size (late-loading elements race)")
    p = add("inp", "lab: taps (phone, tablet) and clicks and key presses (desktop), timed and attributed to scripts")
    lab_flags(p, "the first configured size of each device (default) or every size")
    p = add("compare", "every field snapshot side by side")
    p.add_argument("--csv")
    p = add("report", "printable report from the saved snapshots")
    p.add_argument("--title")
    p.add_argument("--pdf", action="store_true")

    return ap


def main(argv=None):
    ap = build_parser()
    a = ap.parse_args(argv)
    site = config.load(a.site)
    targets = site.targets(a.type)
    devices = None
    if a.cmd in ("lcp", "cls", "inp"):
        try:
            devices = lab_devices(site, a, "first" if a.cmd == "inp" else "all")
        except ValueError as e:
            ap.error(str(e))
        print(f"{len(targets)} pages x {len(devices)} devices: " + ", ".join(d.name for d in devices))

    if a.cmd == "field":
        if a.history:
            print("saved", store.save(site, "field-history", field.history(site, targets, a.form_factor)))
        else:
            payload = field.collect(site, targets, source=a.source, form_factors=a.form_factor)
            errors = sum("error" in r for r in payload["pages"])
            print("saved", store.save(site, "field", payload), f"({errors} errors)" if errors else "")
            if payload.get("skipped_form_factors"):
                print("PSI has no", " or ".join(payload["skipped_form_factors"]), "data; use --source crux for those")
            print(compare.markdown(site))
    elif a.cmd == "sweep":
        payload = asyncio.run(sweep.run(site, source=a.source, form_factors=a.form_factor))
        print("saved", store.save(site, "sweep", payload))
        for r in payload["summary"]:
            f = r["fail"]
            print(f"{r['form_factor']:11} {r['type'][:30]:30} sampled {r['sampled']:3}  with data {r['with_data']:3}  "
                  f"failing LCP {f['lcp_ms']} CLS {f['cls']} INP {f['inp_ms']}")
    elif a.cmd == "lcp":
        payload = asyncio.run(lcp.run(site, targets, devices, a.throttle))
        print("saved", store.save_merged(site, "lcp", payload, key=lcp.key))
    elif a.cmd == "cls":
        payload = asyncio.run(cls.run(site, targets, devices, a.runs))
        path = store.save_merged(site, "cls", payload, key=cls.key)
        payload = json.loads(path.read_text())
        payload["summary"] = cls.summarise(payload["results"])
        print("saved", store.save(site, "cls", payload))
        for r in payload["summary"]:
            print(f"  {r['path'][:50]:50} {r['device']:7} worst {r['worst']:.3f} at {r['worst_viewport']:9} "
                  f"({r['visits_over_0_1']} of {r['visits']} visits over 0.1)")
    elif a.cmd == "inp":
        payload = asyncio.run(inp.run(site, targets, devices))
        print("saved", store.save_merged(site, "inp", payload, key=inp.key))
    elif a.cmd == "compare":
        print(compare.markdown(site))
        if a.csv:
            compare.to_csv(site, a.csv)
            print("wrote", a.csv)
    elif a.cmd == "report":
        print("wrote", report.build(site, a.title, a.pdf))


if __name__ == "__main__":
    sys.exit(main())
