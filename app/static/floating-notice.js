(()=>{'use strict';const root=document.querySelector('[data-floating-notice]');if(!root)return;const card=root.querySelector('.nf-card'),launcher=root.querySelector('[data-nf-open]'),dialog=root.querySelector('dialog'),key='ddoc_maint_'+root.dataset.key;
if(root.dataset.popup==='1'){
  const popupKey='ddoc_popup_'+root.dataset.scope+'_'+root.dataset.key;
  let remembered=false,opened=false,previousFocus=null;
  try{remembered=localStorage.getItem(popupKey)==='1'}catch(e){}
  function remember(){remembered=true;try{localStorage.setItem(popupKey,'1')}catch(e){}}
  function expired(){return Date.now()>=Number(root.dataset.expires)}
  function open(manual=false){if(expired())return;if(!manual&&(remembered||opened||document.querySelector('dialog[open],.support-chat.open,.sb-overlay.open')))return;previousFocus=document.activeElement;dialog.showModal();opened=true;document.body.classList.add('nf-popup-open')}
  function close(){remember();dialog.close()}
  dialog.addEventListener('close',()=>{remember();document.body.classList.remove('nf-popup-open');previousFocus?.focus?.({preventScroll:true})});
  dialog.addEventListener('cancel',remember);
  root.querySelectorAll('[data-nf-dialog-close],[data-nf-close]').forEach(b=>b.addEventListener('click',close));
  root.querySelector('[data-nf-cta]')?.addEventListener('click',remember);
  root.querySelector('[data-nf-read-only]')?.addEventListener('click',()=>root.querySelector('[data-nf-more]')?.click());
  root.querySelector('[data-nf-more]')?.addEventListener('click',e=>{const expanded=dialog.classList.toggle('nf-expanded');e.currentTarget.textContent=expanded?'ย่อข้อความประกาศ':'อ่านข้อความประกาศ';e.currentTarget.setAttribute('aria-expanded',String(expanded))});
  document.addEventListener('click',e=>{const button=e.target.closest('[data-open-announcement]');if(button){e.preventDefault();document.getElementById('bellPanel')?.classList.remove('open');open(true)}});
  if(root.dataset.autoOpen==='1')setTimeout(()=>open(),450);
  function checkExpiry(){if(expired()){if(dialog.open)dialog.close();root.remove();document.querySelectorAll('[data-open-announcement]').forEach(b=>b.remove());clearInterval(timer)}}
  const timer=setInterval(checkExpiry,15000);window.addEventListener('focus',checkExpiry);return;
}
let collapsed=false,queued=false;
function collapse(remember){collapsed=true;card.hidden=true;launcher.hidden=false;if(remember)try{localStorage.setItem(key,'1')}catch(e){}}
function expand(){collapsed=false;card.hidden=false;launcher.hidden=true;try{localStorage.removeItem(key)}catch(e){}schedule()}
try{if(localStorage.getItem(key)==='1')collapse(false)}catch(e){}
root.querySelectorAll('[data-nf-minimize],[data-nf-close]').forEach(b=>b.onclick=()=>collapse(true));launcher.onclick=expand;root.querySelector('[data-nf-details]').onclick=()=>dialog.showModal();root.querySelectorAll('[data-nf-dialog-close]').forEach(b=>b.onclick=()=>dialog.close());
document.addEventListener('click',e=>{if(e.target.closest('[data-open-announcement]')){e.preventDefault();dialog.showModal()}});
function update(){queued=false;if(Date.now()>=Number(root.dataset.expires)){root.remove();return}let offset=16;document.querySelectorAll('#floating-save-dock,.aw-footer,.ck-foot,.save-fab,.ss-savebar').forEach(el=>{const r=el.getBoundingClientRect(),s=getComputedStyle(el);if(!el.hidden&&s.display!=='none'&&s.visibility!=='hidden'&&r.height&&r.top>=innerHeight/2&&r.top<innerHeight&&r.bottom>0)offset=Math.max(offset,innerHeight-r.top+12)});const value=offset+'px';if(root.style.getPropertyValue('--nf-bottom')!==value)root.style.setProperty('--nf-bottom',value);const keyboard=window.visualViewport&&innerHeight-visualViewport.height>140;const blocked=[...document.querySelectorAll('dialog[open],.sb-overlay.open,.nt-ov:not([hidden]),.ai-panel.open,.support-chat.open')].some(el=>!root.contains(el)&&el.getClientRects().length&&getComputedStyle(el).visibility!=='hidden');const hide=!!keyboard||blocked;if(root.hidden!==hide)root.hidden=hide;}
function schedule(){if(!queued){queued=true;requestAnimationFrame(update)}}window.addEventListener('resize',schedule);window.addEventListener('scroll',schedule,{passive:true,capture:true});window.visualViewport?.addEventListener('resize',schedule);document.addEventListener('focusin',e=>{if(!root.contains(e.target)&&e.target.matches('input,textarea,select,[contenteditable=true]'))collapse(false);schedule()});new MutationObserver(schedule).observe(document.body,{subtree:true,childList:true,attributes:true,attributeFilter:['hidden','open','class']});setInterval(schedule,30000);schedule();})();
