# -*- coding: utf-8 -*-
"""ครูผู้ชาย vector แบบ flat มีข้อต่อ (ต้นแบบตัวละครของ Reels)
man(id, pose, face, glasses=True) -> svg · ท่าใน POSES · สีหน้าใน FACES · ปากพูดใช้ .mo (m-rest m-a m-e m-o m-m)"""
SK="#e0a878";SD="#c08a5f";SL="#a86f48";EAR="#a9744e";HR="#231a1b";BK="#1b1314"
KH="#d9bb85";KH1="#e6cc9b";KD="#c3a26a";KL="#a5854f";PK="#e8698a"
# แขน: (ต้นแขน, ปลายแขน, มือ, แบบมือ)  0 = ห้อยลง · บวก = กางออกด้านนอก
POSES=dict(
 rest=((7,-5,0,"relax"),(7,-5,0,"relax")),
 explain=((16,122,12,"open"),(8,-4,0,"relax")),
 both=((20,112,18,"open"),(20,112,18,"open")),
 point=((8,-4,0,"relax"),(14,150,2,"point")),
 side=((8,-4,0,"relax"),(48,62,0,"point")),
 think=((8,-4,0,"relax"),(-13,216,-6,"fist")),
 panic=((126,98,-12,"open"),(126,98,-12,"open")),
 ok=((8,-4,0,"relax"),(14,140,0,"thumb")))
# สีหน้า: (คิ้วซ้าย y,หมุน),(คิ้วขวา),ตา,ปาก,ลูกตา x,y
FACES=dict(
 smile=((0,0),(0,0),"open","smile",0,0), happy=((-7,-3),(-7,3),"happy","big",0,0),
 think=((2,7),(-13,8),"open","side",7,-9), tired=((3,-13),(3,13),"half","sad",0,4),
 panic=((-9,-12),(-9,12),"wide","shock",0,0))


def line(d,w=4,c=SL,o=1): return f'<path d="{d}" fill="none" stroke="{c}" stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round" opacity="{o}"/>'
def union(shapes,w=3.5):
    """มือ: ขอบสีผิวเข้มเส้นบางรอบทุกชิ้น แล้วทับด้วยสีผิว · ชิ้น=(path,ความหนา) หนา0=ทึบ"""
    o="".join(f'<path d="{d}" fill="{"none" if t else SL}" stroke="{SL}" stroke-width="{t+2*w if t else 2*w}"/>' for d,t in shapes)
    i="".join(f'<path d="{d}" fill="{"none" if t else SK}" stroke="{SK if t else "none"}" stroke-width="{t}"/>' for d,t in shapes)
    return f'<g stroke-linecap="round" stroke-linejoin="round">{o}{i}</g>'
def hand(k):
    palm="M-22 -14C-30 10 -34 30 -30 48C-26 64 26 64 30 48C34 30 28 10 22 -14Z"
    if k=="open":
        return '<g transform="scale(-1 1)">'+union([(palm,0),("M-20 46L-31 84",20),("M-7 50L-11 98",21),("M9 50L11 96",21),("M22 45L32 79",19),("M22 20Q44 22 54 44",21)])+line("M12 24Q4 34 8 44",3.5)+"</g>"
    if k=="relax":
        return '<g transform="scale(-1 1)">'+union([(palm,0),("M-18 44L-16 76",20),("M-5 48L-2 84",20),("M9 48L10 80",20),("M20 40L20 66",18),("M-20 16Q-38 28 -35 50",20)])+"</g>"
    fist="M-22 -14C-36 12 -38 34 -30 50C-22 66 24 66 32 50C38 34 35 12 22 -14Z"
    knuck=line("M-13 36L-13 56M2 37L2 58M16 36L16 55",3.5);th=union([("M-23 22L8 27",20)],3)
    if k=="fist": return union([(fist,0)])+knuck+th
    if k=="point": return union([(fist,0),("M-15 42L-17 102",22)])+line("M2 37L2 58M16 36L16 55",3.5)+th
    if k=="thumb": return union([(fist,0),("M-20 18Q-42 42 -38 86",24)])+line("M-4 24H22M-4 38H24M-2 51H20",3.5)
