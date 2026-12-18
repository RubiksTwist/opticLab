"""Build benchmark.html from the pooled OPTIC-vs-web-search eval.

    py -3.13 tools/build_benchmark.py --summary ../.cache/census_eval/pooled/summary.json

--summary refreshes data/benchmark-2026-11-28.json from the private eval output.
Without it, the page is rebuilt from the committed JSON.
"""
from __future__ import annotations

import argparse
import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "benchmark-2026-11-28.json"
PAGE = ROOT / "benchmark.html"

SIDES = (("db", "OPTIC MCP"), ("web", "Web search"))


def extract(summary: dict) -> dict:
    def side_cost(cost: dict) -> dict:
        u = cost["usage"]
        return {
            "tool_calls": cost["tool_calls"],
            "all_tokens": cost["all_tokens"],
            "cache_read_tokens": u["cache_read_input_tokens"],
            "fresh_tokens": u["input_tokens"] + u["output_tokens"] + u["cache_creation_input_tokens"],
            "wall_seconds": cost["wall_seconds"],
        }

    rounds = []
    for r in summary["rounds"]:
        fp = r["first_pass"]
        rounds.append({
            "round": r["round"],
            "questions": sorted(r["items"]),
            "supported": {s: fp[s]["supported"] for s, _ in SIDES},
            "submitted": {s: fp[s]["submitted"] for s, _ in SIDES},
            "cost": {s: side_cost(r["costs"][s]) for s, _ in SIDES},
        })
    fp = summary["first_pass"]
    cons = summary["profiles_unsupported"]
    return {
        "source": "OPTIC pooled eval, pre-registered 2026-11-28, five rounds, 15 questions",
        "model": "claude-opus-5-5",
        "rounds": rounds,
        "overlap": {"db_only": fp["db_only"], "both": fp["both"], "web_only": fp["web_only"]},
        "precision": {s: fp[s]["precision"] for s, _ in SIDES},
        "precision_profiles_unsupported": {s: cons[s]["precision"] for s, _ in SIDES},
    }


def total(d: dict, side: str, key: str) -> int:
    return sum(r["cost"][side][key] for r in d["rounds"])


def millions(n: float) -> str:
    return f"{n / 1e6:.1f}M"


NAME = {"db": "OPTIC MCP", "web": "web search"}


def columns(rounds: list[dict], value, vmax: float, ticks: list[float], fmt, unit: str) -> str:
    """Grouped columns, one group per round: an SVG of gridlines and 24px bars (4px rounded data-end,
    square at the baseline, 2px apart), and one focusable hit target per round that carries both series."""
    n, gut = len(rounds), 8.0
    w = (100 - gut) / n
    svg = []
    for t in ticks:
        y = 100 - t / vmax * 100
        svg.append(f'<line class="{"base" if t == 0 else "grid"}" x1="{gut}%" x2="100%" y1="{y:.2f}%" y2="{y:.2f}%"/>'
                   f'<text x="0" y="{y:.2f}%" dy="{0 if t == 0 else 4}">{html.escape(fmt(t))}</text>')
    hits = ['<span aria-hidden="true"></span>']
    for i, r in enumerate(rounds):
        rects = []
        for j, (s, _) in enumerate(SIDES):
            v = value(r, s) / vmax * 100
            dx = -25 if j == 0 else 1
            rects.append(f'<rect class="b-{s}" x="50%" y="{100 - v:.2f}%" width="24" height="{v:.2f}%" rx="4" transform="translate({dx} 0)"/>'
                         f'<rect class="b-{s}" x="50%" y="100%" width="24" height="4" transform="translate({dx} -4)"/>')
        rects.append(f'<text class="xl" x="50%" y="100%" dy="22">{r["round"]}</text>')
        svg.append(f'<svg x="{gut + i * w:.2f}%" width="{w:.2f}%" overflow="visible">{"".join(rects)}</svg>')
        vals = {s: value(r, s) for s, _ in SIDES}
        rows = "|".join(f"{vals[s]:,};{unit}, {NAME[s]};{s}" for s, _ in SIDES)
        label = f"Round {r['round']}: " + ", ".join(f"{NAME[s]} {vals[s]:,} {unit}" for s, _ in SIDES)
        hits.append(f'<div class="cc__group" tabindex="0" role="img" data-tip="Round {r["round"]}" data-rows="{html.escape(rows)}" aria-label="{html.escape(label)}"></div>')
    return ('<div class="cc"><div class="cc__plot">'
            f'<svg class="cc__svg" aria-hidden="true" focusable="false">{"".join(svg)}</svg>'
            f'<div class="cc__hits">{"".join(hits)}</div></div></div>')


