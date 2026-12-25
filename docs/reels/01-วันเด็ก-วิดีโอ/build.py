# -*- coding: utf-8 -*-
"""คลิปวันเด็ก/ปีใหม่ 1080x1920 · safe zone y 330..1600 · หน้าตาตามคลิปเงินบริจาค"""
import json, subprocess
from pathlib import Path
P=Path(__file__).parent
LEAD,GAP=.25,.3
CUT=[6.55,10.55,20.27,25.5,38.2]      # กลางช่วงเงียบระหว่างฉาก
VOICE=51.33
def T(t): return round(LEAD+t+GAP*sum(c<t for c in CUT),3)
B=[0]+[round(T(c)+GAP/2,2) for c in CUT]
ENDAT=round(T(VOICE)+.15,2); TOTAL=round(ENDAT+4.5,2)
js,sfx,html=[],[],[]
J=js.append
def fx(n,t,v): sfx.append((n,round(t,2),v))
def pop(s,t,sc=.7,snd=None,v=.22):
    J(f'tl.fromTo("{s}",{{opacity:0,scale:{sc},y:30}},{{opacity:1,scale:1,y:0,duration:.42,ease:"back.out(2)"}},{t:.2f});')
    if snd: fx(snd,t,v)
def rise(s,t,y=70,snd=None):
    J(f'tl.fromTo("{s}",{{opacity:0,y:{y}}},{{opacity:1,y:0,duration:.5,ease:"power3.out"}},{t:.2f});')
    if snd: fx(snd,t,.2)
def slide(s,t,x=-140,snd="tick"):
    J(f'tl.fromTo("{s}",{{opacity:0,x:{x}}},{{opacity:1,x:0,duration:.45,ease:"back.out(1.5)"}},{t:.2f});')
    if snd: fx(snd,t,.24)
def out(s,t): J(f'tl.to("{s}",{{opacity:0,duration:.22}},{t:.2f});')
def scene(i,a,b,first=False):
    if first: pass
    else: J(f'tl.fromTo("#{i}",{{opacity:0}},{{opacity:1,duration:.25}},{a:.2f});')
    if b: J(f'tl.to("#{i}",{{opacity:0,duration:.25}},{b-.25:.2f});')
def loop(s,y,d,a,b):
    n=max(1,int((b-a)/d)); J(f'tl.to("{s}",{{y:"+={y}",duration:{d},repeat:{n},yoyo:true,ease:"sine.inOut"}},{a:.2f});')

