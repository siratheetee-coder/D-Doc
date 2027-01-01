# -*- coding: utf-8 -*-
"""คลิป 6 1080x1920: ขึ้นปี 2570 เลขหนังสือเริ่มใหม่ไหม"""
import json,random,math
from man import man,pose_js,face_js,idle_js,talk_js
WD=json.load(open("w1.json"))
random.seed(6)
LEAD=.25;VOICE=49.16
GAPS=[(4.08,.3),(8.15,.4),(20.55,.55),(31.98,.5),(37.28,.5),(40.92,.5),(45.34,.4)]
def T(t): return LEAD+t+sum(g for c,g in GAPS if c<t)
END=T(VOICE)+2.2;FPS=30
js=[];sfx=[];H=[];J=js.append
def fx(n,t,v=.25): sfx.append((n,t,v))
def pop(s,t,sc=.6,snd=None,v=.2,d=.35):
    J(f'tl.fromTo("{s}",{{opacity:0,scale:{sc}}},{{opacity:1,scale:1,duration:{d},ease:"back.out(2)"}},{t:.3f});')
    if snd: fx(snd,t,v)
def up(s,t,d=.4): J(f'tl.fromTo("{s}",{{opacity:0,y:70}},{{opacity:1,y:0,duration:{d},ease:"power3.out"}},{t:.3f});')
def on(i,a,b=None):
    J(f'tl.set("{i}",{{opacity:1}},{a:.3f});')
    if b: J(f'tl.set("{i}",{{opacity:0}},{b:.3f});')
def sc(i,a,b,snd="whoosh"):
    J(f'tl.fromTo("{i}",{{opacity:0}},{{opacity:1,duration:.22}},{a:.3f});')
    if b: J(f'tl.to("{i}",{{opacity:0,duration:.2}},{b:.3f});')
    if snd: fx(snd,a,.22)
def loop(s,p,a,b,d): J(f'tl.fromTo("{s}",{{{p[0]}}},{{{p[1]},duration:{d},repeat:{max(1,int((b-a)/d))},yoyo:true,ease:"sine.inOut"}},{a:.3f});')
def pulse(s,t,k=1.12): J(f'tl.to("{s}",{{scale:{k},duration:.16,repeat:1,yoyo:true,ease:"power2.out"}},{t:.3f});')
S2,S3,S4,S5,S6,S7=[T(x)-.15 for x in (4.24,8.32,20.72,32.16,37.44,45.44)]

def cal(i,d,m,y,c="#dc2626"): return f'<div class="cal" id="{i}"><u style="background:{c}">{m}</u><b>{d}</b><small>{y}</small></div>'
# ---------- 1 ปีใหม่
fw=""
for n,(x,y,c) in enumerate([(180,250,"#fde047"),(900,210,"#fb7185"),(560,150,"#67e8f9"),(960,640,"#86efac"),(130,690,"#c4b5fd")]):
    fw+=f'<g id="fw{n}" transform="translate({x} {y})"><g class="in">'+"".join(f'<line x1="{26*math.cos(a):.0f}" y1="{26*math.sin(a):.0f}" x2="{95*math.cos(a):.0f}" y2="{95*math.sin(a):.0f}" stroke="{c}" stroke-width="9" stroke-linecap="round"/>' for a in [k*math.pi/6 for k in range(12)])+'</g></g>'
    for r in range(3):
        t=.05+n*.33+r*1.75
        if t<S3-.9: J(f'tl.fromTo("#fw{n} .in",{{scale:.1,opacity:1,svgOrigin:"0 0"}},{{scale:1.5,opacity:0,duration:1,ease:"power2.out",immediateRender:false}},{t:.3f});')
    J(f'tl.set("#fw{n} .in",{{opacity:0}},0);')
