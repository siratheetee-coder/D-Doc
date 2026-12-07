(() => {
  'use strict';
  const form=document.getElementById('noticeForm');if(!form)return;
  const initial=JSON.parse(document.getElementById('noticeEditorData').textContent);
  const preview=document.querySelector('[data-notice-preview]'),image=document.getElementById('noticeImage');
  const dialog=preview.querySelector('dialog'),error=document.getElementById('noticeFormError');
  let picture=initial.image_url||'',busy=false;
  const field=name=>form.elements.namedItem(name);
  const validLink=value=>value.startsWith('/')&&!value.startsWith('//')&&!value.includes('\\')&&!/[\x00-\x1f]/.test(value);
  const text=(selector,value)=>{const el=preview.querySelector(selector);if(el)el.textContent=value;};
  function sync(){
    const popup=field('display_mode').value==='popup';preview.classList.toggle('nf-popup-root',popup);dialog.classList.toggle('nf-popup',popup);
    const rows=[...document.querySelectorAll('#itemRows .nt-row')].map(row=>({text:row.querySelector('textarea').value.trim(),href:row.querySelector('input').value.trim()})).filter(row=>row.text);
    const title=field('title').value||'หัวข้อประกาศของคุณ';
    dialog.setAttribute('aria-label',title);text('[data-nf-title]',title);text('[data-nf-detail-title]',title);text('[data-nf-description]',rows.map(r=>r.text).join(' '));
    text('[data-nf-label]',document.querySelector('#kindSel option:checked').textContent);
    const detail=preview.querySelector('[data-nf-detail-text]');detail.replaceChildren();
    rows.forEach(row=>{const p=document.createElement('p');p.textContent=row.text;detail.append(p);if(validLink(row.href)){const a=document.createElement('a');a.className='nf-detail-link';a.href=row.href;a.textContent='ไปดู';a.addEventListener('click',e=>{e.preventDefault();showTarget(row.href);});detail.append(a);}});
    let note=preview.querySelector('[data-nf-note]');if(!note){note=document.createElement('p');note.className='nf-note';note.dataset.nfNote='';detail.after(note);}
    note.textContent=field('note').value;note.hidden=!note.textContent;
    let fullImage=preview.querySelector('[data-nf-detail-image]');if(!fullImage){fullImage=document.createElement('img');fullImage.className='nf-detail-image';fullImage.dataset.nfDetailImage='';preview.querySelector('[data-nf-detail-title]').before(fullImage);}
    const src=picture==='/static/images/announcements/setup-onboarding.png'?picture+'?v=2':picture;
    fullImage.src=src||'/static/images/home3d/a_setup.png';fullImage.alt=title;fullImage.hidden=!picture;
    const thumbnail=preview.querySelector('[data-nf-image]');thumbnail.src=src||'/static/images/home3d/a_setup.png';thumbnail.classList.toggle('nf-uploaded',!!picture);
    const cta=preview.querySelector('[data-nf-cta]'),href=field('cta_href').value.trim();
    cta.hidden=!validLink(href);cta.href=cta.hidden?'#':href;cta.textContent=field('cta_label').value||'รายละเอียดเพิ่มเติม';
    document.getElementById('noticeImageName').textContent=image.files[0]?.name||(picture?'ใช้รูปประกาศที่เลือกไว้':'ยังไม่เลือกรูป ประกาศจะแสดงข้อความ');
    document.getElementById('noticeImageRemove').hidden=!picture;
    document.querySelectorAll('[data-notice-start]').forEach(block=>{block.hidden=field('start_mode').value==='now';block.querySelectorAll('input').forEach(input=>input.disabled=block.hidden);});
    const hint=document.getElementById('noticeScheduleHint');if(hint)hint.textContent=field('start_mode').value==='now'?'กดเผยแพร่แล้วแสดงทันทีจนถึงวันสิ้นสุด':'เริ่มแสดงตามวันและเวลาที่ตั้งไว้';
  }
  function showTarget(href){const status=document.getElementById('noticePreviewStatus');if(status)status.textContent='ปุ่มนี้จะเปิดหน้า '+href+' เมื่อผู้ใช้กดจากประกาศจริง';}
  form.addEventListener('input',sync);form.addEventListener('change',sync);
  new MutationObserver(sync).observe(document.getElementById('itemRows'),{childList:true});
  image.addEventListener('change',()=>{
    error.textContent='';const previous=picture,file=image.files[0];
    if(file&&(file.size>5*1024*1024||!['image/jpeg','image/png','image/webp'].includes(file.type))){error.textContent='ใช้รูป JPG, PNG หรือ WebP ขนาดไม่เกิน 5 MB';image.value='';return;}
    if(!file)return;if(previous.startsWith('blob:'))URL.revokeObjectURL(previous);
    picture=URL.createObjectURL(file);field('preset_image').value='';field('remove_image').value='0';sync();
  });
  document.getElementById('noticeImageRemove').addEventListener('click',()=>{if(picture.startsWith('blob:'))URL.revokeObjectURL(picture);picture='';image.value='';field('preset_image').value='';field('remove_image').value='1';sync();});
  document.getElementById('useSetupNotice').addEventListener('click',()=>{
    const preset=JSON.parse(document.getElementById('noticePromoPreset').textContent);
    field('kind').value=preset.kind;field('kind').dispatchEvent(new Event('change',{bubbles:true}));
    ['title','note','display_mode','cta_label','cta_href'].forEach(name=>{field(name).value=preset[name];field(name).dataset.touched='1';});
    document.getElementById('itemRows').dispatchEvent(new CustomEvent('notice:preset',{detail:preset}));
    if(picture.startsWith('blob:'))URL.revokeObjectURL(picture);picture=preset.image_url;field('preset_image').value='setup-gift';field('remove_image').value='0';image.value='';sync();form.scrollIntoView({behavior:'smooth',block:'start'});field('title').focus();
  });
  preview.querySelector('[data-nf-details]').addEventListener('click',()=>dialog.showModal());
  preview.querySelectorAll('[data-nf-dialog-close]').forEach(button=>button.addEventListener('click',()=>dialog.close()));
  preview.querySelector('[data-nf-cta]').addEventListener('click',e=>{e.preventDefault();showTarget(field('cta_href').value);});
  preview.querySelector('[data-nf-more]')?.addEventListener('click',e=>{const expanded=dialog.classList.toggle('nf-expanded');e.currentTarget.textContent=expanded?'ย่อข้อความประกาศ':'อ่านข้อความประกาศ';e.currentTarget.setAttribute('aria-expanded',String(expanded));});
  document.querySelectorAll('[data-preview-width]').forEach(button=>button.addEventListener('click',()=>{
    const phone=button.dataset.previewWidth==='mobile';preview.closest('.notice-preview-panel').classList.toggle('notice-preview-mobile',phone);dialog.classList.toggle('nf-phone-preview',phone);
    document.querySelectorAll('[data-preview-width]').forEach(b=>b.setAttribute('aria-pressed',String(b===button)));
  }));
  form.addEventListener('submit',async e=>{
    e.preventDefault();if(busy||!form.reportValidity())return;
    const href=field('cta_href').value.trim();if(href&&!validLink(href)){error.textContent='เลือกหน้าในระบบสำหรับปุ่มประกาศ เช่น /support';field('cta_href').focus();return;}
    busy=true;error.textContent='';const buttons=[...form.querySelectorAll('button[type=submit]')],data=new FormData(form);data.set('publish',e.submitter?.value||'1');buttons.forEach(b=>b.disabled=true);
    document.getElementById('noticeSaveStatus').textContent=data.get('publish')==='0'?'กำลังบันทึกร่าง':'กำลังเผยแพร่ประกาศ';
    try{const response=await fetch(form.action,{method:'POST',body:data});const url=new URL(response.url);if(!response.ok||url.searchParams.has('err'))throw Error(url.searchParams.get('err')||'บันทึกไม่สำเร็จ กรุณาลองใหม่');location.assign(response.url);}
    catch(err){error.textContent=err.message;error.scrollIntoView({block:'center',behavior:'smooth'});document.getElementById('noticeSaveStatus').textContent='ข้อมูลที่กรอกยังอยู่ในฟอร์ม';}
    finally{busy=false;buttons.forEach(b=>b.disabled=false);}
  });
  sync();
})();
