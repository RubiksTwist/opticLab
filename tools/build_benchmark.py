"""Build benchmark.html from the December 2026 comparison with web search, next to the November one.

    python tools/build_benchmark.py --results <OPTIC repo>/.cache/census_eval/dec23/results.json

--results refreshes data/benchmark-2026-12-23.json from the private output of evals/web_search/run.py.
Without it, the page is rebuilt from the committed JSON. data/benchmark-2026-11-28.json is November's, and no longer changes.
"""
from __future__ import annotations

import argparse
import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "benchmark-2026-12-23.json"
NOVEMBER = ROOT / "data" / "benchmark-2026-11-28.json"
PAGE = ROOT / "benchmark.html"

SIDES = (("db", "OPTIC MCP"), ("web", "Web search"))
SETS = {"a": "new", "b": "repeat"}


def extract(results: list[dict]) -> dict:
    sets = {}
    for prefix, name in SETS.items():
        rounds = [r for r in results if r["round"].startswith(prefix)]
        both = sum(r["supported"]["both"] for r in rounds)
        sets[name] = {
            "rounds": [{
                "round": int(r["round"][1:]),
                "questions": r["by_question"],
                "items": r["questions"],
                "supported": {s: r["supported"][s] for s, _ in SIDES},
                "submitted": r["submitted"],
                "cost": {s: {**{k: r["cost"][s][k] for k in ("tool_calls", "all_tokens", "wall_seconds", "list_price_usd")},
                             "helper_tokens": sum(r["cost"][s]["helper_tokens"].values())} for s, _ in SIDES},
            } for r in rounds],
            "overlap": {"db_only": sum(r["supported"]["db"] for r in rounds) - both, "both": both,
                        "web_only": sum(r["supported"]["web"] for r in rounds) - both,
                        "web_only_not_held": sum(r["web_only_not_held"] for r in rounds)},
        }
    return {"source": "evals/web_search in the OPTIC repo, pre-registered 2026-12-23", "model": "claude-opus-5-6", "sets": sets}


def totals(rounds: list[dict]) -> dict:
    """Per side: supported and submitted links, precision, and each cost."""
    out = {}
    for s, _ in SIDES:
        supported, submitted = (sum(r[k][s] for r in rounds) for k in ("supported", "submitted"))
        out[s] = {"supported": supported, "submitted": submitted, "precision": supported / submitted,
                  **{k: sum(r["cost"][s].get(k, 0) for r in rounds) for k in ("tool_calls", "all_tokens", "wall_seconds", "helper_tokens", "list_price_usd")}}
    return out


def millions(n: float) -> str:
    return f"{n / 1e6:.1f}M"


NAME = {"db": "OPTIC MCP", "web": "web search"}


def columns(groups: list[tuple[str, dict]], vmax: float, ticks: list[float], fmt, unit: str) -> str:
    """Grouped columns, one group per (label, {side: value}): an SVG of gridlines and 24px bars (4px rounded data-end,
    square at the baseline, 2px apart), and one focusable hit target per group that carries both series."""
    n, gut = len(groups), 8.0
    w = (100 - gut) / n
    svg = []
    for t in ticks:
        y = 100 - t / vmax * 100
        svg.append(f'<line class="{"base" if t == 0 else "grid"}" x1="{gut}%" x2="100%" y1="{y:.2f}%" y2="{y:.2f}%"/>'
                   f'<text x="0" y="{y:.2f}%" dy="{0 if t == 0 else 4}">{html.escape(fmt(t))}</text>')
    hits = ['<span aria-hidden="true"></span>']
    for i, (name, vals) in enumerate(groups):
        rects = []
        for j, (s, _) in enumerate(SIDES):
            v = vals[s] / vmax * 100
            dx = -25 if j == 0 else 1
            rects.append(f'<rect class="b-{s}" x="50%" y="{100 - v:.2f}%" width="24" height="{v:.2f}%" rx="4" transform="translate({dx} 0)"/>'
                         f'<rect class="b-{s}" x="50%" y="100%" width="24" height="4" transform="translate({dx} -4)"/>')
        rects.append(f'<text class="xl" x="50%" y="100%" dy="22">{name}</text>')
        svg.append(f'<svg x="{gut + i * w:.2f}%" width="{w:.2f}%" overflow="visible">{"".join(rects)}</svg>')
        rows = "|".join(f"{vals[s]:,};{unit}, {NAME[s]};{s}" for s, _ in SIDES)
        label = f"{name}: " + ", ".join(f"{NAME[s]} {vals[s]:,} {unit}" for s, _ in SIDES)
        hits.append(f'<div class="cc__group" tabindex="0" role="img" data-tip="{name}" data-rows="{html.escape(rows)}" aria-label="{html.escape(label)}"></div>')
    return (f'<div class="cc" style="--n:{n}"><div class="cc__plot">'
            f'<svg class="cc__svg" aria-hidden="true" focusable="false">{"".join(svg)}</svg>'
            f'<div class="cc__hits">{"".join(hits)}</div></div></div>')


