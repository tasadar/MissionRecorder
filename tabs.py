"""Read the Overview title first and use the selected underline as a cross-check."""
from calibrate import *
from collections import Counter

def title(words):
    for w in words:
        if w['text'].casefold() not in ('overview','обзор'):continue
        row=sorted((v for v in words if abs(v['y']-w['y'])<11 and v['x']>=w['x']),key=lambda v:v['x'])
        m=re.search(r'[（(]([^:）)]+):\s*([^）)]+)[）)]',' '.join(v['text'] for v in row))
        if m:return tuple(v.strip() for v in m.groups())
    return None

def resolve(header,line,names):
    if not header:return line,None,'underline' if line else 'unknown'
    group,preset=header
    clean=re.sub(r'\s+-\s+(Not Saved|Не сохранено)$','',preset,flags=re.I)
    known={n.casefold():n for n in names}
    tab=known.get(clean.casefold())
    if not tab and line and line.casefold()==group.casefold():tab=line
    if not tab and group.casefold()==clean.casefold():tab=group
    if not tab:tab=line
    profile=group+': '+preset
    if line and tab and line!=tab:return None,profile,'conflict'
    return tab,profile,'title' if tab else 'unknown'

def underline(im, box, anchors, scale=1):
    left,top,right,bottom=box
    strip=np.array(im.crop((left,top+int(86*scale),right,top+int(102*scale))).convert('L'),dtype='int16')
    score=[]
    for name,x,w in anchors:
        part=strip[:,max(x,0):x+w]
        if part.size:
            score.append((np.percentile(part,20,axis=1).max(),name))
    score.sort(reverse=True)
    if len(score)<2 or score[0][0]<115 or score[0][0]-score[1][0]<40:return None
    return score[0][1]
def main(d):
    layout=read(d/'layout.json')
    cfg=read(d/'panels-index.json')
    anchors=Counter(); boxes={}; headers={}
    for path in sorted((d/cfg['folder']).glob('*_overview.png.*.json')):
        words=read(path)
        hdr=title(words)
        if not hdr:continue
        headers[path.name.split('_')[0]]=hdr
        for w in words:
            if 52<=w['y']<=67 and w.get('w',0)>10 and w['text'] not in ['+','X']:
                name=w['text'].strip()
                anchors[(name,w['x']//8)]+=1
                boxes[name]=(name,w['x'],w['w'])
    chosen=[]
    for (name,_),n in anchors.most_common():
        if n<2 or any(abs(boxes[name][1]-b[1])<20 for b in chosen):continue
        chosen.append(boxes[name])
    if len(chosen)<2:print('Tab anchors not found; visibility unknown')
    data={}; sources=Counter(); last_line=None; last_header=None
    names=[v[0] for v in chosen]
    for f in sorted((d/'frames').glob('*.jpg')):
        with Image.open(f) as im:
            line=underline(im,layout['box'],chosen)
            hdr=headers.get(f.stem)
            if hdr is None and line and line==last_line:hdr=last_header
            tab,profile,source=resolve(hdr,line,names)
            sources[source]+=1
            last_line=line
            last_header=hdr if tab and line else None
            data[f.stem]=(tab,profile,source)
    seq=0;last=None;spans=[]
    for stamp,(tab,profile,source) in data.items():
        if last!=tab or (profile and spans and spans[-1].get("profile") not in (None,profile)) or (spans and int(stamp)-spans[-1]['end']>1300) or not spans:
            seq+=1;spans.append(dict(id=seq,tab=tab,profile=profile,start=int(stamp),end=int(stamp),frames=0))
        if profile:spans[-1]['profile']=profile
        spans[-1].update(end=int(stamp),frames=spans[-1]['frames']+1)
        last=tab
    write(d/'tabs.json',dict(anchors=chosen,spans=spans,sources=dict(sources),headers=headers))
if __name__=='__main__':main(Path(sys.argv[1]))
