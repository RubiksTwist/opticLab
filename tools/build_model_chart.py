"""Write the model comparison on method.html from data/model-eval-2026-11-23.json.

    py -3.13 tools/build_model_chart.py

Replaces everything between <!-- model-eval:start --> and <!-- model-eval:end --> in method.html.
Scores are a dot plot (two runs per model, axis 80 to 95, never a bar from a cut baseline); cost is a
bar chart from $0. GLM 5.3 Flash wears OPTIC's blue, the comparison model a grey (highlight one, grey the
rest); every value is printed beside its mark and repeated in the table.
"""
from __future__ import annotations

import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "model-eval-2026-11-23.json"
PAGE = ROOT / "method.html"
START, END = "<!-- model-eval:start -->", "<!-- model-eval:end -->"
LO, HI = 80.0, 95.0


def pos(v: float) -> str:
    return f"{(v - LO) / (HI - LO) * 100:.2f}%"


def dot_rows(models: list[dict], key: str) -> str:
    rows = []
    for m in models:
        dots = "".join(
            f'<span class="me-dot me-{m["id"]}" style="left:{pos(r[key])}" '
            f'title="{html.escape(m["name"])}, run {r["run"]}: {r[key]:.1f}"></span>'
            for r in m["runs"]
        )
        vals = ", ".join(f'{r[key]:.1f}' for r in m["runs"])
        rows.append(
            f'<div class="me-row"><span class="me-name">{html.escape(m["name"])}</span>'
            f'<div class="me-track">{dots}</div><span class="me-val">{vals}</span></div>'
        )
    return "".join(rows)


def axis() -> str:
    ticks = "".join(f'<span class="me-tick" style="left:{pos(t)}">{t:.0f}</span>' for t in (80, 85, 90, 95))
    return f'<div class="me-row me-axis"><span></span><div class="me-track me-ticks">{ticks}</div><span></span></div>'