def arm(side,p):
    a,b,c,h=p;x=222 if side=="L" else 578;m="" if side=="L" else " scale(-1 1)"
    hs="".join(f'<g class="hn hn{side} h-{k}" style="opacity:{1 if k==h else 0}">{hand(k)}</g>' for k in("open","relax","fist","point","thumb"))
    fore="M-33 0C-35 40 -28 110 -22 160L22 160C28 110 35 40 33 0C33 -44 -33 -44 -33 0Z"
    sl="M10 -40C-26 -40 -46 -22 -52 0C-64 36 -64 90 -60 124Q-60 134 -50 135H48Q58 134 58 124C62 84 62 30 54 -6C46 -28 30 -40 10 -40Z"
    return f'''<g transform="translate({x} {546-(26 if h=="fist" else 0)}){m}"><g class="a1{side}" transform="rotate({a})">
<path d="M-33 60V168C-33 212 33 212 33 168V60Z" fill="{SK}"/><path d="M-33 130H33V150Q0 158 -33 150Z" fill="{SD}"/>
<path d="{sl}" fill="{KD if side=="R" else KH1}"/><path d="M-62 108H60L58 124Q58 134 48 135H-50Q-60 134 -60 124Z" fill="{KL}" opacity=".45"/>{line("M57 40C61 70 60 98 58 122",4,KL,.9)}
<g transform="translate(0 168)"><g class="a2{side}" transform="rotate({b})"><g transform="translate(0 158)"><g class="a3{side}" transform="rotate({c})">{hs}</g></g>
<path d="{fore}" fill="{SK}"/><path d="M-20.5 140H20.5V180H-20.5Z" fill="{SK}"/>{line("M-33 6C-34 44 -28 104 -24 150M33 6C34 44 28 104 24 150",3.5)}</g></g></g></g>'''
def eyes(mode):
    o=""
    for s,x in((-1,343),(1,457)):
        g=f'transform="translate({x} 322)"'
        ball=lambda rx,ry:f'<g class="pup"><ellipse rx="{rx}" ry="{ry}" fill="{BK}"/><circle cx="4" cy="{-ry*.42:.1f}" r="{rx*.36:.1f}" fill="#fff"/></g>'
        E=dict(open=ball(16,20),wide='<ellipse rx="27" ry="30" fill="#fff"/>'+ball(11,13),
          half=ball(15,17).replace('cy="-7.1"','cy="4"')+f'<path d="M-25 -24H25V-3H-25Z" fill="{SK}"/><path d="M-22 -3H22" stroke="{BK}" stroke-width="7" stroke-linecap="round"/>',
          happy=f'<path d="M-21 8Q0 -24 21 8" fill="none" stroke="{BK}" stroke-width="9" stroke-linecap="round"/>',
          blink=f'<path d="M-19 2Q0 12 19 2" fill="none" stroke="{BK}" stroke-width="8" stroke-linecap="round"/>')
        o+="".join(f'<g class="ey e-{k}" style="opacity:{1 if k==mode else 0}" {g}>{v}</g>' for k,v in E.items())
    return o
def mouths(mode):
    W="#4a1020";T="#e8698a"
    def op(d,teeth="",tong=""): return f'<path d="{d}" fill="{W}"/>{tong}{teeth}'
    M=dict(smile=line("M360 398Q400 430 440 398",10,W),
     big=op("M346 386Q400 394 454 386Q450 446 400 446Q350 446 346 386Z",'<path d="M350 387Q400 394 450 387L447 404Q400 410 353 404Z" fill="#fff"/>',f'<ellipse cx="400" cy="436" rx="26" ry="10" fill="{T}"/>'),
     side=line("M374 410Q400 400 428 406",10,W),sad=line("M364 418Q400 390 436 418",10,W),
     shock=op("M370 412C370 378 430 378 430 412C430 448 370 448 370 412Z","",f'<ellipse cx="400" cy="430" rx="18" ry="8" fill="{T}"/>'),
     a=op("M360 390Q400 396 440 390Q438 438 400 438Q362 438 360 390Z",'<path d="M363 391Q400 396 437 391L434 404Q400 409 366 404Z" fill="#fff"/>',f'<ellipse cx="400" cy="430" rx="20" ry="8" fill="{T}"/>'),
     e=op("M354 391Q400 400 446 391Q436 423 400 423Q364 423 354 391Z",'<path d="M358 392Q400 400 442 392L436 406Q400 412 364 406Z" fill="#fff"/>'),
     o=op("M378 408C378 384 422 384 422 408C422 434 378 434 378 408Z"),m=line("M368 402Q400 414 432 402",10,W))
    return "".join(f'<g class="mo m-{k}" style="opacity:{1 if k==mode else 0}">{v}</g>' for k,v in M.items())
