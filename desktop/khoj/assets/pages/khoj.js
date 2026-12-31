// Shared helpers. Text always goes through textContent, so data from the web can't inject markup.
export async function api(method, args = {}) {
  const r = await fetch('/api/' + method, { headers: { 'X-Khoj-Args': encodeURIComponent(JSON.stringify(args)) } });
  const body = await r.json();
  if (body.error) throw new Error(body.error);
  return body.ok;
}
export function h(tag, props, ...kids) {
  const [name, ...cls] = tag.split('.');
  const el = document.createElement(name || 'div');
  if (cls.length) el.className = cls.join(' ');
  if (props && (typeof props !== 'object' || props instanceof Node || Array.isArray(props))) { kids.unshift(props); props = null; }
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (k === 'class') el.className += ' ' + v;
    else if (k === 'style') el.style.cssText = v;
    else if (['value', 'checked', 'disabled', 'selected', 'draggable'].includes(k)) el[k] = v;
    else if (k === 'href' && !/^(https?|khoj|chrome-extension|#)/.test(v)) continue;
    else el.setAttribute(k, v === true ? '' : v);
  }
  el.append(...kids.flat(3).filter(c => c != null && c !== false));
  return el;
}
export const icon = (n, cls = '') => h('i.ic', { class: cls, style: `--i:url(/_/icons/${n}.svg)`, 'aria-hidden': 'true' });
export const btn = (label, onclick, o = {}) => h('button.btn', { type: 'button', onclick, class: o.cls, disabled: o.disabled, title: o.title }, o.icon && icon(o.icon), label);
export const ibtn = (name, label, onclick, cls = '') => h('button.btn.icon', { type: 'button', onclick, title: label, 'aria-label': label, class: cls }, icon(name));
export const fav = host => h('img.fav', { src: '/_/favicon?' + encodeURIComponent(host || ''), alt: '', loading: 'lazy' });
export const app = document.getElementById('app');
let shown = 0;
export const show = (...kids) => {   // entrance animations are for arriving on a page, not for every redraw after that
  if (shown++) app.classList.add('still');
  app.replaceChildren(...kids.flat().filter(Boolean));
};
export const lively = () => { app.classList.remove('still'); shown = 0; };
export const empty = (title, text) => h('div.empty', h('b', title), text);
export function toast(text) {
  document.getElementById('toast')?.remove();
  const t = h('div', { id: 'toast', role: 'status' }, text); document.body.append(t); setTimeout(() => t.remove(), 3500);
}
export const attempt = fn => async (...a) => { try { return await fn(...a); } catch (e) { toast(e.message); } };
export function sw(checked, onchange, label) { return h('input.sw', { type: 'checkbox', role: 'switch', checked, 'aria-label': label, onchange: e => onchange(e.target.checked) }); }
export function searchBox(placeholder, oninput) {
  let t; return h('label.search', icon('search'), h('input.field', { type: 'search', placeholder, 'aria-label': placeholder, oninput: e => { clearTimeout(t); t = setTimeout(() => oninput(e.target.value), 140); } }));
}
export function form(title, fields, submit = 'Save') {
  return new Promise(done => {
    const inputs = fields.map(f => h('input.field', { value: f.value || '', type: f.type || 'text', placeholder: f.placeholder, required: f.required }));
    const d = h('dialog', h('form', { method: 'dialog', onsubmit: () => { d.returnValue = 'ok'; } }, h('h2', title),
      fields.map((f, i) => h('label', h('span.small.muted', f.label), inputs[i])),
      h('div.row', h('button.btn', { type: 'button', onclick: () => d.close('') }, 'Cancel'), h('button.btn.main', submit))));
    d.addEventListener('close', () => { d.remove(); done(d.returnValue === 'ok' ? Object.fromEntries(fields.map((f, i) => [f.name, inputs[i].value.trim()])) : null); });
    document.body.append(d); d.showModal();
  });
}
export function confirmBox(title, text, yes) {
  return new Promise(done => {
    const d = h('dialog', h('h2', title), h('p.muted', { style: 'margin-top:8px' }, text),
      h('div.row', btn('Cancel', () => d.close('')), btn(yes, () => d.close('ok'), { cls: 'danger' })));
    d.addEventListener('close', () => { d.remove(); done(d.returnValue === 'ok'); });
    document.body.append(d); d.showModal();
  });
}
export const size = n => { if (n == null || n < 0) return '?'; const u = ['B', 'KB', 'MB', 'GB', 'TB']; let i = 0; while (n >= 1000 && i < 4) { n /= 1024; i++; } return (i && n < 100 ? n.toFixed(1) : Math.round(n)) + ' ' + u[i]; };
export const time = ts => new Date(ts * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
export function day(ts) {
  const d = new Date(ts * 1000), today = new Date(); today.setHours(0, 0, 0, 0);
  if (d >= today) return 'Today'; if (d >= new Date(today - 864e5)) return 'Yesterday';
  return d.toLocaleDateString([], { weekday: 'long', day: 'numeric', month: 'long', year: d.getFullYear() === today.getFullYear() ? undefined : 'numeric' });
}
export const ago = ts => { const m = (Date.now() / 1000 - ts) / 60; return m < 1 ? 'just now' : m < 60 ? `${Math.floor(m)} min ago` : m < 1440 ? `${Math.floor(m / 60)} h ago` : `${Math.floor(m / 1440)} d ago`; };
export const n = x => (x || 0).toLocaleString();
const listeners = {};
export const on = (topic, fn) => (listeners[topic] ||= []).push(fn);
window.khojChanged = (topic, detail) => {
  if (topic === 'theme') { const l = document.getElementById('theme'); l.href = '/_/theme.css?' + Date.now(); }
  (listeners[topic] || []).forEach(f => f(detail));
};
export const word = height => h('span.word', { role: 'img', 'aria-label': 'Khoj', style: `height:${height}px` });
export function aboutKhoj(version) {
  const out = (label, href, name) => h('a.btn', { href, title: href }, name && icon(name), label);
  return h('div.aboutbox', h('div.row', h('img', { src: '/_/brand/khoj.png', alt: '' }), h('div', word(34), h('div.muted.small', version ? `Version ${version}, for Windows` : ''))),
    h('p', '“Khoj” is Hindi for search, or discovery. It is a free browser built to be easy to use and shaped by whoever uses it: the look, the tabs, the start page and the tools are all yours to change. Your data stays on your own computer.'),
    h('p', 'Khoj is open source under the MIT licence. Anyone can read the code, change it and help to improve it.'),
    h('div.row.wrap', out('Source code', 'https://github.com/aaravgupta0202/khoj_browser', 'code'), out('Report a problem', 'https://github.com/aaravgupta0202/khoj_browser/issues', 'triangle-alert')),
    h('div.maker', h('div', h('div.muted.small', 'Made by'), h('b', 'Aarav Gupta')), h('span.grow'), out('Portfolio', 'https://aarav-cc.netlify.app/', 'globe'), out('LinkedIn', 'https://www.linkedin.com/in/aarav-gupta-230269375/', 'briefcase')));
}
export const title = t => { document.title = t; };
