"""Local mission observations. Keep OCR, source evidence and inferences separate."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
import re
from mission_match import normalize


def at(e):
    return datetime.fromisoformat(e['time']).timestamp()


def ref(e):
    return {k:e[k] for k in ('time','frame') if e.get(k)}


def nearest(events, t, limit=3):
    event = min(events, key=lambda x: abs(at(x)-t), default=None)
    return event if event and abs(at(event)-t) <= limit else None


# A visible card can have a header but no objective. A missing OCR sample is not a blank card.
ACTIONS = [
    ('complete', r'complete mission|завершить задание|выполнить задание'),
    ('return', r'return to (?:your |the )?agent|вернитесь к агенту'),
    ('destroyAll', r'destroy (?:alt|all) (?:the )?(?:enemies|hostiles)|уничтожьте всех'),
    ('destroy', r'\b(?:destroy|eliminate|kill|уничтожить|уничтожьте)\b'),
    ('warp', r'warp to.{0,12}mission|warp to location|варп.{0,16}задани'),
    ('travel', r'travel to|отправляйтесь|летите в'),
    ('gate', r'(?:activate|use|go to) (?:the )?(?:acceleration )?gate|активируйте врата'),
    ('approach', r'approach|приблизьтесь'),
    ('retrieve', r'acquire|retrieve|заберите|добудьте'),
    ('deliver', r'deliver|доставьте'),
    ('talk', r'talk to (?:the )?agent|поговорите с агентом'),
    ('fit', r'fit to ship|установите на корабль'),
    ('activate', r'activate (?:the )?module|активируйте модуль'),
    ('mine', r'\bmine\b|добыть'),
]
BUTTONS = ('Abort Undock','Undock','Set Destination','Destination Set','Warp to Location',
           'Warping','Dock','Start Conversation','Jump','Approach','Activate Gate',
           'Задать пункт назначения','Начать разговор','Стыковка','Покинуть станцию')
HEADER = r'(?:encounter|courier|distribution|mining|mission|столкновение|задание|бой|перевозка)(?: deadspace)?'


def card(text, title):
    lines = [p.strip() for p in text.split('|') if p.strip()]
    idx = next((i for i,p in enumerate(lines) if normalize(p)==normalize(title)),None)
    if idx is None:
        return 'hidden', '', []
    body = []
    for line in lines[idx+1:]:
        if re.search(r'winter\s*\.?nexus|daily goals|opportunities|^untrack$|^\+ ',line,re.I):
            break
        body.append(line)
    raw = ' | '.join(body)
    clean = normalize(raw)
    buttons = [b for b in BUTTONS if re.search(r'\b'+re.escape(b.casefold())+r'\b',clean)]
    if 'Abort Undock' in buttons and 'Undock' in buttons:
        buttons.remove('Undock')
    if not body:
        return 'collapsed', '', []
    if all(re.fullmatch(HEADER,normalize(p)) for p in body):
        return 'empty',raw,[]
    if 'view details' in clean or 'agent' in clean and 'location' in clean and 'start conversation' in clean:
        return 'obscured','',[]
    return next((key for key,rx in ACTIONS if re.search(rx,clean)), 'unknown'),raw,buttons


def tracking(events, title, signals):
    readings, steps, navigation = [], [], []
    goals = [e for e in events if e['source']=='OCR' and e['kind']=='goals']
    for i,e in enumerate(goals):
        state,text,buttons = card(e['text'],title)
        if state=='hidden' and not readings:
            continue
        r = dict(**ref(e),state=state,text=text,buttons=buttons)
        readings.append(r)
        if not steps or state!=steps[-1]['state'] or at(e)-at(goals[i-1])>7:
            before = ref(goals[i-1]) if i else None
            after = ref(goals[i+1]) if i+1<len(goals) else None
            close = nearest([s for s in signals if s['kind']!='icons'],at(e),5) or nearest(signals,at(e),5)
            steps.append(dict(**r,before=before,after=after,samples=1,
                              nearby=dict(**ref(close),kind=close['kind']) if close else None))
        else:
            steps[-1]['samples']+=1
        steps[-1]['last']=ref(e)
        if not navigation or buttons!=navigation[-1]['buttons']:
            previous=navigation[-1]['buttons'] if navigation else []
            navigation.append(dict(**ref(e),buttons=buttons,appeared=sorted(set(buttons)-set(previous)),
                                   disappeared=sorted(set(previous)-set(buttons))))
    for step in steps:
        step['confidence']='repeated' if step['samples']>=2 else 'single'
        if step['state'] in ('hidden','collapsed'):
            step['confidence']='inferred' if step['samples']>=2 else 'uncertain'
    # Keep every sample for inspection, even when noise breaks a confirmed state into spans.
    return dict(samples=readings,steps=steps,navigation=navigation)


def route(events):
    result=[]
    system=None
    for e in events:
        text=e['text']
        if e['source']=='GameLog':
            undock=re.match(r'Undocking from (.+?) to (.+?) solar system',text,re.I)
            jump=re.match(r'Jumping from (.+?) to (.+?)[.]?$',text,re.I)
            if undock:
                system=undock[2]
                result.append(dict(**ref(e),kind='undock',station=undock[1],system=system))
            elif jump:
                system=jump[2]
                result.append(dict(**ref(e),kind='jump',origin=jump[1],system=system))
        elif e['source']=='LogLite':
            if text.startswith('Docking '):
                dock=re.match(r'Docking (\d+)',text)
                result.append(dict(**ref(e),kind='dock',system=system,stationId=int(dock[1]) if dock else None))
            elif text.startswith('Acceleration Gate activated'):
                result.append(dict(**ref(e),kind='gate',system=system))
            elif text.startswith('StopWarpIndication') and 'Destination:' not in text:
                result.append(dict(**ref(e),kind='siteCandidate',system=system))
            elif text.startswith('GameUI::OnDisconnect'):
                result.append(dict(**ref(e),kind='disconnect'))
                system=None
    return result


def log_blocks(path, cap):
    # Continuations belong only to the preceding structured row, including excluded rows.
    if not path.is_file() or not cap.get('pid'):
        return
    with path.open('rb') as f:
        utf16=f.read(2) in (b'\xff\xfe',b'\xfe\xff')
    block=None
    with path.open(encoding='utf-16' if utf16 else 'utf-8-sig',errors='replace') as stream:
        for line in stream:
            fields=line.split('\t',7)
            if len(fields)==8 and re.match(r'\d{4}-\d\d-\d\dT',fields[1]):
                if block:
                    yield block
                block=None
                if fields[2]!=str(cap['pid']):
                    continue
                tag=re.match(r'EXCEPTION #(\d+)\b',fields[7])
                if not tag:
                    continue
                try:
                    t=datetime.fromisoformat(fields[1]).timestamp()
                except ValueError:
                    continue
                if cap['start']<=t<=cap['end']:
                    block=(int(tag[1]),t,[fields[7]])
            elif block and len(block[2])<1500:
                block[2].append(line[:2048])
    if block:
        yield block


def failures(folder, cap, events, signals):
    groups=defaultdict(list)
    markers=[e for e in events if e['kind']=='exception' and e['source']=='LogLite']
    for number,t,lines in log_blocks(folder/'loglite.txt',cap):
        text=''.join(lines)
        # Allowlist identifiers only. No raw messages, arguments, paths or stack locals.
        exc=re.search(r'Formatted exception info:\s*([\w.]{1,70})\s*:',text)
        if not exc:
            exc=re.search(r'(?m)^\s*([\w.]{1,62}(?:Error|Exception)):',text)
        kind=exc[1].split('.')[-1] if exc else 'UnknownException'
        frames=re.findall(r'([\w.-]{1,90}\.pyj?)\((\d+)\)\s+([\w<>]{1,85})',text)
        file,line,method=frames[-1] if frames else ('','0','')
        missing=re.search(r"has no attribute ['\x22]([A-Za-z_]\w{0,47})['\x22]",text)
        attribute=missing[1] if kind=='AttributeError' and missing else None
        label=('Missing attribute '+attribute if attribute else
               {'KeyError':'Missing key','TypeError':'Invalid argument type','ValueError':'Invalid value',
                'UserError':'Client action rejected','RuntimeError':'Runtime failure'}.get(kind,kind))
        area='mission' if any(re.search('mission|agentjournal|journalentry',f,re.I) for f,_,_ in frames) else 'other'
        marker=nearest(markers,t,.05)
        close=nearest([s for s in signals if s['kind']=='empty'],t,4) or nearest(signals,t,4)
        zone=datetime.fromisoformat(marker['time']).tzinfo if marker else timezone.utc
        hit=dict(number=number,time=datetime.fromtimestamp(t,zone or timezone.utc).isoformat(timespec='milliseconds'),
                 frame=marker.get('frame') if marker else None,nearby=dict(**ref(close),kind=close['kind']) if close else None)
        groups[(kind,file,int(line),method,attribute,label,area)].append(hit)
    return [dict(type=k,file=f,line=l,method=m,attribute=a,description=label,area=area,
                 count=len(hits),events=hits) for (k,f,l,m,a,label,area),hits in groups.items()]


def price(text):
    # Currency OCR uses slashed zeroes. A decimal fraction is not a pair of extra digits.
    matches=re.findall(r'(?<!\w)([\dØøOol][\dØøOol ]*(?:[,.]\d{2}|[,.][ØøO]{2})?)\s*ISK\b',text)
    return [int(re.split('[,.]',v)[0].replace(' ','').translate(str.maketrans('ØøOol','00001')))
            for v in matches if re.search(r'[\dØø]',v)]


def offer_details(events,title,measured):
    quotes=[]
    complete=[]
    objectives=[]
    for e in events:
        if e['kind']!='offer' or e['source']!='OCR':
            continue
        text=e['text']
        if not any(normalize(p).startswith(normalize(title)+' objectives') or
                   normalize(p).startswith(normalize(title)+' цели') for p in text.split('|')):
            continue
        if re.search(r'objectives complete|objective\s*\|?\s*completed|цели выполнены',text,re.I):
            complete.append(ref(e))
        lines=[s.strip() for s in text.split('|')]
        for i,line in enumerate(lines):
            if not re.match(r'^(destroy|kill|eliminate|acquire|deliver|retrieve|mine|approach|уничтож|достав|добуд)',line,re.I):
                continue
            body=[]
            for part in lines[i:i+5]:
                if re.match(r'^(?:l\w{1,3}ation\b|rewards|completed|objective\b|награды|место)',part,re.I):
                    break
                body.append(re.sub(r'\s+Objective$','',part,flags=re.I))
            objectives.append(dict(**ref(e),text=' '.join(body)))
            break
        pieces=re.split(r'bonus rewards|бонусные награды',text,flags=re.I)
        amounts=price(pieces[0])
        bonus=price(pieces[1]) if len(pieces)>1 else []
        lp=re.search(r'([\dØøO][\dØøO ]*)\s*(?:lo[uy]alt[uyg] points|LP)\b',pieces[0],re.I)
        hours=re.search(r'within\s+(\d+) hours?(?: and (\d+) minutes?)?',text,re.I)
        quotes.append(dict(**ref(e),baseISK=amounts[0] if len(amounts)==1 else None,
                            bonusISK=bonus[0] if len(bonus)==1 else None,
                            lp=int(re.sub('[ØøO]','0',lp[1].replace(' ',''))) if lp else None,
                            remainingMin=int(hours[1])*60+int(hours[2] or 0) if hours else None))
    rewards=measured.get('rewards',{})
    def consensus(field):
        values=Counter(q[field] for q in quotes if q[field] is not None)
        return next(iter(values)) if len(values)==1 else None
    return dict(quotes=quotes,objectives=objectives,quoted={k:consensus(k) for k in ('baseISK','bonusISK','lp')},
                objectivesComplete=complete,items=[dict(**ref(o),items=o['items']) for o in rewards.get('offerEvidence',[])
                    if o.get('items') and any(q.get('frame')==o.get('frame') for q in quotes)],
                bounties=rewards.get('bounty',[]),
                standings=[{k:h.get(k) for k in ('entity','change','date','frame')} for h in
                           measured.get('standings',{}).get('history',[]) if normalize(title) in normalize(h.get('reason') or '')])


def observations(folder,cap,events,summary):
    route_events=route(events)
    signals=route_events+[dict(**ref(e),kind=e['kind']) for e in events if e['kind'] in ('bounty','icons','combat')]
    title=summary['identity']['title']
    tracker=tracking(events,title,signals)
    signals.extend(dict(**ref(s),kind=s['state']) for s in tracker['steps'] if s['samples']>=2)
    errors=failures(folder,cap,events,signals)
    combat=[e for e in events if e['source']=='GameLog' and e['kind']=='combat' and e.get('actor')]
    site=next((x for x in reversed(route_events) if x['kind']=='siteCandidate' and
               any(at(e)>=at(x) for e in combat)),None)
    if not site and combat:
        site=next((x for x in reversed(route_events) if x.get('system') and at(x)<=at(combat[0])),None)
    offer=offer_details(events,title,summary.get('measured',{}))
    end=at(combat[-1]) if combat else None
    after=[s for s in tracker['steps'] if end and at(s)>=end-1 and s['samples']>=2]
    transition=next((s for s in after if s['state'] in ('empty','complete','travel','return','retrieve','deliver','gate','talk')),None)
    done=next((x for x in offer['objectivesComplete'] if not end or at(x)>=end),None)
    reply=next((ref(x) for x in events if done and x['kind'] in ('dialog','offer') and
                0<=at(x)-at(done)<=120 and re.search(
                    r'proud of|well done|mission accomplished|request mission|запросить задание|отличная работа',x['text'],re.I)),None)
    submission=dict(status='probable' if reply else 'objectivesOnly' if done else 'unknown',
                    objectives=done,followUp=reply)
    milestones=[]
    for actor in sorted(set(e['actor'] for e in combat)):
        last=next(e for e in reversed(combat) if e['actor']==actor)
        bounty=nearest(offer['bounties'],at(last),3)
        following=next((x for x in tracker['samples'] if at(last)<=at(x)<=at(last)+10 and
                        x['state'] not in ('unknown','obscured','hidden','collapsed')),None)
        milestones.append(dict(actor=actor,**ref(last),bounty=bounty,
            nextPanel=dict(**ref(following),state=following['state']) if following else None))
    return dict(tracker=tracker,route=route_events,combatSystem=site.get('system') if site else None,
                combatMilestones=sorted(milestones,key=at),
                errors=errors,logAvailable=(folder/'loglite.txt').is_file() and bool(cap.get('pid')),
                lastCombat=ref(combat[-1]) if combat else None,afterCombat=transition,
                actors=sorted(set(e['actor'] for e in combat)),offer=offer,submission=submission)
