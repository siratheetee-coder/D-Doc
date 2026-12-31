/* ทัวร์สอนใช้งานแบบไฮไลต์ทีละช่อง (spotlight)
   ตัวทัวร์อยู่ใน static/tours.js (window.DDOC_TOURS) ความคืบหน้าเก็บในเครื่อง + ส่งขึ้น /me/tour
   ขั้นหนึ่ง: {page: regex ของ path+query, sel, up, pf, title, text, mark: 'req'|'opt'|'see', act: 'click'|'fill',
              link: {text, href, back, sub}}
   เสริม: go = ที่อยู่ของหน้านั้น ({pid}/{rid} จำจาก URL) · set = เลือกค่าให้ใน select · gt0 = ต้องมากกว่า 0
          {x?} = ไม่มีค่าก็เว้นว่าง · owner = ขั้นของไอดีหลักเท่านั้น · link.share = ลิงก์หน้าส่วนกลาง ต้องมีสิทธิ์งานใดงานหนึ่ง
          unless = มีของนี้แล้วข้ามขั้น · skip = ขั้นที่บางกรณีระบบพาข้ามหน้าไปเอง · jump = กดถัดไปแล้วเปลี่ยนหน้าให้
          hold = ปุ่มที่กดแล้วต้องเปลี่ยนหน้า ไม่เปลี่ยน = ยังไม่สำเร็จ รอขั้นเดิม
          wait = ยังไม่มีของนี้ แปลว่าขั้นก่อนหน้ายังไม่สำเร็จ ให้รอ ไม่ข้าม
          until = ไปต่อเมื่อของนี้ขึ้นมา (กดได้หลายทาง) · top = บนมือถือวางการ์ดไว้ด้านบน
          bad = เห็นของนี้แปลว่าบันทึกไม่ผ่าน ย้อนไปขั้นก่อน · pick = ช่องที่ต้องกรอกเมื่อ up คลุมหลายช่อง
          key = จุดเริ่มที่ start(id) กระโดดมาได้เมื่อทำขั้นก่อนหน้าไว้แล้ว
   link = ทางแยกไปหน้าอื่น (sub = ทัวร์ย่อยในหน้านั้น) แล้วมีปุ่มกลับมาขั้นเดิมเสมอ */
