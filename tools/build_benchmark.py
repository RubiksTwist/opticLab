"""Build benchmark.html from the December 2026 comparison: Claude Opus 5.6 and 5.5, each with OPTIC and with web search.

    python tools/build_benchmark.py --results <OPTIC repo>/.cache/census_eval/dec23/four_way.json --range <OPTIC repo>/.cache/census_eval/dec24/range.json --retest <OPTIC repo>/.cache/census_eval/dec24-retest/retest.json

--results refreshes data/benchmark-2026-12-23.json from the private output of evals/web_search/four_way.py,
--range refreshes data/benchmark-range-2026-12-24.json from that of evals/web_search/question_range.py, and
--retest refreshes data/benchmark-retest-2026-12-24.json from that of evals/web_search/server_retest.py.
Without them, the page is rebuilt from the committed JSON. data/benchmark-2026-11-28.json is November's, and no longer changes.
"""
from __future__ import annotations

import argparse
import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "benchmark-2026-12-23.json"
NOVEMBER = ROOT / "data" / "benchmark-2026-11-28.json"
RANGE = ROOT / "data" / "benchmark-range-2026-12-24.json"
RETEST = ROOT / "data" / "benchmark-retest-2026-12-24.json"
PAGE = ROOT / "benchmark.html"

SIDES = (("db", "With OPTIC"), ("web", "With web search"))
MODELS = (("Opus 5.6", {"db": "db", "web": "web"}), ("Opus 5.5", {"db": "db55", "web": "web55"}))
ARMS = {"db": "OPTIC + Opus 5.6", "db55": "OPTIC + Opus 5.5", "web": "Opus 5.6", "web55": "Opus 5.5"}
SETS = {"a": "new", "b": "repeat"}
NOT_HELD = 64  # of the answers Opus 5.6 found only on the web: web_only_not_held in results.json, 42 new and 22 from November
COSTS = ("tool_calls", "all_tokens", "wall_seconds", "list_price_usd", "helper_tokens")


def extract(results: list[dict]) -> dict:
    sets = {name: {"rounds": [{
        "round": int(r["round"][1:]),
        "items": r["questions"],
        "questions": r["by_question"],
        "supported": r["supported"],
        "submitted": r["submitted"],
        "both": r["both"],
        "cost": {a: {**{k: r["cost"][a][k] for k in COSTS[:-1]}, "helper_tokens": sum(r["cost"][a]["helper_tokens"].values())} for a in ARMS},
    } for r in results if r["round"].startswith(prefix)]} for prefix, name in SETS.items()}
    return {"source": "evals/web_search in the OPTIC repo, pre-registered 2026-12-23", "models": ["claude-opus-5-6", "claude-opus-5-5"], "sets": sets}


KINDS = {"cve": "Which groups exploited this flaw?", "names": "What other names does this group have?", "tools": "Which tools has this group used since 2025?",
         "new": "Which threats did this company write about, December 1 to 20?", "claims": "Has this group used this tool?", "counts": "How many posts name this group or tool each year?"}


def extract_range(results: list[dict]) -> dict:
    keep = ("score", "pool", "right", "listed")
    for r in results:
        if r["kind"] == "counts":  # question_range.py also accepted a yearly count that is one off, which a guess of 1 often is
            for arm in r["arms"].values():
                arm["score"] = arm["right"] = sum(answer == real for _, _, answer, real in arm["cells"])
    return {"source": "evals/web_search/question_range.py in the OPTIC repo, pre-registered 2026-12-23", "models": ["claude-opus-5-6", "claude-opus-5-5"],
            "rounds": [{"kind": r["kind"], "round": int(r["round"][-1]), "arms": {a: {k: r["arms"][a][k] for k in keep} for a in ARMS},
                        "minutes": {a: round(r["cost"][a]["wall_seconds"] / 60, 1) for a in ARMS}} for r in results]}


