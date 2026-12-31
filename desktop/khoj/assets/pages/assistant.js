import { api, h, icon, btn, ibtn, show, title, toast, on, attempt } from './khoj.js';
title('Assistant');
let chat = [], S, busy = 0, usePage = false, phase = '', models = null;
const log = h('div.chat', { 'aria-live': 'polite' }), foot = h('div.compose'), head = h('div.aihead');
// small, safe markdown: builds nodes, never HTML
const inline = s => s.split(/(`[^`]+`|\*\*[^*]+\*\*|\[[^\]]+\]\(https?:[^)\s]+\))/).filter(Boolean).map(p => p[0] === '`' && p.length > 2 ? h('code', p.slice(1, -1)) : p.startsWith('**') && p.length > 4 ? h('b', p.slice(2, -2)) : /^\[.+\]\(http/.test(p) ? h('a', { href: p.match(/\((.+)\)$/)[1] }, p.match(/^\[(.+?)\]/)[1]) : p);
const LIST = [[/^\s*[-*•] /, 'ul'], [/^\s*\d+[.)] /, 'ol']];
function md(text) {
  const out = [];
  text.split(/```/).forEach((part, i) => {
    if (i % 2) { const code = part.replace(/^[\w+#-]*\n/, ''); return out.push(h('div.code', h('pre', h('code', code)), ibtn('copy', 'Copy code', () => copy(code)))); }
    let list = null, kind = '', para = [];
    const flush = () => { if (para.length) out.push(h('p', para.flatMap((l, j) => j ? [h('br'), ...inline(l)] : inline(l)))); para = []; };
    for (const line of part.split('\n')) {
      const hit = LIST.find(([re]) => re.test(line));
      if (hit) { flush(); if (kind !== hit[1]) { list = h(hit[1], hit[1] === 'ol' ? { start: parseInt(line, 10) || 1 } : {}); kind = hit[1]; out.push(list); } list.append(h('li', inline(line.replace(hit[0], '')))); continue; }
      if (!line.trim()) { flush(); continue; }
      kind = '';
      if (/^#{1,6} /.test(line)) { flush(); out.push(h('h2', inline(line.replace(/^#+ /, '')))); } else para.push(line);
    }
    flush();
  });
  return out;
}
const copy = t => navigator.clipboard.writeText(t).then(() => toast('Copied'), () => toast('Could not copy'));
const WAIT = { loading: 'Loading the model. The first time takes longest.', reading: 'Reading', thinking: 'Thinking', sending: 'Asking' };
const bubble = m => m.role === 'user' ? h('div.msg.user', m.content) : h('div.msg',
  m.think && h('details.think', { open: m.live && !m.content }, h('summary', m.live && !m.content ? 'Thinking' : 'How it got there'), h('div.muted.small', m.think)),
  m.content ? md(m.content) : m.live && h('p.muted.wait', WAIT[phase] || 'Asking'), m.error && h('p.bad', m.error), m.note && h('p.muted.small', m.note),
  !m.live && m.content && h('div.msgacts', ibtn('copy', 'Copy', () => copy(m.content)), m === chat.at(-1) && ibtn('refresh-cw', 'Answer again', () => again())));
const start = () => h('div.empty', { style: 'padding:20px 0' }, S.model ? [h('b', 'Ask about anything, or this page'), S.local ? 'It runs on this computer, so nothing you write leaves it.' : `Your messages go to ${S.provider}.`,
  h('div.chips', ['Explain this page simply', 'Write a polite reply', 'Give me three ideas for today'].map((t, i) => (i || S.page) && btn(t, () => { if (!i) usePage = true; if (i === 1) { input.value = 'Write a polite reply to: '; input.focus(); } else send(t); })))]
  : [h('b', 'Set up the assistant'), 'Use a free model on this computer, or an API key from a service such as OpenAI or Gemini.', h('div', { style: 'margin-top:12px' }, btn('Set up', () => api('open', { url: 'khoj://settings/#ai', new: true }), { cls: 'main' }))]);
const draw = () => { log.replaceChildren(...(chat.length ? chat.map(bubble) : [start()])); log.scrollTop = 1e9; };
const input = h('textarea', { rows: 2, placeholder: 'Message', 'aria-label': 'Message', oninput: () => { if (S?.files && S.loaded === 'off' && !busy) { S.loaded = 'loading'; header(); api('ai_warm'); } }, onkeydown: e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(input.value); } } });
async function send(text) {
  text = text.trim(); if (!text || busy) return;
  input.value = ''; chat = chat.filter(m => !m.error); chat.push({ role: 'user', content: text }); await answer(text);
}
async function answer(text) {
  const reply = { role: 'assistant', content: '', live: true }; chat.push(reply); busy = -1; phase = 'sending'; draw(); compose();
  try {
    busy = await api('ai_send', { messages: chat.slice(0, -1).map(({ role, content }) => ({ role, content })), use_page: usePage && !!S.page }); compose();
    for (;;) {
      const r = await api('ai_poll', { id: busy });
      if (r.text !== reply.content || r.think !== (reply.think || '') || r.phase !== phase) {
        Object.assign(reply, { content: r.text, think: r.think, note: r.note }); phase = r.phase; const stick = log.scrollHeight - log.scrollTop - log.clientHeight < 60;
        log.lastChild.replaceWith(bubble(reply)); if (stick) log.scrollTop = 1e9; header(r.speed);
      }
      if (r.error) throw Error(r.error); if (r.done) break; await new Promise(f => setTimeout(f, 90));
    }
    if (!reply.content) { if (stopped) { chat = chat.slice(0, -2); input.value ||= text; } else throw Error('The model sent an empty reply. Try again, or choose another model'); }
  } catch (e) { reply.error = e.message; }
  reply.live = false; busy = 0; phase = ''; stopped = false; draw(); compose(); api('ai_save', { chat: chat.filter(m => !m.error).map(({ role, content }) => ({ role, content })) }); refresh();
}
let stopped = false;
const again = () => { if (busy) return; chat.pop(); answer(chat.at(-1).content); };
function header(speed) {
  if (!S.model) return head.replaceChildren();
  const state = busy && speed ? `${speed} tokens a second` : S.files ? { off: 'Loads when you ask', loading: 'Loading', ready: 'In memory' }[phase === 'loading' ? 'loading' : S.loaded] : S.local ? 'On this computer' : S.provider;
  head.replaceChildren(models?.length > 1 && !busy ? h('select', { 'aria-label': 'Model', onchange: attempt(async e => { await api('set', { key: 'ai.model', value: e.target.value }); refresh(); }) }, models.map(m => h('option', { value: m.id, selected: m.id === S.model }, m.name))) : h('b.clip', S.label),
    h('span.muted.small.grow.clip', { style: 'text-align:right' }, state), S.files && S.loaded === 'ready' && !busy ? ibtn('x', 'Free its memory now. It also unloads by itself after five quiet minutes.', attempt(async () => { await api('ai_unload'); refresh(); })) : '', ibtn('settings', 'Assistant settings', () => api('open', { url: 'khoj://settings/#ai', new: true })));
}
const compose = () => {
  foot.replaceChildren(...[S.page && h('label.row.small', { style: 'cursor:pointer' }, h('input', { type: 'checkbox', checked: usePage, style: 'accent-color:var(--accent)', onchange: e => usePage = e.target.checked }), h('span.clip', `Include this page: ${S.page.title}`)), input,
    h('div.row', S.page && btn('Summarise', () => { usePage = true; compose(); send('Summarise this page in a few short points.'); }, { disabled: !!busy || !S.model }), S.files && btn('Think first', attempt(async () => { await api('set', { key: 'ai.think', value: !S.think }); refresh(); }), { icon: 'brain' }), h('span.grow'), chat.length > 0 && !busy && ibtn('trash-2', 'New chat', () => { chat = []; api('ai_save', { chat }); draw(); compose(); }),
      busy ? btn('Stop', () => { stopped = true; if (busy > 0) api('ai_stop', { id: busy }); }, { icon: 'pause' }) : btn('Send', () => send(input.value), { cls: 'main', icon: 'send', disabled: !S.model }))].filter(Boolean));
  const think = [...foot.querySelectorAll('.btn')].find(b => b.textContent === 'Think first'); if (think) { think.setAttribute('aria-pressed', String(!!S.think)); think.title = 'Better at hard questions, but slower. Not every model can.'; }
  header();
};
async function refresh() {
  const was = S && [S.model, S.provider].join(); S = await api('ai_status');
  if (S.files && S.model && (!models || was !== [S.model, S.provider].join())) models = await api('ai_models').catch(() => null); else if (!S.files) models = null;
  compose(); if (!chat.length) draw(); if (S.question && S.model) send(S.question); else if (S.question) input.value = S.question;
}
show(h('div.dockpage', head, log, foot));
api('ai_status').then(s => { S = s; chat = s.chat; draw(); compose(); if (s.question && s.model) send(s.question); else if (s.question) input.value = s.question; refresh(); });
on('assistant', refresh); on('settings', k => k.startsWith('ai.') && !busy && refresh()); addEventListener('focus', () => busy || refresh());
