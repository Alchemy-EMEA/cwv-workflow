from pathlib import Path

import pytest

from cwv import cli, config

EXAMPLE = Path(__file__).parent.parent / "sites" / "example.yaml"


def site_from(tmp_path, lab_yaml):
    f = tmp_path / "s.yaml"
    f.write_text("name: s\nbase_url: https://example.com\npage_types: {homepage: [/]}\n" + lab_yaml)
    return config.load(f)


def names(devices):
    return [d.name for d in devices]


def test_default_matrix_covers_phone_tablet_desktop():
    s = config.load(EXAMPLE)
    assert names(s.devices()) == ["mobile 412x915", "mobile 360x800", "tablet 800x1280", "desktop 1280x720",
                                  "desktop 1366x768", "desktop 1440x900", "desktop 1536x864", "desktop 1920x1080"]
    assert names(s.devices(sizes="first")) == ["mobile 412x915", "tablet 800x1280", "desktop 1280x720"]


def test_device_settings_follow_the_kind():
    s = config.load(EXAMPLE)
    phone, tablet, desktop = s.devices(sizes="first")
    assert phone.touch and phone.dpr == 2.625 and phone.cpu_slowdown == 4 and "Mobile" in phone.user_agent
    assert tablet.touch and tablet.cpu_slowdown == 2 and "Android" in tablet.user_agent and "Mobile" not in tablet.user_agent
    assert not desktop.touch and desktop.dpr == 1 and desktop.cpu_slowdown == 1 and "Macintosh" in desktop.user_agent


def test_choose_devices_and_viewports():
    s = config.load(EXAMPLE)
    assert names(s.devices(["mobile"])) == ["mobile 412x915", "mobile 360x800"]
    assert names(s.devices(["desktop", "tablet"], sizes="first")) == ["tablet 800x1280", "desktop 1280x720"]
    assert len(s.devices(["all"])) == 8
    # a bare size: the width picks the device, as the old desktop-only --viewport 1366x768 did
    assert names(s.devices(viewports=[(1366, 768), (375, 667), (768, 1024)])) == [
        "desktop 1366x768", "mobile 375x667", "tablet 768x1024"]
    # a size with devices named runs on each
    assert names(s.devices(["mobile", "tablet"], [(600, 960)])) == ["mobile 600x960", "tablet 600x960"]
    assert s.devices(viewports=[(375, 667)])[0].dpr == 2.625   # the phone's pixel density
    with pytest.raises(ValueError):
        s.devices(["watch"])


def test_resolve_devices_accepts_older_call_styles():
    s = config.load(EXAMPLE)
    assert names(s.resolve_devices(("mobile", "desktop"), sizes="first")) == ["mobile 412x915", "desktop 1280x720"]
    assert names(s.resolve_devices([(1366, 768)])) == ["desktop 1366x768"]    # cls.run(site, targets, [(w, h)])
    assert len(s.resolve_devices(None)) == 8


def test_parse_viewport():
    assert config.parse_viewport("1366x768") == (1366, 768)
    assert config.parse_viewport(" 360X800 ") == (360, 800)
    for bad in ("1366", "1366x", "axb", "1366*768"):
        with pytest.raises(ValueError):
            config.parse_viewport(bad)


def test_legacy_lab_keys_still_apply(tmp_path):
    s = site_from(tmp_path, """lab:
  cpu_slowdown: 6
  mobile: { width: 393, height: 873, dpr: 2.75 }
  desktop_viewports: [[1366, 768], [1920, 1080]]
  user_agent_desktop: my-desktop-ua
""")
    assert s.mobile == {"width": 393, "height": 873, "dpr": 2.75} and s.cpu_slowdown == 6
    assert s.desktop_viewports == [(1366, 768), (1920, 1080)] and s.ua_desktop == "my-desktop-ua"
    assert names(s.devices()) == ["mobile 393x873", "mobile 360x800", "tablet 800x1280", "desktop 1366x768",
                                  "desktop 1920x1080"]


def test_lab_devices_section(tmp_path):
    s = site_from(tmp_path, """lab:
  cpu_slowdown: 6            # older key; lab.devices wins
  devices:
    mobile:  { cpu_slowdown: 3, dpr: 3, sizes: [[390, 844], [360, 780, 4]] }
    tablet:  { sizes: ["820x1180"], user_agent: my-tablet-ua }
    desktop: { cpu_slowdown: 2, sizes: [{ width: 1440, height: 900 }] }
""")
    phones = s.devices(["mobile"])
    assert [(d.viewport, d.dpr, d.cpu_slowdown) for d in phones] == [("390x844", 3.0, 3), ("360x780", 4.0, 3)]
    tablet, = s.devices(["tablet"])
    assert tablet.viewport == "820x1180" and tablet.user_agent == "my-tablet-ua" and tablet.dpr == 2.0
    desktop, = s.devices(["desktop"])
    assert desktop.viewport == "1440x900" and desktop.cpu_slowdown == 2


def test_lab_devices_rejects_unknown_or_empty(tmp_path):
    with pytest.raises(ValueError):
        site_from(tmp_path, "lab:\n  devices:\n    watch: { sizes: [[200, 200]] }\n")
    with pytest.raises(ValueError):
        site_from(tmp_path, "lab:\n  devices:\n    tablet: { sizes: [] }\n")


def test_cli_device_flags():
    s = config.load(EXAMPLE)
    p = cli.build_parser()
    pick = lambda argv, default="all": names(cli.lab_devices(s, p.parse_args(argv), default))
    assert pick(["lcp", "x.yaml", "--device", "desktop"])[0] == "desktop 1280x720"
    assert pick(["lcp", "x.yaml", "--device", "mobile", "--device", "tablet"]) == [
        "mobile 412x915", "mobile 360x800", "tablet 800x1280"]
    assert pick(["cls", "x.yaml", "--viewport", "1366x768"]) == ["desktop 1366x768"]   # as before
    assert pick(["cls", "x.yaml", "--viewport", "360x800", "--viewport", "1920x1080"]) == [
        "mobile 360x800", "desktop 1920x1080"]
    assert pick(["inp", "x.yaml"], "first") == ["mobile 412x915", "tablet 800x1280", "desktop 1280x720"]
    assert len(pick(["inp", "x.yaml", "--sizes", "all"], "first")) == 8
