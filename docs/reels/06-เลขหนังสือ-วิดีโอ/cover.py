import re
from man import man
b=open('build.py').read()
ff="@font-face{font-family:P;src:url(Prompt-Bold.ttf);font-weight:700}@font-face{font-family:P;src:url(Prompt-Medium.ttf);font-weight:500}";fam="P"
rays="".join(f'<path d="M0 -40V-120" transform="rotate({a})" stroke="currentColor" stroke-width="12" stroke-linecap="round"/>' for a in range(0,360,30))
fw=lambda x,y,s,c:f'<svg style="position:absolute;left:{x}px;top:{y}px;width:{s}px;color:{c}" viewBox="-130 -130 260 260">{rays}</svg>'
open('cover.html','w').write(f'''<!doctype html><meta charset=utf-8><style>{ff}*{{margin:0;box-sizing:border-box}}body{{width:1080px;height:1920px;position:relative;overflow:hidden;font-family:{fam};font-weight:700;background:linear-gradient(#0f172a,#1e1b4b 40%,#4c1d95);color:#fff;text-align:center}}
.h{{position:absolute;left:0;right:0;top:290px;line-height:1.28}}.h p{{font-size:104px}}.h .b{{font-size:172px;color:#fde047;line-height:1.3;text-shadow:0 10px 0 #0006}}
.m{{position:absolute;left:190px;top:800px;width:700px;height:875px}}.d{{position:absolute;left:0;right:0;top:1500px;height:420px;background:linear-gradient(#7c4a21,#4a2a12)}}
.t{{position:absolute;width:330px;border-radius:34px;background:#fff;color:#1e293b;box-shadow:0 20px 50px #0008;padding:22px 10px 26px;font-size:68px;line-height:1.25}}.t i{{display:block;font-style:normal;font-size:44px;color:#64748b;font-weight:500}}</style>
{fw(40,120,230,"#fde047")}{fw(820,170,190,"#fb7185")}{fw(880,740,150,"#67e8f9")}
<div class="h"><p>ปีใหม่ 2570</p><p>เลขหนังสือต้อง</p><p class="b">เริ่ม 1 ใหม่?</p></div>
<div class="m">{man("c","both","think")}</div><div class="d"></div>
<div class="t" style="left:60px;top:1395px;transform:rotate(-5deg);border-top:22px solid #16a34a"><i>เริ่มใหม่</i>1/2570</div><div class="t" style="right:60px;top:1395px;transform:rotate(5deg);border-top:22px solid #ea580c"><i>หรือนับต่อ</i>39/2570</div>''')
