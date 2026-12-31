import { api, h, btn, show, sw, title, icon } from './khoj.js';
title('Engine flags');
async function load() { const d = await api('settings'), v = d.values; const set = (k, x) => api('set', { key: k, value: x }).then(load);
  show(h('div.page', h('header', h('h1', 'Engine flags'), d.restart && btn('Restart to apply', () => api('restart'), { cls: 'main', icon: 'refresh-cw' })), h('p.muted', { style: 'margin:-12px 0 22px;max-width:62ch' }, 'Switches passed straight to Chromium when Khoj starts. They can make pages fail or lower security. If Khoj stops working, turn them off again.'),
    h('div.list', d.flags.map(f => h('div.item', { style: 'padding:12px 6px' }, h('div.grow', f.name, h('div.muted.small', f.about), h('code.muted.small', f.arg)), sw(!!v.flags[f.id], on => { const x = { ...v.flags }; on ? x[f.id] = true : delete x[f.id]; set('flags', x); }, f.name)))),
    h('section', { style: 'margin-top:26px' }, h('h2', 'Other switches'), h('input.field', { value: v['flags.extra'], placeholder: '--enable-features=…', 'aria-label': 'Other switches', spellcheck: 'false', onchange: e => set('flags.extra', e.target.value.trim()) })))); }
load();
