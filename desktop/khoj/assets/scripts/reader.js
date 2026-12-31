// Reader view: an overlay inside the page itself, so article HTML never reaches a privileged origin.
(opts => {
  const old = document.getElementById('khoj-reader');
  if (old) { old.remove(); document.documentElement.style.overflow = ''; return 'closed'; }
  const article = new Readability(document.cloneNode(true)).parse();
  if (!article || article.length < 400) return 'none';
  const host = document.createElement('div');
  host.id = 'khoj-reader';
  host.style.cssText = 'position:fixed;inset:0;z-index:2147483646;';
  const root = host.attachShadow({ mode: 'closed' });
  const themes = { Paper: ['#faf6ee', '#2a2621', '#75695a'], White: ['#ffffff', '#1c1c1e', '#6b6b70'], Night: ['#17171a', '#d6d6da', '#95959c'] };
  const saved = Object.assign({ theme: opts.dark ? 'Night' : 'Paper', size: 19, width: 680, font: 'Georgia, serif' }, opts.saved);
  const doc = new DOMParser().parseFromString(article.content, 'text/html');
  doc.querySelectorAll('script,style,iframe:not([src*="youtube"]):not([src*="vimeo"]),form,object,embed').forEach(n => n.remove());
  doc.querySelectorAll('*').forEach(n => [...n.attributes].forEach(a => { if (/^on/i.test(a.name) || /^\s*javascript:/i.test(a.value)) n.removeAttribute(a.name); }));
  const style = document.createElement('style');
  const wrap = document.createElement('div'); wrap.className = 'wrap'; wrap.tabIndex = 0;
  const bar = document.createElement('div'); bar.className = 'bar';
  const apply = () => {
    const [bg, fg, dim] = themes[saved.theme] || themes.Paper;
    style.textContent = `
      .wrap{position:absolute;inset:0;overflow:auto;background:${bg};color:${fg};font:${saved.size}px/1.65 ${saved.font};outline:none}
      .bar{position:sticky;top:0;display:flex;gap:6px;justify-content:center;padding:10px;background:${bg};font:13px system-ui;z-index:1;flex-wrap:wrap}
      .bar button{font:inherit;color:${fg};background:transparent;border:1px solid ${dim}66;border-radius:8px;padding:5px 11px;cursor:pointer}
      .bar button:hover,.bar button[aria-pressed=true]{background:${dim}33}
      article{max-width:${saved.width}px;margin:24px auto 120px;padding:0 24px}
      h1{font-size:1.9em;line-height:1.2;margin:.4em 0;text-wrap:balance} h2,h3{line-height:1.3;margin-top:1.6em}
      .meta{color:${dim};font-size:.8em;margin-bottom:2em} a{color:inherit;text-underline-offset:3px}
      img,video,figure{max-width:100%;height:auto;margin-inline:0;border-radius:6px} figcaption{color:${dim};font-size:.8em}
      pre{overflow:auto;padding:14px;background:${dim}22;border-radius:8px;font-size:.8em} blockquote{border-left:3px solid ${dim}88;margin-left:0;padding-left:18px}
      table{border-collapse:collapse;display:block;overflow:auto} td,th{border:1px solid ${dim}55;padding:6px 10px}`;
    bar.querySelectorAll('[data-theme]').forEach(b => b.setAttribute('aria-pressed', b.dataset.theme === saved.theme));
    window.__khoj?.bridge?.readerPrefs(JSON.stringify(saved));
  };
  const button = (label, fn, title) => { const b = document.createElement('button'); b.textContent = label; b.title = title || label; b.onclick = () => { fn(); apply(); }; bar.append(b); return b; };
  button('A−', () => saved.size = Math.max(14, saved.size - 1), 'Smaller text');
  button('A+', () => saved.size = Math.min(30, saved.size + 1), 'Larger text');
  button('Narrower', () => saved.width = Math.max(480, saved.width - 60));
  button('Wider', () => saved.width = Math.min(1100, saved.width + 60));
  button('Serif / Sans', () => saved.font = saved.font.startsWith('Georgia') ? 'system-ui, sans-serif' : 'Georgia, serif');
  Object.keys(themes).forEach(t => button(t, () => saved.theme = t).dataset.theme = t);
  const close = () => { host.remove(); document.documentElement.style.overflow = ''; };
  const x = document.createElement('button'); x.textContent = 'Close reader'; x.onclick = close; bar.append(x);
  const art = document.createElement('article');
  const h1 = document.createElement('h1'); h1.textContent = article.title;
  const meta = document.createElement('div'); meta.className = 'meta';
  const mins = Math.max(1, Math.round(article.textContent.trim().split(/\s+/).length / 230));
  meta.textContent = [article.byline, article.siteName, `${mins} min read`].filter(Boolean).join('  ·  ');
  art.append(h1, meta, ...doc.body.childNodes);
  wrap.append(bar, art); root.append(style, wrap);
  wrap.addEventListener('keydown', e => { if (e.key === 'Escape') close(); });
  document.documentElement.append(host); document.documentElement.style.overflow = 'hidden';
  apply(); wrap.focus();
  return 'open';
})
