/* ปุ่ม "ติดตั้งแอป": Android เรียกหน้าต่างติดตั้งของเบราว์เซอร์ iPhone แสดงขั้นตอน
   แถบแนะนำอยู่ในเนื้อหน้า (ไม่ลอย) เฉพาะมือถือที่หน้าแรก/หน้ารออนุมัติ ปิดแล้วไม่ขึ้นอีก */
(function () {
  'use strict';
  var ua = navigator.userAgent, KEY = 'ekkasanInstallBar';
  var ios = /iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1);
  var android = /Android/.test(ua), line = /\bLine\//i.test(ua);
  var inApp = line || /FBAN|FBAV|FB_IAB|Instagram|MicroMessenger/i.test(ua);
  var installed = matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
  var menu = document.getElementById('installAppBtn'), promptEvt = null, bar = null;

  if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(function () { /* ไม่มีหน้า offline แต่ใช้งานได้ปกติ */ });
  if (installed || !menu) return;

  var ICON = {
    share: '<path d="M12 15V3M8 7l4-4 4 4M7 11H5v10h14V11h-2"/>',
    add: '<rect x="3" y="3" width="18" height="18" rx="4"/><path d="M12 8v8M8 12h8"/>',
    ok: '<path d="M4 12l5 5L20 6"/>',
    dots: '<path d="M12 5h.01M12 12h.01M12 19h.01" stroke-width="3.4"/>',
    web: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18"/>'
  };
  function step(icon, text, note) {
    return '<li><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      ICON[icon] + '</svg><span>' + text + (note ? '<small>' + note + '</small>' : '') + '</span></li>';
  }
  function guide() {
    if (inApp) {
      var to = ios ? 'Safari' : 'Chrome';
      return { t: 'เปิดใน ' + to + ' ก่อน', p: 'หน้านี้เปิดอยู่ในแอปอื่น จึงติดตั้งจากตรงนี้ไม่ได้',
        s: line ? '' : step('dots', 'กดเมนูของแอปที่มุมจอ') + step('web', 'เลือก "เปิดในเบราว์เซอร์" หรือ "เปิดใน ' + to + '"'),
        // LINE รองรับพารามิเตอร์นี้เพื่อเปิดเบราว์เซอร์หลักของเครื่อง
        a: line ? '<a class="ia-go" href="/app?openExternalBrowser=1">เปิดในเบราว์เซอร์</a>' : '' };
    }
    if (ios) return { t: 'ติดตั้งบน iPhone / iPad', p: 'ทำครั้งเดียว ครั้งต่อไปแตะไอคอนเปิดได้เลย',
      s: step('share', 'กดปุ่ม <b>แชร์</b>', 'ถ้าไม่เห็น ให้กดปุ่มจุดสามจุด (•••) ก่อน') +
         step('add', 'เลื่อนลง แล้วเลือก <b>เพิ่มไปยังหน้าจอโฮม</b>') + step('ok', 'กด <b>เพิ่ม</b> ที่มุมขวาบน') };
    return { t: 'ติดตั้งบนมือถือ', p: 'ทำครั้งเดียว ครั้งต่อไปแตะไอคอนเปิดได้เลย',
      s: step('dots', 'กดเมนู <b>จุดสามจุด</b> ของเบราว์เซอร์') +
         step('add', 'เลือก <b>ติดตั้งแอป</b> หรือ <b>เพิ่มลงในหน้าจอหลัก</b>', 'ถ้าไม่มีเมนูนี้ อาจติดตั้งไว้แล้ว ลองหาไอคอน Ekkasan ในเครื่อง') +
         step('ok', 'กด <b>ติดตั้ง</b> เพื่อยืนยัน') };
  }
  function sheet() {
    var g = guide(), back = document.activeElement, ov = document.createElement('div');
    ov.className = 'ia-ov';
    ov.innerHTML = '<div class="ia-sheet" role="dialog" aria-modal="true" aria-labelledby="iaT"><h3 id="iaT">' + g.t + '</h3><p>' + g.p + '</p>' +
      (g.s ? '<ol>' + g.s + '</ol>' : '') + (g.a || '') + '<button type="button" class="ia-go soft" data-close>ปิด</button></div>';
    function close() { ov.remove(); document.removeEventListener('keydown', esc); if (back && back.focus) back.focus(); }
    function esc(e) { if (e.key === 'Escape') close(); }
    ov.addEventListener('click', function (e) { if (e.target === ov || e.target.closest('[data-close]')) close(); });
    document.addEventListener('keydown', esc);
    document.body.appendChild(ov);
    ov.querySelector('[data-close]').focus();
  }
  function start() {
    if (!promptEvt) { sheet(); return; }
    var p = promptEvt; promptEvt = null;          // เบราว์เซอร์ให้เรียกได้ครั้งเดียวต่อเหตุการณ์
    p.prompt();
    p.userChoice.then(function (r) { if (r.outcome === 'accepted') done(); });
  }
  function remember() { try { localStorage.setItem(KEY, '1'); } catch (e) { /* */ } }
  function hideBar() { remember(); if (bar) { bar.remove(); bar = null; } }
  function done() { hideBar(); menu.hidden = true; }

  addEventListener('beforeinstallprompt', function (e) { e.preventDefault(); promptEvt = e; menu.hidden = false; });
  addEventListener('appinstalled', done);
  menu.addEventListener('click', start);
  if (ios || android) menu.hidden = false;

  var seen = false;
  try { seen = localStorage.getItem(KEY) === '1'; } catch (e) { seen = true; }
  var main = document.querySelector('main');
  if (!(ios || android) || seen || !main || ['/', '/approvals'].indexOf(location.pathname) < 0) return;
  bar = document.createElement('div');
  bar.className = 'ia-bar';
  bar.innerHTML = '<img src="/static/app-icon-192.png?v=1" alt=""><div><b>ติดตั้งแอป</b><small>เปิดจากหน้าจอมือถือได้เลย</small></div>' +
    '<button type="button" class="ia-go">ติดตั้ง</button><button type="button" class="ia-x" aria-label="ปิด ไม่ต้องแสดงอีก">&times;</button>';
  bar.querySelector('.ia-go').addEventListener('click', start);
  bar.querySelector('.ia-x').addEventListener('click', hideBar);
  main.insertBefore(bar, main.firstChild);
})();
