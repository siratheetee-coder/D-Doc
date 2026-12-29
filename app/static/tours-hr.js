/* ทัวร์งานบุคคล แยกตามเรื่องที่จะทำ ตัวเล่นอยู่ที่ static/tour.js */
(function () {
  var T = window.DDOC_TOURS = window.DDOC_TOURS || {};
  function on(page, go, steps) {
    return steps.map(function (s) { return Object.assign({ page: page, go: go }, s); });
  }
  function add(id, o) { T[id] = Object.assign({ mod: 'hr' }, o); }

  // ---------- 1. บุคลากร ----------
  var ST = '^/hr/staff(\\?|$)', F = '#edit form ';
  add('hr_staff', { n: 1, icon: '👥', mins: 4, title: 'เพิ่มบุคลากรและออกหนังสือรับรอง',
    desc: 'กรอกครั้งเดียว ใช้ได้ทุกงาน',
    steps: on(ST, '/hr/staff', [
      { sel: '.sf-head .r a', act: 'click', title: 'เพิ่มบุคลากร', text: 'เพิ่มทีละคน ชื่อที่เพิ่มจะขึ้นให้เลือกในทุกงานของโรงเรียน' }
    ]).concat(on('^/hr/staff\\?(.*&)?add=1', '/hr/staff?add=1', [
      { sel: F + '[name=name]', act: 'fill', title: 'ชื่อ-นามสกุล', text: 'ใส่คำนำหน้าด้วย เช่น นางสาวสมศรี ใจดี' },
      { sel: F + '[name=person_type]', up: '.row', mark: 'req', title: 'ประเภท ตำแหน่ง วิทยฐานะ', text: 'ตำแหน่งขึ้นในใบลาและเอกสารที่ลงนาม วิทยฐานะ เช่น ครู คศ.1' },
      { sel: F + '[name=id_card]', up: '.row', mark: 'opt', title: 'ข้อมูลสำหรับหนังสือรับรอง', text: 'เลขบัตร วันเกิด วันบรรจุ และเงินเดือน ยังไม่มีเติมทีหลังได้' },
      { sel: F + '[name=email]', up: '.row', mark: 'opt', title: 'เบอร์โทรและอีเมล', text: 'ใส่อีเมลแล้วครูได้รับแจ้งผลใบลาและไปราชการทางอีเมล' },
      { sel: F + 'button.btn[type=submit]', act: 'click', title: 'บันทึก', text: 'บันทึกแล้วกลับไปหน้ารายชื่อ' }
    ])).concat(on(ST, '/hr/staff', [
      { wait: true, sel: '.sf-tbl tbody tr:last-child .sf-ready', mark: 'see', title: 'ข้อมูลครบหรือยัง', text: 'ถ้าขึ้นว่าขาดข้อมูล กดที่ป้ายนี้เพื่อดูและเติมส่วนที่ขาด ตอนนี้กด "ถัดไป" ไปก่อนได้' },
      { sel: '.sf-tbl tbody tr:last-child .sf-act a.btn', act: 'click', title: 'เปิดประวัติ', text: 'รวมประวัติ วันลา ไปราชการ และเอกสารของคนนี้ไว้ที่เดียว' }
    ])).concat(on('^/hr/staff/\\d+', '/hr/staff/{hid}', [
      { sel: '.pf-ready', mark: 'see', title: 'รายการที่ยังขาด', text: 'กดปุ่ม <b>กรอก</b> ท้ายรายการเพื่อเติมข้อมูล ยิ่งครบ เอกสารที่ออกยิ่งไม่ต้องแก้มือ',
        link: { share: ['procurement', 'finance', 'hr'], text: 'หากต้องการเพิ่มลายเซ็น โปรดกดที่นี่', href: '/masters', back: 'กลับไปดูประวัติต่อ' } },
      { sel: '.pf-docs', mark: 'see', title: 'ออกเอกสาร 🎉', text: 'หนังสือรับรองและ ก.พ.7 ดาวน์โหลดเป็น Word จากข้อมูลที่กรอกไว้' }
    ])) });

  // ---------- 2-3. ตรวจคำขอที่ครูส่ง ----------
  function review(id, o, kind, key, name, tour, money) {
    var list = '^/hr/' + kind + '-requests(\\?|$)', L = '/hr/' + kind + '-requests';
    add(id, Object.assign({
      steps: on(list, L, [
        { sel: '.lp-tabs', mark: 'see', title: 'ดูว่าค้างขั้นไหน', text: 'งานของบุคคลอยู่ที่แท็บ <b>รอบุคคลตรวจ</b> ตรวจแล้วจะย้ายไปแท็บ <b>รอ ผอ.</b>' },
        { sel: '.lp-card .act a.btn.green[href^="' + L + '/"]', act: 'click',
          empty: { text: 'ยังไม่มี' + name + 'รอตรวจ เมื่อครูส่งเข้ามา ทำทัวร์นี้ได้จากเมนู <b>สอนใช้งาน</b> ถ้าครูส่งเป็นกระดาษ ให้บันทึกแทนได้', tour: tour, btn: 'พาบันทึกแทน' },
          title: 'ตรวจคำขอ', text: 'เปิดคำขอที่รอตรวจ' }
      ]).concat(on('^/hr/' + kind + '-requests/\\d+', L + '/{' + key + '}', [
        { sel: '.rv-dl', mark: 'see', title: 'อ่านรายละเอียด', text: money ? 'ตรวจเรื่อง สถานที่ วันที่ และครูสอนแทน' : 'ตรวจประเภท วันที่ จำนวนวัน และเหตุผล' },
        money ? { sel: '.rv-money', mark: 'see', title: 'ค่าใช้จ่ายที่ขอเบิก', text: 'เป็นยอดประมาณการ เบิกจริงที่งานการเงินหลัง ผอ. อนุมัติ' }
          : { sel: '.rv-col > .rv-card:nth-child(2)', mark: 'see', title: 'ลาไปแล้วกี่ครั้ง', text: 'ระบบรวมครั้งและวันลาในรอบครึ่งปีให้ เกินเกณฑ์จะเตือน' },
        { sel: '.rv-files', mark: 'see', title: 'เอกสารแนบ', text: 'เปิดดูไฟล์ที่ครูแนบมา เช่น ' + (money ? 'หนังสือเชิญประชุม' : 'ใบรับรองแพทย์') },
        { sel: '.rv-checks', mark: 'req', title: 'ติ๊กข้อที่ตรวจแล้ว', text: 'ช่วยกันลืม ถ้าติ๊กไม่ครบ ระบบจะถามยืนยันก่อนส่งต่อ' },
        { sel: '#rvForm [name=comment]', mark: 'opt', title: 'ความเห็นงานบุคคล', text: 'ผอ. เห็นข้อความนี้ ถ้าจะส่งกลับให้ครูแก้ ต้องบอกว่าแก้ตรงไหน' },
        { sel: '.rv-btns', act: 'click', title: 'ส่งต่อ หรือส่งกลับ', text: 'ถูกต้องกด <b>ตรวจแล้ว ส่งต่อ ผอ.</b> ต้องแก้กด <b>ส่งกลับให้แก้</b> ครูได้รับแจ้งทันที' }
      ])).concat(on(list, L, [
        { wait: true, sel: '.lp-tabs', mark: 'see', title: 'เสร็จขั้นของบุคคลแล้ว 🎉',
          text: 'เรื่องที่ส่งต่ออยู่ที่แท็บ <b>รอ ผอ.</b> พออนุมัติ ระบบลงทะเบียน' + (money ? 'ไปราชการ' : 'วันลา') + 'ให้เอง ไม่ต้องคีย์ซ้ำ' }
      ]))
    }, o));
  }
  review('hr_leave', { n: 2, icon: '🗓️', mins: 3, title: 'ตรวจใบลาที่ครูส่ง', desc: 'ตรวจแล้วส่งต่อ ผอ. หรือส่งกลับให้แก้' }, 'leave', 'lvid', 'ใบลา', 'hr_leave_reg');
  review('hr_travel', { n: 3, icon: '🚌', mins: 3, title: 'ตรวจคำขอไปราชการ', desc: 'ตรวจเรื่อง วันที่ และค่าใช้จ่าย แล้วส่งต่อ ผอ.' }, 'travel', 'tvid', 'คำขอไปราชการ', 'hr_travel_reg', true);

  // ---------- 4. ทะเบียนวันลา ----------
  var A = '#add form ';
  add('hr_leave_reg', { n: 4, icon: '📒', mins: 3, title: 'ตั้งสิทธิ์วันลาและบันทึกการลาแทน',
    desc: 'ใช้กับครูที่ส่งใบลาเป็นกระดาษ',
    steps: on('^/hr/leave(\\?|$)', '/hr/leave', [
      { sel: 'form[action$="/entitlement/standard"] button', mark: 'opt', title: 'ตั้งสิทธิ์วันลาตามระเบียบ', text: 'กดครั้งเดียวได้ครบทุกประเภท ทำปีละครั้ง ตั้งไว้แล้วกด "ถัดไป"' },
      { sel: '#ent form[action$="/entitlement"] .row', mark: 'opt', title: 'แก้จำนวนวันเอง', text: 'โรงเรียนใช้เกณฑ์อื่น แก้ตัวเลขแล้วกด <b>บันทึกสิทธิ์</b>' },
      { sel: A + '[name=person_id]', act: 'fill', title: 'ใครลา', text: 'เลือกชื่อครูที่ส่งใบลากระดาษ ใบลาที่ส่งในระบบไม่ต้องบันทึกซ้ำ',
        link: { text: 'หากไม่มีชื่อ โปรดกดที่นี่', href: '/hr/staff?add=1#edit', back: 'กลับไปบันทึกการลาต่อ' } },
      { sel: A + '[name=leave_type]', mark: 'req', title: 'ประเภทการลา', text: 'ระบบหักวันลาตามประเภทนี้' },
      { sel: A + '[name=start_date]', act: 'fill', title: 'ตั้งแต่วันที่', text: 'พิมพ์ 15082569 ได้ ระบบเติม / ให้' },
      { sel: A + '[name=end_date]', mark: 'opt', title: 'ถึงวันที่', text: 'ลาวันเดียวเว้นว่างได้' },
      { sel: A + '[name=days]', mark: 'req', title: 'จำนวนวัน', text: 'หน้านี้ระบบไม่นับให้ ใส่เฉพาะวันทำการ ครึ่งวันใส่ 0.5' },
      { sel: A + '[name=reason]', mark: 'opt', title: 'เหตุผล', text: 'ขึ้นในใบลาที่พิมพ์ออกมา' },
      { sel: A + 'button[type=submit]', act: 'click', title: 'เพิ่ม', text: 'บันทึกลงทะเบียนวันลาทันที ไม่ต้องรออนุมัติ' },
      { wait: true, sel: '#balance', mark: 'see', title: 'วันลาคงเหลือ', text: 'ตัวหน้าคือใช้ไปแล้ว ตัวหลังคือคงเหลือ สีแดงแปลว่าเกินสิทธิ์' },
      { wait: true, sel: 'tr[id^=rec-] a[href$="/form.docx"]', mark: 'see', title: 'พิมพ์ใบลา 🎉', text: 'ดาวน์โหลดใบลาเป็น Word ได้จากปุ่มนี้' }
    ]) });

  // ---------- 5. ทะเบียนไปราชการ ----------
  add('hr_travel_reg', { n: 5, icon: '🧳', mins: 3, title: 'บันทึกไปราชการแทนครู',
    desc: 'ลงทะเบียนและออกบันทึกขออนุญาต',
    steps: on('^/hr/travel(\\?|$)', '/hr/travel', [
      { sel: A + '[name=person_id]', act: 'fill', title: 'ใครไป', text: 'คำขอที่ครูส่งในระบบไม่ต้องบันทึกซ้ำ',
        link: { text: 'หากไม่มีชื่อ โปรดกดที่นี่', href: '/hr/staff?add=1#edit', back: 'กลับไปบันทึกไปราชการต่อ' } },
      { sel: A + '[name=subject]', act: 'fill', title: 'เรื่อง', text: 'เช่น อบรมการจัดการเรียนรู้เชิงรุก' },
      { sel: A + '[name=place]', mark: 'req', title: 'สถานที่', text: 'ชื่อสถานที่และจังหวัด' },
      { sel: A + '[name=start_date]', act: 'fill', title: 'ตั้งแต่วันที่', text: 'พิมพ์ 15082569 ได้ ระบบเติม / ให้' },
      { sel: A + '[name=end_date]', mark: 'opt', title: 'ถึงวันที่', text: 'ไปวันเดียวเว้นว่างได้' },
      { sel: A + '[name=days]', mark: 'req', title: 'จำนวนวัน', text: 'ใส่จำนวนวันที่ไปจริง หน้านี้ระบบไม่นับให้' },
      { sel: A + '[name=budget]', mark: 'opt', title: 'ค่าใช้จ่าย', text: 'ยอดประมาณการรวม ไม่ขอเบิกเว้นว่างไว้' },
      { sel: A + '[name=doc_no]', mark: 'opt', title: 'เลขที่คำสั่ง', text: 'ยังไม่มีคำสั่ง เว้นว่างไว้ได้' },
      { sel: A + '[name=doc_date]', mark: 'opt', title: 'วันที่คำสั่ง', text: 'วันที่ที่ลงในคำสั่ง' },
      { sel: A + 'button[type=submit]', act: 'click', title: 'เพิ่ม', text: 'บันทึกลงทะเบียนไปราชการทันที' },
      { wait: true, sel: 'tr[id^=rec-] a[href$="/request.docx"]', mark: 'see', title: 'พิมพ์บันทึกขออนุญาต 🎉', text: 'ดาวน์โหลดเป็น Word ได้จากปุ่มนี้' }
    ]) });

  // ---------- 6. ภาระงาน ----------
  add('hr_work', { n: 6, icon: '⚖️', mins: 3, title: 'ดูภาระงานและเพิ่มหน้าที่',
    desc: 'ใครงานเยอะ ใครยังรับเพิ่มได้',
    steps: on('^/hr/workload(\\?|$)', '/hr/workload', [
      { sel: '.wh-pills', mark: 'see', title: 'กรองตามระดับ', text: 'กดดูเฉพาะคนที่ภาระงานสูงหรือน้อย คาบสอนและงานกรรมการระบบดึงมาให้เอง' },
      { sel: '#whHow', mark: 'see', title: 'คะแนนมาจากไหน', text: 'กดดูวิธีคำนวณ คะแนนใช้เทียบกันภายในโรงเรียนเท่านั้น' },
      { sel: '#addDuty [name=name]', act: 'fill', title: 'เพิ่มหน้าที่อื่น', text: 'งานที่ระบบไม่รู้เอง เช่น หัวหน้ากลุ่มสาระ เวรประจำวัน' },
      { sel: '#addDuty [name=weight]', mark: 'opt', title: 'น้ำหนัก', text: 'งานหนักกว่าปกติใส่มากกว่า 1' },
      { sel: '#addDuty .wl-pick', mark: 'req', title: 'เลือกคนที่รับหน้าที่', text: 'ติ๊กได้หลายคนพร้อมกัน' },
      { sel: '#addDuty form[action$="/duty"] button', act: 'click', title: 'เพิ่มหน้าที่', text: 'คะแนนของคนที่เลือกเพิ่มทันที' },
      { sel: '#whTbl tbody tr td.go a.btn', act: 'click', title: 'เปิดดูรายคน', text: 'ดูว่าแต่ละคนมีงานอะไรบ้าง' }
    ]).concat(on('^/hr/workload/\\d+', '/hr/workload/{wid}', [
      { sel: '.wp-top', mark: 'see', title: 'คะแนนแยกตามงาน 🎉', text: 'ด้านล่างมีรายการสอน กรรมการ และหน้าที่อื่น ครูดูของตัวเองได้จากเมนู <b>ภาระงานของฉัน</b>' }
    ])) });

  // ---------- ครู: ขอไปราชการ ----------
  T.travel_mine = { n: 9, icon: '🚌', mins: 4, title: 'ครูขอไปราชการ',
    desc: 'กรอกเรื่อง ค่าใช้จ่าย แล้วส่งให้บุคคลและ ผอ.',
    steps: on('^/me/travel(\\?|$)', '/me/travel', [
      { sel: '#trPurpose', mark: 'req', empty: { text: 'บัญชีนี้ยังไม่ได้ผูกกับรายชื่อบุคลากร จึงส่งคำขอไปราชการไม่ได้ แจ้งผู้ดูแลระบบของโรงเรียน' },
        title: 'ไปเพื่ออะไร', text: 'ประชุม อบรม สัมมนา หรืออื่นๆ' },
      { sel: '#trSubject', act: 'fill', title: 'เรื่อง', text: 'ใส่ตามหนังสือเชิญ' },
      { sel: '#trForm [name=place]', mark: 'req', title: 'สถานที่', text: 'ชื่อสถานที่และจังหวัด' },
      { sel: '#trStart', act: 'fill', title: 'วันที่เริ่ม', text: 'พิมพ์ 15082569 ได้ ระบบเติม / ให้' },
      { sel: '#trEnd', mark: 'opt', title: 'วันที่สิ้นสุด', text: 'ไปวันเดียวเว้นว่างไว้' },
      { sel: '.rq-cost', mark: 'req', title: 'ขอเบิกไหม', text: 'เลือก <b>ไม่ขอเบิก</b> หรือ <b>ขอเบิกค่าใช้จ่าย</b> ต้องเลือกข้อหนึ่งจึงส่งได้' },
      { unless: '#trCost[style*="none"]', sel: '#trCost', mark: 'req', title: 'รายการที่ขอเบิก', text: 'ติ๊กเฉพาะรายการที่ใช้ แล้วใส่จำนวนเงิน ระบบรวมยอดให้ รถส่วนตัวคิดจากระยะทาง' },
      { sel: '#trForm [name=substitute_person_id]', mark: 'opt', title: 'ครูสอนแทน', text: 'ยังไม่มีคนแทน ปล่อยให้ฝ่ายวิชาการจัดให้ได้' },
      { sel: '#trForm [name=doc_attachment]', mark: 'opt', title: 'แนบหนังสือเชิญ', text: 'แนบ PDF หรือถ่ายรูปจากมือถือ' },
      { sel: '.rq-sum', mark: 'see', title: 'ตรวจก่อนส่ง', text: 'ดูเรื่อง วันที่ และยอดเงินให้ถูกต้อง' },
      { sel: '#trForm button.green[type=submit]', act: 'click', title: 'ส่งคำขอ', text: 'ส่งแล้วบุคคลตรวจ จากนั้น ผอ. อนุมัติ' },
      { wait: true, sel: '#mine .tc', mark: 'see', title: 'ติดตามสถานะ 🎉', text: 'ถ้าถูกส่งกลับ แก้แล้วส่งใหม่ได้จากตรงนี้ อนุมัติแล้วจึงทำเรื่องเบิกเงิน' }
    ]) };
})();
