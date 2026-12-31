# -*- coding: utf-8 -*-
"""คลิป 5 เต็ม 1080x1920: วุ่นวาย (Word) -> ระบบ (มือถือ) -> 11 ใบ -> ปิด"""
import json,subprocess,random,math
import numpy as np
from teacher import teacher
random.seed(5)
LEAD=.25;VOICE=38.35
GAPS=[(5.32,.3),(9.56,.25),(16.68,.9),(18.52,2.6),(24.3,6.0),(25.28,1.0),(30.96,1.3),(34.52,.3)]   # (ตัดเสียงที่, เว้นเพิ่ม)
def T(t): return LEAD+t+sum(g for c,g in GAPS if c<t)
END=T(VOICE)+2.6;FPS=30
js=[];sfx=[];H=[]
J=js.append
def fx(n,t,v=.25): sfx.append((n,t,v))
def pop(s,t,sc=.6,snd=None,v=.2,d=.35):
    J(f'tl.fromTo("{s}",{{opacity:0,scale:{sc}}},{{opacity:1,scale:1,duration:{d},ease:"back.out(2)"}},{t:.3f});')
    if snd: fx(snd,t,v)
def on(i,a,b=None):
    J(f'tl.set("{i}",{{opacity:1}},{a:.3f});')
    if b: J(f'tl.set("{i}",{{opacity:0}},{b:.3f});')
def shake(s,t,n=8,a=14):
    for k in range(n): J(f'tl.set("{s}",{{x:{random.randint(-a,a)},y:{random.randint(-a,a)}}},{t+k/30*1.5:.3f});')
    J(f'tl.set("{s}",{{x:0,y:0}},{t+n/20:.3f});')
def loop(s,p,a,b,d): J(f'tl.fromTo("{s}",{{{p[0]}}},{{{p[1]},duration:{d},repeat:{max(1,int((b-a)/d))},yoyo:true,ease:"sine.inOut"}},{a:.3f});')
S2,S3,S4=T(5.44)-.15,T(9.6)-.15,T(16.88)-.35
PH=T(18.4)+.2;DOCS=T(27.2)-.12;S6=T(31.04)-.3;S7=T(34.56)-.25
FREEZE=T(16.5)+.1

