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
      return (t === 'hidden' && el.hasAttribute('data-draft-include')) || ['hidden', 'password', 'file', 'submit', 'button', 'reset', 'image'].indexOf(t) < 0;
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
  function defVal(el) {
    // select ไม่มี defaultValue: ค่าตั้งต้น = option ที่ selected ใน HTML หรือ option แรก
    if (el.tagName !== 'SELECT') return el.defaultValue;
    var o = Array.prototype.filter.call(el.options, function (x) { return x.defaultSelected; })[0] || el.options[0];
    return o ? o.value : '';
  }
  function real(f, d) {
    // ร่างนี้มีค่าที่ผู้ใช้กรอกจริงไหม (ต่างจากค่าตั้งต้นของฟอร์มตอนนี้)
    var byName = {};
    fields(f).forEach(function (el) { (byName[el.name] = byName[el.name] || []).push(el); });
    return Object.keys(d).some(function (n) {
      return (d[n] || []).some(function (v, i) {
        var el = (byName[n] || [])[i];
        if (v === null || v === undefined) return false;
        if (!el) return typeof v === 'string' ? v.trim() !== '' : !!v;
        var t = (el.type || '').toLowerCase();
        if (t === 'checkbox' || t === 'radio') return v !== (el.defaultChecked ? 1 : 0);
        if (Array.isArray(v)) return v.length > 0;
        return String(v).trim() !== '' && v !== (defVal(el) || '');
      });
    });
  }
  function snap(f) {
    var d = {}, n = 0;
    fields(f).forEach(function (el) {
      var t = (el.type || '').toLowerCase(), v, dv = defVal(el);
      if (t === 'checkbox' || t === 'radio') v = el.checked ? 1 : 0;
      else if (el.tagName === 'SELECT' && el.multiple) v = Array.prototype.filter.call(el.options, function (o) { return o.selected; }).map(function (o) { return o.value; });
      else v = el.value;
      // ค่าที่ระบบเติมให้และผู้ใช้ไม่ได้แก้ (เช่น เลขที่บันทึก วันที่) ไม่เก็บ ตอนกู้คืนจะได้ค่าล่าสุดจากระบบ
      if (typeof v === 'string' && !el.hasAttribute('data-draft-include') && dv && v === dv) v = null;
      (d[el.name] = d[el.name] || []).push(v);
      if ((t === 'checkbox' || t === 'radio') ? v !== (el.defaultChecked ? 1 : 0) : (typeof v === 'string' && v !== (dv || '') && v.trim() !== '')) n++;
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
      if (v === undefined || v === null) return;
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
    b.setAttribute('style', 'display:flex;flex-wrap:wrap;gap:10px 14px;align-items:center;margin:0 0 14px;padding:12px 14px;border-radius:16px;' +
      'background:linear-gradient(135deg,#fffbeb,#fef3c7);color:#78350f;box-shadow:0 2px 10px rgba(180,83,9,.10)');
    var bs = 'border:0;border-radius:999px;padding:9px 18px;cursor:pointer;font:inherit;font-size:14px;font-weight:700;white-space:nowrap;';
    b.innerHTML = '<span style="flex:0 0 auto;display:grid;place-items:center;width:38px;height:38px;border-radius:50%;' +
      'background:linear-gradient(135deg,#f59e0b,#d97706);color:#fff;font-size:18px">&#9998;</span>' +
      '<span style="flex:1 1 200px;line-height:1.35"><b style="display:block;font-size:15px">มีร่างที่ยังไม่บันทึก</b>' +
      '<span style="font-size:13px;color:#92400e">พิมพ์ค้างไว้เมื่อ ' + when(o.at) + ' กดกู้คืนเพื่อทำต่อ</span></span>' +
      '<span style="display:flex;gap:8px;flex-wrap:wrap">' +
      '<button type="button" data-a="r" style="' + bs + 'color:#fff;background:linear-gradient(135deg,#16a34a,#15803d);box-shadow:0 3px 10px rgba(22,163,74,.25)">กู้คืนร่าง</button>' +
      '<button type="button" data-a="x" style="' + bs + 'color:#92400e;background:rgba(255,255,255,.75)">ทิ้งร่าง</button></span>';
    b.addEventListener('click', function (e) {
      var a = e.target.getAttribute && e.target.getAttribute('data-a');
      if (a === 'r') { apply(f, o.d); b.remove(); }
      else if (a === 'x') { try { st.removeItem(k); } catch (er) { /* */ } b.remove(); }
    });
    f.parentNode.insertBefore(b, f);
  }

  // ---------- ร่างบนเซิร์ฟเวอร์ (ปุ่ม "บันทึกร่าง" เปิดทำต่อได้จากทุกเครื่อง)
  var SRV = me.getAttribute('data-srv') === '1';
  var DID = parseInt(new URLSearchParams(location.search).get('draft') || '0', 10) || 0;
  function pageUrl() {
    var q = new URLSearchParams(location.search); q.delete('draft');
    var t = q.toString(); return location.pathname + (t ? '?' + t : '');
  }
  function api(url, body) {
    return fetch(url, { method: body === undefined ? 'GET' : 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'Accept': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body) }).then(function (r) { return r.json(); });
  }
  function titleOf(f) {
    var pick = ['subject', 'title', 'name', 'topic', 'project_name', 'purpose', 'description', 'reason'];
    for (var i = 0; i < pick.length; i++) {
      var el = f.elements[pick[i]];
      if (el && typeof el.value === 'string' && el.value.trim()) return el.value.trim().slice(0, 100);
    }
    var h = document.querySelector('.hero-title,h1,h2');
    return ((h && h.textContent) || document.title || '').replace(/\s+/g, ' ').trim().slice(0, 100);
  }
  function actPath(f) {
    try { return new URL(f.getAttribute('action') || location.href, location.href).pathname; } catch (e) { return ''; }
  }
  function tagAction(f, id) {   // ให้เซิร์ฟเวอร์ลบร่างเองเมื่อบันทึกจริงสำเร็จ
    try {
      var u = new URL(f.getAttribute('action') || (location.pathname + location.search), location.href);
      u.searchParams.set('_draft', String(id));
      f.setAttribute('action', u.pathname + u.search);
    } catch (e) { /* */ }
  }
  var pill = null, active = null, placing = 0;
  // ปุ่มบันทึกร่างต้องไม่บังปุ่มอื่นที่ลอยอยู่ (แถบบันทึก ปุ่มปฏิทิน แถบท้ายฟอร์มของแต่ละหน้า)
  function pinned(el) {
    if (getComputedStyle(el).visibility === 'hidden') return false;
    var pin = false;
    for (var n = el; n && n !== document.body; n = n.parentElement) {
      var cs = getComputedStyle(n);
      if (cs.opacity === '0' || cs.display === 'none') return false;   // แผงที่ซ่อนอยู่ ไม่นับ
      if (cs.position === 'fixed' || cs.position === 'sticky') pin = true;
    }
    return pin;
  }
  function hitAt(r) {
    var els = document.querySelectorAll('button,a,input[type=submit],input[type=button],select,[role=button],.fab-cal,#floating-save-dock');
    for (var i = 0; i < els.length; i++) {
      var el = els[i];
      if (pill.contains(el)) continue;
      var b = el.getBoundingClientRect();
      if (!b.width || !b.height) continue;
      if (b.right <= r.left || b.left >= r.right || b.bottom <= r.top || b.top >= r.bottom) continue;
      if (!pinned(el)) continue;
      return b;
    }
    return null;
  }
  function placePill() {
    if (!pill || pill.style.display === 'none') return;
    var bottom = 26;
    for (var k = 0; k < 8; k++) {
      pill.style.bottom = bottom + 'px';
      var hit = hitAt(pill.getBoundingClientRect());
      if (!hit) break;
      bottom = Math.max(bottom + 10, window.innerHeight - hit.top + 10);
    }
  }
  function queuePlace() {
    if (placing) return;
    placing = requestAnimationFrame(function () { placing = 0; placePill(); });
  }
  function showPill(f, idx) {
    if (!SRV) return;
    active = { f: f, idx: idx };
    if (pill) { pill.style.display = 'flex'; placePill(); return; }
    pill = document.createElement('div');
    pill.className = 'ddraft-pill';
    pill.setAttribute('style', 'position:fixed;z-index:900;right:96px;bottom:26px;display:flex;align-items:center;gap:8px;' +
      'background:#fff;border-radius:999px;padding:6px 6px 6px 14px;box-shadow:0 6px 20px rgba(30,27,75,.18);font-size:14px;color:#475569;max-width:calc(100vw - 120px)');
    pill.innerHTML = '<span class="ddraft-st" style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis">ยังไม่ได้บันทึกร่าง</span>' +
      '<button type="button" style="border:0;border-radius:999px;padding:8px 16px;cursor:pointer;font:inherit;font-weight:700;color:#fff;' +
      'background:linear-gradient(135deg,#4f46e5,#7c3aed);white-space:nowrap">บันทึกร่าง</button>';
    document.body.appendChild(pill);
    placePill();
    window.addEventListener('resize', queuePlace);
    window.addEventListener('scroll', queuePlace, true);
    try { new MutationObserver(function (ms) { for (var i = 0; i < ms.length; i++) { if (!pill.contains(ms[i].target)) { queuePlace(); return; } } }).observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ['class', 'style', 'hidden'] }); } catch (e) { /* */ }
    pill.querySelector('button').addEventListener('click', function () {
      var f = active.f, s = snap(f), btn = this, stx = pill.querySelector('.ddraft-st');
      s.d.__fi = [active.idx];
      btn.disabled = true; stx.textContent = 'กำลังบันทึก...';
      api('/me/drafts/save', { id: f._did || 0, page: pageUrl(), title: titleOf(f), d: s.d, action: actPath(f) })
        .then(function (r) {
          btn.disabled = false;
          if (!r.ok) { stx.textContent = r.err || 'บันทึกร่างไม่สำเร็จ'; return; }
          f._did = r.id; tagAction(f, r.id);
          try { st.removeItem(key(f, active.idx)); } catch (e) { /* */ }
          var q = new URLSearchParams(location.search); q.set('draft', String(r.id));
          try { history.replaceState(null, '', location.pathname + '?' + q.toString()); } catch (e) { /* */ }
          stx.innerHTML = 'บันทึกร่างแล้ว ' + r.at + ' น. <a href="/me/drafts" style="color:#6d28d9">ร่างของฉัน</a>';
        }).catch(function () { btn.disabled = false; stx.textContent = 'บันทึกร่างไม่สำเร็จ ลองอีกครั้ง'; });
    });
  }
  function srvBar(f, items) {
    var b = document.createElement('div');
    b.className = 'ddraft-bar ddraft-srv';
    b.setAttribute('style', 'margin:0 0 12px;padding:10px 14px;border-radius:12px;background:linear-gradient(135deg,#eef2ff,#f5f3ff);color:#3730a3;font-size:15px');
    var head = document.createElement('div');
    head.textContent = 'มีร่างที่บันทึกไว้ในหน้านี้ เลือกเพื่อทำต่อ';
    b.appendChild(head);
    items.forEach(function (x) {
      var q = new URLSearchParams(location.search); q.set('draft', String(x.id));
      var a = document.createElement('a');
      a.href = location.pathname + '?' + q.toString();
      a.setAttribute('style', 'display:inline-block;margin:6px 8px 0 0;padding:5px 12px;border-radius:10px;background:#fff;color:#4338ca;text-decoration:none');
      a.textContent = x.title + ' (' + x.at + ')';
      b.appendChild(a);
    });
    f.parentNode.insertBefore(b, f);
  }

  function init() {
    var forms = Array.prototype.filter.call(document.forms, ok);
    forms.forEach(function (f, idx) {
      var k = key(f, idx), timer = null, sent = false, touched = false;
      if (!DID) try {
        var o = JSON.parse(st.getItem(k) || 'null');
        if (o && o.d && o.n && !real(f, o.d)) { st.removeItem(k); o = null; }   // ร่างเก่าที่มีแต่ค่าตั้งต้น (บั๊กเดิม) ทิ้งเงียบ ๆ
        if (o && o.d && o.n) bar(f, k, o);
      } catch (e) { /* */ }
      function save() {
        if (sent || !touched) return;   // ยังไม่ได้พิมพ์/เลือกเอง (ค่าที่ระบบเติมให้) ไม่ถือเป็นร่าง
        var s = snap(f);
        try {
          if (s.n) st.setItem(k, JSON.stringify({ at: Date.now(), d: s.d, n: s.n }));
        } catch (e) { /* เต็มหรือถูกปิด */ }
      }
      function later() { clearTimeout(timer); timer = setTimeout(save, 1200); }
      f.addEventListener('input', function (e) { if (!e.isTrusted && !e.cpPicked) return; touched = true; later(); if (fields(f).length >= 5) showPill(f, idx); });
      f.addEventListener('change', function (e) { if (!e.isTrusted && !e.cpPicked) return; touched = true; later(); });
      f.addEventListener('submit', function () {
        sent = true; clearTimeout(timer);
        try { st.removeItem(k); } catch (e) { /* */ }
      });
      window.addEventListener('pagehide', function () { clearTimeout(timer); save(); });
    });
    if (!SRV || !forms.length) return;
    if (DID) {
      api('/me/drafts/' + DID + '.json').then(function (r) {
        if (!r.ok) return;
        var fi = (r.d.__fi && r.d.__fi[0]) || 0, f = forms[fi] || forms[0];
        delete r.d.__fi;
        apply(f, r.d);
        f._did = r.id; tagAction(f, r.id);
        showPill(f, forms.indexOf(f));
        pill.querySelector('.ddraft-st').textContent = 'ทำต่อจากร่าง: ' + r.title;
      }).catch(function () { /* */ });
    } else if (forms.some(function (f) { return fields(f).length >= 5; })) {
      api('/me/drafts/list?page=' + encodeURIComponent(pageUrl())).then(function (r) {
        if (r.items && r.items.length) srvBar(forms[0], r.items);
      }).catch(function () { /* */ });
    }
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
