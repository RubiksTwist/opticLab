"""Write the benchmark result into index.html from the data file that /benchmark uses.

    python tools/build_home_charts.py

It fills three blocks: the line on the first screen, the section heading, and the bars with their note.
"""
import json
import re
import sys

from build_benchmark import DATA, ROOT, SIDES, totals

NAMES = {"db": "OPTIC", "web": "Web search"}


def row(name: str, better: str, value: dict, text) -> str:
    top = max(value.values())
    bars = "".join(
        f'<div class="vs__line s-{side}"><dt>{label}</dt><dd><span class="vs__bar" style="--v:{value[side] / top * 100:.1f}%"></span>'
        f'<span class="vs__v">{text(value[side])}</span></dd></div>' for side, label in NAMES.items())
    return f'            <li><p class="vs__name">{name}</p><p class="vs__better">{better}</p><dl>{bars}</dl></li>'


def main() -> None:
    sets = json.loads(DATA.read_text(encoding="utf-8"))["sets"]
    new, again = totals(sets["new"]["rounds"]), totals(sets["repeat"]["rounds"])
    each = lambda key: {s: new[s][key] for s, _ in SIDES}
    found = each("supported")
    item, lead = max(((r["items"][q], v["db"] - v["web"]) for r in sets["new"]["rounds"] for q, v in r["questions"].items()), key=lambda x: x[1])
    blocks = {
        "hero": f'<a class="hero__proof" href="#benchmark"><span><b>{found["db"]}</b> sourced answers with OPTIC</span> <span><b>{found["web"]}</b> with web search, same 15 questions</span></a>',
        "heading": f'<h2 class="span-7" id="benchmark-h">OPTIC found {found["db"]} sourced answers. Web search found {found["web"]}.</h2>',
        "home": "\n".join((
            '<ul class="vs">',
            row("Sourced answers", "More is better", found, str),
            row("Share the checker accepted", "More is better", each("precision"), lambda v: f"{v:.0%}"),
            row("Time", "Less is better", each("wall_seconds"), lambda v: f"{v / 60:.0f} min"),
            row("Tokens", "Fewer is better", each("all_tokens"), lambda v: f"{v / 1e6:.1f}M"),
            "          </ul>",
            f'          <p class="vs__note">One question, about the Windows command line (<code>{item}</code>), gives {lead} of OPTIC\'s {found["db"] - found["web"]} extra answers. '
            f'On 15 older questions the gap was smaller, {again["db"]["supported"]} against {again["web"]["supported"]}. '
            "Web search also used a smaller model to read pages, and its tokens are not counted here.</p>")),
    }
    page = ROOT / "index.html"
    text = page.read_bytes().decode("utf-8")
    for name, block in blocks.items():
        text, n = re.subn(rf"(<!-- benchmark:{name} -->).*?(<!-- /benchmark:{name} -->)", lambda m: m[1] + block + m[2], text, flags=re.S)
        if n != 1:
            sys.exit(f"index.html: expected one benchmark:{name} block")
    page.write_bytes(text.encode("utf-8"))


main()
