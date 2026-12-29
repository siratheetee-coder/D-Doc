/* ทัวร์งานบริหารทั่วไป แยกตามเรื่องที่จะทำ ตัวเล่นอยู่ที่ static/tour.js */
(function () {
  var T = window.DDOC_TOURS = window.DDOC_TOURS || {};
  function on(page, go, steps) {
    return steps.map(function (s) { return Object.assign({ page: page, go: go }, s); });
  }
  function add(id, o) { T[id] = Object.assign({ mod: 'general' }, o); }
  var NOROOM = 'ห้องนี้ยังไม่มีรายชื่อนักเรียน หรือบัญชีนี้ยังไม่ได้เป็นครูประจำชั้น ให้ฝ่ายวิชาการเพิ่มห้อง ใส่รายชื่อ และกำหนดครูประจำชั้นก่อน';

  // ---------- 1. เข้าแถว ----------
  add('gen_line', { n: 1, icon: '🚩', mins: 2, title: 'เช็กเข้าแถวประจำวัน',
    desc: 'กดมาทั้งหมด แล้วแก้เฉพาะคนที่ไม่มา',
    steps: on('^/general/assembly(\\?|$)', '/general/assembly', [
      { sel: '.ga-ctl form', mark: 'see', empty: { text: NOROOM }, title: 'ห้องและวันที่', text: 'เปิดมาเป็นวันนี้ให้เลย ลืมเช็กวันก่อน กดลูกศรย้อนไปได้' },
      { sel: '#asAll', mark: 'opt', empty: { text: NOROOM }, title: 'มาทั้งหมด', text: 'เช็กครั้งแรกของวัน กดปุ่มนี้ก่อน ทุกคนเป็น "มา" ในครั้งเดียว' },
      { sel: '.as-row .as-st', mark: 'opt', title: 'แก้คนที่ไม่มา', text: 'กดสาย ขาด หรือโดดแถว ที่ชื่อคนนั้น กดซ้ำคือยกเลิก' },
      { sel: '.ga-sum', mark: 'see', title: 'ตรวจยอด', text: 'ช่อง <b>ยังไม่เช็ก</b> ควรเป็น 0 ก่อนบันทึก' },
      { sel: '.ga-save button', act: 'click', hold: true, title: 'บันทึก', text: 'ยังไม่กดบันทึก ข้อมูลจะไม่ถูกเก็บ แก้ทีหลังได้' },
      { wait: true, sel: '.ga-rep summary', mark: 'see', title: 'พิมพ์รายงาน 🎉', text: 'กดปุ่มนี้เพื่อพิมพ์รายวันหรือรายเดือน' }
    ]) });

  // ---------- 2. สถิติ ----------
  add('gen_stat', { n: 2, icon: '📊', mins: 2, title: 'ดูสถิติเข้าแถวและคนที่ต้องติดตาม',
    desc: 'ห้องไหนยังไม่เช็ก ใครขาดหรือสายบ่อย',
    steps: on('^/general/arrival/stats', '/general/arrival/stats', [
      { sel: '.gs-f', mark: 'opt', title: 'เลือกช่วงวันและห้อง', text: 'เปลี่ยนแล้วกด <b>ดูสถิติ</b>' },
      { sel: '.gs-kpis', mark: 'see', title: 'ภาพรวม', text: 'อัตรามาเข้าแถว จำนวนสายและขาด และห้องที่ยังไม่เช็กวันนี้' },
      { sel: '.gs-row .gs-card:first-child', mark: 'see', title: 'สรุปรายห้อง', text: 'เทียบแต่ละห้อง กดปุ่มท้ายแถวเพื่อเปิดหน้าเช็กของห้องนั้น' },
      { sel: '.gs-row .gs-card:nth-child(2)', mark: 'see', title: 'นักเรียนที่ควรติดตาม', text: 'ระบบคัดคนที่สายหรือขาดบ่อยให้ กด <b>ดูประวัติ</b> เพื่อดูคะแนนความประพฤติ' },
      { sel: '.gs-print', mark: 'see', title: 'พิมพ์รายงาน 🎉', text: 'พิมพ์หน้านี้เสนอผู้บริหารได้' }
    ]) });

  // ---------- 3. กติกาคะแนน ----------
  var RU = '^/general/behavior/settings';
  add('gen_rule', { n: 3, icon: '⚙️', mins: 3, title: 'ตั้งกติกาคะแนนความประพฤติ',
    desc: 'คะแนนเต็ม เกณฑ์เตือน และรายการหักคะแนน',
    steps: on(RU, '/general/behavior/settings', [
      { sel: '[name=full]', up: '.bt-grid', mark: 'req', title: 'คะแนนเต็มและเกณฑ์เตือน', text: 'ต่ำกว่าเกณฑ์แล้วระบบขึ้นเตือนให้เชิญผู้ปกครองหรือทำทัณฑ์บน' },
      { sel: '[name=auto_late]', up: '.bt-grid', mark: 'opt', title: 'หักอัตโนมัติ', text: 'เช็กเข้าแถวว่าสายหรือโดดแถว ระบบหักคะแนนให้เอง ใส่ 0 คือไม่หัก' },
      { sel: '[name=new_minus_name]', up: '.card', mark: 'opt', title: 'รายการหักคะแนน', text: 'แก้ชื่อและคะแนนได้ ไม่ใช้ข้อไหนติ๊ก <b>เลิกใช้</b> เพิ่มข้อใหม่ที่แถวล่างสุด' },
      { sel: '[name=new_plus_name]', up: '.card', mark: 'opt', title: 'รายการเพิ่มคะแนน', text: 'ใช้ตอนนักเรียนทำดีหรือซ่อมความประพฤติ' },
      { sel: '.bt-save button', act: 'click', hold: true, title: 'บันทึก', text: 'ครูทุกคนใช้กติกาชุดเดียวกันทันที' },
      { wait: true, sel: '.as-prints a', mark: 'see', title: 'ตั้งครั้งเดียวจบ 🎉', text: 'กดปุ่มนี้เพื่อกลับไปหน้าคะแนน กติกาแก้ได้ตลอด ประวัติเดิมไม่หาย' }
    ]) });

  // ---------- 4. บันทึกคะแนน ----------
  add('gen_score', { n: 4, icon: '⭐', mins: 3, title: 'หักหรือเพิ่มคะแนนความประพฤติ',
    desc: 'บันทึกคะแนน ดูประวัติ และออกหนังสือเชิญผู้ปกครอง',
    steps: on('^/general/behavior(\\?|$)', '/general/behavior', [
      { sel: '.as-top', mark: 'see', title: 'หานักเรียน', text: 'เลือกห้อง หรือพิมพ์ชื่อค้นหาได้ทั้งโรงเรียน' },
      { sel: '.bh-grid', act: 'click', until: '#bhDlg[open]', top: true, empty: { text: 'ห้องนี้ยังไม่มีนักเรียน ให้ฝ่ายวิชาการเพิ่มห้องและรายชื่อนักเรียนก่อน' },
        title: 'เลือกคนที่จะบันทึก', text: 'กดรูปดินสอท้ายชื่อ ถ้าหลายคน ติ๊กหน้าชื่อให้ครบแล้วกด <b>บันทึกคะแนน</b> ด้านล่าง' },
      { wait: true, sel: '#bhDlg .bh-kind', mark: 'opt', title: 'หักหรือเพิ่ม', text: 'เปิดมาเป็นหักคะแนน จะให้คะแนนคืนกดอีกปุ่ม' },
      { wait: true, sel: '#bhDlg .bh-rules', mark: 'req', title: 'เลือกรายการ', text: 'คะแนนมาตามกติกาของโรงเรียน ไม่มีในรายการ กด <b>อื่น ๆ</b> แล้วพิมพ์เอง' },
      { wait: true, sel: '#bhDlg .bh-row2', mark: 'opt', title: 'วันที่และหมายเหตุ', text: 'หมายเหตุขึ้นในหนังสือเชิญผู้ปกครองด้วย' },
      { wait: true, sel: '#bhSave', act: 'click', title: 'ไปหน้าตรวจ', text: 'ยังไม่บันทึก ระบบให้ดูคะแนนก่อนและหลังก่อน ปุ่มกดไม่ได้แปลว่ายังไม่ได้เลือกรายการ' },
      { wait: true, sel: '#bhCf', mark: 'see', title: 'ตรวจคะแนน', text: 'ดูชื่อ รายการ และคะแนนที่จะเหลือ ผิดกด <b>กลับไปแก้</b>' },
      { wait: true, sel: '#bhSave', act: 'click', hold: true, title: 'ยืนยันบันทึก', text: 'คะแนนของนักเรียนเปลี่ยนทันที' },
      { wait: true, sel: 'a.bh-rec', act: 'click', title: 'เปิดประวัติ', text: 'รายการที่เพิ่งบันทึกอยู่บนสุด กดเพื่อดูประวัติของคนนั้น' }
    ]).concat(on('^/general/behavior/s/\\d+(\\?|$)', '/general/behavior/s/{bsid}', [
      { sel: '.bs-mid', up: '.bs-top', mark: 'see', title: 'คะแนนและหนังสือ', text: 'ต่ำกว่าเกณฑ์ กดปุ่มในกรอบนี้เพื่อพิมพ์หนังสือเชิญผู้ปกครองหรือบันทึกทัณฑ์บน' },
      { sel: '.bs-h', mark: 'see', title: 'บันทึกผิดแก้อย่างไร 🎉', text: 'กด ✕ ท้ายรายการเพื่อลบ คะแนนคืนให้เอง ลบได้เฉพาะรายการที่ตัวเองบันทึก เจ้าหน้าที่ลบได้ทุกรายการ' }
    ])) });

  // ---------- 5. ธนาคารโรงเรียน ----------
  var SV = '^/general/savings(\\?|$)';
  add('gen_save', { n: 5, icon: '🏦', mins: 3, title: 'รับฝากและถอนเงินออมนักเรียน',
    desc: 'กรอกทั้งห้องในหน้าเดียว พิมพ์สมุดคู่ฝากได้',
    steps: on(SV, '/general/savings', [
      { sel: '.as-top form', mark: 'see', title: 'ห้องและวันที่', text: 'ตรวจให้ตรงกับวันที่รับเงินจริง' },
      { sel: '.sv-tbl .sv-in', up: 'tr', mark: 'req', empty: { text: 'ยังกรอกไม่ได้ เพราะห้องนี้ไม่มีรายชื่อนักเรียน บัญชีนี้ไม่ได้เป็นครูประจำชั้น หรือเดือนที่เลือกปิดยอดแล้ว' },
        title: 'กรอกฝากหรือถอน', text: 'ใส่ยอดที่แถวของนักเรียนแต่ละคน คนที่ไม่ฝากเว้นว่างไว้ ถอนเกินยอดไม่ได้' },
      { sel: '.sv-foot [name=note]', mark: 'opt', title: 'หมายเหตุ', text: 'ใช้กับทุกรายการที่บันทึกรอบนี้' },
      { sel: '#svSave', act: 'click', title: 'ตรวจยอดก่อนบันทึก', text: 'ยังไม่บันทึก ระบบสรุปให้ดูก่อน' },
      { wait: true, sel: '#svDl', mark: 'see', title: 'เทียบกับเงินจริง', text: 'ดูยอดก่อนและหลังของแต่ละคน ให้ตรงกับเงินที่นับได้' },
      { wait: true, sel: '#svOk', act: 'click', hold: true, title: 'ยืนยันบันทึก', text: 'บันทึกแล้วแก้ตัวเลขไม่ได้ ถ้าผิดต้องยกเลิกรายการแล้วลงใหม่' },
      { wait: true, sel: '.sv-his', act: 'click', title: 'ดูประวัติรายคน', text: 'ยอดคงเหลืออัปเดตแล้ว กดดูรายการฝากถอนของนักเรียนคนนี้' }
    ]).concat(on('^/general/savings/s/\\d+(\\?|$)', '/general/savings/s/{ssid}', [
      { sel: '.sv-vbtn', mark: 'see', title: 'ยกเลิกรายการที่ผิด', text: 'ต้องใส่เหตุผล รายการเดิมยังอยู่ให้ตรวจสอบได้' },
      { sel: '.as-prints a[href$="/print"]', mark: 'see', title: 'พิมพ์สมุดคู่ฝาก 🎉', text: 'พิมพ์ให้นักเรียนหรือผู้ปกครองเก็บไว้' }
    ])) });

  // ---------- 6. ปิดยอด ----------
  add('gen_month', { n: 6, icon: '🔒', mins: 2, title: 'สรุปเงินออมและปิดยอดรายเดือน',
    desc: 'กันการแก้รายการย้อนหลัง',
    steps: on(SV, '/general/savings', [
      { sel: '.as-prints a[href^="/general/savings/daily"]', mark: 'see', title: 'สรุปประจำวัน', text: 'เปิดใบสรุปทุกห้องของวันที่เลือก ใช้เทียบกับเงินสดก่อนเก็บ' },
      { sel: '.as-prints a[href="/general/savings/months"]', act: 'click', title: 'ปิดยอดรายเดือน', text: 'ทำหลังสิ้นเดือน เมื่อยอดตรงกับเงินจริงแล้ว' }
    ]).concat(on('^/general/savings/months', '/general/savings/months', [
      { sel: '.as-sum', mark: 'see', title: 'ภาพรวม', text: 'ดูยอดคงเหลือล่าสุด และจำนวนเดือนที่ผ่านมาแล้วแต่ยังไม่ปิด' },
      { sel: 'tr.sm-due||.sv-tbl tbody tr', mark: 'see', empty: { text: 'ยังไม่มีรายการฝากถอน จึงยังไม่มีเดือนให้ปิดยอด เริ่มบันทึกฝากถอนก่อน', tour: 'gen_save', btn: 'พาบันทึกฝากถอน' },
        title: 'ปิดยอดของเดือน 🎉', text: 'ยอดถูกต้องแล้วกด <b>ปิดยอด</b> ท้ายแถว ปิดแล้วบันทึกหรือแก้เดือนนั้นไม่ได้ เปิดคืนได้เฉพาะไอดีหลัก' }
    ])) });

  // ---------- 7. ทัศนศึกษา ----------
  function next(text) { return { sel: '#tpNext', act: 'click', title: 'บันทึกและไปต่อ', text: text }; }
  add('gen_trip', { n: 7, icon: '🚌', mins: 8, title: 'พานักเรียนไปทัศนศึกษา',
    desc: 'กรอกครั้งเดียว ได้เอกสารขออนุญาตครบชุด',
    steps: on('^/general/trips(\\?|$)', '/general/trips', [
      { sel: '.hero form button', act: 'click', title: 'เพิ่มการไปทัศนศึกษา', text: 'มีเรื่องที่ทำค้างไว้ กดเปิดการ์ดเรื่องเดิมด้านล่างแทนได้ ทัวร์พาทำต่อให้' }
    ]).concat(on('^/general/trips/\\d+', '/general/trips/{trid}', [
      { sel: '#sec-info [name=title]', act: 'fill', title: 'ชื่อกิจกรรม', text: 'ขึ้นในเอกสารทุกฉบับ เช่น ทัศนศึกษาแหล่งเรียนรู้ ป.4-6' },
      { sel: '#sec-info [name=project_text]', mark: 'opt', title: 'โครงการในแผน', text: 'เลือกแล้วระบบเทียบงบคงเหลือให้ ยังไม่มีเว้นว่างไว้' },
      { sel: '#sec-info [name=trip_type]', up: 'div', mark: 'req', title: 'ประเภท', text: 'ไปเช้าเย็นกลับ ผอ. อนุญาตได้ พักแรมต้องส่งเขตพื้นที่' },
      { sel: '#sec-info [name=purpose]', mark: 'opt', title: 'จุดประสงค์', text: 'ใช้ในบันทึกขออนุญาตและหนังสือถึงผู้ปกครอง' },
      { sel: '#sec-info [name=place]', act: 'fill', title: 'สถานที่', text: 'ชื่อสถานที่ที่จะไป' },
      { sel: '#sec-info [name=province]', mark: 'req', title: 'จังหวัด', text: 'พิมพ์เฉพาะชื่อจังหวัด' },
      { sel: '#sec-info .tp-when', mark: 'req', title: 'วันและเวลาไปกลับ', text: 'พิมพ์ 15082569 และ 0700 ได้ ระบบใส่เครื่องหมายให้ ใช้ร่างกำหนดการด้วย' },
      { sel: '#sec-info [name=vehicle]', mark: 'opt', title: 'พาหนะ', text: 'เช่น รถโดยสารปรับอากาศ 1 คัน' },
      { sel: '#sec-info [name=request_date]', up: 'div', mark: 'req', title: 'วันที่ยื่นขออนุญาต', text: 'น้อยกว่า 15 วันก่อนเดินทาง ระบบจะเตือนให้ชี้แจงเหตุผล' },
      next('ไปขั้นคนที่ไป'),
      { sel: '#sec-people [name=controller_name]', act: 'fill', title: 'ผู้ควบคุม', text: 'พิมพ์ชื่อครู 1 คนที่รับผิดชอบทั้งคณะ' },
      { sel: '#sec-people .tp-staff', mark: 'req', title: 'ผู้ช่วยผู้ควบคุม', text: 'กด <b>เพิ่มผู้ช่วยผู้ควบคุม</b> ให้ครบ 1 คนต่อนักเรียนไม่เกิน 30 คน' },
      { sel: '#sec-people .tp-rooms', mark: 'req', title: 'นักเรียน', text: 'กด <b>เลือกทั้งห้อง</b> หรือกดชื่อห้องแล้วติ๊กรายคน' },
      next('ไปขั้นค่าใช้จ่าย จำนวนคนใช้คิดเงินต่อให้'),
      { sel: '#costs .cost-row', mark: 'req', title: 'ค่าใช้จ่ายทีละรายการ', text: 'ใส่อัตรา ระบบคูณจำนวนคนให้ รายการที่จัดซื้อจัดจ้างต้องเลือกผู้ขาย รายการที่ไม่ใช้กด <b>ลบ</b>' },
      { sel: '#costTotal', up: 'div', mark: 'see', title: 'ยอดรวม', text: 'ขาดรายการไหน กด <b>เพิ่มรายการ</b>' },
      next('ไปขั้นขออนุญาต'),
      { sel: '#sec-docs .tp-sched', mark: 'opt', title: 'กำหนดการ', text: 'กด <b>ใส่กำหนดการตัวอย่าง</b> ให้ระบบร่างจากเวลาไปกลับ แล้วแก้ในตารางตามจริง' },
      { sel: '#sec-docs .tp-checks', mark: 'req', title: 'ความพร้อมก่อนเดินทาง', text: 'ติ๊กข้อที่จัดการแล้ว เช่น ตรวจสภาพรถและทำประกัน ข้อที่เหลือกลับมาติ๊กทีหลังได้' },
      { sel: '#tpDraft', act: 'click', title: 'บันทึกก่อนออกเอกสาร', text: 'เอกสารใช้ข้อมูลที่บันทึกล่าสุด' },
      { sel: '#sec-docs .docs-grid', mark: 'see', title: 'เอกสารขออนุญาต', text: 'ดาวน์โหลดบันทึกขออนุญาต หนังสือถึงผู้ปกครองครบทุกคน และกำหนดการ' },
      { sel: '#sec-docs form[action$="/order"] button', mark: 'opt', title: 'คำสั่งแต่งตั้งผู้ควบคุม', text: 'ระบบออกเลขคำสั่งและใส่รายชื่อครูให้' },
      { sel: '#sec-docs #approval', mark: 'opt', title: 'ส่ง ผอ. อนุมัติ', text: 'ผอ. อนุมัติแล้ว สถานะเปลี่ยนเป็นได้รับอนุญาตให้เอง' },
      { sel: '#sec-docs form[action$="/status"]', mark: 'opt', title: 'เปลี่ยนสถานะเอง', text: 'ใช้เมื่อยื่นเป็นกระดาษ ได้รับอนุญาตแล้วเลือกสถานะและกด <b>เปลี่ยนสถานะ</b>' },
      next('ไปขั้นจัดจ้างและยืมเงิน'),
      { sel: '#sec-buy', mark: 'see', title: 'จัดจ้างและยืมเงิน', text: 'ระบบร่างเรื่องไปที่งานพัสดุและการเงินให้ ไม่ต้องคีย์ซ้ำ' },
      { sel: '#tpNext', act: 'click', title: 'ไปขั้นสุดท้าย', text: 'ดูสิ่งที่ต้องใช้ในวันเดินทางและหลังกลับ' },
      { sel: '#sec-report .docs-grid', mark: 'see', title: 'ใบลงเวลา', text: 'พิมพ์ไปใช้วันเดินทาง มีชื่อนักเรียนและครูครบแล้ว' },
      { sel: '#sec-report .tp-grid', mark: 'opt', title: 'รายงานผลหลังกลับ', text: 'เลือกผลและวันที่รายงาน ยังไม่เดินทาง ค่อยกลับมากรอก' },
      { sel: '#sec-report .tp-grid + .docs-grid', mark: 'see', title: 'บันทึกรายงานผล 🎉', text: 'ระบบเขียนให้จากผลที่เลือก บันทึกก่อนแล้วค่อยดาวน์โหลด' }
    ])) });
})();
