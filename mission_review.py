"""Local-only review documents. The offline chart has no external dependencies."""
import json
from html import escape
from pathlib import Path
import re
from postprocess import atomic
from mission_evidence import at


def show(x):
    if x is None:
        return '—'
    if isinstance(x,str):
        return x
    return json.dumps(x,ensure_ascii=False)


def link(event,prefix=''):
    if not event:
        return '—'
    frame=event.get('frame') or ''
    time=event.get('time','')[11:19]
    if re.fullmatch(r'frames/\d+\.jpg',frame):
        return f'[{time}]({prefix}{frame})'
    return time or '—'


def document(d):
    i,c=d['identity'],d['catalog']
    out=[f"# {i['title']} · {d['run']}",'',
        '[Map and comparison](comparison.html) · [All observations](implementation.json) · [Timeline](report.html)','',
        '## Offer and route','',
        f"- {i['agent']} ({i['agentId']}) · level {i['level']} · client {i['build']}",
        f"- {show(c.get('corporation'))} ({show(c.get('corporationId'))}) · {show(c.get('faction'))} ({show(c.get('factionId'))})",
        f"- Agent station {show(c.get('stationId'))} · {show(c.get('system'))} ({show(c.get('systemId'))})",
        f"- Mission ID {show(i['missionId'])} · candidates {show(i['candidateIds'])}",
        f"- Faction-compatible IDs {show([v['id'] for v in c.get('variants',[]) if v['compatible']] or None)}",
        f"- Combat system {show(d['combatSystem'])} · opponent {show(c.get('enemyFaction'))}"]
    for e in d['route']:
        place=e.get('station') or f"{e.get('system') or '—'} {e.get('stationId') or ''}".strip()
        out.append(f"- {link(e)} {e['kind']} · {place}")
    if d['offer']['objectives']:
        first=d['offer']['objectives'][0]
        out+=['',f"Objective from OCR {link(first)} · {escape(first['text'])}"]
    out+=['','## Catalog data','',f"Dungeon {show(c.get('dungeon'))} · entry {show(c.get('entry'))}"]
    for room in c['rooms']:
        out+=['',f"### Room {room['id']} · {room.get('name') or ''}",'',
              '| Object | Type | Name | XYZ, m | Role |','|---|---|---|---|---|']
        for o in room['objects']:
            pos=', '.join(show(o['positionM'].get(k)) for k in 'xyz')
            role='entry' if o['entry'] else 'gate' if o['gate'] else 'guards' if o['entities'] else ''
            out.append(f"| {o['id']} | {o['typeId']} | {o['name']} | {pos} | {role} |")
        for o in room['objects']:
            g=o['guard'] or {}
            for e in o['entities']:
                out+=['',f"Guards for object {o['id']} · group {e['npcGroupingID']} · aggression range {show(g.get('aggressionRange'))} m · orbit {show(g.get('orbitRange'))} m · triggerSpawn {show(e['triggerSpawn'])} · delay {show(g.get('entityDelaySpawn'))}."]
    out+=['','## Observed combat','']
    for n,v in enumerate(d['visits'],1):
        out+=[f"### Visit {n} · {v['time'][11:19]}",'',
              f"Composition in two consecutive readings {show(v['peak']['counts'] or None)} {link(v['peak']['sample'])}",'']
        for a in v['activity']:
            typ=c['types'].get(a['name'],{}).get('typeId')
            out.append(f"- {a['name']} ({show(typ)}) · {link(a['first'])} – {link(a['last'])} · incoming messages {a['incoming']}")
        landmarks=sorted({a for row in v['rows'] for a in row['rangesM'] if a not in d['actors']})
        for name in landmarks:
            row=next(x for x in v['rows'] if name in x['rangesM'])
            out.append(f"- Landmark {name} · first reading {row['rangesM'][name]} m {link(row)}")
        for p in v['pairs']:
            out+=['',f"**{' / '.join(p['actors'])}** · simultaneous readings {len(p['samples'])} · range changes {show(p['trends'])}"]
            b=p['closePass']
            if b:
                out+=['',f"{b['relation']} · estimated separation on approach {b['minM']/1000:.2f}–{b['maxM']/1000:.2f} km with a margin of {p['marginM']} m.",'']
                for s in b['evidence']:
                    out.append(f"- {link(s)} · {s['rangesM'][0]} and {s['rangesM'][1]} m from the player")
            else:
                out+=['','Insufficient simultaneous readings on approach.']
        out+=['',f"Potential reinforcements based on sustained increases in visible targets · {len(v['possibleWaves'])}"]
        for wave in v['possibleWaves']:
            out.append(f"- {link(wave)} {show(wave['added'])} · nearby {(wave['nearby'] or {}).get('kind','—')}")
    for h in d['guardLinks']:
        out+=['',f"Hypothesis · {h['candidate']} guards {h['name']} ({h['anchor']}). Groups {show(h['groupingIds'])}, observation {h['relation']}."]
    out+=['','## Completion trigger checks','']
    for m in d['combatMilestones']:
        out.append(f"- Last activity of {m['actor']} {link(m)} · nearby bounty {link(m['bounty'])} · next objective {(m['nextPanel'] or {}).get('state','—')} {link(m['nextPanel'])}")
    out+=['','## Mission tracker','', ' → '.join(d['sequence']) or 'No stable states','',
          f"Last combat message {link(d['lastCombat'])} · next stable objective {link(d['afterCombat'])}",'',
          '| Before | Start | After | State | Readings | Text and controls | Event |','|---|---|---|---|---|---|---|']
    for s in d['tracker']['steps']:
        if s['samples']>=2 or s['state']=='empty':
            text=escape(s['text']).replace('|','·').replace('\n',' ')
            out.append(f"| {link(s['before'])} | {link(s)} | {link(s['after'])} | {s['state']} | {s['samples']} | {text} | {(s['nearby'] or {}).get('kind','—')} |")
    out+=['','Find all readings and button changes in implementation.json under tracker.','',
          '## Client exceptions','']
    if not d['logAvailable']:
        out.append('Log unavailable.')
    for x in d['errors']:
        out.append(f"- {x['area']} · {x['type']} · {x['description']} · {x['file']}:{x['line']} {x['method']} × {x['count']} · "+
                   ' '.join(link(e) for e in x['events']))
    o=d['offer']
    sub=d['submission']
    out+=['','## Turn-in and rewards','',
          f"- Objectives complete {link(sub['objectives'])} · agent reply {link(sub['followUp'])} · turn-in {sub['status']}",
          f"- Offer {show(o['quoted'])} · items {show(o['items'] or None)}",
          f"- Remaining bonus time in minutes from OCR · "+', '.join(f"{link(q)} {show(q['remainingMin'])}" for q in o['quotes']),
          f"- NPC bounties in ISK · {show([b['isk'] for b in o['bounties']] or None)}",
          f"- Standings change · {show(o['standings'] or None)}",
          '','## Limitations','',*['- '+v for v in d['uncertainties']],'','## Regression checklist','',
          *['- [ ] '+v for v in d['checklist']],'']
    return '\n'.join(out)


