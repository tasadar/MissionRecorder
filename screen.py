"""Offline sampling. Source frames and older OCR are never overwritten."""
from calibrate import *
import argparse,hashlib
from warp import log_rows,windows
p=argparse.ArgumentParser()
p.add_argument('folder',type=Path)
p.add_argument('--lang',default='en-US')
p.add_argument('--step',type=float,default=2)
p.add_argument('--limit',type=int)
a=p.parse_args()
d=a.folder
regions=read(d/'regions.json')
regions.setdefault('speed',[.473,.955,.527,.978])
regions.setdefault('standings',[.558,.31,.758,.711])
regions.setdefault('relations',[.275,.335,.455,.69])
regions.setdefault('dialog',[.306,.254,.461,.75])
# Bump cache revision on preprocessing changes.
token=hashlib.sha256(json.dumps([4,regions,a.step,a.lang]).encode()).hexdigest()[:10]
out=d/('ocr-'+token)
out.mkdir(exist_ok=True)
prev={}
last=-1e10
files=sorted((d/'frames').glob('*.jpg'))[:a.limit]
markers=((t,msg) for t,_,msg in log_rows(d/'loglite.txt',read(d/'capture.json')))
early={ms for w in windows(markers,[int(f.stem) for f in files]) for ms in w['frames']}
for f in files:
    t=int(f.stem)/1000
    regular=t-last>=a.step
    landing=int(f.stem) in early
    if not regular and not landing:continue
    if regular:last=t
    with Image.open(f) as im:
        for key,box in regions.items():
            force=landing and key in ('overview','speed')
            if not regular and not force:continue
            dest=out/(f.stem+'_'+key+'.png')
            crop=im.crop(tuple(round(x*y) for x,y in zip(box,im.size*2))).convert('L')
            sig=np.asarray(crop.resize((160,100)),dtype='int16')
            if not force and key in prev and np.mean(abs(sig-prev[key])>20)<(.001 if key in ('overview','goals','speed','standings') else .009):continue
            if regular:prev[key]=sig
            if dest.exists():continue
            if key=='speed':
                crop=crop.resize((crop.width*3,crop.height*3))
                crop=crop.point(lambda v:255 if v>160 else 0)
            elif key=='standings':
                # Preserve red transaction amounts on the dark ledger background.
                rgb=im.crop(tuple(round(x*y) for x,y in zip(box,im.size*2)))
                crop=Image.fromarray(np.max(np.asarray(rgb),axis=2))
                crop=crop.resize((crop.width*2,crop.height*2))
            crop=ImageOps.invert(crop.point(lambda v:max(0,min(255,(v-45)*1.45))))
            crop.save(dest,compress_level=1)
ocr(out,a.lang,True)
write(d/'panels-index.json',dict(folder=out.name,step=a.step,language=a.lang,regions=regions))
