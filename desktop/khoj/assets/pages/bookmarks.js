import { api, h, icon, btn, ibtn, fav, show, searchBox, empty, title, form, toast, attempt, on } from './khoj.js';
title('Bookmarks');
const COLORS = ['', '#7c6af7', '#3f8ee0', '#3fa66b', '#d99a2b', '#e0524d', '#d05fa8', '#7d8ba1'];
let all = [], folders = [], q = '', folder = null, sort = 'pos', tag = '', grid = false, picked = new Set(), last = null, found = null;
const side = h('div.folders'), body = h('div'), bar = h('div.pickbar');
const host = u => { try { return new URL(u).hostname.replace(/^www\./, ''); } catch { return ''; } };
const tagsOf = b => b.tags.split(',').map(t => t.trim()).filter(Boolean);
const inside = (b, f) => f === null || (f === '' ? !b.folder : b.folder === f || b.folder.startsWith(f + '/'));
const base = p => p.split('/').at(-1), above = p => p.split('/').slice(0, -1).join('/');

function undo(text, fn) {       // a message with a way back
  document.getElementById('toast')?.remove();
  const t = h('div', { id: 'toast', role: 'status' }, text, btn('Undo', attempt(async () => { t.remove(); await fn(); load(); })));
  document.body.append(t); setTimeout(() => t.remove(), 7000);
}
const edit = attempt(async b => {
  const f = await form(b.id ? 'Edit bookmark' : 'Add bookmark', [{ name: 'title', label: 'Name', value: b.title }, { name: 'url', label: 'Address', value: b.url, required: true }, { name: 'folder', label: 'Folder (use / for subfolders)', value: b.folder }, { name: 'tags', label: 'Tags, separated by commas', value: b.tags }]);
  if (f) { await api('bookmark_save', { ...f, id: b.id ?? null }); load(); }
});
const remove = attempt(async ids => { const rows = await api('bookmark_delete', { ids }); picked.clear(); await load(); undo(`${rows.length} bookmark${rows.length === 1 ? '' : 's'} deleted`, () => api('bookmark_restore', { rows })); });
const move = attempt(async (ids, to) => {
  const was = all.filter(b => ids.includes(b.id)); await api('bookmarks_move', { ids, folder: to }); picked.clear(); await load();
  undo(`Moved to ${to || 'no folder'}`, () => api('bookmark_restore', { rows: was }));
});
const newFolder = attempt(async (parent = '') => { const f = await form(parent ? `New folder in ${base(parent)}` : 'New folder', [{ name: 'name', label: 'Name', required: true }], 'Create'); if (f) { folder = await api('folder_save', { path: (parent ? parent + '/' : '') + f.name }); load(); } });
const renameFolder = attempt(async p => { const f = await form('Rename or move folder', [{ name: 'path', label: 'Name (use / to put it inside another folder)', value: p, required: true }]); if (f) { folder = await api('folder_save', { path: f.path, old: p }); load(); } });
function deleteFolder(p) {
  const count = all.filter(b => inside(b, p)).length;
  const go = keep => attempt(async () => { d.close(); const r = await api('folder_delete', { path: p, keep }); folder = null; await load(); undo(`Folder “${base(p)}” deleted`, () => api('bookmark_restore', r)); });
  if (!count) { const d0 = attempt(async () => { await api('folder_delete', { path: p, keep: true }); folder = null; load(); }); return d0(); }
  const d = h('dialog', h('h2', `Delete “${base(p)}”?`), h('p.muted', { style: 'margin-top:8px' }, `It holds ${count} bookmark${count === 1 ? '' : 's'}.`), h('div.row', btn('Cancel', () => d.close()), btn('Delete them too', go(false), { cls: 'danger' }), btn('Keep bookmarks', go(true), { cls: 'main' })));
  d.addEventListener('close', () => d.remove()); document.body.append(d); d.showModal();
}
const color = attempt(async (p, c) => { await api('folder_save', { path: p, color: c }); load(); });
const drop = to => ({
  ondragover: e => { e.preventDefault(); e.currentTarget.classList.add('over'); }, ondragleave: e => e.currentTarget.classList.remove('over'),
  ondrop: e => {
    e.preventDefault(); e.currentTarget.classList.remove('over'); const data = e.dataTransfer.getData('text');
    if (data.startsWith('folder:')) { const p = data.slice(7); if (to !== null && to !== p && above(p) !== to) attempt(async () => { folder = await api('folder_save', { path: (to ? to + '/' : '') + base(p), old: p }); load(); })(); }
    else if (data) move(JSON.parse(data), to || '');
  },
});
function drawSide() {
  const entry = (f, label, ic, depth, count, c) => h('button', { type: 'button', class: f === folder ? 'on' : '', style: `padding-left:${10 + depth * 14}px`, draggable: !!f, ondragstart: e => f && e.dataTransfer.setData('text', 'folder:' + f), onclick: () => { folder = f; found = null; picked.clear(); draw(); }, ...(f === null ? {} : drop(f)) },
    h('span', { style: c ? `color:${c}` : '' }, icon(ic)), h('span.clip.grow', label), h('span.small.num', count));
  side.replaceChildren(entry(null, 'All bookmarks', 'bookmark', 0, all.length), entry('', 'No folder', 'star', 0, all.filter(b => !b.folder).length),
    ...folders.map(f => entry(f.path, base(f.path), f.path === folder ? 'folder-open' : 'folder', f.path.split('/').length - 1, all.filter(b => inside(b, f.path)).length, f.color)), btn('New folder', () => newFolder(), { icon: 'folder-plus' }));
}
function drawBar() {
  bar.classList.toggle('on', picked.size > 0); const ids = all.filter(b => picked.has(b.id)).map(b => b.id);
  bar.replaceChildren(h('b', `${picked.size} selected`), btn('Open as group', attempt(() => api('bookmarks_open', { ids, name: folder ? base(folder) : 'Bookmarks' })), { icon: 'group' }),
    h('select', { 'aria-label': 'Move to folder', onchange: e => move(ids, e.target.value) }, h('option', { selected: true, disabled: true }, 'Move to…'), h('option', { value: '' }, 'No folder'), folders.map(f => h('option', { value: f.path }, f.path))),
    btn('Delete', () => remove(ids), { icon: 'trash-2' }), ibtn('x', 'Clear selection', () => { picked.clear(); draw(); }));
}
const visible = () => {
  const words = q.toLowerCase().split(/\s+/);
  const items = all.filter(b => (found ? found.has(b.id) : inside(b, folder)) && (!tag || tagsOf(b).includes(tag)) && words.every(w => `${b.title} ${b.url} ${b.tags} ${b.folder}`.toLowerCase().includes(w)));
  if (sort === 'title') items.sort((a, b) => a.title.localeCompare(b.title)); if (sort === 'added') items.sort((a, b) => b.added - a.added); if (sort === 'visits') items.sort((a, b) => b.visits - a.visits);
  return items;
};
function pick(b, items, e) {
  const i = items.indexOf(b);
  if (e.shiftKey && last !== null) items.slice(Math.min(i, last), Math.max(i, last) + 1).forEach(x => picked.add(x.id)); else picked.has(b.id) ? picked.delete(b.id) : picked.add(b.id);
  last = i; draw();
}
function draw() {
  drawSide(); drawBar();
  const tags = [...new Set(all.flatMap(tagsOf))].sort(), items = visible(), f = folders.find(x => x.path === folder);
  const card = b => h(grid ? 'div.card' : 'div.item', { draggable: true, class: picked.has(b.id) ? 'picked' : '', ondragstart: e => e.dataTransfer.setData('text', JSON.stringify(picked.has(b.id) ? [...picked] : [b.id])), ondragover: e => e.preventDefault(),
      ondrop: attempt(async e => { e.preventDefault(); const d = e.dataTransfer.getData('text'); if (!d || d.startsWith('folder:')) return; const ids = JSON.parse(d); if (ids.length === 1 && ids[0] !== b.id) { sort = 'pos'; await api('bookmark_move', { id: ids[0], before: b.id }); load(); } }) },
    h('input.pick', { type: 'checkbox', checked: picked.has(b.id), 'aria-label': `Select ${b.title}`, onclick: e => pick(b, items, e) }), fav(host(b.url)),
    h('div.grow', h('a.t', { href: b.url, title: b.url }, h('div.clip', b.title)), h('div.muted.small.clip', [host(b.url), (folder === null || found) && b.folder, b.tags].filter(Boolean).join('  ·  '))),
    h('div.acts', ibtn('external-link', 'Open in new tab', () => api('open', { url: b.url, background: true })), ibtn('pencil', 'Edit', () => edit(b)), ibtn('trash-2', 'Delete', () => remove([b.id]))));
  body.replaceChildren(...[
    found && h('div.row', { style: 'margin-bottom:14px' }, h('b.grow', found.name), btn('Select all', () => { items.forEach(b => picked.add(b.id)); draw(); }), btn('Done', () => { found = null; draw(); })),
    f && !found && h('div.row.wrap', { style: 'margin-bottom:14px' }, h('h2.grow', f.path.split('/').join('  /  ')), h('div.dots', { role: 'group', 'aria-label': 'Folder colour' }, COLORS.map(c => h('button', { type: 'button', class: c === f.color ? 'on' : '', style: `--c:${c || 'var(--muted)'}`, 'aria-label': c || 'No colour', onclick: () => color(f.path, c) }))),
      items.length > 1 && btn('Open all', attempt(() => api('bookmarks_open', { ids: items.map(b => b.id), name: base(f.path) })), { icon: 'group' }), ibtn('folder-plus', 'New folder inside', () => newFolder(f.path)), ibtn('pencil', 'Rename or move', () => renameFolder(f.path)), ibtn('trash-2', 'Delete folder', () => deleteFolder(f.path))),
    tags.length && !found && h('div.row.wrap', { style: 'margin-bottom:12px' }, tags.map(t => h('button.btn', { type: 'button', 'aria-pressed': String(t === tag), onclick: () => { tag = t === tag ? '' : t; draw(); } }, t))),
    items.length ? h(grid ? 'div.cards' : 'div.list', items.map(card)) : all.length ? empty(q || tag ? 'No matches' : 'Nothing here yet', q || tag ? 'Try another word, folder or tag.' : 'Drag bookmarks here, or choose this folder when you press Ctrl+D.') : empty('No bookmarks yet', 'Press Ctrl+D on any page to save it, or import what you have in another browser.'),
  ].filter(Boolean));
}
const check = attempt(async () => {
  toast('Checking your bookmarks…'); const r = await api('bookmarks_check', { web: true }), ids = [...r.twins, ...r.dead];
  if (!ids.length) return toast('No duplicates or dead links');
  found = new Set(ids); found.name = `${r.twins.length} duplicate${r.twins.length === 1 ? '' : 's'}, ${r.dead.length} dead link${r.dead.length === 1 ? '' : 's'}`; draw();
});
const load = async () => { [all, folders] = await Promise.all([api('bookmarks'), api('folders')]); if (folder && !folders.some(f => f.path === folder)) folder = null; if (tag && !all.some(b => tagsOf(b).includes(tag))) tag = ''; draw(); };
const io = m => attempt(async () => { const r = await api(m); if (r) { toast(r); load(); } });
const view = ibtn('layout-grid', 'Cards or list', () => { grid = !grid; draw(); });
show(h('div.page', { style: 'max-width:1080px' }, h('header', h('h1', 'Bookmarks'), searchBox('Search bookmarks', v => { q = v; draw(); }), h('select', { 'aria-label': 'Sort', onchange: e => { sort = e.target.value; draw(); } }, [['pos', 'My order'], ['added', 'Newest'], ['visits', 'Most visited'], ['title', 'A to Z']].map(([v, l]) => h('option', { value: v }, l))),
  btn('Add', () => edit({ title: '', url: '', folder: folder || '', tags: '' }), { icon: 'plus' }), view, ibtn('shield-check', 'Find duplicates and dead links. This contacts each saved site.', check), ibtn('upload', 'Import from an HTML file', io('bookmarks_import')), ibtn('download', 'Export to an HTML file', io('bookmarks_export'))), h('div.two', side, body), bar));
load(); on('bookmarks', load);
