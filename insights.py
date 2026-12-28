"""Offline evidence extraction. Never treat a client range as a spawn coordinate."""
from icon_cache import hostile_rows
from calibrate import BASE,read,write
from datetime import datetime,timezone
import statistics,re,html
from collections import Counter,defaultdict
from pathlib import Path
from PIL import Image
import numpy as np
import warp

def ref(e):return {k:e[k] for k in ('time','frame','crop') if k in e}
def seconds(e):return datetime.fromisoformat(e['time']).timestamp()
def num(s):
    return int(re.sub(r'[^0-9]','',s.translate(str.maketrans('ØøO','000'))) or 0)
def rows(words):
    groups=[]
    for b in sorted(words,key=lambda b:b['y']):
        if not groups or b['y']-groups[-1][0]['y']>12:groups.append([])
        groups[-1].append(b)
    return [sorted(r,key=lambda b:b['x']) for r in groups]
def combat(events):
    result={}
    for dr in ('to','from'):
        actions=[e for e in events if e.get('direction')==dr]
        hits=[num(e['amount']) for e in actions if e['outcome']=='hit']
        intervals=[round(seconds(b)-seconds(a),2) for a,b in zip(actions,actions[1:])]
        result[dr]=dict(damage=sum(hits),hits=len(hits),zeroHits=hits.count(0),misses=len(actions)-len(hits),maxHit=max(hits,default=None),
                        meanHit=round(statistics.mean(hits),2) if hits else None,
                        messageIntervalsSec=intervals,actors=dict(Counter(e['actor'] for e in actions)))
    repairs=[e for e in events if e.get('effect')=='remoteRepair']
    result['repairs']=dict(events=repairs,totals={})
    for e in repairs:
        key=e['repairDirection']+'_'+e['layer']
        totals=result['repairs']['totals']
        totals[key]=totals.get(key,0)+num(e['hp'])
    result['unparsed']=[e for e in events if e['kind']=='combat' and not e.get('direction') and not e.get('effect')]
    return result

def overview(d,events,layout,lang):
    obs=[]; prev={}; seq=0
    left,top,*_=layout['box']
    x,y,width,h,n=layout['grid']
    heads=layout['headers']
    segment=None
    for e in events:
        if e['kind']!='overview':continue
        if not e.get('tab') or not e.get('profile'):
            prev={};segment=None;continue
        current=(e['segment'],e['profile'])
        if current!=segment:prev={}
        segment=current
        blocks=read(d/(e['crop']+'.'+lang+'.json'))
        if not any(re.match('distance|overview|дистанц',w['text'],re.I) for w in blocks):continue
        image=np.array(Image.open(d/e['frame']).crop((x,y,x+width,y+h*n)),dtype='int16')
        red=hostile_rows(image,n)
        heads=dict(layout['headers'])
        for word in blocks:
            if abs(word['y']+top-layout['headerY'])>11:continue
            for key,pat in [('name','name'),('type','t[yu][ep]e'),('size','size'),('velocity','vel'),('angular','ang')]:
                if re.match(pat,word['text'],re.I):heads[key]=word['x']+left
        items=[]
        for row in rows(blocks):
            idx=round((row[0]['y']+top-layout['headerY'])/h)-1
            if idx<0 or idx>=n:continue
            columns=defaultdict(list)
            for w in row:
                xx=w['x']+left
                if xx<heads['distance']-10:continue
                key=max((k for k in heads if heads[k]<=xx+8),key=heads.get,default=None)
                if key:columns[key].append(w['text'])
            text={k:' '.join(v) for k,v in columns.items()}
            dist=re.fullmatch(r'([\d ,.]+)\s*(km|m|км|м)',text.get('distance',''),re.I)
            name=text.get('name') or text.get('type')
            if not name or not dist:continue
            if not re.fullmatch(r'\d+(?:[,.]\d+)?',dist[1].replace(' ','')):continue
            meters=round(float(dist[1].replace(' ','').replace(',','.'))*1000) if 'k' in dist[2].lower() or 'к' in dist[2].lower() else num(dist[1])
            items.append(dict(**ref(e),row=idx,tab=e['tab'],segment=e['segment'],profile=e['profile'],name=name,type=text.get('type'),rangeM=meters,red=bool(red[idx]),velocity=text.get('velocity'),angular=text.get('angular')))
        taken=set()
        for o in items:
            key=o['name'].lower()
            candidates=[v for v in prev.get(key,[]) if v['track'] not in taken and seconds(o)-seconds(v)<=6]
            duplicate=sum(t['name'].lower()==key for t in items)>1 or len(prev.get(key,[]))>1
            v=min(candidates,key=lambda v:abs(v['rangeM']-o['rangeM']),default=None)
            if v and abs(v['rangeM']-o['rangeM'])<=max(3500,4000*(seconds(o)-seconds(v))):
                o['track']=v['track']
                o['deltaRangeM']=o['rangeM']-v['rangeM']
                o['elapsedSec']=round(seconds(o)-seconds(v),3)
            else:
                seq+=1;o['track']=seq
            o['identity']='ambiguous' if duplicate else 'provisional'
            taken.add(o['track']);obs.append(o)
        prev=defaultdict(list)
        for o in items:prev[o['name'].lower()].append(o)
    return obs

