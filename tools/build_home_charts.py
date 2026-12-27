"""Write the benchmark result into index.html from the data file that /benchmark uses.

    python tools/build_home_charts.py

It fills three blocks: the line on the first screen, the section heading, and the bars with their note.
"""
import json
import re
import sys

from build_benchmark import ARMS, DATA, ROOT, everything, latest_scores, totals, without


def row(name: str, better: str, value: dict, text) -> str:
    top = max(value.values())
    bars = "".join(
        f'<div class="vs__line s-{arm[:-2] if arm.endswith("55") else arm}"><dt>{label}</dt><dd><span class="vs__bar" style="--v:{value[arm] / top * 100:.1f}%"></span>'
        f'<span class="vs__v">{text(value[arm])}</span></dd></div>' for arm, label in ARMS.items())
    return f'            <li><p class="vs__name">{name}</p><p class="vs__better">{better}</p><dl>{bars}</dl></li>'


def main() -> None:
    data = json.loads(DATA.read_text(encoding="utf-8"))
    latest_scores(data)
    rounds = everything(data)
    t = totals(rounds)
    each = lambda key: {a: t[a][key] for a in ARMS}
    found, shares = each("supported"), each("precision").values()
    questions = sum(len(r["questions"]) for r in rounds)
    blocks = {
        "hero": f'<a class="hero__proof" href="#benchmark"><span><b>{found["db"]}</b> sourced answers with OPTIC</span> <span><b>{found["web"]}</b> with web search, same {questions} questions</span></a>',
        "heading": '<h2 class="span-7" id="benchmark-h">OPTIC helped both Claude models find more</h2>',
        "home": "\n".join((
            '<ul class="vs">',
            row("Sourced answers", "More is better", found, str),
            row("Time", "Less is better", each("wall_seconds"), lambda v: f"{v / 60:.0f} min"),
            row("Tokens", "Fewer is better", each("all_tokens"), lambda v: f"{v / 1e6:.1f}M"),
            "          </ul>",
            f'          <p class="vs__note">The checker accepted {min(shares):.0%} to {max(shares):.0%} of the answers in every setup. One question, about the Windows command line (<code>cmd</code>), '
            f'adds a lot to the lead. Without it, Opus 5.6 found {without(rounds, "cmd", "db")} against {without(rounds, "cmd", "web")}, and Opus 5.5 found {without(rounds, "cmd", "db55")} against {without(rounds, "cmd", "web55")}. '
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
