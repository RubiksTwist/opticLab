"""Write the two benchmark column charts into index.html from data/benchmark-2026-11-28.json.

Run from the opticlab folder:  py -3.13 tools/build_home_charts.py data/benchmark-2026-11-28.json index.html
Each chart: an SVG of gridlines and bars (4px rounded data-end, square baseline, 24px wide, 2px apart),
HTML tick labels, and one focusable hit target per round that carries both series for the tooltip.
"""
import json
import re
import sys
from pathlib import Path

d = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
page = Path(sys.argv[2])
R = d["rounds"]
SIDES = ("db", "web")


def plot(key, vmax, ticks, fmt, unit):
    n, G = len(R), 8.0          # G: the y-axis gutter, in % of the plot's width
    W = (100 - G) / n
    grid = "".join(
        f'<line class="{"base" if t == 0 else "grid"}" x1="{G}%" x2="100%" y1="{100 - t / vmax * 100:.2f}%" y2="{100 - t / vmax * 100:.2f}%"/>'
        f'<text class="tick" x="0" y="{100 - t / vmax * 100:.2f}%" dy="{"0" if t == 0 else "4"}">{fmt(t)}</text>'
        for t in ticks)
    groups = []
    for i, r in enumerate(R):
        rects = []
        for j, s in enumerate(SIDES):
            v = r["cost"][s][key] / vmax * 100
            dx = -25 if j == 0 else 1
            rects.append(
                f'<rect class="b-{s}" x="50%" y="{100 - v:.2f}%" width="24" height="{v:.2f}%" rx="4" transform="translate({dx} 0)"/>'
                f'<rect class="b-{s}" x="50%" y="100%" width="24" height="4" transform="translate({dx} -4)"/>'
            )
        rects.append(f'<text class="xl" x="50%" y="100%" dy="22">{r["round"]}</text>')
        groups.append(f'<svg x="{G + i * W:.2f}%" width="{W:.2f}%" overflow="visible">{"".join(rects)}</svg>')
    hits = []
    for r in R:
        v = {s: r["cost"][s][key] for s in SIDES}
        hits.append(
            f'<div class="cc__group" tabindex="0" role="img" data-tip="Round {r["round"]}|{v["db"]:,}|{v["web"]:,}" '
            f'aria-label="Round {r["round"]}: OPTIC MCP {v["db"]:,} {unit}, web search {v["web"]:,} {unit}"></div>'
        )
    return (
        '<div class="cc__plot">\n'
        f'              <svg class="cc__svg" aria-hidden="true" focusable="false">{grid}{"".join(groups)}</svg>\n'
        '              <div class="cc__hits"><span class="cc__gutter" aria-hidden="true"></span>' + "".join(hits) + '</div>\n'
        "            </div>"
    )


charts = [
    plot("all_tokens", 3.2e6, [0, 1e6, 2e6, 3e6], lambda v: "0" if not v else f"{v / 1e6:.0f}M", "tokens"),
    plot("tool_calls", 70, [0, 20, 40, 60], lambda v: f"{v:.0f}", "tool calls"),
]
html = page.read_bytes().decode("utf-8")
blocks = list(re.finditer(r'<div class="cc__plot">.*?\n            </div>', html, flags=re.S))
assert len(blocks) == 2, len(blocks)
for m, new in reversed(list(zip(blocks, charts))):
    html = html[: m.start()] + new + html[m.end():]
page.write_bytes(html.encode("utf-8"))
print("wrote 2 charts")
