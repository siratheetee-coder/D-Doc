/* ทัวร์งานธุรการ แยกตามเรื่องที่จะทำ ตัวเล่นอยู่ที่ static/tour.js
   รับหนังสือทำได้ 3 ทาง (ไฟล์ / ลิงก์ AMSS / กรอกเอง) ขั้นของทางที่ไม่ได้เลือกใช้ unless + skip ข้ามให้ */
(function () {
  var T = window.DDOC_TOURS = window.DDOC_TOURS || {};
  function on(page, go, steps) {
    return steps.map(function (s) { return Object.assign({ page: page, go: go }, s); });
  }
  function add(id, o) { T[id] = Object.assign({ mod: 'admin' }, o); }
  function staff(back) {
    return { share: ['procurement', 'finance', 'hr'], text: 'หากไม่มีชื่อครู โปรดกดที่นี่', href: '/masters', back: back,
      other: 'ถ้าไม่มีชื่อครู แจ้งผู้ดูแลระบบของโรงเรียนเพิ่มบุคลากรให้ก่อน' };
  }

  // ---------- 1. รับหนังสือและส่งเวียน ----------
  var IN = '^/admin/incoming(\\?|$)', UP = '#panel-up[hidden]', LK = '#panel-link[hidden]', MN = '#panel-manual[hidden]';
  add('adm_in', { n: 1, icon: '📥', mins: 5, title: 'รับหนังสือและส่งเวียน',
    desc: 'ลงรับ เสนอ ผอ. แล้วเวียนให้ครู',
    steps: on(IN, '/admin/incoming', [
      { sel: '.ad-new > summary', act: 'click', title: 'รับหนังสือใหม่', text: 'เริ่มที่ปุ่มนี้ทุกครั้งที่มีหนังสือเข้ามา' },
      { sel: '.ad-new .ad-pop', act: 'click', title: 'เลือกวิธีรับหนังสือ',
        text: 'มีไฟล์หรือรูปถ่ายเลือก <b>อัปโหลดไฟล์</b> มีลิงก์จากเขตเลือก <b>วางลิงก์ AMSS</b> มีแต่กระดาษเลือก <b>กรอกข้อมูลเอง</b>' },
      { skip: true, unless: UP, sel: '#panel-up [type=file]', act: 'fill', title: 'เลือกไฟล์หนังสือ', text: 'ใช้ได้ทั้ง PDF, Word และรูปถ่าย' },
      { skip: true, unless: UP, sel: '#panel-up form', act: 'click', title: 'ให้ระบบอ่านไฟล์',
        text: 'กด <b>ระบบอ่านไฟล์เอง</b> หรือ <b>อ่านด้วย AI</b> ถ้าเป็นไฟล์สแกนหรือรูปถ่ายให้ใช้ AI' },
      { skip: true, unless: LK, sel: '#panel-link [name=url]', act: 'fill', title: 'วางลิงก์', text: 'คัดลอกลิงก์ไฟล์จากระบบ AMSS มาวาง' },
      { skip: true, unless: LK, sel: '#panel-link button[type=submit]', act: 'click', title: 'ดึงไฟล์', text: 'ถ้าลิงก์ต้องล็อกอินก่อน ให้ดาวน์โหลดไฟล์แล้วใช้วิธีอัปโหลดแทน' },
      { skip: true, unless: MN, sel: '#panel-manual .ad-4', mark: 'req', title: 'เลขรับและวันที่', text: 'ระบบใส่เลขรับถัดไปและวันนี้ให้แล้ว กรอกที่หนังสือกับวันที่จากหัวกระดาษ' },
      { skip: true, unless: MN, sel: '#panel-manual [name=from_org]', mark: 'req', title: 'จากหน่วยงานไหน', text: 'เช่น สำนักงานเขตพื้นที่การศึกษา' },
      { skip: true, unless: MN, sel: '#panel-manual [name=subject]', act: 'fill', title: 'เรื่อง', text: 'พิมพ์ตามหัวหนังสือ' },
      { skip: true, unless: MN, sel: '#panel-manual button[type=submit]', act: 'click', title: 'เพิ่มลงทะเบียน', text: 'เลขรับเรียงต่อกันทั้งปี ระบบกันเลขซ้ำให้' }
    ]).concat(on('^/admin/incoming/(upload|fetch)', '/admin/incoming', [
      { skip: true, sel: 'form[action="/admin/incoming"]', mark: 'req', title: 'ตรวจข้อมูลที่ระบบอ่านได้',
        text: 'เทียบกับไฟล์ก่อนบันทึก โดยเฉพาะ <b>ที่หนังสือ</b> และ <b>วันที่</b> ช่องไหนอ่านไม่ได้ให้พิมพ์เพิ่ม' },
      { skip: true, sel: 'form[action="/admin/incoming"] [name=subject]', act: 'fill', title: 'เรื่อง', text: 'ต้องมีเรื่องจึงบันทึกได้ ถ้าระบบอ่านมาให้แล้ว ตรวจให้ตรงกับหนังสือ' },
      { skip: true, sel: 'form[action="/admin/incoming"] button[type=submit]:not(.xs)', act: 'click', title: 'เพิ่มลงทะเบียน', text: 'ไฟล์แนบเก็บไว้กับหนังสือให้เอง' }
    ])).concat(on(IN, '/admin/incoming', [
      { wait: true, sel: '#adList .ad-card .act > a.btn', act: 'click', title: 'เปิดหนังสือที่เพิ่งรับ', text: 'ฉบับล่าสุดอยู่บนสุด กดเพื่อส่งเวียน' }
    ])).concat(on('^/admin/incoming/\\d+', '/admin/incoming/{lid}', [
      { sel: '.dt-steps', mark: 'see', title: 'หนังสืออยู่ขั้นไหน', text: 'หนังสือเดินตามแถบนี้: ลงรับ เสนอ ผอ. เวียน แล้วครูรับทราบ' },
      { sel: '.dt-note', mark: 'opt', title: 'ข้อเสนอถึง ผอ.', text: 'กดข้อความสำเร็จ ระบบใส่ลงในช่องให้ หรือพิมพ์เองก็ได้' },
      { sel: '.ap2-pick', mark: 'req', title: 'เลือกผู้รับ', text: 'ติ๊กครูที่เกี่ยวข้อง หรือกด <b>เลือกทุกคน</b> ถ้าไม่แน่ใจ เสนอไปก่อนได้ ผอ. เลือกเพิ่มเองได้',
        link: staff('กลับไปส่งเวียนต่อ') },
      { sel: '.ap2-row.on .ap2-mode', mark: 'opt', title: 'รับทราบ หรือรายงานผล',
        text: 'แจ้งให้รู้เฉยๆ ใช้ <b>รับทราบ</b> ถ้าต้องทำงานส่ง เลือก <b>รายงานผล</b> คนนั้นต้องมีบัญชีครู' },
      { unless: '.ap2-task[hidden]', sel: '.ap2-task', mark: 'req', title: 'งานและกำหนดส่ง', text: 'บอกสิ่งที่ต้องทำและวันส่ง ครูเห็นข้อความนี้ในหนังสือ' },
      { sel: '.dt-acts:has([value=director])', act: 'click', title: 'เสนอ ผอ. สั่งการ',
        text: 'ปกติกด <b>เสนอ ผอ. สั่งการ</b> เรื่องทั่วไปที่ไม่ต้องผ่าน ผอ. กดเวียนได้เลย ครูจะได้รับแจ้งทันที' },
      { wait: true, sel: 'body:not(:has([name=action][value=director])) .dt-steps', mark: 'see', title: 'ส่งแล้ว 🎉',
        text: 'ถ้าเสนอ ผอ. หนังสือจะอยู่ในกล่องรออนุมัติของ ผอ. พอสั่งการแล้วระบบเวียนให้ครูเอง<br>ดูว่าใครรับทราบแล้วได้ที่เมนู <b>ติดตามหนังสือและงาน</b>' }
    ])) });

  // ---------- 2. ติดตามหนังสือ ----------
  add('adm_follow', { n: 2, icon: '👀', mins: 3, title: 'ติดตามการรับทราบและงาน',
    desc: 'ใครยังไม่อ่าน ใครยังไม่ส่งงาน แล้วส่งเตือน',
    steps: on('^/admin/incoming-tracking', '/admin/incoming-tracking', [
      { sel: '.tk-row .tk-bar', mark: 'see', title: 'ดูความคืบหน้า',
        empty: { text: 'ยังไม่มีหนังสือที่เวียนแล้ว ต้องรับหนังสือและส่งเวียนก่อน จึงจะมีให้ติดตาม', tour: 'adm_in', btn: 'พาไปรับหนังสือ' },
        text: 'แถบแรกคือรับทราบแล้วกี่คน แถบที่สองคืองานเสร็จกี่งาน รับทราบแล้วไม่ได้แปลว่างานเสร็จ' },
      { sel: '.tk-stats', mark: 'see', title: 'กรองเรื่องที่ค้าง', text: 'กดการ์ดเพื่อดูเฉพาะเรื่องที่ยังมีคนไม่รับทราบ รอตรวจ หรือเกินกำหนด' },
      { sel: '.tk-row .tk-act a.btn', act: 'click', title: 'เปิดดูรายคน', text: 'ดูว่าใครรับทราบแล้วบ้าง' }
    ]).concat(on('^/admin/incoming/\\d+', '/admin/incoming/{lid}', [
      { sel: 'form[action$="/remind"] button', mark: 'see', title: 'ส่งอีเมลเตือน', text: 'กดครั้งเดียว เตือนเฉพาะคนที่ยังไม่รับทราบและมีอีเมล' },
      { sel: '#recipients table', mark: 'see', title: 'บันทึกรับทราบแทน', text: 'ครูที่ไม่มีบัญชีให้เซ็นในกระดาษ แล้วกดปุ่มท้ายชื่อ ระบบบันทึกว่าใครกดแทน' },
      { sel: '#work-results', mark: 'see', title: 'ตรวจรายงานที่ครูส่ง', text: 'รายงานของแต่ละคนอยู่ตรงนี้ ผู้มีสิทธิ์ตรวจกดเสร็จสิ้น หรือส่งกลับให้แก้ได้' },
      { sel: '#recipients details > summary', mark: 'see', title: 'เวียนเพิ่ม 🎉', text: 'ลืมใครไว้ กดตรงนี้เพื่อส่งเพิ่ม คนเดิมไม่ได้รับซ้ำ' }
    ])) });

  // ขั้นท้ายที่ใช้เหมือนกัน: ส่ง ผอ. (ขึ้นเมื่อโรงเรียนเปิดใช้) แล้วพิมพ์
  function finish(kind, id, word) {
    return on('^/admin/' + kind + '/\\d+', '/admin/' + kind + '/{' + id + '}', [
      { sel: '#approval .apb-f', mark: 'opt', title: 'ส่ง ผอ. อนุมัติ', text: 'กดส่งในระบบได้เลย ผอ. อนุมัติแล้วเอกสารมีลายเซ็น ถ้าเซ็นบนกระดาษ ข้ามขั้นนี้ได้' },
      { sel: 'a.btn[href$="/generate"]', mark: 'see', title: 'ดาวน์โหลด Word 🎉', text: word }
    ]);
  }

  // ---------- 3. หนังสือส่ง ----------
  var LT = '#lwForm ';
  add('adm_out', { n: 3, icon: '📤', mins: 4, title: 'ออกหนังสือราชการ',
    desc: 'พิมพ์หรือให้ AI ร่าง ระบบออกเลขและไฟล์ Word',
    steps: on('^/admin/letters(\\?|$)', '/admin/letters', [
      { sel: '#presetSel', mark: 'opt', title: 'แม่แบบสำเร็จ', text: 'เลือกเรื่องที่ใกล้เคียง ระบบใส่ข้อความตั้งต้นให้ แล้วแก้เฉพาะรายละเอียด' },
      { sel: '#aiOpen', mark: 'opt', title: 'ให้ AI ช่วยร่าง', text: 'กดแล้วบอกเรื่องกับประเด็นสำคัญ ตรวจแก้ก่อนใช้ทุกครั้ง' },
      { sel: LT + '[name=doc_no]', mark: 'opt', title: 'เลขที่หนังสือ', text: 'ระบบใส่เลขถัดไปให้ ใช้ชุดเดียวกับทะเบียนหนังสือส่ง',
        link: { owner: true, text: 'หากยังไม่มีรหัสโรงเรียนหน้าเลข โปรดกดที่นี่', href: '/settings', back: 'กลับไปออกหนังสือต่อ', other: 'ถ้าหน้าเลขยังไม่มีรหัสโรงเรียน แจ้งไอดีหลักตั้งที่หน้าตั้งค่าโรงเรียน' } },
      { sel: LT + '[name=subject]', act: 'fill', title: 'เรื่อง', text: 'เช่น ขอเชิญประชุมผู้ปกครอง' },
      { sel: LT + '[name=to]', act: 'fill', title: 'เรียน', text: 'ใส่ตำแหน่งผู้รับ เช่น นายอำเภอเมือง' },
      { sel: LT + '[name=body]', mark: 'req', title: 'เนื้อความ', text: 'เว้นบรรทัดว่าง 1 บรรทัดเมื่อขึ้นย่อหน้าใหม่' },
      { sel: LT + '[name=signer_name]', mark: 'opt', title: 'ผู้ลงนาม', text: 'ระบบใส่ชื่อ ผอ. ให้ ถ้ารักษาการแทนให้แก้ชื่อและตำแหน่ง' },
      { sel: '#lwPaper', mark: 'see', title: 'ดูหน้าตาหนังสือ', text: 'เปลี่ยนตามที่พิมพ์ทันที ตรวจตรงนี้ก่อนออกเลข' },
      { sel: LT + 'button[type=submit]', act: 'click', title: 'ยืนยันออกเลข', text: 'กดแล้วใช้เลขจริง ถ้ายังไม่เสร็จให้กด <b>บันทึกร่าง</b> แทน' }
    ]).concat(finish('letters', 'did', 'หนังสือลงทะเบียนส่งให้แล้ว ไม่ต้องลงซ้ำ<br>หนังสือที่ทำจากที่อื่น ลงได้ที่เมนู <b>ทะเบียนหนังสือส่ง</b> ปุ่ม "ส่งหนังสือใหม่"')) });

  // ---------- 4-5. บันทึกข้อความ / คำสั่ง ----------
  function doc(id, o, kind, name, mid) {
    var f = 'form[action="/admin/' + kind + '"] ';
    add(id, Object.assign({
      steps: on('^/admin/' + kind + '(\\?|$)', '/admin/' + kind, [
        { sel: '.ad-head .r a[href$="/new"]', act: 'click', title: 'ออก' + name + 'ใหม่', text: 'รายการด้านล่างรวมเลขที่งานอื่นออกด้วย เลขจึงไม่ชนกัน' }
      ]).concat(on('^/admin/' + kind + '/new', '/admin/' + kind + '/new', [
        { sel: 'form[action$="/upload"]', mark: 'opt', title: 'มีไฟล์อยู่แล้ว', text: 'อัปโหลดตรงนี้ ระบบอ่านเลข วันที่ และเรื่องให้ ถ้าจะพิมพ์ใหม่ กด "ถัดไป"' },
        { sel: '#ai_subject', up: '.tipbox', mark: 'opt', title: 'ให้ AI ช่วยเขียน', text: 'บอกเรื่องและประเด็นสำคัญ แล้วตรวจแก้ก่อนบันทึก' },
        { sel: f + '[name=date]', mark: 'req', title: 'วันที่', text: 'พิมพ์ 15082569 ได้ ระบบเติม / ให้ เลขที่ด้านซ้ายระบบใส่ให้แล้ว' }
      ]).concat(on('^/admin/' + kind + '/new', '/admin/' + kind + '/new', mid(f)), on('^/admin/' + kind + '/new', '/admin/' + kind + '/new', [
        { sel: f + 'button.btn[type=submit]', act: 'click', title: 'บันทึกและออกเลข', text: 'บันทึกแล้วยังแก้ข้อความได้' }
      ])), finish(kind, 'did', 'ตรวจแล้วพิมพ์ให้ลงนาม ครั้งหน้าค้นหาจากหน้ารายการได้เลย'))
    }, o));
  }
  doc('adm_memo', { n: 4, icon: '📝', mins: 3, title: 'ออกบันทึกข้อความ', desc: 'เสนอเรื่องภายในโรงเรียน พร้อมเลขที่' }, 'memos', 'บันทึก', function (f) {
    return [
      { sel: f + '[name=to_person]', act: 'fill', title: 'เรียน', text: 'ส่วนใหญ่คือ ผู้อำนวยการโรงเรียน' },
      { sel: f + '[name=subject]', act: 'fill', title: 'เรื่อง', text: 'เช่น ขออนุมัติจัดกิจกรรมวันแม่' },
      { sel: f + '[name=body]', mark: 'req', title: 'เนื้อหา', text: 'เว้นบรรทัดเมื่อขึ้นย่อหน้าใหม่' },
      { sel: f + '[name=signer_name]', mark: 'opt', title: 'ผู้ลงนาม', text: 'ระบบใส่ชื่อ ผอ. ไว้ให้ ถ้าคนเสนอเรื่องเป็นคนลงนาม ให้เปลี่ยนชื่อและตำแหน่ง' }
    ];
  });
  doc('adm_order', { n: 5, icon: '📋', mins: 3, title: 'ออกคำสั่งโรงเรียน', desc: 'แต่งตั้งกรรมการ มอบหมายงาน พร้อมเลขคำสั่ง' }, 'orders', 'คำสั่ง', function (f) {
    return [
      { sel: f + '[name=subject]', act: 'fill', title: 'เรื่อง', text: 'เช่น แต่งตั้งคณะกรรมการจัดงานกีฬาสี' },
      { sel: f + '[name=body]', mark: 'req', title: 'เนื้อหาคำสั่ง', text: 'ใส่เหตุผล รายชื่อผู้ได้รับแต่งตั้ง และหน้าที่ของแต่ละคน' }
    ];
  });

  // ---------- 6. เกียรติบัตร ----------
  add('adm_cert', { n: 6, icon: '🏅', mins: 4, title: 'ทำเกียรติบัตร',
    desc: 'ใส่ชื่อครั้งเดียว ได้ PDF ครบทุกคน',
    steps: on('^/admin/certificates', '/admin/certificates', [
      { sel: '[data-bgtab=tpl]', act: 'click', title: 'เลือกแม่แบบสำเร็จ', text: 'มีรูปพื้นหลังของโรงเรียนเอง อัปโหลดที่แท็บข้างๆ ได้ ครั้งนี้ลองใช้แม่แบบก่อน' },
      { sel: '#tplStyles', mark: 'opt', title: 'เลือกสี', text: 'ทอง น้ำเงิน หรือเขียว' },
      { sel: '#tplAct', act: 'fill', title: 'ชื่อกิจกรรมหรือรางวัล', text: 'เช่น ได้รับรางวัลชนะเลิศการแข่งขันกีฬาสี' },
      { sel: '[onclick="makeTemplate(this)"]', act: 'click', title: 'สร้างพื้นหลัง', text: 'รอสักครู่ ตัวอย่างจะขึ้นมา' },
      { sel: '#imgBox', mark: 'see', title: 'จัดตำแหน่งชื่อ', text: 'ลากชื่อไปวางตรงที่ต้องการ คลิกที่ชื่อเพื่อเปลี่ยนขนาดและสี' },
      { sel: '#cert_no_on', up: 'label', mark: 'opt', title: 'ใส่เลขที่เกียรติบัตร', text: 'ติ๊กแล้วระบบรันเลขต่อเนื่องให้ทั้งปี' },
      { sel: '#names', up: '#st3', mark: 'req', title: 'ใส่รายชื่อ', text: 'วางชื่อบรรทัดละ 1 คน หรือกด <b>ดึงจากทะเบียนนักเรียน</b> หรือ <b>จาก Excel</b>' },
      { sel: '#genBtn', act: 'click', title: 'ตรวจก่อนส่งออก', text: 'ระบบเตือนถ้ามีชื่อยาวเกินขอบ' },
      { wait: true, sel: '#rvGo', mark: 'see', title: 'ส่งออก PDF 🎉', text: 'เลื่อนดูทีละใบก่อน แล้วกดปุ่มนี้ ได้ PDF รวมทุกคน ระบบเก็บชุดนี้ไว้ใช้ซ้ำได้' }
    ]) });

  // ---------- ครู: หนังสือถึงฉัน (ทุกคนที่ผูกกับรายชื่อบุคลากร ไม่ต้องมีสิทธิ์ธุรการ) ----------
  var ML = '^/me/letters/\\d+';
  T.letter_mine = { n: 8, icon: '📬', mins: 2, title: 'รับทราบหนังสือและส่งรายงาน',
    desc: 'ครูอ่านหนังสือเวียน กดรับทราบ และส่งงานที่ได้รับมอบหมาย',
    steps: on('^/me/letters(\\?|$)', '/me/letters', [
      { sel: '.ml-card', act: 'click', empty: { text: 'ยังไม่มีหนังสือเวียนถึงคุณ เมื่อมีหนังสือจะขึ้นที่เมนู <b>หนังสือถึงฉัน</b>' },
        title: 'เปิดหนังสือ', text: 'ป้ายสีเหลืองคือยังไม่รับทราบ ถ้ามีกำหนดส่งแปลว่าต้องรายงานผลด้วย' }
    ]).concat(on(ML, '/me/letters', [
      { sel: '.rl-grid > div:nth-child(2) .rl-card', mark: 'see', title: 'อ่านข้อสั่งการ', text: 'ดูว่า ผอ. สั่งอะไร ไฟล์หนังสือเปิดได้ในหน้านี้' },
      { sel: '.rl-ack.todo button', unless: '.rl-ack.done', act: 'click', title: 'กดรับทราบ', text: 'ธุรการและ ผอ. จะเห็นว่าอ่านแล้ว' },
      { sel: 'form[action$="/report"] [name=body]', mark: 'req', title: 'เขียนรายงานผล', text: 'สรุปว่าทำอะไรและได้ผลอย่างไร ยังทำงานไม่เสร็จ ค่อยกลับมาเขียนได้' },
      { sel: 'form[action$="/report"] [name=attachment]', mark: 'opt', title: 'แนบไฟล์ประกอบ', text: 'แนบได้ 1 ไฟล์ เป็น PDF, Word หรือรูปถ่าย ไม่เกิน 10 MB' },
      { sel: 'form[action$="/report"] button', mark: 'see', title: 'ส่งรายงาน', text: 'ส่งแล้วรอผู้ตรวจ ถ้าถูกส่งกลับ แก้แล้วส่งใหม่ที่เดิม' },
      { sel: 'a.btn[href="/me/letters"]', mark: 'see', title: 'กลับไปดูฉบับอื่น 🎉', text: 'อยากได้แจ้งเตือนทางอีเมล ใส่อีเมลไว้ที่หน้ารายการหนังสือ' }
    ])) };
})();
