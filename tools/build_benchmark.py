"""Build benchmark.html from the December 2026 comparison: Claude Opus 5.6 and 5.5, each with OPTIC and with web search.

    python tools/build_benchmark.py --results <OPTIC repo>/.cache/census_eval/dec23/four_way.json --range <OPTIC repo>/.cache/census_eval/dec24/range.json --retest <OPTIC repo>/.cache/census_eval/dec24-retest/retest.json --rerun <OPTIC repo>/.cache/progress_20261226/score.json

--results refreshes data/benchmark-2026-12-23.json from the private output of evals/web_search/four_way.py,
--range refreshes data/benchmark-range-2026-12-24.json from that of evals/web_search/question_range.py, and
--retest refreshes data/benchmark-retest-2026-12-24.json from that of evals/web_search/server_retest.py.
--rerun refreshes data/benchmark-rerun-2026-12-26.json from the scores of the same questions asked again after 71 reports were added.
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
RERUN = ROOT / "data" / "benchmark-rerun-2026-12-26.json"
PAGE = ROOT / "benchmark.html"

SIDES = (("db", "With OPTIC"), ("web", "With web search"))
MODELS = (("Opus 5.6", {"db": "db", "web": "web"}), ("Opus 5.5", {"db": "db55", "web": "web55"}))
ARMS = {"db": "OPTIC + Opus 5.6", "db55": "OPTIC + Opus 5.5", "web": "Opus 5.6", "web55": "Opus 5.5"}
SETS = {"a": "new", "b": "repeat"}
NOT_HELD = 64  # of the answers Opus 5.6 found only on the web: web_only_not_held in results.json, 42 new and 22 from November
TOOLS_WEB_ONLY, TOOLS_NOT_HELD = 136, 88  # docs/web_search_eval_retest_results_2026_12_24.md in the OPTIC repo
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


KINDS = {"cve": "Which groups exploited this flaw?", "counts": "How many posts name this group or tool each year?", "claims": "Has this group used this tool?",
         "tools": "Which tools has this group used since 2025?", "names": "What other names does this group have?", "new": "Which threats did this company write about, December 1 to 20?"}
PER_ROUND = {"claims": 10}  # statements in a round; every other kind has 3 questions
RETESTED = ("tools", "counts", "names")  # asked again after the December 24 fix


def extract_range(results: list[dict]) -> dict:
    keep = ("score", "pool", "right", "listed")
    for r in results:
        if r["kind"] == "counts":  # question_range.py also accepted a yearly count that is one off, which a guess of 1 often is
            for arm in r["arms"].values():
                arm["score"] = arm["right"] = sum(answer == real for _, _, answer, real in arm["cells"])
    return {"source": "evals/web_search/question_range.py in the OPTIC repo, pre-registered 2026-12-23", "models": ["claude-opus-5-6", "claude-opus-5-5"],
            "rounds": [{"kind": r["kind"], "round": int(r["round"][-1]), "arms": {a: {k: r["arms"][a][k] for k in keep} for a in ARMS},
                        "minutes": {a: round(r["cost"][a]["wall_seconds"] / 60, 1) for a in ARMS}} for r in results]}


def table_row(asked: str, middle: tuple, scores: list[int], pool: int) -> str:
    return (f'<tr><td class="asked">{asked}</td>' + "".join(f"<td>{m}</td>" if isinstance(m, str) else f'<td class="n">{m}</td>' for m in middle)
            + "".join(f'<td class="n">{n}</td>' for n in (*scores, pool)) + "</tr>")


def kind_row(rounds: list[dict], kind: str, arms: tuple[str, ...], middle: tuple = ()) -> str:
    mine = [r["arms"] for r in rounds if r["kind"] == kind]
    return table_row(KINDS[kind], middle, [sum(r[a]["score"] for r in mine) for a in arms], sum(r["db"]["pool"] for r in mine))


SIDE_BY_SIDE = ("db", "web", "db55", "web55")


def leader(rounds: list[dict]) -> tuple[str, str]:
    """Who led, and the same with its rounds. A side leads when it is ahead in more than half of the rounds, counting each model's."""
    gaps = [r[a["db"]] - r[a["web"]] for _, a in MODELS for r in rounds]
    for side, n in (("OPTIC", sum(g > 0 for g in gaps)), ("Web search", sum(g < 0 for g in gaps))):
        if n * 2 > len(gaps):
            return side, f"{side}, {n} of {len(gaps)} rounds"
    return "Close", "Close"


