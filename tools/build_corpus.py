"""Count a published corpus release and write the figures into the site.

    python tools/build_corpus.py <optic-current.sqlite> <release tag>

Download the release with: gh release download -R RubiksTwist/opticLab -p optic-current.sqlite.xz
Every figure goes to data/corpus.json and to the elements that name it: <b data-n="reports">7,596</b>. The vendor
bars and the name chart are rebuilt between the corpus:vendors and corpus:names markers. Attributes cannot hold an
element, so meta descriptions are matched by pattern. The script fails when a page lacks a figure it should show, or
when an example on the home page is not in the release (tools/check_home_examples.py).

A finding is one mention row: an entity in a report, with its quote. Threat actors are groups, so APT29 and Midnight
Blizzard count once. Malware families and CVEs are distinct names. Technique IDs are the IDs as reports gave them.
The name chart counts the reports OPTIC files under one group, and those whose title or text has one of its names.
"""
import json
import re
import sqlite3
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHOWN_VENDORS = 11
NAME_EXAMPLE = ("APT29", "Cozy Bear")
READERS = (("glm", "GLM 5.3 Flash"), ("sonnet-5-5)", "Claude Sonnet 5.5"), ("haiku", "Claude Haiku 5.5"), ("gpt", "GPT-6"))


def reader(model: str) -> str:
    """The model that did the main read; later passes are listed after a plus sign."""
    main = model.split("+")[0]
    return next((name for mark, name in READERS if mark in main), "Built by hand")


def name_example(rows) -> dict:
    """How many of a group's reports a text search for one of its names finds."""
    group, name = NAME_EXAMPLE
    letters = lambda text: re.sub(r"[\W_]", "", text).lower()
    reports = rows("select title || ' ' || coalesce(body_text, '') from articles where article_id in (select m.article_id from"
                   " article_entity_mentions m join actor_clusters c on c.entity_id = m.entity_id"
                   f" where m.entity_type = 'threat_actor' and c.cluster_name = '{group}')")
    return {"group": group, "name": name, "reports": len(reports), "found": sum(letters(name) in letters(text) for (text,) in reports)}


def count(database: Path, tag: str) -> dict:
    with sqlite3.connect(f"file:{database}?mode=ro", uri=True) as connection:
        rows = lambda sql: connection.execute(sql).fetchall()
        one = lambda sql: rows(sql)[0][0]
        distinct = "select count(distinct entity_id) from article_entity_mentions where entity_type = '{}'"
        readers: dict[str, int] = {}
        for model, n in rows("select model_used, count(*) from article_extractions group by 1"):
            readers[reader(model)] = readers.get(reader(model), 0) + n
        findings = one("select count(*) from article_entity_mentions")
        return {
            "release": tag,
            "as_of": date.fromisoformat(re.sub(r"^daily-(\d{4})(\d\d)(\d\d)T.*", r"\1-\2-\3", tag)).isoformat(),
            "reports": one("select count(*) from articles"),
            "vendors": dict(rows("select vendor, count(*) from articles group by 1 order by 2 desc, 1")),
            "findings": findings,
            "quoted": one("select count(*) from article_entity_mentions where trim(source_quote) <> ''"),
            "relationships": one("select count(*) from article_relationships"),
            "actor_software_links": one("select count(*) from article_relationships where subject_type = 'threat_actor'"
                                        " and object_type in ('malware', 'tool')"),
            "actors": one("select count(distinct c.cluster_entity_id) from article_entity_mentions m join actor_clusters c"
                          " on c.entity_id = m.entity_id where m.entity_type = 'threat_actor'"),
            "malware": one(distinct.format("malware")),
            "cves": one(distinct.format("cve")),
            "techniques": one("select count(distinct source_attack_id) from article_technique_facts"),
            "provenance": dict(rows("select provenance, count(*) from article_entity_mentions group by 1")),
            "readers": dict(sorted(readers.items(), key=lambda kv: -kv[1])),
            "name_example": name_example(rows),
        }


def shown(corpus: dict) -> dict[str, str]:
    """The figures as the pages print them, by data-n name."""
    day = date.fromisoformat(corpus["as_of"])
    out = {k: f"{v:,}" for k, v in corpus.items() if isinstance(v, int)}
    out |= {f"provenance-{k}": f"{v:,}" for k, v in corpus["provenance"].items()}
    out |= {f"reader-{name.split()[0].lower() if 'Claude' not in name else name.split()[1].lower()}": f"{v:,}"
            for name, v in corpus["readers"].items()}
    names = corpus["name_example"]
    out |= {"names-reports": f"{names['reports']:,}", "names-found": f"{names['found']:,}", "names-missed": f"{names['reports'] - names['found']:,}"}
    out["sources"] = str(len(corpus["vendors"]))
    out["quoted-share"] = f"{int(corpus['quoted'] / corpus['findings'] * 10000) / 100:.2f}%"
    out["as-of"] = f"{day:%b} {day.day}, {day.year}"
    return out


