import { api, h, icon, btn, ibtn, fav, show, searchBox, empty, title, form, toast, attempt, confirmBox, n } from './khoj.js';
title('Passwords');
let items = [], q = ''; const body = h('div'), host = o => new URL(o).hostname;
function draw() {
  const list = items.filter(p => `${p.origin} ${p.username}`.toLowerCase().includes(q.toLowerCase()));
  body.replaceChildren(list.length ? h('div.list', list.map(p => {
    const shown = h('span.muted', '••••••••••'); let open = false;
    const issues = [p.breached && `seen in ${n(p.breached)} breaches`, p.weak && p.weak, p.reused && `also used on ${p.reused} other site${p.reused > 1 ? 's' : ''}`].filter(Boolean);
    return h('div.item', fav(host(p.origin).replace(/^www\./, '')), h('div.grow', h('a.t', { href: p.origin }, host(p.origin)), h('div.muted.small.clip', p.username || 'No username'), issues.length > 0 && h('div.small', { class: p.breached ? 'bad' : 'warn' }, issues.join(', '))), h('code', { style: 'user-select:text' }, shown),
      ibtn('eye', 'Show or hide', attempt(async () => { open = !open; shown.textContent = open ? await api('password_reveal', { id: p.id }) : '••••••••••'; })), ibtn('copy', 'Copy, clears after 45 seconds', attempt(async () => { await api('password_copy', { id: p.id }); toast('Copied. The clipboard clears in 45 seconds.'); })),
      ibtn('trash-2', 'Delete', async () => { if (await confirmBox('Delete this password?', `${p.username || 'The login'} on ${host(p.origin)}`, 'Delete')) { await api('password_delete', { id: p.id }); load(); } }));
  })) : items.length ? empty('No matches', 'No saved login fits that.') : empty('No saved passwords', 'Khoj offers to save a password when you sign in to a site.'));
}
const load = async () => { const d = await api('passwords'); items = d.items; if (d.error) return body.replaceChildren(empty('Passwords are locked', d.error)); draw(); };
const check = btn('Check for breaches', attempt(async () => { check.disabled = true; try { const c = await api('password_breaches'); toast(c ? `${c} found in known breaches` : 'None found in known breaches'); await load(); } finally { check.disabled = false; } }), { icon: 'shield-check' });
show(h('div.page', h('header', h('h1', 'Passwords'), searchBox('Search logins', v => { q = v; draw(); }), check, btn('Add', attempt(async () => { const f = await form('Add a login', [{ name: 'origin', label: 'Site', required: true, placeholder: 'example.com' }, { name: 'username', label: 'Username' }, { name: 'password', label: 'Password (a strong one is suggested)', value: await api('password_generate'), required: true }]); if (f) { await api('password_save', f); load(); } }), { icon: 'plus' })), body,
  h('p.muted.small', { style: 'margin-top:22px;max-width:64ch' }, 'Encrypted with AES-256 on this computer. The breach check sends only the first five characters of a one-way hash to Have I Been Pwned, never the password.')));
load();
