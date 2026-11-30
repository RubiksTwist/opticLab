"""Check that a redesigned article page keeps every word and number of the original.

    py -3.13 tools/check_article_text.py <original.html> <new.html> [--show 40]

Both pages are rendered in headless Edge or Chrome (--dump-dom, so text written by the page's own script
counts), then reduced to the visible text of <body> without <script>, <style>, <svg> or <noscript>.
It reports:
  - numbers: every numeric token of the original (1,078  0.700  2024  T1059.001  CVE-2023-34048 ...) that
    the new page has fewer of. Any loss here fails.
  - words: the words the new page has fewer of, as a multiset. Small losses are expected (old labels, nav
    text); the check fails when more than --max-words distinct words go missing.
Exit 0 on pass, 1 on fail. Nav, footer and repeated chrome text can be listed in --ignore.
"""
from __future__ import annotations

import argparse
import html
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

BROWSERS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
]
NUM = re.compile(r"(?:CVE-\d{4}-\d{4,}|T\d{4}(?:\.\d{3})?|[$]?\d[\d,]*(?:\.\d+)?%?)", re.I)


def browser() -> str:
    for b in BROWSERS:
        if Path(b).exists():
            return b
    found = shutil.which("msedge") or shutil.which("chrome")
    if not found:
        sys.exit("no Edge or Chrome found")
    return found


