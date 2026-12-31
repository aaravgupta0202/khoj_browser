import { api, h, icon, btn, ibtn, show, title, form, attempt, confirmBox, toast } from './khoj.js';
title('Profiles');
async function load() { const p = await api('profiles'); show(h('div.page', h('header', h('h1', 'Profiles'), btn('New profile', attempt(async () => { const f = await form('New profile', [{ name: 'name', label: 'Name', required: true }], 'Create and open'); if (f) { await api('profile_open', f); setTimeout(load, 2500); } }), { icon: 'plus', cls: 'main' })),
  h('p.muted', { style: 'margin:-12px 0 22px;max-width:62ch' }, 'Each profile has its own history, bookmarks, passwords, settings and cookies, and runs as a separate copy of Khoj. To split up tabs or accounts within one profile, use workspaces.'),
  h('div.list', p.items.map(x => h('div.item', icon('user'), h('span.grow', x), x === p.current ? h('span.muted.small', 'This window') : [btn('Open', () => api('profile_open', { name: x })), ibtn('trash-2', 'Delete', attempt(async () => { if (await confirmBox(`Delete the profile “${x}”?`, 'Its bookmarks, history, passwords and cookies are erased. This can\'t be undone.', 'Delete')) { await api('profile_delete', { name: x }); load(); } }))]))))); }
load();
