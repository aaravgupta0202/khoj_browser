import { api, h, icon, btn, ibtn, fav, show, searchBox, empty, title, form, toast, attempt, on, ago, n } from './khoj.js';
title('Tabs');
let D, q = '', picked = new Set();
const main = h('div'), bar = h('div.pickbar');
const hit = (...s) => q.toLowerCase().split(/\s+/).every(w => s.join(' ').toLowerCase().includes(w));
const act = (ids, what, name) => attempt(async () => { await api('tabs_act', { ids, what, name }); if (what !== 'go') { picked.clear(); load(); } })();
const ask = attempt(async (head, label, value, what) => { const f = await form(head, [{ name: 'name', label, value, required: true }], 'OK'); if (f) await act([...picked], what, f.name); });

function drawBar() {
  bar.classList.toggle('on', picked.size > 0);
  bar.replaceChildren(h('b', `${picked.size} selected`), btn('Group', () => ask('Group tabs', 'Group name', '', 'group'), { icon: 'group' }), btn('Bookmark', () => ask('Bookmark tabs', 'Folder', '', 'bookmark'), { icon: 'bookmark' }),
    btn('Sleep', () => act([...picked], 'sleep'), { icon: 'moon' }), btn('Close', () => act([...picked], 'close'), { icon: 'x' }), ibtn('x', 'Clear selection', () => { picked.clear(); draw(); }));
}
const row = t => h('div.item', h('input.pick', { type: 'checkbox', checked: picked.has(t.id), 'aria-label': `Select ${t.title}`, onchange: e => { e.target.checked ? picked.add(t.id) : picked.delete(t.id); drawBar(); } }), fav(t.host),
  h('button.plainrow.grow', { type: 'button', onclick: () => act([t.id], 'go') }, h('div.clip', t.title), h('div.muted.small.clip', t.host || t.url)),
  h('span.muted.small', [t.current && 'open now', t.pinned && 'pinned', t.asleep && 'asleep', t.sound && 'playing'].filter(Boolean).join(', ') || ago(t.used)), h('div.acts', ibtn('x', 'Close tab', () => act([t.id], 'close'))));
function windowPart(w) {
  const tabs = w.tabs.filter(t => hit(t.title, t.url)); if (!tabs.length) return null;
  const groups = Object.values(w.groups).map(g => [g, tabs.filter(t => t.group === g.id)]).filter(x => x[1].length), loose = tabs.filter(t => !w.groups[t.group]);
  return h('section', h('h2', D.windows.length > 1 ? w.name : 'Open now', h('span.muted.small', `  ${n(tabs.length)} tab${tabs.length === 1 ? '' : 's'}`)),
    groups.map(([g, ts]) => h('div.tgroup', { style: `--g:${g.color}` }, h('div.ghead', g.name, h('span.muted.small', ts.length)), h('div.list', ts.map(row)))), loose.length ? h('div.list', loose.map(row)) : null);
}
const chips = tabs => h('div.favs', tabs.slice(0, 9).map(t => { let host = ''; try { host = new URL(t.url).hostname; } catch { /* odd address */ } return fav(host); }), tabs.length > 9 && h('span.muted.small', `+${tabs.length - 9}`));
function draw() {
  drawBar();
  const groups = D.groups.filter(g => hit(g.name, ...g.tabs.map(t => t.title + t.url))), sessions = D.sessions.filter(s => hit(s.name)), closed = D.closed.filter(t => hit(t.title, t.url)), windows = D.windows.map(windowPart).filter(Boolean);
  main.replaceChildren(...[
    ...windows,
    (D.groups.length || !q) && h('section', h('h2', 'Saved groups'), groups.length ? h('div.cards', groups.map(g => h('div.card', { style: `--g:${g.color}` }, h('div.ghead', h('span.clip.grow', g.name), h('div.acts', ibtn('pencil', 'Rename', attempt(async () => { const f = await form('Rename group', [{ name: 'name', label: 'Name', value: g.name, required: true }]); if (f) { await api('group_edit', { id: g.id, name: f.name }); load(); } })), ibtn('trash-2', 'Delete', attempt(async () => { await api('group_edit', { id: g.id, delete: true }); load(); })))), chips(g.tabs), h('div.row', h('span.muted.small.grow', `${g.tabs.length} tab${g.tabs.length === 1 ? '' : 's'}, ${ago(g.saved)}`), btn('Open', attempt(() => api('group_open', { id: g.id }))))))) : h('p.muted', q ? 'No saved group matches.' : 'Right-click a tab group and choose “Save and close” to keep it here.')),
    (D.sessions.length || !q) && h('section', h('div.row', h('h2.grow', 'Sessions'), btn('Save open tabs', attempt(async () => { const f = await form('Save session', [{ name: 'name', label: 'Name', value: new Date().toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' }), required: true }]); if (f) { await api('session_save', { name: f.name }); toast('Session saved'); load(); } }), { icon: 'save' })),
      sessions.length ? h('div.list', sessions.map(s => h('div.item', icon('layers', 'muted'), h('div.grow', h('div.clip', s.name), h('div.muted.small', `${s.tabs} tabs in ${s.windows} window${s.windows === 1 ? '' : 's'}, ${ago(s.saved)}`)), btn('Open', attempt(() => api('session_open', { id: s.id }))), h('div.acts', ibtn('trash-2', 'Delete', attempt(async () => { await api('session_delete', { id: s.id }); load(); })))))) : h('p.muted', { style: 'margin-top:8px' }, q ? 'No session matches.' : 'A session keeps every open window, so you can put a project away and come back to it.')),
    closed.length && h('section', h('h2', 'Recently closed'), h('div.list', closed.map(t => h('div.item', fav(t.host), h('button.plainrow.grow', { type: 'button', onclick: attempt(async () => { await api('closed_open', { url: t.url }); }) }, h('div.clip', t.title), h('div.muted.small.clip', t.host || t.url)))))),
  ].filter(Boolean));
  if (q && !main.children.length) main.append(empty('No matches', `No tab, group or session mentions “${q}”.`));
}
const load = async () => { D = await api('tabs'); const ids = new Set(D.windows.flatMap(w => w.tabs.map(t => t.id))); picked = new Set([...picked].filter(i => ids.has(i))); draw(); };
show(h('div.page', h('header', h('h1', 'Tabs'), searchBox('Search tabs, groups and sessions', v => { q = v; draw(); })), main, bar));
load(); on('tabs', load); addEventListener('focus', load);