# ---- ไอคอน
def svg(b,s,vb="0 0 120 120"): return f'<svg viewBox="{vb}" width="{s}" height="{s}">{b}</svg>'
BANNER='<path d="M14 10V112M106 10V112" stroke="#94a3b8" stroke-width="7" stroke-linecap="round"/><rect x="14" y="22" width="92" height="56" rx="5" fill="#f43f5e"/><rect x="14" y="22" width="92" height="12" fill="#fb7185"/><rect x="30" y="44" width="60" height="8" rx="4" fill="#fff"/><rect x="40" y="59" width="40" height="7" rx="3.5" fill="#fecdd3"/>'
FLOWER='<path d="M60 62V112" stroke="#22c55e" stroke-width="7" stroke-linecap="round"/><path d="M60 98C42 98 34 88 32 78C48 78 58 86 60 98Z" fill="#22c55e"/><path d="M60 92C78 92 86 82 88 72C72 72 62 80 60 92Z" fill="#4ade80"/>'+"".join(f'<ellipse cx="60" cy="20" rx="12" ry="17" fill="#f472b6" transform="rotate({k*60} 60 42)"/>' for k in range(6))+'<circle cx="60" cy="42" r="12" fill="#fde047"/>'
BUNT='<path d="M4 24Q60 58 116 24" stroke="#e2e8f0" stroke-width="4" fill="none"/><path d="M12 28L34 37L18 62Z" fill="#fbbf24"/><path d="M38 38L62 41L48 68Z" fill="#2dd4bf"/><path d="M66 41L90 36L82 64Z" fill="#fb7185"/><path d="M93 35L112 26L110 52Z" fill="#60a5fa"/><circle cx="34" cy="92" r="15" fill="#f472b6"/><circle cx="62" cy="98" r="15" fill="#a78bfa"/><circle cx="90" cy="92" r="15" fill="#fbbf24"/>'
SNACK='<path d="M26 14H94L90 26L98 100L92 110H28L22 100L30 26Z" fill="#f59e0b"/><path d="M26 14H94L90 26H30Z" fill="#fcd34d"/><path d="M22 100L28 110H92L98 100Z" fill="#fcd34d"/><circle cx="60" cy="64" r="24" fill="#fff7ed"/><circle cx="60" cy="64" r="15" fill="#d97706"/><circle cx="55" cy="60" r="3" fill="#78350f"/><circle cx="66" cy="62" r="3" fill="#78350f"/><circle cx="59" cy="71" r="3" fill="#78350f"/>'
GIFT='<rect x="18" y="52" width="84" height="58" rx="6" fill="#8b5cf6"/><rect x="12" y="36" width="96" height="22" rx="6" fill="#a78bfa"/><rect x="52" y="36" width="16" height="74" fill="#fde047"/><path d="M60 36C44 36 34 28 38 18C44 8 58 20 60 36C62 20 76 8 82 18C86 28 76 36 60 36Z" fill="none" stroke="#fde047" stroke-width="8"/>'
PAPER='<rect x="34" y="12" width="66" height="86" rx="5" fill="#94a3b8"/><rect x="20" y="22" width="68" height="88" rx="5" fill="#f8fafc"/><rect x="30" y="36" width="36" height="8" rx="4" fill="#60a5fa"/><rect x="30" y="54" width="48" height="6" rx="3" fill="#cbd5e1"/><rect x="30" y="68" width="48" height="6" rx="3" fill="#cbd5e1"/><rect x="30" y="82" width="30" height="6" rx="3" fill="#cbd5e1"/><path d="M76 94L104 50L114 57L86 101L73 106Z" fill="#fbbf24"/>'
CART='<path d="M8 20H26L40 78H94L108 36H31" stroke="#5eead4" stroke-width="9" fill="none" stroke-linejoin="round" stroke-linecap="round"/><circle cx="48" cy="98" r="10" fill="#5eead4"/><circle cx="86" cy="98" r="10" fill="#5eead4"/>'
DOC='<path d="M22 8H78L100 30V112H22Z" fill="#f8fafc"/><path d="M78 8V30H100Z" fill="#94a3b8"/><rect x="34" y="44" width="54" height="7" rx="3.5" fill="#64748b"/><rect x="34" y="60" width="54" height="7" rx="3.5" fill="#94a3b8"/><rect x="34" y="76" width="34" height="7" rx="3.5" fill="#94a3b8"/>'
CK='<i class="ck"><svg viewBox="0 0 40 40" width="44" height="44"><path d="M8 21L17 30L33 11" stroke="#03210f" stroke-width="6" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg></i>'

# 1 hook (เฟรมแรกต้องเห็นหัวข้อเลย ใช้เป็นหน้าปก)
html.append(f'''<div id="s1" class="sc" style="opacity:1"><div id="t1" class="big" style="top:380px;font-size:104px">ซื้อของจัดงาน<br><span class="am">วันเด็ก วันปีใหม่</span></div>
<div class="fl" id="i1" style="left:90px;top:740px">{svg(BANNER,250)}</div><div class="fl" id="i2" style="left:420px;top:700px">{svg(GIFT,240)}</div><div class="fl" id="i3" style="left:745px;top:740px">{svg(SNACK,240)}</div>
<div class="fl" id="i4" style="left:250px;top:965px">{svg(FLOWER,210)}</div><div class="fl" id="i5" style="left:620px;top:965px">{svg(PAPER,210)}</div>
<div id="k1" class="chip c-j" style="top:1255px"><span>ทำเอกสารแบบไหนได้บ้าง?</span></div></div>''')
scene("s1",0,B[1],True); J('tl.fromTo("#t1",{scale:1.06},{scale:1,duration:.5,ease:"power2.out"},0);'); fx("whoosh",.05,.2)
for k in range(5): loop(f"#i{k+1}",(-16,14,-14,12,-12)[k],.9+k*.07,0,B[1]-.3)
J(f'tl.fromTo("#k1 span",{{scale:1}},{{scale:1.07,duration:.25,yoyo:true,repeat:1}},{T(3.84):.2f});'); fx("pop",T(3.84),.24)

