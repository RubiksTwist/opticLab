"""Write the benchmark comparison into index.html from a benchmark data file.

    python tools/build_home_charts.py data/benchmark-2026-11-28.json

The block sits between the benchmark:home markers. The section's heading and paragraph name the model and the month,
so edit those by hand when the data file changes.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SIDES = (("db", "OPTIC"), ("web", "Web search"))


def row(name: str, better: str, value: dict, text: dict) -> str:
    top = max(value.values())
    bars = "".join(
        f'<div class="vs__line s-{side}"><dt>{label}</dt><dd><span class="vs__bar" style="--v:{value[side] / top * 100:.1f}%"></span>'
        f'<span class="vs__v">{text[side]}</span></dd></div>' for side, label in SIDES)
    return f'            <li><p class="vs__name">{name}</p><p class="vs__better">{better}</p><dl>{bars}</dl></li>'


def main() -> None:
    data = json.loads((ROOT / sys.argv[1]).read_text(encoding="utf-8"))
    supported = {s: sum(r["supported"][s] for r in data["rounds"]) for s, _ in SIDES}
    calls, tokens, seconds = ({s: sum(r["cost"][s][key] for r in data["rounds"]) for s, _ in SIDES}
                              for key in ("tool_calls", "all_tokens", "wall_seconds"))
    rows = "\n".join((
        row("Supported links", "More is better", supported, {s: f"{n:,}" for s, n in supported.items()}),
        row("Tool calls", "Fewer is better", calls, {s: f"{n:,}" for s, n in calls.items()}),
        row("Tokens", "Fewer is better", tokens, {s: f"{n / 1e6:.1f}M" for s, n in tokens.items()}),
        row("Time", "Less is better", seconds, {s: f"{n / 60:.0f} min" for s, n in seconds.items()}),
    ))
    block = (f'<ul class="vs">\n{rows}\n          </ul>\n          <p class="vs__note">Web search found {data["overlap"]["web_only"]} '
             "supported links that OPTIC missed. Most of the token gap is web search re-reading the pages it fetched.</p>")
    page = ROOT / "index.html"
    text, n = re.subn(r"(<!-- benchmark:home -->).*?(<!-- /benchmark:home -->)",
                      lambda m: f"{m[1]}\n          {block}\n          {m[2]}", page.read_bytes().decode("utf-8"), flags=re.S)
    if n != 1:
        sys.exit("index.html: expected one benchmark:home block")
    page.write_bytes(text.encode("utf-8"))


main()
