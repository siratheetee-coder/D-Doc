// ตั้งค่าคาบสอน 3 ขั้น: เลือกที่มา (ตารางเรียน/กำหนดเอง) -> ตรวจวันและคาบในปฏิทิน -> ยืนยันแล้วบันทึกเป็นคู่ วันที่+คาบ
(() => {
  const form = document.getElementById('batchLessons');
  const cfgEl = document.getElementById('lessonConfig'), scEl = document.getElementById('setupConfig');
  if (!form || !cfgEl || !scEl || !document.getElementById('stDays')) return;
  const cfg = JSON.parse(cfgEl.textContent), sc = JSON.parse(scEl.textContent);
  const days = cfg.days || {}, term = Number(cfg.term) || 1, events = cfg.events || [];
  const MS = ['มกราคม','กุมภาพันธ์','มีนาคม','เมษายน','พฤษภาคม','มิถุนายน','กรกฎาคม','สิงหาคม','กันยายน','ตุลาคม','พฤศจิกายน','ธันวาคม'];
  const MSS = ['ม.ค.','ก.พ.','มี.ค.','เม.ย.','พ.ค.','มิ.ย.','ก.ค.','ส.ค.','ก.ย.','ต.ค.','พ.ย.','ธ.ค.'];
  const WDF = ['อาทิตย์','จันทร์','อังคาร','พุธ','พฤหัสบดี','ศุกร์','เสาร์'];
  const pk = k => { const [y, m, d] = k.split('-').map(Number); return new Date(y, m - 1, d); };
  const kf = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  const info = k => days[k] || { s: 'off', t: 0 };
  const hasTerms = Object.values(days).some(d => d.t);
  const inTerm = k => { const d = info(k); return d.s !== 'off' && (!hasTerms || !d.t || d.t === term); };
  const iso = k => pk(k).getDay() || 7;
  const thd = k => { const d = pk(k); return `${d.getDate()} ${MSS[d.getMonth()]} ${d.getFullYear() + 543}`; };
  const hm = m => { const h = Math.floor(m / 60), r = m % 60; return ((h ? h + ' ชั่วโมง ' : '') + (r ? r + ' นาที' : '')).trim() || '0 นาที'; };

  // คาบทั้งหมดที่เลือกได้ (คาบของโรงเรียน + ชื่อคาบเดิมที่บันทึกไว้)
  const P = (sc.periods || []).map(p => ({ ...p }));
  events.forEach(e => { if (!P.some(p => p.name === e.slot)) P.push({ name: e.slot, minutes: e.minutes, time: '' }); });
  const pOf = n => P.find(p => p.name === n) || { name: n, minutes: 50, time: '' };
  const label = n => /^\d+$/.test(n) ? 'คาบที่ ' + n : n;
  const byDate = {}; events.forEach(e => (byDate[e.date] = byDate[e.date] || []).push(e));
  const existing = new Set(events.map(e => e.date + '|' + e.slot));

  // แบบรายสัปดาห์ {1..7: Set(ชื่อคาบ)}
  const tt = {}; Object.entries(sc.tt || {}).forEach(([d, v]) => tt[d] = new Set(v));
  const hasTt = Object.keys(tt).length > 0;
  const custom = {};
  events.forEach(e => (custom[iso(e.date)] = custom[iso(e.date)] || new Set()).add(e.slot));
  if (!Object.keys(custom).length) Object.entries(tt).forEach(([d, v]) => custom[d] = new Set(v));
  let src = hasTt && !events.some(e => !(tt[iso(e.date)] || new Set()).has(e.slot)) ? 'tt' : 'custom';
  const week = () => src === 'tt' ? tt : custom;
  const over = {};   // วันพิเศษ {date: Set}

  const rngR = form.querySelectorAll('input[name=_rng]'), mSel = document.getElementById('stMonth'), cSel = document.getElementById('stCalMonth');
  [mSel, cSel].forEach(s => [...s.options].forEach(o => { const [y, m] = o.value.split('-').map(Number); o.textContent = `${MS[m - 1]} ${y + 543}`; }));
  mSel.value = cfg.month; cSel.value = cfg.month;
  form.querySelector(`input[name=_rng][value=${sc.span ? 'term' : 'month'}]`).checked = true;
  const rng = () => form.querySelector('input[name=_rng]:checked').value;
  const inRange = k => rng() === 'term' ? (info(k).t === term || (!hasTerms && inTerm(k))) : k.startsWith(mSel.value);
  const plan = k => {
    if (over[k]) return over[k];
    if (!inRange(k) || !inTerm(k) || info(k).s !== 'open') return new Set();
    return week()[iso(k)] || new Set();
  };
  let mi = Math.max(0, cfg.months.indexOf(cfg.month)), sel = null;

  function srcUI() {
    form.querySelector(`input[name=_src][value=${src}]`).checked = true;
    form.querySelector('input[name=_src][value=tt]').disabled = !hasTt;
    if (!hasTt) document.getElementById('stTtNote').textContent = 'ยังไม่มีคาบของวิชานี้ในตารางเรียน';
    const w = document.getElementById('stWeek'); w.hidden = src !== 'custom'; w.replaceChildren();
    if (src === 'custom') [1, 2, 3, 4, 5].forEach(d => {
      const row = document.createElement('div'); row.className = 'st-wrow';
      const b = document.createElement('b'); b.textContent = WDF[d % 7]; row.append(b);
      P.forEach(p => { const x = document.createElement('button'); x.type = 'button'; x.textContent = label(p.name);
        x.className = (custom[d] && custom[d].has(p.name)) ? 'on' : '';
        x.onclick = () => { const s = custom[d] = custom[d] || new Set(); s.has(p.name) ? s.delete(p.name) : s.add(p.name); srcUI(); draw(); };
        row.append(x); });
      w.append(row);
    });
  }
  function draw() {
    const m = cfg.months[mi], [y, mm] = m.split('-').map(Number);
    document.getElementById('stCalTitle').textContent = `${MS[mm - 1]} ${y + 543}`; cSel.value = m;
    document.getElementById('stPrev').disabled = mi === 0; document.getElementById('stNext').disabled = mi === cfg.months.length - 1;
    const box = document.getElementById('stDays'); box.replaceChildren();
    ['อา','จ','อ','พ','พฤ','ศ','ส'].forEach((w, i) => { const e = document.createElement('div'); e.className = 'wd' + (i ? '' : ' sun'); e.textContent = w; box.append(e); });
    const first = new Date(y, mm - 1, 1), n = new Date(y, mm, 0).getDate();
    for (let i = 0; i < first.getDay(); i++) { const e = document.createElement('div'); e.className = 'pad'; box.append(e); }
    let tn = 0;
    for (let d = 1; d <= n; d++) {
      const k = kf(new Date(y, mm - 1, d)), di = info(k), b = document.createElement('button'), wd = new Date(y, mm - 1, d).getDay();
      b.type = 'button'; b.textContent = d;
      const has = plan(k).size > 0; if (has) tn++;
      b.className = !inTerm(k) ? 'o' : has ? 't' : di.s === 'hol' ? 'h' : (wd === 0 || wd === 6 || di.s === 'closed') ? 'x' : '';
      if (over[k]) b.classList.add('ov'); if (k === sel) b.classList.add('sel');
      b.title = di.n || ''; b.disabled = !inTerm(k);
      b.onclick = () => { sel = k; draw(); };
      box.append(b);
    }
    document.getElementById('stLegN').textContent = tn;
    dayPanel(); summary(); saved();
  }
  function dayPanel() {
    const tb = document.getElementById('stPeriods'), note = document.getElementById('stDayNote'); tb.replaceChildren();
    if (!sel) { document.getElementById('stDayTitle').textContent = 'เลือกวันในปฏิทิน'; note.hidden = true;
      tb.innerHTML = '<tr><td colspan="4" class="empty">กดวันที่ในปฏิทินเพื่อดูหรือปรับคาบของวันนั้น</td></tr>'; return; }
    const d = pk(sel), di = info(sel);
    document.getElementById('stDayTitle').textContent = `คาบของวัน${WDF[d.getDay()]}ที่ ${thd(sel)}`;
    note.hidden = !(di.s !== 'open' || !inRange(sel));
    note.textContent = di.s === 'hol' ? `วันหยุด${di.n ? ' (' + di.n + ')' : ''} ติ๊กคาบถ้าต้องการสอนชดเชย` : di.s !== 'open' ? 'ไม่ใช่วันเปิดเรียน ติ๊กคาบถ้าต้องการสอนชดเชย' : 'อยู่นอกช่วงวันที่ที่เลือก ติ๊กคาบเพื่อเพิ่มเฉพาะวันนี้';
    const cur = plan(sel), names = [...new Set([...P.map(p => p.name), ...cur])];
    names.forEach(nm => { const p = pOf(nm), tr = document.createElement('tr');
      tr.innerHTML = `<td><input type="checkbox" ${cur.has(nm) ? 'checked' : ''} aria-label="${label(nm)}"></td><td>${label(nm)}</td><td>${p.time || '-'}</td><td>${p.minutes} นาที</td>`;
      tr.querySelector('input').onchange = ev => { const s = new Set(plan(sel)); ev.target.checked ? s.add(nm) : s.delete(nm); over[sel] = s; draw(); };
      tb.append(tr); });
  }
  function compute() {
    const keys = Object.keys(days).filter(k => inTerm(k)), want = [];
    keys.forEach(k => plan(k).forEach(n => want.push({ date: k, name: n, minutes: pOf(n).minutes })));
    const wantSet = new Set(want.map(w => w.date + '|' + w.name));
    const touched = k => inRange(k) || over[k];
    const drop = events.filter(e => touched(e.date) && !wantSet.has(e.date + '|' + e.slot));
    const add = want.filter(w => !existing.has(w.date + '|' + w.name)), dup = want.length - add.length;
    return { want, add, dup, drop };
  }
  function summary() {
    const c = compute(), ds = [...new Set(c.want.map(w => w.date))].sort();
    document.getElementById('stSumA').textContent = `${ds.length} วัน ${c.want.length} คาบ`;
    document.getElementById('stSumH').textContent = 'รวม ' + hm(c.want.reduce((a, w) => a + w.minutes, 0));
    document.getElementById('stRange').textContent = ds.length ? (ds.length > 1 ? `${thd(ds[0])} - ${thd(ds[ds.length - 1])}` : thd(ds[0])) : '-';
    document.getElementById('stAdd').textContent = c.add.length; document.getElementById('stDup').textContent = c.dup;
    const db = document.getElementById('stDropBox');
    document.getElementById('stDrop').textContent = c.drop.length ? `ลบคาบเดิม ${c.drop.length} คาบ` : 'ไม่ลบคาบเดิม';
    db.classList.toggle('warn', c.drop.length > 0);
  }
  function saved() {
    const list = document.getElementById('savedList'), m = cfg.months[mi], [y, mm] = m.split('-').map(Number);
    document.getElementById('savedTitle').textContent = `${MS[mm - 1]} ${y + 543}`; list.replaceChildren();
    const ks = Object.keys(byDate).filter(k => k.startsWith(m)).sort();
    if (!ks.length) { list.innerHTML = '<p class="ls-empty">เดือนนี้ยังไม่มีคาบที่บันทึก</p>'; return; }
    ks.forEach(k => { const row = document.createElement('div'); row.className = 'ls-day';
      const lab = document.createElement('span'); lab.className = 'ls-day-label'; lab.textContent = `${WDF[pk(k).getDay()]} ${thd(k)}`; row.append(lab);
      byDate[k].forEach(e => { const p = document.createElement('span'); p.className = 'ls-period'; p.append(label(e.slot) + ' ');
        const em = document.createElement('em'); em.textContent = `${e.minutes} นาที เช็กแล้ว ${e.checked}/${cfg.students}`; p.append(em);
        const del = document.createElement('button'); del.type = 'button'; del.className = 'ls-del'; del.textContent = '×'; del.title = 'ลบคาบนี้';
        del.onclick = () => { if (!confirm(e.checked ? `${thd(k)} ${label(e.slot)} เช็กชื่อแล้ว ${e.checked} คน ถ้าลบ ผลเช็กชื่อของคาบนี้จะหายไปด้วย ยืนยันลบไหม?` : `ลบ ${thd(k)} ${label(e.slot)} ออกจากวันสอน?`)) return;
          const f = document.getElementById('removeLesson'); f.elements.lesson_id.value = e.id; f.elements.force.value = e.checked ? '1' : ''; f.elements.month.value = k.slice(0, 7); f.submit(); };
        p.append(del); row.append(p); });
      list.append(row); });
  }
  form.querySelectorAll('input[name=_src]').forEach(r => r.onchange = () => { src = r.value; srcUI(); draw(); });
  rngR.forEach(r => r.onchange = draw);
  mSel.onchange = () => { form.querySelector('input[name=_rng][value=month]').checked = true; mi = Math.max(0, cfg.months.indexOf(mSel.value)); draw(); };
  cSel.onchange = () => { mi = Math.max(0, cfg.months.indexOf(cSel.value)); draw(); };
  document.getElementById('stPrev').onclick = () => { if (mi > 0) { mi--; draw(); } };
  document.getElementById('stNext').onclick = () => { if (mi < cfg.months.length - 1) { mi++; draw(); } };
  document.getElementById('stSpecial').onclick = () => { const t = document.getElementById('stTip'); t.hidden = !t.hidden; document.querySelector('.st-cal').scrollIntoView({ behavior: 'smooth', block: 'center' }); };
  form.addEventListener('submit', ev => {
    const c = compute();
    if (!c.add.length && !c.drop.length) { ev.preventDefault(); alert('ไม่มีคาบที่ต้องเพิ่มหรือลบ การตั้งค่าตรงกับที่บันทึกไว้แล้ว'); return; }
    document.getElementById('stp2').className = 'st-step done'; document.getElementById('stp3').className = 'st-step on';
    const marked = c.drop.filter(e => e.checked).length;
    let msg = `ยืนยันบันทึกคาบสอน\n\nเพิ่ม ${c.add.length} คาบ\nคาบซ้ำ (มีอยู่แล้ว) ${c.dup} คาบ\n` + (c.drop.length ? `ลบคาบเดิม ${c.drop.length} คาบ` : 'ไม่ลบคาบเดิม');
    if (marked) msg += `\n\nในคาบที่จะลบ มี ${marked} คาบที่เช็กชื่อแล้ว ผลเช็กชื่อของคาบเหล่านั้นจะหายไปด้วย`;
    if (!confirm(msg)) { ev.preventDefault(); document.getElementById('stp2').className = 'st-step on'; document.getElementById('stp3').className = 'st-step'; return; }
    document.getElementById('stPairs').value = JSON.stringify(c.add);
    document.getElementById('stRemove').value = JSON.stringify(c.drop.map(e => e.id));
    document.getElementById('stForce').value = marked ? '1' : '';
    document.getElementById('stSource').value = src;
  });
  const first = Object.keys(days).filter(k => k.startsWith(cfg.months[mi]) && plan(k).size).sort()[0];
  sel = first || null;
  srcUI(); draw();
})();
