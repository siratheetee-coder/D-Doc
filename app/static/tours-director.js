/* ทัวร์ของ ผอ./รองผอ. แยกตามเรื่องที่รออนุมัติ ตัวเล่นอยู่ที่ static/tour.js
   ทุกเรื่องเริ่มที่กล่องรออนุมัติ และกดอนุมัติจริงในหน้าจอจริง */
(function () {
  var T = window.DDOC_TOURS = window.DDOC_TOURS || {};
  function on(page, go, steps) {
    return steps.map(function (s) { return Object.assign({ page: page, go: go }, s); });
  }
  function add(id, o) { T[id] = Object.assign({ mod: 'director' }, o); }
  var BOX = '^/approvals(\\?|$)';
  function none(what) { return { text: 'ตอนนี้ยังไม่มี' + what + ' เมื่อมีเรื่องส่งเข้ามา เปิดทัวร์นี้ได้อีกจากเมนู <b>สอนใช้งาน</b>' }; }
  var ROLE = { sel: '.ap-role', mark: 'req', title: 'อนุมัติในฐานะอะไร', text: 'ชื่อบัญชีไม่ตรงกับชื่อ ผอ. ที่ตั้งไว้ เลือกว่าเป็น ผอ. หรือรักษาราชการแทน เอกสารจะขึ้นชื่อตามที่เลือก' };

  function nosig(box, up) {   // ขึ้นเฉพาะตอนที่ปุ่มแปะลายเซ็นกดไม่ได้
    return { sel: box + ' button[title^="ยังไม่มีรูป"]', up: up, mark: 'opt', title: 'ยังไม่มีลายเซ็น', text: 'ปุ่มแปะลายเซ็นยังกดไม่ได้ ใส่ลายเซ็นก่อน หรืออนุมัติแล้วเซ็นมือบนกระดาษก็ได้',
      link: { text: 'ใส่ลายเซ็นตอนนี้', href: '/account/profile#sig', sub: 'dir_sign', back: 'กลับไปอนุมัติต่อ' } };
  }

  // ---------- 1. ลายเซ็น ----------
  var NOSIG = { text: 'บัญชีนี้ยังไม่ได้ผูกกับรายชื่อบุคลากร จึงอัปโหลดลายเซ็นเองไม่ได้ ให้ไอดีหลักของโรงเรียนเพิ่มลายเซ็น ผอ. ที่หน้าข้อมูลพื้นฐาน' };
  add('dir_sign', { n: 1, icon: '✍️', mins: 1, title: 'ใส่ลายเซ็นของ ผอ.', desc: 'ทำครั้งเดียว ระบบแปะลงเอกสารที่อนุมัติให้',
    steps: on('^/account/profile', '/account/profile', [
      { sel: '#sig', mark: 'see', empty: NOSIG, title: 'เตรียมรูปลายเซ็น', text: 'เซ็นด้วยปากกาบนกระดาษขาว แล้วถ่ายรูปให้ชัด ระบบลบพื้นขาวให้เอง' },
      { sel: '.sig-form', act: 'click', hold: true, unless: '.sig-box img', title: 'อัปโหลดลายเซ็น', text: 'เลือกรูปที่ถ่ายไว้ ระบบบันทึกให้ทันที' },
      { wait: true, sel: '.sig-box img', up: '.sig-row', mark: 'see', title: 'ลายเซ็นพร้อมใช้ 🎉', text: 'ดูว่าเส้นชัดและไม่ขาด ถ้ายังไม่ชัดกด <b>เปลี่ยนลายเซ็น</b>' }
    ]) });

  // ---------- 2. อนุมัติทีละเรื่อง ----------
  add('dir_docs', { n: 2, icon: '✅', mins: 3, title: 'อนุมัติเอกสารทีละเรื่อง', desc: 'พัสดุ การเงิน ธุรการ โครงการ อาหารกลางวัน',
    steps: on(BOX, '/approvals', [
      { sel: '#docs .ap-list', act: 'click', hold: true, empty: none('เรื่องรออนุมัติ'), title: 'เลือกเรื่อง', text: 'กด <b>ดูและอนุมัติ</b> ท้ายเรื่องที่ต้องการ' }
    ]).concat(on('^/approvals/doc/\\d+', '/approvals/doc/{aid}', [
      { sel: '.ap-sum', mark: 'see', title: 'ใครส่งเรื่องอะไรมา', text: 'ดูเรื่อง จำนวนเงิน และข้อความจากผู้ส่ง' },
      { sel: '.ap-prev||.ap-docs', up: '.card', mark: 'see', title: 'อ่านเอกสาร', text: 'เป็นฉบับล่าสุดในระบบ เลื่อนอ่านหรือเปิดไฟล์ให้ครบก่อนตัดสินใจ' },
      ROLE,
      nosig('#decide', '.ap-btns'),
      { sel: '#decide [name=comment]', mark: 'opt', title: 'ความเห็น', text: 'เว้นว่างได้ ถ้าจะส่งกลับแก้ ต้องบอกว่าให้แก้ตรงไหน' },
      { sel: '#decide .ap-btns', act: 'click', hold: true, title: 'ตัดสินใจ', text: '<b>แปะลายเซ็น</b> เอกสารมีลายเซ็นทันที <b>ไม่แปะลายเซ็น</b> ใช้เมื่อจะเซ็นมือเอง <b>ส่งกลับแก้</b> ให้ผู้ส่งแก้แล้วส่งใหม่ กดแล้วมีผลจริง' }
    ])).concat(on(BOX, '/approvals', [
      { sel: '.hero', mark: 'see', title: 'เสร็จแล้ว 🎉', text: 'ผู้ส่งเห็นผลในระบบ ตัวเลขในกรอบนี้คือเรื่องที่ยังรอ ผอ. ทั้งหมด' }
    ])) });

  // ---------- 3. หลายเรื่องพร้อมกัน ----------
  add('dir_many', { n: 3, icon: '📚', mins: 1, title: 'อนุมัติหลายเรื่องพร้อมกัน', desc: 'ติ๊กเรื่องที่ตรวจแล้ว กดครั้งเดียว',
    steps: on(BOX, '/approvals', [
      nosig('#apMany', '.ap-many'),
      { sel: '#docs .ap-list', mark: 'req', empty: none('เรื่องรออนุมัติ'), title: 'ติ๊กเรื่องที่ตรวจแล้ว', text: 'ติ๊กหน้าเรื่องได้หลายเรื่อง หรือเลือกทั้งหมด เรื่องไหนยังไม่ได้อ่าน กด <b>ดูและอนุมัติ</b> ก่อน' },
      ROLE,
      { sel: '.ap-many', act: 'click', hold: true, title: 'อนุมัติที่เลือก', text: 'เลือกว่าจะแปะลายเซ็นหรือไม่ ระบบถามยืนยันอีกครั้ง ถ้าปุ่มจาง แปลว่ายังไม่ได้ติ๊กเรื่อง' },
      { sel: '.alert.warn', mark: 'see', title: 'มีเรื่องที่ทำไม่ได้', text: 'อ่านเหตุผลในกรอบนี้ แล้วเปิดเรื่องนั้นทีละเรื่อง' },
      { unless: '.alert.warn', sel: '.hero', mark: 'see', title: 'เสร็จแล้ว 🎉', text: 'ตัวเลขในกรอบนี้คือเรื่องที่ยังรออยู่ ถ้าจะส่งกลับแก้ ต้องเปิดทีละเรื่อง เพราะต้องเขียนเหตุผล' }
    ]) });

  // ---------- 4. หนังสือรับ ----------
  add('dir_letter', { n: 4, icon: '📨', mins: 3, title: 'สั่งการหนังสือรับ', desc: 'อ่านหนังสือ สั่งการ แล้วเวียนถึงครู',
    steps: on(BOX, '/approvals', [
      { sel: '#letters .table-wrap', act: 'click', hold: true, empty: none('หนังสือรอสั่งการ'), title: 'เลือกหนังสือ', text: 'กด <b>อ่านและสั่งการ</b> ท้ายเรื่อง' }
    ]).concat(on('^/admin/incoming/\\d+', '/admin/incoming/{lid}', [
      { sel: '.dt-grid .dt-card', mark: 'see', title: 'อ่านหนังสือ', text: 'เปิดต้นฉบับที่ธุรการแนบไว้' },
      { sel: '.dt-said', mark: 'see', title: 'ธุรการเสนอ', text: 'ความเห็นเบื้องต้นจากธุรการ' },
      { sel: '.dt-order', mark: 'req', title: 'ข้อสั่งการ', text: 'กดข้อความสำเร็จรูป หรือพิมพ์เอง' },
      { sel: '.ap2-pick', mark: 'req', title: 'เลือกผู้รับ', text: 'ชื่อที่ธุรการเสนอติ๊กไว้ให้แล้ว เพิ่มหรือเอาออกได้ ใครต้องส่งงานเลือก <b>รายงานผล</b>' },
      { unless: '.ap2-task[hidden]', sel: '.ap2-task', mark: 'req', title: 'งานและกำหนดส่ง', text: 'บอกสิ่งที่ต้องทำและวันส่ง ครูเห็นข้อความนี้ในหนังสือ' },
      { sel: '.dt-order-go', act: 'click', hold: true, title: 'สั่งการและเวียน', text: 'ระบบลงชื่อ ผอ. และแจ้งผู้รับทุกคนทันที' }
    ])).concat(on('^/(approvals|admin/incoming/\\d+)(\\?|$)', '/approvals', [
      { wait: true, sel: 'a.btn[href="/admin/incoming-tracking"]||body:not(:has(.dt-order-go)) .dt-steps', mark: 'see', title: 'เวียนแล้ว 🎉', text: 'ดูว่าใครรับทราบหรือส่งงานแล้ว ได้ที่หน้าติดตามหนังสือ' }
    ])) });

  // ---------- 5-6. ใบลา และไปราชการ ----------
  function review(id, o, kind, key, name, money) {
    var L = '/hr/' + kind + '-requests';
    add(id, Object.assign({ steps: on(BOX, '/approvals', [
      { sel: '#' + kind + 's .table-wrap', act: 'click', hold: true, empty: none(name + 'รออนุมัติ'), title: 'เลือกคำขอ', text: 'กด <b>ดูและอนุมัติ</b> ท้ายชื่อครู เรื่องที่ขึ้นตรงนี้ งานบุคคลตรวจแล้ว' }
    ]).concat(on('^' + L + '/\\d+', L + '/{' + key + '}', [
      { sel: '.rv-dl', mark: 'see', title: 'อ่านรายละเอียด', text: money ? 'ดูเรื่อง สถานที่ วันที่ และครูสอนแทน' : 'ดูประเภท วันที่ จำนวนวัน และเหตุผล' },
      money ? { sel: '.rv-money', mark: 'see', title: 'ค่าใช้จ่ายที่ขอเบิก', text: 'เป็นยอดประมาณการ เบิกจริงที่งานการเงินหลังอนุมัติ' }
        : { sel: '.rv-col > .rv-card:nth-child(2)', mark: 'see', title: 'ลาไปแล้วกี่ครั้ง', text: 'ระบบรวมครั้งและวันลาในรอบครึ่งปีให้ เกินเกณฑ์จะเตือน' },
      { sel: '.rv-files', mark: 'see', title: 'เอกสารแนบ', text: 'เปิดดูไฟล์ที่ครูแนบมา เช่น ' + (money ? 'หนังสือเชิญประชุม' : 'ใบรับรองแพทย์') },
      { sel: '.rv-review [name=comment]', mark: 'opt', title: 'ความเห็นผู้อำนวยการ', text: 'เว้นว่างได้ ถ้าไม่อนุมัติควรบอกเหตุผล ครูเห็นข้อความนี้' },
      { sel: '.rv-review .rv-btns', act: 'click', hold: true, title: 'อนุมัติ หรือไม่อนุมัติ', text: 'กด <b>อนุมัติ และลงนาม</b> ระบบลงชื่อให้และแจ้งครูทันที' },
      { wait: true, sel: '.alert:not(.warn)||.rv-trail', mark: 'see', title: 'เสร็จแล้ว 🎉', text: 'ครูได้รับแจ้งผลแล้ว ถ้าอนุมัติ ระบบลงทะเบียน' + (money ? 'ไปราชการ' : 'วันลา') + 'ให้เอง' }
    ])) }, o));
  }
  review('dir_leave', { n: 5, icon: '🗓️', mins: 2, title: 'อนุมัติใบลา', desc: 'ดูสถิติวันลาก่อนลงนาม' }, 'leave', 'lvid', 'ใบลา');
  review('dir_travel', { n: 6, icon: '🚌', mins: 2, title: 'อนุมัติไปราชการ', desc: 'ดูเรื่อง วันที่ และค่าใช้จ่ายก่อนลงนาม' }, 'travel', 'tvid', 'คำขอไปราชการ', true);

  // ---------- 7. แผนการสอน ----------
  add('dir_plan', { n: 7, icon: '📝', mins: 2, title: 'ลงนามแผนการสอน', desc: 'เปิดไฟล์แผน แล้วอนุมัติหรือส่งกลับ',
    steps: on(BOX, '/approvals', [
      { sel: '#plans .table-wrap', act: 'click', hold: true, empty: none('แผนการสอนรอลงนาม'), title: 'เลือกแผน', text: 'กด <b>ดูและลงนาม</b> ท้ายชื่อครู แผนที่ขึ้นตรงนี้ ฝ่ายวิชาการตรวจแล้ว' }
    ]).concat(on('^/academic/lesson-plans/\\d+(\\?|$)', '/academic/lesson-plans/{plan}', [
      { sel: '#plan-files', up: '.card', mark: 'see', title: 'เปิดดูแผน', text: 'กดชื่อแผนเพื่อเปิดไฟล์ที่ครูส่ง' },
      { sel: '#review .fx-box', mark: 'opt', title: 'ถ้ามีแผนที่ต้องแก้', text: 'ติ๊กเฉพาะแผนที่จะส่งกลับ ถ้าผ่านทั้งหมดไม่ต้องติ๊ก' },
      { sel: '#review [name=comment]', mark: 'opt', title: 'ความเห็นผู้อำนวยการ', text: 'เว้นว่างได้ ถ้าส่งกลับให้แก้ ควรบอกว่าแก้อะไร' },
      { sel: '#review .lp-acts', act: 'click', hold: true, title: 'อนุมัติ หรือส่งกลับ', text: 'อนุมัติแล้วระบบแปะลายเซ็นบนบันทึกข้อความ และแจ้งครูทันที' },
      { wait: true, sel: '.alert:not(.warn)||body:not(:has(#review)) .hero', mark: 'see', title: 'เสร็จแล้ว 🎉', text: 'ครูได้รับแจ้งผลแล้ว ถ้าอนุมัติ เปิดบันทึกฉบับลงนามครบได้จากหน้านี้' }
    ])) });
})();