def man(i="m",pose="rest",face="smile",glasses=True):
    bl,br,e,mo,px,py=FACES[face];pl,pr=POSES[pose]
    face_d="M270 290C270 200 322 160 400 160C478 160 530 200 530 290C530 392 478 456 400 456C322 456 270 392 270 290Z"
    body="M400 480C330 484 262 492 228 512C194 536 190 600 196 680L226 1040H574L604 680C610 600 606 536 572 512C538 492 470 484 400 480Z"
    hair="M262 322C246 254 250 190 298 154C306 142 318 134 332 128L340 104L368 118L392 90L416 114L450 92L462 120C530 142 556 240 538 322L520 300C518 262 508 236 490 214C470 224 448 226 428 220L436 198C400 226 350 238 306 234C290 254 282 284 280 306Z"
    g=f'<g fill="none" stroke="#2b2f3a" stroke-width="7"><circle cx="343" cy="322" r="45"/><circle cx="457" cy="322" r="45"/><path d="M388 316Q400 307 412 316M298 316L274 310M502 316L526 310" stroke-linecap="round"/></g>' if glasses else ""
    ears="".join(f'<ellipse cx="{x}" cy="330" rx="27" ry="36" fill="{SK}"/><ellipse cx="{x}" cy="330" rx="13" ry="21" fill="{EAR}" opacity=".75"/>' for x in(262,538))
    pk="".join(f'<g transform="translate({x} 676)"><path d="M0 0H100V88Q100 106 82 106H18Q0 106 0 88Z" fill="{KD}"/><path d="M-4 -4H104V16Q104 22 98 25L50 42L2 25Q-4 22 -4 16Z" fill="{KH1}"/><circle cx="50" cy="20" r="6" fill="{KL}"/></g>' for x in(274,442))
    svg=f'''<svg id="{i}" class="man" viewBox="0 0 800 1000" width="100%" height="100%" style="overflow:visible"><defs><clipPath id="{i}b"><path d="{body}"/></clipPath><clipPath id="{i}f"><path d="{face_d}"/></clipPath></defs>
<g class="all"><g class="bd"><path d="{body}" fill="{KH}"/><g clip-path="url(#{i}b)"><path d="M520 470C566 640 548 860 500 1060H660V470Z" fill="{KD}" opacity=".7"/></g>
<path d="M342 420V494Q400 562 458 494V420Z" fill="{SD}"/><path d="M342 486L400 572L458 486L452 520L400 594L348 520Z" fill="{KL}" opacity=".6"/>
{line("M400 590V1040",5,KL)}{"".join(f'<circle cx="400" cy="{y}" r="8" fill="#f6e8c8"/>' for y in(646,740,834,928))}
<path d="M344 470C316 482 298 498 292 510L332 606Q336 612 342 608L402 574C376 540 354 508 344 470Z" fill="{KH1}"/><path d="M456 470C484 482 502 498 508 510L468 606Q464 612 458 608L398 574C424 540 446 508 456 470Z" fill="{KH1}"/>{line("M340 609L400 574L460 609",4,KL,.8)}
{pk}<rect x="276" y="632" width="98" height="26" rx="6" fill="#1e3a8a"/><rect x="508" y="636" width="13" height="42" rx="6" fill="#2563eb"/></g>
<g transform="translate(400 452) scale(1.12) translate(-400 -452)"><g class="hd">{ears}<path d="{face_d}" fill="{SK}"/><g clip-path="url(#{i}f)"><path d="M460 150C520 250 500 400 400 470H560V150Z" fill="{SD}" opacity=".22"/></g>
<ellipse cx="322" cy="384" rx="29" ry="17" fill="{PK}" opacity=".75"/><ellipse cx="478" cy="384" rx="29" ry="17" fill="{PK}" opacity=".75"/>
<g class="ft">{line("M402 334C396 348 388 366 394 372Q400 378 410 374",7,SL)}{eyes(e)}{mouths(mo)}{g}
<g class="bL" transform="translate(0 {bl[0]}) rotate({bl[1]} 343 270)"><path d="M314 268Q342 254 374 264" fill="none" stroke="{BK}" stroke-width="15" stroke-linecap="round"/></g><g class="bR" transform="translate(0 {br[0]}) rotate({br[1]} 457 270)"><path d="M486 268Q458 254 426 264" fill="none" stroke="{BK}" stroke-width="15" stroke-linecap="round"/></g></g>
<path d="{hair}" fill="{HR}" stroke="{HR}" stroke-width="6" stroke-linejoin="round"/></g></g>
{arm("L",pl)}{arm("R",pr)}</g></svg>'''
    return svg.replace('class="pup"',f'class="pup" transform="translate({px} {py})"')
