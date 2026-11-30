/* Dropdowns with a preview (.drop in article.css). Without this script every body shows in full.
   With it, a body taller than its preview collapses to the preview, which ends after the 5th table row or the
   6th line of the first code block, and its button toggles it. A link to an id inside a dropdown opens it, and
   so does keyboard focus inside a collapsed preview. A code block inside a dropdown gets a Copy button. */
(() => {
  if (navigator.clipboard) {
    for (const label of document.querySelectorAll('.drop .code > .code__label')) {
      const copy = document.createElement('button');
      copy.type = 'button';
      copy.className = 'code__copy';
      copy.textContent = 'Copy';
      copy.addEventListener('click', async () => {
        try {
          await navigator.clipboard.writeText(label.parentElement.querySelector('pre').textContent);
          copy.textContent = 'Copied';
        } catch {
          copy.textContent = 'Copy failed';
        }
        setTimeout(() => { copy.textContent = 'Copy'; }, 1600);
      });
      label.append(copy);
    }
  }

  const drops = [...document.querySelectorAll('.drop')].map(drop => {
    const button = drop.querySelector('.drop__toggle');
    const body = document.getElementById(button.getAttribute('aria-controls'));
    const set = open => {
      drop.classList.toggle('is-collapsed', !open);
      button.setAttribute('aria-expanded', String(open));
      button.textContent = open ? 'Show less' : button.dataset.more;
    };
    const fit = () => {
      const top = body.getBoundingClientRect().top;
      const row = body.querySelectorAll('tbody tr')[4];
      const pre = body.querySelector('pre');
      let h = null;
      if (row) h = row.getBoundingClientRect().bottom - top;
      else if (pre) {
        const s = getComputedStyle(pre);
        h = pre.getBoundingClientRect().top - top + parseFloat(s.paddingTop) + 6 * parseFloat(s.lineHeight);
      }
      if (h) body.style.setProperty('--peek', Math.ceil(h) + 'px');
    };
    fit();
    drop.classList.add('is-collapsed');
    if (body.scrollHeight <= body.clientHeight + 48) {   // short enough to show whole
      drop.classList.remove('is-collapsed');
      return null;
    }
    button.hidden = false;
    set(false);
    button.addEventListener('click', () => {
      const open = button.getAttribute('aria-expanded') !== 'true';
      set(open);
      if (!open && drop.getBoundingClientRect().top < 0) drop.scrollIntoView({ block: 'start' });
    });
    body.addEventListener('focusin', e => {
      if (drop.classList.contains('is-collapsed') && e.target.matches(':focus-visible')) set(true);
    });
    requestAnimationFrame(() => drop.classList.add('is-animated'));
    return { drop, set, fit };
  }).filter(Boolean);

  const refit = () => drops.forEach(d => d.fit());
  addEventListener('resize', refit);
  document.fonts?.ready.then(refit);

  const openTarget = () => {
    const target = location.hash && document.getElementById(decodeURIComponent(location.hash.slice(1)));
    for (const d of drops) if (target && d.drop.contains(target)) d.set(true);
  };
  openTarget();
  addEventListener('hashchange', openTarget);
})();
