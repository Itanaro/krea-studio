'use strict';
/* Оболочка окна: что раскрыто слева, всплывающие списки, подписи «что сейчас выбрано».
   Сами функции — в своих файлах; здесь только показ. UI.sync() зовут все, кто что-то поменял. */
const ico = n => { const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg'), u = document.createElementNS(s.namespaceURI, 'use'); s.setAttribute('class', 'i'); u.setAttribute('href', '#i-' + n); s.append(u); return s; };
const UI = (() => {
  const q = id => document.getElementById(id), all = s => [...document.querySelectorAll(s)];
  let cur = '', raf = 0;
  const panes = {};
  function open(p, keep) {
    cur = cur === p && !keep ? '' : p;
    for (const x of all('.pane')) x.hidden = x.dataset.pane !== cur;
    for (const b of all('.slots .slot, .rowBtn')) { b.classList.toggle('open', b.dataset.p === cur); b.setAttribute('aria-expanded', b.dataset.p === cur); }
    try { localStorage.setItem('krea-pane', cur); } catch (e) { /* */ }
    // мини-кадры и палитра меряют ширину: пока раздел закрыт, её нет
    if (cur) { window.dispatchEvent(new Event('resize')); show(); }
  }
  // раскрытое видно целиком, а если не влезает — видно его начало вместе со слотами
  function show() {
    const s = q('side'), p = panes[cur], sec = p.closest('.sec'), a = s.getBoundingClientRect(), b = p.getBoundingClientRect(), need = b.bottom + 12 - a.bottom;
    if (b.top < a.top) s.scrollTop += sec.getBoundingClientRect().top - a.top - 12;
    else if (need > 0) s.scrollTop += Math.min(need, (sec.contains(q('slots')) ? sec : p).getBoundingClientRect().top - a.top - 12);
  }
  function pops(id) { for (const p of all('.pop[data-auto]')) p.hidden = p.id !== id || !p.hidden; }

  /* ---- подписи ---- */
  function slot(p, imgs, on, note) {
    const b = document.querySelector('.slot[data-p="' + p + '"]'), ph = b.querySelector('.ph'), key = imgs.join('|');
    if (ph.dataset.k !== key) {
      ph.dataset.k = key; for (const i of [...ph.querySelectorAll('img')]) i.remove();
      for (const u of imgs) { const i = new Image(); i.src = u; i.alt = ''; i.draggable = false; ph.append(i); }
    }
    b.classList.toggle('has', imgs.length > 0); b.classList.toggle('off', imgs.length > 0 && !on);
    const xs = b.parentElement.querySelectorAll('.slotX');   // крестик на каждой картинке
    xs.forEach((x, i) => { x.hidden = b.hidden || i >= imgs.length; }); b.parentElement.classList.toggle('pair', imgs.length > 1);
    b.dataset.note = imgs.length && !on ? 'выкл.' : note || '';
  }
  const src = id => q(id).hidden ? [] : [q(id).getAttribute('src')].filter(Boolean);
  function paint() {
    raf = 0;
    const turbo = isTurbo(S.model);
    slot('char', q('char2').hidden ? src('charImg') : [...src('charImg'), ...src('charImg2')], turbo && S.char.on !== false, q('charGet').hidden ? '' : 'скачать');
    slot('cost', src('costImg'), turbo && S.cost.on !== false, q('costGet').hidden ? '' : 'скачать');
    slot('ref', src('refImg'), turbo);
    slot('sk', src('skImg'), S.sketch && S.sketch.on !== false);
    for (const [p, card] of [['char', 'charCard'], ['cost', 'costCard'], ['sk', 'skCard']]) document.querySelector('.slot[data-p="' + p + '"]').hidden = q(card).hidden;

    const lt = document.querySelector('#ltGrid .on i'), m = q('ltMini');
    m.hidden = !lt; if (lt) { m.style.backgroundPosition = lt.style.backgroundPosition; m.style.backgroundSize = lt.style.backgroundSize; }

    const pv = q('palVal'); pv.textContent = '';
    if (S.pal.on) { const s = document.createElement('span'); s.className = 'sws'; for (const c of S.pal.mode === 'light' ? [S.pal.light, S.pal.shadow] : S.pal.colors) { const i = document.createElement('i'); i.style.background = c; s.append(i); } pv.append(s); }
    else pv.append('нет');
    const hz = [S.haze.back.on && 'за героями', S.haze.front.on && 'перед героями'].filter(Boolean);
    q('hzVal').textContent = hz.length === 2 ? 'вокруг' : hz[0] || 'нет'; q('hzVal').classList.toggle('on', hz.length > 0);

    const pr = PRESETS.find(x => x.id === S.preset), ls = S.loras.filter(l => l.on);
    q('mdVal').textContent = pr ? pr.name : [nice(S.model), ...ls.map(l => nice(l.name) + ' ' + l.weight)].join(' + ');

    const f = document.querySelector('#format .on');
    if (f) { const like = f.dataset.v === 'ref'; q('fmtNow').textContent = f.textContent; q('fmtShape').style.setProperty('--r', like ? curSize()[2].replace(':', '/') : f.dataset.v.replace(':', '/')); }
    const by = !q('shotHint').hidden, sh = document.querySelector('#shot .on');
    q('shotBtn').disabled = by; q('shotNow').textContent = by ? (SKETCH.active() ? 'План: по наброску' : 'План: по позе') : 'План: ' + (sh ? sh.lastChild.textContent.toLowerCase() : 'из промпта');
    q('duoBox').hidden = !!(S.ref && turbo) || SKETCH.active() || twoPass(S.shot);   // тут черновика нет: кадр задают реф, набросок или план
    const dm = S.char.duo || 'free'; for (const b of q('duoMode').children) b.classList.toggle('on', b.dataset.v === dm);
    q('duoHint').textContent = (dm === 'free' ? 'Поза живее и динамичнее.' : 'Спокойнее, как в классических катах.') + ' Работает, когда в кадре мужчина и женщина.';
  }
  function sync() { if (!raf) raf = requestAnimationFrame(paint); }

  function init() {
    for (const x of all('.pane')) panes[x.dataset.pane] = x;
    for (const p of all('.pop')) if (p.id !== 'libPanel') { p.dataset.auto = '1'; p.addEventListener('click', e => { if (!e.target.closest('.menu button, .fmts button, .shots button')) e.stopPropagation(); }); }
    for (const b of all('[data-pop]')) b.addEventListener('click', e => { e.stopPropagation(); if (typeof toggleLib === 'function') q('libPanel').hidden = true; pops(b.dataset.pop); });
    document.addEventListener('click', () => pops(''));
    document.addEventListener('keydown', e => { if (e.key === 'Escape') pops(''); });
    for (const b of all('.slots .slot, .rowBtn')) b.addEventListener('click', () => open(b.dataset.p));
    for (const x of all('.slotX')) x.addEventListener('click', e => { e.stopPropagation(); q(x.dataset.clear).click(); sync(); });
    // Delete на слоте под фокусом убирает его картинку
    for (const b of all('.slots .slot')) b.addEventListener('keydown', e => { if (e.key !== 'Delete') return; const x = [...b.parentElement.querySelectorAll('.slotX')].filter(x => !x.hidden).pop(); if (x) x.click(); });
    q('duoMode').addEventListener('click', e => { const b = e.target.closest('button'); if (!b) return; S.char.duo = b.dataset.v; saveSoon(); sync(); });
    // картинку можно бросить прямо на слот, не раскрывая его; пока тащишь — слоты подсвечены
    const put = { char: (b, n) => CHARACTER.set(b, n), cost: (b, n) => COSTUME.set(b, n), sk: (b, n) => SKETCH.set(b, n), ref: (b, n) => setRef(b, n) };
    for (const b of all('.slots .slot')) dropZone(b, (f, n) => { open(b.dataset.p, true); put[b.dataset.p](f, n); });
    let depth = 0;
    const drag = on => document.body.classList.toggle('dragging', on);
    document.addEventListener('dragenter', () => { depth++; drag(true); });
    document.addEventListener('dragleave', () => { if (--depth <= 0) { depth = 0; drag(false); } });
    for (const ev of ['drop', 'dragend']) document.addEventListener(ev, () => { depth = 0; drag(false); }, true);
    // промахнулась мимо слота — окно не должно уйти на саму картинку
    document.addEventListener('dragover', e => e.preventDefault()); document.addEventListener('drop', e => e.preventDefault());
    let was = ''; try { was = localStorage.getItem('krea-pane') || ''; } catch (e) { /* */ }
    if (panes[was]) open(was, true);
  }
  return { init, sync, open: p => open(p, true), now: () => cur };
})();
