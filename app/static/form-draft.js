/* ร่างฟอร์มอัตโนมัติ: เก็บสิ่งที่กรอกไว้ในเบราว์เซอร์เครื่องนี้ (ไม่ส่งขึ้นเซิร์ฟเวอร์)
   ใช้กับฟอร์ม POST ที่มีช่องกรอกตั้งแต่ 2 ช่อง ไม่เก็บรหัสผ่านและไฟล์แนบ
   ปิดรายฟอร์มด้วย data-nodraft  เก็บ 7 วัน แยกบัญชีและโรงเรียน */
(function () {
  var me = document.currentScript, who = (me && me.getAttribute('data-who')) || '';
  if (!who) return;
  var KEEP = 7 * 864e5, PFX = 'ddraft:' + who + ':';
  function ls() { try { return window.localStorage; } catch (e) { return null; } }
  var st = ls();
  if (!st) return;
  // ล้างร่างเก่าเกิน 7 วัน
  try {
    for (var i = st.length - 1; i >= 0; i--) {
      var k = st.key(i);
      if (k && k.indexOf('ddraft:') === 0) {
        var o = JSON.parse(st.getItem(k) || '{}');
        if (!o.at || Date.now() - o.at > KEEP) st.removeItem(k);
      }
    }
  } catch (e) { /* ไม่ต้องทำอะไร */ }

  function fields(f) {
    return Array.prototype.filter.call(f.elements, function (el) {
      if (!el.name || el.disabled) return false;
      if (el.tagName === 'BUTTON') return false;
      var t = (el.type || '').toLowerCase();
      return ['hidden', 'password', 'file', 'submit', 'button', 'reset', 'image'].indexOf(t) < 0;
    });
  }
  function ok(f) {
    return f && !f.hasAttribute('data-nodraft') &&
      (f.getAttribute('method') || '').toLowerCase() === 'post' && fields(f).length >= 2;
  }
  function key(f, idx) {
    var a = '';
    try { a = new URL(f.getAttribute('action') || location.pathname, location.href).pathname; } catch (e) { a = ''; }
    return PFX + location.pathname + '|' + a + '|' + idx;
  }
  function snap(f) {
    var d = {}, n = 0;
    fields(f).forEach(function (el) {
      var t = (el.type || '').toLowerCase(), v;
      if (t === 'checkbox' || t === 'radio') v = el.checked ? 1 : 0;
      else if (el.tagName === 'SELECT' && el.multiple) v = Array.prototype.filter.call(el.options, function (o) { return o.selected; }).map(function (o) { return o.value; });
      else v = el.value;
      (d[el.name] = d[el.name] || []).push(v);
      if ((t === 'checkbox' || t === 'radio') ? v !== (el.defaultChecked ? 1 : 0) : (typeof v === 'string' && v !== el.defaultValue && v.trim() !== '')) n++;
    });
    return { d: d, n: n };
  }
  function count(f, n) { return fields(f).filter(function (el) { return el.name === n; }).length; }
  function short(f, d) {
    return Object.keys(d).filter(function (n) { return d[n].length > count(f, n); });
  }
  // แถวที่ผู้ใช้กดเพิ่มเอง: หาปุ่ม "เพิ่ม..." ในฟอร์มแล้วกดจนจำนวนช่องเท่ากับในร่าง
  function grow(f, d) {
    var miss = short(f, d);
    if (!miss.length) return;
    var btns = Array.prototype.filter.call(f.querySelectorAll('button[type=button],a[onclick],input[type=button]'), function (b) {
      var t = (b.textContent || b.value || '').replace(/\s+/g, ' ').trim();
      return /^\+?\s*เพิ่ม/.test(t) || /(^|\W)add\w*\(/i.test(b.getAttribute('onclick') || '');
    });
    btns.forEach(function (b) {
      for (var guard = 0; guard < 300; guard++) {
        miss = short(f, d);
        if (!miss.length) return;
        var before = miss.map(function (n) { return count(f, n); });
        try { b.click(); } catch (e) { return; }
        var grew = miss.filter(function (n, i) { return count(f, n) > before[i]; });
        if (!grew.length) return;       // ปุ่มนี้ไม่ได้เพิ่มแถวของช่องที่ขาด ไปปุ่มถัดไป
        // กดต่อเมื่อ: แถวใหม่ตั้งชื่อช่องตามลำดับ (m3_name, m4_name) และยังมีชื่อที่ไม่มีเลย
        // หรือช่องส่วนใหญ่ของแถวนี้ยังไม่ครบตามร่าง (กันเพิ่มเกิน)
        var fresh = grew.some(function (n, i) { return before[miss.indexOf(n)] === 0; });
        var left = short(f, d);
        if (fresh && left.some(function (n) { return count(f, n) === 0; })) continue;
        var still = grew.filter(function (n) { return left.indexOf(n) >= 0; }).length;
        if (still * 2 <= grew.length) return;
      }
    });
    // ยังขาด: คัดลอกแถวสุดท้ายของช่องนั้น
    short(f, d).forEach(function (n) {
      for (var guard = 0; guard < 300 && d[n].length > count(f, n); guard++) {
        var last = fields(f).filter(function (el) { return el.name === n; }).pop();
        var row = last && last.closest('tr,li,.row,.item-row');
        if (!row || !row.parentNode) return;
        var c = row.cloneNode(true);
        Array.prototype.forEach.call(c.querySelectorAll('input,select,textarea'), function (el) {
          if (el.type === 'checkbox' || el.type === 'radio') el.checked = false; else if (el.type !== 'hidden') el.value = '';
          if (el.id) el.removeAttribute('id');
        });
        row.parentNode.insertBefore(c, row.nextSibling);
      }
    });
  }
  function apply(f, d) {
    grow(f, d);
    var seen = {};
    fields(f).forEach(function (el) {
      var arr = d[el.name];
      if (!arr) return;
      var i = seen[el.name] = (seen[el.name] || 0), v = arr[i];
      seen[el.name]++;
      if (v === undefined) return;
      var t = (el.type || '').toLowerCase();
      if (t === 'checkbox' || t === 'radio') el.checked = !!v;
      else if (Array.isArray(v)) Array.prototype.forEach.call(el.options, function (o) { o.selected = v.indexOf(o.value) >= 0; });
      else el.value = v;
      el.dispatchEvent(new Event('input', { bubbles: true }));
      el.dispatchEvent(new Event('change', { bubbles: true }));
    });
  }
  function when(at) {
    var d = new Date(at), p = function (x) { return (x < 10 ? '0' : '') + x; };
    var today = new Date().toDateString() === d.toDateString();
    return (today ? 'วันนี้ ' : d.getDate() + '/' + (d.getMonth() + 1) + ' ') + p(d.getHours()) + ':' + p(d.getMinutes()) + ' น.';
  }
  function bar(f, k, o) {
    var b = document.createElement('div');
    b.className = 'ddraft-bar';
    b.setAttribute('style', 'display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:0 0 12px;padding:10px 14px;border-radius:12px;' +
      'background:linear-gradient(135deg,#fff7e0,#ffeec2);color:#5a4300;font-size:15px');
    b.innerHTML = '<span style="flex:1 1 220px">มีร่างที่ยังไม่บันทึก (' + when(o.at) + ')</span>' +
      '<button type="button" data-a="r" style="border:0;border-radius:10px;padding:6px 14px;cursor:pointer;background:linear-gradient(135deg,#2e7d32,#43a047);color:#fff">กู้คืน</button>' +
      '<button type="button" data-a="x" style="border:0;border-radius:10px;padding:6px 14px;cursor:pointer;background:#eee;color:#444">ทิ้งร่าง</button>';
    b.addEventListener('click', function (e) {
      var a = e.target.getAttribute && e.target.getAttribute('data-a');
      if (a === 'r') { apply(f, o.d); b.remove(); }
      else if (a === 'x') { try { st.removeItem(k); } catch (er) { /* */ } b.remove(); }
    });
    f.parentNode.insertBefore(b, f);
  }

  function init() {
    var forms = Array.prototype.filter.call(document.forms, ok);
    forms.forEach(function (f, idx) {
      var k = key(f, idx), timer = null, sent = false;
      try {
        var o = JSON.parse(st.getItem(k) || 'null');
        if (o && o.d && o.n) bar(f, k, o);
      } catch (e) { /* */ }
      function save() {
        if (sent) return;
        var s = snap(f);
        try {
          if (s.n) st.setItem(k, JSON.stringify({ at: Date.now(), d: s.d, n: s.n }));
        } catch (e) { /* เต็มหรือถูกปิด */ }
      }
      function later() { clearTimeout(timer); timer = setTimeout(save, 1200); }
      f.addEventListener('input', later);
      f.addEventListener('change', later);
      f.addEventListener('submit', function () {
        sent = true; clearTimeout(timer);
        try { st.removeItem(k); } catch (e) { /* */ }
      });
      window.addEventListener('pagehide', function () { clearTimeout(timer); save(); });
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