def vendor_bars(corpus: dict) -> str:
    vendors = list(corpus["vendors"].items())
    top = vendors[0][1]
    bars = "\n".join(
        f'            <div tabindex="0" data-tip="{name}|{n:,}" aria-label="{name}: {n:,} reports"><span class="hb__name">{name}</span>'
        f'<span class="hb__track"><span class="hb__bar" style="--v:{n / top * 84:.1f}%"></span><span class="hb__v">{n:,}</span></span></div>'
        for name, n in vendors[:SHOWN_VENDORS])
    rest = ", ".join(f"{name}&nbsp;{n:,}" for name, n in vendors[SHOWN_VENDORS:])
    return f'<div class="hb">\n{bars}\n          </div>\n          <p class="hb__rest">{len(vendors) - SHOWN_VENDORS} more: {rest}</p>'


def name_chart(corpus: dict) -> str:
    """One page mark per report, the ones the search finds first."""
    example, across, step_x, step_y = corpus["name_example"], 16, 24, 30
    marks = [f"M{i % across * step_x} {i // across * step_y}h16v22h-16z" for i in range(example["reports"])]
    found = example["found"]
    height = -(-len(marks) // across) * step_y - 8
    return (f'<svg class="pages" viewBox="0 0 {across * step_x - 8} {height}" aria-hidden="true" focusable="false">'
            f'<path class="pages__found" d="{"".join(marks[:found])}"/><path class="pages__missed" d="{"".join(marks[found:])}"/></svg>')


def readme_block(corpus: dict, figures: dict[str, str], lead: str) -> str:
    day = date.fromisoformat(corpus["as_of"])
    rows = "\n".join(f"| {name} | {n:,} |" for name, n in corpus["vendors"].items())
    return (f"The {day:%B} {day.day}, {day.year} release holds {lead}:\n\n| Source | Reports |\n| --- | ---: |\n{rows}\n\n"
            f"It has {figures['relationships']} relationships, including {figures['actor_software_links']} links from threat "
            "actors to malware or tools.")


def replace(text: str, pattern: str, new, where: str) -> str:
    text, n = re.subn(pattern, new, text, flags=re.S)
    if not n:
        sys.exit(f"{where}: nothing matches {pattern!r}")
    return text


def main() -> None:
    corpus = count(Path(sys.argv[1]), sys.argv[2])
    (ROOT / "data" / "corpus.json").write_text(json.dumps(corpus, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    figures = shown(corpus)
    lead = f"{figures['reports']} reports from {figures['sources']} security research teams"
    phrase = r"[\d,]+ reports from [\w ]+? security (?:vendors|research teams)"
    for name in ("index.html", "method.html", "tools/structured_data.py"):
        path = ROOT / name
        text = path.read_bytes().decode("utf-8")
        for key in set(re.findall(r'data-n="([\w-]+)"', text)):
            if key not in figures:
                sys.exit(f"{name}: no figure named {key}")
            text = re.sub(rf'(data-n="{key}"[^>]*>)[^<]*', lambda m: m[1] + figures[key], text)
        if name != "method.html":
            text = replace(text, phrase, lead, name)
        if name == "index.html":
            text = replace(text, r"(<!-- corpus:vendors -->).*?(<!-- /corpus:vendors -->)",
                           lambda m: f"{m[1]}\n          {vendor_bars(corpus)}\n          {m[2]}", name)
            text = replace(text, r"(<!-- corpus:names -->).*?(<!-- /corpus:names -->)", lambda m: f"{m[1]}{name_chart(corpus)}{m[2]}", name)
        path.write_bytes(text.encode("utf-8"))
    readme = ROOT / "README.md"
    text = replace(readme.read_text(encoding="utf-8"), r"(<!-- corpus:start -->).*?(<!-- corpus:end -->)",
                   lambda m: f"{m[1]}\n{readme_block(corpus, figures, lead)}\n{m[2]}", "README.md")
    readme.write_text(text, encoding="utf-8", newline="\n")
    subprocess.run([sys.executable, str(ROOT / "tools" / "structured_data.py")], check=True)
    subprocess.run([sys.executable, str(ROOT / "tools" / "check_home_examples.py"), sys.argv[1]], check=True)
    print(json.dumps({k: v for k, v in corpus.items() if k != "vendors"}, indent=1))


main()
