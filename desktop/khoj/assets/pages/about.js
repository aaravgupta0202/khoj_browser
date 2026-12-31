import { aboutKhoj, api, h, show, title } from './khoj.js';
title('About Khoj');
const THANKS = [['Chromium and Qt WebEngine', 'The engine behind most pages'], ['Microsoft Edge WebView2', 'The Windows engine, for video and music sites'], ['EasyList, uBlock Origin and Brave', 'Filter lists, and the engine that applies them'],
  ['HaGeZi', 'The list of dangerous sites'], ['Lucide', 'Icons'], ['Mozilla Readability', 'Reader view'], ['llama.cpp', 'Runs local AI models']];
api('about').then(a => show(h('div.page', { style: 'max-width:680px' }, h('header', h('h1', 'About Khoj')), h('section', aboutKhoj(a.version)),
  h('section', h('h2', 'Built with'), h('div.list', THANKS.map(([k, v]) => h('div.item', h('span', { style: 'width:240px' }, k), h('span.muted.grow', v))))),
  h('section', h('h2', 'This copy'), h('div.list', [['Khoj', a.version], ['Engine', `Chromium ${a.chromium}, security fixes to ${a.patched}`], ['Qt', a.qt], ['System', a.os]].map(([k, v]) => h('div.item', h('span', { style: 'width:240px' }, k), h('span.muted.grow', { style: 'user-select:text' }, v))))))));
