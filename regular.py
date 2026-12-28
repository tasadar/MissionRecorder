"""Ordinary missions have a title and an agent, but no career stage."""
from collections import defaultdict
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3

from mission_match import BUILD, NAMES, TITLES, catalog_path, normalize
from settings import option


def database():
    path = option('RECORDER_CATALOG')
    if not path and option('RECORDER_EDEN_ROOT'):
        path = Path(option('RECORDER_EDEN_ROOT')).parent / 'Data/catalog.sqlite'
    if not path or not Path(path).is_file():
        return None
    return sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro&immutable=1', uri=True)


def lookup(title, agent):
    ids, agents = set(), {}
    try:
        db = database()
        if db is None:
            return [], {}
        with closing(db):
            for key, raw in db.execute('SELECT Key, Data FROM records_sde_missions'):
                names = json.loads(raw).get('name', {})
                if any(normalize(names.get(lang, '')) == title for lang in ('en', 'ru')):
                    ids.add(int(key))
            for key, raw in db.execute('SELECT Key, Data FROM records_sde_npcCharacters'):
                npc = json.loads(raw)
                if not npc.get('agent'):
                    continue
                if any(normalize(npc['name'].get(lang, '')) == agent for lang in ('en', 'ru')):
                    agents[int(key)] = npc['agent']
    except (sqlite3.Error, OSError, ValueError, KeyError, TypeError, AttributeError):
        return [], {}
    return sorted(ids), agents


def identify(events):
    # A subsequent offer can appear at turn-in. Only the tracked title counts.
    tracked, offers, conversations = (defaultdict(dict) for _ in range(3))
    for event in events:
        frame = event.get('frame')
        if not frame or event.get('source') != 'OCR':
            continue
        kind = event.get('kind')
        if kind not in ('goals', 'offer', 'dialog'):
            continue
        parts = [s.strip() for s in event['text'].split('|')]
        for part in parts:
            if kind == 'goals':
                title = part.lstrip('+•➕ ').strip()
                tracked[normalize(title)][frame] = title
            elif kind == 'offer':
                heading = re.fullmatch(r'(.+?)\s+(?:Objectives(?: Complete)?|Цели(?: задания)?)', part, re.I)
                if heading:
                    title = heading[1].strip()
                    offers[normalize(title)][frame] = title
            else:
                header = re.fullmatch(r'(?:Agent Conversation|Разговор с агентом)\s*[-–—:]\s*(.+)', part, re.I)
                if header:
                    agent = header[1].strip()
                    for line in parts:
                        conversations[normalize(line)][frame] = agent
    titles = [t for t in tracked.keys() & offers.keys() & conversations.keys()
              if len(tracked[t]) >= 2 and t and t not in TITLES
              and not re.search(r'\b\d+ (?:of|из) \d+\b', t)]
    if len(titles) != 1:
        return None
    key = titles[0]
    agents = {normalize(a): a for a in conversations[key].values()}
    if len(agents) != 1 or next(iter(agents)) in NAMES:
        return None
    name, agent = next(iter(agents.items()))
    title = next(iter(offers[key].values()))
    ids, npcs = lookup(key, name)
    aid = next(iter(npcs)) if len(npcs) == 1 else None
    level = npcs[aid].get('level') if aid else None
    from variants import resolve
    resolution = resolve(database, ids, level, events, key, name)
    remaining = resolution['remaining']
    mid = remaining[0] if len(remaining) == 1 else None
    label = f'{title} · {agent}' + (f' · Level {level}' if level else '')
    if mid:
        label += f' · ID {mid}'
    evidence = dict(offer=next(iter(offers[key])), dialog=next(iter(conversations[key])),
                    tracker=list(tracked[key])[:2])
    return dict(category='regular', title=title, agent=agent, agentId=aid, level=level,
                missionId=mid, candidateIds=remaining, resolution=resolution, label=label, method='automatic',
                build=BUILD, evidence=evidence)


def definition(match):
    path = catalog_path()
    ids = set(match['candidateIds'])
    if not ids or not path:
        return None, 'Title identified. No ordinary mission catalog match.'
    try:
        data = json.loads(path.with_name(f'missions-{BUILD}.json').read_text(encoding='utf-8-sig'))
        if data['build'] != BUILD:
            return None, 'Catalog build mismatch. Comparison skipped.'
        rows = [r for r in data['missions'] if r['missionId'] in ids]
        if not rows:
            return None, 'No matching definition in the installed Eden mission file.'
        if match.get('level'):
            other = {r['missionId'] for r in rows if r['level'] != match['level']}
            ids -= other
            rows = [r for r in rows if r['missionId'] in ids]
        if not rows or {r['missionId'] for r in rows} != ids or any(
                dict(r, missionId=None) != dict(rows[0], missionId=None) for r in rows):
            return None, 'Several variants or missing definitions. No reliable comparison.'
        row = dict(rows[0], missionId=match['missionId'], category='regular')
        types = {t for w in row.get('waves', []) for g in w['groups'] for t in g['types']}
        if types:
            db = database()
            if db is None:
                return None, 'NPC catalog unavailable.'
            with closing(db):
                row['typeNames'] = {str(t): name for t, name in db.execute(
                    'SELECT Id, Name FROM ItemType WHERE Id IN (' + ','.join('?' for _ in types) + ')',
                    tuple(types))}
        return row, 'available'
    except (sqlite3.Error, OSError, ValueError, KeyError, TypeError, AttributeError):
        return None, 'Ordinary mission catalog unavailable or incompatible.'
