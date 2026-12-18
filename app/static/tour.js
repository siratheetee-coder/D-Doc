/* ทัวร์สอนใช้งานแบบไฮไลต์ทีละช่อง (spotlight)
   ตัวทัวร์อยู่ใน static/tours.js (window.DDOC_TOURS) ความคืบหน้าเก็บในเครื่อง + ส่งขึ้น /me/tour
   ขั้นหนึ่ง: {page: regex ของ path, sel: ตัวเลือก, title, text, mark: 'req'|'opt', act: 'click'|'fill',
              link: {text, href, back}, go: url ถ้าอยู่ผิดหน้า} */
(function () {
  var KEY = 'ddoc_tour';
  var T = window.DDOC_TOURS || {};
  function load() { try { return JSON.parse(localStorage.getItem(KEY) || 'null'); } catch (e) { return null; } }
  function save(s) { try { s ? localStorage.setItem(KEY, JSON.stringify(s)) : localStorage.removeItem(KEY); } catch (e) {} }
  function sync(id, step, done) {
    try {
      fetch('/me/tour', { method: 'POST', headers: { 'Content-Type': 'application/json' }, credentials: 'same-origin',
        body: JSON.stringify({ tour: id, step: step, done: !!done }) });
    } catch (e) {}
  }
  function esc(t) { var d = document.createElement('div'); d.textContent = t == null ? '' : t; return d.innerHTML; }
  function onPage(st) { return !st.page || new RegExp(st.page).test(location.pathname + location.search); }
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
    // อยู่ในขั้นของฟอร์มหลายขั้นที่ซ่อนอยู่: เปิดขั้นนั้นก่อน
    var sec = el.closest('[data-step][hidden]');
    if (sec && window.pfGo) window.pfGo(+sec.getAttribute('data-step'), true);
    // ซ่อนใน combo-pick: ชี้กล่องที่มองเห็นแทน
    if (!visible(el) && el.parentElement && visible(el.parentElement)) el = el.parentElement;
    if (st.up && el.closest(st.up)) el = el.closest(st.up);
    return visible(el) ? el : null;
  }

  var ui = null, state = null, cur = null, lockT = 0;

  function build() {
    if (ui) return ui;
    var css = document.createElement('style');
    css.textContent =
      '.tr-hole{position:fixed;z-index:9998;border-radius:12px;pointer-events:none;box-shadow:0 0 0 9999px rgba(15,23,42,.62),0 0 0 3px #a78bfa,0 0 22px 6px rgba(139,92,246,.55);transition:all .28s ease}' +
      '.tr-block{position:fixed;inset:0;z-index:9997}' +
      '.tr-card{position:fixed;z-index:9999;width:340px;max-width:calc(100vw - 24px);background:#fff;border-radius:16px;box-shadow:0 18px 48px rgba(15,23,42,.35);padding:16px 18px 14px;font-size:15px;line-height:1.6;color:#1f2937;transition:top .28s ease,left .28s ease}' +
      '.tr-card h4{margin:0 0 6px;font-size:17px;color:#4c1d95;display:flex;gap:6px;align-items:center}' +
      '.tr-mark{font-size:12px;font-weight:600;border-radius:999px;padding:1px 8px;margin-left:auto;white-space:nowrap}' +
      '.tr-mark.req{background:#fff1f2;color:#be123c}.tr-mark.opt{background:#ecfeff;color:#0e7490}.tr-mark.do{background:#f5f3ff;color:#6d28d9}' +
      '.tr-text{margin:0}.tr-text ul{margin:4px 0 0;padding-left:20px}' +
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
      '@media(max-width:560px){.tr-card{left:0!important;right:0;top:auto!important;bottom:0;width:auto;max-width:none;border-radius:18px 18px 0 0}}';
    document.head.appendChild(css);
    var hole = document.createElement('div'); hole.className = 'tr-hole';
    var block = document.createElement('div'); block.className = 'tr-block';
    var card = document.createElement('div'); card.className = 'tr-card';
    ui = { hole: hole, block: block, card: card };
    return ui;
  }
  function hide() {
    if (!ui) return;
    [ui.hole, ui.block, ui.card].forEach(function (e) { e.remove(); });
    window.removeEventListener('resize', place); window.removeEventListener('scroll', place, true);
    cur = null;
  }
  function place() {
    if (!cur || !cur.el) return;
    var r = cur.el.getBoundingClientRect(), p = 6;
    var h = ui.hole.style;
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
    var s = state; hide(); save(null); state = null;
    if (s && done) sync(s.id, (T[s.id] || { steps: [] }).steps.length, true);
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
      if (!el) return go(i + (dir || 1), dir);   // หาช่องไม่เจอ (ซ่อนตามสิทธิ์/รูปแบบ) ข้ามไป
      show(st, el, i, tour);
    })();
  }
  function show(st, el, i, tour) {
    build();
    var n = tour.steps.length, last = i === n - 1;
    var mark = st.act ? '<span class="tr-mark do">👆 ลองทำเลย</span>' : st.mark === 'req' ? '<span class="tr-mark req">⚠️ ต้องกรอก</span>' : st.mark === 'opt' ? '<span class="tr-mark opt">💡 ไม่กรอกก็ได้</span>' : '';
    var link = st.link ? '<a class="tr-link" href="' + esc(st.link.href) + '" data-tr-detour>' + esc(st.link.text) + ' →</a>' : '';
    var wait = st.act === 'click' ? '<div class="tr-wait">กดที่ปุ่มที่ไฮไลต์ไว้เพื่อไปต่อ</div>' : st.act === 'fill' ? '<div class="tr-wait">กรอกช่องนี้ก่อน แล้วกด "ถัดไป"</div>' : '';
    ui.card.innerHTML = '<h4>' + esc(st.title) + mark + '</h4><div class="tr-text">' + st.text + '</div>' + link + wait +
      '<div class="tr-bar"><i style="width:' + Math.round((i + 1) / n * 100) + '%"></i></div>' +
      '<div class="tr-foot"><small>ขั้น ' + (i + 1) + ' จาก ' + n + '</small>' +
      (i > 0 && onPage(tour.steps[i - 1]) ? '<button type="button" class="tr-btn" data-tr="back">ย้อนกลับ</button>' : '') +
      (st.act === 'click' ? '' : '<button type="button" class="tr-btn pri" data-tr="next">' + (last ? 'จบทัวร์ 🎉' : 'ถัดไป') + '</button>') +
      '</div><button type="button" class="tr-skip" data-tr="skip">ข้ามทัวร์</button>';
    document.body.appendChild(ui.hole); document.body.appendChild(ui.card);
    // ขั้นดูอย่างเดียว: กันคลิกส่วนอื่น ขั้นลงมือทำ: ให้กดช่องเป้าหมายได้
    if (st.act) ui.block.remove(); else document.body.appendChild(ui.block);
    cur = { el: el, st: st };
    el.scrollIntoView({ block: 'center', behavior: 'smooth' });
    place(); setTimeout(place, 350);
    window.addEventListener('resize', place); window.addEventListener('scroll', place, true);
    lockT = Date.now() + 400;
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
          // ยังอยู่หน้าเดิม (เช่น ฟอร์มยังกรอกไม่ครบ): ขั้นถัดไปอยู่หน้านี้ก็ไปต่อ ไม่ใช่ก็รอที่ขั้นเดิม
          go(onPage(tour.steps[i + 1] || {}) ? i + 1 : i, 1);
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
    var d = e.target.closest('[data-tr-detour]');
    if (d) { // ไปทำหน้าอื่นก่อน แล้วกลับมาขั้นเดิม
      state.ret = { url: location.pathname + location.search, i: state.i, back: (cur && cur.st.link && cur.st.link.back) || '' };
      save(state);
    }
  });
  document.addEventListener('keydown', function (e) { if (state && cur && e.key === 'Escape') stop(); });

  // ปุ่มลอย: ทำทัวร์ต่อ / กลับไปทำทัวร์ต่อ
  var fb = null;
  function floatBtn() {
    if (fb) { fb.remove(); fb = null; }
    var s = load();
    if (!s || !T[s.id]) return;
    build();
    var tour = T[s.id], n = tour.steps.length;
    fb = document.createElement('button'); fb.type = 'button';
    if (s.ret) {
      fb.className = 'tr-float back';
      fb.innerHTML = '← ' + esc(s.ret.back || 'กลับไปทำทัวร์ต่อ') + ' (ขั้น ' + (s.ret.i + 1) + '/' + n + ')';
      fb.onclick = function () { location.href = s.ret.url; };
    } else {
      var st = tour.steps[s.i] || {};
      fb.className = 'tr-float';
      fb.innerHTML = '🎓 ทำทัวร์ต่อ (ขั้น ' + (s.i + 1) + '/' + n + ')<span class="x" title="ปิดทัวร์">✕</span>';
      fb.onclick = function (e) {
        if (e.target.classList.contains('x')) { save(null); fb.remove(); return; }
        if (onPage(st)) { fb.remove(); fb = null; state = s; go(s.i, 1); }
        else if (st.go) location.href = st.go;
      };
    }
    document.body.appendChild(fb);
  }

  window.DdocTour = {
    start: function (id) {
      if (!T[id]) return;
      state = { id: id, i: 0 }; save(state);
      if (fb) { fb.remove(); fb = null; }
      var st = T[id].steps[0];
      if (!onPage(st) && st.go) { location.href = st.go; return; }
      go(0, 1);
    },
    stop: stop
  };

  function boot() {
    var q = new URLSearchParams(location.search).get('tour');
    if (q && T[q]) return window.DdocTour.start(q);
    var s = load();
    if (!s || !T[s.id]) return;
    if (s.ret) {
      // กลับมาถึงหน้าเดิมแล้ว: เล่นต่อขั้นที่ค้างไว้
      if ((location.pathname + location.search) === s.ret.url) {
        s.i = s.ret.i; delete s.ret; save(s);
        // กลับจากไปเพิ่มข้อมูลหน้าอื่น: กู้ข้อมูลที่กรอกค้างไว้ให้เอง (ร่างจาก form-draft.js)
        var tryR = 0;
        (function rs() { var b = document.querySelector('button[data-a="r"]'); if (b) b.click(); else if (tryR++ < 10) setTimeout(rs, 150); })();
      }
      else return floatBtn();
    }
    var st = T[s.id].steps[s.i];
    if (st && onPage(st)) { state = s; setTimeout(function () { go(s.i, 1); }, 500); }
    else floatBtn();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot); else boot();
})();
