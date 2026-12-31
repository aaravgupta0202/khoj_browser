// Runs in the page before its own scripts. Adds small random changes, fixed for each site until Khoj restarts,
// to the readings that fingerprinting scripts combine into an ID. Same idea as Brave's "farbling".
(() => {
  const SEED = '__SEED__', OFF = __OFF__;
  const top = location.ancestorOrigins?.length ? location.ancestorOrigins[location.ancestorOrigins.length - 1] : location.origin;
  let host = ''; try { host = new URL(top).hostname; } catch { return; }
  if (!/^https?:$/.test(location.protocol) || OFF.includes(host.replace(/^www\./, ''))) return;
  let h = 2166136261;
  for (const c of SEED + host.split('.').slice(-2).join('.')) h = Math.imul(h ^ c.charCodeAt(0), 16777619) >>> 0;
  const rand = n => { let t = (h + Math.imul(n, 0x6D2B79F5)) >>> 0; t = Math.imul(t ^ t >>> 15, t | 1); t ^= t + Math.imul(t ^ t >>> 7, t | 61); return ((t ^ t >>> 14) >>> 0) / 4294967296; };
  const wrap = (obj, name, fn) => { const real = obj?.[name]; if (typeof real === 'function') Object.defineProperty(obj, name, { value: new Proxy(real, { apply: fn }), writable: true, configurable: true, enumerable: true }); };
  const getter = (obj, name, fn) => { const d = obj && Object.getOwnPropertyDescriptor(obj, name); if (d?.get) Object.defineProperty(obj, name, { ...d, get: new Proxy(d.get, { apply: (g, self, a) => fn(Reflect.apply(g, self, a)) }) }); };

  // flip the lowest bit of a few colour values: invisible, but it changes every hash of the picture
  const noise = data => {
    const step = 97 + Math.floor(rand(1) * 60), look = data.length > 1e6 ? 8 : step;      // big pictures: do not read every value
    for (let i = Math.floor(rand(2) * 40); i < data.length; i += step)
      for (let k = i, end = Math.min(i + look, data.length); k < end; k++) if (k % 4 !== 3 && data[k] > 0 && data[k] < 255) { data[k] ^= 1; break; }
    return data;
  };
  const realGet = CanvasRenderingContext2D.prototype.getImageData, realPut = CanvasRenderingContext2D.prototype.putImageData, realDraw = CanvasRenderingContext2D.prototype.drawImage;
  const copy = canvas => {
    if (!canvas.width || !canvas.height || canvas.width * canvas.height > 4e6) return canvas;
    const c = document.createElement('canvas'); c.width = canvas.width; c.height = canvas.height;
    const x = c.getContext('2d', { willReadFrequently: true }); realDraw.call(x, canvas, 0, 0);
    const d = realGet.call(x, 0, 0, c.width, c.height); noise(d.data); realPut.call(x, d, 0, 0); return c;
  };
  const read = (f, self, a) => { let c = self; try { c = copy(self); } catch { /* tainted canvas: let the real call throw */ } return Reflect.apply(f, c, a); };
  wrap(HTMLCanvasElement.prototype, 'toDataURL', read);
  wrap(HTMLCanvasElement.prototype, 'toBlob', read);
  for (const C of [CanvasRenderingContext2D, self.OffscreenCanvasRenderingContext2D]) wrap(C?.prototype, 'getImageData', (f, s, a) => { const d = Reflect.apply(f, s, a); noise(d.data); return d; });

  for (const G of [self.WebGLRenderingContext, self.WebGL2RenderingContext]) {
    wrap(G?.prototype, 'readPixels', (f, s, a) => { const r = Reflect.apply(f, s, a); if (a[6] instanceof Uint8Array) noise(a[6]); return r; });
    wrap(G?.prototype, 'getParameter', (f, s, a) => { const v = Reflect.apply(f, s, a);      // graphics card name, down to its maker
      return a[0] === 37446 && typeof v === 'string' ? (/NVIDIA|Intel|AMD|Apple|Qualcomm/i.exec(v)?.[0] || 'Generic') + ' GPU' : v; });
  }
  const scale = 1 + (rand(3) - .5) * 2e-4, seen = new WeakSet();
  const bend = d => { if (!seen.has(d.buffer)) { seen.add(d.buffer); for (let i = 0; i < d.length; i += 50) d[i] *= scale; } return d; };
  // only rendered-offline audio is touched, which is how fingerprints are taken; music and calls are left alone
  wrap(self.OfflineAudioContext?.prototype, 'startRendering', async (f, s, a) => { const b = await Reflect.apply(f, s, a); for (let c = 0; c < b.numberOfChannels; c++) bend(b.getChannelData(c)); return b; });

  getter(Navigator.prototype, 'hardwareConcurrency', n => Math.max(2, Math.min(n, 2 + 2 * Math.floor(rand(5) * 4))));
  getter(Navigator.prototype, 'deviceMemory', n => Math.min(n, [2, 4, 8][Math.floor(rand(6) * 3)]));
})();
