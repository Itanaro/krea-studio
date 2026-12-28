'use strict';
/* Палитра: общий цвет картинки или цвет освещения, выбранные глазами. В Krea уходит через palette.py */
const PALETTE = (() => {
  const q = id => document.getElementById(id);
  const MAX = 5;
  const COLOR_SETS = [
    ['Лунная ночь', '#0d1330', '#2c4a7c', '#8fb4dc', '#e8f1fa'],
    ['Закат', '#3c1560', '#c4405f', '#ff8a4c', '#ffd07a'],
    ['Свечи', '#2a120c', '#7a3416', '#e08a34', '#ffdc9a'],
    ['Бирюза и персик', '#0c4a50', '#35a5a5', '#ffb48c', '#fff0dc'],
    ['Пудра', '#8a5a68', '#dba3ac', '#f6d5d2', '#fdf4ea'],
    ['Неон', '#160a30', '#7a2ff0', '#ff3fa0', '#35e0ff'],
    ['Лес', '#13261a', '#3f6b3a', '#a8b56a', '#f2e7b4'],
    ['Вино и золото', '#2a0812', '#7a1028', '#c99a2e', '#f3dfae'],
  ];
  const LIGHT_SETS = [   // название, лампа, тени
    ['Луна', '#a9cdf5', '#0d1330'], ['Закат', '#ff8a3c', '#3a2258'], ['Свеча', '#ffb04a', '#2a120c'], ['Утро', '#fff0cc', '#6f8fb8'],
    ['Неон розовый', '#ff3fa0', '#17124a'], ['Неон голубой', '#35e0ff', '#3a0f4a'], ['Магия', '#5cf0a0', '#0c2430'], ['Опасность', '#ff2a2a', '#100a14'],
  ];
  const def = () => ({ on: false, mode: 'color', strength: 0.6, colors: COLOR_SETS[3].slice(1), light: '#ff8a3c', shadow: '#3a2258', x: 0.15, y: 0.2 });
  let P = def(), sel = 0, hsv = [0, 0, 0], cb = {}, ar = 0.75;

  /* ---- цвет ---- */
  const okHex = h => /^#[0-9a-f]{6}$/i.test(h);
  const toRgb = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16));
  const toHex = c => '#' + c.map(v => Math.max(0, Math.min(255, Math.round(v))).toString(16).padStart(2, '0')).join('');
  function rgb2hsv([r, g, b]) {
    r /= 255; g /= 255; b /= 255;
    const mx = Math.max(r, g, b), d = mx - Math.min(r, g, b);
    let h = 0;
    if (d) h = mx === r ? ((g - b) / d + 6) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4;
    return [h / 6, mx ? d / mx : 0, mx];
  }
  function hsv2rgb([h, s, v]) {
    const f = n => { const k = (n + h * 6) % 6; return 255 * (v - v * s * Math.max(0, Math.min(k, 4 - k, 1))); };
    return [f(5), f(3), f(1)];
  }

  /* ---- что сейчас правим ---- */
  const get = () => P.mode === 'light' ? (sel ? P.shadow : P.light) : P.colors[sel];
  function put(hex) { if (P.mode === 'light') { if (sel) P.shadow = hex; else P.light = hex; } else P.colors[sel] = hex; }
  // тронули цвет — значит, палитра нужна: включаем сами
  function changed(live) { P.on = true; draw(live); cb.change && cb.change(); }
  function setHex(hex) { hex = hex.toLowerCase(); put(hex); syncHsv(); changed(); }
  function syncHsv() {
    const n = rgb2hsv(toRgb(get()));
    if (!n[1] || !n[2]) n[0] = hsv[0];      // у серого и чёрного оттенка нет — держим прежний
    if (!n[2]) n[1] = hsv[1];
    hsv = n;
  }

  /* ---- рисуем ---- */
  function fit(cv, h) {
    const w = cv.clientWidth || 280, d = window.devicePixelRatio || 1;
    if (cv.width !== Math.round(w * d) || cv.height !== Math.round(h * d)) { cv.width = Math.round(w * d); cv.height = Math.round(h * d); }
    cv.style.height = h + 'px';
    const c = cv.getContext('2d'); c.setTransform(d, 0, 0, d, 0, 0); return [c, w, h];
  }
  function ring(c, x, y, r) {
    c.beginPath(); c.arc(x, y, r, 0, 7); c.lineWidth = 3; c.strokeStyle = 'rgba(0,0,0,.55)'; c.stroke();
    c.lineWidth = 1.6; c.strokeStyle = '#fff'; c.stroke();
  }
  function drawPick() {
    let [c, w, h] = fit(q('palSV'), 110);
    c.fillStyle = toHex(hsv2rgb([hsv[0], 1, 1])); c.fillRect(0, 0, w, h);
    let g = c.createLinearGradient(0, 0, w, 0); g.addColorStop(0, '#fff'); g.addColorStop(1, 'rgba(255,255,255,0)'); c.fillStyle = g; c.fillRect(0, 0, w, h);
    g = c.createLinearGradient(0, 0, 0, h); g.addColorStop(0, 'rgba(0,0,0,0)'); g.addColorStop(1, '#000'); c.fillStyle = g; c.fillRect(0, 0, w, h);
    ring(c, hsv[1] * w, (1 - hsv[2]) * h, 6);
    [c, w, h] = fit(q('palHue'), 14);
    g = c.createLinearGradient(0, 0, w, 0);
    for (let i = 0; i <= 6; i++) g.addColorStop(i / 6, toHex(hsv2rgb([(i / 6) % 1, 1, 1])));
    c.fillStyle = g; c.fillRect(0, 0, w, h);
    ring(c, Math.max(6, Math.min(w - 6, hsv[0] * w)), h / 2, 5);
  }
  function drawLamp() {
    const [c, w, h] = frame(q('palLamp'));
    glow(c, w, h); person(c, w, h);
    ring(c, P.x * w, P.y * h, 8);
  }
  function frame(cv) {   // мини-кадр в пропорциях будущей картинки
    const full = cv.parentElement.clientWidth || 290;
    let h = 150, w = h * ar; if (w > full) { w = full; h = w / ar; }
    cv.style.width = Math.round(w) + 'px';
    return fit(cv, Math.round(h));
  }
  function glow(c, w, h) {
    c.fillStyle = P.shadow; c.fillRect(0, 0, w, h);
    // тот же ореол, что рисует palette.py: exp(-(d/0.55)²), d — в долях высоты кадра
    const x = P.x * w, y = P.y * h, R = h * Math.sqrt(ar) * 0.55 * 2.4, [r, gg, b] = toRgb(P.light);
    const g = c.createRadialGradient(x, y, 0, x, y, R);
    for (let i = 0; i <= 12; i++) g.addColorStop(i / 12, `rgba(${r},${gg},${b},${Math.exp(-Math.pow(i / 12 * 2.4, 2)).toFixed(3)})`);
    c.fillStyle = g; c.fillRect(0, 0, w, h);
  }
  function person(c, w, h) {
    // силуэт — чтобы было видно, с какой стороны от героини лампа
    c.fillStyle = 'rgba(0,0,0,.28)';
    c.beginPath(); c.arc(w / 2, h * 0.42, h * 0.085, 0, 7); c.fill();
    c.beginPath(); c.ellipse(w / 2, h * 1.02, h * 0.2, h * 0.46, 0, Math.PI, 0); c.fill();
  }
  function drawSw() {
    const box = q('palSw'); box.textContent = '';
    const items = P.mode === 'light' ? [[P.light, 'Лампа'], [P.shadow, 'Тени']] : P.colors.map((c, i) => [c, i ? '' : 'главный']);
    items.forEach(([c, lab], i) => {
      const b = document.createElement('button');
      b.className = 'sw' + (i === sel ? ' on' : ''); b.style.background = c; b.title = c + (lab ? ' · ' + lab : '');
      if (lab) { const t = document.createElement('span'); t.textContent = lab; t.style.color = rgb2hsv(toRgb(c))[2] > 0.62 ? '#1a1420' : '#fff'; b.appendChild(t); }
      b.onclick = () => { sel = i; syncHsv(); draw(); };
      if (P.mode === 'color' && P.colors.length > 1) {
        const x = document.createElement('i'); x.textContent = '×'; x.title = 'Убрать этот цвет';
        x.onclick = e => { e.stopPropagation(); P.colors.splice(i, 1); sel = Math.min(sel, P.colors.length - 1); syncHsv(); changed(); };
        b.appendChild(x);
      }
      box.appendChild(b);
    });
    if (P.mode === 'color' && P.colors.length < MAX) {
      const a = document.createElement('button'); a.className = 'sw add'; a.textContent = '＋'; a.title = 'Ещё цвет (до ' + MAX + ')';
      a.onclick = () => { P.colors.push(get()); sel = P.colors.length - 1; syncHsv(); changed(); };
      box.appendChild(a);
    }
  }
  function drawSets() {
    const box = q('palSets'); box.textContent = '';
    for (const s of P.mode === 'light' ? LIGHT_SETS : COLOR_SETS) {
      const b = document.createElement('button'); b.title = s[0];
      const cs = s.slice(1);
      b.style.background = P.mode === 'light' ? `radial-gradient(circle at 25% 25%, ${cs[0]}, ${cs[1]} 85%)`
        : `linear-gradient(90deg, ${cs.map((c, i) => `${c} ${100 * i / cs.length}% ${100 * (i + 1) / cs.length}%`).join(', ')})`;
      b.onclick = () => { if (P.mode === 'light') [P.light, P.shadow] = cs; else P.colors = cs.slice(); sel = 0; syncHsv(); changed(); };
      box.appendChild(b);
    }
  }
  function draw(live) {
    q('palOn').classList.toggle('on', !!P.on);
    q('palBody').classList.toggle('idle', !P.on); UI.sync();   // выключена — цвета видны, тронешь — включится
    for (const b of q('palMode').children) b.classList.toggle('on', b.dataset.v === P.mode);
    q('palLamp').hidden = P.mode !== 'light';
    if (P.mode === 'light') drawLamp();
    drawSw(); drawPick(); if (!live) drawSets();
    if (document.activeElement !== q('palHex')) q('palHex').value = get();
    q('palStr').value = P.strength; q('palStrOut').textContent = (+P.strength).toFixed(2);
  }
  function drag(cv, fn, after = () => changed(true)) {
    const at = e => { const r = cv.getBoundingClientRect(); fn(Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)), Math.max(0, Math.min(1, (e.clientY - r.top) / r.height)), e.type === 'pointerdown'); after(); };
    cv.addEventListener('pointerdown', e => { cv.setPointerCapture(e.pointerId); at(e); });
    cv.addEventListener('pointermove', e => { if (cv.hasPointerCapture(e.pointerId)) at(e); });
  }

  /* ---- цвета с картинки ---- */
  async function fromImage(blob) {
    let bmp;
    try { bmp = await createImageBitmap(blob); } catch (e) { return cb.toast('Не открылась картинка'); }
    const k0 = Math.min(1, 96 / Math.max(bmp.width, bmp.height)), w = Math.max(1, Math.round(bmp.width * k0)), h = Math.max(1, Math.round(bmp.height * k0));
    const cv = document.createElement('canvas'); cv.width = w; cv.height = h;
    const c = cv.getContext('2d'); c.imageSmoothingQuality = 'high'; c.drawImage(bmp, 0, 0, w, h);
    const d = c.getImageData(0, 0, w, h).data, px = [];
    for (let i = 0; i < d.length; i += 4) if (d[i + 3] > 128) px.push([d[i], d[i + 1], d[i + 2], (i / 4) % w, Math.floor(i / 4 / w)]);
    if (!px.length) return cb.toast('Картинка пустая');
    if (P.mode === 'light') {
      // лампа — среднее самых ярких 4 % (и место, где они), тени — среднее тёмной трети
      const lum = p => 0.3 * p[0] + 0.59 * p[1] + 0.11 * p[2];
      px.sort((a, b) => lum(b) - lum(a));
      const avg = list => list.reduce((s, p) => s.map((v, i) => v + p[i] / list.length), [0, 0, 0, 0, 0]);
      const L = avg(px.slice(0, Math.max(1, Math.round(px.length * 0.04)))), D = avg(px.slice(-Math.max(1, Math.round(px.length / 3))));
      P.light = toHex(L.slice(0, 3)); P.shadow = toHex(D.slice(0, 3)); P.x = (L[3] + 0.5) / w; P.y = (L[4] + 0.5) / h;
    } else P.colors = means(px, 5);
    sel = 0; syncHsv(); changed();
    cb.toast(P.mode === 'light' ? 'Взяла с картинки цвет света, теней и место лампы' : 'Взяла гамму с картинки');
  }
  function means(px, n) {   // k-средних; первые центры — самые далёкие друг от друга, чтобы не потерять акценты
    const dist = (a, b) => 2 * (a[0] - b[0]) ** 2 + 4 * (a[1] - b[1]) ** 2 + 3 * (a[2] - b[2]) ** 2;
    let cs = [[0, 1, 2].map(i => px.reduce((s, p) => s + p[i], 0) / px.length)];
    while (cs.length < n) {
      let best = null, bd = 300;            // ближе — это уже тот же цвет
      for (const p of px) { const m = Math.min(...cs.map(c => dist(p, c))); if (m > bd) { bd = m; best = p; } }
      if (!best) break; cs.push(best.slice(0, 3));
    }
    let cnt = [];
    for (let it = 0; it < 12; it++) {
      const s = cs.map(() => [0, 0, 0, 0]);
      for (const p of px) { let j = 0, m = Infinity; cs.forEach((c, i) => { const v = dist(p, c); if (v < m) { m = v; j = i; } }); const a = s[j]; a[0] += p[0]; a[1] += p[1]; a[2] += p[2]; a[3]++; }
      cs = cs.map((c, i) => s[i][3] ? s[i].slice(0, 3).map(v => v / s[i][3]) : c); cnt = s.map(a => a[3]);
    }
    return [...new Set(cs.map((c, i) => [toHex(c), cnt[i]]).filter(x => x[1] > 0).sort((a, b) => b[1] - a[1]).map(x => x[0]))];
  }

  /* ---- наружу ---- */
  function order(p) {   // то, что уходит в заказ и в настройки картинки
    if (!p || !p.on) return null;
    return p.mode === 'light' ? { on: true, mode: 'light', strength: p.strength, light: p.light, shadow: p.shadow, x: p.x, y: p.y }
                              : { on: true, mode: 'color', strength: p.strength, colors: p.colors.slice() };
  }
  function chip(p) {
    const s = document.createElement('span'); s.className = 'chip palChip'; s.append(p.mode === 'light' ? 'свет' : 'палитра');
    for (const c of p.mode === 'light' ? [p.light, p.shadow] : p.colors || []) { const i = document.createElement('i'); i.style.background = c; s.append(i); }
    s.append((+p.strength).toFixed(2)); return s;
  }
  function show(p) {
    const d = def(); P = p;
    P.colors = (Array.isArray(P.colors) ? P.colors : []).filter(okHex).slice(0, MAX); if (!P.colors.length) P.colors = d.colors;
    for (const k of ['light', 'shadow']) if (!okHex(P[k])) P[k] = d[k];
    sel = 0; syncHsv(); draw();
  }
  function init(o) {
    cb = o;
    q('palOn').onclick = () => { P.on = !P.on; draw(); cb.change(); };
    q('palMode').onclick = e => { const b = e.target.closest('button'); if (!b) return; P.mode = b.dataset.v; sel = 0; syncHsv(); changed(); };
    drag(q('palSV'), (x, y) => { hsv = [hsv[0], x, 1 - y]; put(toHex(hsv2rgb(hsv))); });
    drag(q('palHue'), x => { hsv[0] = Math.min(x, 0.9999); put(toHex(hsv2rgb(hsv))); });
    drag(q('palLamp'), (x, y) => { P.x = x; P.y = y; });
    q('palStr').oninput = () => { P.strength = +q('palStr').value; changed(true); };
    q('palHex').oninput = () => { let v = q('palHex').value.trim(); if (v[0] !== '#') v = '#' + v; if (okHex(v)) setHex(v); };
    q('palHex').onblur = () => { q('palHex').value = get(); };
    q('palEye').hidden = !window.EyeDropper;
    q('palEye').onclick = async () => { try { setHex((await new EyeDropper().open()).sRGBHex); } catch (e) { /* Esc */ } };
    q('palFrom').onclick = () => q('palFile').click();
    q('palFile').onchange = () => { const f = q('palFile').files[0]; if (f) fromImage(f); q('palFile').value = ''; };
    cb.dropZone(q('palCard'), fromImage);
    window.addEventListener('resize', () => draw());
  }
  const aspect = a => { if (a && Math.abs(a - ar) > 0.001) { ar = a; if (P.on && P.mode === 'light') drawLamp(); } };
  // фон мини-кадра дымки: та же лампа или главный цвет палитры
  function backdrop(c, w, h) { if (P.on && P.mode === 'light') return glow(c, w, h); c.fillStyle = P.on ? P.colors[0] : '#3a3642'; c.fillRect(0, 0, w, h); }
  return { frame, person, ring, drag, backdrop, def, init, show, order, chip, aspect };
})();