H.append(f'''<div id="s1" class="sc"><svg viewBox="0 0 1080 1920" width="1080" height="1920" style="position:absolute">{fw}</svg>
<div id="h1" class="big" style="top:215px;font-size:84px">ปีใหม่ <span class="y">2570</span> แล้ว<br>เลขหนังสือต้อง<br><span class="y" style="font-size:112px">เริ่ม 1 ใหม่ไหม?</span></div>
<div id="who1" class="who">{man("kru1","think","think")}</div><div class="desk"></div>{cal("c0","31","ธันวาคม","2569")}{cal("c1","1","มกราคม","2570")}
<div class="qm" id="q0" style="left:770px;top:760px;font-size:190px;rotate:14deg">?</div><div class="qm" id="q1" style="left:900px;top:960px;font-size:130px;rotate:-12deg">?</div><div class="qm" id="q2" style="left:190px;top:800px;font-size:150px;rotate:-16deg">?</div>
<div id="a1" class="two"><div id="a11" style="background:#16a34a"><small>บางเลข</small>เริ่มใหม่</div><div id="a12" style="background:#ea580c"><small>บางเลข</small>นับต่อ</div></div></div>''')
on("#s1",0);J(f'tl.to("#s1",{{opacity:0,duration:.2}},{S3:.3f});')
J('tl.fromTo("#h1",{scale:1.1},{scale:1,duration:.4},0);')
J(f'tl.to("#c0",{{rotation:-28,x:-420,y:520,opacity:0,duration:.55,ease:"power2.in"}},{.75});tl.fromTo("#c1",{{scale:.85}},{{scale:1,duration:.35,ease:"back.out(3)"}},1.05);');fx("paper",.75,.45);fx("ding",1.1,.3);fx("fw",.05,.3);fx("fw",1.0,.22)
for k in range(3): pop(f"#q{k}",T(2.9)+k*.2,.2,"pop",.25);J(f'tl.to("#q{k}",{{opacity:0,duration:.2}},{S2:.3f});')
J(idle_js("kru1",0,S3)+talk_js("kru1",WD,T,0,S2-.1,"side")+face_js("kru1","smile",S2)+pose_js("kru1","explain",S2)+talk_js("kru1",WD,T,S2+.01,S3-.05))
J(f'tl.to("#h1",{{opacity:0,duration:.2}},{S2:.3f});')
H.append('<div id="h2" class="big" style="top:215px;font-size:96px;opacity:0">คำตอบคือ<br><span class="y">มีทั้งสองแบบ</span></div>');pop("#h2",S2+.1,.8);J(f'tl.to("#h2",{{opacity:0,duration:.15}},{S3-.05:.3f});')
pop("#a11",T(5.5),.3,"ding",.25);pop("#a12",T(6.95),.3,"ding",.25)
# ---------- 2-3 สองกลุ่ม
def doc(i,x,y,w,t,c): return f'<div class="dc" id="{i}" style="left:{x}px;top:{y}px;width:{w}px"><svg viewBox="0 0 60 72" width="62" height="74"><path d="M4 2H40L56 18V70H4Z" fill="#fff" stroke="{c}" stroke-width="5" stroke-linejoin="round"/><path d="M16 32H44M16 44H44M16 56H34" stroke="{c}" stroke-width="5" stroke-linecap="round"/></svg><b>{t}</b></div>'
G="#15803d";O="#c2410c"
H.append(f'''<div id="s3" class="sc" style="background:linear-gradient(160deg,#14532d,#16a34a)"><div class="gh"><i>กลุ่มที่ 1</i><b id="g1h">เริ่มใหม่</b></div>
{doc("d0",70,500,455,"หนังสือรับ",G)}{doc("d1",555,500,455,"หนังสือส่ง",G)}{doc("d2",70,650,455,"บันทึกข้อความ",G)}{doc("d3",555,650,455,"คำสั่งโรงเรียน",G)}
<div id="who3" class="who" style="left:215px;top:800px;width:650px;height:812px">{man("kru3","explain","smile")}</div><div class="desk" id="k3d" style="top:1440px"></div><div class="ru" id="r3"><span>นับตาม <b>ปีปฏิทิน</b></span></div>
<div class="pn" id="p3">{cal("c3","1","มกราคม","2570")}<div class="nm"><s id="o3">245/2569</s><b id="n3" style="color:{G}">1/2570</b></div><em>เลขตัวอย่าง</em></div></div>''')
sc("#s3",S3,S4);pop("#g1h",T(8.96),1.6,"thud",.28)
for k,t in enumerate((10.48,11.24,12.08,13.28)): pop(f"#d{k}",T(t)-.05,.5,"pop",.25)
pop("#r3",T(14.95),.7,"ding",.2);up("#p3",T(15.36)-.1);pop("#c3",T(15.5),.6);pop("#o3",T(15.6),.9)
J(f'tl.set("#n3",{{opacity:0}},0);tl.to("#o3",{{y:-95,scale:.62,opacity:.55,duration:.35,ease:"power2.inOut",immediateRender:false}},{T(17.76):.3f});');fx("paper",T(17.76),.4);pop("#n3",T(18.3),2,"thud",.34);pulse("#n3",T(19.5));fx("ding",T(19.5),.2)
seg="".join(f'<i class="{"on" if k<3 else ""}" id="m{k}">{m}</i>' for k,m in enumerate("ต.ค. พ.ย. ธ.ค. ม.ค. ก.พ. มี.ค. เม.ย. พ.ค. มิ.ย. ก.ค. ส.ค. ก.ย.".split()))
H.append(f'''<div id="s4" class="sc" style="background:linear-gradient(160deg,#7c2d12,#ea580c)"><div class="gh"><i>กลุ่มที่ 2</i><b id="g2h">นับต่อ</b></div>
{doc("e0",70,500,300,"ใบสั่งซื้อ",O)}{doc("e1",390,500,300,"ใบสั่งจ้าง",O)}{doc("e2",710,500,300,"สัญญา",O)}
<div id="who4" class="who" style="left:215px;top:645px;width:650px;height:812px">{man("kru4","point","smile")}</div><div class="desk" id="k4d" style="top:1340px;height:600px"></div><div class="ru" id="r4" style="top:665px"><span>นับตาม <b>ปีงบประมาณ</b></span></div>
<div class="tl" id="t4"><p>ปีงบประมาณ 2570</p><div>{seg}</div><u id="k4">เริ่ม 1 ต.ค. 2569</u><u id="k5">ปีใหม่ 1 ม.ค. 2570</u></div>
<div class="pn" id="p4" style="top:1165px;height:270px"><div class="nm row"><s id="o4">38/2570</s><svg viewBox="0 0 100 60" width="110"><path d="M4 30H84M60 8L88 30L60 52" stroke="{O}" stroke-width="13" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg><b id="n4" style="color:{O}">39/2570</b></div><em>เลขตัวอย่าง</em></div></div>''')
sc("#s4",S4,S5);pop("#g2h",T(21.15),1.6,"thud",.28)
for k,t in enumerate((21.68,22.56,23.52)): pop(f"#e{k}",T(t)-.05,.5,"pop",.25)
pop("#r4",T(25.0),.7,"ding",.2);up("#t4",T(26.24)-.05);pop("#k4",T(27.9),.5,"thud",.25)
for k in range(3): J(f'tl.fromTo("#m{k}",{{backgroundColor:"#e2e8f0",color:"#475569"}},{{backgroundColor:"#ea580c",color:"#fff",duration:.12}},{T(28.1)+k*.14:.3f});');fx("tick",T(28.1)+k*.14,.3)
pop("#k5",T(28.75),.5,"pop",.25);up("#p4",T(29.3));J(f'tl.set("#n4,#p4 svg",{{opacity:0}},0);');pop("#p4 svg",T(29.8),.5);pop("#n4",T(30.0),2,"thud",.34);pulse("#n4",T(31));fx("ding",T(31),.2)
for a,t in (("#who3,#k3d",T(14.85)),("#who4,#k4d",T(24.9))): J(f'tl.to("{a}",{{y:1400,duration:.35,ease:"power2.in",immediateRender:false}},{t:.3f});')
J(idle_js("kru3",S3,T(14.9))+pose_js("kru3","point",T(8.9))+pose_js("kru3","explain",T(10.3))+pose_js("kru3","both",T(12.9))+talk_js("kru3",WD,T,S3,T(15)))
J(idle_js("kru4",S4,T(25))+pose_js("kru4","explain",T(21.6))+pose_js("kru4","both",T(23.3))+talk_js("kru4",WD,T,S4,T(25)))
# ---------- ตารางจำ
H.append(f'''<div id="s5" class="sc" style="background:linear-gradient(160deg,#1e3a8a,#2563eb 55%,#4f46e5)"><div class="big" style="top:150px;font-size:96px">จำง่ายๆ <span class="y">แค่นี้</span></div>
<div class="bx" id="b0" style="top:330px;border-color:#22c55e"><h3 style="background:{G}">งานสารบรรณ<small>ดู ปีปฏิทิน</small></h3><p>เริ่มเลข 1 ใหม่ <b>1 มกราคม</b></p><q>หนังสือรับ · หนังสือส่ง · บันทึกข้อความ · คำสั่ง</q></div>
<div class="bx" id="b1" style="top:735px;border-color:#fb923c"><h3 style="background:{O}">งานพัสดุ<small>ดู ปีงบประมาณ</small></h3><p>เริ่มเลข 1 ใหม่ <b>1 ตุลาคม</b></p><q>ใบสั่งซื้อ · ใบสั่งจ้าง · สัญญา</q></div>
<div id="who5" class="who" style="top:1095px;left:50px;width:360px;height:450px">{man("kru5","ok","smile")}</div><div class="desk" style="top:1440px"></div><div class="chip" id="sv" style="left:430px;right:40px;top:1235px"><span>แคปเก็บไว้ได้เลย</span></div></div>''')
sc("#s5",S5,S6);pop("#b0",T(33.12)-.08,.7,"ding",.28);pop("#b1",T(35.32)-.08,.7,"ding",.28);up("#who5",S5+.1);pop("#sv",T(36.5),.5,"pop",.28);J(idle_js("kru5",S5,S6)+talk_js("kru5",WD,T,S5,S6-.3)+face_js("kru5","happy",T(37.1)))
# ---------- ระบบจริง
K=610/390
H.append(f'''<div id="s6" class="sc" style="background:linear-gradient(160deg,#1e3a8a,#2563eb 55%,#4f46e5)"><div class="big" id="h6" style="top:95px;font-size:60px">ในระบบ <span class="y">Easy Ekkasan</span></div><div class="big" id="h6a" style="top:180px;font-size:46px">แยกเลข 2 แบบให้แล้ว</div><div class="big" id="h6b" style="top:180px;font-size:46px;opacity:0">หน้าออกบันทึกข้อความ วันที่ 1 ม.ค. 2570</div>
<div class="fr"><div class="vw"><div id="reg"><img src="reg.png"><div class="hl" id="x0" style="top:{733*K:.0f}px;height:{193*K:.0f}px;border-color:#16a34a;background:#22c55e22"></div><div class="hl" id="x1" style="top:{930*K:.0f}px;height:{121*K:.0f}px;border-color:#ea580c;background:#fb923c22"></div></div>
<div id="mem"><img id="v0" src="memo0.png"><img id="v1" src="memo1.png"><img id="v2" src="memo2.png"><div class="hl" id="x2" style="top:{1201*K:.0f}px;height:{55*K:.0f}px;border-color:#f59e0b"></div></div>
<div class="hd" id="hd0"><img src="reg.png"></div><div class="hd" id="hd1"><img src="memo0.png"></div></div></div>
<div class="tag" id="g0" style="top:770px;left:868px;background:#16a34a">ปี<br>ปฏิทิน</div><div class="tag" id="g1" style="top:1030px;left:868px;background:#ea580c">ปีงบ<br>ประมาณ</div>
<div id="cur"><svg width="74" height="90" viewBox="0 0 24 29"><path d="M2 1L2 22L7.4 17.2L10.8 25.6L14.6 24L11.2 15.9L18.6 15.6Z" fill="#111827" stroke="#fff" stroke-width="1.8" stroke-linejoin="round"/></svg></div></div>''')
sc("#s6",S6,S7)
PG=T(40.96)-.35
J(f'tl.fromTo("#s6 .fr",{{y:110}},{{y:0,duration:.4,ease:"power3.out"}},{S6:.3f});tl.fromTo("#reg",{{y:0}},{{y:{-430*K:.0f},duration:.8,ease:"power2.inOut"}},{T(38.1):.3f});')
pop("#x0",T(39.3),.9,"pop",.25);pop("#g0",T(39.35),.4);pop("#x1",T(40.1),.9,"pop",.25);pop("#g1",T(40.15),.4)
J(f'tl.set("#mem,#hd1,#v1,#v2,#x2,#cur",{{opacity:0}},0);tl.set("#mem,#hd1,#h6b",{{opacity:1}},{PG:.3f});tl.set("#h6a,#g0,#g1,#reg",{{opacity:0}},{PG:.3f});tl.fromTo("#mem",{{y:0}},{{y:{-960*K:.0f},duration:.8,ease:"power2.inOut"}},{PG+.25:.3f});');fx("whoosh",PG,.22)
pop("#x2",T(42.2),.9,"ding",.3)
H.append('<div class="chip" id="w6" style="top:925px"><span>ระบบเสนอ 1/2570 ให้เอง</span></div>')
pop("#w6",T(42.3),.5);J(f'tl.to("#w6",{{opacity:0,duration:.12}},{T(43.6):.3f});')
J(f'tl.set("#cur",{{opacity:1}},{T(43.0):.3f});tl.fromTo("#cur",{{x:760,y:1300}},{{x:470,y:700,duration:.5,ease:"power3.out"}},{T(43.05):.3f});')
fx("tick",T(43.7),.3);J(f'tl.set("#v1",{{opacity:1}},{T(43.95):.3f});tl.set("#v2",{{opacity:1}},{T(44.3):.3f});');fx("key",T(43.95),.3);fx("key",T(44.3),.3)
# ---------- ปิด
H.append('<div id="s7" class="sc" style="background:linear-gradient(160deg,#1e3a8a,#2563eb 55%,#4f46e5)"><img class="logo" id="l7" src="logo-ekkasan.png"><div class="chip" id="p7" style="top:900px"><span style="font-size:72px">ทดลองใช้ฟรี 30 วัน</span></div><div class="big" id="u7" style="top:1090px;font-size:88px">easy-ekkasan.com</div><div class="big" style="top:1290px;font-size:28px;font-weight:500;opacity:.85">สาธิตด้วยข้อมูลสมมติ</div></div>')
sc("#s7",S7,None);pop("#l7",S7+.05);pop("#p7",T(45.5),snd="ding",v=.28);pop("#u7",T(47.1),snd="pop")
C=[("ปีใหม่ 2570 แล้ว",0,1.95),("เลขหนังสือต้องเริ่ม 1 ใหม่ไหมครับ",2.08,4.05),("คำตอบคือ",4.24,5.1),("มีทั้งเลขที่เริ่มใหม่",5.28,6.7),("และเลขที่นับต่อครับ",6.76,8.1),("กลุ่มแรก เริ่มใหม่ครับ",8.32,9.85),("คือ หนังสือรับ หนังสือส่ง",9.92,12.0),("บันทึกข้อความ และคำสั่งโรงเรียน",12.08,14.35),("กลุ่มนี้นับตามปีปฏิทิน",14.48,16.4),("วันที่ 1 มกราคม",16.44,17.7),("จึงเริ่มที่เลข 1/2570",17.76,20.5),("กลุ่มที่สอง",20.72,21.6),("ใบสั่งซื้อ ใบสั่งจ้าง",21.68,23.3),("หรือสัญญาต่างๆ",23.36,24.58),("นับตามปีงบประมาณ",24.64,26.15),("ปีงบ 2570",26.24,27.7),("เริ่มมาตั้งแต่ 1 ตุลาคมแล้ว",27.76,29.6),("จึงนับเลขต่อได้เลย",29.68,30.97),("ไม่ต้องเริ่มใหม่",31.0,31.95),("จำง่ายๆ ครับ",32.16,33.05),("งานสารบรรณ ดูปีปฏิทิน",33.12,35.25),("งานพัสดุ ดูปีงบประมาณ",35.32,37.25),("ส่วนในระบบ อีซี่เอกสาร",37.44,39.05),("แยกเลขสองแบบนี้ให้แล้ว",39.12,40.9),("พอขึ้นปีใหม่",40.96,41.95),("ระบบเสนอเลขถัดไปให้เอง",42.0,43.62),("และแก้เลขเองได้ครับ",43.68,45.3),("ทดลองใช้ฟรี 30 วัน",45.44,46.84),("ได้ที่ อีซี่เอกสาร.com ครับ",46.88,49.3)]
for i,(x,a,b) in enumerate(C): H.append(f'<div class="cap"><span id="cp{i}">{x}</span></div>');on(f"#cp{i}",T(a),T(b))
CSS="".join(f"@font-face{{font-family:P;src:url(Prompt-{f}.ttf);font-weight:{v}}}" for f,v in (("Regular",400),("Medium",500),("SemiBold",600),("Bold",700)))+'''
*{margin:0;padding:0;box-sizing:border-box}body{width:1080px;height:1920px;overflow:hidden;font-family:P;color:#fff;background:#0b1220}
.sc{position:absolute;inset:0;opacity:0;overflow:hidden}#s1{background:linear-gradient(#0f172a,#312e81 60%,#6d28d9)}
.big{position:absolute;left:30px;right:30px;text-align:center;font-weight:700;line-height:1.25;text-shadow:0 6px 24px #0006}.y{color:#fde047}
.who{position:absolute;left:130px;top:718px;width:640px;height:800px}.desk{position:absolute;left:0;right:0;top:1400px;height:520px;background:linear-gradient(#7c4a21,#4a2a12)}
.cal{position:absolute;width:300px;height:330px;border-radius:30px;background:#fff;color:#1e293b;text-align:center;overflow:hidden;box-shadow:0 24px 50px #0008}.cal u{display:block;text-decoration:none;color:#fff;font-size:42px;font-weight:600;padding:8px}.cal b{display:block;font-size:150px;line-height:1.1}.cal small{display:block;font-size:42px;font-weight:600;line-height:1.1;color:#475569}#c0,#c1{left:690px;top:1120px}#c0{z-index:2}
.qm{position:absolute;opacity:0;font-weight:700;color:#fde047;text-shadow:0 6px 16px #000a;line-height:1}
.two>div{position:absolute;top:520px;width:450px;height:190px;border-radius:36px;opacity:0;text-align:center;font-size:84px;font-weight:700;line-height:1.15;padding-top:22px;box-shadow:0 20px 44px #0007}.two small{display:block;font-size:38px;font-weight:500;line-height:1.1}#a11{left:70px}#a12{left:560px}
.gh{position:absolute;top:130px;left:0;right:0;text-align:center}.gh i{display:inline-block;font-style:normal;font-size:56px;font-weight:600;background:#ffffff2e;border-radius:99px;padding:4px 44px}.gh b{display:block;font-size:170px;line-height:1.3;color:#fde047;text-shadow:0 8px 28px #0006}
.dc{position:absolute;height:130px;border-radius:26px;background:#fff;color:#1e293b;display:flex;align-items:center;justify-content:center;gap:20px;font-size:48px;opacity:0;box-shadow:0 14px 32px #0005;white-space:nowrap}#s4 .dc{font-size:42px;gap:14px}#s4 .dc svg{width:50px}
.ru{position:absolute;left:0;right:0;top:815px;text-align:center;opacity:0}.ru span{display:inline-block;font-size:58px;font-weight:500;background:#0009;border-radius:99px;padding:8px 50px}.ru b{color:#fde047}
.pn{position:absolute;left:70px;right:70px;top:955px;height:470px;border-radius:40px;background:#fff;color:#1e293b;opacity:0;box-shadow:0 24px 60px #0006}.pn em{position:absolute;right:30px;bottom:14px;font-style:normal;font-size:28px;color:#64748b}.pn .cal{left:50px;top:65px;box-shadow:0 8px 24px #0004;border:3px solid #e2e8f0}
.nm{position:absolute;left:380px;right:20px;top:0;bottom:0;text-align:center}.nm s,.nm b{position:absolute;left:0;right:0;top:160px;font-size:124px;font-weight:700;line-height:1.2}.nm s{text-decoration:none;color:#64748b;font-size:100px}.row{left:0;right:0;display:flex;align-items:center;justify-content:center;gap:26px}.row s,.row b{position:static}.row s{font-size:78px}.row b{font-size:102px}.row b{display:inline-block}
.tl{position:absolute;left:50px;right:50px;top:815px;height:315px;border-radius:36px;background:#fff;color:#1e293b;opacity:0;padding:16px 24px}.tl p{text-align:center;font-size:42px;font-weight:700}.tl div{display:flex;gap:6px;margin-top:74px}.tl i{flex:1;font-style:normal;font-size:27px;font-weight:600;text-align:center;border-radius:10px;padding:12px 0;background:#e2e8f0;color:#475569}.tl u{position:absolute;text-decoration:none;font-size:31px;font-weight:700;border-radius:14px;padding:3px 18px;color:#fff;opacity:0}#k4{left:24px;top:84px;background:#c2410c}#k5{left:252px;top:232px;background:#1e293b}
.bx{position:absolute;left:60px;right:60px;height:375px;border-radius:38px;background:#fff;color:#1e293b;border:8px solid;overflow:hidden;opacity:0;text-align:center}.bx h3{color:#fff;font-size:66px;line-height:1.3;padding:14px 40px;display:flex;justify-content:space-between;align-items:center}.bx small{font-size:54px;color:#fde047}.bx p{font-size:62px;margin-top:26px;font-weight:500}.bx q{quotes:none;display:block;font-size:37px;color:#475569;margin-top:14px;white-space:nowrap}
.chip{position:absolute;left:0;right:0;text-align:center;opacity:0}.chip span{display:inline-block;font-size:56px;font-weight:700;padding:12px 40px;border-radius:99px;line-height:1.35;background:#fde047;color:#1e293b;box-shadow:0 14px 34px #0006}
.fr{position:absolute;left:223px;top:270px;width:634px;height:1202px;border-radius:40px;background:#0f172a;padding:12px;box-shadow:0 30px 70px #0007}.vw{position:relative;width:610px;height:1178px;border-radius:30px;overflow:hidden;background:#f5f7fb}.vw img{width:610px;display:block}#reg,#mem{position:absolute;left:0;top:0;width:610px}#mem img{position:absolute;left:0;top:0}.hd{position:absolute;left:0;top:0;width:610px;height:103px;overflow:hidden}
.hl{position:absolute;left:14px;right:14px;border:7px solid;border-radius:20px;opacity:0}.tag{position:absolute;color:#fff;text-align:center;line-height:1.2;font-size:40px;font-weight:700;border-radius:18px;padding:6px 22px;opacity:0;box-shadow:0 10px 26px #0007}#cur{position:absolute;left:0;top:0;filter:drop-shadow(0 5px 6px #0008)}
.logo{position:absolute;left:400px;top:600px;width:280px;height:280px;border-radius:60px;background:#fff;padding:22px;box-shadow:0 24px 60px #0006}
.cap{position:absolute;left:0;right:0;top:1490px;text-align:center;z-index:9}.cap span{display:inline-block;opacity:0;background:rgba(10,16,32,.9);font-size:52px;font-weight:600;padding:10px 30px;border-radius:16px;line-height:1.4}
'''
open("index.html","w").write(f'<!doctype html><meta charset=utf-8><style>{CSS}</style><script src="gsap.min.js"></script><body>{"".join(H)}<script>const tl=gsap.timeline({{paused:true}});{chr(10).join(js)}\nwindow.go=t=>{{tl.seek(t,false)}}</script>')
json.dump(dict(total=END,frames=int(END*FPS),marks=dict(S2=S2,S3=S3,S4=S4,S5=S5,S6=S6,S7=S7)),open("meta.json","w"));print(open("meta.json").read())
json.dump(sfx,open("sfx.json","w"))