(function () {
  var KEY = 'ddoc_tour';
  var T = window.DDOC_TOURS || {};
  var me = document.currentScript, WHO = (me && me.getAttribute('data-who')) || '', OWNER = !!(me && me.getAttribute('data-owner'));
  var MOD = (me && me.getAttribute('data-mod')) || '';   // งานของหน้านี้ เช่น lunch ('' = หน้ารวม)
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
  // จำโครงการ/รอบที่กำลังทำจาก URL เพื่อพากลับมาหน้าเดิมได้
  function learn(s) {
    var c = s.ctx || (s.ctx = {}), m;
    if ((m = location.pathname.match(/^\/lunch\/round\/(\d+)/))) c.rid = m[1];
    else if ((m = location.pathname.match(/^\/lunch\/(\d+)/))) c.pid = m[1];
    else if ((m = location.pathname.match(/^\/academic\/classes\/(\d+)/))) c.cid = m[1];
    else if ((m = location.pathname.match(/^\/academic\/lesson-plans\/(\d+)/))) c.plan = m[1];
    else if ((m = location.pathname.match(/^\/admin\/incoming\/(\d+)/))) c.lid = m[1];
    else if ((m = location.pathname.match(/^\/admin\/(?:letters|memos|orders)\/(\d+)/))) c.did = m[1];
    else if ((m = location.pathname.match(/^\/hr\/(staff|leave-requests|travel-requests|workload)\/(\d+)/))) c[{ staff: 'hid', 'leave-requests': 'lvid', 'travel-requests': 'tvid', workload: 'wid' }[m[1]]] = m[2];
    else if ((m = location.pathname.match(/^\/general\/(behavior\/s|savings\/s|trips)\/(\d+)/))) c[{ 'behavior/s': 'bsid', 'savings/s': 'ssid', trips: 'trid' }[m[1]]] = m[2];
    else if ((m = location.pathname.match(/^\/approvals\/doc\/(\d+)/))) c.aid = m[1];
    else if ((m = location.pathname.match(/^\/(procurement|requisitions|assets\/disposal|finance\/accounts|finance\/disburse|finance\/loans)\/(\d+)/))) c[{ procurement: 'prid', requisitions: 'rqid', 'assets/disposal': 'dpid', 'finance/accounts': 'acid', 'finance/disburse': 'dvid', 'finance/loans': 'lnid' }[m[1]]] = m[2];
    else if ((m = location.pathname.match(/^\/academic\/(kinder\/)?student\/(\d+)/))) c[m[1] ? 'kid' : 'said'] = m[2];
    else if (/^\/academic\//.test(location.pathname)) ['cid', 'sid'].forEach(function (k) { if ((m = location.search.match(new RegExp('[?&]' + k + '=(\\d+)')))) c[k] = m[1]; });
    return s;
  }
  function url(st, ctx) {
    var bad = false, u = (st.go || '').replace(/\{(\w+)(\??)\}/g, function (_, k, opt) {
      var v = ctx && ctx[k];
      if (!v && !opt) bad = true;
      return v ? encodeURIComponent(v) : '';
    });
    return bad ? '/' + st.go.split('/')[1] : u;
  }
  function visible(el) {
    if (!el) return false;
    var r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== 'hidden';
  }
  function find(st) {
    var el = null;
    if (st.unless && document.querySelector(st.unless)) return null;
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
    '.tc-now{display:inline-block;background:#dcfce7;color:#166534;border-radius:999px;padding:1px 10px;font-size:12px;font-weight:600;margin:2px 0}' +
    '.tc-all{border:0;background:none;color:#6d28d9;font:inherit;font-weight:600;padding:10px;min-height:44px;cursor:pointer}' +
    '.tc-ok{color:#15803d;font-weight:600}' +
    '.tc-go{flex:none;border:0;border-radius:12px;padding:8px 14px;font:inherit;font-weight:700;color:#fff;background:linear-gradient(135deg,#7c3aed,#db2777);cursor:pointer}' +
    '.tc-go.soft{background:#ede9fe;color:#6d28d9}' +
    '.tc-soon{opacity:.55}.tc-soon .tc-go{background:#e5e7eb;color:#6b7280;cursor:default}' +
    '.tc-tip{position:fixed;top:72px;right:18px;z-index:10000;max-width:320px;background:#fff;border-radius:14px;padding:12px 16px;box-shadow:0 12px 32px rgba(15,23,42,.25);font-size:14px;line-height:1.6;color:#374151;animation:tcu .3s ease}' +
    '.tc-tip:before{content:"";position:absolute;top:-7px;right:36px;border:7px solid transparent;border-top:0;border-bottom-color:#fff}' +
    '.tc-foot{flex:none;display:flex;align-items:center;gap:10px;padding:10px 20px 18px}.tc-foot small{color:#6b7280;margin-right:auto}' +
    '.tr-fold{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-top:8px;font-size:13px;color:#6b7280}.tr-fold button{border:0;border-radius:999px;padding:7px 14px;background:#f3e8ff;color:#6d28d9;font:inherit;font-weight:700;cursor:pointer}.tr-card.fold .tr-text,.tr-card.fold .tr-link,.tr-card.fold .tr-wait,.tr-card.fold .tr-skip,.tr-card.fold .tr-fold span{display:none}.tr-card.fold .tr-fold{margin-top:4px;justify-content:flex-end}' +
    '@media(max-width:560px){body.tr-on{padding-bottom:var(--tr-pad,0)!important}.tr-card{left:0!important;right:0;top:auto!important;bottom:0;width:auto;max-width:none;border-radius:18px 18px 0 0}.tr-card.up{top:0!important;bottom:auto;border-radius:0 0 18px 18px;padding-top:calc(16px + env(safe-area-inset-top,0px))}' +
    '.tc-ov{align-items:flex-end;padding:0}.tc-box{border-radius:24px 24px 0 0;max-height:calc(100% - 24px)}.tc-top{padding:18px 20px 16px}.tc-top b{font-size:20px;padding-right:36px}.tc-list{padding:12px 12px 8px}.tc-foot{padding:10px 16px calc(12px + env(safe-area-inset-bottom,0px))}}';

  var ui = null, state = null, cur = null, follow = null, touched = false;
  ['wheel', 'touchmove', 'keydown'].forEach(function (n) { document.addEventListener(n, function () { touched = true; }, { passive: true, capture: true }); });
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
    var c = ui.card, top, left; c.style.width = '';
    var cw = c.offsetWidth, ch = c.offsetHeight;
    if (r.bottom + 14 + ch < innerHeight) { top = r.bottom + 14; left = r.left; }
    else if (r.top - 14 - ch > 0) { top = r.top - 14 - ch; left = r.left; }
    else if (r.right + 14 + cw < innerWidth) { top = r.top; left = r.right + 14; }
    else {
      // กรอบสูงเกินจอ: วางการ์ดด้านซ้าย หุบให้แคบลงเท่าที่ว่าง จะได้ไม่ทับปุ่มในกรอบ
      if (r.left >= 280 && r.left < cw + 26) { c.style.width = (r.left - 26) + 'px'; cw = c.offsetWidth; ch = c.offsetHeight; }
      top = Math.max(12, innerHeight - ch - 12); left = r.left - cw - 14;
    }
    c.style.left = Math.max(12, Math.min(left, innerWidth - cw - 12)) + 'px';
    c.style.top = Math.max(12, Math.min(top, innerHeight - ch - 12)) + 'px';
  }

  // มือถือ: ปุ่มบันทึกที่ติดขอบล่างของจอเลื่อนหนีการ์ดไม่ได้ ย้ายการ์ดขึ้นไปอยู่ด้านบนแทน
  function pinned(el) {
    if (innerWidth > 560 || el.closest('dialog[open]')) return false;
    for (var e = el; e && e !== document.body; e = e.parentElement) {
      var s = getComputedStyle(e);
      if ((s.position === 'fixed' || s.position === 'sticky') && s.bottom !== 'auto') return true;
    }
    return false;
  }
  // เลื่อนช่องมาให้เห็น · บนมือถือการ์ดคำอธิบายทับครึ่งล่างของจอ จึงต้องวางช่องไว้เหนือการ์ด ไม่ใช่กลางจอ
  function bring(el, now) {
    if (Math.abs(el.getBoundingClientRect().top) > innerHeight * 2) now = true;   // ไกลมาก เลื่อนช้าๆ จะมองไม่ทัน
    if (innerWidth > 560 || el.closest('dialog[open]')) return el.scrollIntoView({ block: 'center', behavior: now ? 'auto' : 'smooth' });
    var r = el.getBoundingClientRect(), room = innerHeight - ui.card.offsetHeight;
    document.body.style.setProperty('--tr-pad', (ui.card.offsetHeight + 40) + 'px');
    var head = cur && cur.st.top ? ui.card.offsetHeight + 14 : 84;   // การ์ดอยู่ด้านบน ช่องต้องเริ่มใต้การ์ด
    scrollBy({ top: r.top - Math.max(head, (room - r.height) / 2), behavior: now ? 'auto' : 'smooth' });
  }

  function stop(done) {
    var s = state; hide(); state = null;
    if (s && done) sync(s.id, T[s.id].steps.length, true);
    // ทัวร์ย่อยจบ: เหลือปุ่มพากลับไปทัวร์หลัก
    if (s && s.parent) save({ id: s.parent.id, i: s.parent.i, ret: s.parent, ctx: s.ctx });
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
    // ขั้นของไอดีหลัก · ขั้นที่ระบบข้ามหน้าให้ · ทำไว้แล้ว
    if ((st.owner && !OWNER) || (st.skip && i > 0 && !onPage(st)) || (st.unless && onPage(st) && document.querySelector(st.unless))) {
      if (i > 0 || dir > 0 || !dir) return go(i + (dir || 1), dir || 1);
    }
    if (!onPage(st)) {
      hide();
      if (dir > 0 && i > 0 && tour.steps[i - 1].jump) { location.href = url(st, state.ctx); return; }
      return floatBtn();
    }
    // ระหว่างหาช่องของขั้นใหม่ ปิดปุ่มไว้ก่อน กดถัดไปซ้ำจะได้ไม่ข้ามขั้น · หน้าโหลดนิ่งแล้วไม่ต้องรอนาน
    if (ui) ui.card.querySelectorAll('[data-tr=next],[data-tr=back]').forEach(function (b) { b.disabled = true; });
    var tries = document.readyState === 'complete' && cur ? 6 : 0;
    (function look() {
      var el = find(st);
      if (!el && tries++ < 8) return setTimeout(look, 150);
      if (!el && st.wait) { hide(); floatBtn(); return watch(st, i); }   // ขั้นก่อนหน้ายังไม่สำเร็จ เช่น บันทึกแล้วเลขซ้ำ
      if (!el && st.empty) return showEmpty(st, tour);
      if (!el) return go(i + (dir || 1), dir);   // หาช่องไม่เจอ (ซ่อนตามสิทธิ์/รูปแบบ) ข้ามไป
      show(st, el, i, tour);
    })();
  }
  // รอของที่ขึ้นมาในหน้าเดิม (เช่น กล่องที่เปิดจากปุ่มอื่น) พอขึ้นแล้วพาทำต่อเอง
  function watch(st, i) {
    var w = setInterval(function () {
      if (!state || state.i !== i || cur || !fb) return clearInterval(w);
      if (st.sel.split('||').some(function (s) { return visible(document.querySelector(s.trim())); })) { clearInterval(w); go(i, 1); }
    }, 500);
  }
  function showEmpty(st, tour) {
    // ยังไม่มีข้อมูลให้ทำขั้นนี้ เช่น ยังไม่มีเรื่องจัดซื้อ: บอกว่าต้องทำอะไรก่อน
    build(); hide(); document.body.classList.add('tr-on');
    ui.card.innerHTML = '<h4>' + esc(tour.title) + '</h4><div class="tr-text">' + st.empty.text + '</div>' +
      '<div class="tr-foot" style="margin-top:12px"><small></small><button type="button" class="tr-btn" data-tr="skip">ไว้ทีหลัง</button>' +
      (st.empty.tour && T[st.empty.tour] ? '<button type="button" class="tr-btn pri" data-tr-start="' + st.empty.tour + '">' + esc(st.empty.btn || 'เริ่มทัวร์นั้นเลย') + '</button>' : '') + '</div>';
    ui.card.classList.remove('up');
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
    // ไอดีอื่นไม่ต้องเห็นจำนวนขั้นของไอดีหลัก
    var mine = tour.steps.filter(function (x) { return OWNER || !x.owner; }), n = mine.length, last = mine.indexOf(st) === n - 1;
    var mark = st.act ? '<span class="tr-mark do">👆 ลองทำเลย</span>' : st.mark === 'req' ? '<span class="tr-mark req">⚠️ ต้องกรอก</span>' : st.mark === 'opt' ? '<span class="tr-mark opt">💡 ไม่กรอกก็ได้</span>' : st.mark === 'see' ? '<span class="tr-mark opt">👀 ดูตรงนี้</span>' : '';
    // ลิงก์ที่ต้องใช้ไอดีหลัก (owner:true): ไอดีอื่นเห็นข้อความแนะนำแทน
    var mods = (state.ctx || {}).mods || [];
    var link = !st.link ? '' : (st.link.owner && !OWNER) || (st.link.need && !mods.includes(st.link.need)) ||
      (st.link.share && !OWNER && !st.link.share.some(function (x) { return mods.includes(x); })) ? '<div class="tr-text" style="margin-top:6px;color:#7c3aed">' + esc(st.link.other || 'ถ้ายังไม่ได้ตั้ง แจ้งผู้ดูแลระบบของโรงเรียน') + '</div>'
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
    // ขั้นที่มีช่องให้กรอก: ไม่ปิดหน้าจอ ผู้ใช้ต้องพิมพ์และเลือกจากรายการที่เด้งนอกกรอบได้
    if (st.act || st.mark) ui.block.remove(); else host.appendChild(ui.block);
    if (st.set && el.tagName === 'SELECT' && el.value !== st.set) { el.value = st.set; el.dispatchEvent(new Event('change', { bubbles: true })); }
    cur = { el: el, st: st };
    ui.card.classList.toggle('up', !!st.top || pinned(el));
    ui.card.classList.remove('fold');
    // มือถือ: ส่วนที่ไฮไลต์สูงกว่าที่ว่างเหนือการ์ด บอกให้เลื่อนดู และย่อการ์ดได้
    if (innerWidth <= 560 && el.getBoundingClientRect().height > innerHeight - ui.card.offsetHeight - 90)
      ui.card.querySelector('.tr-bar').insertAdjacentHTML('beforebegin', '<div class="tr-fold"><span>เลื่อนจอดูส่วนที่เหลือได้</span><button type="button" data-tr="fold">ย่อการ์ด</button></div>');
    // ปุ่มอยู่ในตารางที่ต้องปัดไปทางขวา (มือถือ): เลื่อนตารางให้เห็นปุ่มก่อน
    for (var sc = el.parentElement; sc && sc !== document.body; sc = sc.parentElement) {
      if (sc.scrollWidth <= sc.clientWidth + 4 || !/auto|scroll/.test(getComputedStyle(sc).overflowX)) continue;
      var er = el.getBoundingClientRect(), sr = sc.getBoundingClientRect();
      if (er.width < sr.width && (er.right > sr.right || er.left < sr.left)) sc.scrollLeft += er.left - sr.left - (sr.width - er.width) / 2;
    }
    bring(el);
    place();
    // รูปและสคริปต์ของหน้ายังโหลดอยู่ ตำแหน่งช่องเลื่อนได้: ตามกรอบไปเรื่อยๆ และช่วงแรกดึงช่องกลับมาในจอ
    clearInterval(follow); var ticks = 0;
    follow = setInterval(function () {
      if (!cur || cur.el !== el) return clearInterval(follow);
      var r = el.getBoundingClientRect();
      if (++ticks <= 8 && ticks % 3 === 0 && !touched && (r.top > (innerWidth > 560 || ui.card.classList.contains('up') ? innerHeight : ui.card.getBoundingClientRect().top) - 60 || r.bottom < 90)) bring(el, true);
      // ในหน้าต่างเลื่อนได้จำกัด: ปุ่มท้ายหน้าต่างยังอยู่ใต้การ์ด ก็ย้ายการ์ดขึ้นบน
      var ch = ui.card.offsetHeight;
      if (ticks === 3 && innerWidth <= 560 && el.closest('dialog[open]') && r.bottom > innerHeight - ch && r.top > ch) ui.card.classList.add('up');
      place();
    }, 250);
    window.addEventListener('resize', place); window.addEventListener('scroll', place, true);
    var nx = ui.card.querySelector('[data-tr=next]');
    if (st.act === 'fill') {
      var input = el.matches('input,select,textarea') ? el : el.querySelector(st.pick || 'input,select,textarea');
      var chk = function () { if (nx) nx.disabled = !(input && String(input.value || '').trim() && (!st.gt0 || parseFloat(input.value) > 0)); };
      chk();
      if (input) { input.addEventListener('input', chk); input.addEventListener('change', chk); setTimeout(function () { try { input.focus(); } catch (e) {} }, 300); }
    }
    if (st.until) {   // ทำได้หลายทาง: ดูผลที่ขึ้นมาแทนการดูว่ากดปุ่มไหน
      var u = setInterval(function () {
        if (!cur || cur.el !== el || !state || state.i !== i) return clearInterval(u);
        if (visible(document.querySelector(st.until))) { clearInterval(u); go(i + 1, 1); }
      }, 300);
    } else if (st.act === 'click') {
      var h = function () {
        el.removeEventListener('click', h, true);
        // ส่งฟอร์มสำเร็จ = กำลังเปลี่ยนหน้า อย่าเดินขั้นต่อบนหน้าเดิมระหว่างรอ (เน็ตช้า)
        var sent = false;
        if (el.form) el.form.addEventListener('submit', function (ev) { setTimeout(function () { sent = !ev.defaultPrevented; }, 0); }, { once: true });
        state.i = i + 1; save(state); sync(state.id, i + 1);
        setTimeout(function () {
          if (sent || !state || state.i !== i + 1 || !document.contains(el)) return;
          // hold: กดแล้วต้องเปลี่ยนหน้า ถ้ายังอยู่ที่เดิม (ยังเลือกไม่ครบ หรือกำลังถามยืนยัน) ให้รอขั้นเดิม
          if (st.hold) { state.i = i; save(state); return; }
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
      else if (a === 'fold') { b.textContent = ui.card.classList.toggle('fold') ? 'ขยายการ์ด' : 'ย่อการ์ด'; place(); }
      return;
    }
    var ns = e.target.closest('[data-tr-start]');
    if (ns && ui.card.contains(ns)) {
      var nid = ns.getAttribute('data-tr-start');
      var bk = (cur && cur.st.empty && cur.st.empty.back) || '';
      hide();
      if (T[nid] && T[nid].sub && state) { // ทัวร์ย่อย: ทำเสร็จแล้วมีปุ่มพากลับมาขั้นเดิม
        state = { id: nid, i: 0, ctx: state.ctx, parent: { id: state.id, i: state.i, url: here(), back: bk } };
        save(state); return go(0, 1);
      }
      return window.DdocTour.start(nid);
    }
    var d = e.target.closest('[data-tr-detour]');
    if (d && cur && cur.st.link) { // ไปทำหน้าอื่นก่อน แล้วกลับมาขั้นเดิม
      var parent = { id: state.id, i: state.i, url: here(), back: cur.st.link.back || '' };
      var sub = cur.st.link.sub;
      save(sub && T[sub] ? { id: sub, i: 0, parent: parent, ctx: state.ctx } : { id: state.id, i: state.i, ret: parent, ctx: state.ctx });
    }
  });
  document.addEventListener('keydown', function (e) { 
    // Esc ในช่องกรอกใช้ปิดรายการเลือก ไม่ใช่ปิดทัวร์
    if (state && cur && e.key === 'Escape' && !e.defaultPrevented && !/^(INPUT|SELECT|TEXTAREA)$/.test(e.target.tagName)) stop();
  });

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
      fb.onclick = function () { save({ id: back.id, i: back.i, ret: back, ctx: s.ctx }); location.href = back.url; };
    } else {
      var tour = T[s.id], st = tour.steps[s.i] || {};
      fb.className = 'tr-float';
      fb.innerHTML = '🎓 ทำทัวร์ต่อ (ขั้น ' + (s.i + 1) + '/' + tour.steps.length + ')<span class="x" title="ปิดทัวร์">✕</span>';
      fb.onclick = function (e) {
        if (e.target.classList.contains('x')) { save(null); fb.remove(); return; }
        if (onPage(st)) { fb.remove(); fb = null; state = s; go(s.i, 1); }
        else if (st.go) location.href = url(st, s.ctx);
      };
    }
    document.body.appendChild(fb);
  }

  // ป้ายประกาศ "สอนใช้งาน" ให้เลือกทัวร์ หรือไว้ทีหลัง
  // อยู่ในงานไหน แสดงเฉพาะทัวร์ของงานนั้น · หน้ารวมที่เด้งเองครั้งแรกแสดงเฉพาะเรื่องส่วนกลาง
  var SEEN = 'ddoc_tc_seen_' + WHO;
  var HEAD = {
    lunch: ['สอนใช้งานอาหารกลางวัน', 'โรงเรียนทำอาหารกลางวันแบบไหนครับ', 'เลือกรูปแบบ แล้วระบบพาทำทีละขั้นเฉพาะรูปแบบนั้น'],
    academic: ['สอนใช้งานวิชาการ', 'วันนี้จะทำเรื่องไหนครับ', 'เลือกเรื่อง แล้วระบบพาทำทีละขั้นบนหน้าจอจริง'],
    admin: ['สอนใช้งานธุรการ', 'วันนี้จะทำเรื่องไหนครับ', 'เลือกเรื่อง แล้วระบบพาทำทีละขั้นบนหน้าจอจริง'],
    hr: ['สอนใช้งานบุคคล', 'วันนี้จะทำเรื่องไหนครับ', 'เลือกเรื่อง แล้วระบบพาทำทีละขั้นบนหน้าจอจริง'],
    general: ['สอนใช้งานบริหารทั่วไป', 'วันนี้จะทำเรื่องไหนครับ', 'เลือกเรื่อง แล้วระบบพาทำทีละขั้นบนหน้าจอจริง'],
    director: ['สอนใช้งานสำหรับ ผอ.', 'วันนี้จะทำเรื่องไหนครับ', 'เลือกเรื่อง แล้วระบบพาอนุมัติทีละขั้นบนหน้าจอจริง'],
    procurement: ['สอนใช้งานพัสดุ', 'วันนี้จะทำเรื่องไหนครับ', 'เลือกเรื่อง แล้วระบบพาทำทีละขั้นบนหน้าจอจริง'],
    finance: ['สอนใช้งานการเงิน', 'วันนี้จะทำเรื่องไหนครับ', 'เลือกเรื่อง แล้วระบบพาทำทีละขั้นบนหน้าจอจริง']
  };
  function ofMod(m) {
    return Object.keys(T).filter(function (k) { return !T[k].sub && (m === 'all' || (T[k].mod || 'home') === m); })
      .sort(function (a, b) { return (T[a].mod || '').localeCompare(T[b].mod || '') || (T[a].n || 99) - (T[b].n || 99); });
  }
  function info() { return fetch('/me/tour' + (MOD ? '?mod=' + MOD : ''), { credentials: 'same-origin' }).then(function (r) { return r.json(); }); }
  function markSeen(m) {
    try { localStorage.setItem(SEEN + '_' + m, '1'); } catch (e) {}
    try { fetch('/me/tour', { method: 'POST', headers: { 'Content-Type': 'application/json' }, credentials: 'same-origin', body: JSON.stringify({ seen: m }) }); } catch (e) {}
  }
  function center(m, data) {
    if (!m) m = ofMod(MOD).length ? MOD : 'all';
    if (!data) {
      return info().then(function (j) { center(m, j && j.ok ? j : { tours: {} }); }).catch(function () { center(m, { tours: {} }); });
    }
    build();
    var old = document.querySelector('.tc-ov'); if (old) old.remove();
    function can(k) { return !data.allow || data.allow.indexOf(k) >= 0; }
    var ids = ofMod(m).filter(can), more = m !== 'all' && ofMod('all').filter(can).length > ids.length;
    if (!ids.length) return more ? center('all', data) : (location.href = '/tours');
    var prog = data.tours || {}, L = data.lunch || {};
    function using(k) { var s = L[T[k].mode]; return !!(s && s.at !== 'project'); }
    if (m === 'lunch') ids.sort(function (a, b) { return using(b) - using(a) || T[a].n - T[b].n; });
    var rows = ids.map(function (k) {
      var t = T[k], p = prog[k] || {};
      var stat = p.done ? '<span class="tc-ok">✔ ทำครบแล้ว</span>' : (p.step ? 'ทำถึงขั้น ' + (p.step + 1) : 'ประมาณ ' + (t.mins || 5) + ' นาที');
      return '<div class="tc-it"><span class="tc-ic">' + (t.icon || '📘') + '</span><span class="tc-t"><b>' + (m === 'all' ? { procurement: 'พัสดุ: ', finance: 'การเงิน: ', lunch: 'อาหารกลางวัน: ', academic: 'วิชาการ: ', admin: 'ธุรการ: ', hr: 'บุคคล: ', general: 'บริหารทั่วไป: ', director: 'ผอ.: ' }[t.mod] || '' : '') + esc(t.title) + '</b>' +
        (using(k) ? '<span class="tc-now">โรงเรียนใช้แบบนี้อยู่</span>' : '') + '<small>' + esc(t.desc || '') + '<br>' + stat + '</small></span>' +
        '<button type="button" class="tc-go' + (p.done ? ' soft' : '') + '" data-tc="' + k + '">' + (p.done ? 'ทำอีกครั้ง' : 'พาทำเลย') + '</button></div>';
    }).join('');
    var h = HEAD[m] || ['สอนใช้งาน', 'ให้ระบบพาทำทีละขั้นไหมครับ'];
    var ov = document.createElement('div'); ov.className = 'tc-ov';
    ov.innerHTML = '<div class="tc-box" role="dialog" aria-label="สอนใช้งาน"><div class="tc-top"><button type="button" class="tc-x" data-tc-close aria-label="ปิด">✕</button>' +
      '<span class="tc-tag">🎓 ' + h[0] + '</span><b>' + h[1] + '</b>' +
      '<p>' + (h[2] || 'หน้าจอจะไฮไลต์เฉพาะจุดที่ต้องกรอก พร้อมคำอธิบาย') + '</p></div>' +
      '<div class="tc-list">' + rows + (more ? '<button type="button" class="tc-all" data-tc-all>ดูทัวร์ของงานอื่น</button>' : '') + '</div>' +
      '<div class="tc-foot"><small>เปิดได้อีกที่เมนูบัญชี > สอนใช้งาน</small><button type="button" class="tr-btn" data-tc-close>ไว้ทีหลัง</button></div></div>';
    document.body.appendChild(ov);
    if (m !== 'all') markSeen(m);
    ov.addEventListener('click', function (e) {
      var g = e.target.closest('[data-tc]');
      if (g) { ov.remove(); return window.DdocTour.start(g.getAttribute('data-tc')); }
      if (e.target.closest('[data-tc-all]')) return center('all', data);
      if (e.target === ov || e.target.closest('[data-tc-close]')) {
        ov.remove();
        // บอกทางกลับมาที่ป้ายนี้
        var tip = document.createElement('div'); tip.className = 'tc-tip';
        tip.innerHTML = '🎓 เปิดป้ายนี้อีกครั้งได้ที่ <b>เมนูบัญชี (มุมขวาบน) > สอนใช้งาน</b>';
        document.body.appendChild(tip); setTimeout(function () { tip.remove(); }, 6000);
      }
    });
  }

  function begin(id, i, ctx) {
    if (fb) { fb.remove(); fb = null; }
    state = { id: id, i: i, ctx: ctx || {} }; save(state);
    var st = T[id].steps[i];
    if (!onPage(st) && st.go) { location.href = url(st, state.ctx); return; }
    go(i, 1);
  }
  window.DdocTour = {
    start: function (id) {
      if (!T[id]) return;
      var mod = T[id].mod;
      if (['lunch', 'academic', 'admin', 'hr', 'general', 'procurement', 'finance'].indexOf(mod) < 0) return begin(id, 0);
      // ถามก่อนว่าทำถึงไหนแล้ว จะได้ไม่สร้างโครงการ รอบ หรือห้องเรียนซ้ำ
      fetch('/me/tour?mod=' + mod, { credentials: 'same-origin' }).then(function (r) { return r.json(); }).catch(function () { return {}; }).then(function (j) {
        var s = (mod === 'lunch' ? (j.lunch || {})[T[id].mode] : id === 'acad_setup' ? j.academic : null) || {}, i = 0;
        T[id].steps.forEach(function (st, n) { if (st.key && st.key === (T[id].mode === 'self' && s.at === 'plan' ? 'round' : s.at)) i = n; });
        begin(id, i, { pid: s.pid, rid: s.rid, cid: s.cid, lv: s.lv, mods: j.mods || [] });
      });
    },
    center: center,
    stop: stop
  };

  function boot() {
    var qs = new URLSearchParams(location.search);
    if (qs.get('tour') && T[qs.get('tour')]) return window.DdocTour.start(qs.get('tour'));
    if (qs.get('tours')) return center();
    var s = load();
    var m = location.pathname === '/' && MOD !== 'director' ? 'home' : MOD;   // ผอ. เห็นทัวร์อนุมัติตั้งแต่หน้าหลัก
    if (!s && WHO && /^\/(procurement|finance|admin|hr|academic|lunch|general|general\/(assembly|behavior|savings)|approvals)?$/.test(location.pathname) && ofMod(m).length &&
        !localStorage.getItem(SEEN + '_' + m) && !(m === 'home' && localStorage.getItem(SEEN))) {
      // เข้างานนี้ครั้งแรก และยังไม่เคยเริ่มทัวร์ของงานนี้: ถามว่าจะให้พาทำไหม (จำที่เซิร์ฟเวอร์ ใช้ได้ทุกเครื่อง)
      info().then(function (j) {
        if (!j || !j.ok) return;
        var tried = Object.keys(j.tours || {}).some(function (k) { return m === 'home' || ((T[k] || {}).mod === m); });
        var any = ofMod(m).some(function (k) { return (j.allow || []).indexOf(k) >= 0; });
        if (tried || !any || (j.seen || []).indexOf(m) >= 0) { try { localStorage.setItem(SEEN + '_' + m, '1'); } catch (e) {} return; }
        setTimeout(function () { if (!state) center(m, j); }, 900);
      }).catch(function () {});
      return;
    }
    if (!s || !T[s.id]) return;
    if (s.ret) {
      if (here() !== s.ret.url) return floatBtn();
      // กลับมาถึงหน้าเดิมแล้ว: เล่นต่อขั้นที่ค้างไว้ และกู้ข้อมูลที่กรอกค้างไว้ให้เอง (ร่างจาก form-draft.js)
      s = { id: s.ret.id || s.id, i: s.ret.i, ctx: s.ctx }; save(s);
      var tryR = 0;
      (function rs() { var b = document.querySelector('button[data-a="r"]'); if (b) b.click(); else if (tryR++ < 10) setTimeout(rs, 150); })();
    }
    learn(s);
    var all = T[s.id].steps, st = all[s.i];
    if (st && !onPage(st)) {
      // เพิ่งกดปุ่มแล้วระบบพามาหน้าของขั้นถัดไป (หรือข้ามหน้าไปอีกขั้น) · บันทึกไม่ผ่านแล้วถูกส่งกลับ ให้อยู่ที่ฟอร์มเดิม
      var j = s.i;
      while (all[j] && !onPage(all[j]) && (all[j].skip || (j === s.i && all[j].act === 'click'))) j++;
      if (all[j] && onPage(all[j])) s.i = j;
      else if (/[?&]err=/.test(location.search) && s.i > 0 && onPage(all[s.i - 1])) s.i--;
      st = all[s.i];
    } else if (st && /[?&]err=/.test(location.search) && s.i > 0 && all[s.i - 1].act === 'click' && onPage(all[s.i - 1])) st = all[--s.i];   // ฟอร์มที่บันทึกแล้วกลับหน้าเดิม
    // บันทึกไม่ผ่านแต่ระบบแสดงฟอร์มเดิมในหน้าเดิม: กลับไปขั้นบันทึก
    if (st && st.bad && s.i > 0 && document.querySelector(st.bad)) st = all[--s.i];
    save(s);
    if (st && onPage(st)) { state = s; setTimeout(function () { go(s.i, 1); }, 500); }
    else floatBtn();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot); else boot();
})();
