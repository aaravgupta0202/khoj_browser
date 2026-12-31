import { api, h, icon, btn, ibtn, fav, show, size, title } from './khoj.js';
title('Task manager');
let sort = 'mem'; const page = h('div.page'); show(page);
async function load() {
  if (document.visibilityState !== 'visible') return;
  const t = await api('tasks'), shared = {}; t.tabs.forEach(x => { if (x.pid) shared[x.pid] = (shared[x.pid] || 0) + 1; });
  const num = v => h('td.num', v), cpu = v => v < .05 ? '0%' : v.toFixed(1) + '%';
  const head = k => h('th.num', h('button', { type: 'button', style: 'border:0;background:none;cursor:pointer;padding:0', onclick: () => { sort = k; load(); } }, { cpu: 'CPU', mem: 'Memory' }[k] + (sort === k ? ' ↓' : '')));
  page.replaceChildren(h('header', h('h1', 'Task manager'), btn('Sleep background tabs', () => api('run', { command: 'sleep_others' }).then(load), { icon: 'moon' })),
    h('div.figures', h('div', h('b', size(t.mem)), h('span.muted.small', 'used by Khoj')), h('div', h('b', cpu(t.cpu)), h('span.muted.small', 'of this computer\'s CPU')), h('div', h('b', Math.round(t.ram_used) + '%'), h('span.muted.small', `of ${size(t.ram_total)} memory in use overall`))),
    h('section', h('h2', 'Tabs'), h('table', h('tr', h('th', 'Page'), head('cpu'), head('mem'), h('th')), t.tabs.sort((a, b) => b[sort] - a[sort]).map(x => h('tr', h('td', { style: 'max-width:380px' }, h('div.row', x.page ? icon('settings') : fav(x.host), h('span.clip', x.title), x.current && h('span.muted.small', 'current'), x.asleep && h('span.muted.small', 'asleep'), shared[x.pid] > 1 && h('span.muted.small', { title: 'Several tabs run in this process, so its numbers are shared' }, 'shared'))), num(x.asleep ? '' : cpu(x.cpu)), num(x.asleep ? '' : size(x.mem)),
      h('td', h('div.row', { style: 'justify-content:flex-end;gap:2px' }, ibtn('external-link', 'Go to tab', () => api('task_action', { key: x.key, what: 'show' })), !x.current && !x.asleep && !x.page && ibtn('moon', 'Put to sleep', () => api('task_action', { key: x.key, what: 'sleep' }).then(load)), ibtn('x', 'Close tab', () => api('task_action', { key: x.key, what: 'close' }).then(load)))))))),
    h('section', h('h2', 'Everything else'), h('table', t.other.map(x => h('tr', h('td', x.name), h('td.muted.small', 'PID ' + x.pid), num(cpu(x.cpu)), num(size(x.mem)))))));
}
load(); setInterval(load, 2000);
