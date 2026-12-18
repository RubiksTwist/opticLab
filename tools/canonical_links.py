"""Point internal links, og:url and canonical tags at the extensionless URLs Cloudflare serves.

Cloudflare Pages answers /method.html with a 308 to /method, so a .html link costs every visitor and crawler a hop.
Rerun after adding a page or pasting in old markup: python tools/canonical_links.py
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGES = "benchmark|method|iran|pakistan|shinyhunters|unc3886|unc6201"
LINK = re.compile(r'(href|content)="(?:https://opticlab\.net)?/?(' + PAGES + r')\.html(#[^"]*)?"')


def fix(text: str) -> str:
    def repl(m):
        host = "https://opticlab.net" if m.group(1) == "content" or "https://opticlab.net" in m.group(0) else ""
        return f'{m.group(1)}="{host}/{m.group(2)}{m.group(3) or ""}"'
    return LINK.sub(repl, text)


files = [*ROOT.glob("*.html"), *ROOT.glob("unc*/index.html"), ROOT / "tools" / "build_benchmark.py"]
for path in files:
    text = path.read_text(encoding="utf-8")
    new = fix(text)
    if new != text:
        path.write_text(new, encoding="utf-8")
        print(f"{path.relative_to(ROOT)}: {len(LINK.findall(text))} links")
