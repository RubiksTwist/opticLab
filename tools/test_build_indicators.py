"""Checks for tools/build_indicators.py.

    py -3.13 tools/test_build_indicators.py

The first checks run the filters and the row matching on small cases and need no database. The last check reads
the built packs in data/indicators/ and compares the Related column with the families Google's tables give.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_indicators as b  # noqa: E402

RULES = b.Rules(report_urls=frozenset({"https://cloud.google.com/blog/topics/threat-intelligence/brickstorm-espionage-campaign"}),
                report_hosts=frozenset({"cloud.google.com"}), excludes={})


def dropped_by(kind: str, raw: str, quote: str = "") -> str | None:
    try:
        value = b.parse_value(kind, raw)
    except b.Rejected as e:
        return e.filter
    why = b.value_reason(kind, value, RULES) or b.quote_reason(kind, value, raw, quote)
    return why.filter if why else None


def test_filters():
    cases = [
        ("ip", "10.0.0.255", "", "address"),
        ("ip", "127.0.0.1", "", "address"),
        ("ip", "169.254.1.1", "", "address"),
        ("ip", "224.0.0.1", "", "address"),
        ("ip", "240.0.0.1", "", "address"),
        ("ip", "0.22.14.1", "", "address"),
        ("ip", "192.168.000.01", "", "malformed"),
        ("ip", "115.0.0.0", "Mozilla/5.0 (KHTML, like Gecko) Chrome/115.0.0.0 Safari/537.36", "version"),
        ("ip", "95.181.161.81", "certutil -f http[:]//95.181.161[.]81:443/l.exe", None),
        ("ip", "8.8.8.8", "tracert -d 8.8.8.8", "shared"),
        ("ip", "149.248.11.71", "GRIMBOLT | 149.248.11.71 | C2 IP", None),
        ("domain", "object[.]php", "", "file"),
        ("domain", "pdfreader[.]exe", "", "file"),
        ("domain", "cloudie[.]zip", "hxxps[://]x[.]net/cloudie[.]zip", "file"),
        ("domain", "cloudie[.]zip", "C2 domain: cloudie[.]zip", None),
        ("domain", "cloudie[.]zip", "hxxps://cloudie[.]zip/a", None),
        ("domain", "www[.]bookiq", "", "tld"),
        ("domain", "gmail[.]com", "", "shared"),
        ("domain", "www[.]dropbox[.]com", "", "shared"),
        ("domain", "azurewebsites[.]net", "", "shared"),
        ("domain", "ddns[.]net", "", "shared"),
        ("domain", "airline[.]azurewebsites[.]net", "", None),
        ("domain", "swissaccount[.]ddns[.]net", "", None),
        ("domain", "tuta[.]com", "", None),
        ("url", "https://cloud.google.com/blog/topics/threat-intelligence/brickstorm-espionage-campaign", "", "report"),
        ("url", "https://cloud.google.com/blog/products/identity-security/x", "", "report"),
        ("url", "https://10.0.0.255:5480/", "", "address"),
        ("url", "hxxp://128.199.6[.]246/3-Video-VLC.exe", "", None),
    ]
    for kind, raw, quote, want in cases:
        got = dropped_by(kind, raw, quote)
        assert got == want, f"{kind} {raw!r}: dropped by {got}, want {want}"


def test_exclude():
    rules = b.Rules(report_urls=frozenset(), report_hosts=frozenset(), excludes={"lab.example.com": "a lab host"})
    why = b.value_reason("domain", "lab.example.com", rules)
    assert why and why.filter == "exclude" and str(why) == "a lab host"
    data = {"reports": {"a": {"url": "u", "date": "2026-01-01", "vendor": "V", "title": "T"}},
            "mentions": [{"article_id": "a", "extraction_id": "x", "entity_id": "e", "raw_name": "other.example.com",
                          "source_quote": "other.example.com", "ioc_type": "domain"}],
            "named": {}, "rel_names": {}, "bodies": {"u": ""}}
    try:
        b.build_records(data, rules, b.dt.date(2026, 11, 30))
    except SystemExit as e:
        assert "lab.example.com" in str(e)
    else:
        raise AssertionError("an exclude that matches nothing must stop the build")


# The UNC6201 report's hash table, as OPTIC stores the quote (one line) and the report text (one row per line).
H = {"grimbolt1": "24a11a26a2586f4fba7bfe89df2e21a0809ad85069e442da98c37c4add369a0c",
     "grimbolt2": "dfb37247d12351ef9708cb6631ce2d7017897503657c6b882a711c0da8a9a591",
     "slaystyle": "92fb4ad6dee9362d0596fda7bbcfe1ba353f812ea801d1870e37bfc6376e624a",
     "brickstorm": "aa688682d44f0c6b0ed7f30b981a609100107f2d414a3a6e5808671b112d1878"}
BODY = ["Family | File Name | SHA256", f"GRIMBOLT | support | {H['grimbolt1']}", f"GRIMBOLT | out_elf_2 | {H['grimbolt2']}",
        f"SLAYSTYLE | default_jsp.java | {H['slaystyle']}", f"BRICKSTORM | N/A | {H['brickstorm']}"]
QUOTE = " ".join(BODY)          # the stored quote joins the rows with spaces
NAMES = {"GRIMBOLT", "SLAYSTYLE", "BRICKSTORM", "UNC6201"}


def related(quote: str, value: str, body: list[str], names=NAMES) -> set[str]:
    known = b.token_re([*H.values(), "149.248.11.71", "1.2.3.4", "5.6.7.8"])
    return b.related_names(quote, b.token_re({value}), known, [r for r in body if "|" in r], names)


def test_related_rows():
    for key, family in (("grimbolt1", "GRIMBOLT"), ("grimbolt2", "GRIMBOLT"), ("slaystyle", "SLAYSTYLE"),
                        ("brickstorm", "BRICKSTORM")):
        assert related(QUOTE, H[key], BODY) == {family}, key
    # No body row to isolate: a one-line table with several values ties no family, never all of them.
    assert related(QUOTE, H["slaystyle"], []) == set()
    # The value in two rows that agree keeps the shared name.
    rows = ["Family | Indicator | Type", "GRIMBOLT | wss://149.248.11.71/rest/apisession | C2 Endpoint",
            "GRIMBOLT | 149.248.11.71 | C2 IP"]
    assert related(" ".join(rows), "149.248.11.71", rows) == {"GRIMBOLT"}
    # A heading above a list ties its names. A list line with several values and several names ties none.
    assert related("## BRICKSTORM\n1.2.3.4 5.6.7.8", "1.2.3.4", []) == {"BRICKSTORM"}
    assert related("1.2.3.4 - GRIMBOLT sample 5.6.7.8 - SLAYSTYLE sample", "1.2.3.4", []) == set()
    assert related("SLAYSTYLE samples:\n- 1.2.3.4\n- 5.6.7.8", "5.6.7.8", []) == {"SLAYSTYLE"}


def test_spelling():
    assert b.spelling({"Warzone", "WARZONE"}, ["Warzone and Warzone", "WARZONE"]) == {"warzone": "Warzone"}
    assert b.spelling({"Abc", "ABC"}, ["Abc ABC"]) == {"abc": "ABC"}     # a tie goes to code-point order


def test_built_packs():
    want = {("unc3886", "5d232b72378754f7a6433f93e6380737"): "TINYSHELL",
            ("unc6201", H["grimbolt1"]): "GRIMBOLT", ("unc6201", H["grimbolt2"]): "GRIMBOLT",
            ("unc6201", H["slaystyle"]): "SLAYSTYLE", ("unc6201", H["brickstorm"]): "BRICKSTORM",
            ("unc6201", "2388ed7aee0b6b392778e8f9e98871c06499f476c9e7eae6ca0916f827fe65df"): "BRICKSTORM",
            ("unc6201", "320a0b5d4900697e125cebb5ff03dee7368f8f087db1c1570b0b62f5a986d759"): "BRICKSTORM",
            ("unc6201", "90b760ed1d0dcb3ef0f2b6d6195c9d852bcb65eca293578982a8c4b64f51b035"): "BRICKSTORM",
            ("unc6201", "45313a6745803a7f57ff35f5397fdf117eaec008a76417e6e2ac8a6280f7d830"): "BRICKSTORM"}
    packs = {}
    for (article, value), family in want.items():
        packs.setdefault(article, {r["value"]: r["related"] for r in
                                   json.loads((b.OUT / f"{article}.json").read_text(encoding="utf-8"))["indicators"]})
        assert packs[article].get(value) == family, f"{article} {value[:8]}: {packs[article].get(value)!r}, want {family}"


if __name__ == "__main__":
    tests = [f for n, f in globals().items() if n.startswith("test_")]   # in file order, the built packs last
    for t in tests:
        t()
        print(f"ok   {t.__name__}")
    print(f"{len(tests)} checks passed")