def range_rows(d: dict) -> tuple[str, dict[str, int]]:
    """One table row per kind of question, and how many kinds each side clearly won: ahead in both rounds on both models."""
    rows, won = [], {"OPTIC": 0, "Web search": 0, "Mixed": 0}
    for kind, asked in KINDS.items():
        mine = [r["arms"] for r in d["rounds"] if r["kind"] == kind]
        gaps = [r[a["db"]]["score"] - r[a["web"]]["score"] for _, a in MODELS for r in mine]
        result = "OPTIC" if min(gaps) > 0 else "Web search" if max(gaps) < 0 else "Mixed"
        won[result] += 1
        cells = "".join(f'<td class="n">{sum(r[a]["score"] for r in mine)}</td>' for a in ("db", "web", "db55", "web55"))
        rows.append(f'<tr><td class="asked">{asked}</td><td>{result}</td>{cells}<td class="n">{sum(r["db"]["pool"] for r in mine)}</td></tr>')
    return "".join(rows), won


RETEST_ARMS = ("db", "dbwas", "web", "db55", "dbwas55", "web55")  # the fixed server, the one before it, web search


def extract_retest(results: list[dict]) -> dict:
    return {"source": "evals/web_search/server_retest.py in the OPTIC repo, pre-registered 2026-12-24", "models": ["claude-opus-5-6", "claude-opus-5-5"],
            "rounds": [{"kind": r["kind"], "round": int(r["round"][-1]), "arms": {a: {k: r["arms"][a][k] for k in ("score", "pool", "right", "listed")} for a in RETEST_ARMS}}
                       for r in results]}


def retest_rows(d: dict) -> str:
    total = lambda kind, arm, name: sum(r["arms"][arm][name] for r in d["rounds"] if r["kind"] == kind)
    return "".join(f'<tr><td class="asked">{KINDS[kind]}</td>' + "".join(f'<td class="n">{total(kind, a, "score")}</td>' for a in RETEST_ARMS)
                   + f'<td class="n">{total(kind, "db", "pool")}</td></tr>' for kind in ("tools", "counts", "names"))


def totals(rounds: list[dict], arms=ARMS) -> dict:
    """Per setup: supported and submitted answers, precision, and each cost."""
    out = {}
    for a in arms:
        supported, submitted = (sum(r[k][a] for r in rounds) for k in ("supported", "submitted"))
        out[a] = {"supported": supported, "submitted": submitted, "precision": supported / submitted,
                  **{k: sum(r["cost"][a].get(k, 0) for r in rounds) for k in COSTS}}
    return out


def everything(d: dict) -> list[dict]:
    return d["sets"]["new"]["rounds"] + d["sets"]["repeat"]["rounds"]


def rounds_ahead(rounds: list[dict], a: str, b: str) -> int:
    return sum(r["supported"][a] > r["supported"][b] for r in rounds)


def without(rounds: list[dict], item: str, arm: str) -> int:
    return sum(v[arm] for r in rounds for q, v in r["questions"].items() if r["items"][q] != item)


def millions(n: float) -> str:
    return f"{n / 1e6:.1f}M"


NAME = {"db": "with OPTIC", "web": "with web search"}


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


