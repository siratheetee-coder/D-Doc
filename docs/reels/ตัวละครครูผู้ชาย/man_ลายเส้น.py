# -*- coding: utf-8 -*-
"""ครูผู้ชาย vector แบบมีข้อต่อ (ต้นแบบตัวละครของ Reels)
man(id, pose, face) -> svg · ท่าใน POSES · สีหน้าใน FACES · ปากพูดใช้ .mo (m-rest m-a m-e m-o m-m)"""
L="#4a2a1c";SK="#f3b98a";SK1="#fbcfa4";SH="#dd9464";HR="#241c20";HR1="#4b3d45";KH="#d3b27c";KH1="#e3c793";KS="#b08d58";KL="#6b4d27"
# แขน: (ต้นแขน, ปลายแขน, มือ, แบบมือ)  0 = ห้อยลง · บวก = กางออกด้านนอก
POSES=dict(
 rest=((7,-5,0,"relax"),(7,-5,0,"relax")),
 explain=((16,122,12,"open"),(8,-4,0,"relax")),
 both=((20,112,18,"open"),(20,112,18,"open")),
 point=((8,-4,0,"relax"),(14,150,2,"point")),
 side=((8,-4,0,"relax"),(48,62,0,"point")),
 think=((8,-4,0,"relax"),(-13,216,-6,"fist")),
 panic=((124,112,-22,"open"),(124,112,-22,"open")),
 ok=((8,-4,0,"relax"),(14,140,0,"thumb")))
# สีหน้า: (คิ้วซ้าย y,หมุน),(คิ้วขวา),ตา,ปาก,ลูกตา x,y
FACES=dict(
 smile=((0,0),(0,0),"open","smile",0,0), happy=((-7,-3),(-7,3),"happy","big",0,0),
 think=((2,7),(-13,8),"open","side",7,-9), tired=((3,-13),(3,13),"half","sad",0,4),
 panic=((-15,-12),(-15,12),"wide","shock",0,0))

def union(shapes,fill,w=5):
    """วาดเส้นขอบรอบทุกชิ้นก่อน แล้วค่อยทับด้วยสี ได้ขอบเดียวต่อเนื่อง · ชิ้น=(path,ความหนา) หนา0=ทึบ"""
    o="".join(f'<path d="{d}" fill="{"none" if t else L}" stroke="{L}" stroke-width="{t+2*w if t else 2*w}"/>' for d,t in shapes)
    i="".join(f'<path d="{d}" fill="{"none" if t else fill}" stroke="{fill if t else "none"}" stroke-width="{t}"/>' for d,t in shapes)
    return f'<g stroke-linecap="round" stroke-linejoin="round">{o}{i}</g>'
def line(d,w=4,c=L,o=1): return f'<path d="{d}" fill="none" stroke="{c}" stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round" opacity="{o}"/>'
def hand(k):
    # ปลายนิ้วชี้ไปทาง +y จากข้อมือ (0,0)
    palm="M-19 -14C-27 10 -31 30 -28 48C-24 62 24 62 28 48C31 30 25 10 19 -14Z"
    if k=="open":
        f=[("M-20 46L-29 84",16),("M-7 50L-10 97",17),("M8 50L10 95",17),("M21 45L29 79",15),("M22 20Q42 24 50 46",18)]
        return '<g transform="scale(-1 1)">'+union([(palm,0)]+f,SK)+line("M-14 53L-15 47M1 55L1 48M15 52L16 46",3.2,SH)+line("M15 22Q6 32 8 42",3.5,SH)+"</g>"
    if k=="relax":
        f=[("M-18 44L-16 78",17),("M-5 48L-2 86",17),("M9 48L10 82",17),("M20 40L20 68",15),("M-20 16Q-36 28 -33 50",17)]
        return '<g transform="scale(-1 1)">'+union([(palm,0)]+f,SK)+line("M-10 62L-9 76M4 62L4 78M15 58L15 70",3.2,SH)+"</g>"
    fist="M-19 -14C-34 12 -36 34 -28 50C-20 64 22 64 30 50C36 34 33 12 19 -14Z"
    knuck=line("M-13 34L-13 56M2 35L2 58M16 34L16 55",3.4,SH)
    th=union([("M-23 22L8 27",17)],SK,4)
    if k=="fist": return union([(fist,0)],SK)+knuck+th
    if k=="point": return union([(fist,0),("M-15 42L-17 100",19)],SK)+line("M2 35L2 58M16 34L16 55",3.4,SH)+th
    if k=="thumb": return f'<g transform="rotate(0)">'+union([(fist,0),("M-20 18Q-40 42 -36 84",21)],SK)+line("M-4 24H22M-4 38H24M-2 51H20",3.4,SH)+'</g>'