# ---------- ตัวช่วยขยับ (คืนค่าเป็นโค้ด gsap ใช้กับ timeline ชื่อ tl)
def pose_js(i,p,t,d=.4):
    o=[]
    for side,v in zip("LR",POSES[p]):
        for k,a in zip((1,2,3),v): o.append(f'tl.to("#{i} .a{k}{side}",{{rotation:{a},svgOrigin:"0 0",duration:{d},ease:"back.out(1.3)",immediateRender:false}},{t:.3f});')
        o.append(f'tl.set("#{i} .hn{side}",{{opacity:0}},{t+d*.3:.3f});tl.set("#{i} .hn{side}.h-{v[3]}",{{opacity:1}},{t+d*.3:.3f});')
    return "".join(o)
def face_js(i,f,t):
    bl,br,e,m,x,y=FACES[f]
    return (f'tl.set("#{i} .ey",{{opacity:0}},{t:.3f});tl.set("#{i} .e-{e}",{{opacity:1}},{t:.3f});'+mouth_js(i,m,t)+
      f'tl.set("#{i} .pup",{{attr:{{transform:"translate({x} {y})"}}}},{t:.3f});tl.set("#{i} .bL",{{attr:{{transform:"translate(0 {bl[0]}) rotate({bl[1]} 343 270)"}}}},{t:.3f});tl.set("#{i} .bR",{{attr:{{transform:"translate(0 {br[0]}) rotate({br[1]} 457 270)"}}}},{t:.3f});')
def mouth_js(i,m,t): return f'tl.set("#{i} .mo",{{opacity:0}},{t:.3f});tl.set("#{i} .m-{m}",{{opacity:1}},{t:.3f});'
def idle_js(i,a,b,eye="open"):
    """โยกหัวเบาๆ หายใจ และกะพริบตา (eye=ตาที่ใช้อยู่ ถ้า happy ไม่กะพริบ)"""
    n=max(1,int((b-a)/.8));o=f'tl.fromTo("#{i} .hd",{{rotation:-1.8,svgOrigin:"400 452"}},{{rotation:1.8,duration:.8,repeat:{n},yoyo:true,ease:"sine.inOut"}},{a:.3f});tl.fromTo("#{i} .bd",{{scaleY:1,svgOrigin:"400 1000"}},{{scaleY:1.008,duration:1.1,repeat:{max(1,int((b-a)/1.1))},yoyo:true,ease:"sine.inOut"}},{a:.3f});'
    t=a+1.1
    while t<b-.2 and eye!="happy":
        o+=f'tl.set("#{i} .e-{eye}",{{opacity:0}},{t:.3f});tl.set("#{i} .e-blink",{{opacity:1}},{t:.3f});tl.set("#{i} .e-blink",{{opacity:0}},{t+.12:.3f});tl.set("#{i} .e-{eye}",{{opacity:1}},{t+.12:.3f});';t+=2.7
    return o
def talk_js(i,words,T,a,b,rest="smile"):
    """ขยับปากตามคำ: words=[{text,start,end}] จากตัวถอดเสียง, T=ฟังก์ชันแปลงเวลาเสียงเป็นเวลาวิดีโอ"""
    o="";last=None;pe=None;W=[w for w in words if a<=T(w["start"]+1e-3)<b]
    for w in W:
        t=T(w["start"]+1e-3);x=w["text"]
        if pe is not None and t-pe>.1: o+=mouth_js(i,rest,pe);last=None
        k="o" if any(c in x for c in "โอูุวๆ") else "a" if any(c in x for c in "าะัแำไใ") else "e" if any(c in x for c in "ิีึืเ็") else "m" if x[0] in "มบปพ" else last or "e"
        if k==last and k!="m" and t-tl0>.13: k={"a":"e","e":"a","o":"e"}[k]
        if k!=last: o+=mouth_js(i,k,t);tl0=t
        last=k;pe=t+w["end"]-w["start"]
    return o+(mouth_js(i,rest,min(pe,b)) if pe else "")
SHEET=[("rest","smile"),("explain","smile"),("both","happy"),("think","think"),("rest","tired"),("panic","panic"),("point","happy"),("side","smile"),("ok","happy"),("explain","smile")]
if __name__=="__main__":
    open("t.html","w").write('<meta charset=utf-8><body style="margin:0;display:grid;grid-template-columns:repeat(5,420px);background:#3b82f6">'+"".join(f'<div style="width:420px;height:525px;overflow:hidden">{man(f"x{k}",p,f,k<9)}</div>' for k,(p,f) in enumerate(SHEET)))
