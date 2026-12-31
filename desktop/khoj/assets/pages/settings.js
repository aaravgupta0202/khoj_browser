import { aboutKhoj, lively, api, h, icon, btn, ibtn, show, sw, toast, attempt, form, confirmBox, searchBox, n, ago, title, on } from './khoj.js';
title('Settings');
let D, V;
const save = attempt(async (k, v) => { await api('set', { key: k, value: v }); V[k] = v; });
const row = (name, about, control, stack) => h('div.set', { class: stack ? 'stack' : '' }, h('div', h('div', name), about && h('div.muted.small', about)), control);
const toggle = (k, name, about) => row(name, about, sw(V[k], v => save(k, v), name));
const choice = (k, name, about, options, after) => row(name, about, h('select', { 'aria-label': name, onchange: async e => { const o = options[e.target.selectedIndex][0]; await save(k, o); after?.(o); } }, options.map(([v, l]) => h('option', { selected: v === V[k] }, l))));
const text = (k, name, about, placeholder, o = {}) => row(name, about, h('input.field', { value: V[k], placeholder, type: o.type || 'text', 'aria-label': name, style: `width:${o.w || 260}px`, onchange: e => save(k, e.target.value.trim()) }));
const range = (k, name, about, min, max, unit = '') => { const out = h('span.num.muted', { style: 'min-width:46px;text-align:right' }, V[k] + unit); return row(name, about, h('div.row', h('input', { type: 'range', min, max, value: V[k], 'aria-label': name, oninput: e => out.textContent = e.target.value + unit, onchange: e => save(k, +e.target.value) }), out)); };
const lines = (k, name, about, placeholder) => row(name, about, h('textarea', { rows: 4, placeholder, 'aria-label': name, spellcheck: 'false', onchange: e => save(k, Array.isArray(V[k]) ? e.target.value.split('\n').map(s => s.trim()).filter(Boolean) : e.target.value) }, Array.isArray(V[k]) ? V[k].join('\n') : V[k]), true);