def current_rows(tool_test: list[dict], first: dict, retest: dict) -> tuple[str, dict[str, int]]:
    """One row per kind of question with its latest result, and how many kinds each side led."""
    side, text = leader([r["supported"] for r in tool_test])
    led = {"OPTIC": 0, "Web search": 0, "Close": 0, side: 1}
    rows = [table_row("Which groups use this tool?", (sum(len(r["questions"]) for r in tool_test), text),
                      [sum(r["supported"][a] for r in tool_test) for a in SIDE_BY_SIDE], sum(v["pool"] for r in tool_test for v in r["questions"].values()))]
    for kind in KINDS:
        rounds = (retest if kind in RETESTED else first)["rounds"]
        scores = [{a: x["score"] for a, x in r["arms"].items()} for r in rounds if r["kind"] == kind]
        side, text = leader(scores)
        led[side] += 1
        rows.append(kind_row(rounds, kind, SIDE_BY_SIDE, (len(scores) * PER_ROUND.get(kind, 3), text)))
    return "".join(rows), led


RETEST_ARMS = ("db", "dbwas", "web", "db55", "dbwas55", "web55")  # the fixed server, the one before it, web search


def extract_retest(results: list[dict]) -> dict:
    return {"source": "evals/web_search/server_retest.py in the OPTIC repo, pre-registered 2026-12-24", "models": ["claude-opus-5-6", "claude-opus-5-5"],
            "rounds": [{"kind": r["kind"], "round": int(r["round"][-1]), "arms": {a: {k: r["arms"][a][k] for k in ("score", "pool", "right", "listed")} for a in RETEST_ARMS}}
                       for r in results]}


RERUN_ARMS = ("dbnow", "dbnow55")  # OPTIC with the added reports, on Opus 5.6 and 5.5
RERUN_KINDS = {"use": "Which groups use this tool?", **{k: KINDS[k] for k in ("cve", "tools", "names")}}


def extract_rerun(results: list[dict]) -> dict:
    keep = {"was": "before", "now": "now", "web": "web", "listed": "listed", "needs_new_report": "only_in_added_reports"}
    return {"source": "The same questions asked again on 2026-12-26, OPTIC only, after 71 reports were added. before and web are December's scores.",
            "models": {"dbnow": "claude-opus-5-6", "dbnow55": "claude-opus-5-5"},
            "rounds": [{"kind": r["kind"], "round": r["round"], **{name: r[k] for k, name in keep.items()},
                        "questions": [{"item": q["item"], **{a: q[a] for a in RERUN_ARMS}} for q in r["questions"].values() if "item" in q]} for r in results]}


def rerun_values(again: dict, tool_test: list[dict]) -> dict:
    """The table of the questions asked again, and the numbers its text quotes."""
    total = lambda kind, key, arm: sum(r[key][arm] for r in again["rounds"] if r["kind"] == kind)
    rows = ""
    for kind, asked in RERUN_KINDS.items():
        *scores, last = (total(kind, key, arm) for arm in RERUN_ARMS for key in ("before", "now", "web"))
        rows += table_row(asked, (), scores, last)
    cmd = next(q for r in again["rounds"] for q in r["questions"] if q["item"] == "cmd")
    return {"rerun_rows": rows, "re_tools": total("tools", "now", "dbnow"), "re_tools_added": total("tools", "only_in_added_reports", "dbnow"),
            "re_cmd_was": next(v["db"] for r in tool_test for q, v in r["questions"].items() if r["items"][q] == "cmd"), "re_cmd": cmd["dbnow"],
            "re_rest_was": without(tool_test, "cmd", "db"), "re_rest": total("use", "now", "dbnow") - cmd["dbnow"]}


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


