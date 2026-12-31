import { api, h, icon, btn, show, title, on } from './khoj.js';
title('Security check');
async function load() {
  const { checks } = await api('security'), bad = checks.filter(c => !c.ok), real = checks.filter(c => !c.info);
  show(h('div.page', h('header', h('h1', bad.length ? `${bad.length} thing${bad.length > 1 ? 's' : ''} to look at` : 'Everything checked is in order'), btn('Check again', load, { icon: 'refresh-cw' })),
    h('p.muted', { style: 'margin:-12px 0 24px' }, `${real.length - bad.length} of ${real.length} protections are on.`),
    h('div.list', [...bad, ...checks.filter(c => c.ok)].map(c => h('div.item', { style: 'padding:13px 6px' }, icon(c.ok ? (c.info ? 'info' : 'check') : 'triangle-alert', c.ok ? (c.info ? 'muted' : 'good') : 'warn'), h('div.grow', c.title, h('div.muted.small', c.text)),
      !c.ok && c.setting && btn('Turn on', () => api('set', { key: c.setting, value: true }).then(() => setTimeout(load, 300)), { cls: 'main' }), !c.ok && c.link && btn('Review', () => api('open', { url: c.link, new: true })))))));
}
load();
