/* หน้าโหลดของระบบ
   - เปิดหน้า/ส่งฟอร์มที่รอเกินครึ่งวินาที ขึ้นเอง ไม่ต้องเขียนอะไรเพิ่ม
   - งานที่รอนาน (AI, อัปโหลดไฟล์) ขึ้นทันที: <form data-loading="ข้อความ"> หรือ EkLoader.wait(fetch(...), 'ข้อความ')
   - ดาวน์โหลดไฟล์ไม่เปลี่ยนหน้า จึงต้องปิดเอง: ข้ามลิงก์ไฟล์ที่รู้จัก และดูคุกกี้ ek_dl ที่เซิร์ฟเวอร์ตั้งตอนส่งไฟล์ (app/main.py)
   ไม่อยากให้ขึ้น ใส่ data-no-loader ที่ลิงก์หรือฟอร์ม */
(function () {
  'use strict';
  var LOGO = '/static/logo-ekkasan-clear.png', DELAY = 500, GIVE_UP = 45, ESCAPE = 20;
  var FILE = /\.(docx?|xlsx?|pptx?|pdf|zip|csv|ics|png|jpe?g|webp|db)$|-doc(\/|$)|(ingredient|person|committee)-doc|receipt-voucher|\/(generate|bundle|altdoc|download|export)(\/|$)/i;
  var el = null, tick = 0, pending = 0, cookie0 = '', watch = 0, quiet = 0, jobs = 0;

  function dl() { var m = document.cookie.match(/(?:^|; )ek_dl=([^;]*)/); return m ? m[1] : ''; }
  function show(title, sub, nav) {
    clearTimeout(pending); pending = 0;
    if (!el) {
      el = document.createElement('div');
      el.className = 'ek'; el.setAttribute('role', 'status');
      el.innerHTML = '<div class="ek-c"><div class="ek-l"><i></i><img src="' + LOGO + '" alt=""></div><b></b><p></p><button type="button" hidden>ซ่อนหน้านี้</button></div>';
      el.querySelector('button').addEventListener('click', hide);
      // มี <dialog> เปิดอยู่ ต้องใส่ข้างในมัน ไม่งั้นปุ่มกดไม่ได้ (เบราว์เซอร์ปิดทุกอย่างนอก dialog)
      var open = document.querySelectorAll('dialog[open]');
      (open.length ? open[open.length - 1] : document.body).appendChild(el);
      if (el.showPopover) { el.setAttribute('popover', 'manual'); try { el.showPopover(); } catch (e) { el.removeAttribute('popover'); } }
    }
    var t0 = Date.now(), p = el.querySelector('p'), b = el.querySelector('button');
    el.querySelector('b').textContent = title || 'กำลังโหลด';
    function draw() {
      var s = Math.floor((Date.now() - t0) / 1000), text = sub || '';
      if (s >= 12) text = nav ? 'ใช้เวลานานกว่าปกติ รออีกสักครู่' : 'ไฟล์ที่มีข้อมูลมากใช้เวลานานขึ้น อย่าเพิ่งปิดหน้านี้';
      if (!nav && s >= 3) text += (text ? '\n' : '') + 'ผ่านไป ' + s + ' วินาที';
      if (p.textContent !== text) p.textContent = text;
      b.hidden = s < ESCAPE;
      if (nav && s >= GIVE_UP) hide();          // เผื่อหน้าไม่ได้เปลี่ยนจริง ต้องไม่ค้างบังจอ
    }
    clearInterval(tick); tick = setInterval(draw, 1000); draw();
  }
  function hide() {
    clearTimeout(pending); clearInterval(tick); clearInterval(watch); pending = tick = watch = 0;
    if (el) { el.remove(); el = null; }
  }
  function wait(promise, title, sub) {
    jobs++; show(title, sub, false);
    function end() { if (--jobs <= 0) { jobs = 0; hide(); } }
    promise.then(end, end);
    return promise;
  }
  function leaving(title, sub, now, nav) {      // หน้ากำลังจะเปลี่ยน
    if (el || pending) return;
    cookie0 = dl();
    clearInterval(watch); watch = setInterval(function () { if (dl() !== cookie0) hide(); }, 250);
    if (now) show(title, sub, nav); else pending = setTimeout(function () { show(title, sub, nav); }, DELAY);
  }
  function mute() { quiet = Date.now(); }
  function isFile(url) { return FILE.test(url.pathname) || url.searchParams.has('download'); }

  document.addEventListener('click', function (e) {
    var a = e.target.closest && e.target.closest('a[href]');
    if (!a || e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    var url; try { url = new URL(a.href, location.href); } catch (x) { return; }
    if (!/^https?:$/.test(url.protocol) || a.hasAttribute('download') || a.closest('[data-no-loader]') || isFile(url)) { mute(); return; }
    if (a.target && a.target !== '_self') return;
    if (url.hash && url.href.split('#')[0] === location.href.split('#')[0]) return;
    setTimeout(function () { if (!e.defaultPrevented) leaving('กำลังเปิดหน้า', '', false, true); }, 0);
  });
  document.addEventListener('submit', function (e) {
    var f = e.target, s = e.submitter, target = (s && s.getAttribute('formtarget')) || f.getAttribute('target');
    if (target && target !== '_self') return;
    var url = new URL((s && s.getAttribute('formaction')) || f.getAttribute('action') || location.href, location.href);
    if (f.closest('[data-no-loader]') || isFile(url)) { mute(); return; }
    setTimeout(function () {
      if (e.defaultPrevented) return;
      var said = f.dataset.loading, up = [].some.call(f.querySelectorAll('input[type=file]'), function (i) { return i.files && i.files.length; });
      if (said || up) leaving(said || 'กำลังส่งไฟล์', '', true, false);
      else leaving('กำลังดำเนินการ', '', false, true);
    }, 0);
  });
  window.addEventListener('load', function () {
    new Image().src = LOGO;                     // เตรียมไว้ก่อน ตอนเปลี่ยนหน้าอาจโหลดรูปไม่ทัน
    window.addEventListener('beforeunload', function (e) {
      if (Date.now() - quiet > 1500) leaving('กำลังเปิดหน้า', '', false, true);
      // หน้าที่ถาม "มีข้อมูลยังไม่บันทึก" แล้วผู้ใช้เลือกอยู่ต่อ: ตรวจหลังตัวอื่นทำงานครบ ให้หน้าโหลดหายไป
      setTimeout(function () { if (e.defaultPrevented || (typeof e.returnValue === 'string' && e.returnValue)) hide(); }, 0);
    });
  });
  window.addEventListener('pageshow', function (e) { if (e.persisted) { jobs = 0; hide(); } });   // กดย้อนกลับ
  window.EkLoader = { show: show, hide: hide, wait: wait };
})();
