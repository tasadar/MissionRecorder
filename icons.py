"""Offline estimate of visible hostile rows for a calibrated Overview layout."""
import json,sys
from pathlib import Path
from PIL import Image
import numpy as np
d=Path(sys.argv[1])
config=d/'icons.json'
if not config.exists():sys.exit(0)
cfg=json.loads(config.read_text())
x,y,width,height,rows=cfg['grid']
from icon_cache import icon_counts, hostile_rows
cache=icon_counts(d)
counts=json.loads(cache.read_text()) if cache.exists() else {}
from loot import Scan
scan=Scan(d,height/36)
for f in sorted((d/'frames').glob('*.jpg')):
    scan.frames.append(f.stem)
    if f.stem in counts and f.stem in scan.seen:continue
    with Image.open(f) as im:
        if list(im.size)!=cfg['size']:continue
        if f.stem not in scan.seen:scan.inspect(im,f.stem)
        if f.stem in counts:continue
        strip=np.asarray(im.crop((x,y,x+width,y+height*rows)),dtype='int16')
        counts[f.stem]=int(hostile_rows(strip,rows).sum())
cache.write_text(json.dumps(counts))
scan.finish()
changes=[]
current=0
data=sorted(counts.items())
for i,(stamp,n) in enumerate(data[:-1]):
    if n!=current and data[i+1][1]==n and int(data[i+1][0])-int(stamp)<1300:
        changes.append(dict(stamp=int(stamp),count=n))
        current=n
(d/'changes.json').write_text(json.dumps(changes))