def legend(extra: dict | None = None) -> str:
    extra = extra or {}
    return ('<div class="legend">' + "".join(
        f'<span class="s-{s}"><i></i>{html.escape(label)}{html.escape(extra.get(s, ""))}</span>' for s, label in SIDES) + "</div>")


def render(d: dict, november: dict) -> str:
    new, repeat = d["sets"]["new"], d["sets"]["repeat"]
    t, again, before = totals(new["rounds"]), totals(repeat["rounds"]), totals(november["rounds"])
    runs = (("November", before), ("Repeated", again), ("New questions", t))
    side = lambda total, key: {s: round(total[s][key]) for s, _ in SIDES}
    whole = lambda v: f"{v:.0f}"

    top = max(((q, v["db"] - v["web"], r["items"][q]) for r in new["rounds"] for q, v in r["questions"].items()), key=lambda x: x[1])
    ov = new["overlap"]
    seg = "".join(f'<span class="s-{c}" style="--v:{ov[k]}" tabindex="0" data-tip="{tip}" data-rows="{ov[k]};answers;{c}">{ov[k]}</span>'
                  for c, k, tip in (("db", "db_only", "Found only by OPTIC"), ("both", "both", "Found by both"), ("web", "web_only", "Found only by web search")))
    ov_chart = (f'<div class="seg" role="img" aria-label="Sourced answers: {ov["db_only"]} found only by OPTIC, {ov["both"]} by both, {ov["web_only"]} only by web search">{seg}</div>'
                '<div class="legend"><span class="s-db"><i></i>Only OPTIC</span><span class="s-both"><i></i>Both</span><span class="s-web"><i></i>Only web search</span></div>')

    question_rows = "".join(
        f'<tr><td>{html.escape(r["items"][q])}</td><td>{label}</td><td class="n">{v["db"]}</td><td class="n">{v["web"]}</td><td class="n">{v["pool"]}</td></tr>'
        for label, rounds in (("New", new["rounds"]), ("November", repeat["rounds"])) for r in rounds for q, v in r["questions"].items())
    run_rows = "".join(
        f"<tr><td>{label}</td>" + "".join(f'<td class="n">{text(total[s])}</td>' for text in (
            lambda x: x["supported"], lambda x: x["submitted"], lambda x: x["tool_calls"], lambda x: f"{x['all_tokens']:,}", lambda x: whole(x["wall_seconds"] / 60))
            for s, _ in SIDES) + "</tr>"
        for label, total in (("November, Opus 5.5", before), ("November's questions, Opus 5.6", again), ("New questions, Opus 5.6", t)))
    more = lambda total: f"{(total['db']['all_tokens'] / total['web']['all_tokens'] - 1) * 100:.0f}"
    return TEMPLATE.format(
        sup_db=t["db"]["supported"], sup_web=t["web"]["supported"], lead=t["db"]["supported"] - t["web"]["supported"],
        top_item=html.escape(top[2]), top_lead=top[1], rest_db=t["db"]["supported"] - next(v["db"] for r in new["rounds"] for q, v in r["questions"].items() if q == top[0]),
        rest_web=t["web"]["supported"] - next(v["web"] for r in new["rounds"] for q, v in r["questions"].items() if q == top[0]),
        led=sum(r["supported"]["db"] > r["supported"]["web"] for r in new["rounds"]),
        again_db=again["db"]["supported"], again_web=again["web"]["supported"], again_lead=again["db"]["supported"] - again["web"]["supported"],
        before_db=before["db"]["supported"], before_web=before["web"]["supported"], before_lead=before["db"]["supported"] - before["web"]["supported"],
        prec_db=f"{t['db']['precision'] * 100:.1f}", prec_web=f"{t['web']['precision'] * 100:.1f}",
        tok_db=millions(t["db"]["all_tokens"]), tok_web=millions(t["web"]["all_tokens"]), more_new=more(t), more_again=more(again),
        helper=millions(t["web"]["helper_tokens"] + again["web"]["helper_tokens"]),
        price_db=f"{t['db']['list_price_usd'] + again['db']['list_price_usd']:.2f}", price_web=f"{t['web']['list_price_usd'] + again['web']['list_price_usd']:.2f}",
        calls_db=t["db"]["tool_calls"] + again["db"]["tool_calls"], calls_web=t["web"]["tool_calls"] + again["web"]["tool_calls"],
        before_min_db=whole(before["db"]["wall_seconds"] / 60), before_min_web=whole(before["web"]["wall_seconds"] / 60),
        min_db=whole(t["db"]["wall_seconds"] / 60), min_web=whole(t["web"]["wall_seconds"] / 60), web_only=ov["web_only"], not_held=ov["web_only_not_held"],
        legend=legend(),
        sup_chart=columns([(f"Round {r['round']}", r["supported"]) for r in new["rounds"]], 160, [0, 40, 80, 120, 160], whole, "sourced answers"),
        then_chart=columns([("November, Opus 5.5", side(before, "supported")), ("December, Opus 5.6", side(again, "supported"))], 400, [0, 100, 200, 300, 400], whole, "sourced answers"),
        token_chart=columns([(label, side(total, "all_tokens")) for label, total in runs], 12e6, [0, 4e6, 8e6, 12e6], lambda v: f"{v / 1e6:.0f}M" if v else "0", "tokens"),
        time_chart=columns([(label, {s: round(total[s]["wall_seconds"] / 60) for s, _ in SIDES}) for label, total in runs], 40, [0, 10, 20, 30, 40], whole, "minutes"),
        ov_chart=ov_chart, question_rows=question_rows, run_rows=run_rows,
    )


