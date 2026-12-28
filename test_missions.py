"""Synthetic OCR, catalog discovery, and manual overrides. No private runs required."""
import json
import os
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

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

import regular
ordinary = [
    event('Test Flight Objectives'),
    event('Agent Conversation - Test Pilot | Test Flight', 'dialog'),
    event('+ Test Flight', 'goals'),
    dict(event('+ Test Flight', 'goals'), frame='frames/2000.jpg'),
    event('Next Flight Objectives'),
    event('Agent Conversation - Test Pilot | Next Flight', 'dialog'),
]
with TemporaryDirectory() as tmp, patch.dict(os.environ, {'RECORDER_MISSIONS':'', 'RECORDER_EDEN_ROOT':tmp}), \
        patch.object(regular, 'lookup', return_value=([10, 11], {100: {'level': 1}})):
    match, reason = mm.identify(ordinary)
    assert not reason and match['title'] == 'Test Flight' and match['agentId'] == 100
    assert match['missionId'] is None and match['candidateIds'] == [10, 11]
    assert not mm.identify(ordinary[:3])[0]
    assert not mm.identify(ordinary[1:])[0]
    assert not mm.identify(ordinary + [dict(event('Agent Conversation - Other | Test Flight', 'dialog'),
                                            frame='frames/3000.jpg')])[0]
    path = Path(tmp)/'content'/'Agents'/f'missions-{mm.BUILD}.json'
    path.parent.mkdir(parents=True)
    rows = [dict(missionId=i, level=1, waves=[]) for i in [10,11]]
    def install():
        path.write_text(json.dumps(dict(build=mm.BUILD, missions=rows)))
    install()
    assert mm.definition(match)[0]['missionId'] is None
    rows[1]['gates'] = [{}]
    install()
    assert mm.definition(match)[0] is None
    rows.pop()
    install()
    assert mm.definition(match)[0] is None
print('OK regular missions, follow-up offers, conflicting agents and shared variants')

from variants import narrow, observations, objective_score, mentions

def variant(mid, **fields):
    base = dict(id=mid, level=1, factionInBriefing=False, factionNPCs=[],
                npcMatches=[], objective=True, objectiveSimilarity=1, briefingPhrases=12)
    return dict(base, **fields)

assert mentions('Blood Raider Covenant', 'Deadspace Blood Raiders Frigate')
assert not mentions('Unknown', 'unknown contact')
assert objective_score('Eliminate the ex-employee.', ['eliminate the ex emplouee']) > .88
assert observations(ordinary + [event('Other Title | hostile pirates', 'dialog')],
                    'test flight', 'test pilot')[0] == {''}
assert narrow([variant(1),variant(2)],1)[0] == [1,2]
assert narrow([variant(1,level=2),variant(2)],1)[0] == [1,2]
assert narrow([variant(1,briefingPhrases=2),variant(2)],1)[0] == [2]
assert narrow([variant(1,objectiveSimilarity=.89),variant(2)],1)[0] == [2]
assert narrow([variant(1,npcMatches=['Drone']),variant(2)],1)[0] == [1]
assert narrow([variant(1,npcMatches=['Drone']),variant(2,factionInBriefing=True)],1)[0] == [1,2]
assert narrow([variant(1),variant(2,factionNPCs=['Follower'],factionInBriefing=True),
               variant(3,factionNPCs=['Follower'],factionInBriefing=True,level=2)],1)[0] == [2]
print('OK variant evidence, ties, conflicting NPCs and level checks')