def transactions(events):
    dates={datetime.fromisoformat(e['time']).astimezone(timezone.utc).date().isoformat() for e in events}
    histories=[]; snapshots=[];seen=set()
    for e in events:
        s=e['text']
        if e['kind']=='relations' and re.search('Factions|Corporations|Agents',s):
            rows_=re.findall(r'(?:^|\|)\s*([+-]?\d+[.,]\d+)\s+([^|]+)',s)
            snapshots.append(dict(**ref(e),values={k.strip():v for v,k in rows_}))
        if e['kind']!='standings' or not re.search('Reason|Ship Kill|Mission Completed',s):continue
        if not re.match(r'^[^|0-9]+ (?:Level |[+-]?\d+[.,]\d+)',s):continue
        name=re.split(r' Level | [+-]?\d+[.,]\d+| \| ',s)[0].strip()
        for date,value,reason in re.findall(r'(20\d\d[.]\d\d[.]\d\d)\s+([+-]?\d+[.,]\d+)\s+([^|]+)',s):
            if date.replace('.','-') not in dates:continue
            key=(name,date,value,re.sub(r'[^a-zA-Z]','',reason))
            if key not in seen:
                histories.append(dict(**ref(e),entity=name,date=date,change=value,reason=reason.strip()))
                seen.add(key)
    changes=[]
    readings=defaultdict(list)
    for snap in snapshots:
        for key,v in snap['values'].items():
            key=re.sub(r' Level.*','',key)
            readings[key].append((snap,float(v.replace(',','.'))))
    for name,pairs in readings.items():
        first,v=pairs[0];last,end=pairs[-1]
        if seconds(last)-seconds(first)>20:
            changes.append(dict(entity=name,before=v,after=end,displayDelta=round(end-v,4),first=ref(first),last=ref(last)))
    return dict(history=histories,snapshots=snapshots,displayChanges=changes)

def offer_items(d,e,lang,expected):
    # Split the reward columns before combining lines belonging to one label.
    text=e['text']
    path=d/(e.get('crop','')+'.'+lang+'.json')
    if path.exists():
        lines=rows(read(path))
        header=next((r for r in lines if any(w['text']=='Bonus' for w in r) and any(w['text']=='Rewards' for w in r)),None)
        if header:
            split=next(w['x'] for w in header if w['text']=='Bonus')-6
            chunks=[' '.join(w['text'] for w in row) for row in lines if row[0]['y']<=header[0]['y']]
            for right in (False,True):
                last_y=last_x=-100
                for row in lines:
                    if row[0]['y']<=header[0]['y']:continue
                    cells=[w for w in row if (w['x']>=split)==right]
                    if not cells:continue
                    label=' '.join(w['text'] for w in cells)
                    if (chunks and re.match(r'\d+\s*[x×]\s+',chunks[-1]) and 0<cells[0]['y']-last_y<42
                            and abs(cells[0]['x']-last_x)<28 and not re.match(r'\d+\s*[x×]',label)):
                        chunks[-1]+=' '+label
                    else:
                        chunks.append(label)
                    last_y,last_x=cells[0]['y'],cells[0]['x']
            text=' | '.join(chunks)
    items=[]
    for q,name in re.findall(r'([0-9]+)\s*[x×]\s+([^|]+)',text):
        name=re.split(r'\s+[\dØøO][\dØøO ,.]*\s*ISK\b',name)[0].strip()
        if not name or 'ISK' in name:continue
        item=dict(qty=int(q),name=name)
        matches=[n for n in expected if n.startswith(name+' ')]
        if len(matches)==1 and len(name.split())>=2:
            item.update(ocrName=name,name=matches[0],source='catalog-prefix')
        items.append(item)
    return items

