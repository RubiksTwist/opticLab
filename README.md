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

The December 6, 2026 release holds 4,406 reports from seven vendors, published from 2005 to December 2026:

| Vendor | Reports |
| --- | ---: |
| Unit 42 | 979 |
| Sophos | 788 |
| Cisco Talos | 667 |
| Kaspersky (Securelist) | 609 |
| CrowdStrike | 507 |
| Google/Mandiant | 448 |
| Microsoft Security | 408 |

It has 39,714 relationships, including 16,477 links from threat actors to malware or tools.

Each release has these files:

- `optic-current.sqlite.xz` and `optic-current.sqlite.zip`: the same database in two formats. Unpacked, it is about 1 GB.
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
