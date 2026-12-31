N=["แต่งตั้งผู้กำหนดคุณลักษณะ","รายละเอียดคุณลักษณะ (TOR)","รายงานขอซื้อ","คำสั่งแต่งตั้งผู้ตรวจรับ","ใบเสนอราคา","รายงานผลการพิจารณา","ประกาศผู้ชนะ","ใบสั่งซื้อ","ใบส่งมอบงาน","ใบตรวจรับพัสดุ","รายงานผลตรวจรับ และเบิกจ่าย"]
W,G,X0,Y0,R=228,20,54,400,412
cards="";js=[]
for i,n in enumerate(N):
    r,c=divmod(i,4); x=X0+c*(W+G)+((W+G)/2 if r==2 else 0)
    cards+=f'<div class="d" id="d{i}" style="left:{x:.0f}px;top:{Y0+r*R}px"><img src="d/{i+1}.png"><em>{i+1}</em><b>{n}</b></div>'
    js.append(f'tl.fromTo("#d{i}",{{opacity:0,scale:.5,y:60}},{{opacity:1,scale:1,y:0,duration:.35,ease:"back.out(1.6)"}},{6.35+i*.17:.2f});')
fan="".join(f'<img class="fan" id="q{i}" src="d/{i+1}.png" style="left:{390+(i-5)*46}px;rotate:{(i-5)*4.2:.1f}deg;top:{640+abs(i-5)*9}px">' for i in range(11))
js+= [f'tl.fromTo("#q{i}",{{opacity:0,y:260}},{{opacity:1,y:0,duration:.35,ease:"power3.out"}},{.75+i*.08:.2f});' for i in range(11)]
def pop(s,t): js.append(f'tl.fromTo("{s}",{{opacity:0,scale:.7}},{{opacity:1,scale:1,duration:.4,ease:"back.out(2)"}},{t});')
js.append('tl.fromTo("#h",{scale:1.06},{scale:1,duration:.5},0);')
pop("#c1",1.9);pop("#c2",2.5);pop("#c3",3.4);pop("#e0",6.1);pop("#e1",8.5);pop("#e2",9.1)
js.append('tl.set("#a",{opacity:0},6);tl.set("#z",{opacity:1},6);')
html=f'''<!doctype html><meta charset=utf-8><style>{"".join(f"@font-face{{font-family:P;src:url(Prompt-{f}.ttf);font-weight:{w}}}" for f,w in (("Medium",500),("SemiBold",600),("Bold",700)))}
*{{margin:0;box-sizing:border-box}}body{{width:1080px;height:1920px;overflow:hidden;font-family:P;color:#fff;background:linear-gradient(160deg,#1e3a8a,#2563eb 55%,#4f46e5)}}
section{{position:absolute;inset:0}}#z{{opacity:0}}.t{{position:absolute;left:30px;right:30px;text-align:center;font-weight:700;line-height:1.3}}.y{{color:#fde047}}
.fan{{position:absolute;width:300px;background:#fff;border-radius:6px;box-shadow:0 10px 30px #0006;transform-origin:50% 100%}}
.k{{position:absolute;top:1190px;width:450px;padding:22px;border-radius:30px;background:#fff;color:#1e3a8a;text-align:center;font-weight:600;font-size:40px;line-height:1.25}}.k b{{display:block;font-size:84px;color:#dc2626;line-height:1.15}}
.p{{display:inline-block;background:#fde047;color:#1e293b;border-radius:99px;padding:14px 46px}}
.d{{position:absolute;width:{W}px}}.d img{{width:100%;display:block;background:#fff;border-radius:8px;box-shadow:0 8px 22px #0006}}.d b{{display:block;text-align:center;font-size:23px;font-weight:600;line-height:1.25;margin-top:8px}}.d em{{position:absolute;left:-10px;top:-12px;width:46px;height:46px;border-radius:50%;background:#fde047;color:#1e293b;font:700 26px/46px P;text-align:center}}</style><script src="gsap.min.js"></script>
<section id="a"><div class="t" id="h" style="top:330px;font-size:100px">ครูพัสดุ<br><span class="y">เบื่อไหมครับ?</span></div>{fan}
<div class="k" id="c1" style="left:70px">ต้องแก้ชื่อร้าน<b>16 จุด</b></div><div class="k" id="c2" style="left:560px">ต้องแก้ยอดเงิน<b>23 จุด</b></div>
<div class="t" id="c3" style="top:1440px;font-size:54px"><span class="p">ลองทำในมือถือ จับเวลากัน</span></div></section>
<section id="z"><div class="t" id="e0" style="top:200px;font-size:66px;line-height:1.25">ครบ <span class="y">11 ใบ</span><br>ในไฟล์ Word ไฟล์เดียว</div>{cards}
<div class="t" id="e1" style="top:1640px;font-size:50px"><span class="p">1 นาที 11 วินาที</span></div><div class="t" id="e2" style="top:1755px;font-size:42px">ทดลองใช้ฟรี 30 วัน · easy-ekkasan.com</div></section>
<script>const tl=gsap.timeline({{paused:true}});{chr(10).join(js)}
window.go=t=>{{tl.seek(t,false)}}</script>'''
open("io/index.html","w").write(html)
