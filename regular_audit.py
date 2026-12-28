"""Private, recording-to-recording comparison for ordinary missions."""
from collections import Counter
import json
import re

from client_source import source_info
from mission_evidence import at, observations, ref
from mission_match import normalize
from mission_scene import catalog, scene

CHECKLIST=[
    'Check mission variants, level, corporation, faction and agent station.',
    'Check the route, room count, gates and re-entry.',
    'Check the initial composition and groups, guard assignments, aggression, reinforcements and spawn triggers.',
    'Compare simultaneous ranges on approach to the same target. Avoid deriving coordinates from ranges alone.',
    'Check the objective before combat, after each kill and after the final kill in both orders.',
    'Check the objective text, return and turn-in buttons, blank cards and new exceptions.',
    'Verify payouts, bonus timer, LP and standings changes separately from the offer.',
]


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def ids(identity):
    return {identity['missionId']} if identity.get('missionId') else set(identity.get('candidateIds') or [])


def compatible(a,b):
    if any(x.get('category')!='regular' or not x.get('title') for x in (a,b)):
        return False
    if normalize(a['title'])!=normalize(b['title']):
        return False
    if any(not a.get(k) or a[k]!=b.get(k) for k in ('agentId','level','build')):
        return False
    return bool(ids(a) & ids(b))


def baseline(folder,identity):
    candidates=[]
    for path in folder.parent.glob('TQ-*'):
        if not re.fullmatch(r'TQ-\d+',path.name):
            continue
        try:
            if read(path/'analysis.json')['state']!='ready' or source_info(path)['clientSource']!='TQ':
                continue
            summary=read(path/'summary.json')
            other=summary.get('identity') or {}
            if summary.get('clientSource','TQ')!='TQ' or not compatible(other,identity) or not (path/'events.json').is_file():
                continue
            exact=bool(identity.get('missionId') and identity['missionId']==other.get('missionId'))
            candidates.append((exact,read(path/'capture.json')['start'],path,summary))
        except (OSError,ValueError,KeyError):
            continue
    candidates.sort(key=lambda c:(c[0],c[1],c[2].name),reverse=True)
    return [(path,summary) for _,_,path,summary in candidates]


def steps(data):
    return [s for s in data['tracker']['steps'] if s['samples']>=2 and
            s['state'] not in ('hidden','collapsed','unknown','obscured')]


def sequence(data):
    result=[]
    for s in steps(data):
        if not result or result[-1]!=s['state']:
            result.append(s['state'])
    return result


def controls(data):
    seen=Counter(b for s in data['tracker']['samples'] for b in s['buttons']
                 if s['state'] not in ('unknown','obscured','hidden','collapsed'))
    return sorted(b for b,count in seen.items() if count>=2)


def signatures(data):
    return {f"{x['type']} {x['file']}:{x['line']} {x['method']} {x['attribute'] or ''}".strip():x['count']
            for x in data['errors'] if x['area']=='mission'}


def guard_links(data):
    cat=data['catalog']
    for room in cat['rooms']:
        for obj in room['objects']:
            if not obj['entities']:
                continue
            anchors=[a for a,t in cat['types'].items() if t.get('typeId')==obj['typeId']]
            if len(anchors)!=1:
                continue
            for n,visit in enumerate(data['visits'],1):
                for pair in visit['pairs']:
                    if anchors[0] not in pair['actors'] or not pair['closePass']:
                        continue
                    actor=next(a for a in pair['actors'] if a!=anchors[0])
                    yield dict(room=room['id'],visit=n,anchor=obj['id'],name=anchors[0],candidate=actor,
                               relation=pair['closePass']['relation'],confidence='hypothesis',
                               groupingIds=[g['npcGroupingID'] for g in obj['entities']])


