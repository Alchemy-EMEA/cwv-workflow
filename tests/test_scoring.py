from cwv.scoring import cls_score, interactions, lcp_phases, rate, session_windows


def test_rate_thresholds():
    assert rate("lcp_ms", 2500) == "good"
    assert rate("lcp_ms", 2501) == "needs-improvement"
    assert rate("lcp_ms", 4001) == "poor"
    assert rate("cls", 0.1) == "good"
    assert rate("cls", 0.26) == "poor"
    assert rate("inp_ms", 200) == "good"
    assert rate("inp_ms", None) is None


def test_session_window_groups_close_shifts():
    # 0.03 and 0.09 land 200ms apart: one window, 0.12
    assert cls_score([{"t": 500, "v": 0.03}, {"t": 700, "v": 0.09}]) == 0.12


def test_session_window_splits_on_one_second_gap():
    # a carousel shifting 0.025 every 5.4s never adds up: each change is its own window
    shifts = [{"t": 5400 * i, "v": 0.025} for i in range(1, 30)]
    assert cls_score(shifts) == 0.025


def test_session_window_caps_at_five_seconds():
    shifts = [{"t": 900 * i, "v": 0.01} for i in range(10)]   # every 0.9s for 8.1s
    w = session_windows(shifts)
    assert len(w) == 2 and w[0]["score"] == 0.06


def test_recent_input_excluded():
    assert cls_score([{"t": 100, "v": 0.5, "input": True}, {"t": 300, "v": 0.01}]) == 0.01


def test_interactions_keep_longest_entry_per_id():
    evs = [{"id": 1, "t": 10, "dur": 40}, {"id": 1, "t": 10, "dur": 120}, {"id": 2, "t": 900, "dur": 30}, {"id": 0, "t": 5, "dur": 999}]
    out = interactions(evs)
    assert [e["dur"] for e in out] == [120, 30]


def test_lcp_phases_image_and_text():
    assert lcp_phases(100, 1500, 300, 800) == {"ttfb": 100, "load_delay": 200, "load_duration": 500, "render_delay": 700}
    assert lcp_phases(100, 600) == {"ttfb": 100, "load_delay": 0, "load_duration": 0, "render_delay": 500}
