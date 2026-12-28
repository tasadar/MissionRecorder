"""Read-only dungeon references and simultaneous overview observations."""
from collections import Counter, defaultdict
from contextlib import closing
from itertools import combinations
import json
import sqlite3

from mission_evidence import at, ref, nearest
from mission_match import normalize
from regular import database


def catalog(identity, actors):
    try:
        db=database()
        if db is not None:
            with closing(db):
                return lookup(db,identity,actors)
    except (OSError,sqlite3.Error,ValueError,KeyError):
        pass
    return dict(status='unavailable',rooms=[],types={})


def lookup(db,identity,actors):
    def record(ds,key):
        row=db.execute('SELECT Data FROM SourceRecord WHERE Dataset=? AND Key=?',(ds,str(key))).fetchone()
        return json.loads(row[0]) if row else {}
    def label(ds,key):
        return record('sde/'+ds,key).get('name',{}).get('en')
    def item(column,value):
        rows=db.execute('SELECT Id,Name,GroupId,Radius FROM ItemType WHERE '+column+'=? LIMIT 2',(value,)).fetchall()
        return dict(zip(('typeId','name','groupId','radiusM'),rows[0])) if len(rows)==1 else {}
    npc=record('client/npccharacters',identity.get('agentId'))
    corp=npc.get('corporationID')
    faction=record('client/npccorporations',corp).get('factionID')
    station=npc.get('stationID')
    system=db.execute('SELECT s.SolarSystemId,ss.Name FROM Station s JOIN SolarSystem ss ON ss.Id=s.SolarSystemId WHERE s.Id=?',(station,)).fetchone()
    types={a:item('Name',a) for a in actors}
    data=dict(status='available',corporationId=corp,corporation=label('npcCorporations',corp),
              factionId=faction,faction=label('factions',faction),stationId=station,
              systemId=system[0] if system else None,system=system[1] if system else None,
              level=npc.get('agent',{}).get('agentLevel'),types=types,variants=[],rooms=[])
    for mid in identity.get('candidateIds') or [identity.get('missionId')]:
        if not mid:
            continue
        mission=record('client/missions',mid)
        issuer=mission.get('factionID')
        compatible=bool(mission) and (not issuer or not faction or issuer==faction)
        data['variants'].append(dict(id=mid,issuer=issuer,compatible=compatible,
            dungeon=mission.get('killMission',{}).get('dungeonID'),
            standings=mission.get('hasStandingRewards')))
    ids={v['dungeon'] for v in data['variants'] if v['compatible']}
    if len(ids)!=1 or None in ids:
        return data
    data['dungeon']=ids.pop()
    d=record('client/dungeons',data['dungeon'])
    data.update(entry=d.get('entryObjectID'),enemyFaction=label('factions',d.get('factionID')))
    for rid,room in d.get('rooms',{}).items():
        objects=[]
        for key,o in room.get('objects',{}).items():
            typ=item('Id',o.get('typeID'))
            name=record('client/localization_fsd_en-us',o['objectNameID']).get('text') if o.get('objectNameID') else None
            guards=[{k:g.get(k) for k in ('entityID','npcGroupingID','triggerSpawn','delaySpawn')}
                    for g in o.get('entities',{}).values()]
            pos=o.get('position',{})
            objects.append(dict(id=int(key),typeId=o.get('typeID'),name=name or typ.get('name'),
                entry=int(key)==data['entry'],gate=typ.get('groupId')==366 or 'acceleration gate' in (typ.get('name') or '').lower(),
                positionM={k:pos[k] for k in 'xyz' if k in pos},guard=o.get('guardCommand'),entities=guards))
        data['rooms'].append(dict(id=int(rid),name=room.get('roomName'),objects=objects))
    return data


def identify(name,names):
    n=normalize(name)
    if not n or 'wreck' in n or 'обломки' in n:
        return None
    matches=[a for a in names if normalize(a)==n or (len(n)>=7 and normalize(a).startswith(n))]
    return matches[0] if len(matches)==1 else None


def groups(rows):
    # A rise in visible counts can be a new wave or a change in visibility.
    persistent=[]
    for a,b in zip(rows,rows[1:]):
        if a['span']!=b['span']:
            continue
        counts=Counter(a['counts']) & Counter(b['counts'])
        if counts:
            persistent.append((a,counts))
    peak=max(persistent,key=lambda x:sum(x[1].values()),default=(None,{}))
    waves=[]
    for i in range(2,len(rows)-1):
        a,prev,now,b=rows[i-2:i+2]
        if a['span']!=b['span']:
            continue
        # Two readings on each side. Do not count a briefly occluded row twice.
        old=Counter(a['counts']) | Counter(prev['counts'])
        new=Counter(now['counts']) & Counter(b['counts'])
        for r in reversed(rows[:i-2]):
            if r['span']!=now['span'] or at(now)-at(r)>12:
                break
            old |= Counter(r['counts'])
        if new-old:
            waves.append(dict(**ref(now),added=dict(new-old),before=ref(prev),confidence='possible'))
    return dict(peak=dict(counts=dict(peak[1]),sample=ref(peak[0]) if peak[0] else None),possibleWaves=waves)


