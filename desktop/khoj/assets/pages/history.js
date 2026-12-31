import { api, h, icon, btn, ibtn, fav, show, searchBox, empty, time, day, n, title, confirmBox, attempt, on } from './khoj.js';
title('History');
let q = '', host = '', view = 'list'; const body = h('div');
const tabs = h('div.row');
async function list(before = null) {
  const items = await api('history', { q, before, host });
  if (!before) body.replaceChildren(host ? h('div.row', { style: 'margin-bottom:14px' }, `Only ${host}`, btn('Show all', () => { host = ''; list(); }), btn('Delete all from this site', async () => { if (await confirmBox(`Forget ${host}?`, 'Every visit to this site is removed from history.', 'Delete')) { await api('history_delete_host', { host }); host = ''; list(); } }, { cls: 'danger' })) : '');
  if (!items.length && !before) return body.append(empty(q ? 'No matches' : 'No history yet', q ? `Nothing in your history mentions “${q}”.` : 'Pages you visit will be listed here.'));
  let last = body.lastDay; if (!before) last = '';
  for (const v of items) {
    const d = day(v.ts); if (d !== last) { last = d; body.append(h('h2', { style: 'margin:22px 0 8px' }, d), body.box = h('div.list')); }
    const row = h('div.item', h('span.muted.small.num', { style: 'width:52px' }, time(v.ts)), fav(v.host), h('a.t.clip', { href: v.url, title: v.url }, v.title || v.url), h('span.muted.small.clip.grow', v.host), h('div.acts', ibtn('search', 'More from this site', () => { host = v.host; list(); }), ibtn('x', 'Remove', async () => { await api('history_delete', { ids: [v.id] }); row.remove(); })));
    body.box.append(row);
  }
  body.lastDay = last;
  if (items.length === 150) { const more = btn('Show older', () => { more.remove(); list(items.at(-1).ts); }); more.style.marginTop = '16px'; body.append(more); }
}
async function insights() {
  const s = await api('history_stats'); if (!s.total) return body.replaceChildren(empty('Nothing to chart yet', 'Browse for a while and your patterns will show up here.'));
  const start = new Date(); start.setDate(start.getDate() - 90); start.setDate(start.getDate() - (start.getDay() + 6) % 7);
  const cells = [], max = Math.max(1, ...Object.values(s.days)), key = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  for (const d = start; d <= new Date(); d.setDate(d.getDate() + 1)) { const c = s.days[key(d)] || 0; cells.push(h('i', { title: `${d.toLocaleDateString([], { day: 'numeric', month: 'short' })}: ${c} page${c === 1 ? '' : 's'}`, style: c ? `background:color-mix(in srgb,var(--accent) ${25 + 75 * c / max}%,var(--page))` : '' })); }
  const top = Math.max(1, ...s.hours), most = s.top[0]?.visits || 1;
  body.replaceChildren(h('section', h('h2', 'Pages per day, last 13 weeks'), h('div.heat', { role: 'img', 'aria-label': 'Activity by day' }, cells)),
    h('section', h('h2', 'Time of day'), h('div.chart', s.hours.map((c, i) => h('div', { title: `${i}:00 to ${i + 1}:00, ${c} pages` }, h('i', { style: `height:${100 * c / top}%` })))), h('div.row.muted.small', { style: 'justify-content:space-between;margin-top:6px' }, ['00:00', '06:00', '12:00', '18:00', '24:00'].map(t => h('span', t)))),
    h('section', h('h2', 'Most visited'), s.top.map(t => h('div.item', fav(t.host), h('a.t', { href: t.url, style: 'width:200px' }, h('div.clip', t.host)), h('div.bar.grow', h('i', { style: `width:${100 * t.visits / most}%` })), h('span.num.muted.small', { style: 'width:70px;text-align:right' }, `${n(t.visits)} visits`)))));
}
const draw = () => { tabs.replaceChildren(...[['list', 'List'], ['insights', 'Insights']].map(([v, l]) => h('button.btn', { type: 'button', 'aria-pressed': String(view === v), onclick: () => { view = v; draw(); } }, l))); view === 'list' ? list() : insights(); };
show(h('div.page', h('header', h('h1', 'History'), searchBox('Search history', v => { q = v; view = 'list'; draw(); }), tabs, btn('Clear data', () => api('run', { command: 'clear_data' }), { icon: 'trash-2' })), body)); draw();
on('history', draw);
