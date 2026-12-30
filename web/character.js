'use strict';
/* Персонажи: сходство одного или двоих героев по картинкам. Лицо вырезает и лору качает character.py, описание лица пишет
   Qwen3-VL, а кому какая часть кадра — cast.py. Общие функции (api, upload, toast, describeOnce, viewUrl…) — из studio.js. */
const CHARACTER = (() => {
  const E = id => document.getElementById(id);
  const SEATS = () => [[0.3, 0.35], [0.7, 0.35]];
  const def = () => ({ on: true, crops: [], sel: 0, strength: 1, two: { open: false, crops: [], sel: 0 }, points: SEATS(), seatRef: '' });
  let C = def(), save = () => {}, dlTimer = null, dropSlot = null;
  const jobs = [null, null], busy = [false, false], pics = {};
  const N = i => i ? '2' : '';                       // id второго слота — с двойкой на конце
  const H = i => i ? C.two : C;                      // герой слота
  const cur = i => H(i || 0).crops[H(i || 0).sel] || null;
  const urlOf = name => viewUrl({ filename: name.split('/').pop(), subfolder: name.split('/').slice(0, -1).join('/'), type: 'input' });
  const info = () => INFO.char || {};
  const active = () => !!(C.on && cur() && info().ready && isTurbo(S.model));
  const duo = () => !!(active() && info().duo && C.two.open && cur(1));

  function show(c) {
    C = Object.assign(def(), c || {});
    C.two = Object.assign(def().two, C.two || {});
    for (const i of [0, 1]) if (!Array.isArray(H(i).crops)) H(i).crops = [];
    if (!Array.isArray(C.points) || C.points.length !== 2) C.points = SEATS();
    S.char = C; draw();
  }
  function drawSlot(i) {
    const n = N(i), c = cur(i), h = H(i);
    E('charImg' + n).hidden = !c; E('charTxt' + n).hidden = !!c && !busy[i]; E('charOpts' + n).hidden = !c;
    if (c) { const u = urlOf(c.name); if (E('charImg' + n).getAttribute('src') !== u) E('charImg' + n).src = u; }
    E('charTxt' + n).textContent = busy[i] ? 'Ищу лицо…' : PAD.on ? 'Нажми и выбери картинку. Можно и перетащить' : 'Брось сюда ассет или картинку с героем, кликни или вставь Ctrl+V';
    const box = E('charFaces' + n); box.innerHTML = '';
    box.hidden = h.crops.length < 2;
    h.crops.forEach((x, k) => {
      const b = el('button', k === h.sel ? 'on' : ''); b.title = x.kind === 'all' ? 'Картинка целиком: перейдёт и одежда, но черты лица слабее' : 'Взять это лицо';
      const im = el('img'); im.src = urlOf(x.name); im.alt = ''; b.appendChild(im);
      if (x.kind === 'all') b.appendChild(el('span', null, 'вся'));
      b.onclick = () => { h.sel = k; draw(); save(); if (x.desc == null) describeFace(i); };
      box.appendChild(b);
    });
    const ta = E('charDesc' + n);
    if (document.activeElement !== ta) ta.value = (c && c.desc) || '';
    ta.placeholder = jobs[i] ? 'Смотрю на лицо…' : 'Лицо словами, по-английски: кожа, глаза, губы, волосы';
    E('charRe' + n).disabled = !!jobs[i]; E('charRe' + n).hidden = !INFO.has_describe;
  }
  function draw() {
    UI.sync();
    const inf = info(), c = cur(), d = duo();
    E('charCard').hidden = !inf.supported;
    E('charCard').classList.toggle('dim', !isTurbo(S.model));
    E('charOn').hidden = E('charClear').hidden = !c;
    E('charOn').classList.toggle('on', C.on);
    E('charGet').hidden = !!inf.ready;
    E('charMain').hidden = !inf.ready;
    drawDl(); drawSlot(0); drawSlot(1);
    const open = !!(inf.duo && c && C.two.open);
    E('charAdd').hidden = !(inf.duo && c) || open;
    E('char2').hidden = !open;
    E('charSeats').hidden = !(open && cur(1));
    E('charWho').textContent = open ? 'Внешность' : 'Внешность';
    E('charHint').textContent = open ? 'Одежду каждого пиши в его описание, позу и место — в общий промпт.'
      : 'Одежду, позу и место пиши в промпте.' + (inf.duo ? '' : ' Сходство держится на одном герое, второго опиши словами там же.');
    E('charStr').value = C.strength; E('charStrOut').textContent = (+C.strength).toFixed(2);
    E('charAll').classList.toggle('off', !C.on);
    // с персонажем скелет не работает: позу держит глубина
    const a = active();
    for (const b of E('control').querySelectorAll('button')) if (b.dataset.v !== 'depth') b.disabled = a;
    segSet('control', a ? 'depth' : S.control);
    if (d) seatByRef();
    seats();
  }

  /* ---- кто где: головы А и Б на мини-кадре, кадр делится пополам между ними ---- */
  function pic(url) {
    if (!pics[url]) { const i = pics[url] = new Image(); i.onload = seats; i.src = url; }
    return pics[url].complete && pics[url].naturalWidth ? pics[url] : null;
  }
  function cover(c, im, x, y, w, h) {
    const k = Math.max(w / im.naturalWidth, h / im.naturalHeight), sw = w / k, sh = h / k;
    c.drawImage(im, (im.naturalWidth - sw) / 2, (im.naturalHeight - sh) / 2, sw, sh, x, y, w, h);
  }
  function seats() {
    if (E('charSeats').hidden) return;
    const [c, w, h] = PALETTE.frame(E('charMap'));
    c.fillStyle = '#2b2632'; c.fillRect(0, 0, w, h);
    const ref = S.ref && isTurbo(S.model) ? pic(S.ref.url) : null;
    if (ref) { cover(c, ref, 0, 0, w, h); c.fillStyle = 'rgba(15,12,18,.35)'; c.fillRect(0, 0, w, h); }
    const p = C.points.map(q => [q[0] * w, q[1] * h]), mx = (p[0][0] + p[1][0]) / 2, my = (p[0][1] + p[1][1]) / 2;
    const L = 4 * (w + h);
    c.save(); c.beginPath(); c.rect(0, 0, w, h); c.clip();
    c.translate(mx, my); c.rotate(Math.atan2(p[1][1] - p[0][1], p[1][0] - p[0][0]));
    c.fillStyle = 'rgba(255,106,176,.20)'; c.fillRect(-L, -L, L, 2 * L);
    c.fillStyle = 'rgba(108,226,186,.18)'; c.fillRect(0, -L, L, 2 * L);
    c.strokeStyle = 'rgba(255,255,255,.55)'; c.setLineDash([4, 4]); c.beginPath(); c.moveTo(0, -L); c.lineTo(0, L); c.stroke();
    c.restore();
    c.font = '700 11px sans-serif'; c.textAlign = 'center'; c.textBaseline = 'middle';
    [1, 0].forEach(i => {
      const [x, y] = p[i], r = 17, im = cur(i) && pic(urlOf(cur(i).name));
      c.save(); c.beginPath(); c.arc(x, y, r, 0, 7); c.fillStyle = '#1a1420'; c.fill(); c.clip();
      if (im) cover(c, im, x - r, y - r, 2 * r, 2 * r);
      c.restore();
      c.beginPath(); c.arc(x, y, r, 0, 7); c.lineWidth = 2; c.strokeStyle = i ? '#6ce2ba' : '#ff6ab0'; c.stroke();
      c.beginPath(); c.arc(x + r * 0.75, y + r * 0.75, 8, 0, 7); c.fillStyle = i ? '#6ce2ba' : '#ff6ab0'; c.fill();
      c.fillStyle = '#1a1420'; c.fillText(i ? 'Б' : 'А', x + r * 0.75, y + r * 0.75 + 0.5);
    });
    E('charByRef').hidden = !ref;
  }
  // лица на рефе позы -> места героев. Кадр режет реф по центру под свой формат, поэтому пересчитываем.
  async function seatByRef(force) {
    const r = S.ref; if (!r || !isTurbo(S.model) || (!force && C.seatRef === r.name)) return;
    C.seatRef = r.name;
    try {
      const hs = ((await api('/krea/api/char/faces', { image: r.name, heads: true })).heads || []).slice(0, 2);
      if (S.ref !== r) return;
      if (hs.length < 2) { toast('Двух лиц на рефе не нашла. Расставь головы сама на мини-кадре под вторым героем', 6000); return; }
      const [w, h] = curSize(), a = w / h, b = r.w / r.h;
      const q = hs.map(([x, y]) => b > a ? [(x - 0.5) * b / a + 0.5, y] : [x, (y - 0.5) * a / b + 0.5]);
      const D = (m, n) => Math.hypot(m[0] - n[0], m[1] - n[1]), P = C.points;
      if (D(P[0], q[0]) + D(P[1], q[1]) > D(P[0], q[1]) + D(P[1], q[0])) q.reverse();
      C.points = q.map(m => m.map(v => Math.min(0.98, Math.max(0.02, v))));
      seats(); save();
    } catch (e) { jlog('места по рефу не вышли: ' + e.message, true); }
  }

  /* ---- лора сходства ---- */
  function drawDl() {
    const inf = info(), d = inf.dl || {}, work = d.state === 'work';
    E('charGetBtn').disabled = work;
    E('charGetBtn').textContent = work ? `Скачиваю… ${d.pct || 0} %` : `Скачать лору сходства (${inf.size_mb || 229} МБ)`;
    E('charGetHint').textContent = d.state === 'error' ? 'Не скачалось: ' + d.error : 'Один раз, потом слот заработает.';
  }
  async function pollDl() {
    clearTimeout(dlTimer);
    try { INFO.char = await api('/krea/api/char/status'); } catch (e) { /* */ }
    const st = (info().dl || {}).state;
    if (st === 'work') { drawDl(); dlTimer = setTimeout(pollDl, 1000); return; }
    draw();
    if (info().ready) toast('Лора сходства на месте, слот «Герой» готов');
  }

  /* ---- картинка в слот ---- */
  async function set(blob, fname, slot) {
    if (!info().ready) return toast('Сначала скачай лору сходства, кнопка в слоте');
    const two = info().duo && C.two.open && cur();
    // куда: явно, куда бросили, где курсор, иначе — в пустой второй слот, если он открыт
    const i = slot != null ? slot : dropSlot != null ? dropSlot : two && (E('char2').contains(document.activeElement) || !cur(1)) ? 1 : 0;
    dropSlot = null;
    if (busy[i]) return;
    busy[i] = true; draw();
    try {
      const name = await upload(blob, fname || 'char_' + Date.now() + '.png');
      const r = await api('/krea/api/char/faces', { image: name });
      const crops = r.crops || [];
      if (!crops.length) throw new Error('пустая картинка');
      Object.assign(H(i), { crops, sel: 0 }); C.on = true;
      if (crops[0].kind === 'all') toast('Лица не нашла, беру картинку целиком. Лучше дай портрет покрупнее.', 6000);
    } catch (e) { toast('Персонаж не загрузился: ' + e.message, 6000); }
    busy[i] = false; draw(); save();
    if (cur(i) && cur(i).desc == null) describeFace(i);
  }
  // «украшений в волосах нет» Krea читает как «украшения» — такие хвосты убираем
  const tidy = t => t.replace(/,?\s*(adorned |styled )?(with no|without any|without|and no)( visible| hair)* (ornaments?|accessories|adornments?)/gi, '').slice(0, 900);
  function describeFace(i) {
    const c = cur(i); if (!c || !INFO.has_describe) return null;
    const p = (async () => {
      for (let a = 0; a <= 2; a++) {
        try {
          const t = await describeOnce(c.name, a, { face: true });
          if (/^A?\s*(I'm sorry|I can't|I cannot)/i.test(t)) throw new Error('пусто: отказ');
          if (jobs[i] === p || c.desc == null) c.desc = tidy(t);
          return;
        } catch (e) {
          if (/пуст/.test(e.message) && a < 2) continue;
          jlog('описание лица не вышло: ' + e.message, true);
          toast('Лицо словами не описалось, впиши сама: без него черты уплывают', 7000);
          return;
        }
      }
    })().finally(() => { if (jobs[i] === p) jobs[i] = null; draw(); save(); });
    jobs[i] = p; draw();
    return p;
  }
  return {
    def, show, draw, set, active, seats,
    /** что уходит в заказ */
    order() {
      const c = cur(), t = cur(1); if (!active()) return null;
      const o = { name: c.name, strength: +C.strength, desc: c.desc || '' };
      return duo() ? Object.assign(o, { two: { name: t.name, desc: t.desc || '' }, points: C.points.map(p => p.slice()), duo: C.duo === 'close' ? 'close' : 'free' }) : o;
    },
    /** из настроек готовой картинки */
    from(m) {
      if (!m || !m.name) return Object.assign({}, C, { on: false });
      const one = x => [{ name: x.name, kind: 'face', desc: x.desc || '' }];
      return { on: true, crops: one(m), sel: 0, strength: m.strength || 1, points: m.points || SEATS(), duo: m.duo || 'free', seatRef: S.ref ? S.ref.name : '',
        two: m.two ? { open: true, crops: one(m.two), sel: 0 } : { open: false, crops: [], sel: 0 } };
    },
    /** описание ещё пишется — «Нарисовать» его дождётся */
    waiting() { const w = active() ? [jobs[0], duo() ? jobs[1] : null].filter(Boolean) : []; return w.length ? Promise.all(w) : null; },
    init(onChange) {
      save = onChange;
      E('charOn').onclick = () => { C.on = !C.on; draw(); save(); };
      E('charClear').onclick = () => {   // остался второй — он становится первым
        Object.assign(C, C.two.open && cur(1) ? { crops: C.two.crops, sel: C.two.sel } : { crops: [], sel: 0 });
        C.two = def().two; draw(); save();
      };
      E('charAdd').onclick = () => { C.two.open = true; draw(); save(); };
      E('charClear2').onclick = () => { C.two = def().two; draw(); save(); };
      E('charSwap').onclick = () => { C.points.reverse(); seats(); save(); };
      E('charByRef').onclick = () => seatByRef(true);
      for (const i of [0, 1]) {
        const n = N(i);
        E('charDrop' + n).onclick = () => E('charFile' + n).click();
        E('charDrop' + n).onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); E('charFile' + n).click(); } };
        E('charFile' + n).onchange = () => { const f = E('charFile' + n).files[0]; if (f) set(f, f.name, i); E('charFile' + n).value = ''; };
        E('charDesc' + n).oninput = () => { if (cur(i)) { cur(i).desc = E('charDesc' + n).value; save(); } };
        E('charRe' + n).onclick = () => { E('charDesc' + n).blur(); describeFace(i); };
      }
      E('charCard').addEventListener('drop', e => { dropSlot = E('char2').contains(e.target) ? 1 : E('charBox').contains(e.target) ? 0 : null; }, true);
      dropZone(E('charCard'), (b, n) => set(b, n));
      E('charStr').oninput = () => { C.strength = +E('charStr').value; E('charStrOut').textContent = C.strength.toFixed(2); save(); };
      let held = 0;
      PALETTE.drag(E('charMap'), (x, y, down) => {
        const [w, h] = curSize(), D = p => Math.hypot((p[0] - x) * w, (p[1] - y) * h);
        if (down) held = D(C.points[1]) < D(C.points[0]) ? 1 : 0;
        const o = C.points[1 - held];
        if (Math.hypot(o[0] - x, o[1] - y) >= 0.08) C.points[held] = [Math.min(0.98, Math.max(0.02, x)), Math.min(0.98, Math.max(0.02, y))];
      }, () => { seats(); save(); });
      window.addEventListener('resize', seats);
      E('charGetBtn').onclick = async () => {
        try { INFO.char = await api('/krea/api/char/download', {}); } catch (e) { return toast('Не вышло: ' + e.message, 6000); }
        pollDl();
      };
    },
    resume() { if ((info().dl || {}).state === 'work') pollDl(); },
  };
})();
