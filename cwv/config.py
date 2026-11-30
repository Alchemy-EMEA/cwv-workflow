"""Site configuration: one YAML file per site. See sites/example.yaml for every option.

Lab device matrix: each lab command (lcp, cls, inp) runs on phones, tablets and desktops, at one or more screen sizes
for each. A device is a size plus what goes with it: pixel density, touch, a phone, tablet or desktop user agent and
a CPU slowdown. The defaults are below; `lab.devices` in the site config replaces them per device.
"""
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

KINDS = ("mobile", "tablet", "desktop")
# Field data form factors, in report order. "all-devices" is CrUX's figure for every device combined.
FORM_FACTORS = ("mobile", "desktop", "tablet", "all-devices")

DESKTOP_VIEWPORTS = [(1280, 720), (1366, 768), (1440, 900), (1536, 864), (1920, 1080)]
CHROME_UA_DESKTOP = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                     "(KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36")
CHROME_UA_MOBILE = ("Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/141.0.0.0 Mobile Safari/537.36")
# Chrome on an Android tablet: the phone user agent without "Mobile", which is how sites tell the two apart.
CHROME_UA_TABLET = ("Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36")

# Google's field data comes from Chrome, and Chrome on iPhone and iPad isn't in it, so the phone and tablet sizes are
# common Android ones. The first size of each device is the one `--sizes first` uses (the INP default).
# CPU slowdown: 4x for a mid-range phone (as Lighthouse), 2x for a tablet, none on desktop (as Lighthouse desktop).
DEFAULT_DEVICES = {
    "mobile": {"sizes": [(412, 915, 2.625), (360, 800, 3.0)], "cpu_slowdown": 4, "user_agent": CHROME_UA_MOBILE},
    "tablet": {"sizes": [(800, 1280, 2.0)], "cpu_slowdown": 2, "user_agent": CHROME_UA_TABLET},
    "desktop": {"sizes": [(w, h, 1.0) for w, h in DESKTOP_VIEWPORTS], "cpu_slowdown": 1, "user_agent": CHROME_UA_DESKTOP},
}


@dataclass(frozen=True)
class Device:
    """One lab device: a kind (mobile, tablet, desktop) at one screen size."""
    kind: str
    width: int
    height: int
    dpr: float
    user_agent: str
    cpu_slowdown: int = 1

    @property
    def touch(self):
        """Phones and tablets get a touch screen, mobile viewport handling and taps; desktops a mouse and keyboard."""
        return self.kind != "desktop"

    @property
    def viewport(self):
        return f"{self.width}x{self.height}"

    @property
    def name(self):
        return f"{self.kind} {self.viewport}"


def parse_viewport(s):
    """'1366x768' -> (1366, 768)."""
    m = re.fullmatch(r"\s*(\d{2,5})\s*[xX]\s*(\d{2,5})\s*", str(s))
    if not m:
        raise ValueError(f"viewport {s!r}: expected WIDTHxHEIGHT, e.g. 1366x768")
    return int(m.group(1)), int(m.group(2))


def kind_for_width(width):
    """Device for a bare screen size: under 600px wide is a phone, under 1024px a tablet, otherwise a desktop."""
    return "mobile" if width < 600 else "tablet" if width < 1024 else "desktop"


def _size(v, default_dpr):
    """A size from YAML: [w, h], [w, h, dpr], "WxH" or {width, height, dpr}."""
    if isinstance(v, dict):
        return int(v["width"]), int(v["height"]), float(v.get("dpr", default_dpr))
    if isinstance(v, str):
        w, h = parse_viewport(v)
        return w, h, float(default_dpr)
    v = list(v)
    return int(v[0]), int(v[1]), float(v[2] if len(v) > 2 else default_dpr)


def _default_devices():
    return {k: {"sizes": list(d["sizes"]), "cpu_slowdown": d["cpu_slowdown"], "user_agent": d["user_agent"]}
            for k, d in DEFAULT_DEVICES.items()}


