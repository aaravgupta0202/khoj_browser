// Runs in an isolated world on every page: element hiding, password capture and fill.
(() => {
  if (window.__khoj || !/^https?:$/.test(location.protocol)) return;
  window.__khoj = {};
  const K = window.__khoj;

  K.style = (id, css) => {
    let s = document.getElementById(id);
    if (!s) { s = document.createElement('style'); s.id = id; (document.head || document.documentElement).append(s); }
    s.textContent = css;
  };

  // Text typed and not sent keeps this tab from being put to sleep.
  addEventListener('input', e => { const t = e.target; if (e.isTrusted && (t.isContentEditable || t.localName === 'textarea' || t.localName === 'input' && !/^(search|checkbox|radio|range|color)$/.test(t.type))) K.typed = true; }, true);
  addEventListener('submit', () => { K.typed = false; }, true);

  // element rules that need more than CSS -------------------------------------------------
  const OPS = /^:(has-text|-abp-contains|upward|nth-ancestor|xpath|matches-css(?:-before|-after)?|matches-attr|matches-path|matches-media|min-text-length|others|remove|remove-attr|remove-class|style)\(/;
  const compile = rule => {
    const steps = []; let css = '', i = 0, depth = 0, quote = '';
    while (i < rule.length) {
      const c = rule[i], m = !depth && !quote && c === ':' && OPS.exec(rule.slice(i));
      if (m) {
        let j = i + m[0].length, d = 1, q = '', re = rule[j] === '/' && !/^\/[^/]*$/.test(rule.slice(j));
        const start = j;
        if (re) { j++; while (j < rule.length && rule[j] !== '/') j += rule[j] === '\\' ? 2 : 1; }
        for (; j < rule.length; j++) { const k = rule[j]; if (k === '\\') { j++; continue; } if (q) { if (k === q) q = ''; } else if (k === '"' || k === "'") q = k; else if (k === '(') d++; else if (k === ')' && !--d) break; }
        if (css) { steps.push(['css', css]); css = ''; }
        steps.push([m[1] === '-abp-contains' ? 'has-text' : m[1], rule.slice(start, j).trim()]); i = j + 1; continue;
      }
      if (c === '\\') { css += c + (rule[i + 1] || ''); i += 2; continue; }
      if (quote) { if (c === quote) quote = ''; } else if (c === '"' || c === "'") quote = c; else if ('(['.includes(c)) depth++; else if (')]'.includes(c)) depth--;
      css += c; i++;
    }
    if (css) steps.push(['css', css]);
    return steps;
  };
  const matcher = s => { const m = /^\/(.+)\/([a-z]*)$/s.exec(s); if (m) { const r = new RegExp(m[1], m[2]); return t => r.test(t); } s = s.replace(/^(["'])(.*)\1$/s, '$2'); return t => t.includes(s); };
  const styled = (el, arg, pseudo) => { const n = arg.indexOf(':'), v = getComputedStyle(el, pseudo).getPropertyValue(arg.slice(0, n).trim()), want = arg.slice(n + 1).trim(); return /^\/.+\/[a-z]*$/s.test(want) ? matcher(want)(v) : v === want; };
  const STEP = {
    css: (nodes, s) => nodes.flatMap(n => {
      if (n === document) return [...document.querySelectorAll(s)];
      if (/^\s*[+~]/.test(s)) return [...(n.parentElement?.querySelectorAll(':scope > *') || [])].filter(x => x !== n && n.parentElement && [...n.parentElement.querySelectorAll(':scope > ' + n.localName + s)].includes(x) && n.compareDocumentPosition(x) & 4);
      return /^[\s>]/.test(s) ? [...n.querySelectorAll(':scope' + s)] : n.matches(s) ? [n] : []; }),
    'has-text': (nodes, s) => { const f = matcher(s); return nodes.filter(n => f(n.textContent)); },
    upward: (nodes, s) => nodes.map(n => { if (/^\d+$/.test(s)) { for (let i = +s; i && n; i--) n = n.parentElement; return n; } return n.parentElement?.closest(s); }).filter(n => n && n !== document.body && n !== document.documentElement),
    xpath: (nodes, s) => nodes.flatMap(n => { const r = document.evaluate(s, n, null, XPathResult.ORDERED_NODE_SNAPSHOT_TYPE, null); return Array.from({ length: r.snapshotLength }, (_, i) => r.snapshotItem(i)).filter(x => x.nodeType === 1); }),
    'matches-css': (nodes, s) => nodes.filter(n => styled(n, s)), 'matches-css-before': (nodes, s) => nodes.filter(n => styled(n, s, '::before')), 'matches-css-after': (nodes, s) => nodes.filter(n => styled(n, s, '::after')),
    'matches-attr': (nodes, s) => { const m = /^("[^"]*"|\/.+?\/|[^=]+)(?:=(.*))?$/s.exec(s), name = matcher(m[1]), exact = m[1].replace(/"/g, ''), val = m[2] === undefined ? () => true : matcher(m[2]); return nodes.filter(n => [...n.attributes].some(a => (m[1][0] === '/' ? name(a.name) : a.name === exact) && val(a.value))); },
    'matches-path': (nodes, s) => matcher(s)(location.pathname + location.search) ? nodes : [],
    'matches-media': (nodes, s) => matchMedia(s).matches ? nodes : [],
    'min-text-length': (nodes, s) => nodes.filter(n => n.textContent.length >= +s),
    others: nodes => { const keep = new Set(); for (const n of nodes) for (let x = n; x; x = x.parentElement) keep.add(x); return nodes.length ? [...document.body.querySelectorAll('*')].filter(x => !keep.has(x) && keep.has(x.parentElement) && !nodes.some(n => n.contains(x))) : []; },
  };
  STEP['nth-ancestor'] = STEP.upward;
  const ACT = { remove: n => n.remove(), style: (n, s) => { for (const d of s.split(';')) { const m = /^\s*([\w-]+)\s*:\s*(.+?)\s*(!important)?\s*$/.exec(d); if (m) n.style.setProperty(m[1], m[2], 'important'); } },
    'remove-attr': (n, s) => { const f = matcher(s); for (const a of [...n.attributes]) if (s[0] === '/' ? f(a.name) : a.name === s) n.removeAttribute(a.name); },
    'remove-class': (n, s) => { const f = matcher(s); for (const c of [...n.classList]) if (s[0] === '/' ? f(c) : c === s) n.classList.remove(c); } };
  let rules = [];
  K.setRules = list => {
    let css = ''; rules = [];
    for (const r of list) {
      let steps; try { steps = compile(r); } catch { continue; }
      if (steps.length === 1 && steps[0][0] === 'css' && CSS.supports(`selector(${r})`)) css += r + '{display:none!important}\n';
      else if (steps.length === 2 && steps[1][0] === 'style' && CSS.supports(`selector(${steps[0][1]})`)) css += steps[0][1] + '{' + steps[1][1].split(';').filter(d => d.trim()).map(d => d.replace(/\s*!important\s*$/, '') + ' !important').join(';') + '}\n';
      else rules.push(steps);
    }
    if (css) K.style('khoj-rules', css);
    K.runRules();
  };
  K.runRules = () => {
    for (const steps of rules) try {
      const last = steps[steps.length - 1], act = ACT[last[0]];
      let nodes = [document];
      for (const [op, arg] of act ? steps.slice(0, -1) : steps) { if (nodes[0] === document && op !== 'css' && op !== 'xpath' && op !== 'matches-path' && op !== 'matches-media') nodes = [...document.querySelectorAll('*')]; nodes = STEP[op](nodes, arg); if (!nodes.length) break; }
      for (const n of nodes) if (n !== document) act ? act(n, last[1]) : n.style.setProperty('display', 'none', 'important');
    } catch { /* one bad rule must not stop the rest */ }
  };

  new QWebChannel(qt.webChannelTransport, ch => {
    const bridge = K.bridge = ch.objects.khoj;
    bridge.elementRules(r => K.setRules(JSON.parse(r)));
    // a player that gave up because the engine has no decoder for the file
    addEventListener('error', e => { const m = e.target; if (m instanceof HTMLMediaElement ? m.error?.code === 4 : m instanceof HTMLSourceElement && m.parentElement instanceof HTMLMediaElement && m === m.parentElement.lastElementChild) bridge.mediaFailed(); }, true);

    // generic element hiding: ask which of the classes and ids on this page are ad containers
    const seen = new Set(); let hidden = '';
    const scan = () => {
      const classes = [], ids = [];
      for (const el of document.querySelectorAll('[class],[id]')) {
        if (el.id && !seen.has('#' + el.id)) { seen.add('#' + el.id); ids.push(el.id); }
        for (const c of el.classList) if (!seen.has('.' + c)) { seen.add('.' + c); classes.push(c); }
      }
      if (classes.length || ids.length)
        bridge.hideSelectors(JSON.stringify([classes, ids]), css => { if (css) K.style('khoj-hide', hidden += css); });
    };
    let timer = 0;
    let soon = 0;
    const later = () => { if (!timer) timer = setTimeout(() => { timer = 0; scan(); wire(); }, 700); if (rules.length && !soon) soon = setTimeout(() => { soon = 0; K.runRules(); }, 150); };

    // passwords
    const visible = el => el.offsetWidth > 0 && el.offsetHeight > 0;
    const userFor = pw => {
      const scope = pw.form || document;
      const fields = [...scope.querySelectorAll('input')].filter(i => /^(text|email|tel|)$/.test(i.getAttribute('type') || '') && visible(i));
      const before = fields.filter(i => i.compareDocumentPosition(pw) & Node.DOCUMENT_POSITION_FOLLOWING);
      return before.pop() || fields[0];
    };
    const put = (el, v) => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, v);
      el.dispatchEvent(new Event('input', { bubbles: true })); el.dispatchEvent(new Event('change', { bubbles: true }));
    };
    K.fill = (user, pass) => {
      for (const pw of document.querySelectorAll('input[type=password]')) {
        if (!visible(pw) || pw.autocomplete === 'new-password') continue;
        const u = userFor(pw); if (u && user && !u.value) put(u, user);
        put(pw, pass);
      }
    };
    let last = '', offered = false;
    const capture = () => {
      for (const pw of document.querySelectorAll('input[type=password]')) {
        if (!pw.value) continue;
        const user = userFor(pw)?.value || '', key = user + '\n' + pw.value;
        if (key !== last) { last = key; bridge.loginUsed(user, pw.value); }
        return;
      }
    };
    const wire = () => {
      if (!offered && [...document.querySelectorAll('input[type=password]')].some(visible)) { offered = true; bridge.loginFormSeen(); }
    };
    document.addEventListener('submit', capture, true);
    document.addEventListener('click', e => { if (e.target.closest?.('button,input[type=submit],[role=button]')) capture(); }, true);
    document.addEventListener('keydown', e => { if (e.key === 'Enter' && e.target.matches?.('input[type=password]')) capture(); }, true);

    scan(); wire();
    new MutationObserver(later).observe(document.documentElement, { childList: true, subtree: true });
  });

  // click-to-hide, used by "Hide an element"
  K.zap = () => {
    const box = document.createElement('div');
    box.style.cssText = 'position:fixed;z-index:2147483647;pointer-events:none;border:2px solid #e0524d;background:#e0524d33;border-radius:4px';
    document.documentElement.append(box);
    let el = null;
    const path = n => {
      if (n.id) return '#' + CSS.escape(n.id);
      const parts = [];
      for (; n && n !== document.body && parts.length < 5; n = n.parentElement) {
        if (n.id) { parts.unshift('#' + CSS.escape(n.id)); break; }
        const cls = [...n.classList].slice(0, 2).map(c => '.' + CSS.escape(c)).join('');
        const same = [...(n.parentElement?.children || [])].filter(s => s.tagName === n.tagName);
        parts.unshift(n.tagName.toLowerCase() + cls + (same.length > 1 && !cls ? `:nth-of-type(${same.indexOf(n) + 1})` : ''));
      }
      return parts.join(' > ');
    };
    const move = e => { el = e.target; const r = el.getBoundingClientRect(); Object.assign(box.style, { left: r.x + 'px', top: r.y + 'px', width: r.width + 'px', height: r.height + 'px' }); };
    const stop = () => { box.remove(); removeEventListener('mousemove', move, true); removeEventListener('click', pick, true); removeEventListener('keydown', key, true); };
    const pick = e => { e.preventDefault(); e.stopImmediatePropagation(); stop(); if (el && el !== document.body && el !== document.documentElement) K.bridge.zapped(path(el)); };
    const key = e => { if (e.key === 'Escape') stop(); };
    addEventListener('mousemove', move, true); addEventListener('click', pick, true); addEventListener('keydown', key, true);
  };
})();