# 2
html.append(f'''<div id="s2" class="sc"><div id="t2" class="big" style="top:420px;font-size:86px">ของที่ซื้อ<br><span class="am">เอาไปใช้ทำอะไร?</span></div>
<div id="o1" class="gl opt" style="left:90px;top:760px">{svg(BANNER,190)}<b>ใช้จัดงาน</b></div><div id="o2" class="gl opt" style="left:570px;top:760px">{svg(GIFT,190)}<b>แจกเด็ก<br>หรือทำสื่อ</b></div></div>''')
scene("s2",B[1],B[2]); pop("#t2",T(6.8),snd="pop"); slide("#o1",T(8.6),-160,"whoosh"); slide("#o2",T(9.36),160,"whoosh")

# 3
html.append(f'''<div id="s3" class="sc"><div id="h3" class="chip c-j" style="top:365px"><span>1. ของที่ใช้จัดงาน</span></div>
'''+"".join(f'<div id="r3{k}" class="row t" style="top:{505+k*170}px">{svg(ic,96)}<b>{t}</b>{CK}</div>' for k,(ic,t) in enumerate([(BANNER,"ป้ายไวนิล"),(FLOWER,"ดอกไม้"),(BUNT,"ของตกแต่งสถานที่")]))+
'''<div id="m3" class="big" style="top:1040px;font-size:58px">ครั้งหนึ่งไม่เกิน <span class="am">10,000 บาท</span></div><div id="w3" class="chip c-k" style="top:1160px"><span style="font-size:96px">ว.119 ตาราง 1</span></div></div>''')
scene("s3",B[2],B[3]); pop("#h3",T(10.75),snd="pop")
for k,t in enumerate((12.56,13.52,14.4)): slide(f"#r3{k}",T(t))
pop("#m3",T(16.1)); pop("#w3",T(18.24),1.6,"thud",.28)

# 4
days="".join(f'<u id="d{k}">{k+1}</u>' for k in range(5))
html.append(f'''<div id="s4" class="sc"><div id="a4" class="row t tall" style="top:400px">{svg(CART,150)}<b><small>ขั้นที่ 1</small>ซื้อก่อนได้เลย</b></div>
<div id="v4" class="dn" style="top:628px">▼</div><div id="b4" class="row a tall" style="top:725px">{svg(DOC,150)}<b><small>ขั้นที่ 2</small>รายงานขอความ<br>เห็นชอบจาก ผอ.</b></div>
<div id="c4" class="big" style="top:1025px;font-size:62px">ภายใน <span class="am">5 วันทำการ</span></div><div class="days">{days}</div></div>''')
scene("s4",B[3],B[4]); slide("#a4",T(20.56),-160,"whoosh"); pop("#v4",T(21.64)); slide("#b4",T(21.84),160,"whoosh"); pop("#c4",T(24.2))
for k in range(5): pop(f"#d{k}",T(24.35)+k*.17,.4,"tick",.26)

# 5
html.append(f'''<div id="s5" class="sc"><div id="h5" class="chip c-k" style="top:365px"><span>2. ของแจกเด็ก และของทำสื่อ</span></div><div id="g5">'''+
"".join(f'<div id="r5{k}" class="row a" style="top:{540+k*200}px">{svg(ic,116)}<b>{t}</b></div>' for k,(ic,t) in enumerate([(SNACK,"ขนมแจกเด็ก"),(GIFT,"ของรางวัล"),(PAPER,"กระดาษทำสื่อ ใบงาน")]))+
f'''</div><div id="p5a" class="gl opt o5" style="left:70px;top:520px"><small>จัดซื้อ</small><b class="xl tq">แบบปกติ</b><small>เฉพาะเจาะจง</small></div><div id="or5" class="or">หรือ</div>
<div id="p5b" class="gl opt o5" style="left:570px;top:520px"><small>ซื้อไม่เกิน 50,000 บาท</small><b class="xl am">ว.804</b><small>เฉพาะซื้อ ไม่รวมจ้าง</small></div>
<div id="q5" class="paper"><div class="pl" style="width:60%"></div><div class="pl"></div><div class="pl" style="width:86%"></div><div id="st5" class="stamp">เห็นชอบ</div></div>
<div id="n5" class="big" style="top:1280px;font-size:64px">ผอ. <span class="am">เห็นชอบก่อน</span> แล้วค่อยซื้อ</div></div>''')
scene("s5",B[4],B[5]); pop("#h5",T(25.7),snd="pop")
for k,t in enumerate((26.08,27.16,28.16)): slide(f"#r5{k}",T(t))
out("#g5",T(30.2)); pop("#p5a",T(30.6),snd="pop"); pop("#or5",T(31.84)); pop("#p5b",T(32.1),snd="pop")
J(f'tl.fromTo("#p5b b",{{scale:1}},{{scale:1.15,duration:.22,yoyo:true,repeat:1}},{T(34.24):.2f});'); fx("tick",T(34.24),.24)
rise("#q5",T(35.76),90,"whoosh"); pop("#n5",T(36.24)); pop("#st5",T(36.9),2.2,"thud",.32)

