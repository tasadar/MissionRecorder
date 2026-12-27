from pathlib import Path
from settings import ui
from datetime import datetime,timezone
import sys,re,json,html,bisect
from client_source import label
d=Path(sys.argv[1])
client_label=html.escape(label(d)+' · '+d.name)
frames=sorted(int(f.stem) for f in (d/'frames').glob('*.jpg'))
capture=json.loads((d/'capture.json').read_text()) if (d/'capture.json').exists() else {}
events=[]
def add(t,source,kind,text,**extra):
    if capture and not capture['start']-1<=t<=capture['end']+1:return
    evt=dict(time=datetime.fromtimestamp(t).astimezone().isoformat(timespec='milliseconds'),source=source,kind=kind,text=text,**extra)
    i=bisect.bisect_left(frames,t*1000)
    if frames:
        nearest=min(frames[max(0,i-1):i+1],key=lambda x:abs(x-t*1000))
        if abs(nearest-t*1000)<1100:evt['frame']=f'frames/{nearest}.jpg'
    events.append(evt)
def lines(name):
    if not (d/name).exists():return []
    b=(d/name).read_bytes()
    return b.decode('utf-16' if b.startswith((b'\xff\xfe',b'\xfe\xff')) else 'utf-8-sig','replace').splitlines()
for line in lines('gamelog.txt'):
    match=re.match(r'\[\s*([\d. :]+?)\s*\]\s*\(([^)]*)\)\s*(.*)',line)
    if not match:continue
    stamp,kind,msg=match.groups()
    t=datetime.strptime(stamp,'%Y.%m.%d %H:%M:%S').replace(tzinfo=timezone.utc).timestamp()
    msg=html.unescape(re.sub('<[^>]*>','',msg)).strip()
    fields={}
    if kind=='combat':
        hit=re.match(r'([\d,.]+) (to|from) (.+?) - ',msg)
        miss=re.search(r'(?:belonging to (.+?) misses you|misses (.+?) completely)',msg)
        simple=re.fullmatch(r'(.+?) misses you completely[.]?',msg)
        disruption=re.fullmatch(r'Warp disruption attempt from you to (.+)',msg)
        repair=re.fullmatch(r'([\d,.]+) remote (armor|shield) repaired (to|from) (.+?) - (.+)',msg,re.I)
        if repair:
            fields.update(effect='remoteRepair',layer=repair[2].lower(),repairDirection=repair[3].lower(),
                          hp=repair[1],counterpart=repair[4],module=repair[5])
        elif disruption:fields.update(effect='warpDisruptionAttempt',target=disruption[1])
        elif simple:fields.update(actor=simple[1],direction='from',amount='0',outcome='miss')
        elif hit:fields.update(actor=hit[3],direction=hit[2],amount=hit[1],outcome='hit')
        elif miss:fields.update(actor=miss[1] or miss[2],direction='from' if miss[1] else 'to',amount='0',outcome='miss')
    add(t,'GameLog',kind,msg,**fields)
for line in lines('loglite.txt'):
    x=line.split('\t',7)
    if len(x)<8 or capture and x[2]!=str(capture['pid']):continue
    try:t=datetime.fromisoformat(x[1]).timestamp()
    except ValueError:continue
    msg=x[-1]
    if re.match(r'Acceleration Gate activated|already targeted by|StopWarpIndication|Adding ballpark|Docking |GameUI::OnDisconnect',msg):
        add(t,'LogLite',x[6],msg[:180])
    elif msg.startswith('EXCEPTION #'):add(t,'LogLite','exception',msg.split(' logged')[0][:30])
tabfile=d/'tabs.json'
spans=json.loads(tabfile.read_text(encoding='utf8'))['spans'] if tabfile.exists() else []
def active_tab(stamp):
    return next((v for v in spans if v['start']<=int(stamp)<=v['end'] and v['frames']>=2 and v['tab']),None)
for span in spans:
    if span['tab'] and span['frames']>=2:
        add(span['start']/1000,'Overview','view',ui('Active tab · ', 'Видимая вкладка ')+span['tab'],tab=span['tab'],segment=span['id'])
    else:add(span['start']/1000,'Overview','gap',ui('Overview is hidden or the active tab is changing', 'Панель скрыта или вкладка меняется'))
