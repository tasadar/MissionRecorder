"""Locate Overview from repeated column labels, then infer edges from screen contrast."""
from pathlib import Path
import numpy as np
import sys,json,subprocess,re,statistics
from PIL import Image,ImageOps
BASE=Path(__file__).parent
def read(p):return json.loads(p.read_text(encoding="utf-8-sig"))
def write(p,obj):p.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding="utf8")
def ocr(folder,lang='en-US',words=False):
    script='words.ps1' if words else 'ocr.ps1'
    subprocess.run(['powershell.exe','-NoProfile','-ExecutionPolicy','RemoteSigned','-File',str(BASE/script),str(folder),lang],check=True)
def labels(words):
    for w in words:
        if not re.search(r'distanc|дистанц|расстоя',w['text'],re.I):continue
        row=[b for b in words if abs(b['y']-w['y'])<13]
        heads={'distance':w['x']}
        for b in row:
            for k,pat in [('name','name|имя|назван'),('type','t[yu][pe]e|тип'),('velocity','vel|скорост'),('angular','ang|углов')]:
                if re.match(pat,b['text'],re.I):heads[k]=b['x']
        # A scanner also has Name and Distance. Prefer a titled Overview,
        # including narrow layouts where only two columns are visible.
        titled=any(re.fullmatch('overview|обзор',b['text'],re.I)
                   and abs(b['x']-w['x'])<160 and 30<w['y']-b['y']<180 for b in words)
        if 'name' in heads and (titled or len(heads)>=3 and heads['name']>heads['distance']):
            return heads,w['y']
def calibrate(d,files,lang):
    out=d/'calibration';out.mkdir(exist_ok=True)
    # Samples from different parts of the flight. Reserve screen space below for undocked windows.
    picks=[files[i] for i in sorted(set(int((len(files)-1)*p) for p in [.22,.36,.48,.58,.68,.78,.85]))]
    for f in picks:
        dest=out/(f.stem+'.png')
        if not dest.exists():
            with Image.open(f) as im:
                im=im.convert('L')
                ImageOps.invert(im.point(lambda v:min(255,v*2))).save(dest,compress_level=1)
    ocr(out,lang,True)
    anchors=[]
    for f in picks:
        words=read(out/(f.stem+'.png.'+lang+'.json'))
        found=labels(words)
        if found:anchors.append((*found,f,words))
    if not anchors:
        raise ValueError('No Overview headers. Set regions.json and icons.json manually or show Distance, Name and Type.')
    heads,y,f,words=max(anchors,key=lambda v:(sum(abs(b[1]-v[1])<10 and abs(b[0]['distance']-v[0]['distance'])<10 for b in anchors),len(v[0])))
    x=heads['distance']
    matches=[v for v in anchors if abs(v[1]-y)<10 and abs(v[0]['distance']-x)<10]
    with Image.open(f) as im:
        W,H=im.size
        a=np.asarray(im.convert('L'),dtype='int16')
    heights=[b['h'] for b in words if abs(b['y']-y)<12 and abs(b['x']-x)<500]
    ys=sorted({b['y'] for b in words if abs(b['x']-heads['name'])<=9 and y+18<b['y']<y+600})
    gaps=[j-i for i,j in zip(ys,ys[1:]) if 22<=j-i<=55]
    spacing=round(statistics.median(gaps)) if gaps else round(statistics.median(heights)*2.5)
    spacing=max(22,min(54,spacing))
    scale=spacing/36
    def edge(vec,start,end,fallback):
        start=max(0,int(start));end=min(len(vec),int(end))
        if end<=start or max(vec[start:end])<4:return int(fallback)
        return start+int(np.argmax(vec[start:end]))+1
    v=np.abs(np.diff(a[max(0,y-65):y+360,:],axis=1)).mean(0)
    left=edge(v,x-102*scale,x-52*scale,x-72*scale)
    right=edge(v,max(heads.values())+50*scale,W,W-1)
    if right-left<350*scale:right=W-1
    h=np.abs(np.diff(a[:,left:right],axis=0)).mean(1)
    bottom=edge(h,y+spacing*6,H-8,H*.85)
    top=max(0,y-round(115*scale))
    box=[left/W,top/H,right/W,bottom/H]
    regions=read(BASE/'default-regions.json')
    regions['overview']=box
    regions['selected']=[left/W,max(0,(top-260*scale)/H),right/W,max(top/H,0.01)]
    origin=round(y+spacing*.75)
    grid=[round(x-38*scale),origin,round(20*scale),spacing,max(1,(bottom-origin)//spacing)]
    cfg=dict(size=[W,H],grid=grid)
    details=dict(frame=f.name,headers=heads,headerY=y,box=[left,top,right,bottom],matched=len(matches),detected=len(anchors),sampled=len(picks),grid=grid)
    write(d/'layout.json',details)
    write(d/'regions.json',regions)
    write(d/'icons.json',cfg)
if __name__=='__main__':
    d=Path(sys.argv[1])
    calibrate(d,sorted((d/'frames').glob('*.jpg')),sys.argv[2] if len(sys.argv)>2 else 'en-US')