/* Дымка: за героями и перед ними, место — кружком в мини-кадре */
const HAZE = (() => {
  const q = id => document.getElementById(id), T = PALETTE;
  const KEYS = [['back', 'Back', 'З'], ['front', 'Front', 'П']];
  const def = () => ({ back: { on: false, x: 0.5, y: 0.4, amount: 0.5 }, front: { on: false, x: 0.5, y: 0.85, amount: 0.4 } });
  let Z = def(), cb = () => {}, held = 'back';
  const from = z => { const d = def(); for (const k in d) Object.assign(d[k], (z || {})[k] || {}); return d; };
  function puff(c, w, h, v) {   // то же пятно, что в palette.py: вдвое шире, чем выше
    c.save(); c.translate(v.x * w, v.y * h); c.scale(0.75 * Math.sqrt(w / h) * h * 2, 0.26 * h * 2);
    const g = c.createRadialGradient(0, 0, 0, 0, 0, 1);
    for (let i = 0; i <= 8; i++) g.addColorStop(i / 8, `rgba(235,236,242,${((0.35 + 0.5 * v.amount) * (Math.exp(-((i / 4) ** 2)) - 0.0183)).toFixed(3)})`);
    c.fillStyle = g; c.fillRect(-1, -1, 2, 2); c.restore();
  }
  function draw() {
    UI.sync();
    for (const [k, K] of KEYS) { q('hz' + K + 'On').classList.toggle('on', Z[k].on); q('hz' + K + 'Amt').value = Z[k].amount; q('hz' + K + 'Amt').disabled = !Z[k].on; }
    const any = Z.back.on || Z.front.on;
    q('hzMap').hidden = !any; if (!any) return;
    const [c, w, h] = T.frame(q('hzMap'));
    T.backdrop(c, w, h);
    if (Z.back.on) puff(c, w, h, Z.back);
    T.person(c, w, h);
    if (Z.front.on) puff(c, w, h, Z.front);
    c.font = '700 10px sans-serif'; c.textAlign = 'center'; c.textBaseline = 'middle';
    for (const [k, , t] of KEYS) if (Z[k].on) {
      c.fillStyle = 'rgba(20,16,26,.6)'; c.beginPath(); c.arc(Z[k].x * w, Z[k].y * h, 9, 0, 7); c.fill();
      T.ring(c, Z[k].x * w, Z[k].y * h, 9); c.fillStyle = '#fff'; c.fillText(t, Z[k].x * w, Z[k].y * h + 0.5);
    }
  }
  const done = () => { draw(); cb(); };
  const order = z => { const o = {}; for (const [k] of KEYS) if (z[k].on) o[k] = Object.assign({}, z[k]); return Object.keys(o).length ? o : null; };
  const label = z => 'дымка: ' + KEYS.filter(([k]) => z[k] && z[k].on).map(([k]) => (k === 'back' ? 'фон ' : 'перед ') + (+z[k].amount).toFixed(2)).join(', ');
  function init(change) {
    cb = change;
    for (const [k, K] of KEYS) {
      q('hz' + K + 'On').onclick = () => { Z[k].on = !Z[k].on; done(); };
      q('hz' + K + 'Amt').oninput = e => { Z[k].amount = +e.target.value; done(); };
    }
    T.drag(q('hzMap'), (x, y, down) => {
      if (down) held = !Z.back.on ? 'front' : !Z.front.on ? 'back' : Math.hypot(x - Z.back.x, y - Z.back.y) < Math.hypot(x - Z.front.x, y - Z.front.y) ? 'back' : 'front';
      Z[held].x = x; Z[held].y = y;
    }, done);
    window.addEventListener('resize', draw);
  }
  return { def, from, order, label, init, draw, show: z => { Z = z; draw(); } };
})();