def rewards(d,events,lang,m):
    expected=[]
    catalog=BASE/'career-rewards.json'
    if m and catalog.exists():
        names=read(catalog)
        expected=[names[str(t)] for t in m.get('itemReward',{}).get('types',[]) if str(t) in names]
    bounty=[dict(**ref(e),isk=num(e['text'].split('ISK')[0])) for e in events if e['kind']=='bounty' and 'ISK' in e['text']]
    offers=[]
    folder=d/'reward-ocr'
    folder.mkdir(exist_ok=True)
    evidence=[]
    for e in events:
        if e['kind']=='dialog' and 'Granted Items' in e['text'] and 'frame' in e:
            dest=folder/(Path(e['frame']).stem+'.png')
            if not dest.exists():
                from PIL import ImageOps
                with Image.open(d/e['frame']) as im:
                    region=im.crop((int(.35*im.width),int(.62*im.height),int(.71*im.width),int(.91*im.height)))
                    ImageOps.invert(region.convert('L')).save(dest)
            evidence.append((e,dest))
    if any(not Path(str(dest)+'.en-US.json').exists() for _,dest in evidence):
        from calibrate import ocr
        ocr(folder)
    for e,dest in evidence:
        text=' | '.join(w['text'] for w in read(Path(str(dest)+'.en-US.json')))
        events=events+[dict(e,kind='offer',text=text,crop='reward-ocr/'+dest.name)]
    for e in events:
        if e['kind']!='offer' or not re.search(r'Rewards|Granted Items|Bonus Reward',e['text'],re.I):continue
        amount=[num(v) for v in re.findall(r'([\dØøO][\dØøO ,.]*)\s*ISK',e['text'])]
        items=offer_items(d,e,lang,expected)
        offers.append(dict(**ref(e),items=items,iskInReadingOrder=amount,raw=e['text'][-460:]))
    credits=[]
    for e in events:
        if e['kind']!='goals':continue
        m=re.search(r'Credit\s*\+([0-9 ØøO]+) ISK',e['text'])
        if m and (not credits or seconds(e)-seconds(credits[-1])>6 or credits[-1]['isk']!=num(m[1])):
            credits.append(dict(**ref(e),isk=num(m[1])))
    return dict(credits=credits,bounty=bounty,bountyISK=sum(i['isk'] for i in bounty),offerEvidence=offers)
def waves(events):
    out=[];total=0
    for e in events:
        if e['kind']!='objective':continue
        match=re.search(r'(\d+)/(\d+)',e['text'])
        if not match:continue
        remaining,den=map(int,match.groups())
        if den>total and remaining<=den:
            out.append(dict(**ref(e),added=den-total,remaining=remaining,total=den,method='tracker'))
            total=den
    return out

