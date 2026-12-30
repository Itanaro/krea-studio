'use strict';
/* Костюм: одежда с картинки. Реф готовит и лору качает costume.py, одежду словами описывает Qwen3-VL.
   Общие функции (api, upload, toast, describeOnce, viewUrl…) — из studio.js. */
const COSTUME = (() => {
  const E = id => document.getElementById(id);
  const def = () => ({ on: true, crops: [], sel: 0, strength: 1 });
  let C = def(), save = () => {}, job = null, dlTimer = null, busy = false;
  const cur = () => C.crops[C.sel] || null;
  const urlOf = name => viewUrl({ filename: name.split('/').pop(), subfolder: name.split('/').slice(0, -1).join('/'), type: 'input' });
  const info = () => INFO.cost || {};
  const active = () => !!(C.on && cur() && info().ready && isTurbo(S.model));

  function show(c) {
    C = Object.assign(def(), c || {});
    if (!Array.isArray(C.crops)) C.crops = [];
    S.cost = C; draw();
  }
  function draw() {
    UI.sync();
    const inf = info(), c = cur();
    E('costCard').hidden = E('vAsCost').hidden = !inf.supported;
    E('costCard').classList.toggle('dim', !isTurbo(S.model));
    E('costOn').hidden = E('costClear').hidden = !c;
    E('costOn').classList.toggle('on', C.on);
    E('costGet').hidden = !!inf.ready;
    E('costMain').hidden = !inf.ready;
    drawDl();
    E('costImg').hidden = !c; E('costTxt').hidden = !!c && !busy; E('costOpts').hidden = !c;
    if (c) { const u = urlOf(c.name); if (E('costImg').getAttribute('src') !== u) E('costImg').src = u; }
    E('costTxt').textContent = busy ? 'Готовлю костюм…' : PAD.on ? 'Нажми и выбери картинку. Можно и перетащить' : 'Брось сюда картинку с костюмом, кликни или вставь Ctrl+V';
    const box = E('costCrops'); box.innerHTML = '';
    box.hidden = C.crops.length < 2;
    C.crops.forEach((x, i) => {
      const b = el('button', i === C.sel ? 'on' : '');
      b.title = x.kind === 'all' ? 'Картинка целиком: вместе с головой, для головных уборов. Может перейти и чужое лицо' : 'Без головы: переходит только одежда';
      const im = el('img'); im.src = urlOf(x.name); im.alt = ''; b.appendChild(im);
      if (x.kind === 'all') b.appendChild(el('span', null, 'вся'));
      b.onclick = () => { C.sel = i; draw(); save(); if (x.desc == null) describeCostume(); };
      box.appendChild(b);
    });
    const ta = E('costDesc');
    if (document.activeElement !== ta) ta.value = (c && c.desc) || '';
    ta.placeholder = job ? 'Смотрю на костюм…' : 'Одежда словами, по-английски: вещи, цвет, ткань, отделка';
    E('costRe').disabled = !!job; E('costRe').hidden = !INFO.has_describe;
    E('costStr').value = C.strength; E('costStrOut').textContent = (+C.strength).toFixed(2);
    E('costBody').classList.toggle('off', !C.on);
  }
  function drawDl() {
    const inf = info(), d = inf.dl || {}, work = d.state === 'work';
    E('costGetBtn').disabled = work;
    E('costGetBtn').textContent = work ? `Скачиваю… ${d.pct || 0} %` : `Скачать лору переодевания (${((inf.size_mb || 1143) / 1000).toFixed(1).replace('.', ',')} ГБ)`;
    E('costGetHint').textContent = d.state === 'error' ? 'Не скачалось: ' + d.error : 'Один раз, потом слот заработает.';
  }
  async function pollDl() {
    clearTimeout(dlTimer);
    try { INFO.cost = await api('/krea/api/cost/status'); } catch (e) { /* */ }
    if ((info().dl || {}).state === 'work') { drawDl(); dlTimer = setTimeout(pollDl, 1500); return; }
    draw();
    if (info().ready) toast('Лора переодевания на месте, слот «Костюм» готов');
  }
  async function set(blob, fname) {
    if (!info().ready) return toast('Сначала скачай лору переодевания, кнопка в слоте');
    if (busy) return;
    busy = true; draw();
    try {
      const name = await upload(blob, fname || 'cost_' + Date.now() + '.png');
      const r = await api('/krea/api/cost/prepare', { image: name });
      if (!(r.crops || []).length) throw new Error('пустая картинка');
      C.crops = r.crops; C.sel = 0; C.on = true;
    } catch (e) { toast('Костюм не загрузился: ' + e.message, 6000); }
    busy = false; draw(); save();
    if (cur() && cur().desc == null) describeCostume();
  }
  function describeCostume() {
    const c = cur(); if (!c || !INFO.has_describe) return null;
    const p = (async () => {
      for (let a = 0; a <= 2; a++) {
        try {
          const t = await describeOnce(c.name, a, { costume: true });
          if (/^A?\s*(I'm sorry|I can't|I cannot)/i.test(t)) throw new Error('пусто: отказ');
          if (job === p || c.desc == null) c.desc = t.slice(0, 900);
          return;
        } catch (e) {
          if (/пуст/.test(e.message) && a < 2) continue;
          jlog('описание костюма не вышло: ' + e.message, true);
          toast('Костюм словами не описался, впиши сама: так детали держатся лучше', 7000);
          return;
        }
      }
    })().finally(() => { if (job === p) job = null; draw(); save(); });
    job = p; draw();
    return p;
  }
  return {
    def, show, draw, set, active,
    order() { const c = cur(); return active() ? { name: c.name, strength: +C.strength, desc: c.desc || '' } : null; },
    from(m) { return m && m.name ? { on: true, crops: [{ name: m.name, kind: 'body', desc: m.desc || '' }], sel: 0, strength: m.strength || 1 } : Object.assign({}, C, { on: false }); },
    waiting() { return active() ? job : null; },
    chip(m) {
      const ch = el('span', 'chip charChip'), i = el('img');
      i.src = urlOf(m.name); i.alt = ''; i.onerror = () => i.remove();
      ch.append(i, 'костюм ' + (+m.strength).toFixed(2)); ch.title = m.desc || '';
      return ch;
    },
    init(onChange) {
      save = onChange;
      E('costOn').onclick = () => { C.on = !C.on; draw(); save(); };
      E('costClear').onclick = () => { C.crops = []; C.sel = 0; draw(); save(); };
      E('costDrop').onclick = () => E('costFile').click();
      E('costDrop').onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); E('costFile').click(); } };
      E('costFile').onchange = () => { const f = E('costFile').files[0]; if (f) set(f, f.name); E('costFile').value = ''; };
      dropZone(E('costCard'), set);
      E('costDesc').oninput = () => { if (cur()) { cur().desc = E('costDesc').value; save(); } };
      E('costRe').onclick = () => { E('costDesc').blur(); describeCostume(); };
      E('costStr').oninput = () => { C.strength = +E('costStr').value; E('costStrOut').textContent = C.strength.toFixed(2); save(); };
      E('costGetBtn').onclick = async () => {
        try { INFO.cost = await api('/krea/api/cost/download', {}); } catch (e) { return toast('Не вышло: ' + e.message, 6000); }
        pollDl();
      };
    },
    resume() { if ((info().dl || {}).state === 'work') pollDl(); },
  };
})();