# 6 หน้าระบบจริง
SW=940; q=SW/838
def hl(i,x,y,w,h): return f'<div id="{i}" class="hl" style="left:{x*q-4:.0f}px;top:{y*q-4:.0f}px;width:{w*q+8:.0f}px;height:{h*q+8:.0f}px"></div>'
html.append(f'''<div id="s6" class="sc"><div id="h6" class="chip c-j" style="top:350px"><span>ในระบบ Easy Ekkasan</span></div>
<div id="g6" class="shot" style="top:500px;height:{756*q+40:.0f}px"><div class="in"><img src="grid.png" style="width:{SW}px">{hl("l1",0,0,409,238)}{hl("l3",0,258,409,238)}{hl("l2",429,0,409,238)}</div></div>
<div id="f6" class="shot" style="top:615px"><div class="in" style="padding-bottom:10px"><div class="cp">ชุดเอกสารจัดซื้อ (แบบปกติ)</div><img src="docs.png" style="width:{SW}px"></div></div>
<div id="t6" class="big" style="top:500px;font-size:62px">กรอกครั้งเดียว <span class="am">ได้ครบชุด</span></div>
<div id="n6" class="note">หน้าจอจริงของระบบ ใช้ข้อมูลสมมติ</div></div>''')
scene("s6",B[5],T(47.3)); pop("#h6",T(38.45),snd="pop"); rise("#g6",T(39.7),100,"whoosh"); rise("#n6",T(40),20)
for i,t in (("l1",41.28),("l3",42.2),("l2",43.4)): pop("#"+i,T(t),1.12,"tick",.26)
out("#g6",T(44.35)); pop("#t6",T(44.56),snd="pop"); rise("#f6",T(45.8),100,"whoosh")
CTA=f'<img class="logo" src="logo-ekkasan.png">'
html.append(f'''<div id="s7" class="sc"><div class="cta" id="lg" style="top:470px">{CTA}</div><div id="p7" class="cta" style="top:770px"><span class="pill">ทดลองใช้ฟรี 30 วัน</span></div><div id="u7" class="cta url" style="top:930px">easy-ekkasan.com</div>
<div id="ref" class="cta ref" style="top:1110px">อ้างอิง<br>หนังสือ ด่วนที่สุด ที่ กค (กวจ) 0405.2/ว 119 ลงวันที่ 7 มีนาคม 2561<br>หนังสือ ที่ กค (กวจ) 0405.2/ว 804 ลงวันที่ 12 พฤศจิกายน 2568<br>ระเบียบกระทรวงการคลังว่าด้วยการจัดซื้อจัดจ้างฯ พ.ศ. 2560 ข้อ 22</div></div>''')
scene("s7",T(47.3),None); pop("#lg",T(47.35),.5); pop("#p7",T(47.5),snd="ding",v=.26); rise("#u7",T(49.6),50,"pop"); rise("#ref",ENDAT,20)