def measure(pair,series,types):
    # Conservative engineering margin for UI rounding and hull/surface offsets.
    # This is an estimate at observation time. There is no bearing or spawn position.
    pad=round(2000+sum(types.get(a,{}).get('radiusM') or 0 for a in pair))
    samples=[]
    trends=Counter()
    for r in series:
        a,b=[r['rangesM'][k] for k in pair]
        p=dict(**ref(r),span=r['span'],rangesM=[a,b],lowerM=max(0,abs(a-b)-pad),upperM=a+b+pad)
        if samples and samples[-1]['span']==p['span'] and at(p)-at(samples[-1])<=6:
            da,db=[v-u for u,v in zip(samples[-1]['rangesM'],p['rangesM'])]
            if min(abs(da),abs(db))>=1000:
                trends['opposed' if da*db<0 else 'together']+=1
        samples.append(p)
    # Require two adjacent independent readings during the same close pass.
    passes=[]
    for a,b in zip(samples,samples[1:]):
        if a['span']==b['span'] and 0<at(b)-at(a)<=6 and max(min(a['rangesM']),min(b['rangesM']))<=10000:
            passes.append((a,b))
    bounds=None
    if passes:
        selected=min(passes,key=lambda p:sum(min(q['rangesM']) for q in p))
        lo=min(q['lowerM'] for q in selected)
        hi=max(q['upperM'] for q in selected)
        bounds=dict(minM=lo,maxM=hi,evidence=list(selected),
                    relation='near' if hi<=20000 else 'separated' if lo>=30000 else 'uncertain')
    return dict(actors=list(pair),samples=samples,marginM=pad,trends=dict(trends),closePass=bounds)


def arrivals(events):
    """Derive site visits from LogLite when the movement report has no warp markers."""
    gate=None
    for event in events:
        if event['source']!='LogLite':
            continue
        text=event['text']
        if text.startswith('Acceleration Gate activated'):
            gate=at(event)
        elif text.startswith('StopWarpIndication'):
            via_gate=gate is not None and 0<at(event)-gate<=60
            if via_gate or 'Destination:' not in text:
                yield dict(**ref(event),kind='gate' if via_gate else 'siteCandidate')
            gate=None
        elif text.startswith(('Adding ballpark','Docking ','GameUI::OnDisconnect')):
            gate=None


def scene(movement,observed,catalog,events):
    actors=observed['actors']
    landmarks=[obj['name'] for room in catalog.get('rooms',[]) for obj in room['objects']
               if obj.get('name') and obj['name'] not in actors]
    route=observed['route']
    combat=[e for e in events if e['source']=='GameLog' and e['kind']=='combat']
    gaps=[e for e in events if e['kind']=='gap']
    rooms=[]
    entries=movement.get('warpIns') or list(arrivals(events))
    for w in entries:
        start=at(w)
        stops=[at(r) for r in route if at(r)>start and r['kind'] in ('siteCandidate','gate','jump','dock','disconnect')]
        stops.extend(at(x) for x in entries if at(x)>start)
        end=min(stops,default=float('inf'))
        hits=[e for e in combat if start-3<=at(e)<end]
        buckets=defaultdict(list)
        for obj in movement.get('objects',[]):
            if start<=at(obj)<end and obj.get('frame') and obj.get('rangeM') is not None:
                actor=identify(obj['name'],actors if obj.get('red') else landmarks)
                if actor and 0<=obj['rangeM']<=500000:
                    buckets[(obj['time'],obj['frame'],obj['segment'],obj['tab'],obj.get('profile'))].append((actor,obj))
        rows=[]
        span=0
        pairs=defaultdict(list)
        previous=None
        for key,objects in sorted(buckets.items()):
            counts=Counter(a for a,o in objects)
            unique={a:o for a,o in objects if counts[a]==1 and o.get('identity')!='ambiguous'}
            hostile={a:n for a,n in counts.items() if a in actors}
            r=dict(time=key[0],frame=key[1],segment=key[2],tab=key[3],profile=key[4],counts=hostile,
                   rangesM={a:o['rangeM'] for a,o in unique.items()},
                   speeds={a:o.get('velocity') for a,o in unique.items()},pilotMps=objects[0][1].get('pilotMps'))
            signature=(key[2:],{a:o.get('track') for a,o in unique.items()})
            if previous is None or signature[0]!=previous[0] or at(r)-at(rows[-1])>6 or any(
                previous[1][a]!=signature[1][a] for a in previous[1].keys() & signature[1].keys()
            ) or any(at(rows[-1])<at(g)<=at(r) for g in gaps):
                span+=1
            r['span']=span
            rows.append(r)
            previous=signature
            for pair in combinations(sorted(unique.keys() & hostile.keys()),2):
                pairs[pair].append(r)
        if any(r['counts'] for r in rows) or hits or w['kind']=='gate':
            stats=groups(rows)
            for wave in stats['possibleWaves']:
                signal=nearest([e for e in events if e['kind'] in ('combat','bounty') and at(e)<=at(wave)],at(wave),5)
                wave['nearby']=dict(**ref(signal),kind=signal['kind']) if signal else None
            activities=[]
            for name in actors:
                shots=[e for e in hits if e.get('actor')==name]
                if shots:
                    activities.append(dict(name=name,first=ref(shots[0]),last=ref(shots[-1]),
                                           incoming=sum(e.get('direction')=='from' for e in shots)))
            rooms.append(dict(**ref(w),kind=w['kind'],rows=rows,activity=activities,**stats,
                              pairs=[measure(k,v,catalog['types']) for k,v in pairs.items()]))
    return rooms
