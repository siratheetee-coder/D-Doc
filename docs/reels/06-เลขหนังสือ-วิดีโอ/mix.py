import json,subprocess,sys,numpy as np
exec(open('build.py').read().split('js=[]')[0].replace('from teacher import teacher',''))
take=sys.argv[1] if len(sys.argv)>1 else '1'
SR=48000;TOT=json.load(open('meta.json'))['frames']/30;N=int(TOT*SR);rng=np.random.default_rng(3)
def load(f):
    b=subprocess.run(["ffmpeg","-v","error","-i",f"a/{f}.mp3","-ac","2","-ar",str(SR),"-f","f32le","-"],capture_output=True,check=True).stdout
    return np.frombuffer(b,np.float32).reshape(-1,2).copy()
def lp(x,k): return np.convolve(x,np.ones(k)/k,'same')
tt=lambda d:np.arange(int(d*SR))/SR
st=lambda x:np.stack([x,x],1).astype(np.float32)
def key():
    t=tt(.05);n=rng.normal(size=len(t));n=n-lp(n,12);return st((n*np.exp(-t*170)*.6+np.sin(2*np.pi*rng.uniform(170,240)*t)*np.exp(-t*90)*.5))
def paper():
    t=tt(.34);n=rng.normal(size=len(t));n=lp(n,3)-lp(n,40);return st(n*np.sin(np.pi*t/.34)**1.5*(.6+.4*np.sin(2*np.pi*23*t))*1.3)
t=tt(.26);err=st((np.sign(np.sin(2*np.pi*(np.where(t<.11,440,330))*t))*.25+np.sin(2*np.pi*np.where(t<.11,440,330)*t)*.5)*np.minimum(1,(.26-t)*18)*np.minimum(1,t*200))
t=tt(2.4);f=180+900*(t/2.4)**2;ris=st((np.sin(2*np.pi*np.cumsum(f)/SR)*.35+lp(rng.normal(size=len(t)),6)*.5)*(t/2.4)**2)
t=tt(.7);stop=st(np.sin(2*np.pi*np.cumsum(520*np.exp(-t*5)+45)/SR)*np.exp(-t*4))
KEYS=[key() for _ in range(8)];PAP=[paper() for _ in range(5)]
S={k:load(k) for k in("pop","tick","ding","whoosh","thud")};
t=tt(1.1);fw=st((np.sin(2*np.pi*np.cumsum(500+900*np.minimum(t,.3)/.3)/SR)*.12*(t<.3)+lp(rng.normal(size=len(t)),9)*1.1*(t>=.3)*np.exp(-np.maximum(t-.3,0)*6)))
S.update(err=err,riser=ris,stop=stop,fw=fw)
fxm=np.zeros((N,2),np.float32);vm=np.zeros((N,2),np.float32);mm=np.zeros((N,2),np.float32)
def put(m,x,t,v=1.):
    a=int(t*SR);n=min(len(x),N-a)
    if n>0:m[a:a+n]+=x[:n]*v
for k,(n,t,v) in enumerate(json.load(open('sfx.json'))):
    x=KEYS[k%8] if n=="key" else PAP[k%5] if n=="paper" else S[n];put(fxm,x,t,v)
vo=load("vo"+take);cut=[0]+[c for c,g in GAPS]+[len(vo)/SR];r=np.linspace(0,1,480)[:,None]
for i in range(len(cut)-1):
    x=vo[int(cut[i]*SR):int(cut[i+1]*SR)].copy()
    if i:x[:480]*=r
    x[-480:]*=r[::-1];put(vm,x,LEAD+cut[i]+sum(g for c,g in GAPS[:i]))
M=json.load(open('meta.json'))['marks'];t=np.arange(N)/SR
# เพลงเบาๆ ตลอดคลิป
mu=load("music");L=N-int(0*SR);mu=np.resize(mu,(L,2)).copy();n=np.arange(L);mu*=np.minimum(1,np.minimum(n/(.5*SR),(L-n)/(1.8*SR)))[:,None];put(mm,mu,0,.36)
env=lp(np.abs(vm[:,0]),4800) if False else np.sqrt(np.maximum(0,np.convolve(np.pad(vm[::48,0]**2,(0,0)),np.ones(150)/150,'same')));env=np.repeat(env,48)[:N];duck=.58*(1-.58*np.clip(env/.05,0,1))
mix=vm+(fxm*1.0+mm)*duck[:,None]
print("voice rms",20*np.log10(np.sqrt((vm[int(1*SR):int(16*SR)]**2).mean())),"bed rms",20*np.log10(np.sqrt((((fxm+mm)*duck[:,None])[int(1*SR):int(16*SR)]**2).mean())))
subprocess.run(["ffmpeg","-y","-v","error","-f","f32le","-ar",str(SR),"-ac","2","-i","-","-af","loudnorm=I=-15:TP=-1.5:LRA=11","-ar","48000","-c:a","aac","-b:a","192k","audio.m4a"],input=mix.astype(np.float32).tobytes(),check=True)
