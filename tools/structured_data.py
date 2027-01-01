"""Write schema.org JSON-LD into each page between <!-- jsonld:start --> and <!-- jsonld:end --> in <head>.

The homepage describes the corpus as a Dataset; every other page is an Article. Case-page dates are the ones the
homepage lists; method dates from the commit that published it (7bdddb2), benchmark from its latest run.
build_benchmark.py calls main() after rewriting its page. Rerun after changing the table below: python tools/structured_data.py
It stops before writing anything when a page's search description is longer than DESCRIPTION_LIMIT.
Validate with https://search.google.com/test/rich-results.
"""
import html
import json
import re
from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
SITE = "https://opticlab.net"
AUTHOR = {"@type": "Person", "name": "Alex Cheung", "url": "https://www.linkedin.com/in/alex-cheung-878632290/"}
LICENSE = "https://creativecommons.org/licenses/by-nc/4.0/"
DESCRIPTION_LIMIT = 165  # characters; our own limit, because Google cuts long ones off and publishes no number
LATEST = "https://github.com/RubiksTwist/opticLab/releases/latest/download/"

DATASET = {
    "@context": "https://schema.org",
    "@type": "Dataset",
    "name": "OPTIC threat-intelligence corpus",
    "description": ("Findings extracted from 7,596 reports from 24 security research teams, among them "
                    "Google/Mandiant, Unit 42, Microsoft, Cisco Talos, Sophos, CrowdStrike and Kaspersky: threat "
                    "actors, malware, tools, CVEs, ATT&CK techniques and the relationships between them. Every finding is tied to the sentence in the report "
                    "it came from. A new SQLite snapshot is released whenever the corpus changes."),
    "url": f"{SITE}/",
    "sameAs": "https://github.com/RubiksTwist/opticLab",
    "keywords": ["threat intelligence", "cyber threat actors", "MITRE ATT&CK", "malware", "CVE", "MCP"],
    "license": LICENSE,
    "isAccessibleForFree": True,
    "creator": AUTHOR,
    "distribution": [
        {"@type": "DataDownload", "encodingFormat": "application/zip", "contentUrl": LATEST + "optic-current.sqlite.zip"},
        {"@type": "DataDownload", "encodingFormat": "application/x-xz", "contentUrl": LATEST + "optic-current.sqlite.xz"},
        {"@type": "DataDownload", "encodingFormat": "application/sql", "contentUrl": LATEST + "postgresql-schema.sql"},
    ],
}

ARTICLES = {  # page: (headline, datePublished)
    "iran": ("Patient operators: Iran's cyber operations, 2017 to 2025", "2026-03-25"),
    "pakistan": ("Economy of pressure: Pakistan's cyber operations, 2019 to 2025", "2026-04-05"),
    "shinyhunters": ("The Canvas extortion case: ShinyHunters", "2026-05-08"),
    "unc6201": ("UNC6201 threat model", "2026-05-31"),
    "unc3886": ("UNC3886 threat model", "2026-06-07"),
    "method": ("How OPTIC extracts and checks vendor reports", "2026-11-30"),
    "benchmark": ("Claude Opus with and without OPTIC", "2026-12-23"),
}


def published_at(day: str) -> str:
    """Google's Rich Results Test wants a time and offset: midnight US Eastern keeps the listed day."""
    return datetime.combine(date.fromisoformat(day), time(), ZoneInfo("America/New_York")).isoformat()


def article(page: str, headline: str, published: str, description: str) -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "Article",
        "headline": headline,
        "description": description,
        "datePublished": published_at(published),
        "author": AUTHOR,
        "publisher": {"@type": "Organization", "name": "OPTIC", "url": f"{SITE}/"},
        "image": f"{SITE}/share.jpg",
        "mainEntityOfPage": f"{SITE}/{page}",
        "license": LICENSE,
    }


def write(path: Path, data: dict) -> None:
    text = path.read_text(encoding="utf-8")
    block = ('<!-- jsonld:start -->\n<script type="application/ld+json">\n'
             + json.dumps(data, indent=2, ensure_ascii=False).replace("</", "<\\/")
             + "\n</script>\n<!-- jsonld:end -->")
    marked = re.compile(r"<!-- jsonld:start -->.*?<!-- jsonld:end -->", re.S)
    new = marked.sub(lambda _: block, text) if marked.search(text) else text.replace("</head>", block + "\n</head>", 1)
    if new != text:
        path.write_text(new, encoding="utf-8")
        print(path.relative_to(ROOT))


def check_descriptions() -> None:
    too_long = []
    for path in (*ROOT.glob("*.html"), *(ROOT / page / "index.html" for page in ARTICLES)):
        meta = path.exists() and re.search(r'<meta name="description" content="([^"]*)"', path.read_text(encoding="utf-8"))
        if meta and (length := len(html.unescape(meta.group(1)))) > DESCRIPTION_LIMIT:
            too_long.append(f"{path.relative_to(ROOT)}: description is {length} characters, limit {DESCRIPTION_LIMIT}")
    if too_long:
        raise SystemExit("\n".join(too_long))


def main() -> None:
    check_descriptions()
    write(ROOT / "index.html", DATASET)
    for page, (headline, published) in ARTICLES.items():
        for path in (ROOT / f"{page}.html", ROOT / page / "index.html"):
            if path.exists():
                meta = re.search(r'<meta name="description" content="([^"]*)"', path.read_text(encoding="utf-8"))
                write(path, article(page, headline, published, meta.group(1).replace("&amp;", "&")))


if __name__ == "__main__":
    main()