def rendered_text(path: Path) -> str:
    dom = subprocess.run(
        [browser(), "--headless=new", "--disable-gpu", "--virtual-time-budget=5000", "--dump-dom", path.resolve().as_uri()],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
    ).stdout
    body = re.search(r"<body[^>]*>(.*)</body>", dom, flags=re.S | re.I)
    s = body.group(1) if body else dom
    s = re.sub(r"<(script|style|svg|noscript|template)\b[^>]*>.*?</\1>", " ", s, flags=re.S | re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    return html.unescape(s).replace("\u00a0", " ")


def tokens(text: str) -> tuple[Counter, Counter]:
    t = text.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    nums = Counter(m.group(0).upper().rstrip(".,") for m in NUM.finditer(t))
    words = Counter(w.lower() for w in re.findall(r"[A-Za-z][A-Za-z'\-]+", t))
    return nums, words


QUOTED = re.compile(r"[\"“]([^\"“”]{12,}?)[\"”]")
SLOP_WORDS = re.compile(
    r"\b(additionally|crucial|delve|enhance[sd]?|foster(?:s|ed)?|landscape|pivotal|showcase[sd]?|testament|underscore[sd]?|vibrant"
    r"|serves as|stands as|boasts|leverag(?:e|es|ed|ing)|utiliz(?:e|es|ed|ing)|in order to|it is important to note"
    r"|substrate|wedge|vector|nexus|primitive|scaffolding|paradigm|flywheel|north star|not just|not only)\b", re.I)


def rendered_dom(path: Path) -> str:
    return subprocess.run(
        [browser(), "--headless=new", "--disable-gpu", "--virtual-time-budget=5000", "--dump-dom", path.resolve().as_uri()],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
    ).stdout


def norm(s: str) -> str:
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", s).strip()


def strip_tags(s: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", " ", s)).replace(" ", " ")


def rewrite_check(a) -> int:
    """For a copy rewrite: numbers, links and quoted source text must survive; wording may change."""
    od, nd = rendered_dom(a.original), rendered_dom(a.new)
    def body(dom):
        m = re.search(r"<body[^>]*>(.*)</body>", dom, flags=re.S | re.I)
        return re.sub(r"<(script|style|svg|noscript|template)\b[^>]*>.*?</\1>", " ", m.group(1) if m else dom, flags=re.S | re.I)
    ob, nb = body(od), body(nd)
    ot, nt = norm(strip_tags(ob)), norm(strip_tags(nb))
    fails = 0
    on, _ = tokens(ot); nn, _ = tokens(nt)
    lost_nums = {k: v - nn.get(k, 0) for k, v in on.items() if nn.get(k, 0) < v}
    print(f"{a.new.name}: rewrite check")
    if lost_nums:
        fails += 1; print(f"FAIL numbers missing ({len(lost_nums)}): " + ", ".join(f"{k} x{v}" for k, v in sorted(lost_nums.items())[: a.show]))
    else:
        print("ok   every number kept")
    hrefs = lambda b: set(h for h in re.findall(r'href="([^"#][^"]*)"', b) if not h.startswith(("/", "#")) or h.count("/") > 1)
    lost_links = sorted(hrefs(ob) - hrefs(nb))
    if lost_links:
        fails += 1; print(f"FAIL links missing ({len(lost_links)}): " + ", ".join(lost_links[: a.show]))
    else:
        print(f"ok   every link kept ({len(hrefs(ob))})")
    quotes = {norm(strip_tags(q)) for q in re.findall(r"<blockquote\b[^>]*>(.*?)</blockquote>", ob, flags=re.S | re.I)}
    quotes |= {norm(strip_tags(q)) for q in re.findall(r'<span class="[^"]*\bquote\b[^"]*"[^>]*>(.*?)</span>', ob, flags=re.S | re.I)}
    quotes |= {norm(m.group(1)) for m in QUOTED.finditer(ot) if len(m.group(1).split()) >= 4}
    lost_quotes = sorted(q for q in quotes if norm(q.strip('"')) not in nt)
    if lost_quotes:
        fails += 1; print(f"FAIL quoted source text changed ({len(lost_quotes)}): " + " | ".join(q[:90] for q in lost_quotes[: a.show]))
    else:
        print(f"ok   every quote kept verbatim ({len(quotes)})")
    prose = re.sub(r"<(pre|code|blockquote)\b[^>]*>.*?</\1>", " ", nb, flags=re.S | re.I)
    prose = QUOTED.sub(" ", norm(strip_tags(prose)))
    dashes = len(re.findall(r"\s[—–-]\s|—", prose)) + len(re.findall(r"\d–\d", prose))
    slop = [m.group(0).lower() for m in SLOP_WORDS.finditer(prose)]
    print(f"info dashes used as punctuation: {dashes}; slop words: {len(slop)} {sorted(set(slop))}")
    return 1 if fails else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("original", type=Path)
    ap.add_argument("new", type=Path)
    ap.add_argument("--show", type=int, default=40)
    ap.add_argument("--max-words", type=int, default=25, help="distinct missing words allowed (nav labels and similar)")
    ap.add_argument("--ignore", default="", help="comma-separated words to ignore, e.g. old nav labels")
    ap.add_argument("--rewrite", action="store_true", help="copy rewrite: check numbers, links and quoted source text, not wording")
    a = ap.parse_args()
    if a.rewrite:
        return rewrite_check(a)
    on, ow = tokens(rendered_text(a.original))
    nn, nw = tokens(rendered_text(a.new))
    ignore = {w.strip().lower() for w in a.ignore.split(",") if w.strip()}
    lost_nums = {k: v - nn.get(k, 0) for k, v in on.items() if nn.get(k, 0) < v}
    lost_words = {k: v - nw.get(k, 0) for k, v in ow.items() if nw.get(k, 0) < v and k not in ignore}
    print(f"{a.new.name}: original {sum(ow.values())} words / {sum(on.values())} numbers, new {sum(nw.values())} words / {sum(nn.values())} numbers")
    if lost_nums:
        print(f"FAIL numbers missing ({len(lost_nums)}): " + ", ".join(f"{k} x{v}" for k, v in sorted(lost_nums.items())[: a.show]))
    else:
        print("ok   every number kept")
    word_list = ", ".join(f"{k} x{v}" for k, v in sorted(lost_words.items(), key=lambda kv: -kv[1])[: a.show])
    if len(lost_words) > a.max_words:
        print(f"FAIL words missing ({len(lost_words)} distinct): {word_list}")
    elif lost_words:
        print(f"ok   {len(lost_words)} distinct words fewer (allowed {a.max_words}): {word_list}")
    else:
        print("ok   every word kept")
    return 1 if lost_nums or len(lost_words) > a.max_words else 0


if __name__ == "__main__":
    raise SystemExit(main())