def describe(folder,s,identity):
    cap=read(folder/'capture.json')
    events=read(folder/'events.json') if (folder/'events.json').exists() else []
    movement=read(folder/'movement.json') if (folder/'movement.json').exists() else {}
    data=observations(folder,cap,events,dict(s,identity=identity))
    cat=catalog(identity,data['actors'])
    if cat['status']=='unavailable' and (folder/'implementation.json').exists():
        try:
            previous=read(folder/'implementation.json')
            old=previous['identity']
            fields=('title','build','agentId','level','candidateIds','missionId')
            if (previous.get('schema')==1 and previous['run']==folder.name and
                    previous['source']==source_info(folder)['clientSource'] and
                    all(identity.get(k)==old.get(k) for k in fields) and
                    data['actors']==previous['actors'] and previous['catalog']['status'] in ('available','cached')):
                cat=dict(previous['catalog'],status='cached')
        except (OSError,ValueError,KeyError,TypeError):
            pass
    visits=scene(movement,data,cat,events)
    data.update(schema=1,run=folder.name,source=source_info(folder)['clientSource'],catalog=cat,
        identity={k:identity.get(k) for k in ('category','title','build','level','agent','agentId','missionId','candidateIds','evidence')},
        visits=visits,checklist=CHECKLIST)
    data['guardLinks']=list(guard_links(data))
    data['sequence']=sequence(data)
    after=data['afterCombat']
    data['completionEvidence']=dict(lastCombat=data['lastCombat'],nextState=after and after['state'],
        bounties=data['offer']['bounties'],objectiveBefore=next((ref(x['last']) for x in reversed(steps(data))
        if data['lastCombat'] and x['state'] in ('destroy','destroyAll') and at(x)<=at(data['lastCombat'])),None))
    assumptions=['The last combat timestamp is approximate. A single kill order cannot establish the required target.',
        'New overview rows may reflect changes in visibility. Verify the NPC group assignment.',
        'Ranges are measured from the player ship. The catalog map cannot confirm the actual spawn point.',
        'Amounts from OCR describe the offer. The agent reply only suggests a successful turn-in. Check the wallet journal for actual payouts.']
    if not identity.get('missionId'):
        assumptions.append('The mission variant is unresolved. A faction match still allows a generic variant.')
    if cat['status']=='cached':
        assumptions.append('Catalog unavailable. Using a cached extract for this recording, client build, mission and matching NPCs.')
    elif cat['status']!='available':
        assumptions.append('Catalog unavailable. Coordinates, type IDs and assignments are unverified.')
    data['uncertainties']=assumptions
    return data


