/* ทัวร์งานการเงิน แยกตามเรื่องที่จะทำ ตัวเล่นอยู่ที่ static/tour.js
   ทัวร์ย่อย acct_add (สร้างบัญชีเงิน) อยู่ที่ static/tours.js เพราะงานอื่นเรียกใช้ด้วย */
(function () {
  var T = window.DDOC_TOURS = window.DDOC_TOURS || {};
  function on(page, go, steps) {
    return steps.map(function (s) { return Object.assign({ page: page, go: go }, s); });
  }
  function add(id, o) { T[id] = Object.assign({ mod: 'finance' }, o); }
  function noAcct(back) {
    return { text: 'ยังไม่มีบัญชีเงินในระบบ สร้างบัญชีก่อน เช่น เงินอุดหนุนรายหัว', tour: 'acct_add', btn: 'สร้างบัญชีก่อน', back: back };
  }
  var ACS = '^/finance/accounts(\\?|$)', AC = '^/finance/accounts/\\d+(\\?|$)', ONE = '/finance/accounts/{acid}';
  var OPEN = '.fg a.btn[href^="/finance/accounts/"]', NEW = 'form[action="/finance/accounts"] ', IT = 'form[action$="/item"] ';

  // ---------- 1. ตั้งบัญชีและหมวด ----------
  add('fin_setup', { n: 1, icon: '🗂️', mins: 6, title: 'ตั้งบัญชีเงินและหมวดย่อย',
    desc: 'ทำครั้งแรกครั้งเดียว ก่อนลงรับและจ่าย',
    steps: on(ACS, '/finance/accounts', [
      { sel: '#accName', act: 'fill', title: 'ชื่อบัญชีหรือประเภทเงิน', text: 'เลือกจากรายการ หรือพิมพ์เอง เช่น เงินอุดหนุนรายหัว เงินอาหารกลางวัน' },
      { sel: NEW + '[name=fund_type]', mark: 'req', title: 'หมวดเงิน', text: 'ระบบเลือกให้ตามชื่อ ตรวจว่าถูกไหม' },
      { sel: NEW + '[name=opening_balance]', mark: 'opt', title: 'ยอดยกมา', text: 'เงินที่มีอยู่ ณ วันเริ่มใช้ระบบ ยังไม่รู้ใส่ 0 ไว้ก่อน' },
      { sel: NEW + '[name=deposit_type]', mark: 'req', title: 'เก็บเงินไว้ที่', text: 'ธนาคาร เงินสด หรือฝากส่วนราชการผู้เบิก' },
      { sel: NEW + '[name=eb_slot]', act: 'fill', title: 'ช่องใน e-Budget', text: 'ระบบเดาให้จากชื่อบัญชี ถ้ายังว่าง ให้เลือกเอง' },
      { sel: NEW + 'button[type=submit]', act: 'click', title: 'เพิ่มบัญชี', text: 'มีหลายบัญชี ทำแบบนี้ทีละบัญชี' },
      { sel: OPEN, act: 'click', title: 'เปิดบัญชี', text: 'กด <b>รับ-จ่าย</b> เพื่อแบ่งหมวดย่อยต่อ' }
    ]).concat(on(AC, ONE, [
      { sel: '.fl-presets', mark: 'opt', title: 'สร้างหมวดทั้งชุด', text: 'บัญชีเงินอุดหนุนรายหัว กดชุดสำเร็จรูปได้หมวดย่อยครบ 5 รายการ ปีหน้ากดคัดลอกจากปีก่อน บัญชีที่เงินเป็นก้อนเดียว ไม่ต้องมีหมวด' },
      { sel: '#itemName', mark: 'opt', title: 'หรือสร้างหมวดเอง', text: 'เช่น ค่าหนังสือเรียน ค่าเครื่องแบบนักเรียน ถ้ากดทั้งชุดแล้ว เว้นไว้' },
      { sel: IT + '[name=budget]', mark: 'opt', title: 'งบที่ตั้งไว้', text: 'งบทั้งปีของหมวดนี้ ไม่ใช่เงินที่มีอยู่จริง' },
      { sel: '#levelSel', mark: 'opt', title: 'ระดับหมวด', text: 'ต้องมีหมวดหลักก่อน จึงเพิ่มหมวดย่อยข้างใต้ได้' },
      { sel: IT + 'button[type=submit]', mark: 'opt', title: 'เพิ่มหมวด', text: 'พิมพ์ชื่อหมวดแล้วกดปุ่มนี้ ถ้าใช้ชุดสำเร็จรูปแล้ว กด "ถัดไป"' },
      { sel: '.card[data-fold=items] table', mark: 'see', title: 'ตารางหมวด', text: 'แก้งบ ที่เก็บเงิน และช่อง e-Budget ได้ในตาราง ระบบบันทึกให้ทันที' },
      { sel: '#opening-panel', mark: 'req', title: 'ยอดยกมาแยกหมวด 🎉', text: 'กรอกเงินที่เหลือจากปีก่อนของแต่ละหมวด ผลรวมต้องเท่ากับยอดยกมาของบัญชี แล้วกด <b>บันทึกยอดยกมา</b>' }
    ])) });

  // ---------- 2. รับเงิน ----------
  add('fin_receive', { n: 2, icon: '🏦', mins: 4, title: 'ลงรับเงิน',
    desc: 'เงินอุดหนุน รายได้ เงินบริจาคที่เข้าบัญชี',
    steps: on(ACS, '/finance/accounts', [
      { sel: OPEN, act: 'click', empty: noAcct('กลับไปลงรับเงินต่อ'), title: 'เปิดบัญชีที่เงินเข้า', text: 'หาบัญชีในตาราง แล้วกด <b>รับ-จ่าย</b> ปุ่มที่ไฮไลต์คือบัญชีแรก' }
    ]).concat(on(AC, ONE, [
      { sel: '#txnNote', act: 'fill', title: 'รายการ', text: 'เขียนว่ารับเงินอะไร เช่น "รับเงินอุดหนุนรายหัว ภาคเรียนที่ 2/2569"' },
      { sel: '#txnForm [name=kind]', mark: 'req', title: 'ประเภท', text: 'เลือก <b>รับเงิน</b>' },
      { sel: '#txnForm [name=amount]', act: 'fill', gt0: true, title: 'จำนวนเงิน', text: 'ยอดที่เข้าจริงตามสมุดบัญชีหรือใบโอน' },
      { sel: '#placeSel', mark: 'req', title: 'รับเข้าที่', text: 'เงินโอนเลือกธนาคาร รับเป็นเงินสดเลือกเงินสด' },
      { sel: '#txnDate', act: 'fill', title: 'วันที่', text: 'วันที่เงินเข้า ไม่ใช่วันที่มานั่งลง พิมพ์ 15122569 ได้' },
      { sel: '#txnForm [name=item_id]', mark: 'opt', title: 'หมวดงบ', text: 'บัญชีที่แบ่งหมวดไว้ เลือกหมวดที่เงินเข้า' },
      { sel: '#ebSel', mark: 'opt', title: 'หมวด e-Budget', text: 'เลือกไว้เลย ตอนทำรายงาน e-Budget จะไม่ต้องกลับมาไล่ใส่' },
      { sel: '#txnForm [name=receipt_no]', up: '.row', mark: 'opt', title: 'ใบเสร็จและผู้จ่ายเงิน', text: 'กรอกแล้วระบบลงทะเบียนใบเสร็จให้ด้วย ไม่ต้องไปกรอกซ้ำ' },
      { sel: '#txnForm button[type=submit]', act: 'click', hold: true, title: 'บันทึก', text: 'สมุดเงินสดและรายงานเงินคงเหลือเปลี่ยนตามทันที' },
      { sel: '.stat', mark: 'see', jump: true, title: 'ยอดคงเหลือ', text: 'ลงผิด แก้ได้ที่ประวัติรายการด้านล่างของหน้านี้ จ่ายเงินให้ทำจาก <b>บันทึกขอเบิก</b> ระบบตัดยอดให้' }
    ])).concat(on('^/finance(\\?|$)', '/finance', [
      { sel: '#fd-year-tools', mark: 'see', title: 'สิ้นปีงบ ยกยอดไปปีใหม่ 🎉', text: 'ทำปีละครั้ง ยอดคงเหลือทุกบัญชีไปเป็นยอดยกมาปีใหม่ ข้อมูลปีเก่าไม่หาย' }
    ])) });

  // ---------- 3. ขอเบิก แล้วจ่ายเงิน ----------
  var DV = '#dvNew ';
  add('fin_disburse', { n: 3, icon: '💸', mins: 7, title: 'ขอเบิกและจ่ายเงิน',
    desc: 'ทำบันทึกขอเบิก หักภาษี แล้วลงจ่ายจริง',
    steps: on('^/finance/disburse(\\?|$)', '/finance/disburse', [
      { sel: 'button[onclick*="dvNew"]||#dvNew summary', act: 'click', title: 'สร้างบันทึกขอเบิก', text: 'ทุกครั้งที่จะจ่ายเงินให้ร้านหรือบุคคล' },
      { sel: '#procSel', mark: 'opt', title: 'ดึงจากเรื่องจัดซื้อ', text: 'เลือกเรื่องที่ตรวจรับแล้ว ระบบเติมร้าน ยอดเงิน และภาษีให้ เบิกค่าอื่นที่ไม่ได้จัดซื้อ ข้ามช่องนี้' },
      { sel: DV + '[name=memo_no]', mark: 'req', title: 'เลขที่บันทึก', text: 'ระบบรันเลขถัดไปให้แล้ว' },
      { sel: DV + '[name=date]', act: 'fill', title: 'วันที่ขอเบิก', text: 'ต้องไม่ก่อนวันตรวจรับ' },
      { sel: DV + '[name=subject]', act: 'fill', title: 'เรื่อง', text: 'เช่น "จัดซื้อวัสดุสำนักงาน"' },
      { sel: DV + '[name=payee]', act: 'fill', title: 'จ่ายให้', text: 'ชื่อร้านหรือคนที่รับเงิน' },
      { sel: DV + '[name=amount]', act: 'fill', gt0: true, title: 'ยอดขอเบิก', text: 'ยอดเต็มตามใบเสร็จ รวม VAT ก่อนหักภาษี' },
      { sel: DV + '#projSel', mark: 'opt', title: 'โครงการ', text: 'เลือกแล้วระบบตัดงบโครงการให้' },
      { sel: '#acctSel', act: 'fill', title: 'เบิกจากบัญชี', text: 'ตอนจ่ายจริง เงินจะตัดจากบัญชีนี้',
        link: { text: 'หากยังไม่มีบัญชี โปรดกดที่นี่', href: '/finance/accounts', back: 'กลับไปทำบันทึกขอเบิกต่อ', sub: 'acct_add' } },
      { sel: DV + '[name=item_id]', mark: 'opt', title: 'หมวด', text: 'บัญชีที่แบ่งหมวดไว้ เลือกหมวดที่จะตัด' },
      { sel: DV + '.tax-rates', mark: 'opt', title: 'อัตราภาษี',
        text: 'เลือก VAT และอัตราหัก ณ ที่จ่าย ระบบคิดเงินให้<ul><li>บริษัท หจก. ตั้งแต่ 500 บาท (ไม่รวม VAT) หัก 1%</li><li>บุคคลธรรมดา ตั้งแต่ 10,000 บาท (ไม่รวม VAT) หัก 1%</li></ul>' },
      { sel: DV + '[name=fine]', mark: 'opt', title: 'ค่าปรับ', text: 'ร้านส่งของช้า ต้องใส่ค่าปรับเอง ดูยอดจากใบตรวจรับ ไม่มีใส่ 0' },
      { sel: DV + '.dv-foot button[type=submit]', act: 'click', title: 'บันทึก', text: 'ขั้นนี้ยังไม่ตัดเงินในบัญชี' }
    ]).concat(on('^/finance/disburse/\\d+(\\?|$)', '/finance/disburse/{dvid}', [
      { sel: 'a[href$="/generate"]', mark: 'see', title: 'พิมพ์บันทึกขอเบิก', text: 'ได้ไฟล์ Word ให้ ผอ. ลงนาม' },
      { sel: '#approval', mark: 'opt', title: 'ส่งให้ ผอ. อนุมัติในระบบ', text: 'กดส่งตรงนี้ถ้าไม่ใช้กระดาษ รออนุมัติอยู่ปิดทัวร์ได้ แล้วค่อยกลับมาลงจ่าย' },
      { sel: '.dm-pay-button', act: 'click', title: 'บันทึกจ่ายเงินจริง', text: 'กดเมื่อโอนเงินหรือเขียนเช็คแล้วเท่านั้น ยังไม่จ่าย กดข้ามทัวร์ได้' },
      { wait: true, sel: '#disburse-payment-dialog [data-date]', act: 'fill', title: 'วันที่จ่ายจริง', text: 'วันที่ในใบโอนหรือเช็ค อาจไม่ใช่วันเดียวกับวันขอเบิก' },
      { sel: '#disburse-payment-dialog .dm-breakdown', mark: 'see', title: 'ตรวจยอดสุทธิ', text: 'ยอดที่โอนให้ร้าน คือยอดขอเบิก ลบภาษีและค่าปรับ' },
      { sel: '#dm-confirm', act: 'click', hold: true, title: 'ยืนยัน', text: 'ระบบตัดเงินในทะเบียนคุมและสมุดเงินสดให้' },
      { sel: '#payment-records', mark: 'see', title: 'จ่ายแล้ว 🎉', text: 'ลงวันผิด แก้ได้ตรงนี้ ถ้าหักภาษีไว้ ทำทัวร์ <b>ภาษีหัก ณ ที่จ่าย</b> ต่อ' }
    ])) });

  // ---------- 4. ภาษีหัก ณ ที่จ่าย ----------
  add('fin_tax', { n: 4, icon: '🧮', mins: 4, title: 'ภาษีหัก ณ ที่จ่าย',
    desc: 'ออกหนังสือรับรองให้ร้าน และนำส่งทุกเดือน',
    steps: on('^/finance/withholding(\\?|$)', '/finance/withholding', [
      { sel: 'form[action$="/withholding/track"] [name=start]', mark: 'req', title: 'เริ่มให้ระบบคุมภาษี', text: 'ทำครั้งเดียว ใส่วันที่จะเริ่ม ถ้าเคยลงรับภาษีเองไว้ ให้ใช้วันถัดจากรายการล่าสุด' },
      { sel: 'form[action$="/withholding/track"] button', act: 'click', hold: true, title: 'เริ่มคุมภาษี', text: 'ต่อไปเมื่อลงจ่าย ระบบแยกภาษีที่หักไว้เข้าบัญชีภาษีให้เอง' },
      { sel: '.wh-list .wh-row', mark: 'see', title: 'ออกหนังสือรับรอง', text: 'ทุกรายการที่หักภาษีอยู่ในนี้ กดออกหนังสือรับรอง แล้วให้ร้านในวันที่จ่ายเงิน' },
      { sel: '.wh-mon||.wh-hold', mark: 'see', title: 'ภาษีรอนำส่ง', text: 'ระบบรวมให้เป็นรายเดือน นำส่งสรรพากรภายในวันที่ 7 ของเดือนถัดไป ยื่นทางอินเทอร์เน็ตได้ถึงวันที่ 15' },
      { sel: '.wh-mon form', mark: 'req', title: 'กรอกหลังนำส่ง', text: 'ใส่วันที่และเลขที่ใบเสร็จสรรพากร แล้วกด <b>นำส่งแล้ว</b> ระบบตัดเงินออกจากบัญชีภาษีให้ ถ้ายังไม่ได้นำส่ง กด "ถัดไป"' },
      { sel: '.wh-done', mark: 'see', title: 'รายการที่นำส่งแล้ว 🎉', text: 'กดผิด กดยกเลิกได้ ภาษีจะกลับไปรอนำส่ง' }
    ]) });

  // ---------- 5. เงินยืม ----------
  var LN = 'form[action="/finance/loans"] ';
  add('fin_loan', { n: 5, icon: '🤝', mins: 6, title: 'เงินยืมและส่งใช้',
    desc: 'ทำสัญญา จ่ายเงิน แล้วรับใบสำคัญคืน',
    steps: on('^/finance/loans(\\?|$)', '/finance/loans', [
      { sel: '#new > summary', act: 'click', title: 'ทำสัญญายืมเงิน', text: 'กดเปิดฟอร์ม' },
      { wait: true, sel: LN + '[name=contract_no]', mark: 'opt', title: 'เลขที่สัญญา', text: 'เลขของสัญญายืมเงิน เช่น 1/2570' },
      { sel: LN + '[name=date]', mark: 'req', title: 'วันที่ยืม', text: 'วันที่ทำสัญญา' },
      { sel: LN + '[name=within_days]', mark: 'req', title: 'ส่งใช้ภายในกี่วัน', text: 'ระบบคิดวันครบกำหนดให้' },
      { sel: LN + '[name=receive_date]', mark: 'req', title: 'วันที่ได้รับเงิน', text: 'เริ่มนับวันส่งใช้จากวันนี้' },
      { sel: LN + '[name=borrower]', act: 'fill', title: 'ผู้ยืม', text: 'พิมพ์แล้วเลือกจากรายชื่อครู', link: { text: 'หากไม่มีรายชื่อบุคลากร โปรดกดที่นี่', href: '/masters', back: 'กลับไปทำสัญญายืมต่อ' } },
      { sel: LN + '[name=amount]', act: 'fill', gt0: true, title: 'จำนวนเงิน', text: 'ยืมเท่าที่จะใช้จริง' },
      { sel: '#loanAcc', act: 'fill', title: 'จ่ายจากบัญชี', text: 'บัญชีที่จะเอาเงินให้ยืม',
        link: { text: 'หากยังไม่มีบัญชี โปรดกดที่นี่', href: '/finance/accounts', back: 'กลับไปทำสัญญายืมต่อ', sub: 'acct_add' } },
      { sel: '#loanItem', mark: 'opt', title: 'หมวดเงิน', text: 'บัญชีที่แบ่งหมวดไว้ เลือกหมวดด้วย' },
      { sel: LN + '[name=purpose]', mark: 'req', title: 'ยืมไปทำอะไร', text: 'เช่น "ไปราชการอบรมครู วันที่ 5 มกราคม 2570"' },
      { sel: LN + '[name=project_id]', mark: 'opt', title: 'โครงการ', text: 'เลือกแล้วระบบกันงบโครงการไว้เท่ายอดที่ยืม' },
      { sel: LN + 'button[type=submit]', act: 'click', hold: true, title: 'บันทึกสัญญา', text: 'ยังไม่ตัดเงินในบัญชี' },
      { sel: '#lnT a[href$="/money"]', act: 'click', title: 'บันทึกจ่ายเงินจริง', text: 'กดเมื่อให้เงินผู้ยืมแล้ว' }
    ]).concat(on('^/finance/loans/\\d+/money', '/finance/loans/{lnid}/money', [
      { sel: 'form[action*="/money/"] [name=account_id]', act: 'fill', title: 'บัญชีที่จ่ายเงินจริง', text: 'ระบบดึงจากสัญญามาให้ ตรวจว่าตรงกับที่จ่ายจริง' },
      { sel: 'form[action*="/money/"] [name=item_id]', mark: 'opt', title: 'หมวดเงิน', text: 'บัญชีที่แบ่งหมวดไว้ เลือกหมวดด้วย' },
      { sel: 'button[name=mode][value=new]', act: 'click', hold: true, title: 'ลงจ่าย', text: 'ถ้าเคยลงจ่ายไว้เองแล้ว อย่ากดปุ่มนี้ ให้เชื่อมรายการเดิมที่อยู่ด้านล่างแทน' },
      { sel: '.card a.btn[href^="/finance/loans?"]', act: 'click', title: 'กลับทะเบียนเงินยืม', text: 'เงินออกจากบัญชีแล้ว ผู้ยืมเป็นลูกหนี้จนกว่าจะส่งใช้' }
    ])).concat(on('^/finance/loans(\\?|$)', '/finance/loans', [
      { sel: '#lnT button[data-x]', act: 'click', title: 'เมื่อผู้ยืมนำใบเสร็จมาส่ง', text: 'กดปุ่มนี้ที่แถวของผู้ยืม' },
      { wait: true, sel: '.ln-x:not([hidden]) [name=voucher_amount]', mark: 'opt', title: 'ยอดใบสำคัญ', text: 'รวมใบเสร็จที่ผู้ยืมนำมาส่ง ยังไม่ถึงวันส่งใช้ กด "ถัดไป" ผ่านไปก่อนได้' },
      { sel: '.ln-x:not([hidden]) [name=cash_amount]', mark: 'opt', title: 'เงินสดที่คืน', text: 'เงินที่ใช้ไม่หมด กรอกพร้อมใบสำคัญได้เลย' },
      { sel: '.ln-x:not([hidden]) .ret-form button[type=submit]', mark: 'see', title: 'บันทึกส่งใช้', text: 'กดเมื่อผู้ยืมส่งใช้จริง ถ้ามีเงินสดคืน ให้ลงรับที่ปุ่มลงทะเบียนคุมเงินของสัญญานี้ด้วย' },
      { sel: '.fx-stats', mark: 'see', title: 'ติดตามหนี้ 🎉', text: 'ดูยอดค้าง ใกล้ครบ และเกินกำหนดได้ตรงนี้' }
    ])) });

  // ---------- 6. รายงานเงินคงเหลือ ----------
  add('fin_daily', { n: 6, icon: '📅', mins: 2, title: 'รายงานเงินคงเหลือประจำวัน',
    desc: 'ทำทุกวันที่มีการรับหรือจ่ายเงิน',
    steps: on('^/finance/cash-report', '/finance/cash-report', [
      { sel: 'form[action="/finance/cash-report"] [name=date]', mark: 'req', title: 'วันที่', text: 'เปิดมาเป็นวันนี้ ถ้าเปลี่ยนวัน กด <b>เปิดรายงาน</b>' },
      { sel: '.card:has(tfoot)', mark: 'see', title: 'ตรวจยอด', text: 'นับเงินสดจริง และดูสมุดธนาคาร เทียบกับแถวรวม ตัวเลขมาจากรายการที่ลงไว้ ถ้าไม่ตรง แปลว่ายังลงไม่ครบ' },
      { sel: 'a[href^="/finance/cash-report.docx"]', mark: 'see', title: 'พิมพ์รายงาน', text: 'ให้กรรมการเก็บรักษาเงินและ ผอ. ลงนาม' },
      { sel: 'a[href^="/finance/safe-custody.docx"]', mark: 'opt', title: 'บันทึกรับเงินเพื่อเก็บรักษา 🎉', text: 'ใช้เมื่อมีเงินสดค้างคืน และโรงเรียนไม่มีตู้นิรภัย ให้ ผอ. เป็นผู้เก็บรักษา' }
    ]) });

  // ---------- 7. กระทบยอดธนาคาร ----------
  var RC = '#recon-form ';
  add('fin_bank', { n: 7, icon: '🏛️', mins: 4, title: 'กระทบยอดธนาคาร',
    desc: 'ทำทุกสิ้นเดือน แล้วพิมพ์ชุดส่งเขต',
    steps: on('^/finance/bank-recon(\\?|$)', '/finance/bank-recon', [
      { sel: 'form[action="/finance/bank-recon"] select[name=account_id]:has(option:not([value="0"]):not([value=""]))', mark: 'req', empty: noAcct('กลับไปกระทบยอดต่อ'), title: 'เลือกบัญชี', text: 'ทำทีละบัญชีธนาคาร' },
      { sel: RC + '[name=as_of]', mark: 'req', title: 'วันที่ตรวจยอด', text: 'ใช้วันสิ้นเดือนเดียวกับใบแจ้งยอด' },
      { sel: RC + '[name=stmt_balance]', act: 'fill', title: 'ยอดตามธนาคาร', text: 'ยอดคงเหลือในสมุดธนาคารหรือ Statement วันนั้น' },
      { sel: RC + '[name=in_transit]', up: 'label', mark: 'opt', title: 'เงินฝากที่ธนาคารยังไม่แสดง', text: 'ฝากแล้วแต่ยังไม่ขึ้นในสมุด ไม่มีใส่ 0' },
      { sel: RC + '[name=outstanding]', up: 'label', mark: 'opt', title: 'เงินจ่ายที่ธนาคารยังไม่ตัด', text: 'เช็คที่ร้านยังไม่ขึ้นเงิน ระบบรวมจากทะเบียนคุมการจ่ายเงินให้' },
      { sel: RC + '[name=interest]', up: 'label', mark: 'opt', title: 'ดอกเบี้ยที่ยังไม่ได้ลง', text: 'ฝั่งโรงเรียน ยอดบัญชีระบบดึงให้แล้ว ถ้าธนาคารให้ดอกเบี้ยแต่ยังไม่ได้ลงรับ ใส่ตรงนี้' },
      { sel: RC + '[name=bank_fee]', up: 'label', mark: 'opt', title: 'ค่าธรรมเนียมที่ยังไม่ได้ลง', text: 'ธนาคารหักไปแล้ว แต่ยังไม่ได้ลงจ่าย ไม่มีใส่ 0' },
      { sel: '.recon-verdict', mark: 'see', title: 'ผลต่างต้องเป็น 0', text: 'ถ้าไม่ตรง ระบบบอกจุดที่ควรตรวจก่อน' },
      { sel: RC + 'button[type=submit]', act: 'click', hold: true, title: 'บันทึก', text: 'เก็บไว้ในตารางด้านล่าง ลบทำใหม่ได้' },
      { sel: '.recon-pack', mark: 'see', title: 'พิมพ์ชุดส่งเขต 🎉', text: 'เลือกเดือน ได้งบกระทบยอดทุกบัญชีและรายงานเงินคงเหลือในไฟล์เดียว' }
    ]) });

  // ---------- 8. นำส่งรายได้แผ่นดิน ----------
  add('fin_revenue', { n: 8, icon: '📮', mins: 4, title: 'นำส่งเงินรายได้แผ่นดิน',
    desc: 'ดอกเบี้ย เงินเหลือจ่าย ค่าขายของชำรุด',
    steps: on('^/finance/revenue(\\?|$)', '/finance/revenue', [
      { sel: '.rv-acc', mark: 'see', empty: { text: 'ยังไม่มีบัญชีเงินรายได้แผ่นดิน สร้างบัญชีก่อน โดยเลือกหมวดเงินเป็น "เงินรายได้แผ่นดิน"', tour: 'acct_add', btn: 'สร้างบัญชีก่อน', back: 'กลับไปนำส่งรายได้ต่อ' },
        title: 'เงินที่รอนำส่ง', text: 'กด <b>นำส่งยอดนี้</b> ที่แถวนั้น ระบบเติมฟอร์มด้านล่างให้ ถ้ายังไม่มีรายการ ต้องลงรับดอกเบี้ยในทะเบียนคุมเงินก่อน' },
      { sel: '#remit-form [name=rtype]', mark: 'req', title: 'ประเภทเงิน', text: 'ดูว่าตรงกับยอดที่จะส่ง' },
      { sel: '#rvAmt', act: 'fill', gt0: true, title: 'จำนวนเงิน', text: 'ส่งไม่เกินยอดที่ค้างอยู่' },
      { sel: '#remit-form [name=date]', mark: 'req', title: 'วันที่นำส่ง', text: 'วันที่นำเงินส่งจริง' },
      { sel: '#remit-form [name=memo_no]', up: '.row', mark: 'opt', title: 'วิธีชำระและเลขหนังสือ', text: 'บันทึกขออนุมัติ และหนังสือถึงเขต เว้นเลขไว้เขียนมือได้' },
      { sel: '#remit-form button[type=submit]', act: 'click', hold: true, title: 'บันทึกการนำส่ง', text: 'ระบบลงจ่ายในทะเบียนคุมเงินให้เอง ไม่ต้องทำบันทึกขอเบิก' },
      { sel: '.rv-docs', mark: 'see', title: 'พิมพ์ชุดเอกสาร 🎉', text: 'ได้บันทึกขออนุมัติและหนังสือนำส่งถึงเขต' }
    ]) });

  // ---------- 9. e-Budget ----------
  add('fin_ebudget', { n: 9, icon: '📊', mins: 5, title: 'รายงาน e-Budget',
    desc: 'ระบบคำนวณให้ แล้วคัดลอกไปวางในเว็บ',
    steps: on('^/finance/ebudget(\\?|$)', '/finance/ebudget', [
      { sel: '.hero form[action="/finance/ebudget"]', mark: 'req', title: 'ปีงบและรอบรายงาน', text: 'เลือกให้ตรงกับรอบที่จะส่ง' },
      { sel: '#setup-ebudget', mark: 'req', title: 'ทำให้ครบก่อน', text: 'รายการที่ยังไม่ติ๊ก คือข้อมูลที่ขาด กดเข้าไปทำได้จากตรงนี้' },
      { sel: '.slot-box', mark: 'req', title: 'เงินที่ยังไม่รู้ช่อง', text: 'เลือกช่องให้แต่ละบัญชี แล้วกดบันทึก ไม่เลือก ยอดจะไปรวมที่ช่องอื่น ๆ' },
      { sel: 'a[href^="/finance/ebudget/fill"]', mark: 'opt', title: 'เติมหมวดรายจ่าย', text: 'รายการจ่ายที่ยังไม่มีหมวด e-Budget เลือกรวดเดียวได้ที่ปุ่มนี้' },
      { sel: '#eb-staff', mark: 'req', title: 'ส่วนที่ 1 บุคลากร', text: 'ระบบนับจากรายชื่อครู ตรวจจำนวนก่อนคัดลอก' },
      { sel: '.card:has(#sec3)', mark: 'see', title: 'ส่วนที่ 2 ถึง 5', text: 'กด <b>คัดลอก</b> ข้างตัวเลข แล้วไปวางใน e-Budget ทำเรียงตามส่วน' },
      { sel: 'a[href*="e-budget"]', mark: 'see', title: 'เปิดเว็บ e-Budget', text: 'เปิดคู่กันอีกแท็บ ระบบนี้ไม่ได้ส่งข้อมูลให้ ต้องวางเอง' },
      { sel: 'a[href^="/finance/ebudget/print"]', mark: 'see', title: 'พิมพ์เก็บไว้ 🎉', text: 'รายงานครบ 5 ส่วน ไว้เทียบกับที่กรอกในเว็บ' }
    ]) });
})();