@dataclass
class Site:
    name: str
    base_url: str
    page_types: dict            # type -> [path, ...]
    data_dir: Path
    classify: list = field(default_factory=list)       # [(type, compiled regex)] for sweep
    sweep_seeds: list = field(default_factory=lambda: ["/"])
    sweep_per_type: int = 3
    device_config: dict = field(default_factory=_default_devices)   # kind -> {sizes: [(w, h, dpr)], cpu_slowdown, user_agent}
    consent_accept: str | None = None
    interactions: list = field(default_factory=list)   # [{name, selector | role+label}]
    release_dates: list = field(default_factory=list)  # ["YYYY-MM-DD: what shipped"], shown on reports

    # Older attribute names, kept so existing scripts keep working.
    @property
    def desktop_viewports(self):
        return [(w, h) for w, h, _ in self.device_config["desktop"]["sizes"]]

    @property
    def mobile(self):
        w, h, dpr = self.device_config["mobile"]["sizes"][0]
        return {"width": w, "height": h, "dpr": dpr}

    @property
    def cpu_slowdown(self):
        return self.device_config["mobile"]["cpu_slowdown"]

    @property
    def ua_desktop(self):
        return self.device_config["desktop"]["user_agent"]

    @property
    def ua_mobile(self):
        return self.device_config["mobile"]["user_agent"]

    def url(self, path):
        return self.base_url.rstrip("/") + (path if path.startswith("/") else "/" + path)

    def targets(self, only_type=None):
        """[(page_type, path)] from page_types, optionally one type only."""
        return [(t, p) for t, paths in self.page_types.items() if not only_type or t == only_type for p in paths]

    def type_of(self, path):
        """Page type for a discovered path: first matching classify rule, else the first path segment."""
        for t, rx in self.classify:
            if rx.search(path):
                return t
        seg = [s for s in path.split("/") if s]
        return "homepage" if not seg else seg[0] + ("/*" if len(seg) > 1 else "")

    def device(self, kind, width=None, height=None, dpr=None):
        """A Device of this kind: its first configured size, or the size given (at the kind's pixel density)."""
        c = self.device_config[kind]
        w0, h0, d0 = c["sizes"][0]
        return Device(kind, width or w0, height or h0, dpr or d0, c["user_agent"], c["cpu_slowdown"])

    def devices(self, kinds=None, viewports=None, sizes="all"):
        """The lab device matrix, as a list of Device.

        kinds: device kinds to run ("mobile", "tablet", "desktop", or "all"); default all three.
        viewports: [(w, h)] to use instead of the configured sizes. With kinds given, each size runs on each kind;
            without, the kind comes from the width (kind_for_width), so 1366x768 is a desktop and 360x800 a phone.
        sizes: "all" for every configured size of each kind, "first" for the first size only.
        """
        if kinds is not None:
            unknown = set(kinds) - set(KINDS) - {"all"}
            if unknown:
                raise ValueError(f"unknown device {sorted(unknown)}; use {', '.join(KINDS)} or all")
            kinds = list(KINDS) if "all" in kinds else [k for k in KINDS if k in kinds]
        if sizes not in ("all", "first"):
            raise ValueError(f"sizes {sizes!r}: use all or first")
        out = []
        if viewports:
            for w, h in viewports:
                for k in (kinds or [kind_for_width(w)]):
                    out.append(self.device(k, w, h))
        else:
            for k in kinds or KINDS:
                configured = self.device_config[k]["sizes"]
                for w, h, d in (configured[:1] if sizes == "first" else configured):
                    out.append(self.device(k, w, h, d))
        return list(dict.fromkeys(out))

    def resolve_devices(self, items=None, sizes="all"):
        """Devices from a mixed list: Device objects, kind names ("mobile", "all") or (w, h) sizes (kind from width).
        None means every kind. Lets older callers keep passing ("mobile", "desktop") or desktop viewport tuples."""
        if items is None:
            return self.devices(sizes=sizes)
        out = []
        for it in items:
            if isinstance(it, Device):
                out.append(it)
            elif isinstance(it, str):
                out += self.devices([it], sizes=sizes)
            else:
                out += self.devices(viewports=[tuple(it)[:2]])
        return list(dict.fromkeys(out))


def _device_config(lab):
    """Device settings from the `lab` section. New form: lab.devices.<kind>.{sizes, dpr, cpu_slowdown, user_agent}.
    The older keys still apply: lab.mobile (the first phone size), lab.desktop_viewports, lab.cpu_slowdown (phones),
    lab.user_agent_mobile and lab.user_agent_desktop. Where both are given, lab.devices wins."""
    cfg = _default_devices()
    if lab.get("mobile"):
        w, h, d = cfg["mobile"]["sizes"][0]
        m = lab["mobile"]
        cfg["mobile"]["sizes"][0] = (int(m.get("width", w)), int(m.get("height", h)), float(m.get("dpr", d)))
    if lab.get("desktop_viewports"):
        cfg["desktop"]["sizes"] = [_size(v, 1.0) for v in lab["desktop_viewports"]]
    if "cpu_slowdown" in lab:
        cfg["mobile"]["cpu_slowdown"] = int(lab["cpu_slowdown"])
    if lab.get("user_agent_mobile"):
        cfg["mobile"]["user_agent"] = lab["user_agent_mobile"]
    if lab.get("user_agent_desktop"):
        cfg["desktop"]["user_agent"] = lab["user_agent_desktop"]
    for kind, d in (lab.get("devices") or {}).items():
        if kind not in KINDS:
            raise ValueError(f"lab.devices.{kind}: use one of {', '.join(KINDS)}")
        d = d or {}
        c = cfg[kind]
        if "sizes" in d:
            c["sizes"] = [_size(v, d.get("dpr", c["sizes"][0][2])) for v in d["sizes"] or []]
            if not c["sizes"]:
                raise ValueError(f"lab.devices.{kind}.sizes: give at least one size")
        elif "dpr" in d:
            c["sizes"] = [(w, h, float(d["dpr"])) for w, h, _ in c["sizes"]]
        if "cpu_slowdown" in d:
            c["cpu_slowdown"] = int(d["cpu_slowdown"])
        if d.get("user_agent"):
            c["user_agent"] = d["user_agent"]
    return cfg


def load(path):
    path = Path(path)
    raw = yaml.safe_load(path.read_text())
    for key in ("name", "base_url", "page_types"):
        if key not in raw:
            raise ValueError(f"{path}: missing '{key}'")
    lab = raw.get("lab", {}) or {}
    sweep = raw.get("sweep", {}) or {}
    return Site(
        name=raw["name"],
        base_url=raw["base_url"].rstrip("/"),
        page_types={t: list(p) for t, p in raw["page_types"].items()},
        data_dir=(path.parent / raw.get("data_dir", f"../data/{raw['name']}")).resolve(),
        classify=[(c["type"], re.compile(c["pattern"])) for c in sweep.get("classify", [])],
        sweep_seeds=sweep.get("seeds", ["/"]),
        sweep_per_type=sweep.get("per_type", 3),
        device_config=_device_config(lab),
        consent_accept=(raw.get("consent") or {}).get("accept"),
        interactions=raw.get("interactions", []) or [],
        release_dates=raw.get("releases", []) or [],
    )
