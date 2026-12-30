'use strict';
/* Набросок -> черновик: скетч или фотобаш, композиция остаётся. Как это устроено — в sketch.py.
   Общие функции (api, upload, toast, describe, viewUrl…) — из studio.js. */
const SKETCH = (() => {
  const E = id => document.getElementById(id);
  const def = () => ({ on: true, name: '', w: 0, h: 0, kind: 'color', free: 0.5 });
  const ASK = 'This is a rough sketch for a future picture. Write a prompt for an image generator that would paint the finished picture. ' +
    'Use 3 to 5 plain English sentences: who is in the frame and what they wear, what they are doing and their pose, where they are, where the light comes from, the mood. ' +
    'Never mention the sketch, the lines or the art style. Output only the prompt.';
  let K = def(), save = () => {}, refresh = () => {}, dlTimer = null, busy = false;
  const info = () => INFO.sketch || {};
  const active = () => !!(K.on && K.name && info().supported);
  const urlOf = name => viewUrl({ filename: name.split('/').pop(), subfolder: name.split('/').slice(0, -1).join('/'), type: 'input' });
  const needLora = () => K.kind === 'lines' && isTurbo(S.model) && !info().ready;

  function show(k) { K = Object.assign(def(), k || {}); S.sketch = K; draw(); }
  function word() { return K.free < 0.2 ? 'почти как на наброске' : K.free < 0.45 ? 'держится близко' : K.free < 0.7 ? 'композиция та же, детали свои' : 'только общая раскладка'; }
  function draw() {
    UI.sync();
    const has = !!K.name;
    E('skCard').hidden = !info().supported;
    E('skOn').hidden = E('skClear').hidden = E('skOpts').hidden = E('skImg').hidden = !has;
    E('skOn').classList.toggle('on', K.on); E('skOpts').classList.toggle('off', !K.on);
    E('skTxt').hidden = has && !busy;
    E('skTxt').textContent = busy ? 'Загружаю…' : PAD.on ? 'Нажми и выбери картинку. Можно и перетащить' : 'Брось сюда скетч или фотобаш, кликни или вставь Ctrl+V';
    if (has) { const u = urlOf(K.name); if (E('skImg').getAttribute('src') !== u) E('skImg').src = u; }
    segSet('skKind', K.kind);
    E('skFree').value = K.free; E('skFreeOut').textContent = Math.round(K.free * 100) + '%'; E('skWord').textContent = word();
    E('skAsk').hidden = !INFO.has_describe;
    E('skGet').hidden = !needLora(); drawDl();
  }
  function drawDl() {
    const d = info().dl || {}, work = d.state === 'work';
    E('skGetBtn').disabled = work;
    E('skGetBtn').textContent = work ? `Скачиваю… ${d.pct || 0} %` : `Скачать лору линий (${info().size_mb || 457} МБ)`;
    E('skGetHint').textContent = d.state === 'error' ? 'Не скачалось: ' + d.error : 'Один раз. Без неё рисунок линиями держится заметно хуже.';
  }
  async function pollDl() {
    clearTimeout(dlTimer);
    try { INFO.sketch = await api('/krea/api/sketch/status'); } catch (e) { /* */ }
    if ((info().dl || {}).state === 'work') { drawDl(); dlTimer = setTimeout(pollDl, 1000); return; }
    draw(); if (info().ready) toast('Лора линий на месте');
  }
  function changed() { draw(); refresh(); save(); }
  async function set(blob, fname) {
    if (busy) return;
    busy = true; draw();
    try {
      const name = await upload(blob, fname || 'sketch_' + Date.now() + '.png');
      const r = await api('/krea/api/sketch/look', { image: name });
      Object.assign(K, { name, w: r.w, h: r.h, kind: r.kind, on: true });
      S.format = 'ref'; segSet('format', 'ref');
    } catch (e) { toast('Набросок не загрузился: ' + e.message, 6000); }
    busy = false; changed();
  }
  return {
    show, draw, set, active,
    size() { return active() && K.w ? K : null; },
    order() { return active() ? { name: K.name, kind: K.kind, free: +K.free } : null; },
    /** из настроек готовой картинки; размер нужен для «как набросок» */
    from(m) {
      if (!m || !m.name) return Object.assign({}, K, { on: false });
      const k = Object.assign(def(), { name: m.name, kind: m.kind, free: m.free });
      if (m.name === K.name) { k.w = K.w; k.h = K.h; }
      else imgSize(urlOf(m.name)).then(([w, h]) => { if (K === k) { k.w = w; k.h = h; refresh(); save(); } });
      return k;
    },
    chip(m) { return 'набросок: ' + (m.kind === 'lines' ? 'линии ' : 'цвет ') + Math.round(m.free * 100) + '%'; },
    resume() { if ((info().dl || {}).state === 'work') pollDl(); },
    init(onChange, onRefresh) {
      save = onChange; refresh = onRefresh;
      E('skOn').onclick = () => { K.on = !K.on; changed(); };
      E('skClear').onclick = () => { K.name = ''; K.w = K.h = 0; changed(); };
      E('skDrop').onclick = () => E('skFile').click();
      E('skDrop').onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); E('skFile').click(); } };
      E('skFile').onchange = () => { const f = E('skFile').files[0]; if (f) set(f, f.name); E('skFile').value = ''; };
      dropZone(E('skCard'), set);
      segOn('skKind', v => { K.kind = v; changed(); });
      E('skFree').oninput = () => { K.free = +E('skFree').value; draw(); save(); };
      E('skAsk').onclick = () => K.name && describe(K.name, E('skAsk'), { ask: ASK });
      E('skGetBtn').onclick = async () => {
        try { INFO.sketch = await api('/krea/api/sketch/download', {}); } catch (e) { return toast('Не вышло: ' + e.message, 6000); }
        pollDl();
      };
    },
  };
})();
