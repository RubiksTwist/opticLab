# OPTIC

OPTIC is a threat intelligence corpus built from vendor research reports. Every actor, malware family, tool, CVE and relationship in it cites the report it came from, with the vendor, the publication date, the URL and the quoted sentence.

OPTIC has two public parts:

| Part | Where | What it is |
| --- | --- | --- |
| Corpus | [Releases in this repo](https://github.com/RubiksTwist/opticLab/releases/latest) | A SQLite database of the current corpus. A new release is published whenever the corpus changes. |
| MCP server | [RubiksTwist/optic-mcp](https://github.com/RubiksTwist/optic-mcp) | Five read-only tools that let Claude, Codex or another MCP client query the corpus. |

The MCP server downloads the corpus for you, so most people only need the MCP server.

## Quick start

Use Python 3.11 or later.

```sh
python -m pip install git+https://github.com/RubiksTwist/optic-mcp
optic-mcp download --dir ./data
claude mcp add --transport stdio optic -- optic-mcp serve --db /absolute/path/to/data/optic-current.sqlite
```

`optic-mcp download` fetches the latest release from this repo, checks it against `SHA256SUMS` and unpacks it. Setup for Claude Desktop and Codex is in the [MCP server README](https://github.com/RubiksTwist/optic-mcp#connect-a-client).

The tools:

- `actor_brief`: one actor across vendors, with names, attribution, tools, exploited CVEs, targets and latest reports.
- `who_uses`: which actors use a given malware, tool, service or CVE.
- `whats_new`: reports published since a date, and what the corpus saw for the first time.
- `claim_evidence`: the stored links between two names, with their quotes.
- `report_counts`: how many reports mention one or more names per year or quarter.

## The corpus

<!-- corpus:start -->
The December 23, 2026 release holds 7,596 reports from 24 security research teams:

| Source | Reports |
| --- | ---: |
| Unit 42 | 1,016 |
| Cisco Talos | 794 |
| Sophos | 794 |
| Kaspersky | 632 |
| CrowdStrike | 511 |
| Microsoft Security | 492 |
| Google/Mandiant | 449 |
| Trend Micro | 434 |
| Malwarebytes | 334 |
| Zscaler | 316 |
| Fortinet | 315 |
| ESET | 204 |
| Recorded Future | 202 |
| Proofpoint | 186 |
| AhnLab | 181 |
| Symantec | 165 |
| Sekoia | 110 |
| Elastic | 101 |
| The DFIR Report | 78 |
| Expel | 76 |
| Lab52 | 68 |
| Volexity | 50 |
| HP Wolf Security | 49 |
| Google TAG | 39 |

It has 53,368 relationships, including 21,802 links from threat actors to malware or tools.
<!-- corpus:end -->

Each release has these files:

- `optic-current.sqlite.xz` and `optic-current.sqlite.zip`: the same database in two formats. Unpacked, it is about 1.5 GB.
- `SHA256SUMS`: checksums for every file.
- `manifest.json`: table counts, the database's SHA-256 and the reports new in that release.
- `README.txt`: column types, what was left out, and example queries.
- `sqlite-schema.sql` and `postgresql-schema.sql`: the schema in both databases.

You can query the database without the MCP server:

```sh
sqlite3 -readonly optic-current.sqlite
```

A release holds one extraction per report, the one OPTIC prefers. Earlier extraction versions stay in OPTIC's working database.

## This repository

This repo also holds the [opticlab.net](https://opticlab.net) website. `index.html`, `benchmark.html`, `method.html` and the report pages are the site. `schema.sql` is the PostgreSQL schema, and `schema-overview.md` explains the tables.

## Licensing

Website and schema code in this repo are MIT licensed. The MCP server is MIT licensed in its own repo. OPTIC database snapshots and derived data are licensed under CC BY-NC 4.0, as described in [LICENSE-DATA.md](LICENSE-DATA.md).

The reports OPTIC quotes, and the vendors' trademarks, belong to their publishers. A release grants no rights to that material.
