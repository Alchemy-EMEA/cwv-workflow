"""A short, printable report from the saved snapshots: where the site stands now against its baseline, page by page,
plus the lab findings if you have run the lab commands. Edit the wording before you send it; the numbers are the
point, the narrative is yours.

PDF: pass --pdf and the HTML is printed with headless Chrome (found on the usual paths, or set CHROME_PATH).
"""
import html
import os
import shutil
import subprocess
from pathlib import Path

from . import store
from .compare import METRICS, matrix
from .scoring import rate

TEMPLATE = (Path(__file__).parent / "templates" / "report.html").read_text()
CHROME_PATHS = ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "google-chrome", "chromium", "chrome"]


def _cell(m, v, emphasise=False):
    if v is None:
        return '<td class="num muted">-</td>'
    cls = "good" if rate(m, v) == "good" else "bad"
    return f'<td class="num {cls}{" strong" if emphasise else ""}">{METRICS[m][1](v)}</td>'


def _headline(site):
    cells = []
    for ff in ("mobile", "desktop"):
        for m in METRICS:
            dates, _, _, origin = matrix(site, m, ff)
            if not dates:
                continue
            first, last = origin.get(dates[0]), origin.get(dates[-1])
            fmt = METRICS[m][1]
            was = f'<span class="was">was {fmt(first)} on {dates[0]}</span>' if first is not None and len(dates) > 1 else ""
            cells.append(f'<div class="cell"><div class="k">{METRICS[m][0]} · {ff}</div>'
                         f'<div class="v {"good" if rate(m, last) == "good" else "bad"}">{fmt(last) if last is not None else "-"}</div>{was}</div>')
    return '<div class="band">' + "".join(cells) + "</div>"


def _table(site, m, ff, max_dates=4):
    dates, order, rows, origin = matrix(site, m, ff)
    if not dates:
        return ""
    show = dates if len(dates) <= max_dates else [dates[0]] + dates[-(max_dates - 1):]
    head = "".join(f'<th class="num">{d}</th>' for d in show)
    body = [f"<tr class=\"sub\"><td>Whole site</td>{''.join(_cell(m, origin.get(d), d == show[-1]) for d in show)}</tr>"]
    for key in order:
        if all(rows[key].get(d) is None for d in show):
            continue
        body.append(f"<tr><td>{html.escape(key[1])}<span class=\"type\">{html.escape(key[0])}</span></td>"
                    + "".join(_cell(m, rows[key].get(d), d == show[-1]) for d in show) + "</tr>")
    return (f"<h3>{METRICS[m][0]}, {ff}</h3><table><thead><tr><th>Page</th>{head}</tr></thead>"
            f"<tbody>{''.join(body)}</tbody></table>")


def _lab(site):
    parts = []
    _, cls = store.latest(site, "cls")
    if cls:
        rows = "".join(f"<tr><td>{html.escape(r['path'])}</td><td class=\"num\">{r['worst']:.3f}</td><td>{r['worst_viewport']}</td>"
                       f"<td>{html.escape(', '.join(c for c, _ in r['culprits'][:2]))}</td></tr>" for r in cls["summary"])
        parts.append(f"<h3>Layout shift in the lab (desktop)</h3><table><thead><tr><th>Page</th><th class=\"num\">Worst CLS</th>"
                     f"<th>Screen</th><th>Shifting element</th></tr></thead><tbody>{rows}</tbody></table>")
    _, inp = store.latest(site, "inp")
    if inp:
        rows = "".join(f"<tr><td>{html.escape(r['path'])}</td><td class=\"num\">{(r['worst_ms'] or 0):.0f}ms</td>"
                       f"<td>{html.escape((r['worst'] or {}).get('target') or '-')}</td>"
                       f"<td>{html.escape(r['scripts'][0][0] if r['scripts'] else '-')}</td></tr>" for r in inp["results"])
        parts.append(f"<h3>Slowest tap in the lab (mobile, CPU {inp['cpu_slowdown']}x slower)</h3><table><thead><tr><th>Page</th>"
                     f"<th class=\"num\">Worst</th><th>Tapped</th><th>Busiest script</th></tr></thead><tbody>{rows}</tbody></table>")
    _, lcp = store.latest(site, "lcp")
    if lcp:
        rows = "".join(f"<tr><td>{html.escape(r['path'])}</td><td>{r['device']}</td><td class=\"num\">{r['lcp_ms']}ms</td>"
                       f"<td>{html.escape('; '.join(r['flags']) or 'none')}</td></tr>" for r in lcp["results"])
        parts.append(f"<h3>Largest paint in the lab</h3><table><thead><tr><th>Page</th><th>Device</th><th class=\"num\">LCP</th>"
                     f"<th>Flags</th></tr></thead><tbody>{rows}</tbody></table>")
    return "".join(parts)


def build(site, title=None, pdf=False):
    dates = [d for d, _ in store.snapshots(site, "field")]
    if not dates:
        raise SystemExit("No field snapshots yet. Run `cwv field` first.")
    tables = "".join(_table(site, m, ff) for m in METRICS for ff in ("mobile", "desktop"))
    releases = "".join(f"<li>{html.escape(r)}</li>" for r in site.release_dates)
    page = (TEMPLATE.replace("{{title}}", html.escape(title or f"{site.name}: Core Web Vitals"))
            .replace("{{date}}", dates[-1]).replace("{{baseline}}", dates[0]).replace("{{site}}", html.escape(site.base_url))
            .replace("{{headline}}", _headline(site)).replace("{{tables}}", tables)
            .replace("{{lab}}", _lab(site) or "<p class=\"muted\">No lab runs saved yet.</p>")
            .replace("{{releases}}", f"<ul>{releases}</ul>" if releases else "<p class=\"muted\">None recorded in the site config.</p>"))
    out = Path(site.data_dir) / dates[-1] / "report.html"
    out.write_text(page)
    if pdf:
        chrome = os.environ.get("CHROME_PATH") or next((c for c in CHROME_PATHS if Path(c).exists() or shutil.which(c)), None)
        if not chrome:
            raise SystemExit("Chrome not found for PDF output; set CHROME_PATH.")
        subprocess.run([chrome, "--headless", "--disable-gpu", "--no-pdf-header-footer",
                        f"--print-to-pdf={out.with_suffix('.pdf')}", out.resolve().as_uri()], check=True, capture_output=True)
        return out.with_suffix(".pdf")
    return out
