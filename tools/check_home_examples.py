"""Check every example on the home page against a corpus release.

    python tools/check_home_examples.py <optic-current.sqlite>

- <blockquote cite="URL">: the text is in that report, word for word. A <mark> does not change the text.
- data-src="URL": the element reads "Vendor, Mon D, YYYY" for that report.
- <tr data-group="APT29"> with <td data-vendor="CrowdStrike">: the vendor uses the name, and OPTIC files it in the group.
"""
import re
import sqlite3
import sys
from datetime import date
from html.parser import HTMLParser
from pathlib import Path

PAGE = Path(__file__).resolve().parents[1] / "index.html"


class Examples(HTMLParser):
    """Collects (kind, key, text) for each element the check covers."""

    def __init__(self):
        super().__init__()
        self.found, self.open, self.group = [], [], None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.group = a.get("data-group", self.group)
        key = (("quote", a["cite"]) if tag == "blockquote" else ("source", a["data-src"]) if "data-src" in a
               else ("name", (self.group, a["data-vendor"])) if tag == "td" and "data-vendor" in a else None)
        if key:
            self.open.append([tag, *key, ""])

    def handle_data(self, data):
        for item in self.open:
            item[3] += data

    def handle_endtag(self, tag):
        if self.open and self.open[-1][0] == tag:
            self.found.append(tuple(self.open.pop()[1:]))


def words(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().strip("\u201c\u201d\u2026").strip()


def problem(db: sqlite3.Connection, kind: str, key, text: str) -> str | None:
    if kind == "name":
        group, vendor = key
        hit = db.execute(
            "select 1 from article_entity_mentions m join articles a using (article_id) join actor_clusters c on c.entity_id = m.entity_id"
            " where c.cluster_name = ? and a.vendor = ? and m.raw_name = ? collate nocase", (group, vendor, text)).fetchone()
        return None if hit else f"{vendor} does not use this name for {group}"
    report = db.execute("select vendor, publication_date, body_text from articles where source_url = ?", (key,)).fetchone()
    if not report:
        return "no report has this URL"
    vendor, published, body = report
    if kind == "source":
        day = date.fromisoformat(published[:10])
        right = f"{vendor}, {day:%b} {day.day}, {day.year}"
        return None if text == right else f"should read {right!r}"
    stored = [q for (q,) in db.execute(
        "select source_quote from article_entity_mentions join articles using (article_id) where source_url = ?1"
        " union select source_quote from article_relationships join articles using (article_id) where source_url = ?1", (key,))]
    return None if any(text in words(source) for source in (body, *stored)) else "not in the report"


def main() -> None:
    page = Examples()
    page.feed(PAGE.read_text(encoding="utf-8"))
    with sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True) as db:
        bad = [f"{kind} {key} {text!r}: {why}" for kind, key, raw in page.found
               for text in [words(raw)] if (why := problem(db, kind, key, text))]
    if bad or not page.found:
        sys.exit("index.html examples failed:\n" + "\n".join(bad or ["none found"]))
    print(f"index.html: {len(page.found)} examples match the release")


main()
