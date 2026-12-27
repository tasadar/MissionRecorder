"""Synthetic OCR, catalog discovery, and manual overrides. No private runs required."""
import json
import os
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ['RECORDER_UI']='en'
import mission_match as mm
import postprocess as q


def event(text, kind='offer'):
    return dict(time='2000-01-01T00:00:00+00:00', source='OCR', kind=kind, text=text, frame='frames/1000.jpg')


assert len(mm.AGENTS) == 100 and len(mm.CHAINS) == 20 and len(mm.STAGES) == 180
systems = Counter(a['system'] for a in mm.AGENTS.values())
assert len(systems) == 20 and set(systems.values()) == {5}
cases = 0
for agent in mm.AGENTS.values():
    for stage in mm.CHAINS[agent['root']]:
        for language in ('en', 'ru'):
            name = agent.get('alias', agent['name']) if language == 'ru' else agent['name']
            title = stage['alias'] if language == 'ru' else stage['title']
            events = [event(name + ' | ' + agent['system']), event(title, 'goals')]
            match, why = mm.identify(events)
            assert match and match['missionId'] == stage['id'] and match['agentId'] == agent['id'], (events, why)
            cases += 1
assert cases == 1800

agent = event('Navai Mosten | Deepari')
title = event('Your Undivided Attention (3 of 10)')
events = [agent, title]
assert mm.identify(events)[0]['missionId'] == 15111
roster = event('Chakh Madafe | Navai Mosten', 'dialog')
history = event('Mission completed · The Swap (1 of 10)')
assert mm.identify(events + [roster, history, event('Chakh Madafe', 'overview')])[0]['missionId'] == 15111
for bad in [
    [title], [event('Navai Mosten'), title], [event('Navai Mosten | Uitra'), title],
    [agent, event(title['text'], 'standings')], [agent, event('Cash Flow for Capsuleers (3 of 10)')],
    [agent, event('Your Undivided Attention (3 of 5)')], [agent, dict(title, source='GameLog')],
    events + [event('The Swap (1 of 10)')], events + [event('Fykalia Adaferid')],
]:
    assert mm.identify(bad)[0] is None, bad

with TemporaryDirectory() as tmp, patch.dict(os.environ, {'RECORDER_MISSIONS':'', 'RECORDER_EDEN_ROOT':tmp}):
    base = Path(tmp)
    run = base/'Samples'/'TQ-001'
    run.mkdir(parents=True)
    for name, value in {
        'capture': {'start':1}, 'events':events, 'panels-index':{'language':'en-US'},
        'layout':dict(box=[0,0], grid=[0,0,10,10,1], headers={}, matched=0, sampled=0),
    }.items():
        (run/(name+'.json')).write_text(json.dumps(value))
    (run/'report.html').write_text('<header></header>')
    state, match = q.finish(run, 'TQ')
    assert state == 'ready' and match['method'] == 'automatic'
    assert mm.definition(match)[0] is None
    path = base/'content'/'Agents'/mm.CATALOG
    path.parent.mkdir(parents=True)
    chain = mm.CHAINS[15102]
    row = dict(missionId=15111, fixedAgentIds=[a['id'] for a in mm.AGENTS.values() if a['root']==15102],
               chain=dict(rootMissionId=15102, previousMissionId=chain[1]['id'], nextMissionId=chain[3]['id']),
               waves=[dict(groups=[dict(types=[2010], count=2)])])
    path.write_text(json.dumps(dict(build=mm.BUILD, missions=[row])))
    assert mm.catalog_path() == path
    q.finish(run, 'TQ')
    assert q.read(run/'summary.json')['derived']['comparison']['waves']['eden'] == [2]
    assert 'Navai Mosten' in (run/'report.html').read_text(encoding='utf8')
    path.write_text(json.dumps(dict(build=1, missions=[row])))
    assert mm.definition(match)[0] is None
    q.finish(run, 'TQ', selection=mm.identity(15102,3019469))
    assert q.finish(run, 'TQ')[1]['missionId'] == 15102
    assert q.finish(run, 'TQ', True)[1]['method'] == 'manual'
    assert q.finish(run, 'TQ', auto=True)[1]['missionId'] == 15111
    assert not (run/'selection.json').exists()
    assert (base/'INDEX.md').read_text(encoding='utf8').count('<!-- recorder:auto -->') == 1
print('OK: 1,800 matches, ambiguous input, catalog validation, manual selection and reset')
