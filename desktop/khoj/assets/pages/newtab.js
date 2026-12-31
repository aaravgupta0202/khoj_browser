import { api, h, icon, btn, ibtn, fav, show, sw, toast, attempt, form, ago, n, title, on } from './khoj.js';
title('New tab');
let S, editing = false, stamp = Date.now();
const set = (k, v) => { S.settings[k] = v; return api('set', { key: k, value: v }); };
const g = k => S.settings['home.' + k];

const WEATHER = [[0, 'Clear', 'sun'], [2, 'Partly cloudy', 'cloud-sun'], [3, 'Overcast', 'cloud'], [48, 'Fog', 'cloud-fog'], [57, 'Drizzle', 'cloud-rain'], [67, 'Rain', 'cloud-rain'], [77, 'Snow', 'cloud-snow'], [82, 'Showers', 'cloud-rain'], [86, 'Snow showers', 'cloud-snow'], [99, 'Thunderstorm', 'cloud-lightning']];
const sky = c => WEATHER.find(w => c <= w[0]) || WEATHER[2];
const fill = (box, promise, draw, what) => {
  box.replaceChildren(h('p.muted.small', 'Loading…'));
  promise.then(d => box.replaceChildren(...[draw(d)].flat(2).filter(Boolean)))
    .catch(() => box.replaceChildren(h('p.muted.small', `Couldn't load ${what}. `), btn('Try again', () => fill(box, promise, draw, what))));
};

