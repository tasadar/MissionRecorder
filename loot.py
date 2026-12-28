"""Visible loot in EVE's English inventory icon view."""
from collections import Counter
from contextlib import closing
from difflib import SequenceMatcher
from hashlib import sha256
from pathlib import Path
import re
import sqlite3
import warnings

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps
from calibrate import read, write, ocr
from settings import LOCAL, option


def inventory(im, scale):
    """Find the four squares between the inventory view buttons, independent of window position."""
    step = max(1, round(4 * scale))
    # Sample only one channel. Refine the position against the full resolution crop.
    a = np.asarray(im.getchannel('G'))[::step, ::step] > 137
    gap = round(12 * scale / step)
    if min(a.shape) <= gap:
        return
    corners = a[:-gap, :-gap] & a[gap:, :-gap] & a[:-gap, gap:] & a[gap:, gap:]
    corners &= ~a[gap//2:gap//2+corners.shape[0], gap//2:gap//2+corners.shape[1]]
    for j, i in zip(*np.where(corners)):
        x, y = int(i)*step, int(j)*step
        r = round(6*scale)
        patch = np.asarray(im.crop((x-r, y-r, x+r, y+r)).convert('L'))
        yy, xx = np.where(patch > 137)
        if not .16 < len(xx)/patch.size < .36:
            continue
        x += round(xx.mean()+.5)
        y += round(yy.mean()+.5)
        def bright(dx, dy):
            u, v = x+round(dx*scale), y+round(dy*scale)
            return 0 <= u < im.width and 0 <= v < im.height and im.getpixel((u,v))[1] > 126
        if (all(bright(dx,dy) for dx in (-6,6) for dy in (-6,6))
                and bright(34,0) and bright(-36,-6)
                and not any(bright(dx,dy) for dx,dy in [(0,0),(0,6),(6,0),(12,6)])):
            return x, y


def window(im, anchor, scale):
    """Locate the blue Loot All outline and highlighted inventory tree row."""
    x,y = anchor
    def region(left,top,right,bottom):
        box = (x+round(left*scale),y+round(top*scale),x+round(right*scale),y+round(bottom*scale))
        return im.crop(box).resize((right-left,bottom-top))
    body = region(0,0,min(1300,int((im.width-x)/scale)),min(1200,int((im.height-y)/scale)))
    if body.width < 220 or body.height < 210:
        return
    a = np.asarray(body)
    # A thin horizontal edge above the button, two vertical sides 89 px apart.
    blue = (a[:,:,2] > 70) & (a[:,:,2] > a[:,:,0].astype('int16')+24)
    edge = blue[190:-36,:-89] & blue[190:-36,89:] & blue[190:-36,45:-44]
    edge &= ~blue[193:-33,4:-85]
    for j,i in zip(*np.where(edge)):
        i,j = int(i), int(j)+190
        if (blue[j,i:i+90].sum() < 77 or blue[j:j+28,i].sum() < 20
                or blue[j:j+28,i+89].sum() < 20 or blue[j+3,i+4:i+85].sum() > 68):
            continue
        tree = region(-620,0,-80,j)
        rgb = np.asarray(tree)
        active = (rgb[:,:,1] > 145) & (rgb[:,:,2] > rgb[:,:,0].astype('int16')+52)
        for u in np.where(active.sum(axis=0)>=19)[0]:
            rows = np.where(active[:,u])[0]
            runs = np.split(rows,np.where(np.diff(rows)>1)[0]+1)
            for run in runs:
                if 19 <= len(run) <= 29:
                    mid = int(run.mean())
                    return region(int(u)-524,mid-15,-74,mid+16), region(-60,0,i+100,j+38)


def badge(tile):
    # Quantity is right aligned on a black rectangle. Retain the whole number.
    a = np.asarray(tile.crop((12,69,105,94)))
    for x in range(a.shape[1]-16,0,-1):
        if a[:,x:x+5].max()<130:
            return Image.fromarray(a[:,x+5:])


def grid_rows(body,cols):
    """Find subsequent rows by the rightmost white digit on a black stack badge."""
    top = 42
    while top+150 <= body.height-42:
        yield top
        candidates = []
        for i in range(cols):
            x = i*120+87
            start = top+150+75
            end = min(top+228+88,body.height-42)
            if start>=end:
                break
            ink = np.asarray(body.crop((x,start,x+10,end))).max(axis=1)>145
            pixels = np.flatnonzero(ink)
            for run in np.split(pixels,np.where(np.diff(pixels)>1)[0]+1):
                if 11 <= len(run) <= 15:
                    bottom = start+int(run[-1])+1
                    dark = body.crop((x-3,bottom+1,x+15,bottom+4))
                    if dark.getextrema()[1]<55:
                        candidates.append(bottom-88)
        if not candidates:
            break
        top = min(candidates)


def sheet(im, anchor, scale, selected):
    found = window(im,anchor,scale)
    if not found:
        return
    tree, body = found
    body = body.convert('L')
    cols = min(10, (body.width-12)//120)
    rows = list(grid_rows(body,cols))
    out = Image.new('L',(max(720,body.width+30),210+cols*len(rows)*72))
    out.paste(tree.convert('L'),(15,10))
    out.paste(body.crop((0,body.height-42,body.width,body.height)),(15,65))
    if selected:
        left,top = (round(k*v) for k,v in zip(selected,im.size))
        box = (left+round(127*scale),top+round(52*scale),left+round(680*scale),top+round(87*scale))
        out.paste(im.crop(box).convert('L').resize((553,35)),(15,127))
    font = ImageFont.truetype('consola.ttf',20)
    draw = ImageDraw.Draw(out)
    for i in range(cols*len(rows)):
        top = rows[i//cols]
        left = (i%cols)*120
        tile = body.crop((left,top,left+120,top+160))
        y = 195+i*72
        out.paste(tile.crop((1,97,119,159)),(15,y))
        count = badge(tile)
        if count and count.width >= 12:
            # Windows OCR drops isolated digits. Surround them with numeric context.
            draw.text((172,y+16),'12345',fill=255,font=font)
            out.paste(count.point(lambda v:255 if v>100 else 0),(225,y+14))
            draw.text((224+count.width,y+16),'6789',fill=255,font=font)
    return ImageOps.invert(out.point(lambda v:max(0,min(255,(v-45)*1.6)))).resize((out.width*2,out.height*2))


def source_name(text):
    return re.sub(r'\s+\d[\d ,.]*\s*(?:km|m|au)\s*$', '', text.strip(), flags=re.I)


def container(tree, selected):
    name = source_name(tree)
    target = source_name(selected)
    prefix = name.rstrip('.…').casefold()
    if len(prefix)>=8 and target.casefold().startswith(prefix):
        if re.search(r'\b(?:warehouse|container|cache|depot|cargo hold)\b',target,re.I):
            name = target
    if re.search(r'\bwreck\b',name,re.I):
        return None, None
    if re.search(r'\bwarehouse\b',name,re.I):
        return 'warehouse', name
    if re.search(r'\b(?:container|cache|depot|cargo hold)\b',name,re.I):
        return 'container', name
    return None, None


def parse(words, actors):
    def line(top,bottom,left=0,right=2000):
        hits = sorted((w['y']//2,w['x']//2,w['text']) for w in words
                      if top <= w['y']/2 < bottom and left <= w['x']/2 < right)
        rows = []
        for hit in hits:
            if not rows or hit[0]-rows[-1][0][0]>12:
                rows.append([])
            rows[-1].append(hit)
        return ' '.join(w[2] for row in rows for w in sorted(row,key=lambda w:w[1]))
    footer = line(55,115)
    if not re.search(r'\bLoot\s*All\b',footer,re.I):
        return
    tree = line(0,55)
    selected = source_name(line(115,185))
    tree_name = source_name(tree)
    ship = None
    # A selected target alone is not evidence that the container belongs to it.
    wreck = re.fullmatch(r'(.+?)\s+Wreck',selected,re.I)
    if re.fullmatch(r'.+ Wreck',tree_name,re.I):
        ship = tree_name[:-6]
    elif wreck and len(tree)>=5 and tree.casefold().startswith(wreck[1][:5].casefold()):
        raw = wreck[1]
        common = min(len(tree),len(raw))
        if (common >= min(10,len(raw)) and
                SequenceMatcher(None,tree[:common].lower(),raw[:common].lower()).ratio() >= .87):
            matches = [s for s in actors if len(s)==len(raw) and SequenceMatcher(None,s.lower(),raw.lower()).ratio() >= .9]
            ship = matches[0] if len(matches)==1 else raw
    kind, source_label = ('wreck',ship) if ship else container(tree,selected)
    count = re.search(r'\b(\d+)\s*Items?\b',footer,re.I)
    total = int(count[1]) if count else None
    items = []
    limit = max((w['y']//2 for w in words),default=0)//72
    for i in range(min(limit,total if total is not None else limit)):
        y = 195+i*72
        name = line(y-5,y+65,0,155)
        digits = line(y-5,y+65,155).replace(' ','')
        number = re.fullmatch(r'12345([1-9]\d*)6789',digits)
        if not name and not number:
            continue
        items.append(dict(label=name or None,quantity=int(number[1]) if number else None))
    review = not kind or total != len(items) or any(not p['label'] or not p['quantity'] for p in items)
    return dict(ship=ship,sourceType=kind,sourceName=source_label,tree=tree,
                selected=selected,stacks=total,items=items,review=review)


def openings(samples):
    """Keep the first readable snapshot of each continuous opening, never sum frames."""
    result = []
    current = None
    for stamp, row in samples:
        if not row:
            current = None
            continue
        if (current is None or stamp-current['last']>1500 or
                (row['sourceName'] and current['sourceName'] and
                 (row['sourceType'],row['sourceName'])!=(current['sourceType'],current['sourceName']))):
            current = dict(row,stamp=stamp,last=stamp)
            result.append(current)
        else:
            current['last'] = stamp
            if current['review'] and not row['review'] and current['stacks'] in (None,row['stacks']):
                current.update(row,stamp=stamp)
    return result


def describe(row):
    items = ', '.join(f"{p['label'] or '?'} ×{p['quantity'] or '?'}" for p in row['items'])
    return (row['sourceName'] or 'Unknown source')+' · '+(items or ('empty' if row['stacks']==0 else '?'))+(' [review]' if row['review'] else '')


def by_source(rows):
    """Observed units per readable opening, with no inference about unique wreck IDs."""
    groups = {}
    for row in rows:
        if row['review']:
            continue
        group = groups.setdefault(row['sourceName'],dict(openings=0,units=Counter()))
        group['openings'] += 1
        for item in row['items']:
            group['units'][item['label']] += item['quantity']
    return groups


def by_ship(rows):
    return by_source(row for row in rows if row['ship'])


def catalog_names():
    path = option('RECORDER_CATALOG')
    if not path and LOCAL.get('localReports'):
        path = Path(__file__).resolve().parents[1]/'Data'/'catalog.sqlite'
    if not path or not Path(path).is_file():
        return []
    try:
        uri = Path(path).resolve().as_uri()+'?mode=ro&immutable=1'
        with closing(sqlite3.connect(uri,uri=True)) as db:
            return [name for name, in db.execute('SELECT DISTINCT Name FROM ItemType WHERE Name IS NOT NULL')]
    except sqlite3.Error as exc:
        warnings.warn(f'Loot catalog unavailable ({exc}). Using recording evidence only.')
        return []


def restore_names(rows,events,catalog):
    offers = {}
    for event in events:
        if event['kind']!='offer':
            continue
        for value in re.findall(r'\b\d+\s*[x×]\s+([^|]+)',event['text'],re.I):
            name = re.split(r'\s+\([\d.,Øø ]+\s*m[³3]\)',value)[0].strip()
            if name and 'ISK' not in name:
                offers.setdefault(name.casefold(),name)
    names = {name.casefold():name for name in catalog}
    for row in rows:
        for item in row['items']:
            label = item['label']
            if not label:
                continue
            prefix = label.rstrip('.… ').casefold()
            if len(prefix)<4 or prefix in names or prefix in offers:
                continue
            # A clipped word can end inside a token only with visible ellipsis.
            key = prefix if label.endswith(('…','...')) else prefix+' '
            for source,lookup in [('offer',offers),('catalog',names)]:
                matches = [v for k,v in lookup.items() if k.startswith(key)]
                if not matches:
                    continue
                if len(matches)==1:
                    item.update(ocrLabel=label,label=matches[0],nameSource=source)
                else:
                    row['review'] = True
                    item['nameSource'] = 'ambiguous'
                break


class Scan:
    """Piggyback on icon counting so even short openings between OCR samples are visible."""
    def __init__(self, directory, scale):
        self.directory = directory
        self.scale = scale
        regions = directory/'regions.json'
        self.selected = read(regions).get('selected') if regions.exists() else None
        key = sha256(str((scale,self.selected)).encode()).hexdigest()[:10]
        self.cache = directory/('loot-ocr-v2-'+key)
        self.cache.mkdir(exist_ok=True)
        self.index = self.cache/'index.json'
        self.seen = read(self.index) if self.index.exists() else {}
        self.frames = []

    def inspect(self, im, stamp):
        anchor = inventory(im,self.scale)
        crop = sheet(im,anchor,self.scale,self.selected) if anchor else None
        if crop:
            crop.save(self.cache/(stamp+'.png'))
        self.seen[stamp] = bool(crop)

    def finish(self):
        if any(self.seen.get(t) for t in self.frames):
            ocr(self.cache.resolve(),'en-US',True)
        write(self.index,self.seen)
        write(self.directory/'loot-samples.json',[
            [int(t),read(self.cache/(t+'.png.en-US.json')) if self.seen.get(t) else None]
            for t in self.frames])


def extract(directory,events):
    actors = {e['actor'] for e in events if e['kind']=='combat' and e.get('actor')}
    path = directory/'loot-samples.json'
    samples = read(path) if path.exists() else []
    rows = openings((stamp,parse(words,actors) if words else None) for stamp,words in samples)
    if rows:
        restore_names(rows,events,catalog_names())
    write(directory/'loot.json',rows)
    return rows
