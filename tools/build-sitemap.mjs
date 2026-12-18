// Writes sitemap.xml from each page's <link rel="canonical">, so the sitemap lists exactly the URLs the pages claim.
// Run from the site root after adding, removing or renaming a page: node tools/build-sitemap.mjs
import { existsSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';

const pages = readdirSync('.', { withFileTypes: true }).flatMap((e) =>
  e.isFile() && e.name.endsWith('.html') ? [e.name]
  : e.isDirectory() && existsSync(`${e.name}/index.html`) ? [`${e.name}/index.html`]
  : []);

const urls = new Set();
for (const page of pages) {
  const url = readFileSync(page, 'utf8').match(/<link rel="canonical" href="([^"]+)"/)?.[1];
  if (url) urls.add(url);
}

const body = [...urls].sort().map((u) => `  <url><loc>${u}</loc></url>`).join('\n');
writeFileSync('sitemap.xml', `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${body}\n</urlset>\n`);
console.log(`sitemap.xml: ${urls.size} URLs from ${pages.length} pages`);