def render(d: dict, november: dict, by_kind: dict, retest: dict) -> str:
    new, repeat, rounds = d["sets"]["new"]["rounds"], d["sets"]["repeat"]["rounds"], everything(d)
    t, before = totals(rounds), totals(november["rounds"], ("db", "web"))
    by_set = {"All 30": t, "New 15": totals(new), "November's 15": totals(repeat)}
    whole = lambda v: f"{v:.0f}"
    by_model = lambda total, value: [(model, {s: value(total[arm]) for s, arm in arms.items()}) for model, arms in MODELS]
    found = lambda x: x["supported"]
    both = lambda pair: sum(r["both"][pair] for r in rounds)

    only_db, shared, only_web = t["db"]["supported"] - both("db web"), both("db web"), t["web"]["supported"] - both("db web")
    seg = "".join(f'<span class="s-{c}" style="--v:{n}" tabindex="0" data-tip="{tip}" data-rows="{n};answers;{c}">{n}</span>'
                  for c, n, tip in (("db", only_db, "Found only with OPTIC"), ("both", shared, "Found both ways"), ("web", only_web, "Found only with web search")))
    ov_chart = (f'<div class="seg" role="img" aria-label="Answers from Opus 5.6: {only_db} found only with OPTIC, {shared} both ways, {only_web} only with web search">{seg}</div>'
                '<div class="legend"><span class="s-db"><i></i>Only with OPTIC</span><span class="s-both"><i></i>Both</span><span class="s-web"><i></i>Only with web search</span></div>')

    numbers = lambda cells: "".join(f'<td class="n">{c}</td>' for c in cells)
    question_rows = "".join(
        f'<tr><td>{html.escape(r["items"][q])}</td><td>{label}</td>{numbers([*(v[a] for a in ARMS), v["pool"]])}</tr>'
        for label, group in (("New", new), ("November", repeat)) for r in group for q, v in r["questions"].items())
    run_rows = "".join(
        f"<tr><td>{name}</td><td>{label}</td>" + numbers((x["supported"], x["submitted"], f"{x['precision'] * 100:.1f}%", x["tool_calls"], f"{x['all_tokens']:,}",
                                                         f"{x['helper_tokens']:,}", whole(x["wall_seconds"] / 60), f"${x['list_price_usd']:.2f}")) + "</tr>"
        for label, total in by_set.items() for a, name in ARMS.items() for x in (total[a],))
    minutes = lambda x: round(x["wall_seconds"] / 60)
    shares = [x["precision"] for x in t.values()]
    kind_rows, won = range_rows(by_kind)
    words = ("none", "one", "two", "three", "four", "five", "six")
    change = lambda a, b: round((t[a]["all_tokens"] / t[b]["all_tokens"] - 1) * 100)
    return TEMPLATE.format(
        **{f"n_{a}": x["supported"] for a, x in t.items()}, **{f"min_{a}": minutes(x) for a, x in t.items()}, **{f"tok_{a}": millions(x["all_tokens"]) for a, x in t.items()},
        **{f"cmd_{a}": without(rounds, "cmd", a) for a in ARMS}, **{f"new_{a}": x["supported"] for a, x in by_set["New 15"].items()},
        **{f"again_{a}": x["supported"] for a, x in by_set["November's 15"].items()},
        lead=t["db"]["supported"] - t["web"]["supported"], lead55=t["db55"]["supported"] - t["web55"]["supported"],
        model_db=t["db"]["supported"] - t["db55"]["supported"], model_web=t["web"]["supported"] - t["web55"]["supported"],
        cmd_model=next(v["db"] - v["db55"] for r in rounds for q, v in r["questions"].items() if r["items"][q] == "cmd"),
        ahead=rounds_ahead(rounds, "db", "web"), ahead55=rounds_ahead(rounds, "db55", "web55"), ahead_model=rounds_ahead(rounds, "db", "db55"),
        ahead_model_web=rounds_ahead(rounds, "web", "web55"), ahead_cross=rounds_ahead(rounds, "db55", "web"),
        prec_low=f"{min(shares) * 100:.0f}", prec_high=f"{max(shares) * 100:.0f}",
        same_db=both("db db55"), either_db=t["db"]["supported"] + t["db55"]["supported"] - both("db db55"),
        same_web=both("web web55"), either_web=t["web"]["supported"] + t["web55"]["supported"] - both("web web55"),
        more=change("db", "web"), less=-change("db55", "web55"), helper=millions(t["web"]["helper_tokens"]), helper55=millions(t["web55"]["helper_tokens"]),
        before_db=before["db"]["supported"], before_web=before["web"]["supported"], web_only=only_web, not_held=NOT_HELD,
        legend=legend(), kind_rows=kind_rows, retest_rows=retest_rows(retest), won_optic=words[won["OPTIC"]], won_web=words[won["Web search"]], mixed=words[won["Mixed"]],
        sup_chart=columns(by_model(t, found), 800, [0, 200, 400, 600, 800], whole, "sourced answers"),
        set_chart=columns([(f"{short} {model.split()[1]}", v) for label, short in (("New 15", "New"), ("November's 15", "Nov.")) for model, v in by_model(by_set[label], found)],
                          400, [0, 100, 200, 300, 400], whole, "sourced answers"),
        token_chart=columns(by_model(t, lambda x: x["all_tokens"]), 9e6, [0, 3e6, 6e6, 9e6], lambda v: f"{v / 1e6:.0f}M" if v else "0", "tokens"),
        time_chart=columns(by_model(t, minutes), 60, [0, 20, 40, 60], whole, "minutes"),
        ov_chart=ov_chart, question_rows=question_rows, run_rows=run_rows,
    )


