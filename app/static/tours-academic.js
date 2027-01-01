/* ทัวร์งานวิชาการ แยกตามเรื่องที่จะทำ ตัวเล่นอยู่ที่ static/tour.js
   ใครเห็นทัวร์ไหนกำหนดที่ TOURS ใน routers/tours.py (who: staff = ฝ่ายวิชาการ, person = บัญชีที่ผูกกับครู)
   acad_setup เริ่มที่ขั้นที่ยังไม่ทำ (key ตรงกับ acad_state ใน routers/tours.py) ลำดับยึดตาม services/academic_setup.py
   หน้าส่วนใหญ่เลือกห้อง/วิชาจากช่องด้านบนแล้วโหลดหน้าใหม่ ขั้นเลือกจึงใช้ unless: เลือกแล้วข้าม */
(function () {
  var T = window.DDOC_TOURS = window.DDOC_TOURS || {};
  function on(page, go, steps) {
    return steps.map(function (s) { return Object.assign({ page: page, go: go }, s); });
  }
  function picked(form, name) { return 'form[action="' + form + '"] [name=' + name + '] option:checked:not([value=""])'; }
  function add(id, o) { T[id] = Object.assign({ mod: 'academic' }, o); }
  var STUDENTS = { share: ['lunch', 'finance', 'hr'], text: 'หากยังไม่มีทะเบียนนักเรียน โปรดกดที่นี่', href: '/students',
    other: 'รายชื่อมาจากทะเบียนนักเรียน ถ้ายังไม่มี แจ้งผู้ดูแลระบบของโรงเรียนเพิ่มให้ก่อน' };
  var STAFF = { share: ['procurement', 'finance', 'hr'], text: 'หากยังไม่เพิ่มบุคลากร โปรดกดที่นี่', href: '/masters',
    other: 'ถ้าไม่มีชื่อครู แจ้งผู้ดูแลระบบของโรงเรียนเพิ่มบุคลากรให้ก่อน' };
  function link(l, back) { return Object.assign({ back: back }, l); }

  // ช่องเลือกที่ยังไม่มีตัวเลือก: บอกว่าต้องให้ใครทำอะไรก่อน ไม่ปล่อยให้ติดอยู่ที่ช่องว่าง
  var HAS = ':has(option:not([value=""]))';
  var NOROOM = { text: 'ยังไม่มีห้องให้เลือก ฝ่ายวิชาการต้องสร้างห้องเรียนและจัดครูก่อน ที่ทัวร์ <b>เริ่มปีการศึกษา</b>' };
  var NOSUBJ = { text: 'ห้องนี้ยังไม่มีวิชาให้เลือก ลองเปลี่ยนภาคเรียนดูก่อน ถ้ายังไม่มี ฝ่ายวิชาการต้องสร้างรายวิชาและจัดครูเข้าสอนก่อน' };

  // ---------- 1. เริ่มปีการศึกษา ----------
  add('acad_setup', { n: 1, icon: '🏫', mins: 10, title: 'เริ่มปีการศึกษา',
    desc: 'ปฏิทิน ห้องเรียน รายวิชา ครูผู้สอน และบัญชีครู',
    steps: on('^/(academic|settings)/calendar\\?(?=.*view=days)', '/academic/calendar?view=days', [
      { key: 'calendar', sel: '[name=t1_start]', up: '.cd-terms', mark: 'req',
        title: 'วันเปิดและปิดภาคเรียน',
        text: 'กรอกให้ครบทั้ง 2 ภาคเรียน ระบบใช้นับวันเรียนและแยกภาคเรียนให้ทุกงาน' },
      { sel: '#cdForm [name=act][value=seed]', mark: 'opt',
        title: 'ใส่วันหยุดราชการ',
        text: 'กดปุ่มนี้ ระบบใส่วันหยุดราชการให้ทั้งปี วันที่กรอกไว้ไม่หาย' },
      { sel: '.cd-hol tr.need', mark: 'req',
        title: 'วันพระที่ยังไม่มีวันที่',
        text: 'วันพระเลื่อนทุกปี ใส่วันและเดือนเองตามปฏิทินของปีนี้ แถวที่ยังขาดจะเป็นสีแดง' },
      { sel: '#cdForm [name=act][value=autofill]', mark: 'req',
        title: 'กรอกวันเรียนทั้งปี',
        text: 'กดปุ่มนี้ ระบบเลือกวันจันทร์ถึงศุกร์ให้ และตัดวันหยุดออก เสร็จแล้วกด "ถัดไป"' },
      { sel: '.acal-grid .acal-month', mark: 'opt',
        title: 'แก้รายวัน',
        text: 'กดที่วันเพื่อเปิดหรือปิด เช่น วันเรียนชดเชย หรือวันหยุดพิเศษของโรงเรียน' },
      { sel: '.cd-savebar button[type=submit]', act: 'click',
        title: 'บันทึกปฏิทิน', text: 'ปฏิทินนี้ใช้ร่วมกับงานอาหารกลางวันด้วย' },
      { sel: '.cd-steps', jump: true,
        title: 'ตรวจว่าครบ 3 ข้อ',
        text: 'ข้อที่เสร็จแล้วมีเครื่องหมายถูก ครบแล้วกด "ถัดไป" ไปสร้างห้องเรียน' }
    ]).concat(on('^/academic/classes(\\?|$)', '/academic/classes', [
      { key: 'classes', sel: 'form[action$="/classes/add"] [name=level]', mark: 'req',
        title: 'ระดับชั้น', text: 'สร้างทีละห้อง เริ่มจากห้องแรกก่อน',
        link: link(STUDENTS, 'กลับไปสร้างห้องเรียนต่อ') },
      { sel: 'form[action$="/classes/add"] [name=room]', mark: 'opt',
        title: 'ห้อง',
        text: 'ใส่ให้ตรงกับทะเบียนนักเรียน เช่น 1 ถ้าชั้นนั้นมีห้องเดียวเว้นว่างได้ ระบบดึงนักเรียนทั้งชั้นมาให้' },
      { sel: 'form[action$="/classes/add"] [name=homeroom_id]', mark: 'opt',
        title: 'ครูประจำชั้น',
        text: 'ครูประจำชั้นเช็กชื่อห้องตัวเองและทำ ปพ.6 ได้ ถ้ามีครูคู่ชั้นเลือกที่ช่องถัดไป',
        link: link(STAFF, 'กลับไปสร้างห้องเรียนต่อ') },
      { sel: 'form[action$="/classes/add"] button[type=submit]', act: 'click',
        title: 'เพิ่มห้อง', text: 'ห้องที่สร้างจะขึ้นในตารางด้านล่าง' },
      { sel: 'td a.btn[href^="/academic/classes/"]', act: 'click',
        title: 'เปิดห้องที่สร้าง', text: 'เข้าไปดึงนักเรียนเข้าห้อง' }
    ])).concat(on('^/academic/classes/\\d+', '/academic/classes/{cid}', [
      { key: 'roster', sel: 'form[action$="/pull-roster"] button', act: 'click',
        title: 'ดึงนักเรียนเข้าห้อง', text: 'ระบบดึงคนที่ชั้นและห้องตรงกันจากทะเบียนนักเรียนมาให้' },
      { sel: '.roster-wrap||form[action$="/pull-roster"]', jump: true,
        title: 'ตรวจรายชื่อ',
        text: 'แก้เลขที่ได้ในตาราง ถ้ายังไม่มีชื่อขึ้น แปลว่าในทะเบียนยังไม่ได้ตั้งชั้นหรือห้องให้นักเรียน<br>ห้องอื่นทำแบบเดียวกันที่เมนู <b>ห้องเรียน</b> กด "ถัดไป" ไปสร้างรายวิชา',
        link: link(STUDENTS, 'กลับมาดึงนักเรียนต่อ') }
    ])).concat(on('^/academic/subjects(\\?|$)', '/academic/subjects?level={lv?}', [
      { key: 'subjects', sel: 'form[action="/academic/subjects"] [name=level]', act: 'fill', unless: picked('/academic/subjects', 'level'),
        title: 'เลือกชั้น', text: 'เลือกชั้นที่มีห้องเรียนแล้ว รายวิชาสร้างครั้งเดียวต่อชั้น ใช้ได้ทุกห้อง' },
      { sel: 'form[action$="/subjects/preset"] button', act: 'click',
        title: 'สร้างรายวิชาพื้นฐาน',
        text: 'ได้ 8 กลุ่มสาระพร้อมรหัสวิชา วิชาที่มีอยู่แล้วไม่สร้างซ้ำ (ชั้นอนุบาลไม่ใช้รายวิชา)' },
      { sel: 'tr[data-sid] [name=hours]', up: 'tr', mark: 'opt',
        title: 'ตรวจเวลาเรียนและสัดส่วนคะแนน',
        text: 'แก้ให้ตรงหลักสูตรของโรงเรียน เช่น คะแนนเก็บ 70 : ปลายภาค 30 แก้หลายวิชาแล้วกด <b>บันทึกทั้งหมด</b> ครั้งเดียว' },
      { sel: 'form[action$="/activities/preset"] button', act: 'click',
        title: 'สร้างกิจกรรมพัฒนาผู้เรียน', text: 'แนะแนว ลูกเสือ ชุมนุม และเพื่อสังคม ใช้ในหน้า ปพ.6' },
      { sel: 'form[action="/academic/subjects"] [name=level]', jump: true, mark: 'opt',
        title: 'ทำชั้นอื่นต่อ',
        text: 'เปลี่ยนชั้นที่ช่องนี้ แล้วกด "ย้อนกลับ" เพื่อสร้างวิชาของชั้นนั้น ครบทุกชั้นแล้วกด "ถัดไป" ไปจัดครูผู้สอน' }
    ])).concat(on('^/academic/assign-teachers(\\?|$)', '/academic/assign-teachers', [
      { key: 'assign', sel: 'form[action="/academic/assign-teachers"] [name=pid]', act: 'fill', unless: picked('/academic/assign-teachers', 'pid'),
        title: 'เลือกครู', text: 'จัดทีละคน เลือกครูแล้วตารางวิชากับห้องจะขึ้นมา',
        link: link(STAFF, 'กลับไปจัดครูต่อ') },
      { sel: '.assign-tbl', up: '.table-wrap', mark: 'req',
        title: 'ติ๊กวิชาที่ครูคนนี้สอน',
        text: 'สอนทุกวิชาในห้องให้ติ๊ก <b>ทั้งห้อง</b> วิชาที่มีกุญแจคือมีครูคนอื่นสอนอยู่แล้ว' },
      { sel: 'form[action$="/assign-teachers/save"] button[type=submit]', act: 'click',
        title: 'บันทึก', text: 'ครูจะเห็นเฉพาะวิชาและห้องที่ติ๊กให้' },
      { sel: 'form[action="/academic/assign-teachers"] [name=pid]', jump: true, mark: 'opt',
        title: 'จัดครูคนต่อไป 🎉',
        text: 'เลือกครูคนอื่นที่ช่องนี้ แล้วกด "ย้อนกลับ" เพื่อติ๊กวิชา ครบทุกคนแล้วกด "ถัดไป"' }
    ])).concat(on('^/users/teachers/new', '/users/teachers/new', [
      { key: 'accounts', owner: true, sel: '.tn-pick', mark: 'req',
        empty: { text: 'ครูทุกคนมีบัญชีแล้ว ตั้งค่าปีการศึกษาครบแล้วครับ' },
        title: 'สร้างบัญชีครู: เลือกครู',
        text: 'ติ๊กได้หลายคน หรือติ๊ก <b>เลือกทั้งหมด</b> บัญชีครูไม่จำกัดจำนวน' },
      { owner: true, sel: '[data-step="1"] [data-go="2"]', act: 'click',
        title: 'ไปตั้งไอดี', text: 'ระบบตั้งไอดีและสุ่มรหัสผ่านให้' },
      { owner: true, sel: '#tnRows', mark: 'opt',
        title: 'ไอดีและรหัสผ่าน', text: 'แก้ได้ทุกช่อง หรือใช้ตามที่ระบบตั้งให้' },
      { owner: true, sel: '[data-step="2"] [data-go="3"]', act: 'click', title: 'ไปหน้าตรวจ', text: 'ดูรายชื่ออีกครั้งก่อนสร้าง' },
      { owner: true, sel: '#tnForm [data-step="3"] button[type=submit]', act: 'click',
        title: 'สร้างบัญชี', text: 'หน้าถัดไปแสดงรหัสผ่าน<b>ครั้งเดียว</b> พิมพ์หรือคัดลอกไว้ก่อนออกจากหน้า' },
      { owner: true, sel: '.pp-act||.tn-slips', mark: 'req',
        title: 'พิมพ์ใบแจ้งบัญชีให้ครู 🎉',
        text: 'กด <b>พิมพ์ใบแจ้งบัญชี</b> แล้วแจกครูเป็นรายคน ครูเข้าระบบแล้วกรอกคะแนนและเช็กชื่อวิชาของตัวเองได้เลย' }
    ])) });

  // ---------- 2. ตารางเรียน ----------
  add('acad_timetable', { n: 2, icon: '🗓️', mins: 6, title: 'จัดตารางเรียน',
    desc: 'ตั้งคาบเรียน แล้วให้ระบบจัดตารางให้อัตโนมัติ',
    steps: on('^/academic/timetable(\\?|$)', '/academic/timetable', [
      { sel: '#ttSettings form[action$="/periods/preset"] button', act: 'click', unless: '#periodForm [name^=seq_]',
        title: 'สร้างคาบมาตรฐาน', text: 'ได้ 8 คาบพร้อมพักเที่ยง แก้เวลาทีหลังได้' },
      { sel: '#btnSettings', act: 'click', unless: '#ttSettings[open]',
        title: 'เปิดตั้งค่าตาราง', text: 'ดูเวลาคาบเรียนและเวลาพักของโรงเรียน' },
      { sel: '#periodForm .period-table', mark: 'req',
        title: 'ตรวจเวลาแต่ละคาบ',
        text: 'แก้เวลาให้ตรงของโรงเรียน ติ๊ก <b>พัก</b> ที่คาบพัก ถ้าประถมกับมัธยมเวลาไม่ตรงกัน แยกตารางได้ที่ด้านบนของหน้าต่างนี้' },
      { sel: '#periodForm button.btn[data-no-floating-save]', act: 'click', title: 'บันทึกโครงคาบ', text: 'ใช้กับทุกห้อง ตั้งครั้งเดียวต่อปี' },
      { sel: '#ttSettings [data-close]', act: 'click', unless: '#ttSettings:not([open])', title: 'ปิดหน้าต่าง', text: 'บันทึกแล้ว ไปเลือกห้องต่อ' },
      { sel: '.tv-class [name=cid]', act: 'fill', unless: '.tv-class [name=cid] option:checked:not([value=""])',
        title: 'เลือกห้อง', text: 'จัดทีละห้อง',
        link: { text: 'หากยังไม่มีห้องเรียน โปรดกดที่นี่', href: '/academic/classes', back: 'กลับไปจัดตารางต่อ' } },
      { sel: '.tv-seg [data-mode=edit]', act: 'click', title: 'กดจัดตาราง', text: 'เปลี่ยนจากดูตารางเป็นแก้ตาราง' },
      { sel: '#ttAuto .ts-plan', mark: 'req',
        title: 'จำนวนคาบต่อสัปดาห์',
        text: 'ใส่ว่าแต่ละวิชาเรียนกี่คาบ และเลือกครูผู้สอน วิชาที่เรียน 2 คาบติดกันเลือกที่ช่อง <b>คาบคู่</b>' },
      { sel: '#tsOpts .ts-checks', mark: 'opt', title: 'เงื่อนไขการจัด', text: 'ค่าที่ติ๊กไว้ใช้ได้กับโรงเรียนส่วนใหญ่' },
      { sel: '#btnAuto', act: 'click',
        title: 'ให้ระบบจัดให้', text: 'ครูคนเดียวกันจะไม่ถูกวางสองห้องในคาบเดียว ไม่ถูกใจกดย้อนกลับได้' },
      { sel: '.tv-edit .tt-scroll', mark: 'opt',
        title: 'แก้ด้วยมือ',
        text: 'กดช่องเพื่อเปลี่ยนวิชา หรือลากไปสลับช่อง กดรูปกุญแจเพื่อไม่ให้ระบบเปลี่ยนคาบนั้น' },
      { sel: '.tv-savebar button[type=submit]', act: 'click', title: 'บันทึกตาราง', text: 'ครูจะเห็นตารางของตัวเองทันที' },
      { sel: '.tv-bar a[href*="class.docx"]', mark: 'opt', title: 'พิมพ์ตาราง 🎉',
        text: 'ได้ไฟล์ Word ติดหน้าห้อง ห้องอื่นเลือกที่ช่องเลือกห้องแล้วทำแบบเดียวกัน ตารางของครูอยู่ที่ปุ่ม <b>ตารางรายครู</b>' }
    ]) });

  // ---------- 3. เช็กชื่อประจำวันของห้อง ----------
  var ATT = '^/academic/attendance(\\?(?!.*mode=)|$)', NOCAL = '.ap-page .alert.warn a[href*="/academic/calendar"]';
  add('acad_day', { n: 3, icon: '✅', mins: 3, title: 'เช็กชื่อประจำวันของห้อง',
    desc: 'ครูประจำชั้น ใช้สรุปการมาเรียนและ ปพ.6',
    steps: on(ATT, '/academic/attendance', [
      { sel: 'a.ah-card[href$="mode=overall"]', act: 'click',
        empty: { text: 'บัญชีนี้ยังไม่มีห้องที่ประจำชั้น ให้ฝ่ายวิชาการเลือกครูประจำชั้นที่หน้าห้องเรียนก่อน' },
        title: 'เช็กชื่อประจำวันของห้อง', text: 'กดการ์ดนี้ ถ้าจะเช็กเป็นรายวิชาให้ใช้อีกการ์ด ข้อมูลสองแบบแยกกัน' }
    ]).concat(on('^/academic/attendance\\?(?!.*cid=\\d)(?=.*mode=overall)', '/academic/attendance?mode=overall', [
      { skip: true, sel: 'form[action="/academic/attendance"] [name=cid]' + HAS, empty: NOROOM, act: 'fill',
        title: 'เลือกห้อง', text: 'เลือกแล้วระบบเปิดหน้าเช็กชื่อวันนี้ให้',
        link: { text: 'หากยังไม่มีห้องเรียน โปรดกดที่นี่', href: '/academic/classes', back: 'กลับไปเช็กชื่อต่อ' } }
    ])).concat(on('^/academic/attendance\\?(?=.*cid=\\d)(?!.*month=\\d)(?!.*tab=(sum|history))', '/academic/attendance?mode=overall&cid={cid}&tab=today', [
      { sel: NOCAL, unless: '#atForm', mark: 'req', title: 'ยังไม่ได้ตั้งปฏิทิน',
        text: 'ต้องตั้งวันเปิดเรียนก่อนจึงเช็กชื่อได้ ฝ่ายวิชาการตั้งครั้งเดียวต่อปี ตั้งแล้วค่อยกลับมาทำทัวร์นี้' },
      { sel: '.ar-date', mark: 'opt', title: 'วันที่เช็กชื่อ',
        text: 'เปิดมาเป็นวันนี้ ถ้าเป็นวันหยุดปุ่มจะกดไม่ได้ กดลูกศรซ้ายเพื่อย้อนไปวันเรียนก่อนหน้า' },
      { sel: '#fill', mark: 'req', title: 'เติมมาทั้งห้อง',
        text: 'กดปุ่มนี้ก่อน คนที่ยังไม่เช็กจะเป็น "มา" ทั้งหมด แล้วค่อยแก้เฉพาะคนที่ไม่มา' },
      { sel: '.at-row[data-row] .bt', mark: 'req', title: 'แก้คนที่ไม่มา', text: 'กด ป่วย ลา หรือ ขาด ที่ท้ายชื่อ' },
      { sel: '.at-save:not([disabled])', act: 'click', title: 'บันทึก', text: 'ต้องกดทุกครั้ง ไม่กดข้อมูลจะไม่ถูกเก็บ' },
      { sel: '.ar-tabs a[href*="tab=sum"]', act: 'click', title: 'ดูสรุป', text: 'ดูว่าใครมาเรียนต่ำกว่า 80% และพิมพ์รายงาน' }
    ])).concat(on('^/academic/attendance\\?(?=.*cid=\\d)(?=.*tab=sum)', '/academic/attendance?mode=overall&cid={cid}&tab=sum', [
      { sel: '.sm-print', mark: 'opt', title: 'พิมพ์รายงานเวลาเรียน 🎉',
        text: 'พิมพ์เป็นรายเดือนหรือรายภาค วันที่ลืมเช็กย้อนไปแก้ได้ที่แท็บ <b>ตารางย้อนหลัง</b>' }
    ])) });

  // ---------- 4. เช็กชื่อรายคาบ ----------
  add('acad_lesson', { n: 4, icon: '⏰', mins: 5, title: 'เช็กชื่อรายคาบของวิชา',
    desc: 'ครูผู้สอน ใช้คิดเวลาเรียนใน ปพ.5',
    steps: on(ATT, '/academic/attendance', [
      { sel: 'a.ah-card[href$="mode=subject"]', act: 'click',
        empty: { text: 'บัญชีนี้ยังไม่มีวิชาที่สอน ให้ฝ่ายวิชาการจัดครูเข้าสอนก่อน' },
        title: 'เช็กชื่อรายคาบของวิชา', text: 'กดการ์ดนี้ ใช้กับวิชาที่ตัวเองสอน' }
    ]).concat(on('^/academic/attendance\\?(?!.*cid=\\d)(?=.*mode=subject)', '/academic/attendance?mode=subject', [
      { skip: true, sel: 'form[action="/academic/attendance"] [name=cid]' + HAS, empty: NOROOM, act: 'fill', title: 'เลือกห้อง', text: 'เลือกห้องที่สอน' }
    ])).concat(on('^/academic/attendance\\?(?=.*cid=\\d)(?!.*sid=\\d)(?=.*mode=subject)', '/academic/attendance?mode=subject&cid={cid?}', [
      { skip: true, sel: 'form[action="/academic/attendance"] [name=sid]' + HAS, empty: NOSUBJ, act: 'fill', title: 'เลือกวิชา', text: 'ถ้าไม่เจอวิชา ลองเปลี่ยนภาคเรียนที่ช่องข้างๆ' }
    ])).concat(on('^/academic/lessons\\?', '/academic/attendance?mode=subject', [
      { sel: '.st-src', unless: '.lp-tabs', mark: 'req', title: 'ครั้งแรก: ตั้งคาบสอน',
        text: 'มีตารางเรียนแล้วเลือก <b>ใช้ตารางเรียนที่มี</b> ถ้ายังไม่มีเลือก <b>กำหนดเอง</b>' },
      { sel: '#stWeek:not([hidden])', unless: '.lp-tabs', mark: 'req', title: 'เลือกคาบที่สอนในสัปดาห์',
        text: 'กดคาบที่สอนของแต่ละวัน เช่น จันทร์คาบ 1 ระบบใช้แบบเดียวกันทุกสัปดาห์' },
      { sel: '.st-range', unless: '.lp-tabs', mark: 'req', title: 'ช่วงวันที่',
        text: 'เลือกทั้งภาคเรียนครั้งเดียวจบ ระบบเว้นวันหยุดตามปฏิทินโรงเรียนให้' },
      { sel: '.st-cal', unless: '.lp-tabs', mark: 'opt', title: 'ตรวจวันสอน',
        text: 'วันที่ระบายสีคือวันที่มีสอน ถ้าสอนชดเชยหรืองดสอนบางวัน กดวันนั้นแล้วติ๊กคาบทางขวา' },
      { sel: '.st-save', unless: '.lp-tabs', act: 'click', hold: true, title: 'บันทึกคาบสอน', text: 'ระบบสรุปจำนวนคาบให้ยืนยันก่อนบันทึก' },
      { sel: '.lp-tabs a[href*="tab=check"]:not(.on)', act: 'click', title: 'เปิดหน้าเช็กชื่อ', text: 'ตั้งคาบแล้ว ครั้งต่อไปเข้ามาที่หน้านี้เลย' },
      { sel: '.lc-nav', mark: 'opt', title: 'เลือกวันและคาบ', text: 'ระบบเปิดคาบล่าสุดให้ เปลี่ยนวันหรือคาบได้ที่นี่' },
      { sel: '#lcFill', mark: 'req', title: 'เติมมาทั้งห้อง', text: 'กดปุ่มนี้ก่อน แล้วแก้เฉพาะคนที่ไม่มา' },
      { sel: '.lc-row[data-row] .bt', mark: 'req', title: 'แก้คนที่ไม่มา', text: 'กด ป่วย ลา หรือ ขาด ที่ท้ายชื่อ' },
      { sel: '.lc-save', act: 'click', title: 'บันทึกคาบนี้', text: 'บันทึกทีละคาบ' },
      { sel: '.lp-tabs a[href*="tab=sum"]', mark: 'opt', title: 'สรุปและพิมพ์ 🎉',
        text: 'ดูชั่วโมงสอนที่ทำแล้วและพิมพ์รายงานได้ที่แท็บนี้ เวลาเรียนไปขึ้นใน ปพ.5 ให้เอง' }
    ])) });

  // ---------- 5. คะแนน ปพ.5 ----------
  var GR = '/academic/grades', AS = '/academic/assess';
  add('acad_grade', { n: 5, icon: '📝', mins: 6, title: 'กรอกคะแนน ปพ.5',
    desc: 'ชิ้นงาน คะแนนสอบ คุณลักษณะ และการอ่านคิดเขียน',
    steps: on('^/academic/grades(\\?|$)', GR + '?cid={cid?}&sid={sid?}', [
      { sel: 'form[action="' + GR + '"] [name=cid]' + HAS, empty: NOROOM, act: 'fill', unless: picked(GR, 'cid'), title: 'เลือกห้อง', text: 'ครูเห็นเฉพาะห้องที่ตัวเองสอน' },
      { sel: 'form[action="' + GR + '"] [name=sid]' + HAS, empty: NOSUBJ, act: 'fill', unless: picked(GR, 'sid'), title: 'เลือกวิชา', text: 'กรอกทีละวิชา' },
      { sel: '.term-tabs', mark: 'req', title: 'ภาคเรียน', text: 'ประถมกรอกแยก 2 ภาค ระบบเฉลี่ยเป็นเกรดทั้งปีให้' },
      { sel: '#asgForm .asg-tbl', mark: 'req', title: 'ชิ้นงานเก็บคะแนน',
        text: 'กด <b>เพิ่มชิ้นงาน</b> แล้วใส่ชื่อกับคะแนนเต็ม สอบกลางภาคมีให้แล้ว แก้คะแนนเต็มได้' },
      { sel: '#asgForm .asg-actions button[type=submit]', act: 'click', title: 'บันทึกรายการชิ้นงาน', text: 'ทำก่อนกรอกคะแนน ช่องของแต่ละชิ้นงานจึงจะขึ้นในตาราง' },
      { sel: 'form[action$="/grades/save"] .table-wrap', mark: 'req', title: 'กรอกคะแนนทั้งห้อง',
        text: 'ใส่คะแนนแต่ละชิ้นงานและปลายภาค ระบบรวมคะแนนและคิดเกรดให้ทันที นักเรียนที่ติด <b>ร</b> หรือ <b>มส</b> เลือกที่ช่องผลการเรียน' },
      { sel: 'form[action$="/grades/save"] button[type=submit]', act: 'click', title: 'บันทึกคะแนน', text: 'กรอกไม่ครบก็บันทึกไว้ก่อนได้' },
      { sel: 'a.btn[href^="/academic/indicators"]', mark: 'opt', title: 'ประเมินตัวชี้วัด', text: 'ถ้าโรงเรียนใช้ เลือกตัวชี้วัดแล้วประเมินผ่านหรือไม่ผ่านที่ปุ่มนี้ ทำทีหลังได้' },
      { sel: 'a.btn[href^="' + AS + '"]', act: 'click', title: 'ประเมินคุณลักษณะ', text: 'ทำต่อของวิชาเดียวกัน ใช้ในทั้ง ปพ.5 และ ปพ.6' }
    ]).concat(on('^/academic/assess\\?', AS + '?cid={cid?}&sid={sid?}', [
      { sel: '[onclick="fillThrees()"]', mark: 'opt', title: 'เติม 3 ทุกช่องที่ว่าง', text: 'กดแล้วแก้เฉพาะคนที่ได้คะแนนอื่น เร็วกว่ากรอกทีละช่อง' },
      { sel: '#assessForm .table-wrap', mark: 'req', title: 'คะแนน 0 ถึง 3', text: 'ระบบเฉลี่ยและสรุปผล ดีเยี่ยม ดี หรือ ผ่าน ให้เอง' },
      { sel: '#assessForm button[type=submit]', act: 'click', title: 'บันทึกทั้งห้อง', text: 'กลับมาแก้ทีหลังได้' },
      { sel: 'form[action="' + AS + '"] [name=kind]', mark: 'req', title: 'ทำอ่านคิดเขียนต่อ 🎉',
        text: 'เปลี่ยนช่องนี้เป็น <b>อ่านคิดเขียน 3 ด้าน</b> แล้วกรอกแบบเดียวกัน ครบแล้วพิมพ์ ปพ.5 ได้ที่เมนู <b>ห้องเรียน</b> เปิดห้อง แล้วเลื่อนไปที่พิมพ์เอกสาร' }
    ])) });

  // ---------- 6. ปพ.6 ----------
  var EV = '/academic/eval';
  add('acad_pp6', { n: 6, icon: '📒', mins: 3, title: 'ประเมินและพิมพ์ ปพ.6',
    desc: 'ครูประจำชั้น สมุดรายงานประจำตัวนักเรียน',
    steps: on('^/academic/eval(\\?|$)', EV + '?cid={cid?}', [
      { sel: 'form[action="' + EV + '"] [name=cid]' + HAS, empty: NOROOM, act: 'fill', unless: picked(EV, 'cid'), title: 'เลือกห้อง', text: 'ครูเห็นเฉพาะห้องที่ประจำชั้น' },
      { sel: '.alert.warn a[href*="/academic/subjects"]', mark: 'req', title: 'ยังไม่มีกิจกรรมพัฒนาผู้เรียน',
        text: 'ฝ่ายวิชาการต้องสร้างกิจกรรมของชั้นนี้ก่อน กดลิงก์นี้ แล้วกด <b>สร้างกิจกรรมมาตรฐาน</b>' },
      { sel: '[onclick="passAllActs()"]', mark: 'opt', title: 'ผ่านทั้งหมด', text: 'กดแล้วแก้เฉพาะคนที่ไม่ผ่าน' },
      { sel: '#evalForm .table-wrap', mark: 'req', title: 'ผลกิจกรรมของแต่ละคน',
        text: 'กรอกแค่ช่องกิจกรรม ส่วนคุณลักษณะและอ่านคิดวิเคราะห์มาจากที่ครูแต่ละวิชาประเมิน ช่องจะบอกว่าเหลืออีกกี่วิชา' },
      { sel: '#evalForm [name^=onet_]', up: '.table-wrap', mark: 'opt', title: 'คะแนน O-NET', text: 'มีเฉพาะชั้นที่สอบ ใส่เมื่อได้รับผลแล้ว' },
      { sel: '#evalForm > button[type=submit]', act: 'click', title: 'บันทึกผลการประเมิน', text: 'บันทึกก่อนพิมพ์ทุกครั้ง' },
      { sel: '#print-pp6', mark: 'opt', title: 'พิมพ์ ปพ.6 🎉',
        text: 'พิมพ์ทั้งห้องหรือรายคน ข้อมูลส่วนตัวของนักเรียนและความเห็นผู้ปกครองเว้นไว้ให้เขียนเอง' }
    ]) });

  // ---------- 7. ส่งแผนการสอน ----------
  add('acad_plan', { n: 7, icon: '📤', mins: 4, title: 'ส่งแผนการสอน',
    desc: 'สร้างชุดแผน แนบไฟล์ แล้วส่งให้หัวหน้าวิชาการตรวจ',
    steps: on('^/academic/lesson-plans(\\?|$)', '/academic/lesson-plans', [
      { sel: 'form[action$="/lesson-plans/new"] [name=title]', act: 'fill', title: 'วิชาและชั้น', text: 'เช่น ภาษาไทย ท14101 ป.4 ชื่อนี้ใช้ในบันทึกเสนอ ผอ.' },
      { sel: 'form[action$="/lesson-plans/new"] [name=term]', mark: 'req', title: 'ภาคเรียน', text: 'ระบบเลือกภาคเรียนปัจจุบันให้แล้ว' },
      { sel: '.lp-modes', mark: 'req', title: 'แนบไฟล์แบบไหน', text: '1 ไฟล์ต่อ 1 แผน หรือ 1 ไฟล์ต่อทั้งหน่วย เลือกตามที่โรงเรียนกำหนด' },
      { sel: 'form[action$="/lesson-plans/new"] button[type=submit]', act: 'click', title: 'สร้างชุดแผน', text: 'ยังไม่ส่ง เป็นแค่ร่าง แก้ได้' }
    ]).concat(on('^/academic/lesson-plans/\\d+/units', '/academic/lesson-plans/{plan}/units', [
      { sel: 'form[action$="/set/add"] [name=unit_name]||form[action$="/set/add"] [name=name]', up: 'form', mark: 'req',
        title: 'เพิ่มหน่วยและไฟล์',
        text: 'ใส่ชื่อหน่วย เลือกไฟล์ Word (.docx) แล้วกด <b>เพิ่มหน่วย</b> ทำทีละหน่วยจนครบ แล้วกด "ถัดไป"' },
      { sel: '.lp-send', mark: 'req', title: 'ส่งให้หัวหน้าวิชาการตรวจ 🎉',
        text: 'กดส่งเมื่อแนบไฟล์ครบ ระบบออกบันทึกเสนอ ผอ. และแปะลายเซ็นให้ อัปโหลดลายเซ็นก่อนส่งที่ <b>เมนูบัญชี > แก้ไขโปรไฟล์</b><br>ผอ. อนุมัติแล้วกลับมาหน้านี้เพื่อบันทึกหลังสอน' }
    ])) });

  // ---------- 8. ตรวจแผนที่ครูส่ง ----------
  add('acad_check', { n: 8, icon: '🔎', mins: 3, title: 'ตรวจแผนการสอนที่ครูส่ง',
    desc: 'หัวหน้าวิชาการตรวจแล้วส่งต่อ ผอ. หรือให้ครูแก้',
    steps: on('^/academic/lesson-plans(\\?|$)', '/academic/lesson-plans', [
      { sel: '.lpc:has(.lp-rv) .lpc-acts > a:first-child', act: 'click',
        empty: { text: 'ยังไม่มีแผนรอตรวจ เมื่อครูส่งเข้ามา ทำทัวร์นี้ได้จากเมนู <b>สอนใช้งาน</b> ถ้าหาไม่เจอ ลองเปลี่ยนปีและภาคเรียนด้านบน' },
        title: 'เปิดแผนที่รอตรวจ', text: 'กด <b>ดู</b> เพื่ออ่านไฟล์ก่อน ถ้าอ่านแล้ว กดส่งต่อจากหน้านี้ได้เลย' }
    ]).concat(on('^/academic/lesson-plans/\\d+(\\?|$)', '/academic/lesson-plans/{plan}', [
      { sel: '#plan-files', up: '.card', mark: 'see', title: 'อ่านไฟล์แผน', text: 'กดชื่อแผนเพื่อเปิดไฟล์ที่ครูส่ง' },
      { sel: '#review .fx-box', mark: 'opt', title: 'ถ้ามีแผนที่ต้องแก้', text: 'ติ๊กเฉพาะแผนที่จะส่งกลับ ครูแก้เฉพาะรายการนั้น ถ้าผ่านทั้งหมดไม่ต้องติ๊ก' },
      { sel: '#review [name=comment]', mark: 'opt', title: 'ความเห็น', text: 'ขึ้นในบันทึกเสนอ ผอ. ถ้าให้แก้ ควรบอกว่าแก้อะไร' },
      { sel: '#review .lp-acts', act: 'click', hold: true, title: 'ส่งต่อ หรือให้แก้', text: 'ปุ่มเขียวส่งให้ ผอ. พร้อมลายเซ็นของคุณ ปุ่ม <b>ให้แก้</b> ส่งกลับครู ครูได้รับแจ้งทันที' }
    ])).concat(on('^/academic/lesson-plans(\\?|$)', '/academic/lesson-plans', [
      { sel: '.lpc-list', mark: 'see', title: 'ติดตามต่อ 🎉', text: 'ป้ายสถานะของแต่ละแผนบอกว่าค้างที่ใคร' }
    ])) });

  // ---------- 9. จัดคาบสอนแทน ----------
  var SBP = '^/academic/substitute/plan';
  add('acad_sub', { n: 9, icon: '🔁', mins: 3, title: 'จัดครูสอนแทน',
    desc: 'ครูลาหรือไปราชการ เลือกคนที่ว่างมาแทนรายคาบ',
    steps: on('^/academic/substitute(\\?|$)', '/academic/substitute', [
      { sel: '.sub-grid||form[action$="/substitute/plan"]', act: 'click', hold: true, title: 'เลือกครูที่ไม่อยู่',
        text: 'ใบลาและไปราชการที่อนุมัติแล้วขึ้นให้เอง กด <b>จัดสอนแทน</b> ถ้าไม่มีชื่อ เลือกครูและวันที่เองแล้วกด <b>ดูตารางสอน</b>' }
    ]).concat(on(SBP, '/academic/substitute', [
      { sel: 'form[action$="/substitute/save"] .card', mark: 'req',
        empty: { text: 'ครูคนนี้ไม่มีคาบสอนในวันที่เลือก ถ้ายังไม่เคยจัดตารางเรียน ต้องจัดตารางก่อน ระบบจึงรู้ว่าใครว่าง', tour: 'acad_timetable', btn: 'พาจัดตารางเรียน' },
        title: 'เลือกครูสอนแทน', text: 'รายชื่อที่ให้เลือกคือครูที่ว่างในคาบนั้น เลือกให้ครบทุกคาบ ถ้าลาหลายวันเลื่อนลงไปจัดวันถัดไป' },
      { sel: 'form[action$="/substitute/save"] button[type=submit]', act: 'click', title: 'บันทึก', text: 'บันทึกก่อนพิมพ์ เอกสารจะได้มีชื่อครบ' },
      { sel: 'a[href*="schedule.docx"]', mark: 'see', title: 'พิมพ์ตารางสอนแทน 🎉', text: 'ได้ไฟล์ Word ให้ ผอ. ลงนาม ถ้าจะรวมครูหลายคนในวันเดียว พิมพ์จากหน้าจัดคาบสอนแทน' }
    ])) });

  // ---------- 10. ไอดีนักเรียน ----------
  var SA = '/academic/student-accounts';
  add('acad_ids', { n: 10, icon: '🪪', mins: 3, title: 'สร้างไอดีให้นักเรียน',
    desc: 'พิมพ์บัตรล็อกอิน และเลือกวิชาที่ให้เห็นคะแนน',
    steps: on('^' + SA + '(\\?(?!.*cid=\\d)|$)', SA, [
      { sel: '.sa-warn', mark: 'see', title: 'ใช้ได้เมื่อเป็นสมาชิก', text: 'ช่วงทดลองใช้ยังสร้างบัญชีนักเรียนไม่ได้ สมัครสมาชิกแล้วกลับมาทำทัวร์นี้' },
      { owner: true, unless: '.sa-sw .btn.gray', sel: '.sa-sw form .btn', act: 'click', title: 'เปิดระบบให้นักเรียน', text: 'ทำครั้งเดียว ปิดเมื่อไรก็ได้ นักเรียนดูได้อย่างเดียว แก้อะไรไม่ได้' },
      { sel: '.sa-grid', act: 'click', hold: true, unless: '.sa-warn', empty: NOROOM, title: 'เลือกห้อง', text: 'ทำทีละห้อง' }
    ]).concat(on('^' + SA + '\\?(.*&)?cid=\\d', SA + '?cid={cid}', [
      { sel: 'form[action$="/create"]', mark: 'req', title: 'สร้างบัญชีและพิมพ์บัตร', text: 'บัตรเปิดในหน้าต่างใหม่ รหัสผ่านแสดงครั้งเดียว พิมพ์ให้เสร็จก่อนปิด ทำแล้วกลับมาหน้านี้กด "ถัดไป"' },
      { sel: '.sa-tbl', mark: 'see', title: 'ถ้านักเรียนลืมรหัส', text: 'ปุ่มรีเซ็ตท้ายชื่อออกบัตรใหม่ให้คนนั้น เห็นปุ่มเมื่อมีบัญชีแล้ว รีเฟรชหน้านี้ถ้าชื่อผู้ใช้ยังไม่ขึ้น' },
      { sel: '#pub', mark: 'opt', title: 'ให้เห็นคะแนน 🎉', text: 'เปิดทีละวิชาเมื่อกรอกคะแนนเสร็จแล้ว ยังไม่เปิด นักเรียนก็ยังไม่เห็นคะแนน' }
    ])) });

  // ---------- 11. ปพ.7 ----------
  var P7 = '/academic/pp7';
  add('acad_pp7', { n: 11, icon: '📜', mins: 4, title: 'ออกใบรับรอง ปพ.7',
    desc: 'ใช้สมัครเรียนต่อ ขอทุน หรือย้ายโรงเรียน',
    steps: on('^/academic/pp7(\\?|$)', P7, [
      { sel: 'form[action="' + P7 + '"] [name=cid]' + HAS, empty: NOROOM, unless: '.p7-table', up: 'form', act: 'fill', pick: '[name=cid]', title: 'เลือกห้อง', text: 'เลือกห้อง หรือพิมพ์ชื่อนักเรียนแล้วกดค้นหา' },
      { sel: '.p7-table', act: 'click', hold: true, empty: { text: 'ห้องนี้ยังไม่มีนักเรียน เพิ่มรายชื่อที่หน้าห้องเรียนก่อน' }, title: 'เลือกนักเรียน', text: 'กด <b>ออกใบรับรอง</b> ท้ายชื่อ' }
    ]).concat(on('^/academic/student/\\d+/pp7', '/academic/student/{said}/pp7', [
      { sel: '.p7-range', mark: 'opt', title: 'ช่วงปีและภาคเรียน', text: 'เปิดมาเป็นปีนี้ทั้งปี ถ้าเปลี่ยน ต้องกด <b>ตรวจผลการเรียน</b> อีกครั้ง' },
      { sel: '.p7-check', mark: 'see', title: 'ตรวจผลการเรียน', text: 'ดูว่าครบทุกวิชา ถ้ามีกรอบเตือน แปลว่ายังกรอกคะแนนไม่ครบ' },
      { sel: '#pp7-issue [name=number]', up: '.row', act: 'fill', empty: { text: 'ห้องนี้ยังไม่มีรายวิชา จึงออกใบรับรองไม่ได้ สร้างรายวิชาและกรอกคะแนนก่อน' }, title: 'เลขที่ใบรับรอง', text: 'เลขของโรงเรียน เช่น 1/2569 ห้ามซ้ำ วันที่และอายุใบรับรองระบบใส่ให้แล้ว' },
      { sel: '#pp7-issue [name=id_card]', up: '.row', mark: 'opt', title: 'ข้อมูลส่วนตัว', text: 'ดึงจากทะเบียนนักเรียน ขาดตรงไหนเติมได้' },
      { sel: '#pp7-issue [name=registrar]', up: '.row', act: 'fill', pick: '[name=registrar]', title: 'นายทะเบียน', text: 'ชื่อคนลงนามคู่กับ ผอ.' },
      { sel: '#pp7-issue [name=accept_incomplete]', up: 'label', mark: 'req', title: 'ยืนยันว่าข้อมูลไม่ครบ', text: 'ขึ้นเพราะยังมีผลการเรียนที่ว่าง ติ๊กเพื่อออกใบรับรองเฉพาะที่มี' },
      { sel: '#pp7-issue button[type=submit]', act: 'click', title: 'บันทึก', text: 'มีกล่องเตือนขึ้นมา กด <b>รับทราบและออกใบรับรอง</b> ใบนี้เก็บผล ณ วันนี้ แก้คะแนนทีหลังไม่เปลี่ยน' },
      { wait: true, bad: '[role=alert]', sel: 'a[href^="/academic/pp7/"]', mark: 'see', title: 'ดาวน์โหลด Word 🎉', text: 'พิมพ์แล้วติดรูปนักเรียน ให้นายทะเบียนและ ผอ. ลงนาม' }
    ])) });

  // ---------- 12. สมุดพกอนุบาล ----------
  var KD = '/academic/kinder';
  add('acad_kinder', { n: 12, icon: '🧸', mins: 6, title: 'ประเมินพัฒนาการอนุบาล',
    desc: 'กรอกผลทั้งห้อง แล้วพิมพ์สมุดพก',
    steps: on('^/academic/kinder(\\?|$)', KD + '?cid={cid?}', [
      { sel: 'form[action="' + KD + '"] [name=cid]' + HAS, unless: picked(KD, 'cid'), act: 'fill',
        empty: { text: 'ยังไม่มีห้องอนุบาลที่คุณดูแลในปีนี้ ฝ่ายวิชาการต้องสร้างห้อง อ.1 ถึง อ.3 และเลือกครูประจำชั้นก่อน' }, title: 'เลือกห้อง', text: 'ขึ้นเฉพาะห้องอนุบาล' },
      { sel: 'form[action="' + KD + '"] [name=term]', mark: 'req', title: 'ภาคเรียน', text: 'ประเมินแยกทีละภาคเรียน ดูให้ตรงก่อนกรอก' },
      { sel: '.kd-grid', mark: 'see', empty: { text: 'ห้องนี้ยังไม่มีนักเรียน ดึงรายชื่อเข้าห้องที่หน้าห้องเรียนก่อน แล้วค่อยกลับมาประเมิน' }, title: 'แต่ละข้อคืออะไร', text: 'แตะหมายเลขข้อ คำอธิบายขึ้นในแถบเหนือตาราง' },
      { sel: '.kd-fill', mark: 'opt', title: 'เติมให้ก่อน', text: 'กด <b>ทุกคนได้ 3 ทุกข้อ</b> แล้วแก้เฉพาะคนที่ต่างไป เร็วกว่ากรอกทีละช่อง' },
      { sel: '.kd-wrap', mark: 'req', title: 'ผลของแต่ละคน', text: '3 ปฏิบัติได้ 2 ปฏิบัติได้บางครั้ง 1 ควรเสริม พิมพ์แล้วช่องถัดไปเลื่อนให้เอง' },
      { sel: '#kdForm > button[type=submit]', act: 'click', title: 'บันทึก', text: 'บันทึกก่อนเปลี่ยนด้าน ไม่อย่างนั้นที่กรอกจะหาย' },
      { sel: '.kd-tabs', mark: 'req', title: 'ทำให้ครบ 4 ด้าน', text: 'กดด้านถัดไปแล้วกรอกและบันทึกแบบเดิม ครบทุกด้านแล้วกด "ถัดไป"' },
      { sel: '.kd-story', act: 'click', hold: true, title: 'ความเห็นรายคน', text: 'กด <b>กรอกส่วนบรรยาย</b> ท้ายชื่อเด็ก' }
    ]).concat(on('^/academic/kinder/student/\\d+', KD + '/student/{kid}', [
      { sel: '.ks-terms', mark: 'opt', title: 'ความเห็นครู', text: 'เขียนแยกตามภาคเรียนและด้าน ข้อความในวงเล็บคือประเด็นที่แบบฟอร์มถาม' },
      { sel: '.ks-sum', mark: 'opt', title: 'สรุปพัฒนาการ', text: 'ระบบคิดจากผลที่กรอกไว้ ถ้าเห็นต่างเลือกทับได้' },
      { sel: '#wRows', mark: 'opt', title: 'ผลงานของเด็ก', text: 'ไม่มีก็เว้นว่างไว้' },
      { sel: '.gbtn-save', act: 'click', title: 'บันทึก', text: 'เก็บทั้งหน้านี้ในครั้งเดียว' },
      { sel: '.hero a[href$="book.docx"]', mark: 'see', title: 'พิมพ์สมุดพก 🎉', text: 'ได้เล่มของเด็กคนนี้ ถ้าจะพิมพ์ทั้งห้อง กด <b>กลับห้อง</b>' }
    ])) });

  // ---------- 13. นิเทศ ----------
  var SV = '/academic/supervision-form', F = 'form[action$="/supervision-form/save"] ';
  add('acad_visit', { n: 13, icon: '👀', mins: 5, title: 'นิเทศการสอนและพิมพ์แบบบันทึก',
    desc: 'ผอ. หรือผู้นิเทศให้คะแนน 25 ข้อ',
    steps: on('^/academic/supervision(\\?|$)', '/academic/supervision', [
      { sel: 'a[href="' + SV + '"]', act: 'click', title: 'เลือกแบบบันทึก', text: 'การ์ดนี้เป็นแบบนิเทศ 25 ข้อ ถ้าใช้แบบสั้น 10 ข้อ อยู่ที่การ์ด <b>การเยี่ยมชั้นเรียน</b> กรอกแบบเดียวกัน' }
    ]).concat(on('^' + SV, SV, [
      { sel: F + '[name=person_id]', up: '.row', act: 'fill', title: 'ครูที่นิเทศ', text: 'เลือกครู แล้วใส่ครั้งที่และวันที่นิเทศ' },
      { sel: F + '[name=subject_group]', up: '.row', mark: 'opt', title: 'วิชาและชั้น', text: 'ขึ้นหัวแบบบันทึก' },
      { sel: F + '.rate-tbl', mark: 'req', title: 'ให้คะแนน', text: 'กดข้อละหนึ่งช่อง 5 มากที่สุด 1 น้อยที่สุด ระบบรวมและแปลผลให้ในเอกสาร' },
      { sel: '.sv-notes', mark: 'opt', title: 'บันทึกเพิ่มเติม', text: 'สิ่งที่พบ จุดเด่น และสิ่งที่ควรพัฒนา' },
      { sel: F + '[name=supervisor_name]', mark: 'req', title: 'ผู้นิเทศ', text: 'เปิดมาเป็นชื่อ ผอ. เปลี่ยนได้ถ้าคนอื่นเป็นผู้นิเทศ' },
      { sel: F + 'button[type=submit]', act: 'click', title: 'บันทึก', text: 'แก้ทีหลังได้จากรายการด้านล่าง' },
      { wait: true, sel: F + 'a[href$="print.docx"]', mark: 'see', title: 'พิมพ์เอกสาร 🎉', text: 'ได้ไฟล์ Word พร้อมคะแนนรวมและช่องลงนาม' }
    ])) });
})();
