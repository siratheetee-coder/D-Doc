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
    back: '<path d="M15 4l-8 8 8 8"/>', fwd: '<path d="M9 4l8 8-8 8" opacity=".35"/>', x: '<path d="M6 6l12 12M18 6L6 18"/>',
    book: '<path d="M12 6c-2-2-5-2-9-2v14c4 0 7 0 9 2 2-2 5-2 9-2V4c-4 0-7 0-9 2zM12 6v14"/>',
    tabs: '<rect x="3" y="8" width="13" height="13" rx="3"/><path d="M8 8V6a3 3 0 0 1 3-3h7a3 3 0 0 1 3 3v7a3 3 0 0 1-3 3h-2"/>',
    phone: '<path d="M17 14v5a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5M17 3v8M13 7h8M10 18h2"/>',
    star: '<path d="M12 3l2.7 5.8 6.3.8-4.6 4.4 1.2 6.3L12 17.2 6.4 20.300l1.200-6.300L3 9.600l6.300-.8z"/>',
    find: '<path d="M18 9V5a2 2 0 0 0-2-2H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h5M9 8h5"/><circle cx="16" cy="16" r="3"/><path d="M18.300 18.300L21 21"/>',
    web: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18"/>'
  };
  function svg(icon) {
    return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + ICON[icon] + '</svg>';
  }
  function say(text, note) { return '<span>' + text + (note ? '<small>' + note + '</small>' : '') + '</span>'; }
  function step(icon, text, note) { return '<li>' + svg(icon) + say(text, note) + '</li>'; }
  // ขั้นตอนพร้อมภาพวาดหน้าจอ .ia-hit = ปุ่มที่ต้องกด (ภาพเป็นตัวอย่าง กดไม่ได้)
  function pic(n, text, note, art) {
    return '<li class="ia-pic"><div class="ia-cap"><em>' + n + '</em>' + say(text, note) + '</div><div class="ia-art" aria-hidden="true">' + art + '</div></li>';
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
      s: pic(1, 'กดปุ่ม <b>แชร์</b> ที่แถบล่างของ Safari', 'ถ้าไม่เห็นปุ่มนี้ ให้กดจุดสามจุด (•••) ก่อน',
           '<div class="ia-tabs">' + svg('back') + svg('fwd') + '<i class="ia-hit">' + svg('share') + '</i>' + svg('book') + svg('tabs') + '</div>') +
         pic(2, 'เลื่อนลง แล้วเลือก <b>เพิ่มไปยังหน้าจอโฮม</b>', '',
           '<div class="ia-menu"><span>' + svg('book') + 'เพิ่มที่คั่นหน้าไปยัง...</span><span>' + svg('star') + 'เพิ่มไปยังรายการโปรด</span><span>' +
           svg('find') + 'ค้นหาในหน้า</span><span class="ia-hit">' + svg('add') + 'เพิ่มไปยังหน้าจอโฮม</span></div>') +
         pic(3, 'กด <b>เพิ่ม</b> ที่มุมขวาบน', 'ให้ "เปิดเป็นแอปหน้าเว็บ" เป็นสีเขียวไว้',
           '<div class="ia-add"><div><i class="ia-x0">' + svg('x') + '</i><b>เพิ่มไปยังหน้าจอโฮม</b><i class="ia-ok ia-hit">เพิ่ม</i></div>' +
           '<p><img src="/static/apple-touch-icon.png?v=1" alt="">Ekkasan</p><p>เปิดเป็นแอปหน้าเว็บ<i class="ia-sw"></i></p></div>') };
    // เบราว์เซอร์อื่นบน Android (Samsung, Edge, Firefox ฯลฯ) วางเมนูคนละที่ จึงใช้ข้อความด้านล่างแทนภาพ
    if (android && /Chrome\//.test(ua) && !/SamsungBrowser|EdgA|OPR|Firefox|Huawei|Miui|HeyTap|Vivo|; wv\)/i.test(ua))
      return { t: 'ติดตั้งบน Android', p: 'ทำครั้งเดียว ครั้งต่อไปแตะไอคอนเปิดได้เลย',
        s: pic(1, 'กด <b>จุดสามจุด</b> ที่มุมขวาบนของ Chrome', '',
             '<div class="ia-tabs ia-url"><b>' + location.host.replace(/[^\w.:-]/g, '') + '</b><i class="ia-hit">' + svg('dots') + '</i></div>') +
           pic(2, 'เลือก <b>เพิ่มลงในหน้าจอหลัก</b> หรือ <b>ติดตั้งแอป</b>', 'ชื่อต่างกันตามรุ่น ถ้าไม่มีเมนูนี้ อาจติดตั้งไว้แล้ว ลองหาไอคอน Ekkasan',
             '<div class="ia-menu"><span class="ia-hit">' + svg('phone') + 'เพิ่มลงในหน้าจอหลัก</span></div>') +
           pic(3, 'กด <b>ติดตั้ง</b> เพื่อยืนยัน', 'ถ้ามีให้เลือกหลายแบบ ให้เลือก "ติดตั้ง" ไม่ใช่ "สร้างทางลัด"',
             '<div class="ia-add"><p><img src="/static/app-icon-192.png?v=1" alt="">Easy Ekkasan</p><p class="ia-end">ยกเลิก<i class="ia-ok ia-hit">ติดตั้ง</i></p></div>') };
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
    ov.querySelector('[data-close]').focus({ preventScroll: true });   // จอเล็กต้องเริ่มที่ขั้น 1 ไม่ใช่เลื่อนไปท้ายแผ่น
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