TEMPLATE = """<!doctype html>
<html lang="en" data-type="software" data-radius="sharp" data-ground="sage" data-buttons="pill" data-motion>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Claude Opus with and without OPTIC</title>
<meta name="description" content="Claude Opus 5.6 and 5.5 listed the hacking groups that use a given tool. OPTIC took Opus 5.6 from {n_web} sourced answers to {n_db}, and Opus 5.5 from {n_web55} to {n_db55}.">
<meta property="og:type" content="article">
<meta property="og:title" content="Claude Opus with and without OPTIC">
<meta property="og:description" content="OPTIC took Opus 5.6 from {n_web} sourced answers to {n_db}, and Opus 5.5 from {n_web55} to {n_db55}. A blind checker judged every citation.">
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
      <h1>OPTIC helped both Claude models find more</h1>
      <p class="lede">Claude Opus 5.6 and Opus 5.5 each listed every hacking group that uses a given tool, with a report for each. They answered 30 questions with OPTIC, and the same 30 with ordinary web search. A checker judged each citation without being told the model or the source. The rules were fixed before each test ran in December 2026.</p>
    </header>

    <dl class="figs">
      <div><dt>Opus 5.6</dt><dd><span class="fig">+{lead}</span><span class="sub">{n_db} sourced answers with OPTIC, {n_web} with web search</span></dd></div>
      <div><dt>Opus 5.5</dt><dd><span class="fig">+{lead55}</span><span class="sub">{n_db55} with OPTIC, {n_web55} with web search</span></dd></div>
      <div><dt>Precision</dt><dd><span class="fig">{prec_low}–{prec_high}%</span><span class="sub">The share of answers that the checker accepted. All four setups fall in this range.</span></dd></div>
      <div><dt>Tokens</dt><dd><span class="fig">{more}% more</span><span class="sub">With OPTIC on Opus 5.6. This missed the target of no more tokens. On Opus 5.5, OPTIC used {less}% less.</span></dd></div>
    </dl>

    <section class="block" aria-labelledby="four-h" style="margin-top: var(--s-9)">
      <div class="block-head">
        <h2 id="four-h">The older model with OPTIC found more than the newer model without it</h2>
        <p>Opus 5.5 with OPTIC found {n_db55} answers. Opus 5.6 with web search found {n_web}. An answer names one hacking group that uses one tool. It counts when a cited report supports it.</p>
      </div>
      {legend}
      {sup_chart}
    </section>

    <section class="block" aria-labelledby="sets-h">
      <div class="block-head">
        <h2 id="sets-h">OPTIC led on new questions and on November's</h2>
        <p>Half of the questions are new and half repeat November's. With OPTIC, each model found more in {ahead} of 10 rounds. One new question, about the Windows command line (<code>cmd</code>), adds a lot to the lead. Without it, Opus 5.6 found {cmd_db} against {cmd_web}, and Opus 5.5 found {cmd_db55} against {cmd_web55}.</p>
      </div>
      {legend}
      {set_chart}
    </section>

    <section class="block" aria-labelledby="model-h">
      <div class="block-head">
        <h2 id="model-h">The newer model mostly helps web search</h2>
        <p>On web search, Opus 5.6 found {model_web} more answers than Opus 5.5 and led in {ahead_model_web} of 10 rounds. With OPTIC it found {model_db} more, and {cmd_model} of those come from <code>cmd</code>. It led in {ahead_model} rounds, short of the 8 that count as a clear difference.</p>
        <p>OPTIC also gives a steadier answer. The two models' OPTIC lists share {same_db} of {either_db} answers. Their web lists share {same_web} of {either_web}.</p>
      </div>
    </section>

    <section class="block pair" aria-label="Tokens and time">
      <div>
        <div class="block-head">
          <h2>Tokens depend on the model</h2>
          <p>OPTIC used more tokens on Opus 5.6 and fewer on Opus 5.5. Web search also has a smaller model read each page. Its {helper} and {helper55} tokens are not in this chart.</p>
        </div>
        {legend}
        {token_chart}
      </div>
      <div>
        <div class="block-head">
          <h2>OPTIC was faster on both</h2>
          <p>Minutes to answer all 30 questions. Both models took {min_db} with OPTIC. Web search took {min_web} on Opus 5.6 and {min_web55} on Opus 5.5.</p>
        </div>
        {legend}
        {time_chart}
      </div>
    </section>

    <section class="block" aria-labelledby="overlap-h">
      <div class="block-head">
        <h2 id="overlap-h">Web search found {web_only} answers that OPTIC missed</h2>
        <p>This is Opus 5.6 on all 30 questions. For {not_held} of the {web_only}, OPTIC does not hold a report that shows it. Many are old Mandiant reports.</p>
      </div>
      {ov_chart}
    </section>

    <section class="block" aria-labelledby="kinds-h">
      <div class="block-head">
        <h2 id="kinds-h">On other kinds of question, web search often did better</h2>
        <p>A second test on December 24 asked six kinds of question that OPTIC's own tools are meant to answer. OPTIC clearly won {won_optic} and web search clearly won {won_web}. The other {mixed} were mixed.</p>
        <p>Part of the gap came from OPTIC's server. It showed at most 12 tools for a group, and the database often holds many more. It also counted the names it had extracted instead of every mention. The <a href="#fixed-h">next test</a> shows what fixing that changed. OPTIC also lacks some recent posts.</p>
      </div>
      <div class="table-wrap">
        <table id="kinds">
          <thead><tr><th>Question</th><th>Clear winner</th><th class="num">OPTIC + Opus 5.6</th><th class="num">Opus 5.6</th><th class="num">OPTIC + Opus 5.5</th><th class="num">Opus 5.5</th><th class="num">Out of</th></tr></thead>
          <tbody>{kind_rows}</tbody>
        </table>
      </div>
      <p class="note">Each number is how many right answers a setup gave over two rounds. A clear winner led in both rounds on both models. A yearly count is right only when the number is exact. Until December 24 this table also accepted a count that was one off. OPTIC was faster on every kind.</p>
    </section>

    <section class="block" aria-labelledby="fixed-h">
      <div class="block-head">
        <h2 id="fixed-h">With the server fixed, OPTIC lists more tools</h2>
        <p>We fixed the tool lists and the yearly counts, then asked new questions. The fixed server listed more tools than the old one in every round, on both models. Web search still found more, and more of its answers were wrong.</p>
        <p>Most of the tools that only web search found are in reports that OPTIC does not hold yet.</p>
      </div>
      <div class="table-wrap">
        <table id="fixed">
          <thead><tr><th rowspan="2">Question</th><th class="num" colspan="3">Opus 5.6</th><th class="num" colspan="3">Opus 5.5</th><th class="num" rowspan="2">Out of</th></tr>
            <tr><th class="num">OPTIC, fixed</th><th class="num">OPTIC, before</th><th class="num">Web</th><th class="num">OPTIC, fixed</th><th class="num">OPTIC, before</th><th class="num">Web</th></tr></thead>
          <tbody>{retest_rows}</tbody>
        </table>
      </div>
      <p class="note">Each number is how many right answers a setup gave. The drop in other names on Opus 5.5 came mostly from one session, and three repeats did not show it again. Four of the nine names in the yearly question are also ordinary words, so that row says little.</p>
    </section>

    <section class="block" aria-labelledby="limits-h">
      <div class="block-head"><h2 id="limits-h">What this does and does not show</h2></div>
      <ul class="list">
        <li>OPTIC did not pass its own test on Opus 5.6. It met three of the four conditions set in advance. It missed the fourth, which was to use no more tokens than web search.</li>
        <li>The main test is narrow. Its 30 questions all ask which groups use a given tool or malware family. The <a href="#kinds-h">second test</a> shows that the lead does not carry over to every kind of question.</li>
        <li>The questions cover only the research teams that OPTIC reads. That helps OPTIC.</li>
        <li>November's 15 questions were public, and OPTIC has been improved since. The 15 new ones were not used in that work.</li>
        <li>Each round ran once per setup. That does not show how much a repeat would vary. In November, Opus 5.5 found {before_db} answers with OPTIC and {before_web} with web search. On the same questions in December it found {again_db55} and {again_web55}.</li>
        <li>The checker was also Claude Opus 5.6. A second model, from another company, judged 120 citations again and agreed on 97. It was mostly stricter. On its reading both leads shrink, to roughly 120 and 140, but they hold.</li>
        <li>The token counts leave out building and maintaining OPTIC.</li>
      </ul>
      <details class="data" id="table">
        <summary>Show every question</summary>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Question</th><th>Set</th><th class="num">OPTIC + Opus 5.6</th><th class="num">OPTIC + Opus 5.5</th><th class="num">Opus 5.6</th><th class="num">Opus 5.5</th><th class="num">Any</th></tr></thead>
            <tbody>{question_rows}</tbody>
          </table>
        </div>
      </details>
      <details class="data" id="runs">
        <summary>Show every total</summary>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Setup</th><th>Questions</th><th class="num">Supported</th><th class="num">Submitted</th><th class="num">Precision</th><th class="num">Tool calls</th><th class="num">Tokens</th><th class="num">Helper tokens</th><th class="num">Minutes</th><th class="num">List price</th></tr></thead>
            <tbody>{run_rows}</tbody>
          </table>
        </div>
        <p class="note">Without OPTIC, the models used web search. Tokens are the main model's: input, output, cache writes and cache reads. Helper tokens belong to the smaller model that reads web pages. List price is what the same tokens would cost through the API.</p>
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
    ap.add_argument("--results", type=Path, help="four_way.json to refresh the committed data from")
    ap.add_argument("--range", type=Path, help="range.json to refresh the committed data from")
    ap.add_argument("--retest", type=Path, help="retest.json to refresh the committed data from")
    args = ap.parse_args()
    if args.results:
        DATA.write_text(json.dumps(extract(json.loads(args.results.read_text(encoding="utf-8"))), indent=1) + "\n", encoding="utf-8")
    if args.range:
        RANGE.write_text(json.dumps(extract_range(json.loads(args.range.read_text(encoding="utf-8"))), indent=1) + "\n", encoding="utf-8")
    if args.retest:
        RETEST.write_text(json.dumps(extract_retest(json.loads(args.retest.read_text(encoding="utf-8"))), indent=1) + "\n", encoding="utf-8")
    PAGE.write_text(render(*(json.loads(p.read_text(encoding="utf-8")) for p in (DATA, NOVEMBER, RANGE, RETEST))), encoding="utf-8")
    print(f"wrote {PAGE.relative_to(ROOT)} from {DATA.relative_to(ROOT)}")
    from structured_data import main as write_structured_data  # the rewrite above drops the page's JSON-LD

    write_structured_data()


if __name__ == "__main__":
    main()
