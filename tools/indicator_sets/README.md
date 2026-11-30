# Indicator sets

One JSON file per article. `tools/build_indicators.py` reads every `*.json` file here whose name does not start with `_`. The file name without `.json` is the article's name. It names the downloads (`data/indicators/<article>.csv` and `.json`) and the Splunk lookup (`optic_<article>_iocs`).

```
py -3.13 tools/build_indicators.py <article> --as-of 2026-11-30
py -3.13 tools/build_indicators.py all --as-of 2026-11-30
```

## Schema

```json
{
  "page": "shinyhunters.html",
  "comment": "optional free text about how the report set was matched; the generator ignores it",
  "reports": [
    {"url": "https://cloud.google.com/blog/...", "cited_in": "source list"}
  ],
  "detections": [
    {"url": "https://cloud.google.com/blog/...", "block": 0, "starts": "$e.metadata.product_name", "label": "The report's own description of the query"}
  ],
  "notes": ["<code>tuta[.]com</code> is a mail provider's domain, so ..."],
  "exclude": [{"value": "files.example.com", "reason": "a lab host in the report's screenshot, not the actor's"}]
}
```

| Key | Required | Meaning |
|---|---|---|
| `page` | yes | The article file, relative to the site root. It must hold one `<!-- indicators:start -->` and one `<!-- indicators:end -->` marker. The generator replaces everything between them. |
| `reports` | yes | The article's report set. `url` must equal `optic.articles.source_url` exactly, and each URL must be cited by the article. `cited_in` says where the article cites it, such as `source list`. The build stops if a URL matches no report or more than one. |
| `detections` | no | Detection queries that a report in the set publishes, copied verbatim. `block` is the index of the fenced code block (```` ``` ````) in the report's stored `body_text`, counting from 0. `starts` is text the block must start with, so the build stops if the stored report changes. `label` is the report's own description of the query. Never write a query yourself. |
| `notes` | no | Hand-written HTML paragraphs shown under the pack's lead, about specific indicators. Use them for a caveat the source report states, such as a shared mail provider's domain. Defang any value you write. |
| `exclude` | no | Values this article leaves out, each with its reason. `value` is the value as the pack would hold it (refanged). The build drops the value with that reason in the JSON's dropped list, and stops if an exclude matches no extracted value. Use it only for a value that no shared filter below catches. |
| `comment` | no | Free text. Ignored. |

Any other key stops the build.

## Filters

The generator drops these values at the boundary, before it deduplicates. The JSON's `dropped` list keeps each one with its `filter` and `reason`, and `counts.dropped_by_filter` counts them.

| Filter | Drops |
|---|---|
| `malformed` | A value that fails its type's strict pattern, such as a hash of the wrong length. |
| `address` | A private, loopback, link-local, multicast, reserved or `0.x` IP address, by Python's `ipaddress`, and a URL on one. |
| `version` | An IP address that the source quote shows right after a word and a slash, such as `Chrome/115.0.0.0`. It is a version number. |
| `file` | A domain that ends in a file extension such as `.php`, `.exe`, `.dll`, `.js` or `.doc`. `.zip` and `.mov` are real top-level domains, so a value ending in them stays only when the quote puts a scheme (`http`, `hxxp`) right before it, or calls it a domain and does not put it in a path. |
| `tld` | A domain or URL host whose top-level domain is not on the IANA list. |
| `shared` | An IP address or domain in `_benign.json`: public DNS resolvers, webmail, social platforms, file sharing, and the parent domains of cloud, CDN and dynamic DNS services. A value matches an entry exactly or with `www.` in front. A subdomain does not match, because an operator's host under `azurewebsites.net` is an indicator. |
| `report` | A URL that points at a report in the set, or at the publishing vendor's blog host. |
| `exclude` | A value in the registry's `exclude` list. |

### Shared lists

- `_benign.json` maps each shared-service IP address and domain to its reason. The ShinyHunters pack keeps `tuta.com` with its note, so it is not on the list.
- `_iana_tlds.txt` is IANA's root zone list, version 2026112900, last updated 2026-11-29, downloaded on 2026-11-30 from `https://data.iana.org/TLD/tlds-alpha-by-domain.txt`. Replace the file to update it. Its first line names the version.

## Related

`related` names an actor or malware only when the indicator's source quote ties it to the value. Stored table quotes are one long line, so the generator finds the table rows of the report's stored text that hold the value and that the quote contains, and keeps the names that every such row holds. When the quote is not a table, it keeps the names on the value's line, in the nearest markdown heading above it inside the quote, and, for a list item, in the line ending in a colon that introduces the list. A line outside a table that lists several values and several names ties none of them. Names that differ only in case become one name, spelled the way the reports spell it most often.

`py -3.13 tools/test_build_indicators.py` checks the filters and the row matching on small cases, and checks the built UNC3886 and UNC6201 packs against the families Google's tables give.

## Build date

`--as-of YYYY-MM-DD` pins the build date. Without it the build date is today. An IP, domain or URL is historical when the first report that cites it came out more than 12 months before the build date. Hashes are never historical. The build date also appears on the page and in the JSON header, so always pass `--as-of` and keep it the same across a set of articles. With the same data and the same `--as-of`, a second run changes no file.

## What the generator writes

- `data/indicators/<article>.csv`: refanged values, one row per indicator.
- `data/indicators/<article>.json`: the same records with a header holding the page's canonical URL, the build date, the report list, counts and the dropped values.
- The page section between the markers: a lead with counts and the downloads, the indicator table, one Splunk search per indicator family, and the vendor detections. The table, each search and each vendor report's queries are dropdowns (`.drop` in `assets/site/article.css`, toggled by `assets/site/drop.js`, which the section loads itself). The page needs no styles or scripts of its own.

After a build, it reads the CSV back and fails if a value does not pass its type's pattern or a filter that needs only the value, or if a `report_url` is outside the set.

## Executive summary markup

The summary is hand-written, not generated. It replaces the lede in the article head, right after the dek, and the contents list links to it first:

```html
<section class="exec-summary" id="summary" aria-labelledby="summary-h">
  <h2 id="summary-h">Executive summary</h2>
  <div class="prose"><p>...</p><p>...</p></div>
</section>
```

## Adding an article

1. Find the article's cited reports in `optic.articles` by `source_url`. Read only.
2. Write `tools/indicator_sets/<article>.json`.
3. Put the two markers in the article where the pack goes, before the sources section, and add "Indicators" to its contents list.
4. Run the build twice with the same `--as-of`. The second run must report `changed: nothing`.
