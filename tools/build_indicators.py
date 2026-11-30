"""Build an article's indicator pack from the OPTIC database.

    py -3.13 tools/build_indicators.py shinyhunters
    py -3.13 tools/build_indicators.py all [--as-of 2026-11-30]

For each article file in tools/indicator_sets/ it reads, read-only, the IOC mentions of the article's source reports
(one preferred extraction per report), keeps only values that pass a strict pattern for their type and every filter
below, deduplicates them, and writes:
  data/indicators/<article>.csv   refanged values, one row per indicator, ready for a SIEM lookup
  data/indicators/<article>.json  the same records with a header: build date, report list, counts, dropped values
and rewrites the page between <!-- indicators:start --> and <!-- indicators:end -->.

The build date (--as-of, default today) decides which network indicators are historical. With the
same data and the same build date, a rerun leaves every file byte for byte the same.
Adding an article is one tools/indicator_sets/<article>.json file plus the two markers in its page.
That folder's README.md documents the file, the filters and the shared lists.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import datetime as dt
import functools
import html
import io
import ipaddress
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT.parent
OUT = ROOT / "data" / "indicators"
START, END = "<!-- indicators:start -->", "<!-- indicators:end -->"


# ------------------------------------------------------------------ registry
# One JSON file per article in tools/indicator_sets/, named <article>.json. Its schema is in README.md there.
# Files whose name starts with "_" are the shared lists, not articles.
SETS = Path(__file__).resolve().parent / "indicator_sets"


@dataclass(frozen=True)
class Report:
    url: str        # matched exactly against optic.articles.source_url
    cited_in: str   # where the article cites it


@dataclass(frozen=True)
class Detection:
    url: str        # the report that publishes it
    block: int      # index of the fenced code block in the stored report text
    starts: str     # the block must start with this, so a changed report fails loudly
    label: str      # the report's own name or description for the block


@dataclass(frozen=True)
class Exclude:
    value: str      # a value as the pack would hold it
    reason: str     # why this article leaves it out


@dataclass(frozen=True)
class Article:
    page: str
    reports: tuple[Report, ...]
    detections: tuple[Detection, ...] = ()
    notes: tuple[str, ...] = ()        # hand-written HTML paragraphs about specific indicators
    excludes: tuple[Exclude, ...] = ()


def keys(obj, need: set[str], allow: set[str], where: str) -> dict:
    if not isinstance(obj, dict) or not need <= obj.keys() <= need | allow:
        sys.exit(f"{where} needs keys {sorted(need)}, may have {sorted(allow)}, got "
                 f"{sorted(obj) if isinstance(obj, dict) else type(obj).__name__}")
    return obj


def parse_set(path: Path) -> Article:
    """One registry file, checked strictly: unknown or missing keys stop the build."""
    n = path.name
    d = keys(json.loads(path.read_text(encoding="utf-8")), {"page", "reports"},
             {"detections", "notes", "exclude", "comment"}, n)
    reports = tuple(Report(**keys(r, {"url", "cited_in"}, set(), f"{n}: each report")) for r in d["reports"])
    detections = tuple(Detection(**keys(x, {"url", "block", "starts", "label"}, set(), f"{n}: each detection"))
                       for x in d.get("detections", []))
    excludes = tuple(Exclude(**keys(x, {"value", "reason"}, set(), f"{n}: each exclude")) for x in d.get("exclude", []))
    urls = [r.url for r in reports]
    if not reports or len(set(urls)) != len(urls):
        sys.exit(f"{n}: reports must be a non-empty list of distinct URLs")
    if stray := [x.url for x in detections if x.url not in urls]:
        sys.exit(f"{n}: detections from reports outside the set: {stray}")
    if len({x.value.lower() for x in excludes}) != len(excludes) or not all(x.reason.strip() for x in excludes):
        sys.exit(f"{n}: each exclude needs a distinct value and a reason")
    return Article(page=d["page"], reports=reports, detections=detections, notes=tuple(d.get("notes", [])),
                   excludes=excludes)


def registry() -> dict[str, Article]:
    return {p.stem: parse_set(p) for p in sorted(SETS.glob("*.json")) if not p.name.startswith("_")}


# ------------------------------------------------------------------ indicator types
TYPES = ("ip", "domain", "url", "sha256", "sha1", "md5")     # page and file order
DB_TYPE = {"ip": "ip", "domain": "domain", "url": "url", "hash_sha256": "sha256", "hash_sha1": "sha1", "hash_md5": "md5"}
LABEL = {"ip": "IP", "domain": "Domain", "url": "URL", "sha256": "SHA-256", "sha1": "SHA-1", "md5": "MD5"}
NOUN = {"ip": ("IP address", "IP addresses"), "domain": ("domain", "domains"), "url": ("URL", "URLs"),
        "sha256": ("SHA-256 hash", "SHA-256 hashes"), "sha1": ("SHA-1 hash", "SHA-1 hashes"), "md5": ("MD5 hash", "MD5 hashes")}
NETWORK = {"ip", "domain", "url"}
HASH_LEN = {"md5": 32, "sha1": 40, "sha256": 64}
DOMAIN = re.compile(r"(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")
URL = re.compile(r"(?P<scheme>https?|ftp)://(?P<host>[^/:?#\s]+)(?::\d{1,5})?(?:[/?#]\S*)?", re.I)


class Rejected(ValueError):
    """A value the pack leaves out. `filter` names the kind of reason, for counts; the message is the reason."""
    def __init__(self, filter_: str, reason: str):
        super().__init__(reason)
        self.filter = filter_


def straight_quotes(text: str) -> str:
    """Web pages typeset quote marks in published queries as curly quotes, which no query language parses."""
    return text.translate(str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'"}))


def refang(s: str) -> str:
    s = re.sub(r"\s*[\[({]\s*(?:\.|dot)\s*[\])}]\s*", ".", s.strip(), flags=re.I)
    s = re.sub(r"\[:\]", ":", s)
    return re.sub(r"^hxxp", "http", s, flags=re.I)


def parse_value(kind: str, raw: str) -> str:
    """The refanged, canonical value, or Rejected when it fails its type's strict pattern."""
    v = refang(raw)
    if kind == "ip":
        try:
            return str(ipaddress.ip_address(v))
        except ValueError:
            raise Rejected("malformed", "not a valid IP address") from None
    if kind == "domain":
        h = v.lower().rstrip(".")
        if not DOMAIN.fullmatch(h):
            raise Rejected("malformed", "not a valid domain")
        return h
    if kind == "url":
        m = URL.fullmatch(v)
        if not m:
            raise Rejected("malformed", "not a valid URL")
        host = m["host"].lower().rstrip(".")
        try:
            host = str(ipaddress.ip_address(host))
        except ValueError:
            if not DOMAIN.fullmatch(host):
                raise Rejected("malformed", "not a valid URL host") from None
        return m["scheme"].lower() + "://" + host + v[m.end("host"):]
    h = v.lower()
    if not re.fullmatch(rf"[0-9a-f]{{{HASH_LEN[kind]}}}", h):
        raise Rejected("malformed", f"not a {HASH_LEN[kind]}-character hex {kind}")
    return h


