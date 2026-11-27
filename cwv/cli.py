"""cwv: benchmark, diagnose, report and re-measure Core Web Vitals for one site.

    cwv field   sites/acme.yaml [--source crux|psi] [--history]
    cwv sweep   sites/acme.yaml [--source crux|psi]
    cwv lcp     sites/acme.yaml [--type homepage] [--throttle] [--device mobile|desktop]
    cwv cls     sites/acme.yaml [--type homepage] [--viewport 1366x768] [--runs 3]
    cwv inp     sites/acme.yaml [--type homepage]
    cwv compare sites/acme.yaml [--csv out.csv]
    cwv report  sites/acme.yaml [--title "..."] [--pdf]
"""
import argparse
import asyncio
import json
import sys

from . import cls, compare, config, field, inp, lcp, report, store, sweep


def main(argv=None):
    ap = argparse.ArgumentParser(prog="cwv", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add(name, help_):
        p = sub.add_parser(name, help=help_)
        p.add_argument("site", help="path to the site's YAML config")
        p.add_argument("--type", help="only this page type")
        return p

    p = add("field", "save a field-data snapshot (the benchmark) for every configured page")
    p.add_argument("--source", choices=["crux", "psi"], default="crux")
    p.add_argument("--history", action="store_true", help="CrUX History API: up to 25 weekly windows (crux only)")
    p = add("sweep", "discover page types across the site and find which have failing field data")
    p.add_argument("--source", choices=["crux", "psi"], default="crux")
    p = add("lcp", "lab: LCP element, phases and what competed with it")
    p.add_argument("--throttle", action="store_true")
    p.add_argument("--device", choices=["mobile", "desktop"])
    p = add("cls", "lab: desktop layout shifts across screen sizes, including inside iframes")
    p.add_argument("--viewport", action="append", help="WxH, repeatable; default: five common desktop sizes")
    p.add_argument("--runs", type=int, default=1, help="visits per page and size (late-loading elements race)")
    add("inp", "lab: mobile taps during and after load, timed and attributed to scripts")
    p = add("compare", "every field snapshot side by side")
    p.add_argument("--csv")
    p = add("report", "printable report from the saved snapshots")
    p.add_argument("--title")
    p.add_argument("--pdf", action="store_true")

    a = ap.parse_args(argv)
    site = config.load(a.site)
    targets = site.targets(a.type)

    if a.cmd == "field":
        if a.history:
            print("saved", store.save(site, "field-history", field.history(site, targets)))
        else:
            payload = field.collect(site, targets, source=a.source)
            errors = sum("error" in r for r in payload["pages"])
            print("saved", store.save(site, "field", payload), f"({errors} errors)" if errors else "")
            print(compare.markdown(site))
    elif a.cmd == "sweep":
        payload = asyncio.run(sweep.run(site, source=a.source))
        print("saved", store.save(site, "sweep", payload))
        for r in payload["summary"]:
            f = r["fail"]
            print(f"{r['form_factor']:7} {r['type'][:30]:30} sampled {r['sampled']:3}  with data {r['with_data']:3}  "
                  f"failing LCP {f['lcp_ms']} CLS {f['cls']} INP {f['inp_ms']}")
    elif a.cmd == "lcp":
        devices = (a.device,) if a.device else ("mobile", "desktop")
        payload = asyncio.run(lcp.run(site, targets, devices, a.throttle))
        print("saved", store.save_merged(site, "lcp", payload, key=lambda r: (r["path"], r["device"], r["throttled"])))
    elif a.cmd == "cls":
        vps = [tuple(int(x) for x in v.lower().split("x")) for v in a.viewport] if a.viewport else None
        payload = asyncio.run(cls.run(site, targets, vps, a.runs))
        path = store.save_merged(site, "cls", payload, key=lambda r: (r["path"], r["viewport"], r["run"]))
        payload = json.loads(path.read_text())
        payload["summary"] = cls.summarise(payload["results"])
        print("saved", store.save(site, "cls", payload))
    elif a.cmd == "inp":
        payload = asyncio.run(inp.run(site, targets))
        print("saved", store.save_merged(site, "inp", payload, key=lambda r: r["path"]))
    elif a.cmd == "compare":
        print(compare.markdown(site))
        if a.csv:
            compare.to_csv(site, a.csv)
            print("wrote", a.csv)
    elif a.cmd == "report":
        print("wrote", report.build(site, a.title, a.pdf))


if __name__ == "__main__":
    sys.exit(main())
