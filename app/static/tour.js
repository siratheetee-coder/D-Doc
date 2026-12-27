/* ทัวร์สอนใช้งานแบบไฮไลต์ทีละช่อง (spotlight)
   ตัวทัวร์อยู่ใน static/tours.js (window.DDOC_TOURS) ความคืบหน้าเก็บในเครื่อง + ส่งขึ้น /me/tour
   ขั้นหนึ่ง: {page: regex ของ path+query, sel, up, pf, title, text, mark: 'req'|'opt', act: 'click'|'fill',
              link: {text, href, back, sub}}
   link = ทางแยกไปหน้าอื่น (sub = ทัวร์ย่อยในหน้านั้น) แล้วมีปุ่มกลับมาขั้นเดิมเสมอ */
(function () {
  var KEY = 'ddoc_tour';
  var T = window.DDOC_TOURS || {};
  var me = document.currentScript, WHO = (me && me.getAttribute('data-who')) || '', OWNER = !!(me && me.getAttribute('data-owner'));
  function load() { try { return JSON.parse(localStorage.getItem(KEY) || 'null'); } catch (e) { return null; } }
  function save(s) { try { s ? localStorage.setItem(KEY, JSON.stringify(s)) : localStorage.removeItem(KEY); } catch (e) {} }
  function sync(id, step, done) {
    if (!T[id] || T[id].sub) return;
    try {
      fetch('/me/tour', { method: 'POST', headers: { 'Content-Type': 'application/json' }, credentials: 'same-origin',
        body: JSON.stringify({ tour: id, step: step, done: !!done }) });
    } catch (e) {}
  }
  function esc(t) { var d = document.createElement('div'); d.textContent = t == null ? '' : t; return d.innerHTML; }
  function here() { return location.pathname + location.search; }
  function onPage(st) { return !st.page || new RegExp(st.page).test(here()); }
  function visible(el) {
    if (!el) return false;
    var r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== 'hidden';
  }
  function find(st) {
    var el = null;
    if (st.pf != null && window.pfGo) window.pfGo(st.pf, true);
    (st.sel || '').split('||').some(function (s) { el = document.querySelector(s.trim()); return el; });
    if (!el) return null;
    var dd = el.closest('details:not([open])');
    while (dd) { dd.open = true; dd = dd.parentElement && dd.parentElement.closest('details:not([open])'); }
    var ab = el.closest('.addbox:not(.open)'); // การ์ด "เพิ่ม..." ที่พับเป็นปุ่ม (addbox.js) ถ้าขั้นนี้ให้กดหัวการ์ดเอง ไม่ต้องกางให้
    if (ab && !el.matches('[role=button]')) ab.classList.add('open');
    var fc = el.closest('.fold-card:not(.is-open)'); // การ์ดพับในหน้ารับ-จ่าย
    if (fc && fc._foldOpen) fc._foldOpen();
    var sec = el.closest('[data-step][hidden]');
    if (sec && window.pfGo) window.pfGo(+sec.getAttribute('data-step'), true);
    if (!visible(el) && el.parentElement && visible(el.parentElement)) el = el.parentElement;
    if (st.up && el.closest(st.up)) el = el.closest(st.up);
    return visible(el) ? el : null;
  }

  var CSS =
    'body.tr-on .toast-wrap,body.tr-on .ddraft-pill,body.tr-on .si-pop{display:none!important}' +
    '.tr-hole{position:fixed;z-index:9998;border-radius:12px;pointer-events:none;box-shadow:0 0 0 9999px rgba(15,23,42,.62),0 0 0 3px #a78bfa,0 0 22px 6px rgba(139,92,246,.55);transition:all .28s ease}' +
    '.tr-block{position:fixed;inset:0;z-index:9997}' +
    '.tr-card{position:fixed;z-index:9999;width:340px;max-width:calc(100vw - 24px);background:#fff;border-radius:16px;box-shadow:0 18px 48px rgba(15,23,42,.35);padding:16px 18px 14px;font-size:15px;line-height:1.6;color:#1f2937;transition:top .28s ease,left .28s ease;text-align:left}' +
    '.tr-card h4{margin:0 0 6px;font-size:17px;color:#4c1d95;display:flex;gap:6px;align-items:center}' +
    '.tr-mark{font-size:12px;font-weight:600;border-radius:999px;padding:1px 8px;margin-left:auto;white-space:nowrap}' +
    '.tr-mark.req{background:#fff1f2;color:#be123c}.tr-mark.opt{background:#ecfeff;color:#0e7490}.tr-mark.do{background:#f5f3ff;color:#6d28d9}' +
    '.tr-text ul{margin:4px 0 0;padding-left:20px}' +
    '.tr-link{display:inline-block;margin-top:8px;font-weight:600;color:#7c3aed}' +
    '.tr-bar{height:5px;border-radius:9px;background:#ede9fe;margin:12px 0 10px;overflow:hidden}.tr-bar i{display:block;height:100%;background:linear-gradient(90deg,#8b5cf6,#ec4899)}' +
    '.tr-foot{display:flex;align-items:center;gap:8px}.tr-foot small{color:#6b7280;margin-right:auto}' +
    '.tr-btn{border:0;border-radius:10px;padding:7px 14px;font:inherit;font-size:14px;cursor:pointer;background:#f3f4f6;color:#374151}' +
    '.tr-btn.pri{background:linear-gradient(135deg,#7c3aed,#db2777);color:#fff}.tr-btn[disabled]{opacity:.45;cursor:not-allowed}' +
    '.tr-skip{background:none;border:0;color:#9ca3af;font-size:12px;cursor:pointer;padding:0;margin-top:8px}' +
    '.tr-wait{font-size:13px;color:#6d28d9;margin-top:6px}' +
    '.tr-float{position:fixed;right:18px;bottom:18px;z-index:9996;border:0;border-radius:999px;padding:11px 18px;font:inherit;font-weight:600;color:#fff;background:linear-gradient(135deg,#7c3aed,#db2777);box-shadow:0 10px 28px rgba(124,58,237,.45);cursor:pointer}' +
    '.tr-float.back{left:50%;right:auto;transform:translateX(-50%);bottom:24px;font-size:16px;padding:13px 22px}' +
    '.tr-float .x{margin-left:10px;opacity:.75}' +
    /* ป้ายประกาศสอนใช้งาน */
    '.tc-ov{position:fixed;inset:0;z-index:10000;background:rgba(15,23,42,.55);display:flex;align-items:center;justify-content:center;padding:18px;animation:tcf .25s ease}' +
    '@keyframes tcf{from{opacity:0}}@keyframes tcu{from{transform:translateY(18px) scale(.97);opacity:0}}' +
    // สูงเป็น % ของพื้นที่ที่เห็นจริง ห้ามใช้ vh: บน iPhone 100vh รวมส่วนใต้แถบล่างของ Safari หัวป้ายจะโดนดันพ้นจอ
    '.tc-box{width:560px;max-width:100%;max-height:100%;display:flex;flex-direction:column;overflow:hidden;background:#fff;border-radius:24px;box-shadow:0 30px 80px rgba(15,23,42,.4);animation:tcu .3s ease}' +
    '.tc-top{flex:none;padding:24px 26px 20px;color:#fff;background:linear-gradient(135deg,#7c3aed,#db2777 70%,#f59e0b);border-radius:24px 24px 0 0;position:relative}' +
    '.tc-top b{display:block;font-size:22px;margin:6px 0 4px}.tc-top p{margin:0;opacity:.92;line-height:1.6}' +
    '.tc-tag{display:inline-block;background:rgba(255,255,255,.22);border-radius:999px;padding:2px 12px;font-size:13px;font-weight:600}' +
    '.tc-x{position:absolute;top:10px;right:10px;border:0;background:rgba(255,255,255,.22);color:#fff;width:40px;height:40px;border-radius:50%;font-size:16px;cursor:pointer}' +
    '.tc-list{padding:16px 18px 10px;display:grid;gap:10px;flex:0 1 auto;min-height:0;overflow:auto;overscroll-behavior:contain;-webkit-overflow-scrolling:touch}' +
    '.tc-it{display:flex;align-items:center;gap:12px;padding:12px 14px;border-radius:16px;background:linear-gradient(135deg,#faf5ff,#fdf2f8)}' +
    '.tc-ic{flex:none;width:40px;height:40px;border-radius:12px;display:grid;place-items:center;font-size:20px;background:#fff;box-shadow:0 2px 6px rgba(124,58,237,.15)}' +
    '.tc-t{flex:1;min-width:0}.tc-t b{display:block;color:#3b0764}.tc-t small{color:#6b7280}' +
    '.tc-ok{color:#15803d;font-weight:600}' +
    '.tc-go{flex:none;border:0;border-radius:12px;padding:8px 14px;font:inherit;font-weight:700;color:#fff;background:linear-gradient(135deg,#7c3aed,#db2777);cursor:pointer}' +
    '.tc-go.soft{background:#ede9fe;color:#6d28d9}' +
    '.tc-soon{opacity:.55}.tc-soon .tc-go{background:#e5e7eb;color:#6b7280;cursor:default}' +
    '.tc-tip{position:fixed;top:72px;right:18px;z-index:10000;max-width:320px;background:#fff;border-radius:14px;padding:12px 16px;box-shadow:0 12px 32px rgba(15,23,42,.25);font-size:14px;line-height:1.6;color:#374151;animation:tcu .3s ease}' +
    '.tc-tip:before{content:"";position:absolute;top:-7px;right:36px;border:7px solid transparent;border-top:0;border-bottom-color:#fff}' +
    '.tc-foot{flex:none;display:flex;align-items:center;gap:10px;padding:10px 20px 18px}.tc-foot small{color:#6b7280;margin-right:auto}' +
    '@media(max-width:560px){.tr-card{left:0!important;right:0;top:auto!important;bottom:0;width:auto;max-width:none;border-radius:18px 18px 0 0}' +
    '.tc-ov{align-items:flex-end;padding:0}.tc-box{border-radius:24px 24px 0 0;max-height:calc(100% - 24px)}.tc-top{padding:18px 20px 16px}.tc-top b{font-size:20px;padding-right:36px}.tc-list{padding:12px 12px 8px}.tc-foot{padding:10px 16px calc(12px + env(safe-area-inset-bottom,0px))}}';

  var ui = null, state = null, cur = null;
  function build() {
    if (ui) return ui;
    var css = document.createElement('style'); css.textContent = CSS; document.head.appendChild(css);
    var hole = document.createElement('div'); hole.className = 'tr-hole';
    var block = document.createElement('div'); block.className = 'tr-block';
    var card = document.createElement('div'); card.className = 'tr-card';
    ui = { hole: hole, block: block, card: card };
    return ui;
  }
  function hide() {
    document.body.classList.remove('tr-on');
    if (!ui) return;
    [ui.hole, ui.block, ui.card].forEach(function (e) { e.remove(); });
    window.removeEventListener('resize', place); window.removeEventListener('scroll', place, true);
    cur = null;
  }
  function place() {
    if (!cur || !cur.el) return;
    var r = cur.el.getBoundingClientRect(), p = 6, h = ui.hole.style;
    h.left = (r.left - p) + 'px'; h.top = (r.top - p) + 'px'; h.width = (r.width + p * 2) + 'px'; h.height = (r.height + p * 2) + 'px';
    if (innerWidth <= 560) return;
    var c = ui.card, cw = c.offsetWidth, ch = c.offsetHeight, top, left;
    if (r.bottom + 14 + ch < innerHeight) { top = r.bottom + 14; left = r.left; }
    else if (r.top - 14 - ch > 0) { top = r.top - 14 - ch; left = r.left; }
    else if (r.right + 14 + cw < innerWidth) { top = r.top; left = r.right + 14; }
    else { top = Math.max(12, innerHeight - ch - 12); left = r.left - cw - 14; }
    c.style.left = Math.max(12, Math.min(left, innerWidth - cw - 12)) + 'px';
    c.style.top = Math.max(12, Math.min(top, innerHeight - ch - 12)) + 'px';
  }

  function stop(done) {
    var s = state; hide(); state = null;
    if (s && done) sync(s.id, T[s.id].steps.length, true);
    // ทัวร์ย่อยจบ: เหลือปุ่มพากลับไปทัวร์หลัก
    if (s && s.parent) save({ id: s.parent.id, i: s.parent.i, ret: s.parent });
    else save(null);
    floatBtn();
  }
  function go(i, dir) {
    var tour = T[state.id];
    if (!tour) return stop();
    if (i >= tour.steps.length) return stop(true);
    if (i < 0) i = 0;
    state.i = i; save(state); sync(state.id, i);
    var st = tour.steps[i];
    if (!onPage(st)) { hide(); return floatBtn(); }
    var tries = 0;
    (function look() {
      var el = find(st);
      if (!el && tries++ < 8) return setTimeout(look, 150);
      if (!el && st.empty) return showEmpty(st, tour);
      if (!el) return go(i + (dir || 1), dir);   // หาช่องไม่เจอ (ซ่อนตามสิทธิ์/รูปแบบ) ข้ามไป
      show(st, el, i, tour);
    })();
  }
  function showEmpty(st, tour) {
    // ยังไม่มีข้อมูลให้ทำขั้นนี้ เช่น ยังไม่มีเรื่องจัดซื้อ: บอกว่าต้องทำอะไรก่อน
    build(); hide(); document.body.classList.add('tr-on');
    ui.card.innerHTML = '<h4>' + esc(tour.title) + '</h4><div class="tr-text">' + st.empty.text + '</div>' +
      '<div class="tr-foot" style="margin-top:12px"><small></small><button type="button" class="tr-btn" data-tr="skip">ไว้ทีหลัง</button>' +
      (st.empty.tour && T[st.empty.tour] ? '<button type="button" class="tr-btn pri" data-tr-start="' + st.empty.tour + '">' + esc(st.empty.btn || 'เริ่มทัวร์นั้นเลย') + '</button>' : '') + '</div>';
    var c = ui.card.style; c.left = '50%'; c.top = '50%'; c.transform = 'translate(-50%,-50%)';
    ui.block.style.background = 'rgba(15,23,42,.62)';
    document.body.appendChild(ui.block); document.body.appendChild(ui.card);
    cur = { el: null, st: st };
  }
  function show(st, el, i, tour) {
    ui && (ui.card.style.transform = '', ui.block.style.background = '');
    build();
    document.body.classList.add('tr-on');
    if (fb) { fb.remove(); fb = null; }
    var n = tour.steps.length, last = i === n - 1;
    var mark = st.act ? '<span class="tr-mark do">👆 ลองทำเลย</span>' : st.mark === 'req' ? '<span class="tr-mark req">⚠️ ต้องกรอก</span>' : st.mark === 'opt' ? '<span class="tr-mark opt">💡 ไม่กรอกก็ได้</span>' : '';
    // ลิงก์ที่ต้องใช้ไอดีหลัก (owner:true): ไอดีอื่นเห็นข้อความแนะนำแทน
    var link = !st.link ? '' : (st.link.owner && !OWNER) ? '<div class="tr-text" style="margin-top:6px;color:#7c3aed">' + esc(st.link.other || 'ถ้ายังไม่ได้ตั้ง แจ้งผู้ดูแลระบบของโรงเรียน') + '</div>'
      : '<a class="tr-link" href="' + esc(st.link.href) + '" data-tr-detour>' + esc(st.link.text) + ' →</a>';
    var wait = st.act === 'click' ? '<div class="tr-wait">กดที่ปุ่มที่ไฮไลต์ไว้เพื่อไปต่อ</div>' : st.act === 'fill' ? '<div class="tr-wait">กรอกช่องนี้ก่อน แล้วกด "ถัดไป"</div>' : '';
    ui.card.innerHTML = '<h4>' + esc(st.title) + mark + '</h4><div class="tr-text">' + st.text + '</div>' + link + wait +
      '<div class="tr-bar"><i style="width:' + Math.round((i + 1) / n * 100) + '%"></i></div>' +
      '<div class="tr-foot"><small>' + (tour.sub ? 'ทัวร์ย่อย ' : '') + 'ขั้น ' + (i + 1) + ' จาก ' + n + '</small>' +
      (i > 0 && onPage(tour.steps[i - 1]) ? '<button type="button" class="tr-btn" data-tr="back">ย้อนกลับ</button>' : '') +
      (st.act === 'click' ? '' : '<button type="button" class="tr-btn pri" data-tr="next">' + (last ? (tour.sub ? 'เสร็จ' : 'จบทัวร์ 🎉') : 'ถัดไป') + '</button>') +
      '</div><button type="button" class="tr-skip" data-tr="skip">' + (tour.sub ? 'ข้ามทัวร์ย่อย' : 'ข้ามทัวร์') + '</button>';
    // ช่องอยู่ในกล่อง dialog ที่เปิดแบบ modal: ต้องวางไว้ใน dialog ไม่งั้นถูกบัง
    var host = el.closest('dialog[open]') || document.body;
    host.appendChild(ui.hole); host.appendChild(ui.card);
    if (st.act) ui.block.remove(); else host.appendChild(ui.block);
    cur = { el: el, st: st };
    el.scrollIntoView({ block: 'center', behavior: 'smooth' });
    place(); setTimeout(place, 350); setTimeout(place, 800);
    window.addEventListener('resize', place); window.addEventListener('scroll', place, true);
    var nx = ui.card.querySelector('[data-tr=next]');
    if (st.act === 'fill') {
      var input = el.matches('input,select,textarea') ? el : el.querySelector('input,select,textarea');
      var chk = function () { if (nx) nx.disabled = !(input && String(input.value || '').trim()); };
      chk();
      if (input) { input.addEventListener('input', chk); input.addEventListener('change', chk); setTimeout(function () { try { input.focus(); } catch (e) {} }, 300); }
    }
    if (st.act === 'click') {
      var h = function () {
        el.removeEventListener('click', h, true);
        state.i = i + 1; save(state); sync(state.id, i + 1);
        setTimeout(function () {
          if (!state || state.i !== i + 1 || !document.contains(el)) return;
          // ยังอยู่หน้าเดิม: ขั้นถัดไปอยู่หน้านี้ก็ไปต่อ ไม่ใช่ (เช่น ฟอร์มยังกรอกไม่ครบ) ก็รอที่ขั้นเดิม
          if (i + 1 >= tour.steps.length) return;
          go(onPage(tour.steps[i + 1]) ? i + 1 : i, 1);
        }, 900);
      };
      el.addEventListener('click', h, true);
    }
  }
  document.addEventListener('click', function (e) {
    if (!state || !ui) return;
    var b = e.target.closest('[data-tr]');
    if (b && ui.card.contains(b)) {
      var a = b.getAttribute('data-tr');
      if (a === 'next') go(state.i + 1, 1);
      else if (a === 'back') go(state.i - 1, -1);
      else if (a === 'skip') stop();
      return;
    }
    var ns = e.target.closest('[data-tr-start]');
    if (ns && ui.card.contains(ns)) {
      var nid = ns.getAttribute('data-tr-start');
      var bk = (cur && cur.st.empty && cur.st.empty.back) || '';
      hide();
      if (T[nid] && T[nid].sub && state) { // ทัวร์ย่อย: ทำเสร็จแล้วมีปุ่มพากลับมาขั้นเดิม
        state = { id: nid, i: 0, parent: { id: state.id, i: state.i, url: here(), back: bk } };
        save(state); return go(0, 1);
      }
      return window.DdocTour.start(nid);
    }
    var d = e.target.closest('[data-tr-detour]');
    if (d && cur && cur.st.link) { // ไปทำหน้าอื่นก่อน แล้วกลับมาขั้นเดิม
      var parent = { id: state.id, i: state.i, url: here(), back: cur.st.link.back || '' };
      var sub = cur.st.link.sub;
      save(sub && T[sub] ? { id: sub, i: 0, parent: parent } : { id: state.id, i: state.i, ret: parent });
    }
  });
  document.addEventListener('keydown', function (e) { if (state && cur && e.key === 'Escape') stop(); });

  // ปุ่มลอย: กลับไปทำทัวร์ต่อ / ทำทัวร์ต่อ
  var fb = null;
  function floatBtn() {
    if (fb) { fb.remove(); fb = null; }
    var s = load();
    if (!s || !T[s.id]) return;
    build();
    var back = s.ret; // ทัวร์ย่อยที่ยังทำไม่จบ (มี parent) ให้ปุ่มพาทำต่อ ไม่ใช่พากลับ
    fb = document.createElement('button'); fb.type = 'button';
    if (back) {
      fb.className = 'tr-float back';
      fb.innerHTML = '← ' + esc(back.back || 'กลับไปทำทัวร์ต่อ') + ' (ขั้น ' + (back.i + 1) + '/' + T[back.id].steps.length + ')';
      fb.onclick = function () { save({ id: back.id, i: back.i, ret: back }); location.href = back.url; };
    } else {
      var tour = T[s.id], st = tour.steps[s.i] || {};
      fb.className = 'tr-float';
      fb.innerHTML = '🎓 ทำทัวร์ต่อ (ขั้น ' + (s.i + 1) + '/' + tour.steps.length + ')<span class="x" title="ปิดทัวร์">✕</span>';
      fb.onclick = function (e) {
        if (e.target.classList.contains('x')) { save(null); fb.remove(); return; }
        if (onPage(st)) { fb.remove(); fb = null; state = s; go(s.i, 1); }
        else if (st.go) location.href = st.go;
      };
    }
    document.body.appendChild(fb);
  }

  // ป้ายประกาศ "สอนใช้งาน" ให้เลือกทัวร์ หรือไว้ทีหลัง
  var SEEN = 'ddoc_tc_seen_' + WHO;
  function center() {
    build();
    var old = document.querySelector('.tc-ov'); if (old) old.remove();
    var ov = document.createElement('div'); ov.className = 'tc-ov';
    var ids = Object.keys(T).filter(function (k) { return !T[k].sub; }).sort(function (a, b) { return (T[a].n || 99) - (T[b].n || 99); });
    function render(prog) {
      var rows = ids.map(function (k) {
        var t = T[k], p = prog[k] || {};
        var stat = p.done ? '<span class="tc-ok">✔ ทำครบแล้ว</span>' : (p.step ? 'ทำถึงขั้น ' + (p.step + 1) : 'ประมาณ ' + (t.mins || 5) + ' นาที');
        return '<div class="tc-it"><span class="tc-ic">' + (t.icon || '📘') + '</span><span class="tc-t"><b>' + esc(t.title) + '</b><small>' + esc(t.desc || '') + '<br>' + stat + '</small></span>' +
          '<button type="button" class="tc-go' + (p.done ? ' soft' : '') + '" data-tc="' + k + '">' + (p.done ? 'ทำอีกครั้ง' : 'พาทำเลย') + '</button></div>';
      }).join('') + (window.DDOC_TOURS_SOON || []).map(function (t) {
        return '<div class="tc-it tc-soon"><span class="tc-ic">' + t.icon + '</span><span class="tc-t"><b>' + esc(t.title) + '</b><small>เร็วๆ นี้</small></span><button type="button" class="tc-go" disabled>เร็วๆ นี้</button></div>';
      }).join('');
      ov.innerHTML = '<div class="tc-box" role="dialog" aria-label="สอนใช้งาน"><div class="tc-top"><button type="button" class="tc-x" data-tc-close aria-label="ปิด">✕</button>' +
        '<span class="tc-tag">🎓 สอนใช้งาน</span><b>ให้ระบบพาทำทีละขั้นไหมครับ</b>' +
        '<p>หน้าจอจะไฮไลต์เฉพาะจุดที่ต้องกรอก พร้อมคำอธิบาย</p></div>' +
        '<div class="tc-list">' + rows + '</div>' +
        '<div class="tc-foot"><small>เปิดได้อีกที่เมนูบัญชี > สอนใช้งาน</small><button type="button" class="tr-btn" data-tc-close>ไว้ทีหลัง</button></div></div>';
    }
    render({});
    document.body.appendChild(ov);
    try { localStorage.setItem(SEEN, '1'); } catch (e) {}
    fetch('/me/tour', { credentials: 'same-origin' }).then(function (r) { return r.json(); })
      .then(function (j) { if (j && j.ok && document.contains(ov)) render(j.tours || {}); }).catch(function () {});
    ov.addEventListener('click', function (e) {
      var g = e.target.closest('[data-tc]');
      if (g) { ov.remove(); return window.DdocTour.start(g.getAttribute('data-tc')); }
      if (e.target === ov || e.target.closest('[data-tc-close]')) {
        ov.remove();
        // บอกทางกลับมาที่ป้ายนี้
        var tip = document.createElement('div'); tip.className = 'tc-tip';
        tip.innerHTML = '🎓 เปิดป้ายนี้อีกครั้งได้ที่ <b>เมนูบัญชี (มุมขวาบน) > สอนใช้งาน</b>';
        document.body.appendChild(tip); setTimeout(function () { tip.remove(); }, 6000);
      }
    });
  }

  window.DdocTour = {
    start: function (id) {
      if (!T[id]) return;
      if (fb) { fb.remove(); fb = null; }
      state = { id: id, i: 0 }; save(state);
      var st = T[id].steps[0];
      if (!onPage(st) && st.go) { location.href = st.go; return; }
      go(0, 1);
    },
    center: center,
    stop: stop
  };

  function boot() {
    var qs = new URLSearchParams(location.search);
    if (qs.get('tour') && T[qs.get('tour')]) return window.DdocTour.start(qs.get('tour'));
    if (qs.get('tours')) return center();
    var s = load();
    if (!s && WHO && !localStorage.getItem(SEEN) && /^\/(procurement|finance|admin|hr|academic|general|lunch)?$/.test(location.pathname)) {
      // เข้าระบบครั้งแรกในเครื่องนี้ และยังไม่เคยเริ่มทัวร์ไหนเลย: ถามว่าจะให้พาทำไหม
      fetch('/me/tour', { credentials: 'same-origin' }).then(function (r) { return r.json(); }).then(function (j) {
        if (j && j.ok && !Object.keys(j.tours || {}).length) setTimeout(center, 900);
        else try { localStorage.setItem(SEEN, '1'); } catch (e) {}
      }).catch(function () {});
      return;
    }
    if (!s || !T[s.id]) return;
    if (s.ret) {
      if (here() !== s.ret.url) return floatBtn();
      // กลับมาถึงหน้าเดิมแล้ว: เล่นต่อขั้นที่ค้างไว้ และกู้ข้อมูลที่กรอกค้างไว้ให้เอง (ร่างจาก form-draft.js)
      s = { id: s.ret.id || s.id, i: s.ret.i }; save(s);
      var tryR = 0;
      (function rs() { var b = document.querySelector('button[data-a="r"]'); if (b) b.click(); else if (tryR++ < 10) setTimeout(rs, 150); })();
    }
    var st = T[s.id].steps[s.i];
    if (st && onPage(st)) { state = s; setTimeout(function () { go(s.i, 1); }, 500); }
    else floatBtn();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot); else boot();
})();
