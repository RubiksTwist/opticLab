/* The charts' hover layer on the sub-pages: one tooltip, the same on keyboard focus.
   data-tip="Title" and data-rows="value;label;series|value;label;series"; text is set with textContent. */
const tip = document.createElement('div');
tip.className = 'tip'; tip.hidden = true; tip.setAttribute('aria-hidden', 'true');
document.body.append(tip);

function row(value, label, series) {
  const p = document.createElement('p');
  p.className = 's-' + series;
  const b = document.createElement('b'); b.textContent = value;
  p.append(b, ' ' + label);
  return p;
}

function show(el) {
  tip.replaceChildren();
  const t = document.createElement('p'); t.className = 'tip__t'; t.textContent = el.dataset.tip; tip.append(t);
  for (const r of (el.dataset.rows || '').split('|').filter(Boolean)) { const [v, l, s] = r.split(';'); tip.append(row(v, l, s)); }
  tip.hidden = false;
  const r = el.getBoundingClientRect(), w = tip.getBoundingClientRect();
  const x = Math.max(scrollX + 8, Math.min(r.left + r.width / 2 - w.width / 2 + scrollX, scrollX + innerWidth - w.width - 8));
  tip.style.left = x + 'px';
  tip.style.top = (r.top + scrollY - w.height - 8) + 'px';
}
const hide = () => { tip.hidden = true; };
for (const el of document.querySelectorAll('[data-tip]')) {
  el.addEventListener('pointerenter', () => show(el)); el.addEventListener('pointerleave', hide);
  el.addEventListener('focus', () => show(el)); el.addEventListener('blur', hide);
}