const WIDGETS = {
  links: { name: 'Quick links', draw(box) {
    const paint = () => box.replaceChildren(h('div.links', g('links').map((l, i) => h('a', { href: l.url, title: l.url }, h('img', { src: '/_/favicon?' + encodeURIComponent(new URL(l.url).hostname.replace(/^www\./, '')) + '&' + stamp, alt: '' }), h('span.clip', l.title),
      h('button.btn.icon.rm', { type: 'button', style: 'min-height:20px;width:20px;height:20px;display:none', 'aria-label': 'Remove ' + l.title, onclick: e => { e.preventDefault(); set('home.links', g('links').filter((_, j) => j !== i)).then(paint); } }, icon('x')))),
      h('button', { type: 'button', onclick: attempt(async () => {
        const f = await form('Add a link', [{ name: 'title', label: 'Name', required: true }, { name: 'url', label: 'Address', required: true, placeholder: 'example.com' }], 'Add');
        if (!f) return; const url = /^https?:\/\//.test(f.url) ? f.url : 'https://' + f.url; new URL(url);
        await set('home.links', [...g('links'), { title: f.title, url }]); paint(); api('icons', { urls: [url] });
      }) }, icon('plus'), h('span.muted', 'Add'))));
    paint(); on('icons', () => { stamp = Date.now(); paint(); });
    box.addEventListener('mouseover', e => { const a = e.target.closest('a'); box.querySelectorAll('.rm').forEach(r => r.style.display = a?.contains(r) ? '' : 'none'); });
  } },
  weather: { name: 'Weather', draw(box, head) {
    const pick = attempt(async () => {
      const f = await form('Your city', [{ name: 'q', label: 'City', required: true }], 'Search'); if (!f) return;
      const found = await api('find_city', { name: f.q }); if (!found.length) return toast('No city by that name');
      box.replaceChildren(h('p.muted.small', 'Choose one'), ...found.map(c => h('button.btn', { style: 'width:100%;justify-content:flex-start;margin-top:5px', onclick: () => set('home.city', { name: c.name, lat: c.lat, lon: c.lon }).then(load) }, h('span.clip', `${c.name}, ${c.region}`))));
    });
    const load = () => {
      if (!g('city').name) return box.replaceChildren(h('p.muted.small', { style: 'margin-bottom:10px' }, 'Pick a city to see its forecast.'), btn('Choose city', pick, { icon: 'map-pin' }));
      fill(box, api('weather'), w => [h('div.row', icon(!w.day && w.code < 2 ? 'moon' : sky(w.code)[2]), h('span.big', Math.round(w.temp) + '°')),
        h('p', sky(w.code)[1]), h('p.muted.small', `Feels ${Math.round(w.feels)}°, humidity ${w.humidity}%`),
        h('div.days', w.days.map((d, i) => h('div', h('div.muted', i ? new Date(d.date + 'T12:00').toLocaleDateString([], { weekday: 'short' }) : 'Today'), icon(sky(d.code)[2]), h('div', Math.round(d.hi) + '°'), h('div.muted', Math.round(d.lo) + '°')))),
        h('button.btn.icon.small', { style: 'position:absolute;top:8px;right:8px;min-height:26px;width:26px', title: `${w.city}: change city`, 'aria-label': 'Change city', onclick: pick }, icon('map-pin'))], 'the weather');
      head.textContent = g('city').name;
    };
    load();
  } },
  news: { name: 'News', draw(box) { fill(box, api('news'), items => items.length ? h('div.news', items.slice(0, 6).map(i => h('a', { href: i.url }, h('div.grow', h('b', i.title), h('span.muted.small', `${i.source}${i.ts ? ', ' + ago(i.ts) : ''}`)), i.image && h('img', { src: i.image, alt: '', loading: 'lazy', onerror: e => e.target.remove() })))) : h('p.muted.small', 'Your feeds have no stories. Add feeds in Settings.'), 'the news'); } },
  sports: { name: 'Scores', draw(box, head) {
    const load = () => fill(box, api('sports'), d => d.events.length ? d.events.slice(0, 5).map(e => h('a.game', { href: e.url }, e.note && h('div.muted.small.clip', e.note),
      e.teams.map(t => h('div.row', t.logo && h('img', { src: t.logo, alt: '', onerror: e => e.target.remove() }), h('span.grow.clip', { style: t.winner ? 'font-weight:600' : '' }, t.name), h('span.num.small.clip', { style: 'max-width:65%' }, t.score))),
      h('div.small', { class: e.state === 'in' ? 'live' : 'muted' }, e.state === 'pre' && e.date ? new Date(e.date).toLocaleString([], { weekday: 'short', hour: '2-digit', minute: '2-digit' }) : e.status))) : h('p.muted.small', 'No matches right now.'), 'scores');
    head.replaceChildren(h('select', { 'aria-label': 'League', onchange: e => set('home.league', e.target.value).then(load) }, Object.entries(S.leagues).map(([k, v]) => h('option', { value: k, selected: k === g('league') }, v))));
    load(); setInterval(() => document.visibilityState === 'visible' && box.querySelector('.live') && load(), 60000);
  } },
  todo: { name: 'To do', draw(box) {
    const load = async () => {
      const items = await api('todos');
      const input = h('input.field', { placeholder: 'Add a task', 'aria-label': 'Add a task', onkeydown: async e => { if (e.key === 'Enter' && input.value.trim()) { await api('todo_add', { text: input.value.trim() }); await load(); box.querySelector('.field').focus(); } } });
      box.replaceChildren(input, h('div', { style: 'margin-top:8px;max-height:220px;overflow:auto' }, items.slice(0, 40).map(t => h('div.todo', { class: t.done ? 'done' : '' }, h('input', { type: 'checkbox', checked: !!t.done, 'aria-label': t.text, onchange: e => api('todo_set', { id: t.id, done: e.target.checked }).then(load) }), h('span.grow', t.text), ibtn('x', 'Delete task', () => api('todo_delete', { id: t.id }).then(load))))));
    }; load();
  } },
  shield: { name: 'Protection', draw(box) { fill(box, api('privacy'), p => [h('div.big.num', n(p.totals.blocked)), h('p.small.muted', 'ads and trackers blocked'), h('p.small', { style: 'margin-top:10px' }, h('a', { href: 'khoj://privacy' }, 'See the report'))], 'the report'); } },
  top: { name: 'Most visited', draw(box) { fill(box, api('top_sites'), s => s.length ? h('div.links', s.map(x => h('a', { href: x.url }, h('img', { src: '/_/favicon?' + encodeURIComponent(x.host), alt: '' }), h('span.clip', x.host)))) : h('p.muted.small', 'Sites you visit often will appear here.'), 'your sites'); } },
  recent: { name: 'Recent pages', draw(box) { fill(box, api('recent'), s => s.length ? s.slice(0, 6).map(x => h('a.game.row', { href: x.url }, fav(x.host), h('span.clip', x.title || x.url))) : h('p.muted.small', 'Nothing yet.'), 'history'); } },
  reading: { name: 'Reading list', draw(box) { fill(box, api('reading'), s => { s = s.filter(x => !x.done); return s.length ? s.slice(0, 6).map(x => h('a.game.clip', { href: x.url }, x.title)) : h('p.muted.small', 'Save pages with Ctrl+Shift+D.'); }, 'the list'); } },
  timer: { name: 'Focus timer', draw(box) {
    let left = +sessionStorage.left || 1500, tick; const label = h('div.big.num'); const draw = () => label.textContent = `${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')}`; draw();
    const toggle = btn('Start', () => { if (tick) { clearInterval(tick); tick = 0; toggle.lastChild.textContent = 'Start'; return; } toggle.lastChild.textContent = 'Pause'; const end = Date.now() + left * 1000; tick = setInterval(() => { left = Math.max(0, Math.round((end - Date.now()) / 1000)); draw(); if (!left) { clearInterval(tick); tick = 0; toggle.lastChild.textContent = 'Start'; left = 300; toast('Time is up. Take five minutes.'); draw(); } }, 250); });
    box.replaceChildren(label, h('div.row.wrap', { style: 'margin-top:10px' }, toggle, ...[25, 50].map(m => btn(m + ' min', () => { clearInterval(tick); tick = 0; toggle.lastChild.textContent = 'Start'; left = m * 60; draw(); }))));
  } },
};

