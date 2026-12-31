// ใช้ร่วมกัน: ลองเร็ว (FAST=1) และอัดจริง
const {chromium}=require('playwright');const fs=require('fs');
const FAST=process.env.FAST==='1',D=process.env.OUT;fs.mkdirSync(D,{recursive:true});
(async()=>{const b=await chromium.launch({args:['--force-device-scale-factor=2']});
const c=await b.newContext({viewport:{width:390,height:760},deviceScaleFactor:2,isMobile:true,hasTouch:true,acceptDownloads:true,locale:'th-TH'});
const p=await c.newPage();p.on('pageerror',e=>console.log('ERR',e.message));p.on('dialog',d=>{console.log('DIALOG',d.message());d.accept()});
const w=ms=>p.waitForTimeout(FAST?Math.min(ms,60):ms);
await c.addInitScript(()=>{addEventListener('pointerdown',e=>{const d=document.createElement('div');d.style.cssText=`position:fixed;left:${e.clientX-24}px;top:${e.clientY-24}px;width:48px;height:48px;border-radius:50%;background:rgba(245,158,11,.5);border:3px solid #f59e0b;z-index:2147483647;pointer-events:none;transition:transform .45s,opacity .45s`;document.documentElement.appendChild(d);requestAnimationFrame(()=>requestAnimationFrame(()=>{d.style.transform='scale(1.6)';d.style.opacity='0'}));setTimeout(()=>d.remove(),500)},true)});
await p.goto('http://127.0.0.1:8766/login');await p.fill('input[name=username]','demo@example.com');await p.fill('input[name=password]','Demo12345!');await Promise.all([p.waitForNavigation(),p.press('input[name=password]','Enter')]);
await p.goto('http://127.0.0.1:8766/procurement/new');await p.waitForTimeout(800);
let n=0;const shot=async k=>{if(FAST)await p.screenshot({path:`${D}/${String(++n).padStart(2,'0')}_${k}.png`})};
const ev=[];let t0;const mark=k=>{ev.push([k,(Date.now()-t0)/1000])};
const view=async l=>{await l.evaluate(e=>e.scrollIntoView({block:'center',behavior:'smooth'}));await w(650)};
const tap=async(l,pre=700)=>{l=typeof l==='string'?p.locator(l).first():l;await view(l);await w(pre);await l.tap()};
const type=async(s,t,cps=3)=>{const l=typeof s==='string'?p.locator(s).first():s;await tap(l,500);await w(300);for(const ch of t){await p.keyboard.insertText(ch);await w(1000/cps+(Math.random()-.5)*80)}};
let cdp,frames=[];
if(!FAST){cdp=await c.newCDPSession(p);cdp.on('Page.screencastFrame',async f=>{frames.push([f.metadata.timestamp,f.data]);await cdp.send('Page.screencastFrameAck',{sessionId:f.sessionId}).catch(()=>{})});await cdp.send('Page.startScreencast',{format:'jpeg',quality:92,maxWidth:780,maxHeight:1520,everyNthFrame:1});await p.waitForTimeout(800)}
await shot('choose');t0=Date.now();
await tap('.choose-card',500);mark('start');await p.waitForLoadState('load');await w(900);await shot('s0');
mark('subject');await type('[name=subject]','วัสดุสำนักงาน');await type('[name=purpose]','ใช้ในการเรียนการสอน');await shot('s0b');
const next=()=>p.locator('.pf-nav button:visible,.pf-nav .btn:visible').filter({hasText:'ถัดไป'}).first();
await tap(next());await w(900);await shot('s1');
mark('vendor');await type('#vendorInput','ร้านตัวอย่างพาณิชย์');await shot('s1b');
const up=p.locator('label:has(input[onchange^="ocrItems"])').first();await view(up);await w(700);mark('upload');
const [fc]=await Promise.all([p.waitForEvent('filechooser'),up.tap()]);await w(2800);await fc.setFiles(process.cwd()+'/list.png');
await p.waitForFunction(()=>document.querySelectorAll('#items tbody tr').length===3);mark('items');await w(900);await view(p.locator('#items'));await w(1500);await shot('s1c');
const units=p.locator('#items [name=item_unit]');for(const[i,u]of['รีม','ด้าม','แฟ้ม'].entries())await type(units.nth(i),u);mark('units');await shot('s1d');
await tap(next());await w(900);await shot('s2');mark('people');
const pick=async(s,part,full)=>{await type(s,part);await w(600);await p.locator(s).first().evaluate((e,v)=>{e.value=v;e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}))},full);await w(500)};
await pick('[name=member_name]','นายสม','นายสมมติ ใจดี');await pick('[name=spec_member_name]','นางสาว','นางสาวตัวอย่าง รักเรียน');await shot('s2b');
await tap(next());await w(1200);await shot('s3');mark('review');await p.evaluate(()=>scrollTo({top:0}));await w(2200);
await tap(p.locator('#procForm button[type=submit]:visible').first());await p.waitForURL(/procurement\/\d+/);await p.waitForLoadState('load');mark('saved');await w(900);await shot('d');
await tap('.btn-bundle',800);await p.waitForURL(/bundle/);await p.waitForLoadState('load');await w(900);await shot('b');mark('bundle');
await tap(p.locator('a',{hasText:'เลือกทั้งหมด'}));await w(700);await shot('b2');
const [dl]=await Promise.all([p.waitForEvent('download',{timeout:20000}).catch(async e=>{await shot('fail');throw e}),(async()=>{await tap(p.locator('button.btn.green[type=submit]'));mark('press');await w(300);await shot('b3');const ok=p.locator('.nt-ov:visible button',{hasText:'รับทราบ'});if(await ok.isVisible().catch(()=>false)){await w(700);await ok.tap()}})()]);
await dl.saveAs(D+'/out.docx');mark('done');console.log(dl.suggestedFilename());await p.waitForTimeout(1500);await shot('end');
if(!FAST){await cdp.send('Page.stopScreencast');fs.mkdirSync(D+'/r',{recursive:true});const s=frames.map(f=>f[0]);frames.forEach((f,i)=>fs.writeFileSync(`${D}/r/${String(i).padStart(5,'0')}.jpg`,Buffer.from(f[1],'base64')));fs.writeFileSync(D+'/ts.json',JSON.stringify({t0:t0/1000,s}))}
fs.writeFileSync(D+'/ev.json',JSON.stringify(ev));console.log(ev.map(e=>e[0]+' '+e[1].toFixed(1)).join(' | '),frames.length);await b.close()})().catch(e=>{console.log('FAIL',e.message.slice(0,600));process.exit(1)})