def arm(side,p):
    a,b,c,h=p;x=222 if side=="L" else 578;m="" if side=="L" else " scale(-1 1)"
    hs="".join(f'<g class="hn hn{side} h-{k}" style="opacity:{1 if k==h else 0}">{hand(k)}</g>' for k in("open","relax","fist","point","thumb"))
    flat="url(#kl)" if side=="L" else "url(#kr)"
    fore="M-29 0C-32 40 -26 110 -21 160L21 160C27 110 33 40 29 0C29 -38 -29 -38 -29 0Z"
    up="M-30 60V168C-30 206 30 206 30 168V60Z"
    sl="M10 -38C-22 -36 -42 -22 -48 -4C-60 30 -60 88 -56 124Q0 142 54 124C58 84 58 30 52 -8C46 -26 30 -38 10 -38Z"
    edge="M10 -38C-22 -36 -42 -22 -48 -4C-61 34 -60 88 -56 124Q0 142 54 124C57 96 58 70 56 44"
    return f'''<g transform="translate({x} {546-(26 if h=="fist" else 0)}){m}"><g class="a1{side}" transform="rotate({a})">
{union([(up,0)],SK)}<path d="M-29 128Q0 144 29 128V146Q0 160 -29 146Z" fill="{SH}" opacity=".7"/>
<path d="{sl}" fill="{flat}"/><path d="M26 20C44 30 54 60 54 122Q36 130 20 131C32 90 34 50 26 20Z" fill="{KS}" opacity=".45"/>{line(edge,5.5)}{line("M-54 107Q0 125 53 107",3,KL,.8)}{line("M-34 34Q-24 54 -36 74",3.5,KL,.4)}
<g transform="translate(0 168)"><g class="a2{side}" transform="rotate({b})"><g transform="translate(0 158)"><g class="a3{side}" transform="rotate({c})">{hs}</g></g>
<path d="{fore}" fill="{SK}"/><path d="M12 -10C15 50 11 110 7 160L21 160C27 110 33 40 29 0C29 -8 26 -14 22 -18Z" fill="{SH}" opacity=".5"/><path d="M-18.5 138H18.5V176H-18.5Z" fill="{SK}"/>{line("M-31 -2C-34 40 -28 104 -23 150M31 -2C35 40 29 104 23 150",5)}</g></g></g></g>'''

def eyes(mode):
    o=""
    for s,x in((-1,345),(1,455)):
        m=f'transform="translate({x} 318)'+(f' scale(-1 1)"' if s>0 else '"')
        ry=dict(open=25,half=25,wide=31)
        for k in("open","half","wide"):
            r=ry[k];al=f"M-27 4C-24 {-r} 20 {-r-4} 27 2C22 {r-3} -18 {r} -27 4Z"
            iris=f'<g class="pup"><circle cy="1" r="{17 if k!="wide" else 11}" fill="url(#ir)"/><circle cy="1" r="{8.5 if k!="wide" else 6}" fill="#160d0a"/><circle cx="{6*-s}" cy="-6" r="5.4" fill="#fff"/><circle cx="{-6*-s}" cy="8" r="2.6" fill="#fff" opacity=".8"/></g>'
            lid=f'<path d="M-34 -40H34V0Q0 -12 -34 2Z" fill="{SK}"/><path d="M-28 1Q0 -11 28 0" stroke="{L}" stroke-width="6.5" fill="none" stroke-linecap="round"/>' if k=="half" else ""
            o+=f'<g class="ey e-{k}" style="opacity:{1 if k==mode else 0}" {m}><clipPath id="c{k}{s}"><path d="{al}"/></clipPath><path d="{al}" fill="#fff"/><g clip-path="url(#c{k}{s})"><path d="M-30 -32H30V-12Q0 -20 -30 -6Z" fill="#c9b8b6" opacity=".55"/>{iris}{lid}</g>'+("" if k=="half" else f'<path d="M-30 6C-24 {-r-1} 20 {-r-5} 28 3" fill="none" stroke="#1d1113" stroke-width="7" stroke-linecap="round"/><path d="M-28 2L-36 -5" stroke="#1d1113" stroke-width="5" stroke-linecap="round"/>')+f'<path d="M-17 {r-6}Q2 {r+1} 20 {r-10}" stroke="{L}" stroke-width="2.6" fill="none" opacity=".6" stroke-linecap="round"/></g>'
        o+=f'<g class="ey e-happy" style="opacity:{1 if mode=="happy" else 0}" {m}><path d="M-27 10Q0 -24 27 8" fill="none" stroke="#1d1113" stroke-width="8" stroke-linecap="round"/></g><g class="ey e-blink" style="opacity:0" {m}><path d="M-27 4Q0 17 27 3" fill="none" stroke="#1d1113" stroke-width="7" stroke-linecap="round"/></g>'
    return o