def compare(d,events,observations,waves_,m):
    mission=m['missionId']
    catalog=read(BASE/'career-types.json')
    catalog.update(m.get('typeNames',{}))
    names=sorted({catalog.get(str(t),str(t)) for w in m.get('waves',[]) for g in w['groups'] for t in g['types']})
    counts=[sum(g['count'] for g in w['groups']) for w in m.get('waves',[])]
    observed=[w['added'] for w in waves_]
    actors=set(e['actor'] for e in events if 'actor' in e and e['actor'] in catalog.values())
    passive={catalog.get(str(t)) for w in m.get('waves',[]) for g in w['groups'] if g.get('careerPassive') for t in g['types']}
    passive.discard(None)
    compositions=defaultdict(Counter)
    for o in observations:
        npc=o['type'] if o.get('type') in catalog.values() else o['name']
        if (o['red'] and npc in catalog.values()) or npc in passive:
            compositions[o['frame']][npc]+=1
            actors.add(npc)
    best=Counter(tuple(sorted(c.items())) for c in compositions.values())
    peak=max(best,key=lambda t:(sum(v for k,v in t),best[t]),default=())
    expected=Counter()
    for w in m.get('waves',[]):
        for g in w['groups']:
            if len(g['types'])==1:expected[catalog.get(str(g['types'][0]),str(g['types'][0]))]+=g['count']
    peakEvidence=[f for f,v in compositions.items() if dict(v)==dict(peak)]



    gates=sum('Acceleration Gate activated' in e['text'] for e in events if e['source']=='LogLite')
    def item(expected,actual,complete):
        return dict(eden=expected,observed=actual,status=('match' if actual==expected else 'review') if complete else 'insufficient')
    return dict(peakGroup=item(dict(expected) if len(counts)==1 else None,dict(peak),len(counts)==1 and len(peakEvidence)>=2),
        peakFrames=peakEvidence,missionId=mission,source="Eden regular catalog" if m.get('category')=='regular' else "Eden career catalog",rooms=[r['roomId'] for r in m.get('rooms',[])],
        waves=item(counts,observed,bool(observed)),types=item(names,sorted(actors),bool(actors)),
        gates=item(len(m.get('gates',[])),gates,any(e['source']=='LogLite' for e in events)),
        ranges=[g.get('range') for w in m.get('waves',[]) for g in w['groups']],
        conditions={k:v for k,v in m.items() if k.startswith('career') and k!='career'},
        optional=[i+1 for i,w in enumerate(m.get('waves',[])) if all(g.get('required') is False for g in w['groups'])])