TEMPLATE = """<!doctype html>
<html lang="en" data-type="software" data-radius="sharp" data-ground="sage" data-buttons="pill" data-motion>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>OPTIC against web search on Claude Opus 5.6</title>
<meta name="description" content="Two Claude Opus 5.6 agents listed the hacking groups that use a given tool. OPTIC found {sup_db} sourced answers on 15 new questions and web search found {sup_web}.">
<meta property="og:type" content="article">
<meta property="og:title" content="OPTIC against web search on Claude Opus 5.6">
<meta property="og:description" content="OPTIC found {sup_db} sourced answers on 15 new questions. Web search found {sup_web}. A blind checker judged every citation.">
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
      <h1>OPTIC found {sup_db} sourced answers. Web search found {sup_web}.</h1>
      <p class="lede">Two agents on Claude Opus 5.6 listed every hacking group that uses a given tool, with a report for each. One asked OPTIC. The other searched the web. A checker judged each citation without knowing which side it came from. The rules were fixed before the test ran in December 2026.</p>
    </header>

    <dl class="figs">
      <div><dt>15 new questions</dt><dd><span class="fig">+{lead}</span><span class="sub">{sup_db} sourced answers for OPTIC, {sup_web} for web search</span></dd></div>
      <div><dt>November's 15 questions</dt><dd><span class="fig">+{again_lead}</span><span class="sub">{again_db} against {again_web}. In November the lead was {before_lead}.</span></dd></div>
      <div><dt>Precision</dt><dd><span class="fig">{prec_db}%</span><span class="sub">The share of OPTIC's answers that the checker accepted. Web search scored {prec_web}%.</span></dd></div>
      <div><dt>Tokens</dt><dd><span class="fig">{more_new}% more</span><span class="sub">{tok_db} for OPTIC, {tok_web} for web search. This missed the target of no more tokens.</span></dd></div>
    </dl>

    <section class="block" aria-labelledby="new-h" style="margin-top: var(--s-9)">
      <div class="block-head">
        <h2 id="new-h">OPTIC led in {led} of 5 rounds of new questions</h2>
        <p>An answer names one hacking group that uses one tool. It counts when a cited report supports it. One question, about the Windows command line (<code>{top_item}</code>), gives {top_lead} of the {lead} extra answers. Without it the count is {rest_db} against {rest_web}.</p>
      </div>
      {legend}
      {sup_chart}
    </section>

    <section class="block" aria-labelledby="overlap-h">
      <div class="block-head">
        <h2 id="overlap-h">Web search found {web_only} answers that OPTIC missed</h2>
        <p>For {not_held} of them, OPTIC does not hold a report that shows it. Many are old Mandiant reports.</p>
      </div>
      {ov_chart}
    </section>

    <section class="block" aria-labelledby="then-h">
      <div class="block-head">
        <h2 id="then-h">Web search is catching up</h2>
        <p>Both sides answered November's questions again on the newer model. Web search went from {before_web} answers to {again_web}. OPTIC stayed about level, {before_db} then and {again_db} now. The answer format and the checking also changed, so the newer model may not explain all of it.</p>
      </div>
      {legend}
      {then_chart}
    </section>

    <section class="block pair" aria-label="Tokens and time">
      <div>
        <div class="block-head">
          <h2>The token saving is gone</h2>
          <p>In November, web search read whole pages into its own context. Now a smaller model reads them first. That model used another {helper} tokens in December, which this chart leaves out. \"Repeated\" is November's questions, asked again.</p>
        </div>
        {legend}
        {token_chart}
      </div>
      <div>
        <div class="block-head">
          <h2>OPTIC is now faster</h2>
          <p>Minutes to answer 15 questions. OPTIC took {min_db} minutes on the new ones and web search took {min_web}. In November OPTIC was the slower side, with {before_min_db} minutes against {before_min_web}.</p>
        </div>
        {legend}
        {time_chart}
      </div>
    </section>

    <section class="block" aria-labelledby="limits-h">
      <div class="block-head"><h2 id="limits-h">What this does and does not show</h2></div>
      <ul class="list">
        <li>OPTIC did not pass its own test. It met three of the four conditions set in advance on both question sets. It missed the fourth, which was to use no more tokens. It used {more_new}% more on new questions and {more_again}% more on November's.</li>
        <li>The task is narrow. Every question asks which groups use a given tool or malware family.</li>
        <li>The questions cover only the research teams that OPTIC reads. That helps OPTIC.</li>
        <li>Each round ran once per side. That does not show how much a repeat would vary.</li>
        <li>The checker was also Claude Opus 5.6. A second model, from another company, judged 80 citations again and agreed on 64. It was mostly stricter. On its reading the lead on new questions holds. The lead on November's questions may not.</li>
        <li>Tool calls were about equal, {calls_db} against {calls_web}. The prompt allowed about 60 per round and both sides used them.</li>
        <li>At list price the ten rounds come to ${price_db} for OPTIC and ${price_web} for web search. That leaves out building and maintaining OPTIC.</li>
      </ul>
      <details class="data" id="table">
        <summary>Show every question</summary>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Question</th><th>Set</th><th class="num">OPTIC</th><th class="num">Web search</th><th class="num">Either</th></tr></thead>
            <tbody>{question_rows}</tbody>
          </table>
        </div>
      </details>
      <details class="data" id="runs">
        <summary>Compare with November</summary>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Run of 15 questions</th><th class="num">OPTIC supported</th><th class="num">Web supported</th><th class="num">OPTIC submitted</th><th class="num">Web submitted</th><th class="num">OPTIC calls</th><th class="num">Web calls</th><th class="num">OPTIC tokens</th><th class="num">Web tokens</th><th class="num">OPTIC minutes</th><th class="num">Web minutes</th></tr></thead>
            <tbody>{run_rows}</tbody>
          </table>
        </div>
        <p class="note">Tokens are the main model's: input, output, cache writes and cache reads. In November, some of OPTIC's calls held several lookups, so its call count is not comparable with December's.</p>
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
    ap.add_argument("--results", type=Path, help="results.json to refresh the committed data from")
    args = ap.parse_args()
    if args.results:
        DATA.write_text(json.dumps(extract(json.loads(args.results.read_text(encoding="utf-8"))), indent=1) + "\n", encoding="utf-8")
    PAGE.write_text(render(*(json.loads(p.read_text(encoding="utf-8")) for p in (DATA, NOVEMBER))), encoding="utf-8")
    print(f"wrote {PAGE.relative_to(ROOT)} from {DATA.relative_to(ROOT)}")
    from structured_data import main as write_structured_data  # the rewrite above drops the page's JSON-LD

    write_structured_data()


if __name__ == "__main__":
    main()