def mouths(mode):
    D="#7a2420";T="#e8746a"
    def op(d,teeth="",tong=""): 
        return f'<path d="{d}" fill="{D}"/>{tong}{teeth}<path d="{d}" fill="none" stroke="{L}" stroke-width="5" stroke-linejoin="round"/>'
    M=dict(
     smile=line("M362 397Q400 424 440 395",6)+line("M388 432Q401 437 414 431",3.5,SH),
     big=op("M352 388Q400 400 448 386Q444 440 400 442Q358 440 352 388Z",'<path d="M357 391Q400 402 443 389L440 403Q400 414 361 404Z" fill="#fff"/>',f'<path d="M374 432Q400 412 428 430Q400 444 374 432Z" fill="{T}"/>'),
     side=line("M374 410Q398 400 426 408",6)+line("M390 432Q402 436 413 431",3.5,SH),
     sad=line("M368 418Q400 396 432 418",6), shock=op("M370 412C370 380 430 380 430 412C430 444 370 444 370 412Z","",f'<path d="M378 428Q400 414 422 428Q400 444 378 428Z" fill="{T}"/>'),
     a=op("M366 393Q400 399 434 392Q432 434 400 435Q370 434 366 393Z",'<path d="M370 395Q400 402 430 394L428 403Q400 410 373 404Z" fill="#fff"/>',f'<path d="M380 428Q400 413 420 427Q400 438 380 428Z" fill="{T}"/>'),
     e=op("M360 394Q400 404 440 393Q432 419 400 420Q368 419 360 394Z",'<path d="M364 396Q400 406 436 395L431 406Q400 414 369 406Z" fill="#fff"/>'),
     o=op("M382 408C382 388 418 388 418 408C418 430 382 430 382 408Z"),
     m=line("M368 402Q400 412 432 401",6))
    return "".join(f'<g class="mo m-{k}" style="opacity:{1 if k==mode else 0}">{v}</g>' for k,v in M.items())

