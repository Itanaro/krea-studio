'use strict';
/* Krea студия — окно поверх ComfyUI. Всё общение — с тем же сервером (127.0.0.1:8188). */
const $ = id => document.getElementById(id);
const CID = 'krea-studio-' + Math.random().toString(36).slice(2, 10);
const DEF = {
  model: 'visualnova_krea2_turbo_bf16.safetensors',
  loras: [{ name: 'albron-v1-krea2-krea-2-base-epoch-08.safetensors', weight: 0.9, on: true }],
  preset: 'nova-albron', ref: null, control: 'depth', strength: 1, format: '3:4', quality: '2k', count: 4,
  seed: '', steps: '', cfg: '', negative: '', mode: 'draw', prompt: '',
  pal: PALETTE.def(), haze: HAZE.def(), light: '', shot: '', char: CHARACTER.def(), cost: COSTUME.def(), sketch: null, vn: true, fin: { str: 'mid' },
  cmp: { loras: ['albron-v1-krea2-krea-2-base-epoch-08.safetensors'], weights: '0, 0.3, 0.6, 0.9, 1.2', seeds: 1 },
};
const FMT = { '3:4': [1536, 2048], '4:3': [2048, 1536], '16:9': [2048, 1152], '9:16': [1152, 2048], '1:1': [2048, 2048], '2:3': [1376, 2048], '3:2': [2048, 1376] };
const SHOTS = { wide: 'общий', full: 'в рост', knee: 'по колено', waist: 'по пояс', bust: 'по грудь', close: 'крупный' };
// по пояс и ближе — в два прохода (shot.py: two_pass)
const twoPass = shot => ['waist', 'bust', 'close'].includes(shot);
let S = JSON.parse(JSON.stringify(DEF));
let INFO = { models: [], loras: [] };
let PRESETS = [];
const jobs = new Map();          // prompt_id -> {kind, cell, group, resolve}
let progress = {};               // prompt_id -> [value, max]
let running = null;
let offlineHits = 0;

/* ---------------------------------------------------------------- мелочи */
async function api(path, body) {
  const r = await fetch(path, body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  let data = null;
  try { data = await r.json(); } catch (e) { /* пусто */ }
  if (!r.ok) throw new Error((data && (data.error && (data.error.message || data.error))) || ('ошибка ' + r.status));
  return data;
}
let toastT;
function toast(msg, ms = 3500) {
  const t = $('toast'); t.textContent = msg; t.hidden = false;
  clearTimeout(toastT); toastT = setTimeout(() => { t.hidden = true; }, ms);
}
const short = n => (n || '').replace(/\.safetensors$/i, '').split(/[\\/]/).pop();
// имя для глаз: «VisualNOVA», «Albron»; полное имя файла остаётся в подсказке
const NICE = [[/visualnova/i, 'VisualNOVA'], [/^albron/i, 'Albron'], [/^krea2?_?.*turbo/i, 'Krea 2 Turbo'], [/^krea2?_?.*raw/i, 'Krea 2 RAW']];
const nice = n => { const s = short(n), k = NICE.find(x => x[0].test(s)); return k ? k[1] : s.replace(/[_-]+/g, ' ').slice(0, 26); };
// в списке два файла с одним именем для глаз — показываем полное
const niceIn = (n, list) => { const t = nice(n) + (/fp8/i.test(n) ? ' ⚡ fp8' : ''), same = list.filter(x => nice(x) + (/fp8/i.test(x) ? ' ⚡ fp8' : '') === t); return same.length > 1 ? short(n) : t; };
const viewUrl = im => '/view?' + new URLSearchParams({ filename: im.filename, subfolder: im.subfolder || '', type: im.type || 'output' });
// превью 640 px вместо PNG 2K: история листается легко (полный размер — в просмотре, копировании и рефе)
const thumbUrl = im => (im.type || 'output') === 'output' ? '/krea/api/thumb?' + new URLSearchParams({ filename: im.filename, subfolder: im.subfolder || '' }) : viewUrl(im);
const isTurbo = m => /turbo|nova/i.test(m || '');
function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
let saveT;
function saveSoon() {
  clearTimeout(saveT);
  UI.sync();
  saveT = setTimeout(() => { S.prompt = $('prompt').value; api('/krea/api/settings', S).catch(() => {}); }, 600);
}
function segSet(id, v) { for (const b of $(id).querySelectorAll('button')) b.classList.toggle('on', b.dataset.v === String(v)); }
function segOn(id, fn) {
  $(id).addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b || b.disabled) return;
    segSet(id, b.dataset.v); fn(b.dataset.v); saveSoon();
  });
}

/* ---------------------------------------------------------------- видеокарта */
async function pollGpu() {
  if (document.hidden) return;   // окно свёрнуто — видеокарту не дёргаем
  try {
    const g = await api('/krea/api/gpu');
    offlineHits = 0; if (!restarting) $('offline').hidden = true;
    if (g.total) {
      const pct = Math.round(100 * g.used / g.total);
      $('vram').textContent = `${(g.used / 1024).toFixed(1).replace('.', ',')} из ${(g.total / 1024).toFixed(0)} ГБ`;
      $('vramBar').style.width = pct + '%';
      const k = g.krea != null ? Math.min(g.krea, g.used) : null;
      $('vramKrea').style.width = k != null ? Math.round(100 * k / g.total) + '%' : '0%';
      const gb = v => (v / 1024).toFixed(1).replace('.', ',') + ' ГБ';
      $('vramPct').textContent = pct + ' %';
      $('vramK').textContent = k != null ? gb(k) : '—'; $('vramO').textContent = k != null ? gb(g.used - k) : gb(g.used);
      $('vramK').parentElement.title = 'Модель, кодировщик промпта и запас. Krea держит их наготове, чтобы следующий кадр шёл без загрузки';
      $('vramO').parentElement.title = 'Рабочий стол Windows, окно студии и браузеры, а если открыты: Стейбл, Фотошоп, Проявка. Точно по программам: Диспетчер задач → Подробности → «Выделенная память GPU»';
      $('vramBar').parentElement.classList.toggle('hot', pct > 90);
      $('util').textContent = Math.round(g.util) + ' %';
      $('utilBar').style.width = Math.round(g.util) + '%';
      $('gpuName').textContent = (g.name || '').replace(/^NVIDIA\s+(GeForce\s+)?/i, '');
      $('gpuTemp').textContent = g.temp ? `${Math.round(g.temp)}°C · ${Math.round(g.power || 0)} Вт` : '';
    }
  } catch (e) {
    if (++offlineHits >= 3 && !restarting) { $('offline').hidden = false; PAD.lost(); }
  }
}

/* ---------------------------------------------------------------- модель, лоры, пресеты */
function fillModels() {
  const sel = $('model'); sel.innerHTML = '';
  const list = INFO.models.includes(S.model) || !S.model ? INFO.models : [S.model, ...INFO.models];
  for (const m of list) { const o = el('option', null, niceIn(m, list)); o.value = m; o.title = short(m); sel.appendChild(o); }
  sel.value = S.model;
  modelHint();
}
function modelHint() {
  const t = isTurbo(S.model);
  const m = perFrame(S.model, '2k', false, true);
  const sp = m ? ` По замерам: ~${fmtSec(m)} на кадр 2K.` : '';
  $('modelHint').textContent = t ? 'Быстрая (Turbo).' + (sp || ' ~30–60 с на кадр 2K.') : 'Медленная (RAW).' + (sp || ' ~4,5 мин на кадр 2K.') + ' По рефу не рисует.';
  $('refCard').classList.toggle('dim', !t); CHARACTER.draw(); COSTUME.draw(); SKETCH.draw();
  fp8Ui();
  sizeHint();
}
const fmtSec = s => s < 90 ? Math.round(s) + ' с' : Math.round(s / 60) + ' мин';

/* ---- быстрая копия fp8: модель вдвое меньше, целиком влезает в видеокарту ---- */
let fp8Timer = null;
function fp8Ui(st) {
  const box = $('fp8Box'); if (!box) return;
  const inf = (INFO.fp8 || {})[S.model] || {};
  box.innerHTML = ''; box.hidden = true;
  if (st && st.state === 'work') {
    box.hidden = false;
    box.append(el('div', 'k', `Делаю быструю копию… ${Math.round(st.pct || 0)} %` + (st.left > 5 ? ` · осталось ~${fmtSec(st.left)}` : '')));
    const m = el('div', 'meter'), b = el('i'); b.style.width = (st.pct || 0) + '%'; m.appendChild(b); box.appendChild(m);
    return;
  }
  if (inf.twin) {
    box.hidden = false;
    box.append(el('span', 'k', 'Есть быстрая копия ⚡ fp8. '));
    const b = el('button', 'mini', 'Перейти на неё');
    b.onclick = () => { S.model = inf.twin; presetDirty(); fillModels(); };
    box.append(b);
    return;
  }
  const vram = (INFO.vram_mb || 24576) / 1024;
  if (inf.can && inf.size_gb > vram * 0.6) {
    box.hidden = false;
    box.append(el('div', 'k', `Модель ${inf.size_gb} ГБ не влезает в видеокарту целиком (${Math.round(vram)} ГБ) — поэтому медленнее. ` +
      'Быстрая копия fp8 вдвое меньше: влезает целиком и рисует шустрее. Исходник останется.'));
    const b = el('button', 'mini', `⚡ Сделать быструю копию (~${Math.round(inf.size_gb / 2)} ГБ, 3–10 мин)`);
    b.onclick = async () => {
      try { await api('/krea/api/fp8/start', { model: S.model }); fp8Poll(); } catch (e) { toast('Не вышло: ' + e.message, 6000); }
    };
    box.append(b);
  }
}
async function fp8Poll() {
  clearTimeout(fp8Timer);
  let st = {};
  try { st = await api('/krea/api/fp8/status'); } catch (e) { /* */ }
  if (st.state === 'work') { fp8Ui(st); fp8Timer = setTimeout(fp8Poll, 2000); return; }
  if (st.state === 'done' && st.time && Date.now() / 1000 - st.time < 60) {
    toast(`Быстрая копия готова: ${short(st.dst)}. Она уже в пресетах с ⚡.`, 8000);
    try { INFO = await api('/krea/api/info'); PRESETS = await api('/krea/api/presets'); } catch (e) { /* */ }
    fillModels(); fillPresets();
  } else if (st.state === 'error' && st.time && Date.now() / 1000 - st.time < 120) {
    toast('Копия не получилась: ' + (st.error || ''), 9000);
  }
  fp8Ui();
}

