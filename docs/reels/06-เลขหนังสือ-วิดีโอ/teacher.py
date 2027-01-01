SK,SK2,HR,KH,KH2="#f6c9a0","#e9ad7c","#3b2a26","#c8a46a","#a9854e"
def teacher(mood):
    tired,panic,happy=(mood==m for m in("tired","panic","happy"))
    hair=f'<path d="M170 250C150 110 240 70 300 70C370 70 455 110 430 250C440 300 425 330 412 345L188 345C172 325 160 300 170 250Z" fill="{HR}"/><g class="bun"><circle cx="300" cy="62" r="46" fill="{HR}"/>'
    if not happy: hair+=f'<path d="M262 40L232 6M286 22L276-18M322 22L340-16M342 44L380 14" stroke="{HR}" stroke-width="9" stroke-linecap="round"/>'
    hair+='</g>'
    body=f'<path d="M95 640C95 480 170 420 250 405L350 405C430 420 505 480 505 640Z" fill="{KH}"/><path d="M250 405L300 470L350 405L330 385H270Z" fill="{SK2}"/><path d="M250 402L212 432L268 478L300 452ZM350 402L388 432L332 478L300 452Z" fill="{KH2}"/><rect x="352" y="505" width="86" height="12" rx="4" fill="#1e3a8a"/>'
    face=f'<rect x="265" y="320" width="70" height="90" rx="30" fill="{SK2}"/><circle cx="186" cy="245" r="22" fill="{SK2}"/><circle cx="414" cy="245" r="22" fill="{SK2}"/><path d="M190 220C190 130 245 118 300 118C355 118 410 130 410 220C410 310 360 358 300 358C240 358 190 310 190 220Z" fill="{SK}"/><path d="M186 230C190 140 240 100 300 104C370 104 412 140 414 230C396 196 372 170 340 156C300 186 230 180 186 230Z" fill="{HR}"/>'
    if tired:
        eyes='<g class="blink"><circle cx="250" cy="243" r="25" fill="#fff"/><circle cx="350" cy="243" r="25" fill="#fff"/><circle cx="250" cy="250" r="10" fill="#1f2937"/><circle cx="350" cy="250" r="10" fill="#1f2937"/></g>'+f'<path d="M222 243A28 28 0 0 1 278 243ZM322 243A28 28 0 0 1 378 243Z" fill="{SK2}"/>'+'<path d="M232 281Q250 291 268 281M332 281Q350 291 368 281" stroke="#a78bba" stroke-width="7" fill="none" stroke-linecap="round"/><path d="M222 200L272 210M378 200L328 210" stroke="#3b2a26" stroke-width="9" stroke-linecap="round"/><path d="M272 322Q300 306 328 322" stroke="#7c2d12" stroke-width="8" fill="none" stroke-linecap="round"/>'
    elif panic:
        eyes='<circle cx="250" cy="240" r="31" fill="#fff"/><circle cx="350" cy="240" r="31" fill="#fff"/><g class="dart"><circle cx="250" cy="240" r="8" fill="#1f2937"/><circle cx="350" cy="240" r="8" fill="#1f2937"/></g><path d="M216 196L268 180M384 196L332 180" stroke="#3b2a26" stroke-width="10" stroke-linecap="round"/><ellipse class="mouth" cx="300" cy="318" rx="30" ry="24" fill="#7c2d12"/><ellipse cx="300" cy="332" rx="17" ry="8" fill="#ef4444"/>'
    elif mood=="think":
        eyes='<circle cx="250" cy="242" r="26" fill="#fff"/><circle cx="350" cy="242" r="26" fill="#fff"/><g class="dart"><circle cx="256" cy="234" r="11" fill="#1f2937"/><circle cx="356" cy="234" r="11" fill="#1f2937"/></g><path d="M222 196Q250 180 276 192M322 182Q350 162 378 178" stroke="#3b2a26" stroke-width="9" fill="none" stroke-linecap="round"/><path d="M280 318Q300 310 324 322" stroke="#7c2d12" stroke-width="8" fill="none" stroke-linecap="round"/>'
    else:
        eyes='<path d="M226 246Q250 216 274 246M326 246Q350 216 374 246" stroke="#1f2937" stroke-width="10" fill="none" stroke-linecap="round"/><path d="M250 296Q300 356 350 296Z" fill="#7c2d12"/><path d="M262 300Q300 312 338 300L334 308Q300 318 266 308Z" fill="#fff"/><circle cx="218" cy="286" r="17" fill="#fb7185" opacity=".45"/><circle cx="382" cy="286" r="17" fill="#fb7185" opacity=".45"/>'
    eyes+='<path d="M213 240a37 37 0 1 0 74 0a37 37 0 1 0-74 0M313 240a37 37 0 1 0 74 0a37 37 0 1 0-74 0M287 238Q300 228 313 238" stroke="#475569" stroke-width="6" fill="none"/>'
    arm=lambda d:f'<path d="{d}" stroke="{KH}" stroke-width="66" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
    hand=lambda x,y,r=0:f'<g transform="translate({x} {y}) rotate({r})"><circle r="31" fill="{SK}"/><path d="M-20-14L-26-46M-4-22L-5-58M12-20L16-53M25-8L38-34" stroke="{SK}" stroke-width="15" stroke-linecap="round"/></g>'
    if panic: arms=arm("M130 560L62 400L128 262")+arm("M470 560L538 400L472 262")+hand(158,176,28)+hand(442,176,-28)
    elif tired or mood=="think": arms=arm("M470 590L520 470L436 378")+f'<circle cx="414" cy="338" r="38" fill="{SK}"/><path d="M392 318L382 286M408 306L404 270" stroke="{SK}" stroke-width="17" stroke-linecap="round"/>'
    else: arms=arm("M470 590L545 470L528 360")+f'<circle cx="524" cy="312" r="36" fill="{SK}"/><path d="M512 296L508 244" stroke="{SK}" stroke-width="22" stroke-linecap="round"/>'
    fx=''
    if panic: fx='<g class="sweat" fill="#7dd3fc"><path d="M150 100q-20 30 0 40q20-10 0-40M452 96q-20 30 0 40q20-10 0-40M110 160q-16 24 0 32q16-8 0-32"/></g>'
    if tired: fx='<g class="sweat"><path d="M446 158q-18 28 0 38q18-10 0-38" fill="#7dd3fc"/></g>'
    return f'<svg viewBox="0 -40 600 680" width="100%" height="100%" style="overflow:visible">{hair}{body}<g class="head">{face}{eyes}</g>{arms}{fx}</svg>'
if __name__=="__main__":
    open("t.html","w").write('<body style="margin:0;display:flex;background:#334155">'+"".join(f'<div style="width:420px;height:480px">{teacher(m)}</div>' for m in("tired","panic","happy")))