/* Тип освещения: картинки-примеры нарисованы самой Krea (web/lights.jpg, по порядку списка) */
const LIGHTS = (() => {
  const GROUPS = [
    ['Естественный', [['day', 'День'], ['overcast', 'Пасмурно'], ['dawn', 'Рассвет'], ['golden', 'Золотой час'], ['sunset', 'Закат'],
      ['dusk', 'Сумерки'], ['night', 'Ночь'], ['moon', 'Луна'], ['city', 'Ночной город'], ['aurora', 'Сияние'], ['storm', 'Гроза'],
      ['candle', 'Свечи'], ['fire', 'Камин'], ['blinds', 'Жалюзи'], ['rays', 'Лучи'], ['magic', 'Магия']]],
    ['Студийный', [['gloss', 'Глянец'], ['side', 'Боковой'], ['slit', 'Полоса света'], ['rim', 'Контровой'], ['flash', 'Вспышка в лоб'],
      ['under', 'Свет снизу'], ['backdrop', 'Цветной фон'], ['white', 'Белый фон'], ['neon', 'Неон'], ['club', 'Клуб'], ['lamp', 'Лампы']]]];
  const LIST = GROUPS.flatMap(g => g[1]);   // в этом же порядке лежат превью в lights.jpg
  const q = id => document.getElementById(id);
  let cur = '';
  const name = id => (LIST.find(x => x[0] === id) || ['', id])[1];
  function show(id) {
    cur = LIST.some(x => x[0] === id) ? id : '';
    for (const b of q('ltGrid').children) b.classList.toggle('on', b.dataset.v === cur);
    q('ltNow').textContent = cur ? name(cur) : 'из промпта'; q('ltNow').classList.toggle('on', !!cur); UI.sync();
  }
  function init(change) {
    LIST.forEach(([id, n], i) => {
      const gr = GROUPS.find(g => g[1][0][0] === id);
      if (gr) { const h = document.createElement('h4'); h.textContent = gr[0]; q('ltGrid').appendChild(h); }
      const b = document.createElement('button'), im = document.createElement('i'), t = document.createElement('span');
      b.dataset.v = id; b.title = n + (id === 'backdrop' ? ': красный, другой цвет задай в «Палитре»' : '') + ' (ещё клик — убрать)'; t.textContent = n;
      im.style.backgroundPosition = `${100 * i / (LIST.length - 1)}% 0`; im.style.backgroundSize = `${LIST.length * 100}% 100%`;
      b.append(im, t); b.onclick = () => { show(cur === id ? '' : id); change(cur); };
      q('ltGrid').appendChild(b);
    });
  }
  return { init, show, name };
})();
