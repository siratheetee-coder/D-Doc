/* เช็กเลขบันทึกขอเบิกซ้ำระหว่างกรอก
   ซ้ำ: การ์ดเตือนใต้แถว ให้เลือก "ใช้เลขถัดไป" หรือ "ยืนยันใช้เลขนี้ซ้ำ" (ส่ง allow_dup=1)
   ยังไม่เลือก: กันกดบันทึก ข้อมูลที่กรอกไม่หาย */
(function(){
  if(window.__memoNoCheck)return;window.__memoNoCheck=1;
  var css=document.createElement('style');
  css.textContent=
  '.mnc{display:flex;gap:14px;align-items:flex-start;margin:4px 0 14px;padding:14px 16px;border-radius:16px;animation:mncIn .18s ease-out}'+
  '@keyframes mncIn{from{opacity:0;transform:translateY(-4px)}to{opacity:1;transform:none}}'+
  '.mnc.bad{background:linear-gradient(135deg,#fff1f0,#ffe3e0);box-shadow:0 6px 18px rgba(229,83,75,.12)}'+
  '.mnc.ok{background:linear-gradient(135deg,#fff8e6,#ffefc7);box-shadow:0 6px 18px rgba(217,150,20,.13)}'+
  '.mnc-ic{flex:none;width:38px;height:38px;border-radius:12px;display:grid;place-items:center;color:#fff;font-weight:800;font-size:19px}'+
  '.mnc.bad .mnc-ic{background:linear-gradient(135deg,#ff7a6e,#e5484d)}'+
  '.mnc.ok .mnc-ic{background:linear-gradient(135deg,#ffc24a,#f08c00)}'+
  '.mnc-body{flex:1;min-width:0}'+
  '.mnc-t{font-weight:700;color:#7a1d17;font-size:15px}.mnc.ok .mnc-t{color:#7a4a00}'+
  '.mnc-s{color:#6b5450;font-size:13.5px;margin-top:2px;overflow-wrap:anywhere}.mnc.ok .mnc-s{color:#6e5a2e}'+
  '.mnc-s a{color:inherit;font-weight:600}'+
  '.mnc-act{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px}'+
  '.mnc-b{border:0;border-radius:999px;padding:8px 16px;font:inherit;font-size:14px;font-weight:600;cursor:pointer;transition:transform .1s,box-shadow .15s}'+
  '.mnc-b:active{transform:scale(.97)}'+
  '.mnc-b.p{color:#fff;background:linear-gradient(135deg,#4f8cff,#2f64e0);box-shadow:0 4px 12px rgba(47,100,224,.28)}'+
  '.mnc-b.w{color:#8a4b00;background:linear-gradient(135deg,#fff,#fff3dc);box-shadow:0 2px 8px rgba(138,75,0,.12)}'+
  '.mnc-b.g{color:#7a4a00;background:rgba(255,255,255,.7)}'+
  'input[data-no-check].mnc-bad{box-shadow:0 0 0 2px #e5534b!important}'+
  'input[data-no-check].mnc-dup{box-shadow:0 0 0 2px #f0a020!important}'+
  '@media(max-width:560px){.mnc{padding:12px}.mnc-ic{width:32px;height:32px;font-size:16px}.mnc-b{flex:1 1 100%;text-align:center}}';
  document.head.appendChild(css);

  function esc(t){var d=document.createElement('div');d.textContent=t==null?'':t;return d.innerHTML;}
  function markForm(f){var any=[].some.call(f.querySelectorAll('input[data-no-check]'),function(i){return i.classList.contains('mnc-dup');});var a=f.getAttribute('action')||location.pathname+location.search;a=a.replace(/([?&])allow_dup=1(&|$)/,function(m,p1,p2){return p2?p1:'';});if(any)a+=(a.indexOf('?')<0?'?':'&')+'allow_dup=1';f.setAttribute('action',a);}
  function hidden(inp){var f=inp.form,h=f.querySelector('input[name=allow_dup]');if(!h){h=document.createElement('input');h.type='hidden';h.name='allow_dup';f.appendChild(h);}return h;}
  function card(inp){
    var c=inp._mnc;if(c)return c;
    c=document.createElement('div');c.className='mnc';c.setAttribute('role','alert');
    var row=inp.closest('.row')||inp.parentNode;row.parentNode.insertBefore(c,row.nextSibling);
    inp._mnc=c;return c;
  }
  function clear(inp){if(inp._mnc){inp._mnc.remove();inp._mnc=null;}inp.classList.remove('mnc-bad','mnc-dup');hidden(inp).value='';markForm(inp.form);}
  function showBad(inp,j){
    var c=card(inp);c.className='mnc bad';inp.classList.add('mnc-bad');inp.classList.remove('mnc-dup');hidden(inp).value='';markForm(inp.form);
    c.innerHTML='<div class="mnc-ic">!</div><div class="mnc-body">'+
      '<div class="mnc-t">เลข '+esc(j.no)+' ถูกใช้แล้ว</div>'+
      '<div class="mnc-s">ใช้กับเรื่อง '+(j.href?'<a href="'+esc(j.href)+'" target="_blank" rel="noopener">'+esc(j.subject)+'</a>':esc(j.subject))+'</div>'+
      '<div class="mnc-act">'+(j.next?'<button type="button" class="mnc-b p" data-a="next">ใช้เลขถัดไป '+esc(j.next)+'</button>':'')+
      '<button type="button" class="mnc-b w" data-a="dup">ยืนยันใช้เลขนี้ซ้ำ</button></div></div>';
    c.onclick=function(e){var a=e.target.getAttribute('data-a');if(!a)return;
      if(a==='next'){inp.value=j.next;clear(inp);check(inp);}
      if(a==='dup')showDup(inp,j);};
  }
  function showDup(inp,j){
    var c=card(inp);c.className='mnc ok';inp.classList.remove('mnc-bad');inp.classList.add('mnc-dup');hidden(inp).value='1';markForm(inp.form);
    inp.dataset.bad='';
    c.innerHTML='<div class="mnc-ic">✓</div><div class="mnc-body">'+
      '<div class="mnc-t">ใช้เลข '+esc(j.no)+' ซ้ำกับเรื่องเดิม</div>'+
      '<div class="mnc-s">บันทึกได้ตามปกติ ทะเบียนเลขหนังสือจะขึ้นป้าย "เลขซ้ำ" ทั้ง 2 เรื่องให้เห็นตอนตรวจ</div>'+
      '<div class="mnc-act"><button type="button" class="mnc-b g" data-a="undo">ยกเลิก ไม่ใช้เลขซ้ำ</button></div></div>';
    c.onclick=function(e){if(e.target.getAttribute('data-a')==='undo'){inp.dataset.bad='1';showBad(inp,j);}};
  }
  function check(inp){
    var f=inp.form,d=f&&f.querySelector(inp.dataset.date?'[name="'+inp.dataset.date+'"]':'[name=date]'),fyEl=f&&f.querySelector('[name=fiscal_year]');
    var fy=inp.dataset.fy||(fyEl?fyEl.value:''),typ=inp.getAttribute('data-no-check');
    var q='no='+encodeURIComponent(inp.value)+'&fy='+encodeURIComponent(fy)+'&date='+encodeURIComponent(d?d.value:'');
    var url=typ?'/docnos/check?type='+encodeURIComponent(typ)+'&source='+encodeURIComponent(inp.dataset.src||'')+'&ref='+encodeURIComponent(inp.dataset.ref||'')+'&'+q
               :'/finance/disburse-check-no?mid='+encodeURIComponent(inp.dataset.mid||'')+'&'+q;
    inp.dataset.checked=inp.value;
    return fetch(url,{credentials:'same-origin'}).then(function(r){return r.json();}).then(function(j){
      if(j.ok){inp.dataset.bad='';clear(inp);return true;}
      // เลขเดิมของบันทึกที่ยืนยันซ้ำไว้แล้ว ไม่ต้องให้ยืนยันใหม่ทุกครั้งที่แก้
      if(inp.dataset.orig&&inp.value===inp.dataset.orig){showDup(inp,j);return true;}
      inp.dataset.bad='1';showBad(inp,j);return false;
    }).catch(function(){return true;});
  }
  function init(){document.querySelectorAll('input[data-no-check]').forEach(function(i){if(i.dataset.orig&&i.value)check(i);});}
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);else init();
  document.addEventListener('input',function(e){var t=e.target;if(t.matches&&t.matches('input[data-no-check]')&&t._mnc){clear(t);t.dataset.checked='';}},true);
  document.addEventListener('change',function(e){var t=e.target;if(t.matches&&t.matches('input[data-no-check]'))check(t);},true);
  document.addEventListener('submit',function(e){
    var f=e.target;if(!f.querySelectorAll)return;
    var list=[].slice.call(f.querySelectorAll('input[data-no-check]')).filter(function(i){return !i.disabled&&i.value.trim();});
    if(!list.length)return;
    var pending=list.filter(function(i){return i.dataset.checked!==i.value;});
    var bad=list.filter(function(i){return i.dataset.checked===i.value&&i.dataset.bad;});
    if(!pending.length&&!bad.length)return;
    e.preventDefault();e.stopImmediatePropagation();
    var go=function(i){(i._mnc||i).scrollIntoView({block:'center',behavior:'smooth'});};
    if(bad.length){go(bad[0]);return;}
    Promise.all(pending.map(check)).then(function(r){
      var idx=r.indexOf(false);
      if(idx<0){f.requestSubmit?f.requestSubmit(e.submitter||undefined):f.submit();}else go(pending[idx]);
    });
  },true);
})();
