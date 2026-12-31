import subprocess,re,json
P=[1,2,5,7,8,9,10,11,12,13,14];out=[]
for p in P:
    x=subprocess.run(["pdftotext","-bbox","-f",str(p),"-l",str(p),"../c5/rec/out.pdf","-"],capture_output=True,text=True).stdout
    W,H=map(float,re.search(r'page width="([\d.]+)" height="([\d.]+)"',x).groups());a=[]
    for m in re.finditer(r'xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">([^<]*)<',x):
        t=m[5];k='m' if '4,800' in t else 's' if 'ร้านต' in t or 'ตัวอย่างพาณ' in t else None
        if k:
            x0,y0,x1,y1=map(float,m.groups()[:4]);a.append([k,x0/W,y0/H,min((x1-x0)/W,.3),(y1-y0)/H])
    out.append(a)
json.dump(out,open('marks.json','w'));print(sum(k[0]=='s' for a in out for k in a),sum(k[0]=='m' for a in out for k in a))