function search() {
  let rows = [], at = -1, seq = 0;
  const list = h('div.sugs', { hidden: true });
  const paint = () => { list.hidden = !rows.length; list.style.display = rows.length ? '' : 'none'; list.replaceChildren(...rows.map((r, i) => h('button', { type: 'button', class: i === at ? 'on' : '', onmousedown: e => { e.preventDefault(); go(r); } }, icon(r.icon), h('span.clip.grow', r.text), h('span.muted.small.clip', { style: 'max-width:40%' }, r.sub)))); };
  const go = r => r?.url ? api('open', { url: r.url }) : api('go', { text: r ? r.text : input.value });
  const input = h('input', { placeholder: `Search ${S.engine} or enter an address`, 'aria-label': 'Search', autocomplete: 'off', spellcheck: 'false',
    oninput: async () => { const q = input.value.trim(), id = ++seq; at = -1; if (!q) { rows = []; return paint(); } const d = await api('suggest', { text: q }); if (id !== seq) return; rows = [...d.pages.slice(0, 4).map(p => ({ icon: p.kind === 'bookmark' ? 'star' : 'history', text: p.title, url: p.url, sub: new URL(p.url).hostname })), ...d.words.map(w => ({ icon: 'search', text: w, sub: '' }))]; paint(); },
    onkeydown: e => { if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); if (rows.length) { at = (at + (e.key === 'ArrowDown' ? 1 : -1) + rows.length + (at < 0 && e.key === 'ArrowUp' ? 1 : 0)) % rows.length; paint(); } } else if (e.key === 'Enter' && input.value.trim()) { go(rows[at]); } else if (e.key === 'Escape') { rows = []; paint(); } },
    onblur: () => { rows = []; paint(); } });
  paint();
  return h('div.find', icon('search'), input, list);
}

