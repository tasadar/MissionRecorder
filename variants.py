"""Compare ordinary mission variants with evidence from the current recording."""
from contextlib import closing
from difflib import SequenceMatcher
import json
import sqlite3

from mission_match import BUILD, catalog_path, normalize


def record(db, table, key):
    if key is None:
        return {}
    row = db.execute(f'SELECT Data FROM [{table}] WHERE Key=?', (str(key),)).fetchone()
    return json.loads(row[0]) if row else {}


def observations(events, title, agent):
    dialogs, goals, actors = set(), set(), set()
    for event in events:
        kind = event.get('kind')
        if kind == 'combat' and event.get('source') == 'GameLog' and event.get('actor'):
            actors.add(event['actor'])
        if event.get('source') != 'OCR' or not event.get('frame'):
            continue
        parts = [normalize(p) for p in event['text'].split('|')]
        if kind == 'dialog' and title in parts and any(p.endswith(' ' + agent) for p in parts):
            dialogs.add(' '.join(parts[parts.index(title)+1:]))
        if kind == 'goals' and title in parts:
            goals.add(' '.join(parts[parts.index(title)+1:]))
        if kind == 'offer' and any(p.startswith(title+' objectives') or p.startswith(title+' цели') for p in parts):
            goals.update(parts)
    return dialogs, goals, sorted(actors)


def phrases(text):
    words = normalize(text).split()
    return set(zip(words, words[1:], words[2:]))


def objective_score(expected, goals):
    expected = normalize(expected)
    if len(expected) < 6:
        return 0
    if any(expected in line for line in goals):
        return 1
    return max((SequenceMatcher(None, expected, line).ratio() for line in goals), default=0)


def mentions(faction, text):
    # NPC group names sometimes use the plural or omit the organization suffix.
    name = normalize(faction)
    for suffix in (' covenant', ' cartel', ' pirates'):
        name = name.removesuffix(suffix)
    if name == 'unknown' or len(name) < 3:
        return False
    return any(' '+word+' ' in ' '+normalize(text)+' ' for word in
               (name, name.removesuffix('s'), name+'s'))


def installed():
    path = catalog_path()
    if path:
        try:
            data = json.loads(path.with_name(f'missions-{BUILD}.json').read_text(encoding='utf-8-sig'))
            if data['build'] == BUILD:
                return {row['missionId']: row for row in data['missions']}
        except (OSError, ValueError, KeyError, TypeError):
            pass
    return {}


def inspect(db, ids, events, title, agent):
    dialogs, goals, actors = observations(events, title, agent)
    groups = {name: group for actor in actors for name, group in db.execute(
        'SELECT t.Name,g.Name FROM ItemType t JOIN ItemGroup g ON g.Id=t.GroupId WHERE t.Name=?',
        (actor,))}
    seen = set().union(*(phrases(line) for line in dialogs))
    rows = installed()
    checks = []
    for mid in ids:
        mission = record(db, 'records_sde_missions', mid)
        did = mission.get('killMission', {}).get('dungeonID')
        dungeon = record(db, 'records_client_dungeons', did)
        faction = record(db, 'records_sde_factions', dungeon.get('factionID')).get('name', {}).get('en','')
        objective = dungeon.get('missionBriefingID')
        texts = [record(db, 'records_client_localization_fsd_'+lang, objective).get('text','')
                 for lang in ('en-us','ru')]
        brief = [m.get(lang,'') for m in mission.get('messages',[])
                 if m.get('_key') == 'messages.mission.briefing' for lang in ('en','ru')]
        overlap = max((len(phrases(t) & seen) for t in brief), default=0)
        row = rows.get(mid, {})
        types = {t for w in row.get('waves', []) for g in w['groups'] for t in g['types']}
        names = {r[0] for t in types for r in db.execute('SELECT Name FROM ItemType WHERE Id=?',(t,))}
        score = max(objective_score(t,goals) for t in texts)
        checks.append(dict(id=mid, dungeon=did, level=row.get('level', dungeon.get('difficulty')),
                           faction=faction, factionInBriefing=any(mentions(faction,s) for s in dialogs),
                           factionNPCs=sorted(n for n,g in groups.items() if mentions(faction,g)),
                           npcMatches=sorted(names.intersection(actors)),
                           objective=score >= .88, objectiveSimilarity=round(score,3),
                           briefingPhrases=overlap))
    return checks, actors


def narrow(checks, level):
    # Intersect independent signals. A conflict or a tie cannot select a winner.
    original = {c['id'] for c in checks}
    remaining = original.copy()
    signals = {}
    def apply(key, matches):
        if matches:
            signals[key] = sorted(matches)
            remaining.intersection_update(matches)
    if level:
        allowed = {c['id'] for c in checks if not c['level'] or c['level']==level}
        if not allowed:
            return sorted(original), {'level': []}
        apply('level', allowed)
    for key in ('factionInBriefing','factionNPCs'):
        apply(key, {c['id'] for c in checks if c[key]})
    best_goal = max(c['objectiveSimilarity'] for c in checks)
    apply('objective', {c['id'] for c in checks if c['objective'] and
                        c['objectiveSimilarity'] >= best_goal - .025})
    for actor in sorted({n for c in checks for n in c['npcMatches']}):
        apply('npc '+actor, {c['id'] for c in checks if actor in c['npcMatches']})
    best = max(c['briefingPhrases'] for c in checks)
    if best >= 4:
        apply('briefing', {c['id'] for c in checks if c['briefingPhrases'] >= best*.8})
    support = signals.keys()-{'level'}
    if not remaining or (len(remaining)==1 and
                         (len(support)<2 or all(set(signals[k])==original for k in support))):
        return sorted(original), signals
    return sorted(remaining), signals


def resolve(database, ids, level, events, title, agent):
    result = dict(remaining=ids)
    if len(ids)<2:
        return result
    try:
        db = database()
        if db is None:
            return result
        with closing(db):
            checks, actors = inspect(db, ids, events, title, agent)
        remaining, signals = narrow(checks, level)
        result.update(remaining=remaining, candidates=checks, actors=actors, signals=signals)
    except (sqlite3.Error, OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        result['error'] = type(exc).__name__
    return result