const SECTIONS = {
  look: ['Appearance', 'palette', () => [
    row('Theme', 'Colours the window frame and accent.', h('div.swatches', D.presets.map(p => h('button.swatch', { type: 'button', 'aria-pressed': String(V['look.accent'] === p.accent && V['look.tint_a'] === p.a), onclick: async () => { await save('look.accent', p.accent); await save('look.tint_a', p.a); await save('look.tint_b', p.b); render(); } }, h('i', { style: `background:linear-gradient(135deg,${p.a},${p.b});--dot:${p.accent}` }), p.name))), true),
    choice('look.mode', 'Light or dark', '', [['system', 'Match system'], ['light', 'Light'], ['dark', 'Dark']]),
    row('Custom colours', 'Accent, then the two ends of the frame gradient.', h('div.row', ['look.accent', 'look.tint_a', 'look.tint_b'].map(k => h('input', { type: 'color', value: V[k], 'aria-label': k.split('.')[1], onchange: e => save(k, e.target.value) })))),
    range('look.tint_strength', 'Frame colour strength', '', 0, 100, '%'), range('look.radius', 'Corner rounding', '', 0, 24, ' px'),
    choice('look.density', 'Density', 'Height of tabs, rows and buttons.', [['compact', 'Compact'], ['cozy', 'Cozy'], ['roomy', 'Roomy']]),
    range('look.font_size', 'Interface text size', '', 11, 18, ' px'), toggle('look.motion', 'Animations'),
    toggle('look.system_titlebar', 'Use the system title bar', 'Takes effect after a restart.')]],
  layout: ['Layout', 'panels-top-left', () => [
    row('Tabs', '', h('div.layouts', [['vertical', 'v', 'Down the side'], ['horizontal', 'h', 'Along the top']].map(([v, c, l]) => h('button.layout', { type: 'button', 'aria-pressed': String(V['layout.tabs'] === v), onclick: () => save('layout.tabs', v).then(render) }, h('div.mini', { class: c }, h('i'), h('b')), l))), true),
    choice('layout.side', 'Sidebar position', '', [['left', 'Left'], ['right', 'Right']]), range('layout.tab_width', 'Tab column width', '', 160, 380, ' px'),
    toggle('layout.compact', 'Auto-hide the sidebar', 'It slides in when the pointer touches the window edge.'), toggle('layout.rail', 'Show the icon rail', 'Workspaces, web panels and tools.'),
    toggle('layout.bookmarks_bar', 'Show the bookmarks bar', 'Under the address bar, once you have saved a bookmark.'), choice('layout.new_tab', 'New tab opens', '', [['page', 'The new tab page'], ['palette', 'A search box over the current page']]),
    row('Toolbar buttons', 'Turn on the ones you use.', h('div.row.wrap', [['home', 'Home', 'house'], ['shield', 'Shield', 'shield'], ['reader', 'Reader', 'book-open-text'], ['translate', 'Translate', 'languages'], ['screenshot', 'Screenshot', 'camera'], ['split', 'Split', 'columns-2'], ['star', 'Bookmark', 'star'], ['downloads', 'Downloads', 'download'], ['history', 'History', 'history'], ['extensions', 'Extensions', 'puzzle'], ['notes', 'Notes', 'notebook-pen'], ['assistant', 'Assistant', 'sparkles'], ['palette', 'Commands', 'command']].map(([id, l, i], _, all) => h('button.btn', { type: 'button', 'aria-pressed': String(V['layout.toolbar'].includes(id)), onclick: () => { const s = new Set(V['layout.toolbar']); s.has(id) ? s.delete(id) : s.add(id); save('layout.toolbar', all.map(a => a[0]).filter(x => s.has(x))).then(render); } }, icon(i), l))), true),
    row('Web panels', 'Sites that open beside the page from the rail.', h('div', V.panels.map((p, i) => h('div.item', h('span.grow.clip', p.title, h('span.muted.small', '  ' + p.url)), i > 0 && ibtn('chevron-up', 'Move up', () => { const a = [...V.panels]; [a[i - 1], a[i]] = [a[i], a[i - 1]]; save('panels', a).then(render); }), ibtn('trash-2', 'Remove', () => save('panels', V.panels.filter((_, j) => j !== i)).then(render)))),
      h('div', { style: 'margin-top:10px' }, btn('Add panel', attempt(async () => { const f = await form('Add a web panel', [{ name: 'title', label: 'Name', required: true }, { name: 'url', label: 'Address', required: true }], 'Add'); if (!f) return; const url = /^https?:/.test(f.url) ? f.url : 'https://' + f.url; new URL(url); await save('panels', [...V.panels, { title: f.title, url, icon: '' }]); render(); }), { icon: 'plus' }))), true)]],
  home: ['Start and new tab', 'house', () => [
    choice('start.mode', 'When Khoj opens', '', [['restore', 'Continue where I left off'], ['newtab', 'Show the new tab page'], ['pages', 'Open specific pages']], render),
    V['start.mode'] === 'pages' && lines('start.pages', 'Pages to open', 'One address per line.', 'example.com'),
    text('home.name', 'Your name', 'Used in the greeting.', 'Optional'),
    choice('home.background', 'Background', 'The daily photo is downloaded from Bing.', [['tint', 'Theme colours'], ['bing', 'Daily photo'], ['image', 'My own picture'], ['plain', 'Plain']]),
    row('Your picture', '', btn('Choose picture', attempt(async () => { if (await api('pick_image')) load(); }), { icon: 'image' })), range('home.dim', 'Darken photos', '', 0, 80, '%'),
    toggle('home.clock24', '24-hour clock'), choice('home.units', 'Temperature', '', [['celsius', 'Celsius'], ['fahrenheit', 'Fahrenheit']]),
    lines('home.feeds', 'News feeds', 'RSS or Atom addresses, one per line.', 'https://example.com/rss.xml')]],
  search: ['Search', 'search', () => [
    choice('search.engine', 'Default search engine', '', V['search.engines'].map(e => [e.key, e.name])),
    toggle('search.suggest', 'Search suggestions', 'What you type in the address bar goes to DuckDuckGo for suggestions. Never sent from private windows.'),
    row('Search shortcuts', 'Type the keyword, a space, then your search. “yt lofi” searches YouTube.', h('div', V['search.engines'].map((e, i) => h('div.item', h('kbd', e.key), h('span.grow.clip', e.name, h('span.muted.small', '  ' + e.url)), e.key !== V['search.engine'] && ibtn('trash-2', 'Remove', () => save('search.engines', V['search.engines'].filter((_, j) => j !== i)).then(render)))),
      h('div', { style: 'margin-top:10px' }, btn('Add engine', attempt(async () => { const f = await form('Add a search engine', [{ name: 'name', label: 'Name', required: true }, { name: 'key', label: 'Keyword', required: true }, { name: 'url', label: 'Address with %s where the search goes', required: true, placeholder: 'https://example.com/?q=%s' }], 'Add'); if (!f) return; if (!/^https?:\/\/.*%s/.test(f.url)) throw Error('The address needs %s in it'); if (V['search.engines'].some(e => e.key === f.key)) throw Error('That keyword is taken'); await save('search.engines', [...V['search.engines'], f]); render(); }), { icon: 'plus' }))), true)]],
  privacy: ['Privacy and security', 'shield', () => [
    h('h3.sub', 'Ads and trackers'),
    toggle('privacy.shields', 'Block ads and trackers', D.shields.status === 'ready' ? `${n(D.shields.rules)} rules, updated ${ago(D.shields.updated)}.` : `Filter lists: ${D.shields.status}`),
    row('Filter lists', '', h('div', Object.entries(D.lists).map(([k, l]) => h('div.item', h('div.grow', l.name, h('div.muted.small', l.about)), sw(V['privacy.filters'].includes(k), on => save('privacy.filters', on ? [...V['privacy.filters'], k] : V['privacy.filters'].filter(x => x !== k)), l.name))), h('div', { style: 'margin-top:10px' }, btn('Update lists now', () => api('update_lists'), { icon: 'refresh-cw' }))), true),
    lines('privacy.lists_extra', 'Other filter lists', 'Addresses of lists in Adblock Plus or uBlock format, one per line.', 'https://example.com/filters.txt'),
    row('Block kinds of sites', 'Whole sites, from the HaGeZi lists. A warning page lets you continue.', h('div.row.wrap', Object.entries(D.categories).map(([k, l]) => h('button.btn', { type: 'button', 'aria-pressed': String(V['privacy.categories'].includes(k)), onclick: () => { const s = new Set(V['privacy.categories']); s.has(k) ? s.delete(k) : s.add(k); save('privacy.categories', [...s]).then(render); } }, l)))),
    lines('privacy.blocked_sites', 'Sites I never want to open', 'One address per line. Subdomains are included.', 'example.com'),
    lines('privacy.rules', 'My filter rules', 'Adblock Plus syntax, one per line.', '||example.com^\nexample.org##.banner'), toggle('privacy.cosmetic', 'Hide empty ad spaces'),
    h('h3.sub', 'Safety'),
    toggle('privacy.malware', 'Block dangerous sites', `${n(D.shields.malware)} addresses from HaGeZi's threat feed.`), toggle('privacy.https', 'HTTPS-only mode', 'Asks before opening a page over an unencrypted connection.'),
    h('h3.sub', 'Tracking'),
    toggle('privacy.third_party_cookies', 'Block third-party cookies'), toggle('privacy.strip_params', 'Remove tracking from links', 'Drops utm_, fbclid, gclid and similar tags from addresses.'),
    toggle('privacy.debounce', 'Skip redirect trackers', 'Goes straight to the page a link is really for, instead of through a click counter.'), toggle('privacy.cname', 'Uncover disguised trackers', 'Looks up whether a site\'s own subdomain is really a tracking company. Not used with encrypted DNS.'),
    h('h3.sub', 'This computer'),
    toggle('privacy.home_network', 'Protect this computer and home network', 'Stops public websites from reaching your router, printers and programs on this computer. Allow single sites from the lock icon.'),
    toggle('privacy.farble', 'Blur browser fingerprints', 'Slightly changes what sites read from graphics and sound, differently for every site.'),
    toggle('privacy.gpc', 'Ask sites not to sell or share my data', 'Sends the Global Privacy Control and Do Not Track signals.'), toggle('privacy.canvas', 'Block canvas reading', 'Stops a common fingerprinting method. Breaks some image editors.'),
    toggle('privacy.webrtc', 'Hide local addresses in calls', 'Limits WebRTC to your public network interface. Restart to apply everywhere.'),
    choice('privacy.dns', 'Encrypted DNS', 'Hides the sites you look up from your network. Takes effect after a restart.', [['', 'Use system DNS'], ['https://cloudflare-dns.com/dns-query', 'Cloudflare'], ['https://dns.quad9.net/dns-query', 'Quad9'], ['https://dns.google/dns-query', 'Google'], ['https://dns.adguard-dns.com/dns-query', 'AdGuard']]),
    h('h3.sub', 'History and passwords'),
    toggle('privacy.history', 'Remember browsing history'),
    row('Clear when Khoj closes', '', h('div.row.wrap', [['history', 'History'], ['cookies', 'Cookies'], ['cache', 'Cache'], ['downloads', 'Download list']].map(([k, l]) => h('button.btn', { type: 'button', 'aria-pressed': String(V['privacy.clear_on_exit'].includes(k)), onclick: () => { const s = new Set(V['privacy.clear_on_exit']); s.has(k) ? s.delete(k) : s.add(k); save('privacy.clear_on_exit', [...s]).then(render); } }, l))), true),
    toggle('passwords.offer', 'Offer to save passwords'), toggle('passwords.autofill', 'Fill in saved passwords'),
    h('div.row.wrap', { style: 'padding-top:14px' }, ['privacy:Privacy report', 'security:Security check', 'passwords:Passwords'].map(x => x.split(':')).map(([p, l]) => btn(l, () => api('run', { command: p }))))]],
  web: ['Web pages', 'globe', () => [
    choice('web.zoom', 'Default zoom', '', [50, 75, 80, 90, 100, 110, 125, 150, 175, 200].map(z => [z, z + '%'])), toggle('web.force_dark', 'Dark mode for every site', 'Recolours pages that have no dark theme. Each site can be set separately from its lock icon.'),
    toggle('web.javascript', 'JavaScript', 'Most sites stop working without it.'), toggle('web.popups', 'Let sites open windows by themselves'), toggle('web.autoplay', 'Let video and sound start by themselves'),
    toggle('web.edge', 'Play video and music sites with the Windows engine', 'YouTube, Spotify, Netflix and similar sites need formats that Khoj’s own engine lacks, so they run in Edge WebView2, a part of Windows. Ads and trackers are blocked there too. Fingerprint blurring, encrypted DNS and extensions do not reach it.'),
    toggle('web.pdf', 'Open PDFs in Khoj'), toggle('web.gestures', 'Mouse gestures', 'Hold the right button and drag: left goes back, right goes forward, up reloads, down opens a tab, down then right closes it.'), text('web.language', 'Preferred languages', 'Sent to sites, most wanted first.', 'en-IN,en,hi'), text('web.user_agent', 'User agent', 'Leave empty for the real one.', 'Default')]],
  downloads: ['Downloads', 'download', () => [row('Folder', V['downloads.dir'], btn('Change', attempt(async () => { if (await api('pick_folder')) load(); }))), toggle('downloads.ask', 'Ask where to save each file')]],
  ai: ['Assistant', 'sparkles', () => {
    const kind = V['ai.provider'], p = D.providers[kind], files = kind === 'local', models = h('div', V['ai.model'] ? h('span.muted', 'Loading…') : ''), note = h('div.small', { role: 'status' });
    const pickList = m => models.replaceChildren(h('select', { 'aria-label': 'Model', onchange: e => save('ai.model', e.target.value) }, !m.some(x => x.id === V['ai.model']) && h('option', { value: V['ai.model'] }, V['ai.model'] || 'Choose a model'), m.map(x => h('option', { value: x.id, selected: x.id === V['ai.model'] }, x.name + (x.size ? `  (${(x.size / 1e9).toFixed(1)} GB)` : '')))));
    const list = async () => { note.className = 'small muted'; note.textContent = 'Connecting…'; try { const m = await api('ai_models'); if (!m.length) throw Error(files ? 'The folder is not there. If it is on a USB drive, plug it in' : 'It works, but that server has no models yet'); pickList(m); note.className = 'small good'; note.textContent = files ? `${m.length} models ready` : `Connected, ${m.length} models`; } catch (e) { models.replaceChildren(V['ai.model'] || ''); note.className = 'small bad'; note.textContent = e.message; } };
    const use = (method, args, busyText) => async () => { note.className = 'small muted'; note.textContent = busyText; try { if (await api(method, args)) { toast('Assistant ready'); await load(); } else note.textContent = ''; } catch (e) { note.className = 'small bad'; note.textContent = e.message; } };
    const look = async () => { note.className = 'small muted'; note.textContent = 'Looking on this computer and its drives…'; const f = await api('ai_look'); if (!f) { note.textContent = 'No model files found. Choose their folder yourself.'; return; } note.textContent = ''; if (await confirmBox('Use these models?', `Found models in ${f}. Khoj will run the llama.cpp program stored with them. Only continue if the drive is yours.`, 'Use them')) use('ai_use', { folder: f }, 'Checking the models…')(); };
    if (files ? V['ai.folder'] : !p?.key || D.ai_key || kind === 'custom' && V['ai.base']) list();
    return [
      row('Where the assistant runs', p?.about, h('select', { 'aria-label': 'Where the assistant runs', onchange: async e => { await api('ai_provider', { value: e.target.value }); load(); } }, [['On this computer', ['local', 'ollama', 'lmstudio']], ['With an API key', ['openai', 'gemini', 'openrouter', 'custom']]].map(([l, ks]) => h('optgroup', { label: l }, ks.map(k => h('option', { value: k, selected: k === kind }, D.providers[k].name)))))),
      files && row('Model folder', V['ai.folder'] || 'A folder with .gguf files, and llama.cpp in it or next to it.', h('div.row', btn('Find for me', look, { cls: V['ai.folder'] ? '' : 'main', icon: 'search' }), btn('Choose folder', use('ai_setup', { pick: true }, 'Checking the models…')))),
      !files && text('ai.base', 'Server address', '', 'https://…/v1', { w: 320 }),
      p?.key && row('API key', D.ai_key ? 'Saved, encrypted on this computer.' : 'Will be stored encrypted on this computer.', h('input.field', { type: 'password', autocomplete: 'off', style: 'width:260px', 'aria-label': 'API key', placeholder: D.ai_key ? 'Replace key' : 'Paste key', onchange: attempt(async e => { await api('set_ai_key', { value: e.target.value }); toast(e.target.value.trim() ? 'Key saved' : 'Key removed'); load(); }) })),
      row('Model', note, h('div.row', models, !files && btn('Test connection', list))),
      files && choice('ai.context', 'Memory for long chats and pages', 'How much it can read at once. More needs more graphics memory and can be slower.', [[4096, 'Small'], [8192, 'Normal'], [16384, 'Large']]),
      files && toggle('ai.think', 'Think before answering', 'Better at hard questions, but slower. Not every model can.'),
      lines('ai.prompt', 'Instructions', 'Sent at the start of every chat.')].filter(Boolean); }],
  perf: ['Performance', 'activity', () => [choice('perf.saver', 'Memory saver', 'Puts tabs you are not using to sleep, sooner when this computer runs low on memory. They reload when you return. Tabs with sound, calls or unsent text stay awake.', [['balanced', 'Balanced: after 30 minutes'], ['max', 'Strong: after 5 minutes'], ['off', 'Off: keep every tab awake']]), choice('tabs.archive_hours', 'Close unused tabs', 'Pinned, grouped and playing tabs stay. Closed ones can be reopened.', [[0, 'Never'], [12, 'After 12 hours'], [24, 'After a day'], [168, 'After a week'], [720, 'After 30 days']]), choice('perf.cache_mb', 'Disk cache limit', '', [[128, '128 MB'], [256, '256 MB'], [512, '512 MB'], [1024, '1 GB'], [2048, '2 GB']]), h('div.row', { style: 'padding-top:14px' }, btn('Task manager', () => api('run', { command: 'tasks' })), btn('Engine flags', () => api('run', { command: 'flags' })))]],
  keys: ['Shortcuts', 'command', () => [h('p.muted.small', { style: 'padding:8px 0' }, 'Select a shortcut, then press the new keys. Backspace removes it.'), D.commands.map(c => {
    const b = h('button.btn', { type: 'button', style: 'min-width:130px', 'aria-label': `Shortcut for ${c.title}` }, c.key || 'None');
    b.onclick = () => { b.textContent = 'Press keys…'; b.onblur = () => b.textContent = c.key || 'None'; b.onkeydown = async e => {
      e.preventDefault(); if (['Control', 'Shift', 'Alt', 'Meta'].includes(e.key)) return; let key = '';
      if (e.key === 'Escape') { b.onkeydown = null; return b.blur(); }
      if (e.key !== 'Backspace') { const names = { ' ': 'Space', ArrowLeft: 'Left', ArrowRight: 'Right', ArrowUp: 'Up', ArrowDown: 'Down', Delete: 'Del', PageUp: 'PgUp', PageDown: 'PgDown' }; const k = /^Key[A-Z]$|^Digit\d$/.test(e.code) ? e.code.slice(-1) : names[e.key] || (e.key.length === 1 ? e.key.toUpperCase() : e.key); key = [e.ctrlKey && 'Ctrl', e.altKey && 'Alt', e.shiftKey && 'Shift', e.metaKey && 'Meta', k].filter(Boolean).join('+'); if (!e.ctrlKey && !e.altKey && !e.metaKey && !/^F\d+$/.test(k)) return toast('Include Ctrl or Alt'); }
      b.onkeydown = null; try { const keys = { ...V.keys, [c.id]: key }; if (key === c.default) delete keys[c.id]; await api('set', { key: 'keys', value: keys }); V.keys = keys; c.key = key; } catch (x) { toast(x.message); } b.blur(); b.textContent = c.key || 'None'; }; };
    return row(c.title, '', b); }), h('div', { style: 'padding-top:14px' }, btn('Restore default shortcuts', () => save('keys', {}).then(load)))]],
  about: ['About and data', 'info', () => { const box = h('div'), who = h('div', aboutKhoj()); api('about').then(a => { who.replaceChildren(aboutKhoj(a.version)); box.replaceChildren(...[['Khoj', a.version], ['Engine', `Chromium ${a.chromium}, security fixes to ${a.patched}`], ['Qt', a.qt], ['Python', a.python], ['System', a.os], ['Profile folder', a.data]].map(([k, v]) => h('div.item', h('span', { style: 'width:130px' }, k), h('span.muted.grow', { style: 'overflow-wrap:anywhere;user-select:text' }, v)))); });
    return [who, row('Make Khoj the default browser', 'Opens your system settings.', btn('Open', () => api('default_browser'))), row('Import bookmarks and data', '', btn('Import', () => api('run', { command: 'welcome' }))), row('Settings file', 'Passwords and API keys are never included.', h('div.row', btn('Export', () => api('export_settings')), btn('Import', attempt(async () => { if (await api('import_settings')) load(); })))),
      row('Reset settings', 'Bookmarks, history and passwords stay.', btn('Reset', async () => { if (await confirmBox('Reset all settings?', 'Themes, layout, shortcuts and privacy choices go back to their defaults.', 'Reset')) { await api('reset'); load(); } }, { cls: 'danger' })), h('div', { style: 'margin-top:20px' }, box)]; }],
};
let query = '', section = location.hash.slice(1);
function render() {
  if (!SECTIONS[section]) section = 'look';
  const nav = h('nav', { 'aria-label': 'Settings sections' }, h('h1', 'Settings'), search, Object.entries(SECTIONS).map(([id, [l, i]]) => h('a', { href: '#' + id, class: !query && id === section ? 'on' : '' }, icon(i), l)));
  let body;
  if (query) {
    const q = query.toLowerCase();
    body = Object.values(SECTIONS).map(([l, , draw]) => { const hits = draw().flat().filter(e => e?.classList?.contains('set') && e.textContent.toLowerCase().includes(q)); return hits.length && h('section', h('h2', l), hits); }).filter(Boolean);
    if (!body.length) body = [h('div.empty', h('b', 'No settings match'), `Nothing here mentions “${query}”.`)];
  } else body = [h('section', h('h2', SECTIONS[section][0]), SECTIONS[section][2]())];
  const y = scrollY, focus = document.activeElement?.type === 'search';
  show(h('div.settings', nav, h('div', D.restart && h('div.item', { style: 'margin-bottom:16px' }, icon('refresh-cw'), h('span.grow', 'Restart Khoj to finish applying your changes.'), btn('Restart now', () => api('restart'), { cls: 'main' })), body)));
  scrollTo(0, y); if (focus) search.querySelector('input').focus();
}
const search = searchBox('Search settings', q => { query = q.trim(); render(); }); search.style.margin = '0 0 10px';
addEventListener('hashchange', () => { section = location.hash.slice(1); lively(); query = ''; search.querySelector('input').value = ''; render(); scrollTo(0, 0); });
const load = async () => { D = await api('settings'); V = D.values; render(); };
on('settings', async k => { if (!document.hasFocus() || ['layout.tabs', 'layout.compact', 'layout.bookmarks_bar', 'flags', 'privacy.dns', 'privacy.webrtc', 'look.system_titlebar'].includes(k)) load(); });
load();