def legend(extra: dict | None = None) -> str:
    extra = extra or {}
    return ('<div class="legend">' + "".join(
        f'<span class="s-{s}"><i></i>{html.escape(label)}{html.escape(extra.get(s, ""))}</span>' for s, label in SIDES) + "</div>")


def render(d: dict) -> str:
    rounds = d["rounds"]
    tok = {s: total(d, s, "all_tokens") for s, _ in SIDES}
    calls = {s: total(d, s, "tool_calls") for s, _ in SIDES}
    fresh = {s: total(d, s, "fresh_tokens") for s, _ in SIDES}
    cache = {s: total(d, s, "cache_read_tokens") for s, _ in SIDES}
    wall = {s: total(d, s, "wall_seconds") for s, _ in SIDES}
    sup = {s: sum(r["supported"][s] for r in rounds) for s, _ in SIDES}
    subm = {s: sum(r["submitted"][s] for r in rounds) for s, _ in SIDES}
    prec, cons = d["precision"], d["precision_profiles_unsupported"]
    ov = d["overlap"]
    name = dict(SIDES)

    token_chart = columns(rounds, lambda r, s: r["cost"][s]["all_tokens"], 3.2e6, [0, 1e6, 2e6, 3e6],
                          lambda v: f"{v / 1e6:.0f}M" if v else "0", "tokens")
    call_chart = columns(rounds, lambda r, s: r["cost"][s]["tool_calls"], 70, [0, 20, 40, 60], lambda v: f"{v:.0f}", "tool calls")
    sup_chart = columns(rounds, lambda r, s: r["supported"][s], 80, [0, 20, 40, 60, 80], lambda v: f"{v:.0f}", "supported links")

    comp_max = max(tok.values())
    comp_rows = []
    for s, label in SIDES:
        rows = f"{fresh[s]:,};fresh tokens;{s}|{cache[s]:,};cache-read tokens;cache"
        comp_rows.append(
            f'<div class="sb__row" tabindex="0" role="img" data-tip="{label}" data-rows="{rows}" '
            f'aria-label="{label}: {fresh[s]:,} fresh tokens and {cache[s]:,} cache-read tokens">'
            f'<span class="sb__name">{label}</span><span class="sb__track" aria-hidden="true">'
            f'<span class="s-{s}" style="width:{fresh[s] / comp_max * 100:.2f}%"></span>'
            f'<span class="s-cache" style="width:{cache[s] / comp_max * 100:.2f}%"></span></span>'
            f'<span class="sb__total">{millions(tok[s])}</span></div>'
        )
    comp_chart = '<div class="sb">' + "".join(comp_rows) + "</div>"

    ov_chart = (
        f'<div class="seg" role="img" aria-label="Supported links: {ov["db_only"]} found only by OPTIC, {ov["both"]} by both, {ov["web_only"]} only by web search">'
        f'<span class="s-db" style="--v:{ov["db_only"]}" tabindex="0" data-tip="Found only by OPTIC" data-rows="{ov["db_only"]};links;db">{ov["db_only"]}</span>'
        f'<span class="s-both" style="--v:{ov["both"]}" tabindex="0" data-tip="Found by both" data-rows="{ov["both"]};links;both">{ov["both"]}</span>'
        f'<span class="s-web" style="--v:{ov["web_only"]}" tabindex="0" data-tip="Found only by web search" data-rows="{ov["web_only"]};links;web">{ov["web_only"]}</span>'
        "</div>"
        '<div class="legend"><span class="s-db"><i></i>Only OPTIC</span><span class="s-both"><i></i>Both</span><span class="s-web"><i></i>Only web search</span></div>'
    )

    table_rows = "".join(
        f"<tr><td>{r['round']}</td><td>{', '.join(r['questions'])}</td>"
        + "".join(f"<td class=\"n\">{r['cost'][s]['all_tokens']:,}</td>" for s, _ in SIDES)
        + "".join(f"<td class=\"n\">{r['cost'][s]['tool_calls']}</td>" for s, _ in SIDES)
        + "".join(f"<td class=\"n\">{r['supported'][s]}</td>" for s, _ in SIDES)
        + "</tr>"
        for r in rounds
    )

    ratio_tok = tok["web"] / tok["db"]
    ratio_calls = calls["web"] / calls["db"]
    return TEMPLATE.format(
        tok_db=millions(tok["db"]), tok_web=millions(tok["web"]), ratio_tok=f"{ratio_tok:.1f}",
        calls_db=calls["db"], calls_web=calls["web"], ratio_calls=f"{ratio_calls:.1f}",
        sup_db=sup["db"], sup_web=sup["web"], lead=sup["db"] - sup["web"],
        prec_db=f"{prec['db'] * 100:.1f}", prec_web=f"{prec['web'] * 100:.1f}",
        cons_db=f"{cons['db'] * 100:.1f}",
        subm_db=subm["db"], subm_web=subm["web"],
        fresh_db=f"{fresh['db']:,}", fresh_web=f"{fresh['web']:,}",
        fresh_pct=f"{(1 - fresh['db'] / fresh['web']) * 100:.0f}",
        cache_share=f"{(cache['db'] + cache['web']) / (tok['db'] + tok['web']) * 100:.0f}",
        wall_db=f"{wall['db'] / 60:.0f}", wall_web=f"{wall['web'] / 60:.0f}",
        ov_db=ov["db_only"], ov_both=ov["both"], ov_web=ov["web_only"],
        legend_tok=legend({s: f", {millions(tok[s])} in all" for s, _ in SIDES}),
        legend_calls=legend({s: f", {calls[s]} in all" for s, _ in SIDES}),
        legend_sup=legend({s: f", {sup[s]} in all" for s, _ in SIDES}),
        token_chart=token_chart, call_chart=call_chart, sup_chart=sup_chart,
        comp_chart=comp_chart, ov_chart=ov_chart, table_rows=table_rows,
        name_db=name["db"], model=html.escape(d["model"]),
    )


