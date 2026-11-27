"""Site configuration: one YAML file per site. See sites/example.yaml for every option."""
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

DESKTOP_VIEWPORTS = [(1280, 720), (1366, 768), (1440, 900), (1536, 864), (1920, 1080)]
CHROME_UA_DESKTOP = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                     "(KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36")
CHROME_UA_MOBILE = ("Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/141.0.0.0 Mobile Safari/537.36")


@dataclass
class Site:
    name: str
    base_url: str
    page_types: dict            # type -> [path, ...]
    data_dir: Path
    classify: list = field(default_factory=list)       # [(type, compiled regex)] for sweep
    sweep_seeds: list = field(default_factory=lambda: ["/"])
    sweep_per_type: int = 3
    desktop_viewports: list = field(default_factory=lambda: list(DESKTOP_VIEWPORTS))
    mobile: dict = field(default_factory=lambda: {"width": 412, "height": 915, "dpr": 2.625})
    cpu_slowdown: int = 4
    ua_desktop: str = CHROME_UA_DESKTOP
    ua_mobile: str = CHROME_UA_MOBILE
    consent_accept: str | None = None
    interactions: list = field(default_factory=list)   # [{name, selector | role+label}]
    release_dates: list = field(default_factory=list)  # ["YYYY-MM-DD: what shipped"], shown on reports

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


def load(path):
    path = Path(path)
    raw = yaml.safe_load(path.read_text())
    for key in ("name", "base_url", "page_types"):
        if key not in raw:
            raise ValueError(f"{path}: missing '{key}'")
    lab = raw.get("lab", {}) or {}
    sweep = raw.get("sweep", {}) or {}
    site = Site(
        name=raw["name"],
        base_url=raw["base_url"].rstrip("/"),
        page_types={t: list(p) for t, p in raw["page_types"].items()},
        data_dir=(path.parent / raw.get("data_dir", f"../data/{raw['name']}")).resolve(),
        classify=[(c["type"], re.compile(c["pattern"])) for c in sweep.get("classify", [])],
        sweep_seeds=sweep.get("seeds", ["/"]),
        sweep_per_type=sweep.get("per_type", 3),
        consent_accept=(raw.get("consent") or {}).get("accept"),
        interactions=raw.get("interactions", []) or [],
        release_dates=raw.get("releases", []) or [],
    )
    if "desktop_viewports" in lab:
        site.desktop_viewports = [tuple(v) for v in lab["desktop_viewports"]]
    site.mobile.update(lab.get("mobile", {}) or {})
    site.cpu_slowdown = lab.get("cpu_slowdown", site.cpu_slowdown)
    site.ua_desktop = lab.get("user_agent_desktop", site.ua_desktop)
    site.ua_mobile = lab.get("user_agent_mobile", site.ua_mobile)
    return site
