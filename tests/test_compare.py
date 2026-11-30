from cwv import compare, config, store
from pathlib import Path


def test_compare_two_snapshots(tmp_path):
    s = config.load(Path(__file__).parent.parent / "sites" / "example.yaml")
    s.data_dir = tmp_path
    page = lambda v: {"type": "homepage", "path": "/", "form_factor": "desktop", "url": {"lcp_ms": v, "cls": 0.05, "inp_ms": 150}}
    store.save(s, "field", {"origin": {"desktop": {"lcp_ms": 3000}}, "pages": [page(3200)]}, date="2026-01-01")
    store.save(s, "field", {"origin": {"desktop": {"lcp_ms": 1900}}, "pages": [page(2100)]}, date="2026-02-01")
    md = compare.markdown(s, metrics=("lcp_ms",), form_factors=("desktop",))
    assert "| / | 3.20s * | 2.10s |" in md
    assert "| *Passing* | 0 of 1 | 1 of 1 |" in md


def test_lab_results_merge_same_day(tmp_path):
    s = config.load(Path(__file__).parent.parent / "sites" / "example.yaml")
    s.data_dir = tmp_path
    k = lambda r: r["path"]
    store.save_merged(s, "inp", {"results": [{"path": "/a", "v": 1}]}, k, date="2026-01-01")
    store.save_merged(s, "inp", {"results": [{"path": "/b", "v": 2}, {"path": "/a", "v": 3}]}, k, date="2026-01-01")
    _, got = store.latest(s, "inp")
    assert sorted((r["path"], r["v"]) for r in got["results"]) == [("/a", 3), ("/b", 2)]


def _site(tmp_path):
    s = config.load(Path(__file__).parent.parent / "sites" / "example.yaml")
    s.data_dir = tmp_path
    return s


def test_old_snapshots_show_mobile_and_desktop_only(tmp_path):
    s = _site(tmp_path)
    store.save(s, "field", {"origin": {"mobile": {"lcp_ms": 3000}, "desktop": {"lcp_ms": 2000}},
                            "pages": [{"type": "homepage", "path": "/", "form_factor": "mobile", "url": {"lcp_ms": 3100}}]},
               date="2026-01-01")
    md = compare.markdown(s, metrics=("lcp_ms",))
    assert "### LCP, mobile" in md and "### LCP, desktop" in md and "tablet" not in md and "all devices" not in md


def test_tablet_and_all_devices_tables_once_collected(tmp_path):
    s = _site(tmp_path)
    page = lambda ff, v: {"type": "homepage", "path": "/", "form_factor": ff, "url": v and {"lcp_ms": v}}
    store.save(s, "field", {"origin": {"mobile": {"lcp_ms": 3000}}, "pages": [page("mobile", 3100)]}, date="2026-01-01")
    store.save(s, "field", {"origin": {"mobile": {"lcp_ms": 2400}, "tablet": None, "all-devices": {"lcp_ms": 2300}},
                            "pages": [page("mobile", 2450), page("tablet", 2700), page("all-devices", 2350)]},
               date="2026-02-01")
    assert compare.available_form_factors(s) == ["mobile", "desktop", "tablet", "all-devices"]
    md = compare.markdown(s, metrics=("lcp_ms",))
    assert "### LCP, tablet" in md and "| / | - | 2.70s * |" in md
    assert "### LCP, all devices" in md and "| **Origin (whole site)** | - | 2.30s |" in md


def test_lab_merge_keys_keep_old_rows_loading(tmp_path):
    from cwv import cls, inp, lcp
    s = _site(tmp_path)
    old_cls = {"path": "/", "viewport": "1366x768", "run": 1, "cls_with_iframes": 0.2, "worst_window": None}
    new_cls = {"path": "/", "device": "mobile", "viewport": "412x915", "run": 1, "cls_with_iframes": 0.05, "worst_window": None}
    store.save_merged(s, "cls", {"results": [old_cls]}, cls.key, date="2026-01-01")
    store.save_merged(s, "cls", {"results": [new_cls]}, cls.key, date="2026-01-01")
    _, got = store.latest(s, "cls")
    summary = {r["device"]: r for r in cls.summarise(got["results"])}
    assert summary["desktop"]["worst"] == 0.2 and summary["desktop"]["worst_viewport"] == "1366x768"
    assert summary["mobile"]["worst"] == 0.05
    assert inp.key({"path": "/"}) == ("/", "mobile", None)
    assert lcp.key({"path": "/", "device": "desktop", "throttled": False}) == ("/", "desktop", None, False)


def test_report_reads_old_and_new_lab_files(tmp_path):
    from cwv import report
    s = _site(tmp_path)
    store.save(s, "field", {"origin": {"mobile": {"lcp_ms": 3000}}, "pages": []}, date="2026-01-01")
    store.save(s, "cls", {"results": [{"path": "/", "viewport": "1366x768", "run": 1, "cls_with_iframes": 0.2,
                                       "worst_window": None}], "summary": []}, date="2026-01-01")
    store.save(s, "inp", {"cpu_slowdown": 4, "results": [{"path": "/", "worst_ms": 320, "worst": {"target": "button"},
                                                          "scripts": [["app.js", 200]]}]}, date="2026-01-01")
    store.save(s, "lcp", {"results": [{"path": "/", "device": "desktop", "lcp_ms": 2100, "flags": []},
                                      {"path": "/", "device": "tablet", "viewport": "800x1280", "lcp_ms": None, "flags": []}]},
               date="2026-01-01")
    out = report.build(s).read_text()
    assert "<td>/</td><td>desktop</td><td class=\"num\">0.200</td><td>1366x768</td>" in out
    assert "<td>/</td><td>mobile</td><td>-</td><td class=\"num\">4x</td><td class=\"num\">320ms</td>" in out
    assert "<td>tablet</td><td>800x1280</td><td class=\"num\">-</td>" in out


def test_cls_summary_survives_shift_without_element():
    from cwv import cls
    shift = {"t": 100, "v": 0.03, "sources": [{"el": None}], "frame": "https://player.example"}
    r = {"path": "/", "device": "mobile", "viewport": "412x915", "run": 1, "cls_with_iframes": 0.03,
         "worst_window": {"shifts": [shift]}}
    assert cls.summarise([r])[0]["culprits"] == [("? [in iframe]", 0.03)]