def man(i="m",pose="rest",face="smile"):
    bl,br,e,mo,px,py=FACES[face];pl,pr=POSES[pose]
    face_d="M283 296C281 214 330 176 400 176C470 176 519 214 517 296C516 352 503 394 468 424C444 445 424 453 400 453C376 453 356 445 332 424C297 394 284 352 283 296Z"
    body="M400 470C330 486 262 492 232 512C196 536 190 600 196 680L232 1040H568L604 680C610 600 604 536 568 512C538 492 470 486 400 470Z"
    hairf="M274 306C256 246 254 188 290 154C302 112 360 78 420 86C474 70 524 102 530 146C547 176 550 210 541 240C539 268 534 288 526 306C517 292 516 262 510 240C506 218 499 202 486 186C474 214 440 236 388 242C402 232 411 224 416 214C384 240 342 250 306 248C299 260 296 274 292 288C288 298 281 304 274 306Z"
    svg=f'''<svg id="{i}" class="man" viewBox="0 0 800 1000" width="100%" height="100%" style="overflow:visible"><defs>
<linearGradient id="kh" x1="0" x2="1"><stop offset="0" stop-color="{KH1}"/><stop offset=".55" stop-color="{KH}"/><stop offset="1" stop-color="#c6a36b"/></linearGradient>
<linearGradient id="kl" x1="0" x2="1"><stop offset="0" stop-color="#d9b981"/><stop offset=".8" stop-color="{KH1}"/></linearGradient><linearGradient id="kr" x1="0" x2="1"><stop offset="0" stop-color="#bd9962"/><stop offset=".8" stop-color="#c4a069"/></linearGradient><linearGradient id="fc" x1=".1" y1="0" x2=".95" y2=".8"><stop offset="0" stop-color="{SK1}"/><stop offset=".6" stop-color="{SK}"/><stop offset="1" stop-color="#e9a878"/></linearGradient>
<linearGradient id="hr" x1="0" y1="0" x2=".6" y2="1"><stop offset="0" stop-color="#3d3239"/><stop offset=".6" stop-color="{HR}"/></linearGradient>
<radialGradient id="ir" cy=".7"><stop offset="0" stop-color="#9a5a31"/><stop offset="1" stop-color="#4a2415"/></radialGradient>
<radialGradient id="ck"><stop offset="0" stop-color="#f4775f" stop-opacity=".42"/><stop offset="1" stop-color="#f4775f" stop-opacity="0"/></radialGradient>
<clipPath id="fcl"><path d="{face_d}"/></clipPath><clipPath id="bcl"><path d="{body}"/></clipPath></defs>
<g class="all"><g class="bd"><path d="{body}" fill="url(#kh)" stroke="{L}" stroke-width="6" stroke-linejoin="round"/>
<g clip-path="url(#bcl)"><path d="M540 480C580 640 560 860 520 1060H660V480Z" fill="{KS}" opacity=".45"/><path d="M190 640C240 700 250 820 236 1040H190Z" fill="{KS}" opacity=".4"/>{line("M262 660Q292 690 284 740M540 660Q512 694 520 744",4,KL,.45)}</g>
<path d="M352 424V500Q400 560 448 500V424Z" fill="{SK}" stroke="{L}" stroke-width="5.5"/><path d="M355 440Q400 484 445 440V470Q402 506 355 474Z" fill="{SH}" opacity=".85"/>
<path d="M352 492L400 566L448 492L440 540L400 590L360 540Z" fill="#c98355" opacity=".5"/>
{line("M400 590V1040",4.5,KL)}{line("M418 596V1040",3,KL,.5)}{"".join(f'<circle cx="409" cy="{y}" r="7.5" fill="#f2dfb8" stroke="{KL}" stroke-width="3"/>' for y in(640,735,830,925))}
<path d="M350 474C322 484 300 500 296 510L336 604L402 572C380 540 360 508 350 474Z" fill="{KH1}" stroke="{L}" stroke-width="5.5" stroke-linejoin="round"/><path d="M450 474C478 484 500 500 504 510L464 604L398 572C420 540 440 508 450 474Z" fill="{KH}" stroke="{L}" stroke-width="5.5" stroke-linejoin="round"/>
{"".join(f'<g transform="translate({x} 672)"><path d="M0 0H104V98Q104 112 90 112H14Q0 112 0 98Z" fill="{KH}" stroke="{KL}" stroke-width="4"/><path d="M52 30V112" stroke="{KL}" stroke-width="3" opacity=".6"/><path d="M-4 -4H108V22L52 42L-4 22Z" fill="{KH1}" stroke="{KL}" stroke-width="4" stroke-linejoin="round"/><circle cx="52" cy="24" r="6.5" fill="#f2dfb8" stroke="{KL}" stroke-width="3"/></g>' for x in(264,446))}
<rect x="276" y="630" width="112" height="25" rx="5" fill="#1e3a8a" stroke="#12245a" stroke-width="3"/><rect x="281" y="634" width="102" height="6" rx="3" fill="#fff" opacity=".25"/>
<rect x="512" y="634" width="13" height="42" rx="5" fill="#2563eb" stroke="#12245a" stroke-width="3"/><rect x="520" y="642" width="5" height="28" rx="2" fill="#e2e8f0"/></g>
{"".join(f'<g transform="translate({x} 520) rotate({r})"><rect x="-44" y="-15" width="88" height="30" rx="10" fill="{KH1}" stroke="{L}" stroke-width="4.5"/><circle cx="{c}" r="6" fill="#f2dfb8" stroke="{KL}" stroke-width="3"/></g>' for x,r,c in())}
<g transform="translate(400 452) scale(1.13) translate(-400 -452)"><g class="hd"><path d="M278 290C262 220 300 130 400 126C500 130 538 220 522 290L512 352H288Z" fill="{HR}"/>
{"".join(f'<g transform="translate({x} 326) scale({s} 1)"><path d="M6 -32C-22 -48 -36 -18 -28 8C-22 34 -6 44 8 34Z" fill="{SK}" stroke="{L}" stroke-width="5.5"/><path d="M-4 -20C-20 -20 -20 6 -6 18" fill="none" stroke="{SH}" stroke-width="5" stroke-linecap="round"/></g>' for x,s in((286,1),(514,-1)))}
<path d="{face_d}" fill="url(#fc)" stroke="{L}" stroke-width="6"/>
<g clip-path="url(#fcl)"><path d="M280 170H520V262C506 250 494 232 484 212C450 236 396 240 346 226C318 236 306 254 300 290L280 300Z" fill="{SH}" opacity=".55"/><path d="M522 280C512 360 480 420 392 462H540V280Z" fill="{SH}" opacity=".38"/><circle cx="322" cy="376" r="36" fill="url(#ck)"/><circle cx="478" cy="376" r="36" fill="url(#ck)"/></g>
<g class="ft">{eyes(e)}
<g class="bL" transform="translate(0 {bl[0]}) rotate({bl[1]} 343 270)"><path d="M308 280C318 260 346 254 378 264C382 268 380 274 375 275C350 269 328 274 315 286C310 288 306 285 308 280Z" fill="{HR}"/></g><g class="bR" transform="translate(0 {br[0]}) rotate({br[1]} 457 270)"><path d="M492 280C482 260 454 254 422 264C418 268 420 274 425 275C450 269 472 274 485 286C490 288 494 285 492 280Z" fill="{HR}"/></g>
<path d="M402 332C408 350 414 360 410 366C406 372 394 372 390 367" fill="none" stroke="#b5683f" stroke-width="5" stroke-linecap="round"/><path d="M396 336L404 334L411 360L402 362Z" fill="#fff" opacity=".22"/>
{mouths(mo)}
<g class="gl"><g fill="#dbeafe" fill-opacity=".13" stroke="#1f2430" stroke-width="6.5"><circle cx="345" cy="319" r="46"/><circle cx="455" cy="319" r="46"/></g><path d="M390 312Q400 303 410 312M299 314L284 308M501 314L516 308" fill="none" stroke="#1f2430" stroke-width="6.5" stroke-linecap="round"/><path d="M316 302Q322 286 336 282M426 302Q432 286 446 282" fill="none" stroke="#fff" stroke-width="5" stroke-linecap="round" opacity=".75"/></g></g>
<path d="{hairf}" fill="url(#hr)" stroke="#171114" stroke-width="5.5" stroke-linejoin="round"/>
<g fill="none" stroke="{HR1}" stroke-linecap="round"><path d="M298 200C310 150 360 116 424 122" stroke-width="10"/><path d="M322 222C348 184 396 156 448 158" stroke-width="7"/><path d="M372 224C402 206 430 190 452 178" stroke-width="5"/><path d="M486 122C508 134 520 154 524 178" stroke-width="7"/><path d="M522 206C528 224 529 242 527 260" stroke-width="5"/></g><path d="M486 186C486 160 472 130 444 108" fill="none" stroke="#171114" stroke-width="4.5" stroke-linecap="round"/></g></g>
{arm("L",pl)}{arm("R",pr)}</g></svg>'''
    svg=svg.replace('class="pup"',f'class="pup" transform="translate({px} {py})"')
    for k in "kh kl kr fc hr ir ck fcl bcl".split(): svg=svg.replace(f'id="{k}"',f'id="{i}{k}"').replace(f'url(#{k})',f'url(#{i}{k})')
    return svg.replace('id="c',f'id="{i}c').replace('url(#copen',f'url(#{i}copen').replace('url(#chalf',f'url(#{i}chalf').replace('url(#cwide',f'url(#{i}cwide')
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
SHEET=[("rest","smile"),("explain","smile"),("both","happy"),("think","think"),("rest","tired"),("panic","panic"),("point","happy"),("side","smile"),("ok","happy")]
if __name__=="__main__":
    open("t.html","w").write('<meta charset=utf-8><body style="margin:0;display:grid;grid-template-columns:repeat(5,420px);background:#3b82f6">'+"".join(f'<div style="width:420px;height:525px;overflow:hidden">{man(f"x{k}",p,f)}</div>' for k,(p,f) in enumerate(SHEET)))