def defang_host(h: str) -> str:
    sep = ":" if ":" in h else "."
    i = h.rfind(sep)
    return h if i < 0 else h[:i] + f"[{sep}]" + h[i + 1:]


def defang(kind: str, v: str) -> str:
    if kind in ("ip", "domain"):
        return defang_host(v)
    if kind == "url":
        m = URL.fullmatch(v)
        return re.sub(r"^http", "hxxp", m["scheme"]) + "://" + defang_host(m["host"]) + v[m.end("host"):]
    return v


# ------------------------------------------------------------------ filters
# Each filter drops a value at the boundary, before deduplication, and the JSON's dropped list keeps it with its
# reason. FILTERS names each kind of reason, one and many, in the order the page lists ties.
FILTERS = {
    "malformed": ("a malformed value", "malformed values"),
    "address": ("a private or reserved address", "private and reserved addresses"),
    "version": ("a version string", "version strings"),
    "file": ("a file name", "file names"),
    "tld": ("an unknown top-level domain", "unknown top-level domains"),
    "shared": ("a shared service", "shared services"),
    "report": ("a link to a source report", "links to the source reports"),
    "exclude": ("a value the article excludes", "values the article excludes"),
}
# A value ending in one of these is a file name. zip and mov are also top-level domains, so those stay only when
# the source quote shows the value as a host.
FILE_EXT = frozenset("php exe dll js doc docx docm xls xlsx xlsm xll ppt pptx pdf rtf hta vbs vbe ps1 bat cmd lnk jar "
                     "apk msi scr txt dat bin tmp log ini cfg xml json htm html asp aspx jsp cgi rar 7z gz iso img sys "
                     "zip mov".split())
ZERO_NET = ipaddress.ip_network("0.0.0.0/8")


@functools.cache
def tlds() -> frozenset[str]:
    """The IANA root zone list as bundled in indicator_sets/_iana_tlds.txt (its first line names the version)."""
    lines = (SETS / "_iana_tlds.txt").read_text(encoding="ascii").splitlines()
    return frozenset(l.strip().lower() for l in lines if l.strip() and not l.startswith("#"))


@functools.cache
def benign() -> dict[tuple[str, str], str]:
    """(type, value) -> reason, from indicator_sets/_benign.json."""
    d = keys(json.loads((SETS / "_benign.json").read_text(encoding="utf-8")), {"ip", "domain"}, {"comment"}, "_benign.json")
    out = {}
    for kind in ("ip", "domain"):
        for value, reason in d[kind].items():
            if parse_value(kind, value) != value or not reason.strip():
                sys.exit(f"_benign.json: {kind} {value!r} must be canonical and have a reason")
            out[(kind, value)] = reason
    return out


@dataclass(frozen=True)
class Rules:
    report_urls: frozenset[str]     # the article's report URLs, without a trailing slash
    report_hosts: frozenset[str]    # the hosts of those reports: the publishing vendors' blogs
    excludes: dict[str, str]        # lowercased value -> reason, from the registry


def rules_for(article: Article) -> Rules:
    return Rules(report_urls=frozenset(r.url.rstrip("/") for r in article.reports),
                 report_hosts=frozenset(urlsplit(r.url).hostname for r in article.reports),
                 excludes={x.value.lower(): x.reason for x in article.excludes})