TEMPLATE = """<!doctype html>
<html lang="en" data-type="software" data-radius="sharp" data-ground="sage" data-buttons="pill" data-motion>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>A pre-registered benchmark of OPTIC against web search</title>
<meta name="description" content="A pre-registered comparison of an agent using the OPTIC MCP tools against an agent using web search on the same threat-intelligence questions.">
<meta property="og:type" content="article">
<meta property="og:title" content="A pre-registered benchmark of OPTIC against web search">
<meta property="og:description" content="Two agents answered the same 15 questions. A blind checker judged every citation. The page compares tokens, tool calls, supported links and precision.">
<meta property="og:image" content="https://opticlab.net/share.jpg">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="favicon.svg" type="image/svg+xml">
<meta name="theme-color" content="#f6f7f5">
<link rel="canonical" href="https://opticlab.net/benchmark">
<meta name="site-kind" content="software">
<meta name="page-type" content="software">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Schibsted+Grotesk:wght@400..700&family=JetBrains+Mono:wght@400..500&display=swap" rel="stylesheet">
<link rel="stylesheet" href="assets/system.css">
<link rel="stylesheet" href="assets/motion/motion.css">
<link rel="stylesheet" href="assets/site/doc.css">
</head>
<body>
<header class="nav nav--centre">
  <div class="wrap nav__bar">
    <a class="skip-link" href="#top">Skip to content</a>
    <a class="nav__logo" href="./"><span class="mark" data-mark="dots" aria-hidden="true"></span>OPTIC</a>
    <nav class="nav__links" aria-label="Main">
      <div class="nav__item"><a class="nav__link" href="/benchmark" aria-current="page">Benchmark</a></div>
      <div class="nav__item"><a class="nav__link" href="/method">Method</a></div>
      <div class="nav__item"><a class="nav__link" href="./#corpus">Corpus</a></div>
      <div class="nav__item"><a class="nav__link" href="./#tools">Tools</a></div>
      <div class="nav__item"><a class="nav__link" href="./#analysis">Analysis</a></div>
    </nav>
    <div class="nav__actions"><a class="btn btn--primary" href="https://github.com/RubiksTwist/opticLab">Get OPTIC on GitHub</a></div>
    <button class="nav__toggle" type="button" aria-expanded="false" aria-label="Menu">
      <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true"><path d="M2 5h14M2 13h14" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg>
    </button>
  </div>
</header>

<main id="top" class="doc">
  <div class="wrap">
    <header class="doc-head">
      <h1>The same research for less than half the tokens</h1>
      <p class="lede">Two agents answered the same 15 questions about which threat actors use a given tool or malware family. One queried OPTIC through its MCP tools. The other searched and read the web. Both ran Claude Opus 5.5. Every answer cited a report. A separate checker judged each citation without knowing which side submitted it.</p>
    </header>

    <dl class="figs">
      <div><dt>Total tokens</dt><dd><span class="fig">{ratio_tok}× fewer</span><span class="sub">{tok_db} for OPTIC against {tok_web} for web search</span></dd></div>
      <div><dt>Tool calls</dt><dd><span class="fig">{ratio_calls}× fewer</span><span class="sub">{calls_db} for OPTIC against {calls_web} for web search</span></dd></div>
      <div><dt>Supported links</dt><dd><span class="fig">+{lead}</span><span class="sub">{sup_db} actor-to-tool links for OPTIC against {sup_web} for web search</span></dd></div>
      <div><dt>Precision</dt><dd><span class="fig">{prec_db}%</span><span class="sub">Web search scored {prec_web}%. OPTIC scored {cons_db}% under the strictest reading.</span></dd></div>
    </dl>

    <section class="block" aria-labelledby="tokens-h" style="margin-top: var(--s-9)">
      <div class="block-head">
        <h2 id="tokens-h">OPTIC used fewer tokens in every round</h2>
        <p>Total tokens each agent used to answer one round of three questions.</p>
      </div>
      {legend_tok}
      {token_chart}
    </section>

    <section class="block" aria-labelledby="gap-h">
      <div class="block-head">
        <h2 id="gap-h">Most of the gap comes from re-reading pages</h2>
        <p>The darker segment is fresh tokens: input, output, and cache writes. The lighter segment is cache reads, which are billed at a fraction of the fresh-input price. Web search pastes whole pages into its context and re-reads them on every later turn. Counting fresh tokens only, OPTIC used {fresh_pct}% fewer, {fresh_db} against {fresh_web}.</p>
      </div>
      <div class="legend"><span class="s-db"><i></i>OPTIC fresh tokens</span><span class="s-web"><i></i>Web search fresh tokens</span><span class="s-cache"><i></i>Cache reads, both sides</span></div>
      {comp_chart}
    </section>

    <section class="block pair" aria-label="Tool calls and supported links">
      <div>
        <div class="block-head">
          <h2>About 5× fewer tool calls</h2>
          <p>The prompt asked web search to stay near 60 calls per round. OPTIC needed 9 to 17.</p>
        </div>
        {legend_calls}
        {call_chart}
      </div>
      <div>
        <div class="block-head">
          <h2>More supported links in every round</h2>
          <p>An actor-to-tool link counts when at least one cited report supports it.</p>
        </div>
        {legend_sup}
        {sup_chart}
      </div>
    </section>

    <section class="block" aria-labelledby="overlap-h">
      <div class="block-head">
        <h2 id="overlap-h">OPTIC found most of what web search found, plus {ov_db} links that web search missed</h2>
        <p>All the actor-to-tool links either side supported, by who found them.</p>
      </div>
      {ov_chart}
    </section>

    <section class="block" aria-labelledby="limits-h">
      <div class="block-head"><h2 id="limits-h">What this does and does not show</h2></div>
      <ul class="list">
        <li>The task is narrow. Each question asks which actors use a given tool or malware family. Eleven questions were about ATT&amp;CK tools and four about malware. One question, certutil, accounts for 27 of the {lead}-link lead.</li>
        <li>Each round ran once per side. Five rounds with different questions do not measure how much a single run varies.</li>
        <li>OPTIC was slower. It took {wall_db} minutes of wall time in total, against {wall_web} minutes for web search.</li>
        <li>Token counts cover answering only. They leave out building and maintaining OPTIC, so this is not a total-cost comparison.</li>
        <li>The strictest reading treats every Sophos threat-profile citation as unsupported. OPTIC's precision then drops to {cons_db}%, below web search's {prec_web}%. OPTIC still finds more supported links.</li>
        <li>The study was pre-registered. The alias merges for rounds 2 to 5 were finalized after some verdicts existed. That order broke the registered protocol. The merges cut OPTIC's lead by 16 links, so the deviation did not favor OPTIC.</li>
      </ul>
      <details class="data" id="table">
        <summary>Show the data table</summary>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Round</th><th>Questions</th><th class="num">OPTIC tokens</th><th class="num">Web tokens</th><th class="num">OPTIC calls</th><th class="num">Web calls</th><th class="num">OPTIC supported</th><th class="num">Web supported</th></tr></thead>
            <tbody>{table_rows}</tbody>
          </table>
        </div>
        <p class="note">OPTIC submitted {subm_db} links and web search submitted {subm_web}. Cache reads were {cache_share}% of all tokens on both sides combined.</p>
      </details>
    </section>

    <footer class="doc-foot">
      <nav aria-label="Footer"><a href="./">OPTIC home</a><a href="/method">Method</a><a href="https://github.com/RubiksTwist/opticLab">Project on GitHub</a><a href="https://www.linkedin.com/in/alex-cheung-878632290/">Alex Cheung on LinkedIn</a></nav>
      <p>OPTIC, Open Provenance Threat Intelligence Corpus. MIT License.</p>
      <p>Not affiliated with Z.ai, Anthropic, Google, Mandiant, Palo Alto Networks, Sophos, Cisco, Microsoft, CrowdStrike, or MITRE</p>
    </footer>
  </div>
</main>
<nav class="actionbar" aria-label="Quick actions">
  <a class="btn btn--primary" href="https://github.com/RubiksTwist/opticLab">Get OPTIC on GitHub</a>
</nav>
<script type="module" src="assets/system.js"></script>
<script type="module" src="assets/motion/motion.js"></script>
<script type="module" src="assets/site/charts.js"></script>
</body>
</html>
"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--summary", type=Path, help="pooled eval summary.json to refresh the committed data from")
    args = ap.parse_args()
    if args.summary:
        DATA.parent.mkdir(exist_ok=True)
        DATA.write_text(json.dumps(extract(json.loads(args.summary.read_text(encoding="utf-8"))), indent=1) + "\n", encoding="utf-8")
    PAGE.write_text(render(json.loads(DATA.read_text(encoding="utf-8"))), encoding="utf-8")
    print(f"wrote {PAGE.relative_to(ROOT)} from {DATA.relative_to(ROOT)}")
    from structured_data import main as write_structured_data  # the rewrite above drops the page's JSON-LD

    write_structured_data()


if __name__ == "__main__":
    main()