function grid() {
  const wrap = h('div.grid', { class: editing ? 'editing' : '' });
  const layout = g('widgets').filter(w => WIDGETS[w.id]);
  const save = next => set('home.widgets', next).then(render);
  layout.forEach((w, i) => {
    const head = h('span', WIDGETS[w.id].name), box = h('div');
    const el = h('div.panel', { class: 'w' + w.w, draggable: editing }, h('h2', head), box);
    if (editing) {
      el.append(h('div.tools', ibtn('chevron-left', 'Move earlier', () => { if (i) { const a = [...layout]; [a[i - 1], a[i]] = [a[i], a[i - 1]]; save(a); } }), ibtn('maximize-2', 'Change width', () => save(layout.map((x, j) => j === i ? { ...x, w: { 1: 2, 2: 4, 4: 1 }[x.w] } : x))), ibtn('x', 'Remove', () => save(layout.filter((_, j) => j !== i)))));
      el.addEventListener('dragstart', e => { e.dataTransfer.setData('text', i); el.classList.add('drag'); });
      el.addEventListener('dragover', e => e.preventDefault());
      el.addEventListener('drop', e => { e.preventDefault(); const from = +e.dataTransfer.getData('text'), a = [...layout]; a.splice(i, 0, a.splice(from, 1)[0]); save(a); });
    }
    WIDGETS[w.id].draw(box, head); wrap.append(el); fit.observe(el);
  });
  return wrap;
}

// each card takes as many thin rows as it is tall, so the next one moves up into the gap beside a taller neighbour
const fit = new ResizeObserver(all => requestAnimationFrame(() => all.forEach(({ target: el }) => { el.style.gridRowEnd = `span ${Math.ceil((el.offsetHeight + 14) / 2)}`; })));

function backdrop() {
  const mode = g('background'); document.body.style.background = mode === 'plain' ? 'var(--page)' : '';
  if (mode === 'image') return h('div.photo', { style: `background-image:url(/_/home-image?${g('image')});--dim:${g('dim') / 100}` });
  if (mode === 'bing' && !S.private) { const p = h('div.photo', { style: `--dim:${g('dim') / 100}` }); api('bing').then(b => { p.style.backgroundImage = `url("${b.url}")`; document.querySelector('.credit')?.replaceChildren(b.credit); }).catch(() => p.remove()); return p; }
}

function render() {
  const clock = h('div.clock'), greet = h('div.greet');
  const tick = () => { const d = new Date(), t = d.getHours(); clock.textContent = d.toLocaleTimeString([], { hour: g('clock24') ? '2-digit' : 'numeric', minute: '2-digit', hour12: !g('clock24') }); greet.textContent = `Good ${t < 5 ? 'night' : t < 12 ? 'morning' : t < 17 ? 'afternoon' : 'evening'}${g('name') ? ', ' + g('name') : ''}. ${d.toLocaleDateString([], { weekday: 'long', day: 'numeric', month: 'long' })}`; };
  tick(); clearInterval(render.t); render.t = setInterval(tick, 1000);
  const photo = backdrop();
  if (S.private) return show(h('div.home', clock, h('div.greet', 'Private window'), search(), h('p.muted', { style: 'max-width:52ch;text-align:center' }, 'Pages you open here are not added to history, and cookies are deleted when the last private window closes. Your network and the sites you visit can still see you.')));
  const missing = Object.keys(WIDGETS).filter(id => !g('widgets').some(w => w.id === id));
  show(h('div.home', { class: photo ? 'onphoto' : '' }, photo, clock, greet, search(), grid(),
    editing && missing.length > 0 && h('div.row.wrap', { style: 'margin-top:18px;justify-content:center' }, missing.map(id => btn(WIDGETS[id].name, () => set('home.widgets', [...g('widgets'), { id, w: 1 }]).then(render), { icon: 'plus' }))),
    h('div.corner', photo && h('span.credit'), editing ? btn('Done', () => { editing = false; render(); }, { cls: 'main', icon: 'check' }) : ibtn('layout-grid', 'Edit widgets', () => { editing = true; render(); }), ibtn('palette', 'Change background', () => api('open', { url: 'khoj://settings/#home', new: true })))));
}
const load = async () => { S = await api('home'); render(); };
on('settings', k => { if (k.startsWith('home.') && !['home.widgets', 'home.links', 'home.city', 'home.league'].includes(k) || k === 'search.engine') load(); });
load();
