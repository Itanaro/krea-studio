'use strict';
/* Персонаж: сходство героя по картинке. Лицо вырезает и лору качает character.py, описание лица пишет Qwen3-VL.
   Общие функции (api, upload, toast, describeOnce, viewUrl…) — из studio.js. */
const CHARACTER = (() => {
  const E = id => document.getElementById(id);
  const def = () => ({ on: true, crops: [], sel: 0, strength: 1 });
  let C = def(), save = () => {}, job = null, dlTimer = null, busy = false;
  const cur = () => C.crops[C.sel] || null;
  const urlOf = name => viewUrl({ filename: name.split('/').pop(), subfolder: name.split('/').slice(0, -1).join('/'), type: 'input' });
  const info = () => INFO.char || {};
  const active = () => !!(C.on && cur() && info().ready && isTurbo(S.model));

  function show(c) {
    C = Object.assign(def(), c || {});
    if (!Array.isArray(C.crops)) C.crops = [];
    S.char = C; draw();
  }
  function draw() {
    const inf = info(), c = cur();
    E('charCard').hidden = !inf.supported;
    E('charCard').classList.toggle('dim', !isTurbo(S.model));
    E('charOn').hidden = E('charClear').hidden = !c;
    E('charOn').classList.toggle('on', C.on);
    E('charGet').hidden = !!inf.ready;
    E('charMain').hidden = !inf.ready;
    drawDl();
    E('charImg').hidden = !c; E('charTxt').hidden = !!c && !busy; E('charOpts').hidden = !c;
    if (c) { const u = urlOf(c.name); if (E('charImg').getAttribute('src') !== u) E('charImg').src = u; }
    E('charTxt').textContent = busy ? 'Ищу лицо…' : 'Перетащи ассет или картинку с героем, кликни или вставь Ctrl+V (сначала кликни сюда)';
    const box = E('charFaces'); box.innerHTML = '';
    box.hidden = C.crops.length < 2;
    C.crops.forEach((x, i) => {
      const b = el('button', i === C.sel ? 'on' : ''); b.title = x.kind === 'all' ? 'Картинка целиком: перейдёт и одежда, но черты лица слабее' : 'Взять это лицо';
      const im = el('img'); im.src = urlOf(x.name); im.alt = ''; b.appendChild(im);
      if (x.kind === 'all') b.appendChild(el('span', null, 'вся'));
      b.onclick = () => { C.sel = i; draw(); save(); if (x.desc == null) describeFace(); };
      box.appendChild(b);
    });
    const ta = E('charDesc');
    if (document.activeElement !== ta) ta.value = (c && c.desc) || '';
    ta.placeholder = job ? 'Смотрю на лицо…' : 'Лицо словами, по-английски: кожа, глаза, губы, волосы';
    E('charRe').disabled = !!job; E('charRe').hidden = !INFO.has_describe;
    E('charStr').value = C.strength; E('charStrOut').textContent = (+C.strength).toFixed(2);
    E('charBody').classList.toggle('off', !C.on);
    // с персонажем скелет не работает: позу держит глубина
    const a = active();
    for (const b of E('control').querySelectorAll('button')) if (b.dataset.v !== 'depth') b.disabled = a;
    segSet('control', a ? 'depth' : S.control);
  }
  function drawDl() {
    const inf = info(), d = inf.dl || {}, work = d.state === 'work';
    E('charGetBtn').disabled = work;
    E('charGetBtn').textContent = work ? `Скачиваю… ${d.pct || 0} %` : `⬇ Скачать лору сходства (${inf.size_mb || 229} МБ)`;
    E('charGetHint').textContent = d.state === 'error' ? 'Не скачалось: ' + d.error : 'Один раз, потом слот заработает.';
  }
  async function pollDl() {
    clearTimeout(dlTimer);
    try { INFO.char = await api('/krea/api/char/status'); } catch (e) { /* */ }
    const st = (info().dl || {}).state;
    if (st === 'work') { drawDl(); dlTimer = setTimeout(pollDl, 1000); return; }
    draw();
    if (info().ready) toast('Лора сходства на месте, слот «Персонаж» готов');
  }
  async function set(blob, fname) {
    if (!info().ready) return toast('Сначала скачай лору сходства, кнопка в слоте');
    if (busy) return;
    busy = true; draw();
    try {
      const name = await upload(blob, fname || 'char_' + Date.now() + '.png');
      const r = await api('/krea/api/char/faces', { image: name });
      const crops = r.crops || [];
      if (!crops.length) throw new Error('пустая картинка');
      C.crops = crops; C.sel = 0; C.on = true;
      if (crops[0].kind === 'all') toast('Лица не нашла, беру картинку целиком. Лучше дай портрет покрупнее.', 6000);
    } catch (e) { toast('Персонаж не загрузился: ' + e.message, 6000); }
    busy = false; draw(); save();
    if (cur() && cur().desc == null) describeFace();
  }
  // «украшений в волосах нет» Krea читает как «украшения» — такие хвосты убираем
  const tidy = t => t.replace(/,?\s*(adorned |styled )?(with no|without any|without|and no)( visible| hair)* (ornaments?|accessories|adornments?)/gi, '').slice(0, 900);
  function describeFace() {
    const c = cur(); if (!c || !INFO.has_describe) return null;
    const p = (async () => {
      for (let a = 0; a <= 2; a++) {
        try {
          const t = await describeOnce(c.name, a, { face: true });
          if (/^A?\s*(I'm sorry|I can't|I cannot)/i.test(t)) throw new Error('пусто: отказ');
          if (job === p || c.desc == null) c.desc = tidy(t);
          return;
        } catch (e) {
          if (/пуст/.test(e.message) && a < 2) continue;
          jlog('описание лица не вышло: ' + e.message, true);
          toast('Лицо словами не описалось, впиши сама: без него черты уплывают', 7000);
          return;
        }
      }
    })().finally(() => { if (job === p) job = null; draw(); save(); });
    job = p; draw();
    return p;
  }
  return {
    def, show, draw, set, active,
    /** что уходит в заказ */
    order() { const c = cur(); return active() ? { name: c.name, strength: +C.strength, desc: c.desc || '' } : null; },
    /** из настроек готовой картинки */
    from(m) { return m && m.name ? { on: true, crops: [{ name: m.name, kind: 'face', desc: m.desc || '' }], sel: 0, strength: m.strength || 1 } : Object.assign({}, C, { on: false }); },
    /** описание ещё пишется — «Нарисовать» его дождётся */
    waiting() { return active() ? job : null; },
    init(onChange) {
      save = onChange;
      E('charOn').onclick = () => { C.on = !C.on; draw(); save(); };
      E('charClear').onclick = () => { C.crops = []; C.sel = 0; draw(); save(); };
      E('charDrop').onclick = () => E('charFile').click();
      E('charDrop').onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); E('charFile').click(); } };
      E('charFile').onchange = () => { const f = E('charFile').files[0]; if (f) set(f, f.name); E('charFile').value = ''; };
      dropZone(E('charCard'), set);
      E('charDesc').oninput = () => { if (cur()) { cur().desc = E('charDesc').value; save(); } };
      E('charRe').onclick = () => { E('charDesc').blur(); describeFace(); };
      E('charStr').oninput = () => { C.strength = +E('charStr').value; E('charStrOut').textContent = C.strength.toFixed(2); save(); };
      E('charGetBtn').onclick = async () => {
        try { INFO.char = await api('/krea/api/char/download', {}); } catch (e) { return toast('Не вышло: ' + e.message, 6000); }
        pollDl();
      };
    },
    resume() { if ((info().dl || {}).state === 'work') pollDl(); },
  };
})();