def compare(tq,local):
    checks=[]
    gaps=[]
    def check(field,a,b,note='',left=None,right=None,status=None):
        def links(d,rows):
            if rows is None:
                rows=d['offer']['quotes'][:1]
            return [dict(run=d['run'],**ref(r)) for r in rows if r and r.get('frame')]
        checks.append(dict(field=field,tq=a,eden=b,note=note,
            status=status or ('insufficient' if a is None or b is None else 'match' if a==b else 'review'),
            evidence=dict(tq=links(tq,left),eden=links(local,right))))
    both=(tq,local)
    for k in ('agentId','level'):
        check(k,*(d['identity'][k] for d in both))
    for k in ('corporationId','factionId','stationId','dungeon'):
        check(k,*(d['catalog'].get(k) for d in both),'Client catalog')
    check('missionId',*(d['identity']['missionId'] for d in both),'Compatible candidates do not establish the exact ID.')
    def route(d,kind):
        return [r for r in d['route'] if r['kind']==kind]
    check('departure',*(next((r['station'] for r in route(d,'undock')),None) for d in both),'GameLog',
          *(route(d,'undock') for d in both))
    check('combatSystem',*(d['combatSystem'] for d in both),'The system may vary between offers.',
          *(route(d,'siteCandidate') for d in both))
    check('route',*([r['system'] for r in d['route'] if r['kind'] in ('undock','jump')] or None for d in both),
          'Route for one visit.',*([r for r in d['route'] if r['kind'] in ('undock','jump')] for d in both))
    for field,kind in [('gates','gate'),('warpIns','siteCandidate')]:
        check(field,*(len(route(d,kind)) if d['logAvailable'] and d['route'] else None for d in both),
              'Observed events',*(route(d,kind) for d in both))
    check('actors',*(d['actors'] or None for d in both),'GameLog',
          *([a['first'] for v in d['visits'] for a in v['activity']] for d in both))
    check('combatMilestones',*([[m['actor'],(m['nextPanel'] or {}).get('state')] for m in d['combatMilestones']]
          or None for d in both),'Last activity per type and the next visible objective. The pilot chooses the order.',
          *([m['nextPanel'] for m in d['combatMilestones']] for d in both))
    for i in range(max(len(d['visits']) for d in both)):
        rooms=[d['visits'][i] if i<len(d['visits']) else {} for d in both]
        name=f'visit{i+1}.'
        check(name+'peak',*(v.get('peak',{}).get('counts') or None for v in rooms),'Two adjacent readings.',
              *([v.get('peak',{}).get('sample')] for v in rooms))
        check(name+'waves',*([x['added'] for x in v['possibleWaves']] if v.get('peak',{}).get('counts') else None for v in rooms),
              'Visible increase, verify the trigger.',*(v.get('possibleWaves',[]) for v in rooms))
        pairs=[{tuple(p['actors']):p for p in v.get('pairs',[])} for v in rooms]
        for pair in sorted(set(pairs[0])|set(pairs[1])):
            passes=[p.get(pair,{}).get('closePass') for p in pairs]
            values=[(p['relation'] if p and p['relation']!='uncertain' else None) for p in passes]
            check(name+'geometry.'+' / '.join(pair),*values,'Close pass within 10 km. Bearing unknown.',
                  *(p['evidence'] if p else [] for p in passes))
            checks[-1]['boundsM']=[(p['minM'],p['maxM']) if p else None for p in passes]
    after=[d['afterCombat'] or {} for d in both]
    check('tracker.afterCombat',*(s.get('state') for s in after),'Repeated tracker readings after combat.',
          *([s.get('before'),s,s.get('after')] for s in after))
    if after[1].get('state')=='empty' and after[0].get('state') not in ('empty',None):
        gaps.append(dict(status='gap',field='tracker.afterCombat',expected=after[0]['state'],observed='empty',
                         frame=after[1]['frame']))
    check('tracker.sequence',*(d['sequence'] or None for d in both),'The route can affect the sequence of stable objectives.',
          *(steps(d) for d in both))
    check('tracker.buttons',*(controls(d) or None for d in both),
          'Buttons visible in at least two frames',*([s for s in d['tracker']['navigation'] if s['appeared']] for d in both))
    check('missionExceptions',*(signatures(d) if d['logAvailable'] else None for d in both),
          'Errors grouped by type and location.',
          *([g['events'][0] for g in d['errors'] if g['area']=='mission'] or [d['afterCombat']] for d in both))
    check('submission',*(d['submission']['status'] if d['submission']['objectives'] else None for d in both),
          'Based on the agent dialog. Independent of tracker checks.',
          *([d['submission']['objectives'],d['submission']['followUp']] for d in both))
    for k in ('baseISK','bonusISK','lp'):
        check('offer.'+k,*(d['offer']['quoted'][k] for d in both),'OCR of the offer. Amounts may vary.')
    check('bounties',*([x['isk'] for x in d['offer']['bounties']] or None for d in both),'Combat log',
          *(d['offer']['bounties'] for d in both))
    check('standings',*([x['change'] for x in d['offer']['standings']] or None for d in both),'Standings history',
          *(d['offer']['standings'] for d in both))
    return dict(checks=checks,trackerGaps=gaps,counts=dict(Counter(c['status'] for c in checks)))


def build(folder,summary,identity):
    from mission_review import publish
    current=describe(folder,summary,identity)
    local=current['source']=='Eden'
    options=baseline(folder,identity) if local else []
    base=None
    if options:
        path,source=options[0]
        base=describe(path,source,source['identity'])
    result=compare(base,current) if base else dict(checks=[],trackerGaps=[],counts={})
    result.update(run=current['run'],reference=base and base['run'],compatible=[p.name for p,_ in options],
        selection='Exact mission ID first, then latest compatible completed capture',
        status=('compared' if base else 'noReference' if local else 'reference'))
    publish(folder,current,base,result)
    return current,result