last_goal=None
index=d/'panels-index.json'
panel_dir=json.loads(index.read_text(encoding='utf8'))['folder'] if index.exists() else 'panels'
for f in sorted((d/panel_dir).glob('*.json')):
    stamp,key=f.name.split('.')[0].split('_',1)
    blocks=json.loads(f.read_text(encoding='utf-8-sig'))
    if key=='overview' or index.exists():
        rows=[]
        for block in sorted(blocks,key=lambda b:b['y']):
            if not rows or block['y']-rows[-1][0]['y']>(22 if key=='standings' else 12):rows.append([])
            rows[-1].append(block)
        content=' | '.join(' '.join(b['text'] for b in sorted(row,key=lambda b:b['x'])) for row in rows)
    else:content=' | '.join(s['text'] for s in blocks)
    if key=='goals':
        goal=re.search(r'Fit to Ship|Travel to Site|Activate Gate|Destroy|Complete Mission|Return to Agent|Approach|Talk to Agent|Acquire|Retrieve|Deliver|Use Gate|Eliminate|Kill|Activate Module',content)
        count=re.search(r'\b(\d+)/(\d+)\b',content)
        if goal:
            label=goal[0]+(' '+count[0] if count and goal[0]=='Destroy' else '')
            if last_goal!=label:
                add(int(stamp)/1000,'Tracker','objective',label)
                last_goal=label
    if content:
        context={}
        if key=='overview':
            span=active_tab(stamp)
            profile=re.search(r'Overview [（(]([^）)]+)[）)]',content)
            context=dict(tab=span['tab'] if span else None,segment=span['id'] if span else None,profile=profile[1] if profile else None)
        add(int(stamp)/1000,'OCR',key,content,crop=panel_dir+'/'+f.name.split('.png')[0]+'.png',**context)
if spans:
    from icon_cache import icon_counts
    counts=json.loads(icon_counts(d).read_text())
    values=sorted((int(k),v) for k,v in counts.items())
    for span in spans:
        if not span['tab'] or span['frames']<2:continue
        interval=[(t,n) for t,n in values if span['start']<=t<=span['end']]
        previous=None
        for (t,n),(t2,n2) in zip(interval,interval[1:]):
            if n!=n2 or t2-t>1300 or n==previous:continue
            add(t/1000,'Overview','baseline' if previous is None else 'icons',
                ui(f"{span['tab']} · visible red icons · {n}", f"{span['tab']} · видно красных значков {n}"),count=n,tab=span['tab'],segment=span['id'])
            previous=n
elif (d/'changes.json').exists():
    for item in json.loads((d/'changes.json').read_text()):
        add(item['stamp']/1000,'Overview','icons',ui('Visible red icons · ', 'Видно красных значков: ')+str(item['count']),count=item['count'])
events.sort(key=lambda e:e['time'])
(d/'events.json').write_text(json.dumps(events,ensure_ascii=False,indent=1),encoding='utf8')
page="""<!doctype html><html lang="en"><meta charset=utf-8><title>Eden • Mission report</title>
<style>body{background:#101820;color:#dee9f4;font:16px/1.5 Segoe UI;margin:3vw}a{color:#7fe0de}td{vertical-align:top;padding:8px;border-top:1px solid #304457}td:first-child{white-space:nowrap}button,input{font:inherit;margin:5px;padding:5px}header{position:sticky;top:0;background:#101820;padding:8px}table{width:100%}summary{cursor:pointer}</style>
<h1>Mission timeline</h1><header><input placeholder="Search events" oninput="filterRows()" id="q">
<label><input type=checkbox checked onchange="filterRows()" id="GameLog">GameLog</label>
<label><input type=checkbox checked onchange="filterRows()" id="LogLite">LogLite</label>
<label><input type=checkbox checked onchange="filterRows()" id="Tracker">Objectives (OCR)</label><label><input type=checkbox checked onchange="filterRows()" id="Overview">Overview</label><label><input type=checkbox onchange="filterRows()" id="OCR">OCR</label>
</header><table>"""
for e in events:
    txt=html.escape(e['text'])
    if len(txt)>170:txt='<details><summary>'+html.escape(e['text'][:120])+'…</summary>'+txt+'</details>'
    tm=e['time'][11:23]
    if 'frame' in e:tm=f'<a target="_blank" href="{e["frame"]}">{tm}</a>'
    page+=f'<tr data-source="{e["source"]}"><td>{tm}</td><td>{e["source"]}</td><td>{html.escape(e["kind"])}</td><td>{txt}</td></tr>'
