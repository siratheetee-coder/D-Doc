/* ทัวร์งานพัสดุ แยกตามเรื่องที่จะทำ ตัวเล่นอยู่ที่ static/tour.js
   ฟอร์มจัดซื้อแบ่งเป็นหน้าย่อย (data-step) ตัวเล่นเปิดหน้าย่อยที่ช่องนั้นอยู่ให้เอง */
(function () {
  var T = window.DDOC_TOURS = window.DDOC_TOURS || {};
  function on(page, go, steps) {
    return steps.map(function (s) { return Object.assign({ page: page, go: go }, s); });
  }
  function add(id, o) { T[id] = Object.assign({ mod: 'procurement' }, o); }
  function people(back, text) {
    return { text: text || 'หากไม่มีรายชื่อบุคลากร โปรดกดที่นี่', href: '/masters', back: back };
  }
  var LIST = '^/procurement(\\?|$)', ITEM = '^/procurement/\\d+(\\?|$)', ONE = '/procurement/{prid}';
  var NOITEM = { text: 'ยังไม่มีเรื่องจัดซื้อ ทำเรื่องซื้อก่อน แล้วค่อยกลับมาทำทัวร์นี้', tour: 'proc_first', btn: 'พาทำเรื่องซื้อก่อน' };
  var PICK = '.rgc[data-st="approved"] a.btn||.rgc[data-st="late"] a.btn||.rgc[data-st="draft"] a.btn||.rgc a.btn';

  // ---------- 1. ทำเรื่องซื้อหรือจ้าง ----------
  var BK = 'กลับไปทำเรื่องจัดซื้อต่อ';
  add('proc_first', { n: 1, icon: '🛒', mins: 8, title: 'ทำเรื่องซื้อหรือจ้าง',
    desc: 'กรอกครั้งเดียว ได้เอกสารทั้งชุด',
    steps: on(LIST, '/procurement', [
      { sel: 'a.btn[href="/procurement/new"]', act: 'click', title: 'สร้างเรื่องใหม่', text: 'เริ่มจากปุ่มนี้ทุกครั้งที่จะซื้อหรือจ้าง' }
    ]).concat(on('^/procurement/new(\\?(?!.*case=)|$)', '/procurement/new', [
      { sel: 'a.choose-card[href*="case=normal"]', act: 'click', title: 'เลือกรูปแบบปกติ', text: 'ซื้อวัสดุหรือจ้างทั่วไปใช้แบบนี้ ถ้าไม่แน่ใจ มีตัวช่วยเลือกอยู่ด้านล่างของหน้า' }
    ])).concat(on('^/procurement/new\\?.*case=', '/procurement/new?case=normal', [
      { sel: '[name=memo_no]', mark: 'req', title: 'เลขที่บันทึก', text: 'ระบบรันเลขต่อจากเรื่องล่าสุดให้แล้ว แก้ได้' },
      { sel: '[name=request_date]', mark: 'req', title: 'ลงวันที่', text: 'พิมพ์ตัวเลขติดกัน เช่น 15122569 จะได้ 15/12/2569' },
      { sel: '#procType', mark: 'req', title: 'ซื้อ หรือ จ้าง', text: 'ได้ของมาเลือก <b>ซื้อ</b> เช่น กระดาษ หมึก จ้างคนทำงานเลือก <b>จ้าง</b> เช่น ซ่อมแอร์ ทำป้าย' },
      { sel: '[name=method]', mark: 'req', title: 'วิธี', text: 'วงเงินไม่เกิน 500,000 บาท ส่วนใหญ่ใช้ <b>เฉพาะเจาะจง</b>' },
      { sel: '[name=subject]', act: 'fill', title: 'ชื่อเรื่อง', text: 'ซื้ออะไร ใช้ทำอะไร เช่น "วัสดุสำนักงาน โครงการพัฒนาการเรียนการสอน" ไม่ต้องพิมพ์คำว่าซื้อหรือจ้าง ระบบเติมให้' },
      { sel: '[name=project_name]', mark: 'opt', title: 'โครงการ', text: 'เลือกโครงการที่ใช้งบ ระบบจะเตือนเมื่อใช้เกินงบ',
        link: { text: 'หากยังไม่มีโครงการ โปรดกดที่นี่', href: '/projects', back: BK, sub: 'proj_add' } },
      { sel: '[name=department]', mark: 'req', title: 'ฝ่ายหรืองานที่ขอ', text: 'ฝ่ายที่ต้องการใช้ของ ขึ้นในรายงานขอซื้อ',
        link: people(BK, 'หากไม่มีชื่อฝ่าย โปรดกดที่นี่') },
      { sel: '.bm-switch', mark: 'opt', title: 'บันทึกขอใช้งบประมาณ', text: 'ติ๊กถ้าโรงเรียนต้องขออนุมัติใช้งบโครงการก่อน ระบบออกเอกสารให้อีก 1 ฉบับ ถ้าไม่ใช้ ข้ามได้' },
      { sel: '[name=purpose]', mark: 'req', title: 'เหตุผลความจำเป็น', text: 'เช่น "เพื่อใช้ในการจัดการเรียนการสอนภาคเรียนที่ 2"' },
      { sel: '[name=budget_source]', mark: 'req', title: 'แหล่งงบประมาณ', text: 'เงินที่จะใช้จ่าย เช่น เงินอุดหนุนรายหัว เงินรายได้สถานศึกษา' },
      { sel: '[name=price_ref_source]', up: '.row > div', mark: 'req', title: 'ที่มาราคากลาง', text: 'ซื้อของทั่วไปใช้ "การสืบราคาจากท้องตลาด" ที่ระบบใส่ไว้ได้เลย' },
      { sel: '[name=price_ref]', mark: 'opt', title: 'ราคากลาง', text: 'เว้นว่างได้ ระบบใช้ยอดรวมรายการให้' },
      { sel: '[name=delivery_days]', mark: 'req', title: 'กำหนดส่งมอบ', text: 'ร้านต้องส่งของภายในกี่วัน ของทั่วไปใช้ 7 วัน' },
      { sel: '#vendorInput', act: 'fill', title: 'ร้านค้าหรือผู้รับจ้าง', text: 'พิมพ์เพื่อเลือกจากร้านที่เคยใช้' },
      { sel: '[onclick="openVendorModal()"]', mark: 'opt', title: 'ร้านใหม่', text: 'กดปุ่มนี้เพื่อใส่เลขผู้เสียภาษีและที่อยู่ ข้อมูลนี้ขึ้นในใบสั่งซื้อ' },
      { sel: '[name=vat_mode]', mark: 'req', title: 'ภาษีมูลค่าเพิ่ม', text: 'ร้านจด VAT เลือก <b>ราคารวมภาษีมูลค่าเพิ่ม 7%</b> ร้านทั่วไปที่ไม่ได้จด ใช้ค่าเดิม' },
      { sel: '[name=wht_rate]', mark: 'opt', title: 'ภาษีหัก ณ ที่จ่าย',
        text: '<ul><li>บริษัท หจก. ตั้งแต่ 500 บาท (ไม่รวม VAT) หัก 1%</li><li>ร้านบุคคลธรรมดา ตั้งแต่ 10,000 บาท (ไม่รวม VAT) หัก 1%</li></ul>ไม่ถึงเกณฑ์ใส่ 0' },
      { sel: '[name=penalty_rate]', up: '.row', mark: 'opt', title: 'ค่าปรับและรับประกัน', text: 'ใช้ค่าที่ระบบใส่ไว้ได้ ถ้าของไม่มีประกัน พิมพ์ขีด - ในช่องรับประกัน' },
      { sel: '#items', mark: 'req', title: 'รายการของ', text: 'ใส่ชื่อ จำนวน หน่วย และราคาต่อหน่วย บรรทัดละ 1 รายการ ระบบรวมยอดให้ (ตารางเลื่อนซ้ายขวาได้)' },
      { sel: '[onclick="addItem()"]', mark: 'opt', title: 'เพิ่มรายการ', text: 'มีหลายรายการ กดปุ่มนี้เพิ่มบรรทัด' },
      { sel: '.pf-scan', mark: 'opt', title: 'หรืออ่านจากรูป', text: 'ถ่ายรูปใบเสนอราคา ระบบอ่านมาเติมตารางให้ อ่านแล้วต้องตรวจตัวเลขทุกครั้ง' },
      { sel: '#mode', mark: 'req', title: 'ตรวจรับแบบไหน', text: 'วงเงินไม่เกิน 100,000 บาท ใช้ผู้ตรวจรับคนเดียวได้ เกินกว่านั้นเลือก <b>คณะกรรมการตรวจรับ</b>' },
      { sel: '#members', act: 'fill', pick: '[name=member_name]', title: 'ผู้ตรวจรับ', text: 'พิมพ์ชื่อแล้วเลือกจากรายชื่อครู ถ้าเป็นคณะกรรมการ ใส่ให้ครบ 3 คน', link: people(BK) },
      { sel: '#specmembers', act: 'fill', pick: '[name=spec_member_name]', title: 'ผู้ทำรายละเอียดคุณลักษณะ', text: 'คนกำหนดสเปกของที่จะซื้อ ต้องมีทุกเรื่อง ซื้อทั่วไปมอบหมายคนเดียวได้', link: people(BK) },
      { sel: '#pfSubmit', pf: 3, act: 'click', hold: true, title: 'ตรวจแล้วบันทึก', text: 'ดูสรุปด้านบนอีกรอบ แล้วกดบันทึก แก้ไขภายหลังได้' }
    ])).concat(on(ITEM, ONE, [
      { sel: '.pt-box', mark: 'see', title: 'ขั้นตอนต่อไป', text: 'กล่องนี้บอกว่าเรื่องนี้ถึงไหนแล้ว และต้องทำอะไรต่อ' },
      { sel: '#approval', mark: 'opt', title: 'ส่งให้ ผอ. อนุมัติ', text: 'กดส่งทีละขั้นเมื่อเอกสารขั้นนั้นพร้อม ถ้าโรงเรียนเซ็นในกระดาษ ข้ามไปพิมพ์ได้เลย' },
      { sel: '.btn-bundle', mark: 'see', title: 'พิมพ์เอกสารทั้งชุด 🎉', text: 'ได้ไฟล์ Word ไฟล์เดียว มีรายงานขอซื้อ ผลการพิจารณา ใบสั่งซื้อ และใบตรวจรับ เมื่อของมาส่ง ทำทัวร์ <b>ตรวจรับของ</b> ต่อ' }
    ])) });

  // ---------- 2. ตรวจรับ แล้วนำเข้าทะเบียน ----------
  add('proc_receive', { n: 2, icon: '📦', mins: 4, title: 'ตรวจรับของ และนำเข้าทะเบียน',
    desc: 'ของมาส่งแล้ว ลงวันที่ตรวจรับ เข้าบัญชีวัสดุหรือครุภัณฑ์',
    steps: on(LIST, '/procurement', [
      { sel: PICK, act: 'click', empty: NOITEM, title: 'เปิดเรื่องที่ของมาส่ง', text: 'หาเรื่องในรายการ แล้วกด <b>เปิดเรื่อง</b> ปุ่มที่ไฮไลต์คือเรื่องล่าสุดที่ยังไม่ตรวจรับ' }
    ]).concat(on(ITEM, ONE, [
      { sel: '#dn-inspect [name=delivery_date]', act: 'fill', title: 'วันที่ส่งของจริง', text: 'ดูจากใบส่งของ พิมพ์ตัวเลขติดกันได้ เช่น 20122569' },
      { sel: '#dn-inspect [name=inspect_date]', act: 'fill', title: 'วันที่ตรวจรับ', text: 'วันที่กรรมการตรวจของ ต้องไม่ก่อนวันส่งของ' },
      { sel: '#dn-inspect [name=inspect_memo_no]', mark: 'opt', title: 'เลขที่บันทึกผลตรวจรับ', text: 'ใส่เลขบันทึกที่เสนอผลตรวจรับให้ ผอ. เว้นไว้เขียนมือได้' },
      { sel: '#dn-inspect [name=delivery_note_book]', up: '.row', mark: 'req', title: 'ใบส่งของ และจำนวนวันที่ส่งช้า',
        text: 'เล่มที่และเลขที่ดูจากหัวใบส่งของ ถ้าร้านส่งช้า ใส่จำนวนวันเอง ระบบคิดค่าปรับในใบตรวจรับให้ ส่งทันใส่ 0' },
      { sel: 'form[action$="/update-refs"] button[type=submit]||.gbtn-save', act: 'click', hold: true, title: 'บันทึก', text: 'บันทึกแล้วสถานะเรื่องเปลี่ยนเป็นตรวจรับแล้ว' },
      { sel: '.btn-bundle', mark: 'opt', title: 'พิมพ์ใบตรวจรับ', text: 'พิมพ์ชุดเอกสารอีกครั้ง วันที่และเลขใบส่งของขึ้นในใบตรวจรับแล้ว' },
      { sel: 'a.ns-btn[href$="/to-register"]', act: 'click', title: 'นำของเข้าทะเบียน', text: 'ไม่ต้องพิมพ์รายการใหม่ ระบบดึงจากเรื่องนี้ให้' }
    ])).concat(on('^/procurement/\\d+/to-register(\\?(?!.*imported)|$)', ONE + '/to-register', [
      { sel: 'form[action$="/to-register"] table', mark: 'req', title: 'วัสดุ หรือ ครุภัณฑ์',
        text: 'ใช้แล้วหมดไปเป็น <b>วัสดุ</b> ของคงทนที่ราคาต่อหน่วยถึงเกณฑ์เป็น <b>ครุภัณฑ์</b> ระบบเลือกให้จากราคาแล้ว ตรวจอีกรอบ งานจ้างที่ไม่มีของเลือก "ไม่นำเข้า"' },
      { sel: 'form[action$="/to-register"] button[type=submit]', act: 'click', title: 'นำเข้าทะเบียน', text: 'กดครั้งเดียว ระบบจำไว้ว่านำเข้าแล้ว ไม่ลงซ้ำ' }
    ])).concat(on('^/procurement/\\d+/to-register\\?.*imported', ONE + '/to-register', [
      { sel: '[role=status]:has(a[href="/materials"],a[href="/assets"])', mark: 'see', title: 'เข้าทะเบียนแล้ว 🎉',
        text: 'กดดูบัญชีวัสดุหรือทะเบียนครุภัณฑ์ได้จากตรงนี้ เมื่อครูมาขอของ ทำทัวร์ <b>เบิกวัสดุ</b> ต่อ' }
    ])) });

  // ---------- 3. เบิกวัสดุ ----------
  add('proc_issue', { n: 3, icon: '🧾', mins: 3, title: 'เบิกวัสดุให้ครู',
    desc: 'ทำใบเบิก ตัดยอดคงเหลือ แล้วพิมพ์',
    steps: on('^/requisitions(\\?|$)', '/requisitions', [
      { sel: 'a.btn[href="/requisitions/new"]', act: 'click', title: 'สร้างใบเบิกใหม่', text: 'ใบเบิก 1 ใบ มีวัสดุได้หลายรายการ' }
    ]).concat(on('^/requisitions/new', '/requisitions/new', [
      { sel: '[name=req_no]', up: '.row > div', mark: 'req', title: 'เลขที่ใบเบิก', text: 'ระบบรันเลขถัดไปให้แล้ว' },
      { sel: '[name=requester]', act: 'fill', title: 'ผู้ขอเบิก', text: 'ครูที่มาขอของ ชื่อนี้ขึ้นในบัญชีวัสดุด้วย', link: people('กลับไปทำใบเบิกต่อ') },
      { sel: '[name=department]', mark: 'opt', title: 'ฝ่ายหรืองาน', text: 'ฝ่ายของผู้เบิก' },
      { sel: '[name=purpose]', mark: 'opt', title: 'ใช้ทำอะไร', text: 'เช่น "งานธุรการประจำเดือน"' },
      { sel: '.req-proj', mark: 'opt', title: 'ดึงจากโครงการ', text: 'เลือกโครงการ ระบบเติมวัสดุที่ซื้อในโครงการนั้นให้ ไม่ต้องพิมพ์ทีละรายการ' },
      { sel: '#itemtbl', act: 'fill', pick: '[name=item_name]', title: 'วัสดุที่เบิก', text: 'พิมพ์ชื่อแล้ว <b>เลือกจากรายการที่ขึ้นมา</b> จึงจะตัดยอดได้ จากนั้นใส่จำนวน ช่องคงเหลือบอกว่ามีพอไหม' },
      { sel: 'form[action="/requisitions/new"] button[type=submit]', act: 'click', title: 'บันทึกใบเบิก', text: 'ขั้นนี้ยังไม่ตัดยอดในบัญชีวัสดุ' }
    ])).concat(on('^/requisitions/\\d+', '/requisitions/{rqid}', [
      { sel: '#rqView', mark: 'see', title: 'ตรวจรายการ', text: 'ถ้าขึ้นว่า "ไม่พอ" หรือ "ไม่ผูกกับคลัง" กด <b>แก้ไขรายการ</b> ก่อน' },
      { sel: 'form[action$="/issue"] button', act: 'click', hold: true, title: 'ยืนยันจ่ายวัสดุ', text: 'กดเมื่อให้ของครูแล้ว ยอดคงเหลือในบัญชีวัสดุถูกตัดตอนนี้' },
      { sel: 'a[href$="/print"]', mark: 'see', title: 'พิมพ์ใบเบิก 🎉', text: 'ให้ผู้เบิกและผู้จ่ายลงชื่อ แล้วเก็บเข้าแฟ้ม' }
    ])) });

  // ---------- 4. เพิ่มครุภัณฑ์ ----------
  add('proc_asset', { n: 4, icon: '🖥️', mins: 5, title: 'เพิ่มครุภัณฑ์เข้าทะเบียน',
    desc: 'ของเดิมที่มีอยู่ หรือของที่ได้รับบริจาค',
    steps: on('^/assets(\\?|$)', '/assets', [
      { sel: 'a[href="/assets/import"]', mark: 'opt', title: 'มีทะเบียนใน Excel อยู่แล้ว', text: 'นำเข้าทั้งไฟล์ได้ที่ปุ่มนี้ ไม่ต้องพิมพ์ทีละชิ้น ถ้าไม่มี กด "ถัดไป"' },
      { sel: 'a.ah-add', act: 'click', title: 'เพิ่มครุภัณฑ์', text: 'ใช้กับของเดิมหรือของบริจาค ของที่ซื้อผ่านระบบ นำเข้าได้จากเรื่องจัดซื้อ' }
    ]).concat(on('^/assets/new', '/assets/new', [
      { sel: '#asset-name', act: 'fill', title: 'ชื่อครุภัณฑ์', text: 'เช่น เครื่องคอมพิวเตอร์โน้ตบุ๊ก' },
      { sel: '.an-modes', mark: 'req', title: 'เลขครุภัณฑ์', text: 'ของที่มีเลขติดอยู่แล้ว เลือก <b>ใช้เลขตามทะเบียนเดิม</b> ของใหม่ให้ระบบออกเลข' },
      { sel: '#number-settings:not([hidden])||#number-manual:not([hidden])', mark: 'req', title: 'ใส่หรือเลือกรหัส',
        text: 'ถ้าใช้เลขเดิม พิมพ์เลขนั้น ถ้าให้ระบบออกเลข ค้นหาชนิดของ กดเลือก 1 รายการ แล้วดูเลขที่จะได้ด้านล่าง' },
      { sel: '#af-category', mark: 'req', title: 'ประเภทครุภัณฑ์', text: 'ระบบใช้ตั้งอายุการใช้งานและคิดค่าเสื่อมให้' },
      { sel: '#af-brand_model', mark: 'opt', title: 'ยี่ห้อและรุ่น', text: 'ช่วยให้หาของเจอตอนตรวจนับ' },
      { sel: '#awNext', act: 'click', title: 'ไปหน้าราคา', text: 'ถ้าปุ่มไม่พาไปต่อ ดูข้อความสีแดงว่าช่องไหนยังไม่ครบ' },
      { wait: true, sel: '#af-acquired_date', mark: 'req', title: 'วันที่ได้มา', text: 'วันที่ตรวจรับหรือรับบริจาค ใช้เริ่มนับค่าเสื่อม' },
      { sel: '#af-cost', mark: 'req', title: 'ราคาต่อหน่วย', text: 'ราคาต่อ 1 ชิ้น ของบริจาคใส่ราคาประเมิน' },
      { sel: '#af-quantity', mark: 'req', title: 'จำนวน', text: 'ควรลง 1 ชิ้นต่อ 1 เลข มีหลายชิ้นให้เพิ่มทีละชิ้น' },
      { sel: '#af-acquire_method', mark: 'opt', title: 'วิธีได้มา', text: 'ซื้อ รับบริจาค หรือได้รับจัดสรร' },
      { sel: '[data-dep-fields]', mark: 'opt', title: 'ค่าเสื่อม', text: 'ระบบใส่อายุการใช้งานตามประเภทให้แล้ว แก้ได้' },
      { sel: '#awNext', act: 'click', title: 'ไปหน้าสถานที่', text: 'กดเมื่อราคาถูกต้องแล้ว' },
      { wait: true, sel: '#af-location', mark: 'req', title: 'สถานที่ใช้งาน', text: 'เช่น ห้องคอมพิวเตอร์ อาคาร 1 ใช้เดินตรวจนับประจำปี' },
      { sel: '#af-custodian', mark: 'opt', title: 'ผู้รับผิดชอบ', text: 'คนดูแลของชิ้นนี้' },
      { sel: '#awNext', act: 'click', title: 'ไปหน้าตรวจสอบ', text: 'เหลืออีกหน้าเดียว' },
      { wait: true, sel: '#awReview', mark: 'see', title: 'ตรวจข้อมูล', text: 'ถ้าผิด กด "ย้อนกลับ" ในหน้านี้เพื่อแก้' },
      { sel: '#assetWorkflow button[type=submit]', act: 'click', title: 'บันทึก', text: 'ของเข้าทะเบียนทันที' }
    ])).concat(on('^/assets(\\?|$)', '/assets', [
      { sel: '.ah-filter', mark: 'see', title: 'อยู่ในทะเบียนแล้ว 🎉', text: 'ค้นหาด้วยเลขหรือชื่อ แล้วเปิดดูค่าเสื่อม แก้ไข ย้ายสถานที่ หรือเปลี่ยนสถานะได้' }
    ])) });

  // ---------- 5. ตรวจสอบพัสดุประจำปี ----------
  add('proc_audit', { n: 5, icon: '🔍', mins: 5, title: 'ตรวจสอบพัสดุประจำปี',
    desc: 'ทำทุกเดือนตุลาคม บันทึกสภาพ แล้วออกเอกสารทั้งชุด',
    steps: on('^/assets/check(\\?|$)', '/assets/check', [
      { sel: '.ck-list:has(.ck-row)', mark: 'req', empty: { text: 'ยังไม่มีครุภัณฑ์ในทะเบียน เพิ่มครุภัณฑ์ก่อน แล้วค่อยตรวจสอบประจำปี', tour: 'proc_asset', btn: 'พาเพิ่มครุภัณฑ์' },
        title: 'สภาพของแต่ละชิ้น', text: 'เดินตรวจของจริง แล้วเลือกสภาพที่พบ เรียงตามห้องให้แล้ว ชิ้นที่ยังใช้ได้ไม่ต้องแตะ' },
      { sel: '.ck-foot button', act: 'click', title: 'บันทึกผลตรวจ', text: 'ระบบเปลี่ยนสถานะในทะเบียนครุภัณฑ์ให้ ทำต่อวันอื่นได้' },
      { sel: '.ck-head', mark: 'see', jump: true, title: 'ตรวจครบแล้ว', text: 'กด "ถัดไป" เพื่อออกเอกสารประจำปี' }
    ]).concat(on('^/assets/audit(\\?|$)', '/assets/audit', [
      { sel: '[name=year]', up: '.row', mark: 'req', title: 'ปีงบและวันที่', text: 'แต่งตั้งก่อนสิ้นเดือนกันยายน เริ่มตรวจวันเปิดทำการแรกของเดือนตุลาคม และรายงานผลภายใน 30 วันทำการ' },
      { sel: '[name=memo_no]', up: '.row', mark: 'req', title: 'เลขที่เอกสาร', text: 'ระบบเสนอเลขถัดไปให้ เว้นว่างได้ เอกสารจะเว้นที่ให้เขียน' },
      { sel: '.card:has([name=recv_ok])', mark: 'req', title: 'ผลการตรวจสอบ', text: 'เลือกตามที่ตรวจพบ จำนวนชำรุดเว้นว่างได้ ระบบนับจากที่บันทึกไว้เมื่อครู่' },
      { sel: '#cmtCard', mark: 'req', title: 'คณะกรรมการตรวจสอบ', text: 'ต้องไม่ใช่เจ้าหน้าที่พัสดุ โรงเรียนเล็กติ๊กตั้งคนเดียวได้ ระบบจำชื่อไว้ใช้ปีหน้า', link: people('กลับไปทำต่อ') },
      { sel: '.card:has([name=area_no])', mark: 'opt', title: 'หนังสือแจ้งเขตและ สตง.', text: 'กรอกหลังตรวจเสร็จ กลับมาออกทีหลังได้' },
      { sel: '.card:has(button[formaction="/assets/audit"])', mark: 'see', title: 'ออกเอกสาร 🎉',
        text: 'ก่อนตรวจ ออก <b>ชุดเอกสารหลัก</b> และ <b>กระดาษทำการ</b> ตรวจเสร็จออกอีก 2 ปุ่มที่เหลือ ถ้ามีของต้องจำหน่าย ทำทัวร์ <b>จำหน่ายพัสดุ</b> ต่อ' }
    ])) });

  // ---------- 6. จำหน่ายพัสดุ ----------
  add('proc_dispose', { n: 6, icon: '♻️', mins: 6, title: 'จำหน่ายพัสดุชำรุด',
    desc: 'สอบข้อเท็จจริง ขออนุมัติ ขายหรือทำลาย แล้วตัดออกจากทะเบียน',
    steps: on('^/assets/disposal(\\?|$)', '/assets/disposal', [
      { sel: '.table-wrap:has(.pick)', mark: 'req', empty: { text: 'ยังไม่มีครุภัณฑ์ที่ชำรุดหรือเสื่อมสภาพ ต้องบันทึกผลตรวจสอบประจำปีก่อน', tour: 'proc_audit', btn: 'พาตรวจสอบประจำปี' },
        title: 'เลือกของที่จะจำหน่าย', text: 'ติ๊กช่องหน้ารายการ รวมหลายชิ้นในเรื่องเดียวได้' },
      { sel: 'form[action="/assets/disposal"] button[type=submit]', act: 'click', title: 'เปิดสำนวน', text: 'ของยังอยู่ในทะเบียน จนกว่าจะลงจ่ายในขั้นสุดท้าย' }
    ]).concat(on('^/assets/disposal/\\d+', '/assets/disposal/{dpid}', [
      { sel: '[data-tab=items]', act: 'click', title: 'เริ่มที่แท็บนี้', text: 'ทำตามแท็บจากซ้ายไปขวา ทิ้งไว้แล้วกลับมาทำต่อได้' },
      { wait: true, sel: '.it-tbl', mark: 'req', title: 'วิธีจำหน่ายและสาเหตุ', text: 'เลือกขาย ทำลาย หรือจำหน่ายเป็นสูญ แล้วใส่สาเหตุ ส่วนราคาขายใส่หลังขายจริง' },
      { sel: '[data-pane=items] .dp-note', mark: 'see', title: 'วงเงิน', text: 'ถ้าขึ้นตัวแดง แปลว่าเกินวงเงิน ต้องขายทอดตลาด หรือเกินอำนาจ ผอ.' },
      { sel: '[data-tab=fact]', act: 'click', title: 'แท็บสอบหาข้อเท็จจริง', text: 'ขั้นแรกตามระเบียบ' },
      { wait: true, sel: '[name=fact_memo_no]', up: '.row', mark: 'req', title: 'เลขและวันที่แต่งตั้ง', text: 'บันทึกขอแต่งตั้งและคำสั่ง ระบบเสนอเลขถัดไปให้' },
      { sel: '[data-pane=fact] .card:has([name^=fact_n])||[data-pane=fact] .card:nth-of-type(2)', mark: 'req', title: 'คณะกรรมการสอบข้อเท็จจริง', text: 'ปกติตั้ง 3 คน' },
      { sel: '[data-pane=fact] .dp-docs', mark: 'see', title: 'พิมพ์เอกสารขั้นนี้', text: 'ระบบบันทึกให้ก่อนออกเอกสาร สอบเสร็จแล้วกลับมาเติมผล' },
      { sel: '[data-tab=approve]', act: 'click', title: 'แท็บขออนุมัติจำหน่าย', text: 'ทำหลังได้ผลสอบข้อเท็จจริง' },
      { wait: true, sel: '[name=req_memo_no]', up: '.row', mark: 'req', title: 'บันทึกขอจำหน่ายและคำสั่ง', text: 'หลัง ผอ. สั่งการ ต้องจำหน่ายให้เสร็จภายใน 60 วัน ระบบนับและเตือนให้' },
      { sel: '.dp-tabs', mark: 'see', title: 'แท็บขั้นที่ 3', text: 'เลือกแท็บให้ตรงกับวิธี ขาย ทำลาย หรือจำหน่ายเป็นสูญ กรอกแล้วพิมพ์เอกสารในแท็บนั้น' },
      { sel: '[data-tab=close]', act: 'click', title: 'แท็บลงจ่ายและรายงาน', text: 'ทำเมื่อขายหรือทำลายเสร็จจริงแล้ว' },
      { wait: true, sel: '[data-pane=close] .card', mark: 'see', title: 'ตัดออกจากทะเบียน 🎉', text: 'อย่าลงจ่ายก่อนขายหรือทำลายเสร็จ ลงจ่ายแล้วต้องรายงานเขตและ สตง. ภายใน 30 วัน หนังสืออยู่ในแท็บนี้' }
    ])) });

  // ---------- 7. e-GP ----------
  add('proc_egp', { n: 7, icon: '📋', mins: 4, title: 'กรอก e-GP แบบไม่ต้องพิมพ์',
    desc: 'คัดลอกจากเรื่องจัดซื้อไปวางทีละช่อง',
    steps: on(LIST, '/procurement', [
      { sel: PICK, act: 'click', empty: NOITEM, title: 'เปิดเรื่องที่จะลง e-GP', text: 'หาเรื่องในรายการ แล้วกด <b>เปิดเรื่อง</b>' }
    ]).concat(on(ITEM, ONE, [
      { sel: 'a.ns-btn[href$="/egp"]||a[href$="/egp"]', act: 'click', title: 'ช่วยกรอก e-GP', text: 'เปิดคู่กับเว็บ e-GP ได้ ระบบนี้ไม่ได้ส่งข้อมูลไปที่ e-GP' }
    ])).concat(on('^/procurement/\\d+/egp', ONE + '/egp', [
      { sel: '.card:has(#g_subject)', mark: 'see', title: 'จัดทำโครงการ', text: 'กด <b>คัดลอก</b> แล้วไปวางใน e-GP ช่องที่เขียนว่า "เลือก" ให้เลือกในเว็บเอง' },
      { sel: '.card:has(#b1)', mark: 'see', title: 'รายงานขอซื้อขอจ้าง', text: 'รหัส B1 ถึง B8 เรียงตามหน้า e-GP' },
      { sel: '.card:has(#v_name)', mark: 'see', title: 'ผู้ค้า', text: 'ชื่อกับนามสกุลแยกช่องให้แล้ว ถ้าเลขผู้เสียภาษีว่าง ไปเติมที่ข้อมูลร้านค้า' },
      { sel: '.card:has(#ins1)', mark: 'see', title: 'ผู้ตรวจรับ', text: 'e-GP ค้นด้วยชื่อกับนามสกุลแยกกัน คัดลอกทีละช่อง' },
      { sel: '.card:has(#d3n)', mark: 'see', title: 'เลขที่และวันที่ 🎉', text: 'ปุ่มคัดลอกวันที่ให้ตัวเลขล้วน วางแล้ว e-GP เติมเครื่องหมายเอง ช่องที่เป็นขีดคือยังไม่ได้กรอกในเรื่อง' }
    ])) });
})();
