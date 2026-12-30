'use strict';
/* Студия открыта на другом устройстве (айпад): рисует по-прежнему компьютер, а страницу отдаёт мост Проявки.
   Здесь только то, чем такое окно отличается: сохранить картинку к себе, пальцы вместо мыши, выключить Krea на ПК.
   На самом компьютере (127.0.0.1) PAD.on = false, и этот файл ничего не меняет. */
const PAD = (() => {
  const on = !/^(127\.0\.0\.1|localhost|\[::1\])$/.test(location.hostname);
  const q = id => document.getElementById(id);
  let kept = null, asking = false;
  const png = async url => { const r = await fetch(url); if (!r.ok) throw new Error('картинка не загрузилась'); return r.blob(); };

  // «Поделиться»: Сохранить в Фото, в Файлы, в Procreate. Полный PNG качается, и Safari может забыть про нажатие —
  // тогда картинка уже здесь, и второе нажатие срабатывает сразу
  async function share(url, name) {
    try {
      if (!kept || kept.url !== url) kept = { url, file: new File([await png(url)], name, { type: 'image/png' }) };
      const d = { files: [kept.file] };
      if (navigator.canShare && navigator.canShare(d)) { await navigator.share(d); return; }
      const a = document.createElement('a'), u = URL.createObjectURL(kept.file);
      a.href = u; a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(u), 60000);
    } catch (e) {
      if (e.name === 'AbortError') return;                       // закрыла окошко «Поделиться»
      if (e.name === 'NotAllowedError') return toast('Картинка загрузилась, нажми ещё раз');
      toast('Не сохранилось: ' + e.message);
    }
  }
  // Safari пускает в буфер, только если картинку пообещать прямо в момент нажатия
  async function copy(url) {
    try { await navigator.clipboard.write([new ClipboardItem({ 'image/png': png(url) })]); toast('Скопировано, вставляй в Проявку'); }
    catch (e) { toast('Не скопировалось: ' + e.message); }
  }
  // Krea не отвечает: выключена — открыть страницу моста с кнопкой «Включить», пропала сеть — просто ждать
  async function lost() {
    if (!on || asking) return; asking = true;
    q('offTitle').textContent = 'Нет связи с компьютером'; q('offText').textContent = 'Как только он ответит, окно само оживёт.';
    try { const j = await (await fetch('/krea-pc/state', { cache: 'no-store' })).json(); if (j.state && j.state !== 'on') { location.reload(); return; } } catch (e) { /* сети нет */ }
    asking = false;
  }
  async function off() {
    if (!await confirmBox('Выключить Krea?', 'Видеокарта компьютера освободится. Если что-то ещё рисуется, оно остановится.', 'Выключить')) return;
    try { const r = await fetch('/krea-pc/off', { method: 'POST' }); if (!r.ok) throw new Error('компьютер ответил ' + r.status); location.reload(); }
    catch (e) { toast('Не выключилась: ' + e.message); }
  }
  function init() {
    if (!on) return;
    document.documentElement.classList.add('pad');
    q('openRoot').hidden = true;                                   // папка открылась бы на экране компьютера
    q('padOff').hidden = false; q('padOff').onclick = off;
    q('vFolder').title = 'Сохранить или отправить'; q('vFolder').replaceChildren(ico('share'));
    // перечислены форматы, а не «любая картинка»: тогда айпад сам переводит свои HEIC в JPEG
    for (const f of document.querySelectorAll('input[type=file]')) f.accept = 'image/png,image/jpeg,image/webp';
    // листать просмотр пальцем
    const st = q('vStage'); let x0 = null, y0 = 0;
    st.addEventListener('touchstart', e => { x0 = e.touches.length === 1 ? e.touches[0].clientX : null; y0 = e.touches[0].clientY; }, { passive: true });
    st.addEventListener('touchend', e => {
      if (x0 === null || (window.visualViewport && visualViewport.scale > 1.05)) return;
      const t = e.changedTouches[0], dx = t.clientX - x0; x0 = null;
      if (Math.abs(dx) > 60 && Math.abs(dx) > 1.5 * Math.abs(t.clientY - y0)) vStep(dx < 0 ? 1 : -1);
    }, { passive: true });
  }
  return { on, share, copy, lost, init };
})();
