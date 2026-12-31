import json,subprocess as sp
d=json.load(open('rec/ts.json'));s=d['s'];ev=dict(json.load(open('rec/ev.json')));A=d['t0']-s[0];D=ev['done'];U=ev['upload']
TY=4;OT=1.25   # ช่วงพิมพ์เร่ง 4 เท่า ช่วงอื่น 1.25 เท่า ตอนจบความเร็วปกติ
end=A+D;typ=[(a+A,b+A) for a,b in json.load(open('rec/seg.json'))]
hold=[(A+U+.5,A+U+2.7)]   # ตอนโชว์รูปรายการ ความเร็วปกติ
cuts=sorted({0,end,*[x for q in typ+hold for x in q]})
rate=lambda t: TY if any(a<=t<b for a,b in typ) else 1 if t>=end or any(a<=t<b for a,b in hold) else OT
P=[];o=0   # (เวลาจริงเริ่ม, เวลาคลิปเริ่ม, ความเร็ว)
for a,b in zip(cuts,cuts[1:]+[end+9]): P.append((a,o,rate((a+b)/2)));o+=(b-a)/P[-1][2]
def m(t):
    a,q,r=[p for p in P if p[0]<=t][-1];return q+(t-a)/r
L=m(end)+4
l=['ffconcat version 1.0']
for i,t in enumerate(s):
    n=s[i+1]-s[0] if i+1<len(s) else end+8
    l+=[f"file r/{i:05d}.jpg",f"duration {m(n)-m(t-s[0]):.6f}"]
open('rec/l.txt','w').write("\n".join(l))
real="+".join(f"clip(t-{q:.3f}\\,0\\,{(P[k+1][1]-q) if k+1<len(P) else 99:.3f})*{r}" for k,(a,q,r) in enumerate(P))
c=f"min(max({real}-{A:.3f}\\,0)\\,{D:.2f})"
txt=rf"%{{eif\:trunc({c}/60)\:d}}\:%{{eif\:mod(trunc({c})\,60)\:d\:2}}.%{{eif\:trunc(mod({c}*10\,10))\:d}}"
u=[m(x) for x in hold[0]]
f=(f"[0:v]fps=30,scale=780:1520:flags=bilinear[v];[1:v][v]overlay=150:260[x];[x][2:v]overlay=150:700:enable='between(t,{u[0]:.2f},{u[1]:.2f})'[y];"
f"[y][3:v]overlay=150:560:enable='gt(t,{m(end)+.8:.2f})'[z];[z]drawtext=fontfile=Prompt-Bold.ttf:fontsize=84:fontcolor=0x1e3a8a:x=860-tw/2:y=126-th/2:text='{txt}',"
f"scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[o]")
print(A,D,L)
n=4
ps=[]
import os
base=["ffmpeg","-y","-v","error","-f","concat","-safe","0","-i","rec/l.txt","-loop","1","-framerate","30","-i","bg.png","-loop","1","-framerate","30","-i","up.png","-loop","1","-framerate","30","-i","end.png"]
sp.run(base+["-filter_complex",f,"-map","[o]","-t",f"{L:.2f}","-r","30","-c:v","libx264","-preset","veryfast","-crf","19","-movflags","+faststart","demo2.mp4"],check=True)