def render(d: dict) -> str:
    glm, haiku = d["models"]
    gb, hb = glm["runs"][1], haiku["runs"][1]
    cmax = 18.0
    cost_rows = "".join(
        f'<div class="me-row"><span class="me-name">{html.escape(m["name"])}</span>'
        f'<div class="me-track me-bars"><span class="me-bar me-{m["id"]}" style="width:{m["runs"][1]["cost"] / cmax * 100:.2f}%" '
        f'title="{html.escape(m["name"])}, run B: about ${m["runs"][1]["cost"]:.2f}"></span></div>'
        f'<span class="me-val">${m["runs"][1]["cost"]:.2f}</span></div>'
        for m in (glm, haiku)
    )
    table = "".join(
        f'<tr{" class=\"chosen\"" if m["used"] else ""}><td>{html.escape(m["name"])} with {html.escape(m["setup"])}{" (used)" if m["used"] else ""}</td>'
        f'<td>{r["run"]}</td><td class="num">{r["all"]:.1f}</td><td class="num">{r["held_out"]:.1f}</td><td class="num">${r["cost"]:.2f}</td></tr>'
        for m in d["models"] for r in m["runs"]
    )
    t = d["tuning_set_same_pipeline"]
    s = d["sonnet_link_pass"]
    sonnet_rows = "".join(
        f'<tr{" class=\"chosen\"" if "(used)" in x["name"] else ""}><td>{html.escape(x["name"])}</td>'
        f'<td class="num">{x["missed_recovered"]} of {s["missed_links"]}</td><td class="num">{x["found_kept"]} of {s["found_links"]}</td>'
        f'<td class="num">${x["usd_per_report"]:.3f}</td></tr>'
        for x in s["setups"]
    )
    full, used = s["setups"][2], s["setups"][1]
    ps = s["precision_sample"]
    axis_html = axis()
    ratio = hb["cost"] / gb["cost"]
    return f"""{START}
      <p>Two models were run against a reviewed answer key of {d["articles"]} articles, six from each vendor. For each article, reviewers listed every actor, piece of software, CVE, victim country, and technique it supports. The score is the F1 per article, averaged across those five categories. Held out means the {d["held_out"]} articles never used to tune the pipeline.</p>
      <div class="me">
        <div class="me-chart">
          <h3>Extraction score</h3>
          <div class="me-legend"><span><i class="me-key me-glm"></i>GLM 5.3 Flash</span><span><i class="me-key me-haiku"></i>Claude Haiku 5.5</span><span>One dot per run</span></div>
          {axis_html}
          <p class="me-sub">All {d["articles"]} articles</p>
          {dot_rows(d["models"], "all")}
          <p class="me-sub">{d["held_out"]} held-out articles</p>
          {dot_rows(d["models"], "held_out")}
        </div>
        <div class="me-chart">
          <h3>Estimated cost for 1,710 articles</h3>
          <div class="me-legend"><span>Run B, at list prices</span></div>
          {cost_rows}
        </div>
      </div>
      <p>In the clean run, Claude Haiku 5.5 scored {hb["all"]:.1f} to GLM 5.3 Flash's {gb["all"]:.1f} on all {d["articles"]} articles. The two tied at {gb["held_out"]:.1f} on the held-out articles. Claude Haiku 5.5 cost about {ratio:.0f} times as much. The gap between the models is smaller than the gap between repeat runs. On the 12 tuning articles, with the same technique pass on both, two runs of the same Haiku setup scored {t["haiku"][0]:.1f} and {t["haiku"][1]:.1f}. So OPTIC uses GLM 5.3 Flash, which gives about the same extraction quality for about a sixth of the price.</p>
      <h3 class="me-h">A bigger model found more actor-to-software links</h3>
      <p>GLM 5.3 Flash was weakest at naming which actor used which tool. The test used {s["test_reports"]} reports that MITRE ATT&amp;CK cites for actor-to-software links. It scored each setup against the {s["missed_links"]} links OPTIC was missing and the {s["found_links"]} it already had.</p>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Setup</th><th class="num">Missing links found</th><th class="num">Known links kept</th><th class="num">Cost per report</th></tr></thead>
          <tbody>{sonnet_rows}</tbody>
        </table>
      </div>
      <p>A full Sonnet extraction found the most. The Sonnet link pass got most of that gain for about a seventh of the price. It found {used["missed_recovered"]} of the missing links against {full["missed_recovered"]}, at ${used["usd_per_report"]:.2f} a report against ${full["usd_per_report"]:.2f}. So only the link pass ran on the corpus, on {s["date"][8:10].lstrip("0")} November 2026. It added {s["added_relationships"]:,} links. In a sample of {ps["of"]}, {ps["supported"]} were supported. That judge was also {ps["judge"]}, so the sample may overstate how well the pass did. The pass cost about ${s["corpus_list_usd"]} at list price.</p>
      <details>
        <summary>Show every run</summary>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Setup</th><th>Run</th><th class="num">All {d["articles"]}</th><th class="num">Held out</th><th class="num">Cost, 1,710 articles</th></tr></thead>
            <tbody>{table}</tbody>
          </table>
        </div>
        <p class="note">Two articles in Haiku's run A failed on an API credit limit. That run is scored on the 34 articles it finished. Its cost is low for the same reason. Costs are each run's token counts at list prices. The extraction OPTIC used before this one, made with {d["previous_model"]["name"]}, scored {d["previous_model"]["all_first_12"]} on the first 12 articles of the same key.</p>
      </details>
      {END}"""


def main() -> None:
    d = json.loads(DATA.read_text(encoding="utf-8"))
    page = PAGE.read_bytes().decode("utf-8")
    a, b = page.index(START), page.index(END) + len(END)
    PAGE.write_bytes((page[:a] + render(d) + page[b:]).encode("utf-8"))
    print(f"wrote the model comparison into {PAGE.name}")


if __name__ == "__main__":
    main()