def render(d: dict, november: dict, first: dict, retest: dict, again: dict) -> str:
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
    kind_rows, led = current_rows(rounds, first, retest)
    example = next(v for r in rounds for q, v in r["questions"].items() if r["items"][q] == "QuasarRAT")
    words = ("none", "one", "two", "three", "four", "five", "six")
    change = lambda a, b: round((t[a]["all_tokens"] / t[b]["all_tokens"] - 1) * 100)
    return TEMPLATE.format(
        **{f"n_{a}": x["supported"] for a, x in t.items()}, **{f"min_{a}": minutes(x) for a, x in t.items()}, **{f"tok_{a}": millions(x["all_tokens"]) for a, x in t.items()},
        **{f"cmd_{a}": without(rounds, "cmd", a) for a in ARMS}, **{f"new_{a}": x["supported"] for a, x in by_set["New 15"].items()},
        **{f"again_{a}": x["supported"] for a, x in by_set["November's 15"].items()},
        eg_db=example["db"], eg_web=example["web"], ahead=rounds_ahead(rounds, "db", "web"), ahead55=rounds_ahead(rounds, "db55", "web55"),
        prec_low=f"{min(shares) * 100:.0f}", prec_high=f"{max(shares) * 100:.0f}",
        more=change("db", "web"), less=-change("db55", "web55"), helper=millions(t["web"]["helper_tokens"]), helper55=millions(t["web55"]["helper_tokens"]),
        before_db=before["db"]["supported"], before_web=before["web"]["supported"], web_only=only_web, together=only_db + shared + only_web, not_held=NOT_HELD,
        tools_web_only=TOOLS_WEB_ONLY, tools_not_held=TOOLS_NOT_HELD,
        legend=legend(), kind_rows=kind_rows, led_optic=led["OPTIC"], kinds=len(KINDS) + 1, led_web=words[led["Web search"]], close=words[led["Close"]],
        first_rows="".join(kind_row(first["rounds"], kind, SIDE_BY_SIDE) for kind in RETESTED),
        retest_rows="".join(kind_row(retest["rounds"], kind, RETEST_ARMS) for kind in RETESTED),
        sup_chart=columns(by_model(t, found), 800, [0, 200, 400, 600, 800], whole, "right answers"),
        token_chart=columns(by_model(t, lambda x: x["all_tokens"]), 9e6, [0, 3e6, 6e6, 9e6], lambda v: f"{v / 1e6:.0f}M" if v else "0", "tokens"),
        time_chart=columns(by_model(t, minutes), 60, [0, 20, 40, 60], whole, "minutes"),
        **rerun_values(again, rounds),
        ov_chart=ov_chart, question_rows=question_rows, run_rows=run_rows,
    )