def frame(event,prefix=''):
    if not event or not re.fullmatch(r'frames/\d+\.jpg',event.get('frame') or ''):
        return ''
    return f'<a href="{prefix}{event["frame"]}">{escape(event["time"][11:19])}</a>'


def html(current,base,result):
    docs=[base,current] if base else [current]
    title=escape(current['identity']['title'])
    chart=[]
    cards=[]
    for d in docs:
        prefix='../'+d['run']+'/' if d is base else ''
        after=d['afterCombat'] or {}
        errors=[x for x in d['errors'] if x['area']=='mission']
        messages=[escape(f"{x['type']} · {x['file']}:{x['line']} · {x['method']} · {x['description']} × {x['count']}")+' '+frame(x['events'][0],prefix) for x in errors]
        if not messages:
            messages=['No mission exceptions found' if d['logAvailable'] else 'Log unavailable']
        evidence=' → '.join(frame(s,prefix) for s in (after.get('before'),after,after.get('after')) if s)
        cards.append(f"""<article><b>{escape(d['run'])} · {escape(show(d['combatSystem']))}</b>
            <h3>{escape(' → '.join(d['sequence']) or 'No data')}</h3>
            Last combat {frame(d['lastCombat'],prefix)}<br>Tracker {evidence or '—'}
            <p>{escape(after.get('text','—'))}</p>{'<br>'.join(messages)}
            <p>Turn-in · {escape(d['submission']['status'])} {frame(d['submission']['followUp'],prefix)}</p></article>""")
        visits=[]
        for v in d['visits']:
            rows=[dict(t=round(at(r)-at(v),2),span=r['span'],ranges=r['rangesM'],link=prefix+r['frame'])
                  for r in v['rows'] if re.fullmatch('frames/[0-9]+.jpg',r['frame'])]
            pairs=[]
            for pair in v['pairs']:
                b=pair['closePass']
                if b:
                    pairs.append(dict(names=pair['actors'],low=b['minM'],high=b['maxM'],
                        time=round(at(b['evidence'][0])-at(v),2),trend=pair['trends']))
            visits.append(dict(rows=rows,pairs=pairs))
        chart.append(dict(label=d['run'],visits=visits))
    rows=[]
    for check in sorted(result['checks'],key=lambda x: x['status']!='review'):
        cells=[]
        for side in ('tq','eden'):
            links=' '.join(frame(e,'../'+e['run']+'/' if side=='tq' else '') for e in check['evidence'][side][:3])
            cells.append(f"<td>{escape(show(check[side]))}<br>{links}</td>")
        rows.append(f"""<tr><td class="{check['status']}">{escape(check['field'])}<br><small>{escape(check['note'])}</small></td>
                    {''.join(cells)}<td>{check['status']}</td></tr>""")
    data=json.dumps(dict(series=chart,rooms=(base or current)['catalog']['rooms']),ensure_ascii=False).replace('<',r'\u003c')
    template=Path(__file__).with_name('mission_review.html').read_text(encoding='utf-8')
    values=dict(title=title,runs=' / '.join(escape(d['run']) for d in docs),cards=''.join(cards),rows=''.join(rows),data=data,
                summary=escape(show(result['counts'])) if base else 'No compatible recording from TQ' if current['source']=='Eden' else 'Reference from TQ')
    return re.sub(r'@@(\w+)@@',lambda m:values[m[1]],template)


def publish(folder,current,base,result):
    for name,value in [('implementation',current),('comparison',result)]:
        atomic(folder/(name+'.json'),json.dumps(value,ensure_ascii=False,indent=2)+'\n')
    atomic(folder/'implementation.md',document(current))
    atomic(folder/'comparison.html',html(current,base,result))
    for file,pattern,links in [
        ('overview.md',r'^#[^\n]*', '\n\n[Implementation](implementation.md) · [Map and comparison](comparison.html)'),
        ('report.html',r'</h1>','<p><a href="comparison.html">Map and comparison</a> · <a href="implementation.md">Implementation</a></p>')]:
        path=folder/file
        if path.exists():
            text=path.read_text(encoding='utf-8')
            if 'comparison.html' not in text:
                atomic(path,re.sub(pattern,lambda m:m[0]+links,text,count=1))