def main(d,identity,reason=None):
    from mission_match import definition, identity as manual_identity
    if isinstance(identity,int):
        identity=manual_identity(identity) if identity else None
    regular=identity and identity.get('category')=='regular'
    if not identity:reason=reason or 'No mission selected.'
    mission=identity["missionId"] if identity else None
    definition_row,status=definition(identity)
    ev=read(d/'events.json')
    layout=read(d/'layout.json')
    lang=read(d/'panels-index.json')['language']
    obs=overview(d,ev,layout,lang)
    speed=[]
    for e in ev:
        if e['kind']=='speed':
            match=re.fullmatch(r'(\d+(?:[.,]\d+)?)\s*(?:m/s|м/с)',e['text'])
            if match:speed.append(dict(**ref(e),mps=float(match[1].replace(',','.'))))
    for o in obs:
        s=min(speed,key=lambda s:abs(seconds(o)-seconds(s)),default=None)
        if s and abs(seconds(o)-seconds(s))<.75:o['pilotMps']=s['mps']
    w=waves(ev)
    c=combat(ev)
    trans=transactions(ev)
    money=rewards(d,ev,read(d/'panels-index.json')['language'],definition_row)
    cmp=compare(d,ev,obs,w,definition_row) if definition_row else {'status':status}
    if regular:
        cmp['candidateIds']=identity['candidateIds']
        resolution=identity.get('resolution',{})
        if resolution.get('signals'):
            cmp['matchingEvidence']=resolution['signals']
        if resolution.get('error'):
            cmp['matchingError']=resolution['error']
        if definition_row and not mission:
            cmp['basis']='Shared definition across compatible variants'
    if mission:cmp['missionId']=mission
    changes=[e for e in ev if e['kind'] in ('icons','baseline')]
    gates=[e for e in ev if e['source']=='LogLite' and 'Gate activated' in e['text']]
    signals=[e for e in ev if e['kind'] in ('bounty','notify') or e in gates]
    hypotheses=[]
    for e in w:
        if e.get('count')==0:continue
        near=[v for v in signals if -3<=seconds(e)-seconds(v)<=10]
        if near:hypotheses.append(dict(**ref(e),nearby=near,interpretation='Temporal proximity only. Verify against a repeat with a different action order.'))
    known=set(read(BASE/'career-types.json').values())
    for hit in ev:
        if hit['kind']=='combat' and hit.get('direction')=='from' and hit.get('actor') not in known and num(hit['amount'])>0:
            approach=[v for v in ev if v['kind']=='goals' and 'Approach' in v['text'] and 0<=seconds(hit)-seconds(v)<=10]
            end=[v for v in ev if v['kind']=='objective' and 'Complete Mission' in v['text'] and 0<=seconds(v)-seconds(hit)<=15]
            if approach and end:hypotheses.append(dict(**ref(hit),nearby=[approach[-1],hit,end[0]],interpretation='Approach, damage, objective change. Trigger distance unknown.'))
    mission_titles=Counter()
    for e in ev:
        if e['kind'] not in ('dialog','goals','offer'):continue
        for s in e['text'].split('|'):
            m=re.search(r"([A-Za-z][A-Za-z '-]{2,45}) ?\((\d+) of (\d+)\)",s)
            if m:mission_titles[m[0]]+=1
    from client_source import source_info,label
    summary=dict(**source_info(d),ocrTitleCandidates=mission_titles.most_common(5),run=d.name,version=3,identity=identity,reviewReason=reason,inputs={f:(d/f).exists() for f in ('capture.json','loglite.txt','gamelog.txt')},
        measured=dict(frames=len(list((d/'frames').glob('*.jpg'))),events=len(ev),gates=gates,objectives=[e for e in ev if e['kind']=='objective'],
          views=[e for e in ev if e['kind'] in ('view','gap')],visibleChanges=changes,standings=trans,rewards=money),
        derived=dict(combat=c,trackerWaves=w,comparison=cmp,tracks=len(set(o['track'] for o in obs)),speedSamples=len(speed)),
        hypotheses=hypotheses)
    loot=[e for e in ev if e['source']=='Loot']
    from loot import by_ship,by_source
    summary['measured']['loot']=loot
    summary['derived']['lootByShip']=by_ship(loot)
    summary['derived']['lootBySource']=by_source(loot)
    arrivals=warp.measurements(ev,obs,speed,sorted(int(f.stem) for f in (d/'frames').glob('*.jpg')),d,layout,lang)
    summary['measured']['warpIns']=arrivals
    write(d/'summary.json',summary)
    write(d/'movement.json',dict(pilot=speed,objects=obs,warpIns=arrivals))
    write(d/'combat.json',[e for e in ev if e['kind']=='combat'])
    def link(e):
        t=e['time'][11:19]
        return f"[{t}](play.html#{Path(e['frame']).stem})" if 'frame' in e else t
    lines=[f'# {d.name} · {label(d)} · Mission Recorder','',
        '[Timeline](report.html) · [Recording](play.html) · [Summary](summary.json) · [Movement](movement.json) · [Combat](combat.json)','',
        '## Regular mission' if regular else '## Career mission','',identity['label'] if identity else 'Review needed. '+reason,'',
        '## Observations','',f"Recorded {summary['measured']['frames']} frames. Overview headers matched in {layout['matched']} of {layout['sampled']} samples. HUD speed readings · {len(speed)}.",
        'Input files · '+', '.join(k for k,v in summary['inputs'].items() if v),
        '','### Objectives and gates','']
    for e in ev:
        if e in gates or e['kind'] in ('objective','view','gap'):lines.append(f"- {link(e)} {e['text']}")
    if arrivals:
        lines+=['','### Warp-in ranges','',*warp.report(arrivals,link)]
    lines+=['','### Standings and rewards','',f"Found {len(money['bounty'])} bounty entries totaling {money['bountyISK']} ISK. Verify payouts separately from the agent offer."]
    if not trans['history']:lines.append('No readable standings entries for the recording date.')
    for e in money['credits']:lines.append(f"- {link(e)} Credit notification · +{e['isk']} ISK. Verify the reason for the credit.")
    for change in trans['displayChanges']:
        lines.append(f"- {change['entity']} {change['before']} → {change['after']} ({link(change['first'])}, {link(change['last'])})")
    lines.append('The history includes earlier transactions on the same UTC date. Each link points to the frame where the history was visible.')
    for e in trans['history']:lines.append(f"- {link(e)} {e['entity']} {e['change']} · {e['reason']}")
    for e in sorted(money['offerEvidence'],key=lambda e:(-len(e['iskInReadingOrder']),-len(e['items'])))[:1]:
        labels=[]
        for item in e['items']:
            hint=f" (catalog match for “{item['ocrName']}”)" if 'ocrName' in item else ''
            labels.append(f"{item['qty']} × {item['name']}{hint}")
        amounts=[f"{isk:,} ISK".replace(',',' ') for isk in e['iskInReadingOrder']]
        lines.append(f"- {link(e)} Agent offer · "+' · '.join(labels+amounts))
    lines+=['','## Combat and tracking','']
    for dr,label in [('to','Damage dealt ·'),('from','Damage received ·')]:
        v=c[dr]
        lines.append(f"- {label} {v['damage']}, {v['hits']} hits ({v['zeroHits']} for zero damage), {v['misses']} misses.")
    for key,hp in c['repairs']['totals'].items():
        kind={'to_armor':'Armor repaired on target','from_armor':'Armor repaired on your ship',
              'to_shield':'Shield restored to target','from_shield':'Shield restored to your ship'}[key]
        lines.append(f"- {kind} · {hp} HP")
    for e in c['repairs']['events']:
        lines.append(f"- {link(e)} {e['text']}")
    lines+=[f"- Unparsed combat entries · {len(c['unparsed'])}.",'Visible icons by tab. NPCs may still be present when the count is zero.', *[f"- {link(e)} {e['text']}" for e in changes],
        f"- Increases in target count · {[i['added'] for i in w]}.",'','## Mission catalog comparison','']
    if regular:
        for candidate in resolution.get('candidates',[]):
            if candidate['id'] not in identity['candidateIds']:continue
            names=sorted(set(candidate['npcMatches']+candidate['factionNPCs']))
            lines.append(f"- ID {candidate['id']} · dungeon {candidate['dungeon']} · {candidate['faction']} · "
                         f"NPC evidence {', '.join(names) or 'unconfirmed'} · "
                         f"objective {'matched' if candidate['objective'] else 'unconfirmed'} · "
                         f"{candidate['briefingPhrases']} matching three-word phrases in briefing")
    for k in ('missionId','candidateIds','matchingEvidence','matchingError','basis','waves','types','peakGroup','gates','optional','conditions'):
        if cmp.get(k) is not None:lines.append(f'- {k} — {cmp[k]}')
    if not definition_row:lines.append(status if identity else 'Select a mission to compare this recording.')
    lines+=['','## Loot by source','',
        'Visible contents per opening. Names can be expanded from the offer or catalog. Reopening a source can repeat items.']
    lines+=[f"- {link(e)} {e['text']}" for e in loot] or ['No recognized loot windows.']
    if summary['derived']['lootBySource']:
        lines+=['','Totals across readable openings, excluding rows marked for review','']
        for ship,group in summary['derived']['lootBySource'].items():
            units=', '.join(f'{name} ×{count}' for name,count in group['units'].items())
            lines.append(f"- {ship} ({group['openings']}): {units or 'empty'}")
    lines+=['','## Limitations and hypotheses','',
        'Standings timestamps show when you viewed the history. Check the original frames for identical entries that may have merged.',
        'Distances are relative to the moving pilot. Spawn coordinates are unknown. Identical NPCs can be hard to track individually. A higher icon count may reflect a change in visibility.',
        f'The summary.json file lists {len(hypotheses)} possible triggers based on timing alone. Verify each one independently.']
    (d/'overview.md').write_text('\n'.join(lines),encoding='utf8')
    page=(d/'report.html').read_text(encoding='utf8')
    import re as regex
    body=regex.sub(r'\[(\d\d:\d\d:\d\d)\]\(play.html#(\d+)\)',r'<a href="play.html#\2">\1</a>',html.escape('\n'.join(lines[4:])))
    panel='<details id="insights" open><summary>Mission summary</summary><pre style="white-space:pre-wrap">'+body+'</pre></details>'
    page=regex.sub('<details id="insights".*?</details>','',page,flags=regex.S)
    (d/'report.html').write_text(page.replace('<header>',panel+'<header>'),encoding='utf8')
