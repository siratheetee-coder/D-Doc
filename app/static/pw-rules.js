/* pw-rules.js - เกณฑ์รหัสผ่านฝั่งหน้าเว็บ ชุดเดียวใช้ทุกหน้า (สมัคร / ตั้งใหม่ / เปลี่ยนรหัส / สร้างบัญชี)
 *
 * ต้องตรงกับ app/accounts.py: password_problem() เสมอ - tests/test_signup_easier.py เทียบให้ทั้งสองฝั่ง
 * - PwRules.problem(pw)  คืนข้อความปัญหา หรือ null ถ้าผ่าน
 * - PwRules.random()     สุ่มรหัสที่ผ่านเกณฑ์และอ่านออกเสียงได้
 * - กล่อง _pw_rules.html (class="pwr" data-for="ไอดีช่องรหัส") ติ๊กทีละข้อให้สดระหว่างพิมพ์
 */
(function () {
  if (window.PwRules) { return; }
  var MIN = 8;
  var COMMON = ['password', 'passw0rd', '12345678', '123456789', '1234567890', '11111111',
    'qwerty', 'qwertyui', 'abc', 'abcd', 'abcde', 'abcdef', 'iloveyou', 'sunshine',
    'letmein', 'monkey', 'dragon', 'football', 'baseball', 'computer', 'internet',
    'admin', 'administrator', 'welcome', 'login', 'user', 'test', 'changeme',
    'school', 'teacher', 'student', 'kru', 'kroo', 'ekkasan', 'easyekkasan',
    'thailand', 'bangkok', 'mango4827'];

  function len(pw) { return Array.from(pw).length; }
  function rules(pw) {
    return { len: len(pw) >= MIN, alpha: /\p{L}/u.test(pw), digit: /\p{Nd}/u.test(pw) };
  }
  // ปัญหาที่เจอไม่บ่อย: ไม่ใส่ในรายการให้งง บอกเฉพาะตอนพิมพ์ไปโดน
  function rare(pw) {
    if (pw.trim() !== pw) { return 'รหัสผ่านต้องไม่ขึ้นต้นหรือลงท้ายด้วยช่องว่าง'; }
    var low = pw.toLowerCase();
    if (COMMON.indexOf(low) >= 0 || COMMON.indexOf(low.replace(/[0-9]+$/, '')) >= 0) {
      return 'รหัสผ่านนี้เดาง่ายเกินไป กรุณาตั้งรหัสอื่น';
    }
    if (new Set(Array.from(pw)).size <= 3) { return 'รหัสผ่านซ้ำตัวเดิมมากเกินไป กรุณาตั้งรหัสอื่น'; }
    return null;
  }
  function problem(pw) {
    pw = pw || '';
    var r = rules(pw);
    if (!r.len) { return 'รหัสผ่านต้องยาวอย่างน้อย ' + MIN + ' ตัว (ตอนนี้ ' + len(pw) + ' ตัว)'; }
    if (!r.alpha) { return 'รหัสผ่านยังไม่มีตัวอักษร'; }
    if (!r.digit) { return 'รหัสผ่านยังไม่มีตัวเลข'; }
    return rare(pw);
  }
  function pick(s) {
    var a = new Uint32Array(1);
    crypto.getRandomValues(a);
    return s[a[0] % s.length];
  }
  function random() {
    var o, i;
    do {
      o = '';
      for (i = 0; i < 3; i++) { o += pick('bcdfghjkmnpqrstvwxz') + pick('aeiou'); }
      o = o.charAt(0).toUpperCase() + o.slice(1);
      for (i = 0; i < 3; i++) { o += pick('23456789'); }
    } while (problem(o));
    return o;
  }
  window.PwRules = { COMMON: COMMON, problem: problem, random: random };

  function setup(box) {
    var input = document.getElementById(box.dataset.for);
    var confirm = document.getElementById(box.dataset.confirm || '');
    var eye = document.getElementById(box.dataset.eye || '');
    var err = box.querySelector('.pwr-err'), caps = box.querySelector('.pwr-caps');
    var made = box.querySelector('.pwr-made'), count = box.querySelector('.pwr-n');
    box.id = box.id || 'pwr-' + input.id;
    input.setAttribute('aria-describedby', box.id);
    var tried = false;                 // กดส่งแล้วไม่ผ่าน -> ข้อที่ขาดเป็นสีแดง

    function draw() {
      var pw = input.value, r = rules(pw), all = r.len && r.alpha && r.digit;
      box.querySelectorAll('li[data-r]').forEach(function (li) {
        var ok = r[li.dataset.r];
        li.className = ok ? 'ok' : (tried ? 'bad' : '');
      });
      count.textContent = pw && !r.len ? '(ตอนนี้ ' + len(pw) + ' ตัว)' : '';
      var msg = all ? rare(pw) : null;      // ข้อที่ขาดเห็นจากรายการสีแดงอยู่แล้ว ไม่พูดซ้ำ
      err.textContent = msg || '';
      err.hidden = !msg;
      input.setAttribute('aria-invalid', msg || (tried && !all) ? 'true' : 'false');
    }
    input.addEventListener('input', function () { made.hidden = true; draw(); });
    ['keydown', 'keyup'].forEach(function (ev) {
      input.addEventListener(ev, function (e) {
        if (e.getModifierState) { caps.hidden = !e.getModifierState('CapsLock'); }
      });
    });
    input.addEventListener('blur', function () { caps.hidden = true; });
    box.querySelector('.pwr-gen').addEventListener('click', function () {
      input.value = random();
      if (confirm) { confirm.value = input.value; confirm.type = 'text'; }
      if (input.type === 'password') { if (eye) { eye.click(); } else { input.type = 'text'; } }
      made.hidden = false;
      draw();
    });
    // capture = ทำงานก่อนตัวตรวจอื่นของหน้า จะได้ไม่เปิดป๊อปอัปนโยบายทั้งที่รหัสยังไม่ผ่าน
    input.form.addEventListener('submit', function (e) {
      if (!problem(input.value)) { return; }
      e.preventDefault();
      e.stopImmediatePropagation();
      tried = true;
      draw();
      input.focus({ preventScroll: true });
      input.scrollIntoView({ block: 'center', behavior: 'smooth' });
    }, true);
    draw();
  }

  function boot() { document.querySelectorAll('.pwr[data-for]').forEach(setup); }
  if (document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', boot); } else { boot(); }
})();