def address_reason(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> str | None:
    if ip.version == 4 and ip in ZERO_NET:
        return "0.x address"
    for test, name in ((ip.is_loopback, "loopback"), (ip.is_link_local, "link-local"), (ip.is_multicast, "multicast"),
                       (ip.is_private, "private"), (ip.is_reserved, "reserved")):
        if test:
            return f"{name} address"
    return None if ip.is_global else "not a globally routed address"


def value_reason(kind: str, value: str, rules: Rules) -> Rejected | None:
    """The filters that need only the value. verify() runs these again on the written CSV."""
    if kind == "ip":
        if r := address_reason(ipaddress.ip_address(value)):
            return Rejected("address", r)
        if r := benign().get(("ip", value)):
            return Rejected("shared", r)
    if kind == "domain":
        ext = value.rsplit(".", 1)[1]
        if ext in FILE_EXT - tlds():
            return Rejected("file", f"file name ending in .{ext}, not a domain")
        if ext not in tlds():
            return Rejected("tld", f".{ext} is not a top-level domain on the IANA list")
        if r := benign().get(("domain", value.removeprefix("www."))):
            return Rejected("shared", r)
    if kind == "url":
        host = urlsplit(value).hostname
        try:
            if r := address_reason(ipaddress.ip_address(host)):
                return Rejected("address", f"URL on a {r}")
        except ValueError:
            if host.rsplit(".", 1)[1] not in tlds():
                return Rejected("tld", f"URL host .{host.rsplit('.', 1)[1]} is not a top-level domain on the IANA list")
        if value.split("#")[0].rstrip("/") in rules.report_urls:
            return Rejected("report", "link to a report in this article's set")
        if host in rules.report_hosts:
            return Rejected("report", f"link to {host}, the publishing vendor's blog")
    if r := rules.excludes.get(value.lower()):
        return Rejected("exclude", r)
    return None


def quote_reason(kind: str, value: str, raw: str, quote: str) -> Rejected | None:
    """The filters that read the source quote."""
    forms = sorted({raw, value})
    if kind == "ip":
        for f in forms:
            if m := re.search(rf"\w+/{re.escape(f)}(?![\w.])", quote):
                return Rejected("version", f"version string {m[0]}, not an address")
    if kind == "domain":
        ext = value.rsplit(".", 1)[1]
        if ext in FILE_EXT and not shown_as_host(forms, quote):
            return Rejected("file", f"file name ending in .{ext}: the source quote does not show it as a host")
    return None


def shown_as_host(forms: list[str], quote: str) -> bool:
    """The quote puts a scheme right before the value, or calls it a domain and does not put it in a path."""
    for f in forms:
        if re.search(rf"h(?:tt|xx)ps?\W{{1,6}}{re.escape(f)}(?![\w-])", quote, re.I):
            return True
        if re.search(r"\bdomains?\b", quote, re.I) and re.search(rf"(?<![\w/=.-]){re.escape(f)}(?![\w-])", quote, re.I):
            return True
    return False


# ------------------------------------------------------------------ related names
def squash(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def token_re(forms) -> re.Pattern:
    """A value as a whole token: not inside a longer value or a URL path. It may follow a scheme's // or an @."""
    alts = "|".join(re.escape(f) for f in sorted(set(forms), key=lambda f: (-len(f), f)))
    return re.compile(rf"(?<![\w.-])(?<!(?<!/)/)(?:{alts})(?![\w-]|\.\w)", re.I)


def names_in(text: str, names: set[str]) -> set[str]:
    return {n for n in names if len(n) >= 3 and re.search(rf"(?<!\w){re.escape(n)}(?!\w)", text, re.I)}


HEADING = re.compile(r"\s*#{1,6}\s")
LIST_ITEM = re.compile(r"\s*[-*]\s")


def value_places(quote: str, value: re.Pattern, known: re.Pattern, body_rows: list[str]) -> list[tuple[list[str], str]]:
    """(rows, context) for each line of the quote that holds the value.

    Stored table quotes flatten a whole table into one line, so the line alone does not say which row holds the
    value. When a line of the quote contains rows of the report body that hold the value, those body rows are the
    candidates. Otherwise the line itself is the one candidate, unless it is a table that holds other values too,
    which leaves no candidate. The context is the nearest markdown heading above the line inside the quote and, for
    a list item, the line ending in a colon that introduces the list."""
    out, heading, lead = [], "", ""
    for line in quote.splitlines():
        if HEADING.match(line):
            heading, lead = line, ""
            continue
        if not LIST_ITEM.match(line):
            lead = line if line.rstrip().endswith(":") else ""
        if not value.search(line):
            continue
        flat = squash(line)
        rows = sorted({squash(r) for r in body_rows if value.search(r) and len(squash(r)) < len(flat) and squash(r) in flat})
        if not rows and not ("|" in line and len({m.group(0).lower() for m in known.finditer(line)}) > 1):
            rows = [line]
        out.append((rows, heading + "\n" + (lead if LIST_ITEM.match(line) else "")))
    return out


def related_names(quote: str, value: re.Pattern, known: re.Pattern, body_rows: list[str], names: set[str]) -> set[str]:
    """The actor and malware names that the quote ties to the value: those in every candidate row, and those in
    the context above it. A line outside a table that lists several values and several names ties none of them."""
    def tied(row: str) -> set[str]:
        here = names_in(row, names)
        listed = len({m.group(0).lower() for m in known.finditer(row)}) > 1
        return set() if "|" not in row and listed and len({n.lower() for n in here}) > 1 else here
    found = set()
    for rows, context in value_places(quote, value, known, body_rows):
        found |= names_in(context, names)
        if rows:
            found |= set.intersection(*(tied(r) for r in rows))
    return found


def spelling(names: set[str], bodies: list[str]) -> dict[str, str]:
    """Lowercased name -> the spelling the reports use most; ties go to the first in code-point order."""
    seen = Counter()
    for n in names:
        p = re.compile(rf"(?<!\w){re.escape(n)}(?!\w)")
        seen[n] = sum(len(p.findall(b)) for b in bodies)
    best: dict[str, str] = {}
    for n in sorted(names, key=lambda n: (n.lower(), -seen[n], n)):
        best.setdefault(n.lower(), n)
    return best


# ------------------------------------------------------------------ records
def trim_quote(quote: str, forms: set[str]) -> str:
    """Keep the row that holds the value when the quote is a table or long; collapse whitespace."""
    lines = [l for l in (quote or "").splitlines() if l.strip()]
    if len(lines) > 1 and (any(" | " in l for l in lines) or len(quote) > 200):
        for l in lines:
            if any(re.search(rf"(?<![0-9A-Za-z.]){re.escape(f)}(?![0-9A-Za-z])", l, re.I) for f in forms):
                lines = [l]
                break
    return squash(" ".join(lines))


def build_records(data: dict, rules: Rules, as_of: dt.date):
    reports, named, rel_names = data["reports"], data["named"], data["rel_names"]
    cutoff = dt.date(as_of.year - 1, as_of.month, min(as_of.day, 28 if as_of.month == 2 else 31))
    body_rows = {u: [l for l in b.splitlines() if "|" in l] for u, b in data["bodies"].items()}
    known = {x: token_re(m["raw_name"] for m in data["mentions"] if m["extraction_id"] == x)
             for x in {m["extraction_id"] for m in data["mentions"]}}
    found: dict[tuple[str, str], list[dict]] = {}
    dropped, used = [], set()
    for m in data["mentions"]:
        rep = reports[m["article_id"]]
        kind = DB_TYPE.get(m["ioc_type"] or "")
        quote = m["source_quote"] or ""
        try:
            if not kind:
                raise Rejected("malformed", f"unknown ioc_type {m['ioc_type']!r}")
            value = parse_value(kind, m["raw_name"])
            if why := value_reason(kind, value, rules) or quote_reason(kind, value, m["raw_name"], quote):
                raise why
        except Rejected as e:
            if e.filter == "exclude":
                used.add(value.lower())
            dropped.append({"type": m["ioc_type"], "raw": m["raw_name"], "filter": e.filter, "reason": str(e),
                            "report_url": rep["url"]})
            continue
        pattern = token_re({m["raw_name"], value, defang(kind, value)})
        related = related_names(quote, pattern, known[m["extraction_id"]], body_rows[rep["url"]],
                                named.get(m["extraction_id"], set()))
        related |= rel_names.get((m["extraction_id"], m["entity_id"]), set())
        found.setdefault((kind, value.lower()), []).append({
            "kind": kind, "value": value, "rep": rep, "related": related,
            "quote": trim_quote(quote, {m["raw_name"], value, defang(kind, value)}),
        })
    if unused := sorted(set(rules.excludes) - used):
        sys.exit(f"excludes that match no value the other filters keep: {unused}")
    spell = spelling(set().union(*(c["related"] for cs in found.values() for c in cs)), list(data["bodies"].values()))
    records = []
    for (kind, _), cites in found.items():
        by_report: dict[str, dict] = {}
        for c in sorted(cites, key=lambda c: (c["rep"]["date"], c["rep"]["url"], c["quote"], c["value"])):
            by_report.setdefault(c["rep"]["url"], c)        # one citation per report: its first quote
        cs = list(by_report.values())
        first = cs[0]["rep"]["date"]
        related = {spell[n.lower()] for c in cites for n in c["related"]}
        records.append({
            "type": kind,
            "value": cs[0]["value"],
            "display": defang(kind, cs[0]["value"]),
            "first_reported": first,
            "historical": kind in NETWORK and dt.date.fromisoformat(first) < cutoff,
            "vendor": " ; ".join(c["rep"]["vendor"] for c in cs),
            "report_title": " ; ".join(c["rep"]["title"] for c in cs),
            "report_url": " ; ".join(c["rep"]["url"] for c in cs),
            "related": "; ".join(sorted(related, key=lambda n: (n.lower(), n))),
            "source_quote": " ; ".join(c["quote"] for c in cs),
        })
    records.sort(key=sort_key)
    dropped.sort(key=lambda d: (d["report_url"], str(d["type"]), d["raw"], d["reason"]))
    return records, dropped


def sort_key(r: dict):
    v = r["value"]
    if r["type"] == "ip":
        ip = ipaddress.ip_address(v)
        v = f"{ip.version}{int(ip):040d}"
    return (r["historical"], TYPES.index(r["type"]), -dt.date.fromisoformat(r["first_reported"]).toordinal(), v)


# ------------------------------------------------------------------ database (read-only)
PUBLISHER = re.compile(r"(?:\s+\|\s+(?:Mandiant|Google Cloud Blog))+$")


async def load(article: Article) -> dict:
    sys.path.insert(0, str(APP / "src"))
    from dotenv import load_dotenv
    load_dotenv(APP / ".env")
    from optic.database.connection import connect

    c = await connect()
    try:
        await c.execute("set default_transaction_read_only = on")
        urls = [r.url for r in article.reports]
        rows = await c.fetch("""
            select a.article_id::text, a.vendor, a.title, a.source_url, a.publication_date, a.body_text,
                   p.extraction_id::text
            from optic.articles a join optic.preferred_article_extractions p using (article_id)
            where a.source_url = any($1::text[])""", urls)
        by_url = {r["source_url"]: r for r in rows}
        missing = [u for u in urls if u not in by_url]
        if missing or len(rows) != len(urls):
            sys.exit(f"reports not matched exactly once in optic.articles: {missing or 'duplicate source_url'}")
        reports = {}
        for rep in article.reports:
            r = by_url[rep.url]
            reports[r["article_id"]] = {"article_id": r["article_id"], "vendor": r["vendor"],
                                        "title": PUBLISHER.sub("", r["title"]),
                                        "url": rep.url, "date": r["publication_date"].isoformat(),
                                        "cited_in": rep.cited_in, "extraction_id": r["extraction_id"]}
        xids = [r["extraction_id"] for r in rows]
        mentions = [dict(m) for m in await c.fetch("""
            select article_id::text, extraction_id::text, entity_id::text, raw_name, source_quote,
                   attributes_json->>'ioc_type' as ioc_type
            from optic.article_entity_mentions
            where extraction_id = any($1::uuid[]) and entity_type = 'ioc'
            order by article_id, raw_name, mention_id""", xids)]
        named: dict[str, set[str]] = {}
        for r in await c.fetch("""
            select m.extraction_id::text, m.raw_name, e.canonical_name
            from optic.article_entity_mentions m join optic.entities e using (entity_id)
            where m.extraction_id = any($1::uuid[]) and e.entity_type in ('threat_actor', 'malware')""", xids):
            named.setdefault(r["extraction_id"], set()).update({r["raw_name"], r["canonical_name"]})
        rel_names: dict[tuple[str, str], set[str]] = {}
        for r in await c.fetch("""
            select extraction_id::text,
                   case when subject_type = 'ioc' then subject_entity_id else object_entity_id end::text as ioc_id,
                   case when subject_type = 'ioc' then object_name else subject_name end as name
            from optic.article_relationships
            where extraction_id = any($1::uuid[])
              and ((subject_type = 'ioc' and object_type in ('threat_actor', 'malware'))
                or (object_type = 'ioc' and subject_type in ('threat_actor', 'malware')))""", xids):
            rel_names.setdefault((r["extraction_id"], r["ioc_id"]), set()).add(r["name"])
        bodies = {r["source_url"]: r["body_text"] or "" for r in rows}
    finally:
        await c.close()
    return {"reports": reports, "mentions": mentions, "named": named, "rel_names": rel_names, "bodies": bodies}


RULE_DECL = re.compile(r"^\s*(?:(?:private|global)\s+)*rule\s+\w+|^\s*(?:alert|drop|reject|pass|log)\s+(?:tcp|udp|icmp|ip)\s", re.M)


def vendor_blocks(article: Article, bodies: dict[str, str]) -> list[dict]:
    """Each published block, with how many YARA, YARA-L or Snort/Suricata rules it declares (0 for a query)."""
    out = []
    for d in article.detections:
        blocks = re.findall(r"```[^\n]*\n(.*?)```", bodies[d.url], flags=re.S)
        text = blocks[d.block].replace("\n\n", "\n").strip("\n") if d.block < len(blocks) else ""
        if not text.startswith(d.starts):
            sys.exit(f"detection block {d.block} of {d.url} no longer starts with {d.starts!r}")
        out.append({"url": d.url, "label": d.label, "text": text, "rules": len(RULE_DECL.findall(text))})
    return out


def detection_count(blocks: list[dict]) -> str:
    rules, queries = sum(b["rules"] for b in blocks), sum(not b["rules"] for b in blocks)
    return joined([f"{n} {w[n != 1]}" for n, w in ((rules, ("rule", "rules")), (queries, ("query", "queries"))) if n])


# ------------------------------------------------------------------ files
CSV_COLS = ("type", "value", "first_reported", "historical", "vendor", "report_title", "report_url", "related", "source_quote")


def csv_text(records: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(CSV_COLS)
    for r in records:
        w.writerow(["true" if r[c] is True else "false" if r[c] is False else r[c] for c in CSV_COLS])
    return buf.getvalue()


def counts(records: list[dict]) -> dict[str, int]:
    return {t: n for t in TYPES if (n := sum(r["type"] == t for r in records))}


def json_text(name: str, canonical: str, data: dict, records: list[dict], dropped: list[dict], as_of: dt.date) -> str:
    cited = Counter(u for r in records for u in r["report_url"].split(" ; "))
    reports = [{"vendor": r["vendor"], "title": r["title"], "url": r["url"], "publication_date": r["date"],
                "optic_article_id": r["article_id"], "cited_in": r["cited_in"], "indicators": cited.get(r["url"], 0)}
               for r in sorted(data["reports"].values(), key=lambda r: (r["date"], r["url"]))]
    doc = {
        "article": name,
        "page": canonical,
        "build_date": as_of.isoformat(),
        "historical_rule": "ip, domain or url first reported more than 12 months before build_date",
        "reports": reports,
        "counts": {"total": len(records), "by_type": counts(records),
                   "historical": sum(r["historical"] for r in records),
                   "current": sum(not r["historical"] for r in records),
                   "dropped": len(dropped),
                   "dropped_by_filter": {f: n for f in FILTERS if (n := sum(d["filter"] == f for d in dropped))}},
        "dropped": dropped,
        "indicators": records,
    }
    return json.dumps(doc, indent=2, ensure_ascii=False) + "\n"


# ------------------------------------------------------------------ page
def esc(s: str) -> str:
    return html.escape(s, quote=True)


def day(iso: str) -> str:
    d = dt.date.fromisoformat(iso)
    return f"{d:%b} {d.day}, {d.year}"


def plural(n: int, kind: str) -> str:
    return f"{n} {NOUN[kind][n != 1]}"


def joined(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


def is_are(n: int) -> str:
    return "is" if n == 1 else "are"


def freshness(records: list[dict], as_of: dt.date) -> str:
    n, hist = len(records), sum(r["historical"] for r in records)
    when = f"first reported more than 12 months before {day(as_of.isoformat())}"
    if hist == 0:
        return f"None is historical. Each was first reported within the 12 months before {day(as_of.isoformat())}."
    if hist == n:
        return f"All {n} are historical, {when}." if n > 1 else f"It is historical, {when}."
    old, every = counts([r for r in records if r["historical"]]), counts(records)
    lead = f"{n - hist} {is_are(n - hist)} current."
    if all(every[k] == v for k, v in old.items()):     # whole types are historical: name them
        what = joined([NOUN[k][0] if v == 1 else plural(v, k) for k, v in old.items()])
        return f"{lead} The {what} {is_are(hist)} historical, {when}."
    if len(old) == 1:
        (k, v), = old.items()
        return f"{lead} The other {'one is a historical ' + NOUN[k][0] if v == 1 else f'{v} are historical {NOUN[k][1]}'}, {when}."
    return f"{lead} The other {hist} are historical, {when}. They are {joined([plural(v, k) for k, v in old.items()])}."


def rows_html(records: list[dict], mixed: bool) -> str:
    out = []
    for r in records:
        srcs = " ".join(f'<a href="{esc(u)}" target="_blank" rel="noopener">{esc(t)}</a>'
                        for u, t in zip(r["report_url"].split(" ; "), r["report_title"].split(" ; ")))
        when = day(r["first_reported"]) + ('<br><span class="ioc-old">historical</span>' if mixed and r["historical"] else "")
        out.append(f'<tr><td>{LABEL[r["type"]]}</td><td class="mono">{esc(r["display"])}</td>'
                   f'<td class="nowrap">{when}</td><td>{esc(r["related"])}</td><td>{srcs}</td></tr>')
    return "\n".join(out)


def table_html(records: list[dict], caption: str, mixed: bool) -> str:
    return (f'<div class="table-wrap" tabindex="0"><table class="data data--w3 ioc"><caption>{caption}</caption>\n'
            '<thead><tr><th>Type</th><th>Value</th><th>First reported</th><th>Related</th><th>Source</th></tr></thead>\n'
            f'<tbody>\n{rows_html(records, mixed)}\n</tbody></table></div>')


def drop_html(id_: str, level: int, title: str, count: str, more: str, body: str, kind: str) -> str:
    """The shared dropdown (assets/site/article.css .drop, assets/site/drop.js). Without the script the body shows
    in full and the button stays hidden; the script collapses the body to a short preview and shows the button."""
    return (f'<section class="drop drop--{kind}" aria-labelledby="{id_}-h">\n'
            f'<div class="drop__head"><h{level} class="drop__title" id="{id_}-h">{title}</h{level}>'
            f'<span class="drop__count">{count}</span>'
            f'<button type="button" class="drop__toggle" aria-expanded="true" aria-controls="{id_}" data-more="{esc(more)}" hidden>'
            f'{esc(more)}</button></div>\n'
            f'<div class="drop__body" id="{id_}">\n{body}\n</div>\n</section>')


def code_html(label: str, text: str) -> str:
    return (f'<figure class="code"><figcaption class="code__label">{esc(label)}</figcaption>'
            f'<pre><code>{esc(text)}</code></pre></figure>')


SPL_IP = """| tstats count min(_time) as firstTime max(_time) as lastTime from datamodel=Network_Traffic.All_Traffic by All_Traffic.src_ip All_Traffic.dest_ip
| rename All_Traffic.* as *
| lookup {lk} value as dest_ip OUTPUT type as dest_ioc_type
| lookup {lk} value as src_ip OUTPUT type as src_ioc_type
| where dest_ioc_type="ip" OR src_ioc_type="ip"
| eval indicator=if(dest_ioc_type="ip", dest_ip, src_ip)
| lookup {lk} value as indicator OUTPUT first_reported historical related report_url
| sort 0 - lastTime
| convert ctime(firstTime) ctime(lastTime)
| table firstTime lastTime src_ip dest_ip indicator first_reported historical related report_url count"""

SPL_DOMAIN = """| tstats count min(_time) as firstTime max(_time) as lastTime from datamodel=Network_Resolution.DNS by DNS.src DNS.query
| rename DNS.* as *
| eval labels=split(lower(rtrim(query, ".")), "."), idx=mvrange(0, mvcount(labels)-1)
| eval candidate=mvmap(idx, mvjoin(mvindex(labels, idx, -1), "."))
| mvexpand candidate
| lookup {lk} value as candidate OUTPUT type as ioc_type value as indicator
| where ioc_type="domain"
| eval matched_field="DNS.query", seen=query
| append [
    | tstats count min(_time) as firstTime max(_time) as lastTime from datamodel=Web.Web by Web.src Web.dest Web.url
    | rename Web.* as *
    | eval hostname=mvdedup(mvappend(lower(replace(url, "^(?:[A-Za-z][A-Za-z0-9+.-]*://)?([^/:?#]+).*$", "\\1")), lower(dest)))
    | mvexpand hostname
    | eval labels=split(rtrim(hostname, "."), "."), idx=mvrange(0, mvcount(labels)-1)
    | eval candidate=mvappend(url, mvmap(idx, mvjoin(mvindex(labels, idx, -1), ".")))
    | mvexpand candidate
    | lookup {lk} value as candidate OUTPUT type as ioc_type value as indicator
    | where ioc_type="domain" OR ioc_type="url"
    | eval matched_field=if(ioc_type="url", "Web.url", "Web.url or Web.dest"), seen=url ]
| lookup {lk} value as indicator OUTPUT first_reported historical related report_url
| sort 0 - lastTime
| convert ctime(firstTime) ctime(lastTime)
| table firstTime lastTime src dest matched_field seen indicator ioc_type first_reported historical related report_url count"""

SPL_HASH = """| tstats count min(_time) as firstTime max(_time) as lastTime from datamodel=Endpoint.Processes by Processes.dest Processes.process_name Processes.process_hash
| rename Processes.* as *
| rename process_hash as hash_field, process_name as name
| eval matched_field="Processes.process_hash"
| append [
    | tstats count min(_time) as firstTime max(_time) as lastTime from datamodel=Endpoint.Filesystem by Filesystem.dest Filesystem.file_name Filesystem.file_hash
    | rename Filesystem.* as *
    | rename file_hash as hash_field, file_name as name
    | eval matched_field="Filesystem.file_hash" ]
| rex field=hash_field max_match=0 "(?<hash>\\b(?:[A-Fa-f0-9]{{64}}|[A-Fa-f0-9]{{40}}|[A-Fa-f0-9]{{32}})\\b)"
| mvexpand hash
| eval hash=lower(hash)
| lookup {lk} value as hash OUTPUT type as ioc_type value as indicator first_reported related report_url
| where isnotnull(ioc_type)
| sort 0 - lastTime
| convert ctime(firstTime) ctime(lastTime)
| table firstTime lastTime dest name matched_field indicator ioc_type first_reported related report_url count"""

FAMILIES = (   # (types it covers, id, title, what it matches, search)
    (("ip",), "ioc-spl-ip", "IP addresses",
     "Network_Traffic (All_Traffic.dest_ip and All_Traffic.src_ip)", SPL_IP),
    (("domain", "url"), "ioc-spl-domain", "Domains and URLs",
     "Network_Resolution (DNS.query) and Web (Web.url and Web.dest)", SPL_DOMAIN),
    (("sha256", "sha1", "md5"), "ioc-spl-hash", "File hashes",
     "Endpoint.Processes (process_hash) and Endpoint.Filesystem (file_hash)", SPL_HASH),
)


def page_block(name: str, article: Article, data: dict, records: list[dict], dropped: list[dict], vendor: list[dict],
               as_of: dt.date) -> str:
    n, c = len(records), counts(records)
    hist = sum(r["historical"] for r in records)
    reps = sorted(data["reports"].values(), key=lambda r: (r["date"], r["url"]))
    with_iocs = {u for r in records for u in r["report_url"].split(" ; ")}
    vendors = joined(sorted({r["vendor"] for r in reps}))
    lk = f"optic_{name}_iocs"
    filters = Counter(d["filter"] for d in dropped)
    kinds = joined([FILTERS[f][filters[f] != 1] for f in sorted(filters, key=lambda f: (-filters[f], list(FILTERS).index(f)))])
    left_out = (f' OPTIC also extracted {len(dropped)} {"value" if len(dropped) == 1 else "values"} that the build left out: '
                f'{kinds}. The JSON lists {"it" if len(dropped) == 1 else "each one"} with its reason.') if dropped else ""
    has_hash = any(t in c for t in HASH_LEN)
    mixed = 0 < hist < n
    parts = [
        f'<section class="part" id="indicators" aria-labelledby="indicators-h">',
        f'<h2 id="indicators-h">Indicators from the source reports</h2>',
        '<div class="prose">',
        f'<p>This pack holds {n} indicators that OPTIC extracted from {len(with_iocs)} of the {len(reps)} {esc(vendors)} '
        f'reports this article draws on. It has {joined([plural(v, k) for k, v in c.items()])}. {freshness(records, as_of)}'
        f'{left_out} Download the <a href="/data/indicators/{name}.csv" download>CSV</a> or the '
        f'<a href="/data/indicators/{name}.json" download>JSON</a>. The table defangs each value. The CSV and '
        'JSON do not, so tools can load them as they are.</p>',
        '<p>After review, you can alert on current network indicators or block them. Historical ones are for '
        'searching older logs. Blocking them may produce false positives, because addresses and domains get new owners.'
        + (' File hashes stay useful for hunts at any age.' if has_hash else '') + '</p>',
        *[f"<p>{note}</p>" for note in article.notes],
        '</div>',
        drop_html("ioc-table", 3, "Indicator table", f"{n} indicators" + (f", {n - hist} current and {hist} historical" if mixed else ""),
                  f"Show all {n} indicators",
                  table_html(records, f"{n} indicators{', current first' if mixed else ''}. Values are defanged.", mixed),
                  "table"),
        '<h3>Splunk searches</h3>',
        '<div class="prose">',
        f'<p>Upload the CSV as a lookup table file named <code>{lk}.csv</code>. Then create a lookup definition named '
        f'<code>{lk}</code> that points to it, and turn off case-sensitive match.</p>',
        '<p>Each search below runs <code>tstats</code> on a CIM data model and keeps the events whose fields match a value in '
        'the lookup. Set the time range to the period you want to search. Historical indicators need older data.'
        + (' An endpoint hash field can hold several hashes in one string, so the hash search pulls each one out with '
           '<code>rex</code> before the lookup.' if has_hash else '') + '</p>',
        '</div>',
    ]
    for kinds, id_, title, against, spl in FAMILIES:
        if any(k in c for k in kinds):
            text = spl.format(lk=lk)
            parts.append(drop_html(id_, 4, esc(title), f"{text.count(chr(10)) + 1} lines", "Show full search",
                                   code_html(f"Matches {against}", text), "code"))
    if vendor:
        has_rules, has_queries = any(b["rules"] for b in vendor), any(not b["rules"] for b in vendor)
        what = "rules and queries" if has_rules and has_queries else "rules" if has_rules else "queries"
        parts += ['<h3>Detection content published by the sources</h3>',
                  f'<p class="note">OPTIC copied these {what} from the reports as it stores them. Each label quotes the '
                  "report's rule names or description. Some web pages show curly quote marks. OPTIC changed "
                  f'them to straight quotes so the {what} parse. OPTIC has not tested them.</p>']
        for i, url in enumerate(dict.fromkeys(v["url"] for v in vendor), start=1):
            rep = next(r for r in reps if r["url"] == url)
            blocks = [v for v in vendor if v["url"] == url]
            count = detection_count(blocks)
            one = len(blocks) == 1 and blocks[0]["rules"] <= 1
            body = "\n".join([f'<p class="note"><a href="{esc(url)}" target="_blank" rel="noopener">Open the source report</a></p>',
                              *[code_html(b["label"], straight_quotes(b["text"])) for b in blocks]])
            parts.append(drop_html(f"ioc-vendor-{i}", 4, f'{esc(rep["title"])}, {day(rep["date"])}', count,
                                   f"Show the {'rule' if blocks[0]['rules'] else 'query'}" if one else f"Show all {count}",
                                   body, "code"))
    parts.append(f'<p class="note">Built from the OPTIC database on {day(as_of.isoformat())} with '
                 '<code>tools/build_indicators.py</code>.</p>')
    parts.append('</section>')
    parts.append('<script src="/assets/site/drop.js" defer></script>')
    return "\n".join(parts)


def write_if_changed(path: Path, text: str) -> bool:
    data = text.encode("utf-8")
    if path.exists() and path.read_bytes() == data:
        return False
    path.write_bytes(data)
    return True


# ------------------------------------------------------------------ verify what was written
def verify(name: str, data: dict, rules: Rules) -> list[str]:
    """Read the written CSV back: every value passes its pattern unchanged and every value-only filter, and every
    report_url is in the set."""
    allowed = {r["url"] for r in data["reports"].values()}
    problems = []
    with open(OUT / f"{name}.csv", encoding="utf-8", newline="") as f:
        for i, row in enumerate(csv.DictReader(f), start=2):
            try:
                if parse_value(row["type"], row["value"]) != row["value"]:
                    problems.append(f"line {i}: {row['value']} is not canonical")
                elif why := value_reason(row["type"], row["value"], rules):
                    problems.append(f"line {i}: {row['value']} should have been dropped: {why}")
            except (Rejected, KeyError) as e:
                problems.append(f"line {i}: {row['type']} {row['value']}: {e}")
            problems += [f"line {i}: report_url {u} not in the report set"
                         for u in row["report_url"].split(" ; ") if u not in allowed]
    return problems


def build(name: str, article: Article, as_of: dt.date) -> int:
    data = asyncio.run(load(article))
    rules = rules_for(article)
    records, dropped = build_records(data, rules, as_of)
    vendor = vendor_blocks(article, data["bodies"])
    OUT.mkdir(parents=True, exist_ok=True)
    page = ROOT / article.page
    text = page.read_text(encoding="utf-8")
    if text.count(START) != 1 or text.count(END) != 1:
        sys.exit(f"{article.page}: needs exactly one {START} and one {END}")
    canonical = re.findall(r'<link rel="canonical" href="([^"]+)"', text)
    if len(canonical) != 1:
        sys.exit(f"{article.page}: needs exactly one <link rel=\"canonical\">")
    head, rest = text.split(START)
    _, tail = rest.split(END)
    block = page_block(name, article, data, records, dropped, vendor, as_of)
    changed = [p.name for p, t in ((OUT / f"{name}.csv", csv_text(records)),
                                   (OUT / f"{name}.json", json_text(name, canonical[0], data, records, dropped, as_of)),
                                   (page, f"{head}{START}\n{block}\n{END}{tail}")) if write_if_changed(p, t)]
    problems = verify(name, data, rules)
    hist = sum(r["historical"] for r in records)
    print(f"{name}: {len(records)} indicators {counts(records)}, {len(records) - hist} current, {hist} historical, "
          f"{len(dropped)} dropped {dict(Counter(d['filter'] for d in dropped))}, "
          f"detections: {detection_count(vendor) if vendor else 'none'}; changed: {', '.join(changed) or 'nothing'}")
    for d in dropped:
        print(f"  dropped {d['type']} {d['raw']!r}: {d['reason']} ({d['report_url']})")
    for p in problems:
        print(f"  FAIL {p}")
    return 1 if problems else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sets = registry()
    ap.add_argument("article", choices=[*sets, "all"])
    ap.add_argument("--as-of", type=dt.date.fromisoformat, default=dt.date.today(), help="build date (YYYY-MM-DD)")
    a = ap.parse_args()
    return max(build(n, sets[n], a.as_of) for n in (sets if a.article == "all" else [a.article]))


if __name__ == "__main__":
    raise SystemExit(main())
