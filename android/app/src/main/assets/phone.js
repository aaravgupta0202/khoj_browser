// Runs in every frame before the page's own code: hides what the filter lists name, and tells sites not to sell data.
(() => {
  const bridge = window.khojBridge;
  try { delete window.khojBridge; } catch {}
  try { Object.defineProperty(Navigator.prototype, 'globalPrivacyControl', { get: () => true, configurable: true }); } catch {}
  if (!bridge || !/^https?:$/.test(location.protocol)) return;
  const sheet = new CSSStyleSheet(), seen = new Set(), rule = s => sheet.insertRule(s + '{display:none!important}', sheet.cssRules.length);
  const attach = () => { if (!document.adoptedStyleSheets.includes(sheet)) document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet]; };
  const hide = list => {
    for (let i = 0; i < list.length; i += 50) {      // one bad selector would spoil a whole rule, so a failed bundle is retried one by one
      const part = list.slice(i, i + 50);
      try { rule(part.join(',')); } catch { for (const s of part) try { rule(s); } catch {} }
    }
    if (sheet.cssRules.length) attach();
  };
  let off = false, fresh = [], timer = 0;
  bridge.onmessage = e => { try { const m = JSON.parse(e.data); if (m.off) { off = true; watch.disconnect(); } else if (m.hide) hide(m.hide); } catch {} };
  const note = el => {
    if (el.id && !seen.has('#' + el.id)) { seen.add('#' + el.id); fresh.push('#' + el.id); }
    if (el.classList) for (const c of el.classList) if (!seen.has('.' + c)) { seen.add('.' + c); fresh.push('.' + c); }
  };
  const flush = () => {
    timer = 0;
    if (off) return;
    if (sheet.cssRules.length) attach();
    while (fresh.length) bridge.postMessage(JSON.stringify({ t: 'names', v: fresh.splice(0, 2000) }));
  };
  const watch = new MutationObserver(list => {
    for (const m of list) {
      if (m.type === 'attributes') note(m.target);
      else for (const n of m.addedNodes) if (n.nodeType === 1) { note(n); if (n.firstElementChild) for (const c of n.querySelectorAll('[id],[class]')) note(c); }
    }
    if (fresh.length && !timer) timer = setTimeout(flush, 60);
  });
  watch.observe(document, { subtree: true, childList: true, attributes: true, attributeFilter: ['class', 'id'] });
  addEventListener('khoj-file', e => bridge.postMessage(String(e.detail)));      // files a page builds itself; the app only takes the one the person agreed to
  bridge.postMessage('{"t":"start"}');
})();
