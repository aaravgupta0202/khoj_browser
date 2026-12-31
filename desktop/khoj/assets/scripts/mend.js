// A stylesheet lost to a dropped connection leaves the whole page unstyled, and the engine never asks for it again.
// So ask again, twice, with a copy placed right after the original. Must run before the page's first line to hear the error.
(() => {
  const tries = new Map(), lost = window.__khojLost = [];
  addEventListener('error', e => {
    const el = e.target, src = el?.href || el?.src;
    if (/^(link|script)$/.test(el?.localName) && /^https?:/.test(src)) lost.push([el.localName, src, Math.round(performance.getEntriesByName(src).at(-1)?.duration || 0)]);
    const link = e.target, url = link?.href, n = tries.get(url) || 0;
    if (link?.localName !== 'link' || !/^https?:/.test(url) || !link.relList.contains('stylesheet') || n > 1) return;
    tries.set(url, n + 1);
    setTimeout(() => {
      if (!link.isConnected) return;
      const copy = link.cloneNode();
      link.after(copy);
      if (n) link.remove();       // the earlier copy; the page's own element stays, in case the page looks for it
    }, n ? 2000 : 400);
  }, true);
})();
