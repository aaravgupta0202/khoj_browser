import { api, h, icon, btn, ibtn, show, searchBox, empty, size, day, title, on } from './khoj.js';
title('Downloads');
let q = '', kind = ''; const body = h('div'), kinds = h('div.row.wrap', { style: 'margin-bottom:14px' });
const KINDS = { Images: /\.(png|jpe?g|gif|webp|svg|bmp|avif|heic)$/i, Video: /\.(mp4|webm|mkv|mov|avi)$/i, Audio: /\.(mp3|ogg|wav|flac|m4a)$/i, Documents: /\.(pdf|docx?|xlsx?|pptx?|txt|csv|odt|epub|md|html?)$/i, Archives: /\.(zip|rar|7z|tar|gz|xz)$/i, Programs: /\.(exe|msi|dmg|pkg|deb|rpm|apk|appimage)$/i };
const eta = s => s == null ? '' : s < 60 ? `${Math.ceil(s)} s left` : s < 3600 ? `${Math.ceil(s / 60)} min left` : `${(s / 3600).toFixed(1)} h left`;
const act = (id, what) => api('download_action', { id, what }).then(load);
async function load() {
  let items = await api('downloads', { q }); if (kind) items = items.filter(d => KINDS[kind].test(d.name));
  kinds.replaceChildren(...Object.keys(KINDS).map(k => h('button.btn', { type: 'button', 'aria-pressed': String(k === kind), onclick: () => { kind = k === kind ? '' : k; load(); } }, k)));
  if (!items.length) return body.replaceChildren(empty(q || kind ? 'No matches' : 'No downloads yet', q || kind ? 'Nothing you downloaded fits that.' : 'Files you download will be listed here.'));
  const out = []; let last = '';
  for (const d of items) {
    const g = d.state === 'active' ? 'In progress' : day(d.started); if (g !== last) { out.push(h('h2', { style: 'margin:20px 0 8px' }, g)); last = g; }
    const live = d.state === 'active', type = Object.keys(KINDS).find(k => KINDS[k].test(d.name));
    const status = live ? `${size(d.got)} of ${size(d.size)}${d.paused ? ', paused' : `, ${size(d.speed)}/s  ${eta(d.eta)}`}` : d.state === 'done' ? (d.exists ? `${size(d.size)}  ·  ${new URL(d.url).hostname || 'saved page'}` : 'Moved or deleted') : d.state === 'cancelled' ? 'Cancelled' : `Failed: ${d.error || 'connection lost'}`;
    out.push(h('div.item', icon({ Images: 'image', Archives: 'folder', Audio: 'music', Video: 'play', Programs: 'package' }[type] === 'package' ? 'cpu' : { Images: 'image', Archives: 'folder', Audio: 'music', Video: 'play' }[type] || 'file'), h('div.grow', d.state === 'done' && d.exists ? h('button', { type: 'button', style: 'border:0;background:none;padding:0;cursor:pointer;max-width:100%', class: 'clip', onclick: () => act(d.id, 'open') }, d.name) : h('div.clip', { class: live ? '' : 'muted' }, d.name),
      live && h('div.bar', { style: 'margin:6px 0' }, h('i', { style: `width:${d.size > 0 ? 100 * d.got / d.size : 5}%` })), h('div.small', { class: d.state === 'interrupted' ? 'bad' : 'muted' }, status), d.risky && d.exists && !live && h('div.small.warn', 'This file can run programs. Open it only if you trust the source.')),
      live ? [ibtn(d.paused ? 'play' : 'pause', d.paused ? 'Resume' : 'Pause', () => act(d.id, d.paused ? 'resume' : 'pause')), ibtn('x', 'Cancel', () => act(d.id, 'cancel'))] : h('div.acts', d.exists && ibtn('folder-open', 'Show in folder', () => act(d.id, 'folder')), d.state !== 'done' && ibtn('rotate-cw', 'Try again', () => act(d.id, 'retry')), ibtn('x', 'Remove from list', () => act(d.id, 'remove')))));
  }
  body.replaceChildren(...out);
}
show(h('div.page', h('header', h('h1', 'Downloads'), searchBox('Search downloads', v => { q = v; load(); }), btn('Clear list', () => api('downloads_clear').then(load))), kinds, body)); load(); on('downloads', load);