# ---------- ฉากวุ่นวาย
clock='<svg viewBox="0 0 200 200" width="250" height="250"><circle cx="100" cy="100" r="92" fill="#fff" stroke="#0f172a" stroke-width="12"/>'+"".join(f'<rect x="97" y="20" width="6" height="16" fill="#0f172a" transform="rotate({k*30} 100 100)"/>' for k in range(12))+'<g id="hh"><rect x="94" y="56" width="12" height="50" rx="6" fill="#0f172a"/></g><g id="mh"><rect x="96" y="30" width="8" height="76" rx="4" fill="#ef4444"/></g><circle cx="100" cy="100" r="9" fill="#0f172a"/></svg>'
def win(i,x,y,w,t,body,rot=0,bar="#2563eb"): return f'<div class="win" id="{i}" style="left:{x}px;top:{y}px;width:{w}px;rotate:{rot}deg"><div class="bar" style="background:{bar}">{t}<s>✕</s></div><div class="wb">{body}</div></div>'
laptop='<div id="lap"><div class="scr"><i></i><i style="width:80%"></i><i style="width:92%"></i><i style="width:55%"></i><u id="car"></u><b>Word</b></div></div>'
H.append(f'''<div id="chaos"><div id="red"></div><div id="cam">
<div id="clk">{clock}</div>
<div id="t1" class="big" style="top:330px;font-size:112px">ครูพัสดุ<br><span class="y">เบื่อไหมครับ?</span></div>
<div id="who1" class="who">{teacher("tired")}</div><div id="who2" class="who" style="opacity:0">{teacher("panic")}</div>''')
# กองเอกสารสองข้าง + เอกสารปลิว
pile="";
for k in range(26):
    side=-1 if k%2 else 1; x=(-60 if side<0 else 850)+random.randint(-20,20); y=1330-(k//2)*42
    pile+=f'<img class="pl" id="pl{k}" src="d/{k%11+1}.png" style="left:{x}px;top:{y}px;rotate:{random.randint(-14,14)}deg">'
    t=T(1.6)+.25+k*.17 if k<12 else S2+(k-12)*.16
    J(f'tl.fromTo("#pl{k}",{{opacity:0,x:{side*500},y:-700,rotation:{side*200}}},{{opacity:1,x:0,y:0,rotation:0,duration:.4,ease:"power2.in"}},{t:.3f});')
    if k%2==0: fx("paper",t,.3)
    if k%4==3: fx("thud",t+.36,.13)
H.append(pile+'<div id="desk"></div>'+laptop)
J('tl.fromTo("#t1",{scale:1.08},{scale:1,duration:.4},0);')
# นาฬิกาเร่งเรื่อยๆ
J(f'tl.fromTo("#mh",{{rotation:0,svgOrigin:"100 100"}},{{rotation:7200,duration:{FREEZE:.2f},ease:"power2.in"}},0);tl.fromTo("#hh",{{rotation:0,svgOrigin:"100 100"}},{{rotation:600,duration:{FREEZE:.2f},ease:"power2.in"}},0);')
t=0;d=.5
while t<FREEZE: fx("tick",t,.13+.08*t/FREEZE);t+=d;d=max(.09,d*.955)
loop("#who1 .head",("rotation:-3,svgOrigin:'300 340'","rotation:3"),0,S3,.9)
loop("#who2 .dart",("x:-13","x:13"),0,FREEZE,.16);loop("#who2 .sweat",("y:-8","y:34"),0,FREEZE,.35);loop("#who1 .sweat",("y:-6","y:46"),0,S3,.7);loop("#who2 .mouth",("scaleY:.7,transformOrigin:'50% 50%'","scaleY:1.25"),0,FREEZE,.2)
loop("#lap",("y:0","y:5"),.2,FREEZE,.09);loop("#car",("opacity:0","opacity:1"),0,FREEZE,.2)
for a,b in ((.3,1.5),(1.7,5.1),(5.6,9.6),(9.8,16.4)):
    t=T(a)
    while t<T(b): fx("key",t,.11);t+=random.uniform(.07,.17)
# ฉาก 1: ป้าย Word ชุดเดียว / ทำไมนานจัง
H.append(f'<div id="k1" class="chip w" style="top:640px"><span>เอกสารจัดซื้อ 1 ชุด</span></div><div id="k2" class="chip r" style="top:640px"><span>ทำไมนานจัง?!</span></div>')
pop("#k1",T(1.7),snd="pop");on("#k1",T(1.7),T(4.05));pop("#k2",T(4.1),1.7,"thud",.3);on("#k2",T(4.1),S2);shake("#cam",T(4.1))
# ฉาก 2: ไฟล์เด้งรัว
J(f'tl.set("#t1",{{opacity:0}},{S2:.3f});')
H.append(f'<div id="t2" class="big" style="opacity:0;top:300px;font-size:88px">1 ชุด มีตั้ง<br><b id="n11" class="num">1</b> <span class="y">ใบ</span></div>')
on("#t2",S2,T(7.24));fx("whoosh",S2,.2)
for k in range(11): tt=T(5.7)+k*.095;J(f'tl.set("#n11",{{textContent:"{k+1}"}},{tt:.3f});');fx("tick",tt,.25)
J(f'tl.fromTo("#n11",{{scale:1.5}},{{scale:1,duration:.3,immediateRender:false}},{T(6.75):.3f});');fx("thud",T(6.75),.28);shake("#cam",T(6.75),6)
F=["รายงานขอซื้อ_ปีที่แล้ว.docx","ใบสั่งซื้อ_แก้ไข(2).docx","TOR_สำเนา_สำเนา.docx","ใบตรวจรับ_ล่าสุด.docx","ใบตรวจรับ_ล่าสุดจริงๆ.docx","คำสั่ง_ใช้อันนี้.docx","ใบเสนอราคา_final3.docx","รายงานผล_อย่าเพิ่งลบ.docx"]
pos=[(60,290),(470,360),(150,480),(420,575),(70,660),(500,250),(300,400),(40,560)]
for k,f in enumerate(F):
    H.append(win(f"w{k}",*pos[k],540,f,'<i></i><i style="width:85%"></i><i style="width:60%"></i>',random.randint(-7,7)))
    tt=T(7.3)+k*.15;pop(f"#w{k}",tt,.4,"err" if k%2 else "pop",.16,.18);on(f"#w{k}",tt,S3)
H.append('<div id="k3" class="chip r" style="top:800px"><span>ไล่แก้ทีละจุด</span></div>');pop("#k3",T(8.6),1.8,"thud",.3);on("#k3",T(8.6),S3);shake("#cam",T(8.6))
# ฉาก 3: 11 ใบ จุดแดงเต็ม (ตำแหน่งจริงจากไฟล์)
M=json.load(open("marks.json"));W=140;g="";ms=[];mm=[]
for i,a in enumerate(M):
    r=0 if i<6 else 1;c=i if r==0 else i-6;x=60+c*(W+24)+(82 if r else 0);y=548+r*(W*1.414+14)
    g+=f'<div class="md" style="left:{x}px;top:{y:.0f}px;rotate:{random.uniform(-3,3):.1f}deg"><img src="d/{i+1}.png">'
    for k,(q,mx,my,mw,mh) in enumerate(a):
        g+=f'<em id="e{i}_{k}" class="{q}" style="left:{mx*100-3:.1f}%;top:{my*100-1.5:.1f}%;width:{max(mw*100,13)+6:.1f}%"></em>';(ms if q=="s" else mm).append(f"#e{i}_{k}")
    g+='</div>'
H.append(f'<div id="g3">{g}</div><div class="cnt s" id="c3a"><small>ชื่อร้าน</small><b><span id="na">0</span> จุด</b></div><div class="cnt m" id="c3b"><small>ยอดเงิน</small><b><span id="nb">0</span> จุด</b></div>')
on("#g3",S3,FREEZE+.5);on("#c3a",S3,FREEZE+.5);on("#c3b",T(11.5),FREEZE+.5);fx("whoosh",S3,.25)
J(f'tl.set("#who1",{{opacity:0}},{S3:.3f});tl.set("#who2",{{opacity:1}},{S3:.3f});')
def count(el,n,a,b,L):
    for k in range(n):
        tt=a+(b-a)*k/(n-1);J(f'tl.set("{el}",{{textContent:"{k+1}"}},{tt:.3f});');fx("tick",tt,.24)
    for k,e in enumerate(L): J(f'tl.fromTo("{e}",{{opacity:0,scale:3}},{{opacity:1,scale:1,duration:.15}},{a+(b-a)*k/len(L):.3f});')
count("#na",16,T(9.75),T(10.9),ms);count("#nb",23,T(11.6),T(12.9),mm)
for c,t in (("#c3a",T(10.95)),("#c3b",T(12.95))): J(f'tl.fromTo("{c}",{{scale:1.25}},{{scale:1,duration:.3,immediateRender:false}},{t:.3f});');fx("thud",t,.3);shake("#cam",t,6)
H.append(win("ok3",240,690,600,"เสร็จแล้ว?",'<p>✔ แก้ครบแล้วมั้ง...</p>',0,"#16a34a"));pop("#ok3",T(13.25),snd="ding",v=.2);on("#ok3",T(13.25),T(14.1))
E3=[("ยอดเงินตรงกันไหม?",40,600,-5),("ชื่อร้านครบหรือยัง?",470,690,5),("ใบที่ 7 แก้แล้วหรือยัง?",90,800,3),("วันที่ล่ะ?",560,560,-4),("ใบสั่งซื้อยอดเก่า!",380,850,-3),("เช็กอีกรอบ!!",230,700,4)]
for k,(m,x,y,r) in enumerate(E3):
    H.append(win(f"q{k}",x,y,520,"⚠ ตรวจอีกครั้ง",f'<p>{m}</p>',r,"#dc2626"));tt=T(14.15)+k*.27;pop(f"#q{k}",tt,.4,"err",.2,.16);on(f"#q{k}",tt,FREEZE+.5);shake("#cam",tt,4,9)
for k in range(9):
    H.append(f'<div class="qm" id="z{k}" style="left:{random.randint(60,950)}px;top:{random.randint(930,1230)}px;font-size:{random.randint(90,190)}px;rotate:{random.randint(-30,30)}deg">?</div>');tt=T(15.5)+k*.09;pop(f"#z{k}",tt,.2,d=.2);on(f"#z{k}",tt,FREEZE+.5)
shake("#cam",T(15.55),int((FREEZE-T(15.55))*20),12)
fx("riser",FREEZE-2.4,.3)
J(f'tl.fromTo("#red",{{opacity:0}},{{opacity:.75,duration:{FREEZE-S3:.2f},ease:"power2.in"}},{S3:.3f});')
fx("stop",FREEZE,.35)
H.append('</div></div>')
J(f'tl.to("#chaos",{{filter:"grayscale(1) brightness(.55)",duration:.12}},{FREEZE:.3f});tl.to("#chaos",{{opacity:0,duration:.3}},{S4-.05:.3f});')

# ---------- ระบบ
H.append('<div id="calm"></div><div id="s4" class="sc"><img class="logo" src="logo-ekkasan.png"><div class="big" style="top:930px;font-size:64px">ในระบบ<br><span style="font-size:112px">Easy Ekkasan</span></div></div>')
J(f'tl.fromTo("#calm",{{opacity:0}},{{opacity:1,duration:.3}},{S4-.05:.3f});');pop("#s4",S4+.1,.8,"ding",.3);J(f'tl.to("#s4",{{opacity:0,duration:.2}},{PH-.15:.3f});')
H.append(f'<div id="ph" class="sc"><div class="big" style="top:118px;left:50px;right:auto;text-align:left;font-size:46px">ทำ 11 ใบ<br>ในมือถือ</div><div class="tm"><b id="tm">0:00.0</b><small>เร่งภาพ นาฬิกานับเวลาจริง</small></div><div class="fr"><img id="pv" src="r/00000.jpg"></div><div id="up"><p>รูปรายการของ</p><img src="list.png"></div></div>')
J(f'tl.fromTo("#ph",{{opacity:0,y:90}},{{opacity:1,y:0,duration:.35,ease:"power3.out"}},{PH-.1:.3f});tl.to("#ph",{{opacity:0,duration:.2}},{DOCS-.12:.3f});');fx("whoosh",PH-.1,.25)
A=[(0,-.7),(PH+.25,0),(T(18.64)-.1,19.6),(T(19.5),28.3),(T(19.65),29.0),(T(20.6),31.6),(T(20.85),33.4),(T(21.5),36.5),(T(24.24),47.5),(T(24.36),64.5),(T(25.25),66.6),(T(26.7),71.63),(END+1,71.63)]
pop("#up",T(19.7),snd="pop");J(f'tl.to("#up",{{opacity:0,scale:.6,duration:.15}},{T(20.62):.3f});');fx("ding",T(20.85),.22)
seg=json.load(open("seg.json"));ip=lambda r:np.interp(r,[b for a,b in A[1:-1]],[a for a,b in A[1:-1]])
for a,b in seg:
    t=ip(a)
    while t<ip(b): fx("key",t,.07);t+=.075
for r in (1.8,17.9,45.5,57.5,62,66,69.4): fx("tick",float(ip(r)),.3)
fx("ding",float(ip(71.6)),.32)
# ป้ายบอกขั้นตอน ช่วงที่ไม่มีเสียงพูด (ตำแหน่งเดียวกับซับ คนละสี)
Q=lambda r:float(ip(r))
for k,(x,a,b) in enumerate([("ใส่ชื่อเรื่อง และเหตุผล",PH+.25,T(18.6)),("ใส่ชื่อผู้ตรวจรับ",T(24.29),Q(51)),("ใส่ชื่อผู้จัดทำ TOR",Q(51),Q(57.6)),("ตรวจสอบ แล้วกดบันทึก",Q(57.6),T(24.33))]):
    H.append(f'<div class="cap stp"><span id="st{k}">{x}</span></div>');pop(f"#st{k}",a,.8,d=.18);J(f'tl.set("#st{k}",{{opacity:0}},{b:.3f});');print(x,round(a,2),round(b,2))
# 11 ใบ
N=["แต่งตั้งผู้กำหนดคุณลักษณะ","รายละเอียดคุณลักษณะ (TOR)","รายงานขอซื้อ","คำสั่งแต่งตั้ง<br>ผู้ตรวจรับ","ใบเสนอราคา","รายงานผลการพิจารณา","ประกาศผู้ชนะ","ใบสั่งซื้อ","ใบส่งมอบงาน","ใบตรวจรับพัสดุ","รายงานผลตรวจรับ และเบิกจ่าย"]
w,gp,Y0,R=192,44,322,345;c=""
for i,n in enumerate(N):
    r,k=divmod(i,4);x=90+k*(w+gp)+((w+gp)/2 if r==2 else 0)
    c+=f'<div class="d" id="d{i}" style="left:{x:.0f}px;top:{Y0+r*R}px;width:{w}px"><img src="d/{i+1}.png"><em>{i+1}</em><b>{n}</b></div>';tt=DOCS+.12+i*.11;pop(f"#d{i}",tt,.4,"tick",.26,.28)
H.append(f'<div id="s5" class="sc"><div class="big" style="top:150px;font-size:58px;line-height:1.22">ครบ <span class="y">11 ใบ</span><br>ในไฟล์ Word ไฟล์เดียว</div>{c}<div id="p5" class="chip y2" style="top:1358px"><span style="font-size:66px">1 นาที 11 วินาที</span></div></div>')
on("#s5",DOCS,S6);pop("#p5",T(29.75),1.7,"thud",.28)
# ตรวจทาน เสนอเซ็น
H.append(f'<div id="s6" class="sc"><div id="who3" class="who" style="top:880px">{teacher("happy")}</div><div class="dk6"></div><div id="dc6"><img src="d/8.png"><i id="ck6">✔</i><div id="sg6">ผอ. เซ็นแล้ว</div></div><div class="chip y2" id="h6" style="top:250px"><span>ตรวจทาน แล้วเสนอ ผอ. เซ็น</span></div></div>')
on("#s6",S6,S7);fx("whoosh",S6,.2);pop("#h6",S6+.1);pop("#dc6",S6+.15,.8);pop("#ck6",T(31.5),.3,"ding",.25);pop("#sg6",T(33.65),2.2,"thud",.32)
J(f'tl.fromTo("#who3",{{y:300}},{{y:0,duration:.45,ease:"back.out(1.4)"}},{S6:.3f});');loop("#who3 .head",("rotation:-3,svgOrigin:'300 340'","rotation:3"),S6,S7,.5)
H.append('<div id="s7" class="sc"><img class="logo" id="l7" src="logo-ekkasan.png"><div class="chip y2" id="p7" style="top:900px"><span style="font-size:72px">ทดลองใช้ฟรี 30 วัน</span></div><div class="big" id="u7" style="top:1090px;font-size:88px">easy-ekkasan.com</div><div class="big" style="top:1290px;font-size:28px;font-weight:500;opacity:.85">สาธิตด้วยข้อมูลสมมติ ซื้อวัสดุ 3 รายการ ตั้งข้อมูลโรงเรียนไว้แล้ว<br>เวลาและจำนวนจุดอาจต่างกันตามเรื่อง</div></div>')
on("#s7",S7);pop("#l7",S7+.05);pop("#p7",T(34.7),snd="ding",v=.28);pop("#u7",T(36.7),snd="pop")
# ซับ
C=[("ครูพัสดุเบื่อไหมครับ",0,1.55),("ทำเอกสารจัดซื้อในเวิร์ด ชุดเดียว",1.6,4),("ทำไมใช้เวลานานจัง",4.06,5.3),("เพราะชุดหนึ่งมีตั้ง 11 ใบ",5.44,7.2),("ต้องเปิดไฟล์เก่า แล้วไล่แก้ทีละจุด",7.26,9.55),("แค่ชื่อร้านก็ 16 จุดแล้ว",9.6,11.46),("ยอดเงินอีก 23 จุด",11.5,13.1),("แก้เสร็จแล้ว",13.18,14),("ยังต้องนั่งไล่เช็กอีกว่า",14.06,15.46),("ตรงกันทุกจุดไหม",15.5,16.6),("แต่ในระบบ อีซี่เอกสาร",16.88,18.5),("กรอกชื่อร้าน",18.62,19.54),("อัพโหลดรายการของ และราคา",19.58,21.38),("แค่ครั้งเดียวครับ",21.42,22.55),("ระบบจำข้อมูลไว้ให้เลย",22.62,24.28),("กดออกเอกสาร",24.34,25.3),("ระบบใส่ข้อมูลให้ทุกเอกสาร",25.34,27.16),("ได้ครบชุดในไฟล์เวิร์ด ไฟล์เดียว",27.2,29.32),("ใช้เวลาไม่ถึง 2 นาทีครับ",29.36,30.94),("เพียงแค่ตรวจทาน",31.02,32.02),("แล้วเสนอ ผอ. เซ็นได้เลย",32.04,34.5),("ทดลองใช้ฟรี 30 วัน",34.54,36.14),("ได้ที่ อีซี่เอกสาร.com ครับ",36.2,38.5)]
for i,(x,a,b) in enumerate(C): H.append(f'<div class="cap"><span id="cp{i}">{x}</span></div>');on(f"#cp{i}",T(a),T(b))

CSS="".join(f"@font-face{{font-family:P;src:url(Prompt-{f}.ttf);font-weight:{v}}}" for f,v in (("Regular",400),("Medium",500),("SemiBold",600),("Bold",700)))+'''
*{margin:0;padding:0;box-sizing:border-box}body{width:1080px;height:1920px;overflow:hidden;font-family:P;color:#fff;background:#0b1220}
.sc,#chaos,#calm,#red,#cam{position:absolute;inset:0}.sc,#calm{opacity:0}#calm{background:linear-gradient(160deg,#1e3a8a,#2563eb 55%,#4f46e5)}
#chaos{overflow:hidden;background:radial-gradient(circle at 50% 45%,#4b5563,#1f2937 55%,#0b1020)}#red{background:radial-gradient(circle at 50% 50%,#7f1d1d,#b91c1c);opacity:0}
.big{position:absolute;left:30px;right:30px;text-align:center;font-weight:700;line-height:1.25;text-shadow:0 6px 24px #0006}.y{color:#fde047}.num{font-size:190px;color:#f87171;display:inline-block;line-height:1.05}
#clk{position:absolute;left:790px;top:70px;filter:drop-shadow(0 14px 24px #0008)}
.who{position:absolute;left:190px;top:790px;width:700px;height:793px}#desk{position:absolute;left:-40px;right:-40px;top:1440px;height:480px;background:linear-gradient(#7c4a21,#4a2a12)}
#lap{position:absolute;left:350px;top:1262px;width:380px;height:196px;border-radius:22px;background:#94a3b8;padding:14px;box-shadow:0 20px 40px #0008}.scr{height:100%;border-radius:12px;background:#f8fafc;padding:20px 24px;position:relative}.scr i,.wb i{display:block;height:13px;border-radius:7px;background:#cbd5e1;margin-bottom:14px}.scr b{position:absolute;right:20px;bottom:10px;color:#2563eb;font-size:34px}#car{position:absolute;left:190px;top:104px;width:5px;height:30px;background:#ef4444}
.pl{position:absolute;opacity:0;width:290px;box-shadow:0 6px 16px #0007;border-radius:4px}
.chip{position:absolute;left:0;right:0;text-align:center;opacity:0}.chip span{display:inline-block;font-size:62px;font-weight:700;padding:12px 44px;border-radius:99px;line-height:1.35}.w span{background:#fff;color:#1e293b}.r span{background:#ef4444}.y2 span{background:#fde047;color:#1e293b}
.win{position:absolute;opacity:0;border-radius:16px;overflow:hidden;background:#fff;box-shadow:0 18px 44px #0009;color:#1e293b}.bar{padding:9px 20px;color:#fff;font-size:31px;font-weight:600;white-space:nowrap}.bar s{float:right;text-decoration:none}.wb{padding:22px}.wb p{font-size:42px;font-weight:700;text-align:center}
#g3,.cnt{opacity:0}.md{position:absolute;width:140px}.md img{width:100%;display:block;background:#fff;border-radius:4px;box-shadow:0 8px 20px #0008}.md em{position:absolute;height:12px;border-radius:4px;opacity:0}.md em.s{background:#f59e0bcc;outline:3px solid #f59e0b}.md em.m{background:#ef4444cc;outline:3px solid #ef4444}
.cnt{position:absolute;top:345px;width:400px;height:185px;border-radius:30px;text-align:center;padding:10px;color:#fff}.cnt small{display:block;font-size:40px;font-weight:600;line-height:1.2}.cnt b{font-size:88px;line-height:1.2}#c3a{left:130px;background:#d97706}#c3b{left:550px;background:#dc2626}
.qm{position:absolute;opacity:0;font-weight:700;color:#fde047;text-shadow:0 6px 16px #000a;line-height:1}
.logo{position:absolute;left:400px;top:600px;width:280px;height:280px;border-radius:60px;background:#fff;padding:22px;box-shadow:0 24px 60px #0006}
.tm{position:absolute;right:50px;top:110px;width:430px;text-align:center}.tm b{display:block;background:#fff;color:#1e3a8a;border-radius:28px;font-size:84px;line-height:1.3}.tm small{font-size:24px;display:block;margin-top:4px}
.fr{position:absolute;left:223px;top:270px;width:634px;height:1202px;border-radius:40px;background:#0f172a;padding:12px;box-shadow:0 30px 70px #0007;overflow:hidden}.fr img{width:610px;height:1178px;border-radius:30px;display:block;object-fit:cover;object-position:top}
#up{position:absolute;left:130px;top:620px;width:820px;opacity:0;background:#fff;border-radius:34px;padding:20px 30px 30px;box-shadow:0 30px 80px #000b;color:#1e293b;text-align:center;font-size:46px;font-weight:700}#up img{width:760px;border:2px solid #cbd5e1;border-radius:14px}
.d{position:absolute;opacity:0}.d img{width:100%;display:block;background:#fff;border-radius:8px;box-shadow:0 8px 22px #0006}.d b{display:block;text-align:center;font-size:21px;font-weight:600;line-height:1.2;margin-top:7px}.d em{position:absolute;left:-10px;top:-12px;width:44px;height:44px;border-radius:50%;background:#fde047;color:#1e293b;font:700 25px/44px P;text-align:center}
#dc6{position:absolute;left:300px;top:400px;width:480px;height:560px}#dc6 img{width:100%;height:100%;object-fit:cover;object-position:top;border-radius:14px;box-shadow:0 24px 60px #0007;background:#fff}#ck6{position:absolute;right:-60px;top:-40px;width:130px;height:130px;border-radius:50%;background:#22c55e;font:700 84px/130px P;text-align:center;opacity:0}.dk6{position:absolute;left:0;right:0;top:1440px;height:480px;background:linear-gradient(#b7793f,#7c4a21)}#sg6{position:absolute;left:60px;top:330px;rotate:-9deg;border:9px solid #16a34a;color:#16a34a;background:#fff;border-radius:18px;padding:4px 24px;font-size:58px;font-weight:700;opacity:0;white-space:nowrap}#who3{left:240px;width:600px;height:680px}
.cap{position:absolute;left:0;right:0;top:1490px;text-align:center;z-index:9}.cap span{display:inline-block;opacity:0;background:rgba(10,16,32,.9);font-size:52px;font-weight:600;padding:10px 30px;border-radius:16px;line-height:1.4}
.stp span{background:#fde047;color:#1e293b;font-weight:700}
'''
ts=json.load(open("ts.json"));s=[round(x-ts["t0"],3) for x in ts["s"]]
JS=f'''const A={json.dumps([[round(float(a),3),b] for a,b in A])},R={json.dumps(s)},PH={PH-.2:.3f},DO={DOCS+.2:.3f};let last=-1;
window.go=async t=>{{tl.seek(t,false);if(t<PH||t>DO)return;let i=A.length-2;while(i&&A[i][0]>t)i--;const[a,x]=A[i],[b,y]=A[i+1];const r=x+(y-x)*(t-a)/(b-a);const q=Math.min(Math.max(r,0),71.63),k=Math.floor(q*10+1e-6);document.getElementById('tm').textContent=Math.floor(k/600)+':'+String(Math.floor(k/10)%60).padStart(2,'0')+'.'+k%10;let j=0,hi=R.length-1;while(j<hi){{const m=(j+hi+1)>>1;R[m]<=r?j=m:hi=m-1}}if(j!==last){{last=j;const im=document.getElementById('pv');im.src='r/'+String(j).padStart(5,'0')+'.jpg';await im.decode()}}}};'''
open("index.html","w").write(f'<!doctype html><meta charset=utf-8><style>{CSS}</style><script src="gsap.min.js"></script><body>{"".join(H)}<script>const tl=gsap.timeline({{paused:true}});{chr(10).join(js)}\n{JS}</script>')
json.dump(dict(total=END,frames=int(END*FPS),marks=dict(S2=S2,S3=S3,FREEZE=FREEZE,S4=S4,PH=PH,DOCS=DOCS,S6=S6,S7=S7)),open("meta.json","w"));print(open("meta.json").read())
json.dump(sfx,open("sfx.json","w"))
