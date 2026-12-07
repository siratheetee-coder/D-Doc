(() => {
  'use strict';
  const allowed = /\.(xlsx|csv|pdf|png|jpe?g|webp)$/i;
  const maxFile = 15 * 1024 * 1024;
  document.querySelectorAll('[data-file-picker]').forEach(picker => {
    const input = picker.querySelector('input[type=file]'), button = picker.querySelector('[data-file-pick]');
    const list = picker.querySelector('[data-file-list]'), error = picker.querySelector('[data-file-error]');
    const drop = picker.querySelector('[data-file-drop]');
    let files = [];
    function sync() {
      if (typeof DataTransfer === 'function') {
        const transfer = new DataTransfer();files.forEach(file=>transfer.items.add(file));input.files=transfer.files;
      }
      list.replaceChildren();picker.classList.toggle('has-files', files.length>0);
      button.textContent=files.length?'แนบไฟล์เพิ่ม':'แนบไฟล์';
      files.forEach((file,index)=>{
        const row=document.createElement('div');row.className='ss-chosen-file';
        const icon=document.createElement('span');icon.className='ss-chosen-icon';icon.textContent=file.name.split('.').pop().toUpperCase();icon.setAttribute('aria-hidden','true');
        const text=document.createElement('span');text.className='ss-chosen-name';
        const name=document.createElement('b');name.textContent=file.name;
        const size=document.createElement('small');size.textContent=file.size>=1048576?(file.size/1048576).toFixed(1)+' MB':Math.max(1,Math.round(file.size/1024))+' KB';text.append(name,size);
        const status=document.createElement('span');status.className='ss-file-ready';status.textContent='✓ พร้อมส่ง';
        const remove=document.createElement('button');remove.type='button';remove.className='ss-remove-file';remove.setAttribute('aria-label','เอาไฟล์ '+file.name+' ออก');
        remove.innerHTML='<svg class="ss-icon" aria-hidden="true"><use href="#ic-trash"/></svg>';
        remove.addEventListener('click',()=>{files.splice(index,1);error.textContent='';if(typeof DataTransfer!=='function'){input.value='';files=[];}sync();});
        row.append(icon,text,status,remove);list.append(row);
      });
      input.dispatchEvent(new CustomEvent('setup:files',{bubbles:true}));
    }
    function accept(incoming) {
      error.textContent='';const combined=typeof DataTransfer==='function'?[...files]:[];
      for(const file of incoming){
        if(!allowed.test(file.name)){error.textContent='ใช้ Excel .xlsx, CSV, PDF หรือรูป PNG/JPG/WebP';sync();return;}
        if(!file.size||file.size>maxFile){error.textContent='ไฟล์ต้องมีข้อมูลและขนาดไม่เกิน 15 MB';sync();return;}
        if(!combined.some(x=>x.name===file.name&&x.size===file.size&&x.lastModified===file.lastModified))combined.push(file);
      }
      const others=[...(input.form?.querySelectorAll('input[type=file]')||[])].filter(x=>x!==input&&!x.disabled).flatMap(x=>[...x.files]);
      if(combined.length+others.length>15||[...combined,...others].reduce((sum,x)=>sum+x.size,0)>50*1024*1024){error.textContent='แนบได้สูงสุด 15 ไฟล์ รวมไม่เกิน 50 MB ต่อครั้ง';sync();return;}
      files=combined;sync();
    }
    button.addEventListener('click',()=>input.click());input.addEventListener('change',()=>accept([...input.files]));
    ['dragenter','dragover'].forEach(event=>drop.addEventListener(event,e=>{e.preventDefault();drop.classList.add('dragging');}));
    ['dragleave','drop'].forEach(event=>drop.addEventListener(event,e=>{e.preventDefault();drop.classList.remove('dragging');}));
    drop.addEventListener('drop',e=>{if(typeof DataTransfer==='function')accept([...e.dataTransfer.files]);});
  });
  const form=document.querySelector('[data-setup-new]');if(!form)return;
  let step=0;const pages=[...form.querySelectorAll('[data-step]')],tabs=[...form.querySelectorAll('[data-step-target]')];
  const selected=()=>[...form.querySelectorAll('[name=scopes]:checked')];
  const contact=form.elements.contact_id,chooser=form.querySelector('[data-contact-selector]');
  form.querySelector('[data-contact-change]').addEventListener('click',()=>{chooser.hidden=!chooser.hidden;if(!chooser.hidden)contact.focus();});
  contact.addEventListener('change',()=>{const option=contact.selectedOptions[0];form.elements.contact_name.value=option.dataset.contactName;form.querySelector('[data-contact-display]').textContent=option.dataset.contactName;form.elements.contact_email.value=option.dataset.contactEmail||'';chooser.hidden=true;});
  function fieldsOK(){const page=pages[step];if(step===0&&!selected().length){page.querySelector('[data-step-error]').textContent='เลือกข้อมูลอย่างน้อย 1 ประเภทก่อน';return false;}for(const el of page.querySelectorAll('input:not([type=file]),select,textarea')){if(!el.checkValidity()){el.reportValidity();return false;}}return true;}
  function review(){const box=form.querySelector('[data-review-summary]');box.replaceChildren();const rows=[['ข้อมูลที่เลือก',selected().map(x=>x.closest('label').querySelector('b').textContent).join(', ')],['ผู้ประสานงาน',form.elements.contact_name.value],['เบอร์โทร',form.elements.contact_phone.value],['อีเมล',form.elements.contact_email.value],['ไฟล์แนบ',`${[...form.querySelectorAll('input[type=file]')].filter(x=>!x.disabled).reduce((n,x)=>n+x.files.length,0)} ไฟล์`],['รายละเอียดเพิ่มเติม',form.elements.note.value||'ไม่มี'],['ค่าบริการ','ฟรี']];for(const[label,value]of rows){const row=document.createElement('div');row.className='ss-review-row';const a=document.createElement('span'),b=document.createElement('b');a.textContent=label;b.textContent=value;row.append(a,b);box.append(row);}}
  function show(index){step=index;pages.forEach((page,i)=>page.hidden=i!==index);tabs.forEach((tab,i)=>{tab.classList.toggle('active',i===index);tab.setAttribute('aria-current',i===index?'step':'false');});form.querySelector('[data-prev]').hidden=index===0;form.querySelector('[data-next]').hidden=index===2;form.querySelector('[data-send]').hidden=index!==2;if(index===2)review();}
  function update(){const checked=selected(),keys=checked.map(x=>x.value);form.querySelector('[data-scope-count]').textContent=keys.length;let count=0;for(const block of form.querySelectorAll('[data-scope-file]')){const active=keys.includes(block.dataset.scopeFile);block.hidden=!active;const input=block.querySelector('input[type=file]');input.disabled=!active;if(active)count+=input.files.length;}form.querySelector('[data-file-count]').textContent=count;const labels=form.querySelector('[data-selected-labels]');labels.replaceChildren();checked.forEach(input=>{const label=document.createElement('span');label.textContent=input.closest('label').querySelector('b').textContent;labels.append(label);});form.querySelector('[data-step-error]').textContent='';}
  form.addEventListener('change',update);form.addEventListener('setup:files',update);
  form.querySelector('[data-next]').addEventListener('click',()=>{if(fieldsOK())show(step+1);});form.querySelector('[data-prev]').addEventListener('click',()=>show(step-1));
  tabs.forEach((tab,i)=>tab.addEventListener('click',()=>{if(i<step)show(i);else if(i===step+1&&fieldsOK())show(i);}));
  form.addEventListener('submit',e=>{if(e.submitter?.value==='draft'){if(!selected().length){e.preventDefault();show(0);fieldsOK();}return;}if(step!==2){e.preventDefault();if(fieldsOK())show(step+1);}});
  update();show(0);
})();
