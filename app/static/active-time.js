/* งานวิจัย (โรงเรียนนำร่องเท่านั้น)
   1) เวลาที่ใช้งานจริง: นับเฉพาะตอนที่หน้าอยู่ด้านหน้าจอ และมีการขยับเมาส์ พิมพ์ แตะ หรือเลื่อนหน้า ภายใน 60 วินาทีล่าสุด
   2) จุดติดขัด: เริ่มกรอกฟอร์มแล้วออกโดยไม่บันทึก (และออกที่ขั้นไหน) ช่องที่กรอกไม่ผ่าน คำค้นที่ไม่พบ
   3) จุดคลิก: เฉพาะ 10 หน้าหลักบนจอคอมพิวเตอร์ ตำแหน่งเป็นช่องตาราง + ข้อความบนปุ่ม (ลิงก์ในตารางไม่เก็บข้อความ)
   ส่งแค่ path ของหน้า ชื่อช่อง และจำนวนวินาที ไม่ส่งสิ่งที่พิมพ์ในฟอร์มหรือตำแหน่งเมาส์ */
(function () {
  // โรงเรียนทั่วไป (data-full=0): เก็บแค่เวลาใช้งานจริง ฟอร์มที่ทำไม่จบ และจำนวนครั้งที่ค้นหาไม่พบ
  var me = document.currentScript, FULL = !me || me.getAttribute('data-full') !== '0';
  var IDLE = 60, SEND = 60, sec = 0, last = Date.now(), first = true, ev = [], ck = [];
  function poke() { last = Date.now(); }
  ['mousemove', 'mousedown', 'keydown', 'scroll', 'touchstart', 'wheel'].forEach(function (e) {
    window.addEventListener(e, poke, { passive: true, capture: true });
  });
  function send(force) {
    if (!sec && !first && !ev.length && !ck.length && !force) return;
    var body = JSON.stringify({ p: location.pathname, s: sec, v: first ? 1 : 0, e: ev.splice(0, 30), c: ck.splice(0, 60) });
    sec = 0; first = false;
    try {
      if (navigator.sendBeacon) navigator.sendBeacon('/usage/ping', new Blob([body], { type: 'application/json' }));
      else fetch('/usage/ping', { method: 'POST', body: body, headers: { 'Content-Type': 'application/json' }, keepalive: true });
    } catch (e) { /* ไม่ต้องทำอะไร */ }
  }
  window.ddocTrack = function (t, k) {
    if (!FULL && t === 'invalid') return;
    if (!FULL && t === 'nosearch') k = '*';   // นับจำนวนครั้งอย่างเดียว ไม่ส่งคำที่พิมพ์
    ev.push({ t: t, k: String(k || '').slice(0, 120) });
  };

  // ---------- ฟอร์ม
  function fkey(f) {
    var a = '';
    try { a = new URL(f.getAttribute('action') || location.pathname, location.href).pathname; } catch (e) { a = location.pathname; }
    return location.pathname + '|' + a;
  }
  function big(f) {   // นับเฉพาะฟอร์มบันทึกข้อมูล (POST ที่มีช่องให้กรอก) ไม่นับปุ่มลบ ปุ่มเดี่ยว หรือช่องค้นหา
    return f && (f.getAttribute('method') || '').toLowerCase() === 'post' &&
      f.querySelectorAll('input:not([type=hidden]):not([type=submit]):not([type=button]),select,textarea').length >= 2;
  }
  var started = new Map();
  document.addEventListener('input', function (e) {
    var f = e.target && e.target.form;
    if (!big(f) || started.has(f)) return;
    started.set(f, false);
    window.ddocTrack('fstart', fkey(f));
  }, true);
  document.addEventListener('submit', function (e) {
    var f = e.target;
    if (!big(f)) return;
    if (started.has(f)) started.set(f, true);
    window.ddocTrack('fsubmit', fkey(f));
  }, true);
  document.addEventListener('invalid', function (e) {
    var el = e.target, f = el && el.form;
    if (!f) return;
    window.ddocTrack('invalid', fkey(f) + '|' + (el.name || el.id || el.type || '?').slice(0, 40));
  }, true);
  function leave() {
    started.forEach(function (done, f) {
      if (!done) window.ddocTrack('fabandon', fkey(f) + (f.dataset.step ? '|ขั้น ' + f.dataset.step : ''));
    });
    started.clear();
    send();
  }

  // ---------- จุดคลิก (หน้าหลัก จอกว้าง 1024 px ขึ้นไป)
  var HEAT = ['/', '/procurement', '/procurement/new', '/procurement/{id}', '/finance', '/finance/cashbook',
              '/finance/disburse', '/finance/disburse/{id}', '/lunch', '/admin'];
  var pk = location.pathname.split('/').map(function (x) { return /^\d+$/.test(x) ? '{id}' : x; }).join('/') || '/';
  var ACT = 'a,button,input,select,textarea,label,summary,[onclick],[role=button],[tabindex],[data-go]';
  function label(t) {
    var el = t.closest(ACT);
    if (!el) return 'ข้อความหรือพื้นที่ว่าง';
    if (el.closest('td') && el.tagName === 'A') return 'ลิงก์ในตาราง';
    if (/^(INPUT|SELECT|TEXTAREA)$/.test(el.tagName)) {
      if (/^(submit|button)$/.test(el.type)) return 'ปุ่ม ' + (el.value || '').trim().slice(0, 30);
      return 'ช่อง ' + (el.name || el.id || el.type);
    }
    var txt = (el.getAttribute('aria-label') || el.title || el.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 30);
    return (el.tagName === 'A' ? 'ลิงก์ ' : 'ปุ่ม ') + (txt || el.id || '(ไอคอน)');
  }
  var burst = [];
  if (FULL && HEAT.indexOf(pk) >= 0) document.addEventListener('click', function (e) {
    if (window.innerWidth < 1024 || !e.isTrusted) return;
    var t = e.target instanceof Element ? e.target : null;
    if (!t) return;
    var now = Date.now();
    burst = burst.filter(function (b) { return now - b.t < 1000 && Math.abs(b.x - e.clientX) < 24 && Math.abs(b.y - e.clientY) < 24; });
    burst.push({ t: now, x: e.clientX, y: e.clientY });
    var dead = !t.closest(ACT) && getComputedStyle(t).cursor !== 'pointer';
    ck.push({ p: location.pathname, x: Math.floor(e.clientX / window.innerWidth * 40),
              y: Math.floor((e.clientY + window.scrollY) / 40), l: label(t), r: burst.length === 3 ? 1 : 0, d: dead ? 1 : 0 });
  }, true);

  var tick = 0;
  setInterval(function () {
    if (document.visibilityState === 'visible' && (Date.now() - last) / 1000 < IDLE) sec++;
    if (++tick % SEND === 0) send();
  }, 1000);
  document.addEventListener('visibilitychange', function () { if (document.visibilityState === 'hidden') send(); });
  window.addEventListener('pagehide', leave);
  setTimeout(function () { if (first) send(true); }, 3000);
})();