/* ---- сколько на самом деле рисует кадр: запоминаем по прошлым заказам ---- */
const SPEED_KEY = 'krea-speed-v1';
function speedKey(model, quality, ref) { return (isTurbo(model) ? 't' : 'r') + '|' + (/fp8/i.test(model || '') ? 'f8' : 'bf') + '|' + quality + '|' + (ref ? 'ref' : '-'); }
function perFrame(model, quality, ref, exact) {
  let m = {}; try { m = JSON.parse(localStorage.getItem(SPEED_KEY) || '{}'); } catch (e) { /* */ }
  const v = m[speedKey(model, quality, ref)];
  if (v || exact) return v || 0;
  return m[speedKey(model, quality, !ref)] || 0;
}
function rememberSpeed(meta, sec) {
  if (meta && meta.finish) return;
  if (meta && (twoPass(meta.shot) || (meta.char && meta.char.two))) return;   // два прохода — не портим замеры обычного кадра
  if (!meta || !meta.model || !(sec > 2) || sec > 3600) return;
  let m = {}; try { m = JSON.parse(localStorage.getItem(SPEED_KEY) || '{}'); } catch (e) { /* */ }
  const k = speedKey(meta.model, meta.quality || '2k', !!meta.ref);
  m[k] = m[k] ? m[k] * 0.6 + sec * 0.4 : sec;
  try { localStorage.setItem(SPEED_KEY, JSON.stringify(m)); } catch (e) { /* */ }
}
function loraOptions(sel, cur) {
  sel.innerHTML = '';
  const list = INFO.loras.includes(cur) || !cur ? INFO.loras : [cur, ...INFO.loras];
  for (const l of list) { const o = el('option', null, niceIn(l, list)); o.value = l; o.title = short(l); sel.appendChild(o); }
  sel.value = cur || '';
}
function renderLoras() {
  const box = $('loras'); box.innerHTML = '';
  $('lorasEmpty').hidden = S.loras.length > 0; UI.sync();
  S.loras.forEach((l, i) => {
    const row = el('div', 'lora' + (l.on ? '' : ' off'));
    const l1 = el('div', 'l1'), l2 = el('div', 'l2');
    const sel = el('select'); loraOptions(sel, l.name); sel.title = l.name;
    sel.onchange = () => { l.name = sel.value; presetDirty(); };
    const tg = el('button', 'tg' + (l.on ? ' on' : '')); tg.title = 'Включить / выключить, не удаляя';
    tg.onclick = () => { l.on = !l.on; renderLoras(); presetDirty(); };
    const rng = el('input'); rng.type = 'range'; rng.min = -0.5; rng.max = 2; rng.step = 0.05; rng.value = l.weight;
    const num = el('input'); num.type = 'number'; num.step = 0.05; num.value = l.weight;
    const del = el('button', 'del', '×'); del.title = 'Убрать лору';
    rng.oninput = () => { l.weight = +rng.value; num.value = l.weight; presetDirty(); };
    num.onchange = () => { l.weight = +num.value || 0; rng.value = l.weight; presetDirty(); };
    del.onclick = () => { S.loras.splice(i, 1); renderLoras(); presetDirty(); };
    l1.append(tg, sel, del);
    l2.append(rng, num);
    row.append(l1, l2);
    box.appendChild(row);
  });
}
function presetDirty() { S.preset = ''; $('preset').value = ''; saveSoon(); }
function fillPresets() {
  const sel = $('preset'); sel.innerHTML = '';
  const o0 = el('option', null, '— свои настройки —'); o0.value = ''; sel.appendChild(o0);
  for (const p of PRESETS) { const o = el('option', null, p.name); o.value = p.id; sel.appendChild(o); }
  sel.value = PRESETS.some(p => p.id === S.preset) ? S.preset : ''; UI.sync();
  $('presetDel').disabled = !PRESETS.some(p => p.id === sel.value && !p.builtin);
}
function applyPreset(id) {
  const p = PRESETS.find(x => x.id === id); if (!p) return;
  S.preset = id; S.model = p.model; S.loras = JSON.parse(JSON.stringify(p.loras || []));
  fillModels(); renderLoras(); fillPresets(); saveSoon();
}
function ask(title, value) {
  return new Promise(res => {
    $('dlgTitle').textContent = title; $('dlgText').hidden = true; $('dlgInput').hidden = false;
    $('dlgYes').textContent = 'Сохранить'; $('dlgYes').classList.remove('red');
    $('dlgInput').value = value || ''; $('dlg').hidden = false; $('dlgInput').focus(); $('dlgInput').select();
    const done = v => { $('dlg').hidden = true; $('dlgYes').onclick = $('dlgNo').onclick = $('dlgInput').onkeydown = null; res(v); };
    $('dlgYes').onclick = () => done($('dlgInput').value.trim());
    $('dlgNo').onclick = () => done(null);
    $('dlgInput').onkeydown = e => { if (e.key === 'Enter') done($('dlgInput').value.trim()); if (e.key === 'Escape') done(null); };
  });
}
function confirmBox(title, text, yes, red) {
  return new Promise(res => {
    $('dlgTitle').textContent = title; $('dlgText').textContent = text || ''; $('dlgText').hidden = !text;
    $('dlgInput').hidden = true; $('dlgYes').textContent = yes || 'Да'; $('dlgYes').classList.toggle('red', !!red);
    $('dlg').hidden = false; $('dlgNo').focus();
    const done = v => { $('dlg').hidden = true; document.removeEventListener('keydown', key, true); $('dlgYes').onclick = $('dlgNo').onclick = null; res(v); };
    const key = e => { if (e.key === 'Escape') { e.stopPropagation(); done(false); } };
    document.addEventListener('keydown', key, true);
    $('dlgYes').onclick = () => done(true);
    $('dlgNo').onclick = () => done(false);
  });
}
async function savePreset() {
  const auto = short(S.model).replace(/_.*$/, '') + (S.loras.filter(l => l.on).map(l => ' + ' + short(l.name).split(/[-_]/)[0] + ' ' + l.weight).join(''));
  const name = await ask('Название пресета', auto); if (!name) return;
  const id = 'p' + Date.now().toString(36);
  PRESETS.push({ id, name, model: S.model, loras: JSON.parse(JSON.stringify(S.loras)) });
  await api('/krea/api/presets', PRESETS.filter(p => !p.builtin));
  S.preset = id; fillPresets(); saveSoon(); toast('Пресет сохранён: ' + name);
}
async function delPreset() {
  const p = PRESETS.find(x => x.id === $('preset').value); if (!p || p.builtin) return;
  PRESETS = PRESETS.filter(x => x !== p);
  await api('/krea/api/presets', PRESETS.filter(x => !x.builtin));
  S.preset = ''; fillPresets(); saveSoon(); toast('Пресет удалён: ' + p.name);
}