# ซับ (เริ่ม, จบ เวลาในไฟล์เสียง)
C=[("ใกล้ช่วงกิจกรรมแล้ว",0,1.44),("ซื้อของจัดงานวันเด็ก วันปีใหม่",1.52,3.78),("ทำเอกสารจัดซื้อจัดจ้างรูปแบบไหนได้บ้าง",3.84,6.4),
("ก่อนอื่นเลยต้องดูก่อนว่า",6.72,8.5),("ของที่ซื้อ เอาไปใช้ทำอะไร",8.6,10.5),
("ถ้าเป็นของที่ใช้จัดงาน",10.72,12.2),("เช่น ป้ายไวนิล ดอกไม้",12.24,14.26),("หรือของตกแต่งสถานที่",14.28,15.88),("และซื้อครั้งหนึ่งไม่เกิน 10,000 บาท",15.96,17.96),("ใช้ ว.119 ตาราง 1 ได้ครับ",18,20.2),
("โดยซื้อก่อนได้เลย",20.4,21.6),("แล้วรายงานขอความเห็นชอบจาก ผอ.",21.64,24.15),("ภายใน 5 วันทำการครับ",24.2,25.4),
("แต่ถ้าเป็นขนมแจกเด็ก ของรางวัล",25.68,27.96),("หรือกระดาษสำหรับทำสื่อและใบงาน",28,30.2),("สามารถจัดซื้อแบบปกติ",30.28,31.8),("หรือถ้าซื้อครั้งหนึ่งไม่เกิน 50,000 บาท",31.84,33.96),("ใช้ ว.804 ก็ได้",34,35.7),("โดยต้องให้ ผอ. เห็นชอบก่อนซื้อนะครับ",35.76,38.1),
("ในระบบ อีซี่เอกสาร",38.4,39.88),("เลือกรูปแบบจัดซื้อได้",39.92,41.14),("ทั้งแบบปกติ ว.119 และ ว.804",41.16,44.5),("กรอกข้อมูลครั้งเดียว",44.56,45.8),("ออกเอกสารได้ครบชุด",45.84,47.3),("ทดลองใช้ฟรี 30 วัน",47.36,49),("ได้ที่ อีซี่เอกสาร.com ครับ",49.04,51.33)]
for i,(t,a,b) in enumerate(C):
    html.append(f'<div class="cap"><span id="cp{i}">{t}</span></div>')
    J(f'tl.fromTo("#cp{i}",{{opacity:0,y:12}},{{opacity:1,y:0,duration:.12}},{T(a+.01):.2f});tl.to("#cp{i}",{{opacity:0,duration:.06}},{T(b)-.03:.2f});')