page+="""</table><script>function filterRows(){for(let r of document.querySelectorAll('tr'))r.hidden=!document.getElementById(r.dataset.source).checked||!r.textContent.toLowerCase().includes(document.getElementById('q').value.toLowerCase())}filterRows()</script>"""
if ui(False,True):
    page=page.replace('lang="en"','lang="ru"').replace('Search events','Поиск по событиям').replace('Objectives (OCR)','Цели (OCR)')
page=page.replace('Eden • Mission report',client_label+ui(' • Mission report', ' • Разбор миссии')).replace('<h1>', '<div>'+client_label+'</div><h1>')
if frames:
    player="""<!doctype html><html lang="en"><meta charset=utf-8><title>Mission Recorder • Playback</title>
<style>body{background:#0d141e;color:#eef;font:16px Segoe UI;margin:0}img{width:100%;height:calc(100vh - 106px);object-fit:contain;display:block}input{width:96%;margin:12px 2%}button,select{background:#21435a;color:white;border:0;padding:8px 18px;font:inherit;margin:0 6px}#time{margin-left:2vw}a{color:#86e2dd}</style><img id="shot" alt="Frame"><input type=range id="seek" min="0" value="0">
<div><span id="time"></span> <button id="prev">−1</button><button id="play">Play</button><button id="next">+1</button><select id="speed"><option>1</option><option>2</option><option>4</option><option>8</option></select> ×　<a href="report.html">Timeline</a></div>
<script>const frames=FRAMES;const by=id=>document.getElementById(id),bar=by('seek');bar.max=frames.length-1;
let timer=null,running=false;
function show(i){clearTimeout(timer);i=Math.max(0,Math.min(frames.length-1,i));bar.value=i;by('shot').src='frames/'+frames[i]+'.jpg';by('time').textContent=new Date(frames[i]).toLocaleTimeString('en-GB')+'　'+(i+1)+' / '+frames.length;
if(i===frames.length-1)running=false;by('play').textContent=running?'Pause':'Play';if(running)timer=setTimeout(()=>show(i+1),Math.min(1500,frames[i+1]-frames[i])/Number(by('speed').value))}
bar.oninput=()=>show(+bar.value);by('prev').onclick=()=>show(+bar.value-1);by('next').onclick=()=>show(+bar.value+1);
by('play').onclick=()=>{running=!running;show(+bar.value===frames.length-1?0:+bar.value)};show(Math.max(0,frames.indexOf(Number(location.hash.slice(1)))))</script>"""
    if ui(False,True):
        player=(player.replace('lang="en"', 'lang="ru"').replace('alt="Frame"', 'alt="Кадр"')
                .replace('>Play<','>Пуск<').replace("'Pause':'Play'", "'Пауза':'Пуск'")
                .replace('>Timeline<','>Хронология<').replace("'en-GB'", "'ru'"))
    player=player.replace('Mission Recorder • Playback',client_label+ui(' • Playback', ' • Просмотр')).replace('<span id="time">','<strong>'+client_label+'</strong> <span id="time">')
    (d/'play.html').write_text(player.replace('FRAMES',json.dumps(frames)),encoding='utf8')
    page=page.replace('<h1>Mission timeline</h1>',ui('<h1>Mission timeline</h1><a href="play.html">Watch recording</a>', '<h1>Хронология миссии</h1><a href="play.html">Просмотреть запись</a>'))
    page=re.sub(r'href="frames/(\d+).jpg"',r'href="play.html#\1"',page)
page=page.replace('<h1>Mission timeline</h1>',ui('<h1>Mission timeline</h1>','<h1>Хронология миссии</h1>'))
(d/'report.html').write_text(page,encoding='utf8')