/* ---------------------------------------------------------------- реф */
async function upload(blob, name) {
  const fd = new FormData();
  fd.append('image', blob, name || ('ref_' + Date.now() + '.png'));
  fd.append('overwrite', 'false');
  const r = await fetch('/upload/image', { method: 'POST', body: fd });
  if (!r.ok) throw new Error('не загрузилась картинка');
  const d = await r.json();
  return d.subfolder ? d.subfolder + '/' + d.name : d.name;
}
function imgSize(url) {
  return new Promise(res => { const i = new Image(); i.onload = () => res([i.naturalWidth, i.naturalHeight]); i.onerror = () => res([0, 0]); i.src = url; });
}
async function setRef(blob, fname) {
  if (!blob || !/^image\//.test(blob.type || 'image/')) return;
  try {
    $('refTxt').textContent = 'Загружаю…';
    const name = await upload(blob, fname);
    const url = viewUrl({ filename: name.split('/').pop(), subfolder: name.includes('/') ? name.split('/')[0] : '', type: 'input' });
    const [w, h] = await imgSize(url);
    S.ref = { name, w, h, url };
    if (S.format !== 'ref') { S.format = 'ref'; segSet('format', 'ref'); }
    renderRef(); saveSoon();
  } catch (e) { toast('Реф не загрузился: ' + e.message); renderRef(); }
}
function renderRef() {
  const has = !!S.ref;
  $('refImg').hidden = !has; $('refClear').hidden = !has; $('refTxt').hidden = has; $('refOpts').hidden = !has;
  $('refTxt').textContent = PAD.on ? 'Нажми и выбери картинку. Можно и перетащить' : 'Брось сюда картинку с нужной позой, кликни или вставь Ctrl+V';
  if (has) $('refImg').src = S.ref.url;
  const like = has || !!SKETCH.size();
  $('fmtRef').disabled = !like; $('fmtRef').textContent = SKETCH.size() ? 'как набросок' : 'как поза';
  if (!like && S.format === 'ref') { S.format = '3:4'; segSet('format', '3:4'); }
  CHARACTER.draw();
  $('strength').value = S.strength; $('strengthOut').textContent = (+S.strength).toFixed(2);
  sizeHint();
}
function dropZone(zone, onImage) {
  zone.addEventListener('dragover', e => { e.preventDefault(); zone.classList.add('over'); });
  zone.addEventListener('dragleave', () => zone.classList.remove('over'));
  zone.addEventListener('drop', async e => {
    e.preventDefault(); zone.classList.remove('over');
    const f = [...(e.dataTransfer.files || [])].find(x => /^image\//.test(x.type));
    if (f) return onImage(f, f.name);
    const url = e.dataTransfer.getData('text/uri-list') || e.dataTransfer.getData('text/plain');
    if (url && /^\/view\?|^https?:\/\/127\.0\.0\.1/.test(url) || url && url.startsWith(location.origin + '/view?')) {
      const b = await (await fetch(url)).blob(); onImage(b, 'from_gallery.png');
    }
  });
}

/* ---------------------------------------------------------------- размер */
function curSize() {
  let f = S.format;
  const like = SKETCH.size() || S.ref;
  if (f === 'ref' && like && like.w) {
    const r = like.w / like.h;
    f = Object.keys(FMT).reduce((a, b) => Math.abs(FMT[b][0] / FMT[b][1] - r) < Math.abs(FMT[a][0] / FMT[a][1] - r) ? b : a);
  }
  let [w, h] = FMT[f] || FMT['3:4'];
  PALETTE.aspect(w / h); HAZE.draw(); CHARACTER.seats();
  if (S.quality === '1k') { w /= 2; h /= 2; }
  return [w, h, f];
}
function sizeHint() {
  UI.sync();
  const [w, h, f] = curSize();
  const ref = !!(S.ref && isTurbo(S.model));
  const measured = perFrame(S.model, S.quality, ref);
  const per = measured || (isTurbo(S.model) ? (ref ? 50 : 40) : 270) * (S.quality === '1k' ? 0.35 : 1);
  const sk = SKETCH.active();
  $('shotRow').classList.toggle('dim', ref || sk); $('shotHint').hidden = !ref && !sk; $('shotHint').textContent = 'кадрирование задаёт ' + (sk ? 'набросок' : 'реф');
  const zoom = !ref && !sk && (twoPass(S.shot) || (CHARACTER.order() || {}).two) ? (S.quality === '1k' ? 1.7 : 1.2) : 1;
  const n = S.mode === 'compare' ? cmpWeights().length * S.cmp.seeds * Math.max(1, S.cmp.loras.length) : S.count;
  const sec = Math.round(per * n * zoom);
  $('sizeHint').textContent = `${w}×${h}${S.format === 'ref' ? ' (' + f + ')' : ''} · ${S.mode === 'compare' ? n + ' шт. ' : ''}≈ ${sec < 90 ? sec + ' с' : Math.round(sec / 60) + ' мин'}`;
}
function cmpWeights() {
  return String(S.cmp.weights || '').split(/[,;\s]+/).map(x => parseFloat(x.replace(',', '.'))).filter(x => !isNaN(x)).slice(0, 10);
}

/* ---------------------------------------------------------------- заказ */
// «Стиль ВН» (style.py). У картинок до 1.14 отметки нет — для них остаётся то, что сейчас в окне
const vnOf = m => m.vn == null ? {} : { vn: m.vn };
function vnUi() { $('vnOn').classList.toggle('on', S.vn !== false); $('vnOn').setAttribute('aria-pressed', S.vn !== false); }
function orderBody(extra = {}) {
  S.prompt = $('prompt').value;
  const b = {
    kind: 'draw', client_id: CID, prompt: S.prompt, model: S.model, loras: S.loras.filter(l => l.on && l.name),
    preset: S.preset, format: S.format, quality: S.quality, count: S.count,
    seed: S.seed === '' ? null : +S.seed, steps: S.steps === '' ? null : +S.steps, cfg: S.cfg === '' ? null : +S.cfg,
    negative: S.negative || null,
    ref: S.ref && isTurbo(S.model) ? S.ref.name : '', control: S.control, strength: +S.strength,
    palette: PALETTE.order(S.pal), haze: HAZE.order(S.haze), light: S.light || null, shot: S.shot || null, char: CHARACTER.order(), cost: COSTUME.order(), sketch: SKETCH.order(), vn: S.vn !== false,
  };
  if (S.mode === 'compare') b.compare = { loras: S.cmp.loras.filter(Boolean), weights: cmpWeights(), seeds: S.cmp.seeds };
  Object.assign(b, extra);
  if (b.ref && (b.char || b.cost)) b.control = 'depth';   // со слотами героя и костюма позу держит только глубина
  return b;
}
async function submit(body) {
  if (!body.prompt.trim()) { toast('Напиши промпт или возьми его с картинки: «Промпт по картинке»'); $('prompt').focus(); return; }
  if (body.compare && !body.compare.weights.length) { toast('Впиши веса для сравнения, например: 0, 0.5, 1'); return; }
  if (body.compare && !body.compare.loras.length) { toast('Выбери лору для сравнения'); return; }
  $('go').disabled = true;
  try {
    const r = await api('/krea/api/queue', body);
    const meta = { prompt: body.prompt, model: body.model, loras: body.loras, w: r.w, h: r.h, format: r.format, ref: body.ref,
                   control: body.control, strength: body.strength, palette: body.palette, haze: body.haze, light: body.light, shot: body.ref || body.sketch ? null : body.shot, char: body.char, cost: body.cost, sketch: body.sketch, vn: body.vn, compare: !!body.compare, quality: body.quality };
    const g = makeGroup(meta, true);
    r.ids.forEach((id, i) => {
      const cell = waitCell(g, r.w, r.h, (r.labels || [])[i] || '');
      jobs.set(id, { kind: 'draw', cell, meta: Object.assign({}, meta, { label: cell.dataset.label, seed: (r.seeds || [])[i], cols: r.cols || null }) });
    });
    if (body.compare) g.querySelector('.grid').classList.add('cmpRow'), g.querySelector('.grid').style.setProperty('--cols', r.cols || body.compare.weights.length), addSheetBtn(g);
    $('results').prepend(g);
    pollQueue();
  } catch (e) { toast('Не получилось: ' + e.message, 6000); }
  finally { $('go').disabled = false; }
}
function renderCmpLoras() {
  const box = $('cmpLoras'); box.innerHTML = '';
  if (!S.cmp.loras.length) S.cmp.loras = [INFO.loras[0] || ''];
  S.cmp.loras.forEach((name, i) => {
    const slot = el('div', 'slot'), sel = el('select');
    loraOptions(sel, name);
    sel.onchange = () => { S.cmp.loras[i] = sel.value; saveSoon(); };
    slot.appendChild(sel);
    if (S.cmp.loras.length > 1) {
      const x = el('button', 'x', '×'); x.title = 'Убрать из сравнения';
      x.onclick = () => { S.cmp.loras.splice(i, 1); renderCmpLoras(); sizeHint(); saveSoon(); };
      slot.appendChild(x);
    }
    box.appendChild(slot);
  });
  $('cmpAdd').disabled = S.cmp.loras.length >= 4 || S.cmp.loras.length >= INFO.loras.length;
}

/* ---------------------------------------------------------------- описать картинку */
// Qwen3-VL иногда начинает ответ со служебного хвоста шаблона чата («assistant», <think>…</think>,
// «Prompt:», кавычки) — в промпт это не должно попадать
function cleanDescribed(t) {
  let s = String(t || '');
  s = s.replace(/<think>[\s\S]*?<\/think>/gi, '').replace(/<\|[^|>]*\|>/g, ' ');
  for (let i = 0; i < 3; i++) {
    const before = s;
    s = s.replace(/^\s*(assistant|user|system|model)\b\s*[:\-]?\s*/i, '')
         .replace(/^\s*(prompt|image prompt|here is (the|a) prompt[^:]*)\s*:\s*/i, '');
    if (s === before) break;
  }
  s = s.trim().replace(/^["«“]+|["»”]+$/g, '').trim();
  s = s.replace(/\b(?:No|There are no) (?:people|characters|figures)[^.]*\.\s*/gi, '').replace(/\b(?:blurred|blurry|out-of-focus) /gi, '').replace(/,? (?:which (?:is|are) )?(?:slightly |softly )?out of focus/gi, '');
  return s.replace(/\s*\n+\s*/g, ' ').replace(/ {2,}/g, ' ');
}
function describeOnce(imageName, attempt, extra) {
  return api('/krea/api/queue', { kind: 'describe', client_id: CID, image: imageName, attempt: attempt || 0, ...extra }).then(r => new Promise((resolve, reject) => {
    const pre = r.prefix || '';
    jobs.set(r.ids[0], { kind: 'describe', resolve: t => { t = cleanDescribed(t); resolve(pre ? (pre + (/^[\s,.;:]/.test(t) ? '' : ' ') + t).trim() : t); }, reject });
    setTimeout(() => { if (jobs.has(r.ids[0])) { jobs.delete(r.ids[0]); reject(new Error('слишком долго — загляни в Журнал (меню ⋯)')); } }, 240000);
  }));
}
async function describe(imageName, btn, extra) {
  const old = btn && btn.textContent;
  if (btn) { btn.disabled = true; btn.textContent = 'Смотрю на картинку…'; }
  try {
    jlog('описание: ' + imageName);
    let text = '';
    // 0 — обычная просьба; 1, 2 — запасные: нейтральная просьба, начало ответа вписано за модель, другой масштаб
    for (let a = 0; a <= 2; a++) {
      try { text = await describeOnce(imageName, a, extra); break; }
      catch (e) {
        if (!/пуст/.test(e.message) || a === 2) {
          if (/пуст/.test(e.message)) throw new Error('модель трижды промолчала на этой картинке — напиши промпт сама или опиши её в облаке');
          throw e;
        }
        jlog('описание: модель промолчала (попытка ' + (a + 1) + '), пробую по-другому');
        if (btn) btn.textContent = 'Пробую по-другому (' + (a + 2) + '/3)…';
      }
    }
    jlog('описание готово: ' + text.length + ' знаков');
    const ta = $('prompt'); ta.focus(); ta.select();
    if (!document.execCommand('insertText', false, text)) ta.value = text;
    saveSoon();
    toast('Промпт по картинке готов. Прежний — Ctrl+Z.');
  } catch (e) { jlog('описание не вышло: ' + e.message, true); toast('Не описала: ' + e.message, 7000); }
  finally { if (btn) { btn.disabled = false; btn.textContent = old; } }
}
async function describeBlob(blob, name) {
  try { describe(await upload(blob, name || 'describe.png'), $('describeAny')); } catch (e) { toast(e.message); }
}

/* ---------------------------------------------------------------- картинки */
function chipsFor(m) {
  const c = [];
  if (m.model) c.push(nice(m.model));
  for (const l of m.loras || []) c.push(nice(l.name) + ' ' + l.weight);
  if (m.w) c.push(m.w + '×' + m.h);
  if (m.ref) c.push('поза: ' + ({ depth: 'глубина', pose: 'скелет', both: 'обе' }[m.control] || m.control) + ' ' + (+m.strength).toFixed(2));
  return c;
}
function makeGroup(m, fresh) {
  const g = el('div', 'group'); g.dataset.group = m.group || '';
  const head = el('div', 'ghead');
  const left = el('div');
  left.appendChild(el('div', 'gprompt', m.prompt || ''));
  const chips = el('div', 'chips');
  for (const c of chipsFor(m)) chips.appendChild(el('span', 'chip', c));
  if (m.char) {
    const ch = el('span', 'chip charChip'), who = [m.char, m.char.two].filter(Boolean);
    for (const x of who) { const i = el('img'); i.src = viewUrl({ filename: x.name.split('/').pop(), subfolder: x.name.split('/').slice(0, -1).join('/'), type: 'input' }); i.alt = ''; i.onerror = () => i.remove(); ch.append(i); }
    ch.append((who.length > 1 ? 'двое ' : 'герой ') + (+m.char.strength).toFixed(2)); ch.title = who.map(x => x.desc || '').join('\n\n'); chips.appendChild(ch);
  }
  if (m.from) chips.prepend(el('span', 'chip finChip', 'черновик Claude'));
  if (m.sketch) chips.appendChild(el('span', 'chip', SKETCH.chip(m.sketch)));
  if (m.cost) chips.appendChild(COSTUME.chip(m.cost));
  if (m.finish) chips.appendChild(el('span', 'chip finChip', 'доведено до ' + m.finish.size.toUpperCase() + ' · ' + (FIN_STR[m.finish.strength] || '')));
  if (m.shot) chips.appendChild(el('span', 'chip', 'план: ' + (SHOTS[m.shot] || m.shot)));
  if (m.light) chips.appendChild(el('span', 'chip', 'свет: ' + LIGHTS.name(m.light)));
  if (m.palette) chips.appendChild(PALETTE.chip(m.palette));
  if (m.haze) chips.appendChild(el('span', 'chip', HAZE.label(m.haze)));
  left.appendChild(chips);
  left.firstChild.title = 'Клик — вставить этот промпт';
  left.firstChild.onclick = () => { setPrompt(m.prompt || ''); toast('Промпт вставлен (прежний — Ctrl+Z)'); };
  const btns = el('div', 'gbtns');
  const reuse = el('button', 'mini', 'Взять настройки');
  reuse.title = 'Промпт, модель, лоры, формат — как у этой пачки';
  reuse.onclick = () => takeSettings(m);
  const again = el('button', 'mini', 'Ещё раз');
  again.title = 'Нарисовать столько же с новыми сидами';
  again.onclick = () => submit(orderBody({ prompt: m.prompt || '', model: m.model || S.model, loras: m.loras || [], seed: null,
    ref: m.ref || '', control: m.control || 'depth', strength: m.strength != null ? m.strength : 1, palette: m.palette || null, haze: m.haze || null, light: m.light || null, shot: m.shot || null, char: m.char || null, cost: m.cost || null, sketch: m.sketch || null, ...vnOf(m),
    format: m.format || S.format, quality: m.quality || S.quality, count: Math.max(1, g.querySelectorAll('.cell').length) , compare: undefined }));
  if (!m.compare && !m.finish) btns.append(again);
  btns.append(reuse);
  const del = el('button', 'mini danger'); del.append(ico('trash-2'));
  del.title = 'Убрать всю эту пачку в Корзину Windows';
  del.onclick = async () => {
    const cells = [...g.querySelectorAll('.cell')].filter(c => c._im);
    if (!cells.length) return;
    if (!await confirmBox('Убрать пачку в Корзину?', `Картинок: ${cells.length}. Вернуть можно из Корзины Windows.`, 'В корзину', true)) return;
    trashCells(cells);
  };
  btns.append(del);
  head.append(left, btns);
  g.appendChild(head);
  g.appendChild(el('div', 'grid'));
  g.style.setProperty('--ar', `${m.w || 3}/${m.h || 4}`);
  if (fresh) g.classList.add('fresh');
  return g;
}
function waitCell(g, w, h, label) {
  const c = el('div', 'cell wait', 'в очереди…');
  c.dataset.label = label || '';
  c.appendChild(el('i', 'bar'));
  g.querySelector('.grid').appendChild(c);
  return c;
}
function fillCell(c, im, meta) {
  c.className = 'cell'; c.textContent = '';
  const img = el('img'); img.src = thumbUrl(im); img.loading = 'lazy'; img.decoding = 'async'; img.draggable = true;
  img.onerror = () => { if (img.src.indexOf('/view?') < 0) img.src = viewUrl(im); };
  // тащим полный PNG, а не превью: в реф, в Проявку, на рабочий стол
  img.addEventListener('dragstart', e => {
    const full = location.origin + viewUrl(im);
    e.dataTransfer.setData('text/uri-list', full);
    e.dataTransfer.setData('text/plain', full);
    e.dataTransfer.setData('DownloadURL', 'image/png:' + im.filename + ':' + full);
  });
  c.appendChild(img);
  if (meta && meta.label) c.appendChild(el('div', 'lab', meta.label));
  c._im = im; c._meta = meta || {};
  const acts = el('div', 'acts');
  const mk = (t, title, fn) => { const b = el('button'); b.append(ico(t)); b.title = title; b.onclick = e => { e.stopPropagation(); fn(); }; acts.appendChild(b); };
  if (PAD.on) mk('share', 'Сохранить или отправить', () => PAD.share(viewUrl(im), im.filename));
  mk('copy', 'Копировать (потом Ctrl+V в Проявку)', () => copyCell(c));
  if (canFinish(meta)) mk('sparkles', 'Довести до 2K с деталями', () => askFinish(c));
  if (!PAD.on) mk('person-standing', 'Взять позу', () => asRef(c));
  if (!PAD.on) mk('folder-open', 'Показать в папке', () => api('/krea/api/open', { subfolder: im.subfolder, filename: im.filename }).catch(e => toast(e.message)));
  mk('trash-2', 'В Корзину Windows', () => trashCells([c]));
  c.appendChild(acts);
  c.onclick = () => openViewer(c);
  $('emptyState').hidden = true;
}
function addSheetBtn(g) {
  const b = el('button', 'mini', 'Сохранить листом');
  b.title = 'Склеить сравнение в одну картинку с подписями';
  b.onclick = async () => {
    const cells = [...g.querySelectorAll('.cell')].filter(c => c._im);
    if (!cells.length) return toast('Ещё ничего не готово');
    const cols = parseInt(getComputedStyle(g.querySelector('.grid')).getPropertyValue('--cols')) || cells.length;
    try {
      await api('/krea/api/sheet', { cols, title: (cells[0]._meta.prompt || '').slice(0, 140),
        items: cells.map(c => ({ subfolder: c._im.subfolder, filename: c._im.filename, label: c._meta.label || '' })) });
      toast('Лист сохранён и открыт в папке');
    } catch (e) { toast('Не склеилось: ' + e.message); }
  };
  g.querySelector('.gbtns').prepend(b);
}
/** реф позы из настроек готовой картинки; размер узнаём, когда картинка откроется */
function refFrom(name) {
  if (!name) return null;
  if (S.ref && S.ref.name === name) return S.ref;
  const r = { name, w: 0, h: 0, url: viewUrl({ filename: name.split('/').pop(), subfolder: name.split('/').slice(0, -1).join('/'), type: 'input' }) };
  imgSize(r.url).then(([w, h]) => {
    if (S.ref !== r) return;
    if (!w) { S.ref = null; toast('Рефа позы этой картинки уже нет на диске', 6000); }
    else { r.w = w; r.h = h; }
    renderRef(); saveSoon();
  });
  return r;
}
function takeSettings(m) {
  if (m.prompt) $('prompt').value = m.prompt;
  if (m.model) S.model = m.model;
  if (m.loras) S.loras = m.loras.map(l => ({ name: l.name, weight: l.weight, on: true }));
  if (m.format && FMT[m.format]) { S.format = m.format; segSet('format', m.format); }
  if (m.quality) { S.quality = m.quality; segSet('quality', m.quality); }
  if (m.control) S.control = m.control;
  if (m.strength != null) S.strength = m.strength;
  const hadRef = !!S.ref && !m.ref;
  S.ref = refFrom(m.ref);   // раньше слотов: «Персонаж» смотрит, те же ли это лица
  if (m.palette) Object.assign(S.pal, JSON.parse(JSON.stringify(m.palette))); else S.pal.on = false;
  S.haze = HAZE.from(m.haze); S.light = m.light || ''; LIGHTS.show(S.light); S.shot = m.shot || ''; segSet('shot', S.shot); CHARACTER.show(CHARACTER.from(m.char)); COSTUME.show(COSTUME.from(m.cost)); SKETCH.show(SKETCH.from(m.sketch));
  PALETTE.show(S.pal); HAZE.show(S.haze);
  Object.assign(S, vnOf(m)); vnUi();
  S.preset = '';
  fillModels(); renderLoras(); fillPresets(); renderRef(); saveSoon();
  toast('Настройки взяты' + (m.seed ? ' (сид ' + m.seed + ' — впиши, если нужен тот же)' : '') + (hadRef ? '. Реф позы убрала: эта картинка нарисована без него' : ''));
}

/* --- довести до 2K с дорисовкой деталей (finish.py). 4K сервер умеет, в окне его нет: работаем в 2K --- */
const FIN_STR = { soft: 'бережно', mid: 'обычно', bold: 'смело' };
const longSide = m => Math.max((m || {}).w || 0, (m || {}).h || 0);
const canFinish = m => !!INFO.finish && longSide(m) > 0 && longSide(m) < 1950;
let finCell = null;
function finHint() {
  const m = finCell._meta, k = 2048 / longSide(m);
  const step = Math.max(0.3, ((perFrame(S.model, '2k', false) || 25) - 4) / 8);   // один шаг кадра 2K
  const sec = Math.round(5 * step + 1);
  $('finWhat').textContent = { soft: 'Ближе всего к черновику, просто чётче.', mid: 'Чётче и с новой фактурой, лицо почти не меняется.', bold: 'Заметно дорисовывает узоры и фактуру. Лицо и цвет глаз могут поменяться.' }[S.fin.str];
  $('finHint').textContent = `${m.w}×${m.h} → ${Math.round(m.w * k / 16) * 16}×${Math.round(m.h * k / 16) * 16} · примерно ${fmtSec(sec)}`;
}
function askFinish(c) {
  finCell = c;
  segSet('finStr', S.fin.str); finHint();
  $('finDlg').hidden = false; $('finYes').focus();
}
async function runFinish() {
  const c = finCell; $('finDlg').hidden = true;
  if (!c || !c._im) return;
  try {
    const r = await api('/krea/api/queue', { kind: 'finish', client_id: CID, subfolder: c._im.subfolder, filename: c._im.filename, size: '2k', strength: S.fin.str });
    const g = makeGroup(r.meta, true);
    jobs.set(r.ids[0], { kind: 'draw', cell: waitCell(g, r.meta.w, r.meta.h, ''), meta: r.meta });
    $('results').prepend(g); $('viewer').hidden = true;
    toast('Довожу до 2K — появится сверху'); pollQueue();
  } catch (e) { toast('Не получилось: ' + e.message, 6000); }
}

/* --- в корзину --- */
function dropCellFromDom(c) {
  const g = c.closest('.group'); c.remove();
  if (g && !g.querySelector('.cell')) g.remove();
}
async function trashCells(cells) {
  const items = cells.map(c => ({ subfolder: c._im.subfolder, filename: c._im.filename }));
  try {
    const r = await api('/krea/api/trash', { items });
    cells.forEach(dropCellFromDom);
    forgetHist(items);
    $('emptyState').hidden = !!document.querySelector('.group');
    toast(r.removed === items.length ? (items.length === 1 ? 'Убрала в Корзину' : `Убрала в Корзину: ${items.length}`)
                                     : `Убрала ${r.removed} из ${items.length} — остальные не дались (открыты где-то?)`, 5000);
    jlog('в корзину: ' + r.removed + ' из ' + items.length);
  } catch (e) { toast('Не убрала: ' + e.message, 6000); }
}
function forgetHist(items) {
  const k = new Set(items.map(i => i.subfolder + '/' + i.filename));
  HIST = HIST.map(g => g.filter(it => !k.has(it.subfolder + '/' + it.filename))).filter(g => g.length);
}
async function clearAll() {
  const n = HIST.reduce((a, g) => a + g.length, 0), more = n >= 400 ? ' и больше' : '';
  if (!n && !document.querySelector('.cell img')) return toast('Очищать нечего — картинок нет');
  const ok = await confirmBox('Очистить все картинки?',
    `Все картинки студии (${n || 'все'}${more}) и листы сравнения уйдут в Корзину Windows — оттуда их можно вернуть.\nТо, что сейчас рисуется, останется.`,
    'Очистить всё', true);
  if (!ok) return;
  try {
    const r = await api('/krea/api/trash', { all: true });
    for (const g of [...document.querySelectorAll('.group')]) {
      for (const c of [...g.querySelectorAll('.cell')]) if (c._im || c.classList.contains('err')) c.remove();
      if (!g.querySelector('.cell')) g.remove();
    }
    HIST = []; histShown = 0; $('moreHist').hidden = true;
    $('emptyState').hidden = !!document.querySelector('.group');
    toast(`Готово: в Корзине ${r.removed} шт.` + (r.removed < r.asked ? ` (${r.asked - r.removed} не дались — открыты где-то?)` : ''), 5000);
    jlog('очистка: ' + r.removed + ' из ' + r.asked);
  } catch (e) { toast('Не очистила: ' + e.message, 6000); }
}

/* --- промпт: стереть, библиотека --- */
function setPrompt(text) {
  const ta = $('prompt'); ta.focus(); ta.select();
  // через insertText — чтобы Ctrl+Z возвращал прежний
  if (!document.execCommand(text ? 'insertText' : 'delete', false, text)) ta.value = text;
  if (ta.value !== text) ta.value = text;
  saveSoon();
}
let LIB = [];
async function loadLib() { try { LIB = await api('/krea/api/prompts') || []; } catch (e) { LIB = []; } }
function saveLib() { return api('/krea/api/prompts', LIB).catch(e => toast('Библиотека не сохранилась: ' + e.message)); }
function renderLib() {
  const q = $('libSearch').value.trim().toLowerCase();
  const box = $('libList'); box.innerHTML = '';
  const list = LIB.filter(x => !q || (x.name + ' ' + x.text).toLowerCase().includes(q));
  for (const it of list) {
    const d = el('div', 'li'); d.title = 'Клик — вставить в поле промпта (прежний — Ctrl+Z)';
    d.appendChild(el('b', null, it.name || it.text.slice(0, 50)));
    const ops = el('div', 'ops');
    const ren = el('button', 'mini', '✎'); ren.title = 'Переименовать';
    ren.onclick = async e => { e.stopPropagation(); const n = await ask('Название промпта', it.name); if (n) { it.name = n; await saveLib(); renderLib(); } };
    const upd = el('button', 'mini', '⟳'); upd.title = 'Заменить текст на тот, что сейчас в поле';
    upd.onclick = async e => {
      e.stopPropagation(); const t = $('prompt').value.trim(); if (!t) return toast('Поле промпта пустое');
      if (!await confirmBox('Обновить «' + (it.name || '') + '»?', 'Текст в библиотеке заменится на тот, что сейчас в поле промпта.', 'Обновить')) return;
      it.text = t; await saveLib(); renderLib(); toast('Обновила');
    };
    const del = el('button', 'mini danger', '×'); del.title = 'Удалить из библиотеки';
    del.onclick = async e => {
      e.stopPropagation();
      if (!await confirmBox('Удалить «' + (it.name || '') + '»?', 'Только из библиотеки — картинки не трогаю.', 'Удалить', true)) return;
      LIB = LIB.filter(x => x !== it); await saveLib(); renderLib();
    };
    ops.append(ren, upd, del); d.appendChild(ops);
    d.appendChild(el('div', 'tx', it.text));
    d.onclick = () => { setPrompt(it.text); toggleLib(false); toast('Вставила «' + (it.name || 'промпт') + '» (прежний — Ctrl+Z)'); };
    box.appendChild(d);
  }
  $('libEmpty').hidden = list.length > 0;
  $('libEmpty').textContent = LIB.length ? 'Ничего не нашлось.' : 'Пока пусто. Напиши промпт и нажми «Сохранить текущий».';
}
async function toggleLib(on) {
  on = on == null ? $('libPanel').hidden : on;
  $('libPanel').hidden = !on;
  if (on) { await loadLib(); renderLib(); $('libSearch').focus(); }
}
async function libSaveCurrent() {
  const t = $('prompt').value.trim();
  if (!t) return toast('Поле промпта пустое — сохранять нечего');
  await loadLib();
  const same = LIB.find(x => x.text.trim() === t);
  if (same) return toast('Такой уже есть: «' + same.name + '»');
  const name = await ask('Название промпта', t.split(/\s+/).slice(0, 6).join(' ').replace(/[.,;:]+$/, ''));
  if (!name) return;
  LIB.unshift({ id: Date.now().toString(36), name, text: t, t: Math.floor(Date.now() / 1000) });
  await saveLib(); renderLib(); toast('Сохранила в библиотеку: ' + name);
}

/* --- история с диска --- */
let HIST = [], histShown = 0;
// черновики из ящика (Claude) рисуются не из окна: когда такой заказ ушёл из очереди, показываем его сверху
const foreign = new Set();
async function pullForeign() {
  let list; try { list = await api('/krea/api/gallery?limit=40'); } catch (e) { return; }
  const key = i => i.subfolder + '/' + i.filename;
  const have = new Set([...document.querySelectorAll('.cell')].filter(c => c._im).map(c => key(c._im)));
  for (const g of HIST) for (const i of g) have.add(key(i));
  for (const it of list.reverse()) {   // старые первыми: свежая пачка окажется выше
    const m = it.meta || {};
    if (!m.from || have.has(key(it))) continue;
    let g = [...document.querySelectorAll('.group')].find(x => x.dataset.group && x.dataset.group === m.group);
    if (!g) { g = makeGroup(m, true); $('results').prepend(g); }
    const c = el('div', 'cell'); g.querySelector('.grid').appendChild(c); fillCell(c, it, m);
  }
}
async function loadGallery() {
  try {
    const list = await api('/krea/api/gallery?limit=400');
    const groups = new Map();
    for (const it of list) {
      const key = (it.meta && it.meta.group) || (it.subfolder + '/' + it.filename.split('_').slice(0, 2).join('_'));
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(it);
    }
    HIST = [...groups.values()];
    if (!lastSeed && list[0] && list[0].meta && list[0].meta.seed) lastSeed = list[0].meta.seed;
    histShown = 0; showMoreHist();
  } catch (e) { /* истории может не быть */ }
}
function showMoreHist() {
  const part = HIST.slice(histShown, histShown + 12);
  for (const items of part) {
    items.sort((a, b) => ((a.meta || {}).index || 0) - ((b.meta || {}).index || 0));
    const m = Object.assign({}, items[0].meta || {});
    const g = makeGroup(m, false);
    for (const it of items) { const c = el('div', 'cell'); g.querySelector('.grid').appendChild(c); fillCell(c, it, it.meta); }
    if (m.compare) {
      const cols = m.cols || new Set(items.map(i => (i.meta || {}).label)).size;
      g.querySelector('.grid').classList.add('cmpRow'); g.querySelector('.grid').style.setProperty('--cols', cols); addSheetBtn(g);
    }
    $('results').appendChild(g);
  }
  histShown += part.length;
  $('emptyState').hidden = !!document.querySelector('.group');
  $('moreHist').hidden = histShown >= HIST.length;
}

/* ---------------------------------------------------------------- очередь */
async function pollQueue(force) {
  if (document.hidden && !force && !jobs.size) return;
  let q;
  try { q = await api('/queue'); } catch (e) { return; }
  const items = [...(q.queue_running || []).map(x => [x, true]), ...(q.queue_pending || []).sort((a, b) => a[0] - b[0]).map(x => [x, false])];
  const box = $('qList'); box.innerHTML = '';
  $('qStrip').hidden = items.length === 0;
  const now = new Set(items.map(([it]) => it[1])), gone = [...foreign].filter(id => !now.has(id));
  gone.forEach(id => foreign.delete(id));
  if (gone.length) pullForeign();
  $('qTitle').textContent = `Очередь · ${items.length}`;
  running = null;
  for (const [it, run] of items) {
    const pid = it[1], ex = it[3] || {}, tag = ex.krea_studio || {};
    if (run) running = pid;
    if (tag.from) foreign.add(pid);
    const d = el('div', 'qi' + (run ? ' run' : ''));
    const title = tag.kind === 'describe' ? 'Промпт по картинке' : (tag.prompt || (ex.client_id || '').includes('krea-studio') ? (tag.prompt || 'рисунок') : 'заказ из ящика (Claude)');
    d.appendChild(el('div', 't', title));
    const sub = (tag.from ? 'черновик Claude · ' : '') + (tag.total ? `${(tag.index || 0) + 1} из ${tag.total}${tag.label ? ' · ' + tag.label : ''}` : '');
    d.appendChild(el('div', 's', (run ? 'рисует' : 'ждёт') + (sub ? ' · ' + sub : '')));
    if (run) {
      const m = el('div', 'meter'), b = el('i'); m.appendChild(b); d.appendChild(m);
      const p = progress[pid]; b.style.width = p ? Math.round(100 * p[0] / p[1]) + '%' : '0%';
      d.dataset.pid = pid;
    }
    const x = el('button', 'x', '×'); x.title = run ? 'Остановить' : 'Убрать из очереди';
    x.onclick = () => cancel(pid, run);
    d.appendChild(x);
    box.appendChild(d);
  }
  const busy = items.length > 0;
  $('engine').textContent = busy ? `рисует… в очереди ${items.length}` : 'готова';
  $('engine').classList.toggle('busy', busy);
  for (const [id, j] of jobs) {
    if ((j.cell || j.kind === 'describe') && !items.some(([it]) => it[1] === id) && !j.checked) { j.checked = true; checkHistory(id); }
  }
}
async function cancel(pid, run) {
  try {
    if (run) await api('/interrupt', { prompt_id: pid });
    else await api('/queue', { delete: [pid] });
    const j = jobs.get(pid);
    if (j && j.cell) { j.cell.className = 'cell err'; j.cell.textContent = 'отменено'; jobs.delete(pid); }
  } catch (e) { toast(e.message); }
  pollQueue();
}
async function stopAll() {
  try { await api('/queue', { clear: true }); await api('/interrupt', {}); } catch (e) { /* */ }
  for (const [id, j] of jobs) if (j.cell) { j.cell.className = 'cell err'; j.cell.textContent = 'отменено'; jobs.delete(id); }
  pollQueue();
}
async function checkHistory(id) {
  // запасной путь, если сообщение по ws потерялось
  await new Promise(r => setTimeout(r, 1500));
  const j = jobs.get(id); if (!j) return;
  try {
    const h = await api('/history/' + id);
    const rec = h[id]; if (!rec) { j.checked = false; return; }
    finish(id, rec.outputs || {}, rec.status && rec.status.status_str === 'error' ? 'ошибка' : null, true);
  } catch (e) { j.checked = false; }
}
function finish(id, outputs, err, final) {
  const j = jobs.get(id); if (!j) return;
  if (j.kind === 'describe') {
    const vals = Object.values(outputs).filter(o => o && o.text);
    const t = vals.map(o => cleanDescribed(o.text[0])).find(Boolean);
    if (t) j.resolve(t);
    else if (err) j.reject(new Error(err));
    else if (vals.length || final) j.reject(new Error('модель вернула пустой текст'));
    else return;
    jobs.delete(id); return;
  }
  const im = Object.values(outputs).flatMap(o => o.images || []).find(i => i.type === 'output');
  if (im && j.t0) { rememberSpeed(j.meta, (Date.now() - j.t0) / 1000); sizeHint(); }
  if (im && j.meta && j.meta.seed) lastSeed = j.meta.seed;
  if (im) fillCell(j.cell, im, j.meta);
  else if (err) { j.cell.className = 'cell err'; j.cell.textContent = err; }
  else return;
  jobs.delete(id);
}

/* ---------------------------------------------------------------- журнал */
const JLOG = [];   // события самой студии
function jlog(msg, bad) {
  const t = new Date().toTimeString().slice(0, 8);
  JLOG.push({ t: Date.now(), line: t + '  студия: ' + msg, bad: !!bad });
  if (JLOG.length > 200) JLOG.shift();
  if (bad && $('logPanel').hidden) $('logBtn').classList.add('alert');
  if (!$('logPanel').hidden) renderLog();
}
let LOGSRV = [], logTimer = null;
async function pullLog() {
  try { LOGSRV = (await api('/krea/api/log')).lines || []; } catch (e) { /* */ }
  renderLog();
}
function renderLog() {
  const box = $('logBody');
  const atEnd = box.scrollTop + box.clientHeight >= box.scrollHeight - 30;
  const all = LOGSRV.map(x => ({ t: x.t * 1000, line: x.line, bad: x.bad })).concat(JLOG).sort((a, b) => a.t - b.t).slice(-300);
  box.textContent = '';
  for (const x of all) { const d = el('div', x.bad ? 'bad' : '', x.line); box.appendChild(d); }
  if (atEnd) box.scrollTop = box.scrollHeight;
}
function toggleLog(open) {
  const p = $('logPanel'); p.hidden = open === undefined ? !p.hidden : !open;
  $('logBtn').classList.remove('alert');
  clearInterval(logTimer);
  if (!p.hidden) { pullLog(); logTimer = setInterval(() => { if (!document.hidden) pullLog(); }, 2000); setTimeout(() => { $('logBody').scrollTop = 1e9; }, 50); }
}

/* ---------------------------------------------------------------- живые события */
function connectWs() {
  const ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws?clientId=${CID}`);
  ws.onmessage = ev => {
    if (typeof ev.data !== 'string') return;
    let m; try { m = JSON.parse(ev.data); } catch (e) { return; }
    const d = m.data || {};
    if (m.type === 'progress' && d.prompt_id) {
      progress[d.prompt_id] = [d.value, d.max];
      const j = jobs.get(d.prompt_id);
      if (j && j.cell) { j.cell.firstChild.textContent = `рисую ${d.value}/${d.max}`; const b = j.cell.querySelector('.bar'); if (b) b.style.width = Math.round(100 * d.value / d.max) + '%'; }
      const q = document.querySelector(`.qi[data-pid="${d.prompt_id}"] .meter i`); if (q) q.style.width = Math.round(100 * d.value / d.max) + '%';
    } else if (m.type === 'execution_start') {
      const j = jobs.get(d.prompt_id); if (j && j.cell) { j.cell.firstChild.textContent = 'начинаю…'; j.t0 = Date.now(); }
      pollQueue();
    } else if (m.type === 'executed' && d.prompt_id) {
      finish(d.prompt_id, { [d.node]: d.output || {} });
    } else if (m.type === 'execution_error') {
      jlog('ошибка: ' + (d.node_type || '') + ' — ' + (d.exception_message || ''), true);
      finish(d.prompt_id, {}, (d.exception_message || 'ошибка').slice(0, 160));
      toast('Ошибка: ' + (d.exception_message || '').slice(0, 200), 8000);
    } else if (m.type === 'execution_interrupted') {
      const j = jobs.get(d.prompt_id); if (j && j.cell) { j.cell.className = 'cell err'; j.cell.textContent = 'остановлено'; jobs.delete(d.prompt_id); }
    } else if (m.type === 'status') {
      pollQueue();
    }
  };
  ws.onclose = () => setTimeout(connectWs, 2000);
}

/* ---------------------------------------------------------------- просмотр */
let vCells = [], vIdx = 0;
function openViewer(c) {
  vCells = [...document.querySelectorAll('.cell')].filter(x => x._im);
  vIdx = vCells.indexOf(c); showV(); $('viewer').hidden = false;
}
function showV() {
  const c = vCells[vIdx]; if (!c) return;
  $('vImg').src = viewUrl(c._im);
  const m = c._meta || {};
  const bits = [];
  if (m.label) bits.push(m.label);
  if (m.seed) bits.push('сид ' + m.seed);
  bits.push(...chipsFor(m));
  if (m.char) bits.push((m.char.two ? 'двое героев ' : 'герой ') + (+m.char.strength).toFixed(2));
  if (m.cost) bits.push('костюм ' + (+m.cost.strength).toFixed(2));
  if (m.sketch) bits.push(SKETCH.chip(m.sketch));
  if (m.shot) bits.push('план: ' + (SHOTS[m.shot] || m.shot));
  if (m.light) bits.push('свет: ' + LIGHTS.name(m.light));
  if (m.haze) bits.push(HAZE.label(m.haze));
  if (m.finish) bits.push('доведено: ' + (FIN_STR[m.finish.strength] || ''));
  $('vBefore').hidden = !m.finish; $('vFinish').hidden = !canFinish(m);
  $('vPrompt').textContent = m.prompt || ''; $('vInfo').textContent = bits.join('\n');
}
function vStep(d) { if (!vCells.length) return; vIdx = (vIdx + d + vCells.length) % vCells.length; showV(); }
// «Черновик»: пока кнопка нажата, на том же месте и в том же размере — исходная картинка
function vBefore(on) {
  const c = vCells[vIdx], f = c && c._meta && c._meta.finish, i = $('vImg'); if (!f) return;
  if (on) { i.style.width = i.clientWidth + 'px'; i.style.height = i.clientHeight + 'px'; i.onerror = () => { i.onerror = null; vBefore(false); toast('Черновика уже нет на диске'); }; i.src = viewUrl(f.from); }
  else if (i.style.width) { i.onerror = null; i.style.width = i.style.height = ''; i.src = viewUrl(c._im); }
}
async function vCopy() { return copyCell(vCells[vIdx]); }
async function asRef(c) {
  const b = await (await fetch(viewUrl(c._im))).blob();
  UI.open('ref'); await setRef(b, 'ref_from_' + c._im.filename); toast('Взяла позу');
}
async function copyCell(c) {
  if (PAD.on) return PAD.copy(viewUrl(c._im));
  try {
    const b = await (await fetch(viewUrl(c._im))).blob();
    await navigator.clipboard.write([new ClipboardItem({ [b.type || 'image/png']: b })]);
    toast('Скопировано — вставляй в Проявку Ctrl+V');
  } catch (e) { toast('Не скопировалось: ' + e.message); }
}

/* ---------------------------------------------------------------- старт */
async function init() {
  let saved = {};
  try {
    INFO = await api('/krea/api/info');
    PRESETS = await api('/krea/api/presets');
    saved = await api('/krea/api/settings') || {};
    S = Object.assign(JSON.parse(JSON.stringify(DEF)), saved || {});
    S.cmp = Object.assign({}, DEF.cmp, S.cmp || {});
    S.fin = Object.assign({}, DEF.fin, S.fin || {});
    S.pal = Object.assign(PALETTE.def(), S.pal || {}); S.haze = HAZE.from(S.haze);
  } catch (e) { $('offline').hidden = false; PAD.lost(); setTimeout(init, 3000); return; }
  if (!INFO.models.includes(S.model) && INFO.models.length) S.model = INFO.models.find(isTurbo) || INFO.models[0];
  // лоры, которых нет на диске (у коллег может не быть Albron), — убираем, иначе ComfyUI откажет весь заказ
  const lost = S.loras.filter(l => l.name && !INFO.loras.includes(l.name));
  if (lost.length) { S.loras = S.loras.filter(l => !lost.includes(l)); setTimeout(() => toast('Нет на диске, убрала: ' + lost.map(l => short(l.name)).join(', '), 6000), 800); }
  if (!Array.isArray(S.cmp.loras)) S.cmp.loras = S.cmp.lora ? [S.cmp.lora] : [];
  delete S.cmp.lora;
  S.cmp.loras = S.cmp.loras.filter(l => INFO.loras.includes(l)).slice(0, 4);
  // первый запуск на карте меньше 16 ГБ — по умолчанию 1K (2K там рисует в разы дольше)
  if (!saved || !saved.quality) { if (INFO.vram_mb && INFO.vram_mb < 15000) S.quality = '1k'; }
  $('prompt').value = S.prompt || '';
  SKETCH.show(S.sketch); fillModels(); renderLoras(); fillPresets(); renderRef(); SKETCH.resume(); PALETTE.show(S.pal); HAZE.show(S.haze); LIGHTS.show(S.light); segSet('shot', S.shot); CHARACTER.show(S.char); CHARACTER.resume(); COSTUME.show(S.cost); COSTUME.resume();
  vnUi(); segSet('format', S.format); segSet('quality', S.quality); segSet('mode', S.mode); segSet('cmpSeeds', S.cmp.seeds);
  $('count').textContent = S.count; $('seed').value = S.seed; seedUi(); $('steps').value = S.steps; $('cfg').value = S.cfg; $('negative').value = S.negative;
  $('cmpWeights').value = S.cmp.weights; renderCmpLoras();
  modeUi();
  $('thumb').value = S.thumb || 210; document.documentElement.style.setProperty('--thumb', (S.thumb || 210) + 'px');
  if (!INFO.has_describe) { $('describeRef').hidden = $('describeAny').hidden = true; }
  pollGpu(); setInterval(pollGpu, 1500);
  pollQueue(); setInterval(pollQueue, 2500);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) { pollGpu(); pollQueue(true); pullForeign(); } });
  fp8Poll();
  connectWs(); loadGallery();
  if (INFO.version) $('verTxt').textContent = 'Версия студии ' + INFO.version.version;
  UI.init();
  checkUpdate(); setInterval(checkUpdate, 3 * 3600 * 1000);
}

/* ---------------------------------------------------------------- обновление */
let UPD = null, restarting = false;
async function checkUpdate() {
  try {
    const u = await api('/krea/api/update/check');
    UPD = u;
    $('updBtn').hidden = !u.available;
    if (u.available) {
      $('updBtn').textContent = 'Обновить до ' + u.latest.version;
      $('updBtn').title = 'Что нового: ' + updNotes(u).join('; ');
    }
    // только что обновились — скажем, что встало
    const cur = (u.current || {}).version, was = localStorage.getItem('krea-ver');
    if (cur && was && was !== cur) toast('Студия обновлена до ' + cur + ' ✓ ' + (u.current.notes || ''), 8000);
    if (cur) localStorage.setItem('krea-ver', cur);
  } catch (e) { /* нет сети — не страшно */ }
}
function vt(v) { return String(v || '0').split('.').map(x => parseInt(x) || 0); }
function vNewer(a, b) { const x = vt(a), y = vt(b); for (let i = 0; i < 3; i++) { if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) > (y[i] || 0); } return false; }
function updNotes(u) {
  // всё, что вышло после установленной версии; если истории нет — короткая заметка
  const cur = (u.current || {}).version, ch = (u.latest || {}).changes;
  if (Array.isArray(ch) && ch.length) {
    const out = [];
    for (const c of ch) if (vNewer(c.version, cur)) for (const it of c.items || []) out.push(it);
    if (out.length) return out.slice(0, 12);
  }
  return [(u.latest || {}).notes || 'исправления'];
}
async function doUpdate() {
  if (!UPD || !UPD.available) return;
  if (running) return toast('Сейчас рисует — обнови, когда очередь закончится');
  const ok = await confirmBox('Новая версия ' + UPD.latest.version + ' (у тебя ' + ((UPD.current || {}).version || '?') + ')',
    'Что нового:\n• ' + updNotes(UPD).join('\n• ') + '\n\nПресеты, библиотека промптов и картинки останутся. Обновление — до минуты.',
    'Обновить сейчас');
  if (!ok) return;
  $('updBtn').disabled = true; $('updBtn').textContent = 'Обновляю…';
  try {
    const r = await api('/krea/api/update/apply', {});
    if (!r.ok) throw new Error(r.error || 'не вышло');
    if (r.restart) {
      restarting = true;
      $('offTitle').textContent = 'Перезапускаю Krea…';
      $('offText').textContent = 'Обновление ' + ((r.version || {}).version || '') + ' ставится. Окно оживёт само, это до минуты.';
      $('offline').hidden = false;
      await api('/krea/api/restart', {});
      await new Promise(res => setTimeout(res, 6000));
      for (let i = 0; i < 120; i++) {
        try { await api('/krea/api/info'); location.reload(); return; } catch (e) { await new Promise(res => setTimeout(res, 2000)); }
      }
      $('offTitle').textContent = 'Krea не поднялась';
      $('offText').textContent = 'Запусти ярлык «Krea студия» ещё раз.';
    } else {
      location.reload();
    }
  } catch (e) {
    toast('Обновление не встало: ' + e.message, 8000);
    $('updBtn').disabled = false; $('updBtn').textContent = 'Обновить до ' + UPD.latest.version;
  }
}
function modeUi() {
  $('cmpBox').hidden = S.mode !== 'compare';
  $('go').textContent = S.mode === 'compare' ? 'Сравнить' : 'Нарисовать';
  $('countBox').hidden = S.mode === 'compare';
  sizeHint();
}

$('model').onchange = () => { S.model = $('model').value; presetDirty(); modelHint(); };
$('preset').onchange = () => { if ($('preset').value) applyPreset($('preset').value); else fillPresets(); };
$('presetSave').onclick = savePreset;
$('presetDel').onclick = delPreset;
$('loraAdd').onclick = () => {
  if (S.loras.length >= 5) return toast('Больше пяти лор — уже каша');
  const free = INFO.loras.find(l => !S.loras.some(x => x.name === l)) || INFO.loras[0] || '';
  S.loras.push({ name: free, weight: 0.8, on: true }); renderLoras(); presetDirty();
};
segOn('control', v => { S.control = v; });
$('strength').oninput = () => { S.strength = +$('strength').value; $('strengthOut').textContent = S.strength.toFixed(2); saveSoon(); };
segOn('format', v => { S.format = v; sizeHint(); });
segOn('shot', v => { S.shot = v; sizeHint(); });
segOn('quality', v => { S.quality = v; sizeHint(); });
segOn('mode', v => { S.mode = v; modeUi(); });
segOn('cmpSeeds', v => { S.cmp.seeds = +v; sizeHint(); });
$('cmpAdd').onclick = () => {
  if (S.cmp.loras.length >= 4) return;
  const next = INFO.loras.find(l => !S.cmp.loras.includes(l)); if (!next) return;
  S.cmp.loras.push(next); renderCmpLoras(); sizeHint(); saveSoon();
};
$('cmpWeights').oninput = () => { S.cmp.weights = $('cmpWeights').value; sizeHint(); saveSoon(); };
$('cntMinus').onclick = () => { S.count = Math.max(1, S.count - 1); $('count').textContent = S.count; sizeHint(); saveSoon(); };
$('cntPlus').onclick = () => { S.count = Math.min(8, S.count + 1); $('count').textContent = S.count; sizeHint(); saveSoon(); };
$('seed').oninput = () => { S.seed = $('seed').value.replace(/\D/g, ''); $('seed').value = S.seed; seedUi(); saveSoon(); };
let lastSeed = null;   // сид последней готовой картинки
function seedUi() {
  const on = S.seed !== '';
  $('seedLock').replaceChildren(ico(on ? 'lock' : 'lock-open'));
  $('seedLock').title = on ? 'Сид зафиксирован — нажми, чтобы снова был случайный' : 'Зафиксировать сид (возьму сид последней картинки)';
  $('seedBox').classList.toggle('locked', on);
}
function setSeed(v) { S.seed = v == null ? '' : String(v).replace(/\D/g, ''); $('seed').value = S.seed; seedUi(); saveSoon(); }
$('seedLock').onclick = () => {
  if (S.seed !== '') { setSeed(''); toast('Сид снова случайный'); return; }
  const v = lastSeed || Math.floor(Math.random() * 2147483646) + 1;
  setSeed(v); toast('Сид зафиксирован: ' + v + (lastSeed ? ' (как у последней картинки)' : ''));
};
$('vnOn').onclick = () => { S.vn = S.vn === false; vnUi(); saveSoon(); };
$('steps').oninput = () => { S.steps = $('steps').value.replace(/\D/g, ''); saveSoon(); };
$('cfg').oninput = () => { S.cfg = $('cfg').value.replace(',', '.'); saveSoon(); };
$('negative').oninput = () => { S.negative = $('negative').value; saveSoon(); };
$('prompt').oninput = saveSoon;
$('prompt').onkeydown = e => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); $('go').click(); } };
$('go').onclick = async () => {
  const w = [CHARACTER.waiting(), COSTUME.waiting()].filter(Boolean);
  if (w.length) { $('go').disabled = true; toast('Дописываю описание и сразу рисую…', 6000); try { await Promise.all(w); } catch (e) { /* */ } $('go').disabled = false; }
  submit(orderBody());
};

$('refDrop').onclick = () => $('refFile').click();
$('refDrop').onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); $('refFile').click(); } };
$('refFile').onchange = () => { const f = $('refFile').files[0]; if (f) setRef(f, f.name); $('refFile').value = ''; };
$('refClear').onclick = e => { e.stopPropagation(); S.ref = null; renderRef(); saveSoon(); };
dropZone($('refDrop'), setRef);
dropZone($('promptBox'), describeBlob);
$('describeRef').onclick = () => S.ref && describe(S.ref.name, $('describeRef'));
$('describeAny').onclick = () => $('anyFile').click();
$('anyFile').onchange = () => { const f = $('anyFile').files[0]; if (f) describeBlob(f, f.name); $('anyFile').value = ''; };
document.addEventListener('paste', e => {
  if (e.target === $('prompt') || e.target.tagName === 'INPUT') {
    const hasImg = [...(e.clipboardData.items || [])].some(i => i.type.startsWith('image/'));
    if (!hasImg) return;
  }
  const it = [...(e.clipboardData.items || [])].find(i => i.type.startsWith('image/'));
  if (it && UI.now() === 'char') { e.preventDefault(); CHARACTER.set(it.getAsFile(), 'paste_' + Date.now() + '.png'); return; }
  if (it && UI.now() === 'sk') { e.preventDefault(); SKETCH.set(it.getAsFile(), 'paste_' + Date.now() + '.png'); return; }
  if (it && UI.now() === 'cost') { e.preventDefault(); COSTUME.set(it.getAsFile(), 'paste_' + Date.now() + '.png'); return; }
  if (it) { e.preventDefault(); UI.open('ref'); setRef(it.getAsFile(), 'paste_' + Date.now() + '.png'); }
});

$('stopAll').onclick = stopAll;
$('vramFree').onclick = async e => {
  e.stopPropagation();
  if (running) return toast('Сейчас рисует — освобожу, когда очередь закончится. Нажми ещё раз потом.');
  try { await api('/free', { unload_models: true, free_memory: true }); toast('Krea выгрузила модели из видеокарты. Следующий кадр начнётся на несколько секунд дольше.', 6000); jlog('видеопамять освобождена'); }
  catch (er) { toast('Не вышло: ' + er.message); }
};
$('clearAll').onclick = clearAll;
$('promptClear').onclick = () => { if (!$('prompt').value) return; setPrompt(''); toast('Стёрла. Вернуть — Ctrl+Z'); };
$('libBtn').onclick = e => { e.stopPropagation(); toggleLib(); };
$('libSave').onclick = libSaveCurrent;
$('libSearch').oninput = renderLib;
$('libPanel').addEventListener('click', e => e.stopPropagation());
$('dlg').addEventListener('click', e => e.stopPropagation());
document.addEventListener('click', e => { if (!$('libPanel').hidden && $('dlg').hidden) toggleLib(false); });
document.addEventListener('keydown', e => { if (e.key === 'Escape' && !$('libPanel').hidden && $('dlg').hidden) toggleLib(false); });
$('updBtn').onclick = doUpdate;
$('thumb').oninput = () => { S.thumb = +$('thumb').value; document.documentElement.style.setProperty('--thumb', S.thumb + 'px'); saveSoon(); };
$('logBtn').onclick = () => toggleLog();
$('logClose').onclick = () => toggleLog(false);
$('logCopy').onclick = async () => { try { await navigator.clipboard.writeText($('logBody').innerText); toast('Журнал скопирован — можно вставить Claude'); } catch (e) { toast(e.message); } };
$('openRoot').onclick = () => api('/krea/api/open', { folder: 'root' }).catch(e => toast(e.message));
$('moreHist').onclick = showMoreHist;

$('vClose').onclick = () => { $('viewer').hidden = true; };
$('vPrev').onclick = () => vStep(-1);
$('vNext').onclick = () => vStep(1);
$('vCopy').onclick = vCopy;
$('vFolder').onclick = () => { const c = vCells[vIdx]; if (PAD.on) return PAD.share(viewUrl(c._im), c._im.filename); api('/krea/api/open', { subfolder: c._im.subfolder, filename: c._im.filename }).catch(e => toast(e.message)); };
$('vSeed').onclick = () => { const m = vCells[vIdx]._meta || {}; if (!m.seed) return toast('У этой картинки сид не записан'); setSeed(m.seed); toast('Сид зафиксирован: ' + m.seed); };
$('vAsChar').onclick = async () => {
  const c = vCells[vIdx], b = await (await fetch(viewUrl(c._im))).blob();
  $('viewer').hidden = true; UI.open('char'); CHARACTER.set(b, 'char_from_' + c._im.filename);
};
$('vAsSketch').onclick = async () => {
  const c = vCells[vIdx], b = await (await fetch(viewUrl(c._im))).blob();
  $('viewer').hidden = true; UI.open('sk'); await SKETCH.set(b, 'sketch_from_' + c._im.filename); toast('Взяла наброском');
};
$('vAsCost').onclick = async () => {
  const c = vCells[vIdx], b = await (await fetch(viewUrl(c._im))).blob();
  $('viewer').hidden = true; UI.open('cost'); COSTUME.set(b, 'cost_from_' + c._im.filename);
};
$('vTake').onclick = () => { takeSettings(vCells[vIdx]._meta || {}); $('viewer').hidden = true; };
$('vAsRef').onclick = async () => { await asRef(vCells[vIdx]); $('viewer').hidden = true; };
async function vDelete() {
  const c = vCells[vIdx]; if (!c) return;
  await trashCells([c]);
  if (c.isConnected) return;   // не удалилась
  vCells.splice(vIdx, 1);
  if (!vCells.length) { $('viewer').hidden = true; return; }
  vIdx = Math.min(vIdx, vCells.length - 1); showV();
}
$('vDel').onclick = vDelete;
$('vFinish').onclick = () => askFinish(vCells[vIdx]);
$('vBefore').onpointerdown = e => { $('vBefore').setPointerCapture(e.pointerId); vBefore(true); };
$('vBefore').onpointerup = $('vBefore').onpointercancel = () => vBefore(false);
segOn('finStr', v => { S.fin.str = v; finHint(); });
$('finNo').onclick = () => { $('finDlg').hidden = true; };
$('finYes').onclick = runFinish;
document.addEventListener('keydown', e => { if (e.key === 'Escape' && !$('finDlg').hidden) { e.stopImmediatePropagation(); $('finDlg').hidden = true; } }, true);
$('vMore').onclick = () => {
  const m = vCells[vIdx]._meta || {};
  const b = orderBody({ prompt: m.prompt || $('prompt').value, model: m.model || S.model, loras: m.loras || S.loras.filter(l => l.on),
                        count: 4, seed: null, ref: m.ref || '', control: m.control || S.control, strength: m.strength != null ? m.strength : S.strength, palette: m.palette || null, haze: m.haze || null, light: m.light || null, shot: m.shot || null, char: m.char || null, cost: m.cost || null, sketch: m.sketch || null, ...vnOf(m),
                        format: m.format || S.format, quality: m.quality || S.quality });
  delete b.compare;
  $('viewer').hidden = true; submit(b);
};
document.addEventListener('keydown', e => {
  if ($('viewer').hidden) return;
  if (e.key === 'Escape') $('viewer').hidden = true;
  if (e.key === 'ArrowLeft') vStep(-1);
  if (e.key === 'ArrowRight') vStep(1);
  if (e.key === 'Delete' && $('dlg').hidden) { e.preventDefault(); vDelete(); }
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'c') { e.preventDefault(); vCopy(); }
});
$('viewer').addEventListener('click', e => { if (e.target.id === 'vStage') $('viewer').hidden = true; });

PALETTE.init({ change: () => { HAZE.draw(); saveSoon(); }, toast, dropZone });
HAZE.init(saveSoon);
CHARACTER.init(saveSoon);
SKETCH.init(saveSoon, () => { renderRef(); });
COSTUME.init(saveSoon);
LIGHTS.init(id => { S.light = id; saveSoon(); });
PAD.init();
init();