CSS="".join(f"@font-face{{font-family:Prompt;src:url(Prompt-{w}.ttf);font-weight:{n}}}" for w,n in (("Regular",400),("Medium",500),("SemiBold",600),("Bold",700)))+'''
*{margin:0;padding:0;box-sizing:border-box}html,body{width:1080px;height:1920px;overflow:hidden}
body{font-family:Prompt;color:#fff;background:radial-gradient(circle at 18% 38%,rgba(29,78,216,.5),transparent 48%),radial-gradient(circle at 88% 74%,rgba(13,148,136,.44),transparent 46%),#0b1220}
.sc{position:absolute;inset:0;opacity:0}.am{color:#fbbf24}.tq{color:#5eead4}
.big{position:absolute;left:40px;right:40px;text-align:center;font-weight:700;line-height:1.28}
.fl{position:absolute;filter:drop-shadow(0 18px 26px rgba(0,0,0,.45))}
.chip{position:absolute;left:0;right:0;text-align:center}.chip span{display:inline-block;font-size:56px;font-weight:700;padding:14px 46px;border-radius:99px}
.c-j span{background:#14b8a6;color:#04131a}.c-k span{background:#f59e0b;color:#1a1204}
.gl{position:absolute;border-radius:36px;background:linear-gradient(160deg,#1e2946,#0d1426);box-shadow:inset 0 0 0 2px rgba(148,163,184,.25),0 30px 80px rgba(0,0,0,.45)}
.opt{width:420px;height:440px;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:22px;text-align:center}.opt b{font-size:56px;line-height:1.25}.opt small{font-size:36px;color:#cbd5e1;font-weight:600}
.o5{width:440px;height:360px}.opt .xl{font-size:86px}
.or{position:absolute;left:485px;top:645px;width:110px;height:110px;border-radius:50%;background:#fff;color:#0b1220;font-size:38px;font-weight:700;display:flex;align-items:center;justify-content:center;z-index:3}
.row{position:absolute;left:90px;right:90px;min-height:146px;border-radius:30px;display:flex;align-items:center;gap:32px;padding:18px 36px;background:linear-gradient(160deg,#1e2946,#0d1426)}
.row b{font-size:56px;line-height:1.25;flex:1}.row b small{display:block;font-size:36px;color:#94a3b8}.row.t{box-shadow:inset 0 0 0 3px #14b8a6}.row.a{box-shadow:inset 0 0 0 3px #f59e0b}.tall{min-height:210px}
.ck{flex:none;width:72px;height:72px;border-radius:50%;background:#22c55e;display:flex;align-items:center;justify-content:center}
.dn{position:absolute;left:0;right:0;text-align:center;color:#fbbf24;font-size:58px}
.days{position:absolute;top:1160px;left:0;right:0;display:flex;gap:26px;justify-content:center}.days u{text-decoration:none;width:140px;height:150px;border-radius:26px;background:#fff;color:#0b1220;border-top:32px solid #14b8a6;font-size:76px;font-weight:700;display:flex;align-items:center;justify-content:center}
.paper{position:absolute;left:290px;top:930px;width:500px;height:310px;border-radius:22px;background:#f8fafc;padding:46px 44px}.pl{height:20px;border-radius:10px;background:#cbd5e1;margin-bottom:30px}
.stamp{position:absolute;right:30px;bottom:34px;rotate:-9deg;border:8px solid #16a34a;color:#16a34a;background:#f8fafc;font-weight:700;font-size:68px;line-height:1.25;padding:4px 26px;border-radius:18px}
.shot{position:absolute;left:50px;width:980px;border-radius:30px;background:#eef2f9;box-shadow:0 0 0 4px rgba(94,234,212,.6),0 40px 90px rgba(0,0,0,.55)}.in{position:relative;margin:20px}.shot img{display:block}.cp{color:#1d4ed8;font-size:42px;font-weight:700;padding:6px 10px 16px}
.hl{position:absolute;border:8px solid #f59e0b;border-radius:34px;background:rgba(251,191,36,.12)}
.note{position:absolute;left:0;right:0;top:1428px;text-align:center;font-size:30px;color:#cbd5e1}
.cta{position:absolute;left:0;right:0;text-align:center}.logo{width:240px;height:240px;border-radius:50px;background:#fff;padding:18px}.pill{display:inline-block;background:#14b8a6;color:#04131a;font-size:62px;font-weight:700;padding:14px 50px;border-radius:99px}.url{font-size:84px;font-weight:700}.ref{font-size:28px;line-height:1.65;color:#cbd5e1;left:50px;right:50px}
.cap{position:absolute;left:0;right:0;top:1490px;text-align:center;z-index:9}.cap span{display:inline-block;opacity:0;background:rgba(10,16,32,.88);font-size:50px;font-weight:500;padding:10px 30px;border-radius:16px;line-height:1.4;max-width:1000px}
'''
(P/"index.html").write_text(f'<!doctype html><html lang="th"><meta charset="utf-8"><style>{CSS}</style><script src="gsap.min.js"></script><body>{"".join(html)}<script>const tl=gsap.timeline({{paused:true}});{chr(10).join(js)}\nwindow.go=t=>{{tl.seek(t,false)}};</script></body></html>',encoding="utf-8")
(P/"meta.json").write_text(json.dumps(dict(total=TOTAL,scenes=B,end=ENDAT)))
# เสียง: เว้นช่วงระหว่างฉาก + เอฟเฟกต์ + เพลง (ผสมด้วย numpy)
import numpy as np
SR=48000; N=int(TOTAL*SR)
def load(f):
    b=subprocess.run(["ffmpeg","-v","error","-i",f"a/{f}.mp3","-ac","2","-ar",str(SR),"-f","f32le","-"],cwd=P,capture_output=True,check=True).stdout
    return np.frombuffer(b,np.float32).reshape(-1,2)
mix=np.zeros((N,2),np.float32)
def put(x,t,v=1.):
    a=int(t*SR); n=min(len(x),N-a); mix[a:a+n]+=x[:n]*v
vo=load("childrens-day-take1"); seg=[0]+CUT+[VOICE]
for i in range(len(seg)-1):
    x=vo[int(seg[i]*SR):int(seg[i+1]*SR)].copy(); k=int(.02*SR); r=np.linspace(0,1,k)[:,None]
    if i: x[:k]*=r
    x[-k:]*=r[::-1]; put(x,LEAD+seg[i]+GAP*i)
mu=load("music")[:N].copy(); env=np.minimum(1,np.minimum(np.arange(N)/(.6*SR),(N-np.arange(N))/(2*SR)))[:,None]
mix+=mu*env*.14
S={k:load(k) for k in {x[0] for x in sfx}}
for k,t,v in sfx: put(S[k],t,v)
subprocess.run(["ffmpeg","-y","-v","error","-f","f32le","-ar",str(SR),"-ac","2","-i","-","-af","loudnorm=I=-15:TP=-1.5:LRA=11","-ar","48000","-c:a","aac","-b:a","192k","audio.m4a"],cwd=P,input=mix.tobytes(),check=True)
print(TOTAL,B,ENDAT,len(sfx))