TEMPLATE = """<!doctype html>
<html lang="en" data-type="software" data-radius="sharp" data-ground="sage" data-buttons="pill" data-motion>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Claude Opus with and without OPTIC</title>
<meta name="description" content="Claude Opus 5.6 and 5.5 listed the hacking groups that use a given tool. OPTIC took Opus 5.6 from {n_web} sourced answers to {n_db}, and Opus 5.5 from {n_web55} to {n_db55}. On most other questions, web search did better.">
<meta property="og:type" content="article">
<meta property="og:title" content="Claude Opus with and without OPTIC">
<meta property="og:description" content="OPTIC took Opus 5.6 from {n_web} sourced answers to {n_db}, and Opus 5.5 from {n_web55} to {n_db55}. On most other questions, web search did better.">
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
      <div class="nav__item"><a class="nav__link" href="https://observatory.opticlab.net/">Observatory</a></div>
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
      <h1>When OPTIC helps Claude, and when web search does better</h1>
      <p class="lede">OPTIC is a free database of threat reports from security companies. Claude can search it instead of the web. In December 2026 we asked two Claude models the same questions both ways, and counted the right answers for each kind of question. Then we added 71 missing reports to OPTIC and <a href="#again">asked it again</a>.</p>
    </header>

    <dl class="figs">
      <div><dt>Kinds of question</dt><dd><span class="fig">{led_optic} of {kinds}</span><span class="sub">OPTIC led on {led_optic} of the {kinds} kinds. Web search led on {led_web}, and {close} was close.</span></dd></div>
      <div><dt>Which groups use this tool? Opus 5.6</dt><dd><span class="fig">{n_db} vs {n_web}</span><span class="sub">Right answers with OPTIC and with web search, on 30 questions of this one kind.</span></dd></div>
      <div><dt>Which groups use this tool? Opus 5.5</dt><dd><span class="fig">{n_db55} vs {n_web55}</span><span class="sub">The same 30 questions, on the older model.</span></dd></div>
      <div><dt>Time for those 30</dt><dd><span class="fig">{min_db} min</span><span class="sub">With OPTIC, on either model. Web search took {min_web} and {min_web55} minutes.</span></dd></div>
    </dl>

    <section class="block" aria-labelledby="kinds-h" style="margin-top: var(--s-9)">
      <div class="block-head">
        <h2 id="kinds-h">The result depends on the question</h2>
        <p>Use OPTIC to find which groups use a tool or exploited a flaw. For most other questions, web search did better.</p>
        <p>The main reason is missing reports. In the question about a group's tools, web search found {tools_web_only} tools that OPTIC did not. {tools_not_held} of them appear only in reports that OPTIC did not hold at the time.</p>
        <p>This table shows the first test, before we added any of those reports.</p>
      </div>
      <div class="table-wrap">
        <table id="kinds">
          <thead><tr><th rowspan="2">Kind of question</th><th class="num" rowspan="2">Asked</th><th rowspan="2">Who led</th><th class="num" colspan="2">Opus 5.6</th><th class="num" colspan="2">Opus 5.5</th><th class="num" rowspan="2">Out of</th></tr>
            <tr><th class="num">OPTIC</th><th class="num">Web</th><th class="num">OPTIC</th><th class="num">Web</th></tr></thead>
          <tbody>{kind_rows}</tbody>
        </table>
      </div>
      <p class="note">Asked is the number of questions of that kind. One question can have many right answers, so compare OPTIC with web search inside a row. Do not add the rows up or compare one with another. A round is one set of questions on one model.</p>
      <p class="note">The rows on a group's tools, a group's other names and yearly posts were tested after we <a href="#fix">fixed OPTIC's search server</a> on December 24. The fix did not change the lookups behind the other rows. Four of the nine names in the yearly question are also ordinary words, so that row says little.</p>
    </section>

    <section class="block" id="again" aria-labelledby="again-h">
      <div class="block-head">
        <h2 id="again-h">After we added 71 missing reports</h2>
        <p>On December 26 we added 71 reports to OPTIC and asked it the same questions again. OPTIC found more right answers on all four kinds we repeated, on both models. On a group's tools it went from behind web search to ahead. On a group's other names, web search still leads.</p>
        <p>These questions now favor OPTIC. We chose the reports partly by looking at what OPTIC had missed on them, and most of the gain comes from those reports. For a group's tools, {re_tools_added} of the {re_tools} right answers on Opus 5.6 appear only in the added reports. We expect a smaller gain on questions OPTIC has not seen.</p>
      </div>
      <div class="table-wrap">
        <table>
          <thead><tr><th rowspan="2">Kind of question</th><th class="num" colspan="3">Opus 5.6</th><th class="num" colspan="3">Opus 5.5</th></tr>
            <tr><th class="num">OPTIC before</th><th class="num">OPTIC now</th><th class="num">Web</th><th class="num">OPTIC before</th><th class="num">OPTIC now</th><th class="num">Web</th></tr></thead>
          <tbody>{rerun_rows}</tbody>
        </table>
      </div>
      <p class="note">Right answers, judged by the same checker as before. We did not run web search again, so its scores are from December 23 and 24. We did not repeat the other three kinds of question.</p>
      <p class="note">Each round ran once, so some of the change is chance. On the Windows command line question (<code>cmd</code>), Opus 5.6 went from {re_cmd_was} right answers to {re_cmd}. On the other 29 tool questions it went from {re_rest_was} to {re_rest}.</p>
      <p class="note">The public database includes these reports from its first release after December 26.</p>
    </section>

    <section class="block" aria-labelledby="tool-h">
      <div class="block-head">
        <h2 id="tool-h">A closer look at "which groups use this tool?"</h2>
        <p>From here on, the numbers are from the first test, before the 71 reports.</p>
        <p>This kind has 30 questions, more than any other, because it was the first one we tested. It is also one that OPTIC is good at, so these numbers are not an overall score.</p>
        <p>Each question named one tool or malware family. Claude listed every hacking group that uses it and cited a report for each group. For QuasarRAT, Opus 5.6 found {eg_db} groups with OPTIC and {eg_web} with web search.</p>
        <p>A checker compared each answer with the report it cited, without being told which setup wrote it. An answer is right when the report supports it. The checker accepted {prec_low}% to {prec_high}% of the answers in every setup, so OPTIC's longer lists were about as accurate.</p>
      </div>
      {legend}
      {sup_chart}
      <p class="note">Right answers over the 30 questions. OPTIC was ahead in {ahead} of 10 rounds on Opus 5.6 and {ahead55} of 10 on Opus 5.5. One question, about the Windows command line (<code>cmd</code>), adds a lot to the lead. Without it, the scores are {cmd_db} to {cmd_web} on Opus 5.6 and {cmd_db55} to {cmd_web55} on Opus 5.5.</p>
    </section>

    <section class="block pair" aria-label="Tokens and time">
      <div>
        <div class="block-head">
          <h2>Token use depends on the model</h2>
          <p>Tokens are the text a model reads and writes, and they set its cost. On those 30 questions, OPTIC used {more}% more than web search on Opus 5.6 and {less}% fewer on Opus 5.5. Web search also has a smaller model read each page. Its {helper} and {helper55} tokens are not in this chart.</p>
        </div>
        {legend}
        {token_chart}
      </div>
      <div>
        <div class="block-head">
          <h2>OPTIC was faster on both</h2>
          <p>Minutes to answer those 30 questions. Both models took {min_db} with OPTIC. Web search took {min_web} on Opus 5.6 and {min_web55} on Opus 5.5.</p>
        </div>
        {legend}
        {time_chart}
      </div>
    </section>

    <section class="block" aria-labelledby="overlap-h">
      <div class="block-head">
        <h2 id="overlap-h">Each one finds groups that the other misses</h2>
        <p>On those 30 questions, Opus 5.6 found {together} right answers in total. {web_only} of them came only from web search. For {not_held} of those, OPTIC does not hold a report that shows it. Many are old Mandiant reports.</p>
      </div>
      {ov_chart}
    </section>

    <section class="block" aria-labelledby="limits-h">
      <div class="block-head"><h2 id="limits-h">How far to trust this</h2></div>
      <ul class="list">
        <li>We made OPTIC and ran this test. The rules were written down before each test ran.</li>
        <li>OPTIC missed one of the four goals we set for the 30 tool questions. On Opus 5.6 it was meant to use no more tokens than web search.</li>
        <li>The questions cover only security companies whose reports OPTIC reads. That helps OPTIC.</li>
        <li>Fifteen of the 30 tool questions repeat a test from November, and OPTIC has been improved since. The other 15 were not used in that work. On those alone, OPTIC led {new_db} to {new_web} on Opus 5.6 and {new_db55} to {new_web55} on Opus 5.5.</li>
        <li>The other kinds have 6 to 20 questions each, so their results are less certain than the tool questions.</li>
        <li>Each round ran once per setup, so a small gap may be chance. The repeated questions gave a steady result. Opus 5.5 found {before_db} answers with OPTIC and {before_web} with web search in November, then {again_db55} and {again_web55} in December.</li>
        <li>The checker was also Claude Opus 5.6. A model from another company judged 120 of the answers to the tool questions again and agreed on 97. It was mostly stricter. On its reading OPTIC still leads, by roughly 120 answers on Opus 5.6 and 140 on Opus 5.5.</li>
        <li>The token counts leave out building and maintaining OPTIC.</li>
      </ul>
      <details class="data" id="table">
        <summary>Show the 30 tool questions one by one</summary>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Question</th><th>Set</th><th class="num">OPTIC + Opus 5.6</th><th class="num">OPTIC + Opus 5.5</th><th class="num">Opus 5.6</th><th class="num">Opus 5.5</th><th class="num">Any setup</th></tr></thead>
            <tbody>{question_rows}</tbody>
          </table>
        </div>
      </details>
      <details class="data" id="runs">
        <summary>Show accuracy, tokens, time and price</summary>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Setup</th><th>Questions</th><th class="num">Right</th><th class="num">Listed</th><th class="num">Accepted</th><th class="num">Tool calls</th><th class="num">Tokens</th><th class="num">Helper tokens</th><th class="num">Minutes</th><th class="num">List price</th></tr></thead>
            <tbody>{run_rows}</tbody>
          </table>
        </div>
        <p class="note">Without OPTIC, the models used web search. Tokens are the main model's: input, output, cache writes and cache reads. Helper tokens belong to the smaller model that reads web pages. List price is what the same tokens would cost through the API.</p>
      </details>
      <details class="data">
        <summary>Show what the December 24 fix changed</summary>
        <p id="fix">Claude reaches OPTIC through a small search server. Until December 24, that server showed at most 12 tools for a group, even when OPTIC held more. It also counted a post only when OPTIC had extracted the name from it, and so missed other mentions. We fixed both. Then we put new questions to the fixed server, the old one and web search.</p>
        <p>The fixed server found more tools than the old one in every round, on both models. Web search still found more in 5 of 6 rounds, and more of its answers were wrong.</p>
        <div class="table-wrap">
          <table id="fixed">
            <caption>New questions, after the fix</caption>
            <thead><tr><th rowspan="2">Question</th><th class="num" colspan="3">Opus 5.6</th><th class="num" colspan="3">Opus 5.5</th><th class="num" rowspan="2">Out of</th></tr>
              <tr><th class="num">Fixed</th><th class="num">Old</th><th class="num">Web</th><th class="num">Fixed</th><th class="num">Old</th><th class="num">Web</th></tr></thead>
            <tbody>{retest_rows}</tbody>
          </table>
        </div>
        <p class="note">The fix did not target other names. The drop there on Opus 5.5 came mostly from one session, and three repeats did not show it again.</p>
        <div class="table-wrap">
          <table>
            <caption>Earlier questions, before the fix</caption>
            <thead><tr><th rowspan="2">Question</th><th class="num" colspan="2">Opus 5.6</th><th class="num" colspan="2">Opus 5.5</th><th class="num" rowspan="2">Out of</th></tr>
              <tr><th class="num">OPTIC</th><th class="num">Web</th><th class="num">OPTIC</th><th class="num">Web</th></tr></thead>
            <tbody>{first_rows}</tbody>
          </table>
        </div>
        <p class="note">A yearly count is right only when the number is exact. When this page first showed the test, it also accepted a count that was one off.</p>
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
    ap.add_argument("--rerun", type=Path, help="score.json to refresh the committed data from")
    args = ap.parse_args()
    if args.results:
        DATA.write_text(json.dumps(extract(json.loads(args.results.read_text(encoding="utf-8"))), indent=1) + "\n", encoding="utf-8")
    if args.range:
        RANGE.write_text(json.dumps(extract_range(json.loads(args.range.read_text(encoding="utf-8"))), indent=1) + "\n", encoding="utf-8")
    if args.retest:
        RETEST.write_text(json.dumps(extract_retest(json.loads(args.retest.read_text(encoding="utf-8"))), indent=1) + "\n", encoding="utf-8")
    if args.rerun:
        RERUN.write_text(json.dumps(extract_rerun(json.loads(args.rerun.read_text(encoding="utf-8"))), indent=1) + "\n", encoding="utf-8")
    PAGE.write_text(render(*(json.loads(p.read_text(encoding="utf-8")) for p in (DATA, NOVEMBER, RANGE, RETEST, RERUN))), encoding="utf-8")
    print(f"wrote {PAGE.relative_to(ROOT)} from {DATA.relative_to(ROOT)}")
    from structured_data import main as write_structured_data  # the rewrite above drops the page's JSON-LD

    write_structured_data()


if __name__ == "__main__":
    main()
