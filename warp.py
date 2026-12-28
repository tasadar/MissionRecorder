"""Early Overview readings tied to client warp stops, in capture milliseconds."""
from bisect import bisect_left
from collections import defaultdict
from datetime import datetime
import re

def log_rows(path, capture):
    if not path.exists():
        return
    data = path.read_bytes()
    encoding = 'utf-16' if data.startswith((b'\xff\xfe', b'\xfe\xff')) else 'utf-8-sig'
    for line in data.decode(encoding, 'replace').splitlines():
        fields = line.split('\t', 7)
        if len(fields) != 8 or capture and fields[2] != str(capture.get('pid')):
            continue
        try:
            t = datetime.fromisoformat(fields[1]).timestamp()
        except ValueError:
            continue
        if not capture or capture['start']-1 <= t <= capture['end']+1:
            yield t, fields[6], fields[7]

def windows(markers, frames):
    """Use the first three actual frames. Never substitute a later OCR reading."""
    gate = None
    stops = []
    prefixes = ('Acceleration Gate activated', 'StopWarpIndication',
                'Adding ballpark', 'Docking ', 'GameUI::OnDisconnect')
    relevant = ((t,msg) for t,msg in markers if msg.startswith(prefixes))
    for t, msg in sorted(relevant, key=lambda pair: pair[0]):
        ms = round(t * 1000)
        if stops:
            stops[-1]['frames'] = [f for f in stops[-1]['frames'] if f < ms]
        if msg.startswith('Acceleration Gate activated'):
            gate = ms
            continue
        if msg.startswith('StopWarpIndication'):
            via_gate = gate is not None and 0 < ms - gate <= 60000
            # Ordinary named destinations include stations and system gates.
            if via_gate or 'Destination:' not in msg:
                i = bisect_left(frames, ms)
                selected = [f for f in frames[i:i+3] if f-ms <= 2000]
                stops.append(dict(stop=ms, kind='gate' if via_gate else 'siteCandidate',
                                  gate=gate if via_gate else None, frames=selected))
        gate = None
    return stops

def zero_gate(folder, layout, panel, lang):
    """Windows OCR often drops the slashed zero. Require both glyphs and the gate label."""
    from calibrate import read, Image, np
    left, top = layout['box'][:2]
    x, y = layout['headers']['distance'], layout['headerY']
    h = layout['grid'][3]
    if not 34 <= h <= 38 or layout['headers'].get('name',0)-x != 120:
        return False
    words = read(folder/(panel['crop']+'.'+lang+'.json'))
    name = ' '.join(w['text'] for w in sorted(words,key=lambda w:w['x'])
                    if x+112 <= left+w['x'] < x+275 and abs(top+w['y']-y-h)<9)
    if not re.match(r'Acceleration Gat[e]?\b', name, re.I):
        return False
    with Image.open(folder/panel['frame']) as image:
        ink = np.asarray(image.crop((x-8,y+18,x+111,y+54)).convert('L')) > 140
    rows, cols = np.where(ink)
    if not len(rows) or cols.min()!=68 or cols.max()!=101 or rows.max()-rows.min()!=14:
        return False
    glyph = ink[rows.min():rows.max()+1,68:]
    zero = ['01111110','11111111','11000011','11000111','11000111',
            '11001111','11001111','11011011','11110011','11110011',
            '11100011','11100011','11000011','11111111','01111110']
    template = np.array([list(row) for row in zero])=='1'
    return (np.count_nonzero(glyph[:,:8]!=template)<=8 and not glyph[:,8:20].any()
            and glyph[5:, [20,26,33]].all() and not glyph[6:, [23,30]].any())

def measurements(events, objects, speeds, frames, folder=None, layout=None, lang=None):
    markers = ((datetime.fromisoformat(e['time']).timestamp(), e['text'])
               for e in events if e['source'] == 'LogLite')
    by_frame = defaultdict(list)
    for o in objects:
        by_frame[o['frame']].append({k:o[k] for k in ('row','name','type','rangeM','red','identity')})
    velocity = {e['frame']:e['mps'] for e in speeds if 'frame' in e}
    panels = {e['frame']:e for e in events if e['kind']=='overview' and 'frame' in e}
    result = []
    for w in windows(markers, frames):
        samples = []
        for f in w['frames']:
            path = f'frames/{f}.jpg'
            panel = panels.get(path, {})
            if (folder and panel.get('crop') and not any(o['row']==0 for o in by_frame[path])
                    and zero_gate(folder, layout, panel, lang)):
                by_frame[path].insert(0,dict(row=0,name='Acceleration Gate',type=None,
                                             rangeM=0,red=False,identity='provisional',method='glyph'))
            samples.append(dict(frame=path, time=stamp(f), delayMs=f-w['stop'], pilotMps=velocity.get(path),
                                tab=panel.get('tab'), profile=panel.get('profile'),
                                segment=panel.get('segment'), objects=by_frame[path]))
        result.append(dict(time=stamp(w['stop']), kind=w['kind'],
                           gateTime=stamp(w['gate']) if w['gate'] is not None else None,
                           samples=samples))
    return result

def stamp(ms):
    return datetime.fromtimestamp(ms/1000).astimezone().isoformat(timespec='milliseconds')

def first_reading(arrival):
    return next((s for s in arrival['samples'] if s['objects']), None)


def report(arrivals, link):
    yield 'Each frame shows distances from the pilot. Unnamed warps need mission confirmation.'
    for i, a in enumerate(arrivals, 1):
        title = 'Acceleration gate' if a['kind']=='gate' else 'Possible mission warp'
        yield f"- {i}. {link(a)} {title}"
        if not a['samples']:
            yield '  - No frame in the arrival window'
        for s in a['samples']:
            speed = '' if s['pilotMps'] is None else f" · {s['pilotMps']} m/s"
            frame = link(s)
            yield f"  - {frame} · +{s['delayMs']} ms · {s['tab'] or 'unknown tab'}{speed}"
            groups = defaultdict(list)
            for obj in s['objects']:
                groups[obj['name']].append(obj['rangeM'])
            if not groups:
                yield '    - No readable ranges'
            for name, distances in groups.items():
                yield f"    - {name} · " + ', '.join(map(str, sorted(distances))) + ' m'
