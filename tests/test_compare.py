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
