/* เช็กเลขบันทึกขอเบิกซ้ำระหว่างกรอก เตือนใต้ช่องและกันกดบันทึก (แทนการเด้งไปหน้า 409) */
(function(){
  if(window.__memoNoCheck)return;window.__memoNoCheck=1;
  function box(inp){var b=inp.parentNode.querySelector('.mnc-msg');if(!b){b=document.createElement('small');b.className='mnc-msg';b.style.cssText='display:block;color:#c0362c;font-weight:600;margin-top:4px';inp.parentNode.appendChild(b);}return b;}
  function check(inp){
    var f=inp.form,d=f&&f.querySelector('[name=date]');
    var q='no='+encodeURIComponent(inp.value)+'&fy='+encodeURIComponent(inp.dataset.fy||'')+'&mid='+encodeURIComponent(inp.dataset.mid||'')+'&date='+encodeURIComponent(d?d.value:'');
    inp.dataset.checked=inp.value;
    return fetch('/finance/disburse-check-no?'+q,{credentials:'same-origin'}).then(function(r){return r.json();}).then(function(j){
      var b=box(inp);
      if(j.ok){inp.dataset.bad='';b.textContent='';inp.style.outline='';}
      else{inp.dataset.bad='1';b.textContent=j.msg+' กรุณาใช้เลขอื่น';inp.style.outline='2px solid #e5534b';}
      return j.ok;
    }).catch(function(){return true;});
  }
  document.addEventListener('change',function(e){var t=e.target;if(t.matches&&t.matches('input[data-no-check]'))check(t);},true);
  document.addEventListener('submit',function(e){
    var inp=e.target.querySelector&&e.target.querySelector('input[data-no-check]');if(!inp)return;
    if(inp.dataset.checked===inp.value&&!inp.dataset.bad)return;
    e.preventDefault();e.stopImmediatePropagation();
    if(inp.dataset.checked===inp.value&&inp.dataset.bad){inp.focus();inp.scrollIntoView({block:'center'});return;}
    check(inp).then(function(ok){if(ok){e.target.requestSubmit?e.target.requestSubmit(e.submitter||undefined):e.target.submit();}else{inp.focus();inp.scrollIntoView({block:'center'});}});
  },true);
})();
