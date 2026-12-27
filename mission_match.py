"""Resolve career missions from recorded UI text, without a running server."""
import json
from settings import option, ui
import re
import unicodedata
from pathlib import Path

DIRECTORY = json.loads(Path(__file__).with_name('career-agents.json').read_text(encoding='utf8'))
BUILD = DIRECTORY['build']
AGENTS = {a['id']: a for a in DIRECTORY['agents']}
CHAINS = {int(k): v for k, v in DIRECTORY['chains'].items()}
STAGES = {m['id']: (root, i, m) for root, chain in CHAINS.items()
          for i, m in enumerate(chain, 1)}
CATALOG = f'career-missions-{BUILD}.json'


def normalize(text):
    text = unicodedata.normalize('NFKC', text).casefold()
    return ' '.join(re.findall(r'\w+', text))


def variants(entry, field):
    return {normalize(entry[key]) for key in (field, 'alias') if key in entry}


def pattern(terms):
    return re.compile(r'(?<!\w)(?:' + '|'.join(map(re.escape, sorted(terms, key=len, reverse=True))) + r')(?!\w)')


NAMES = {s: aid for aid, a in AGENTS.items() for s in variants(a, 'name')}
NAME = pattern(NAMES)
SYSTEM = pattern({normalize(a['system']) for a in AGENTS.values()})
TITLES = {s: (i, len(CHAINS[root])) for root, i, m in STAGES.values()
          for s in variants(m, 'title')}


def identity(mid, aid=None, method='manual'):
    root, stage, mission = STAGES[mid]
    label = f"{mission['title']} · ID {mid}"
    result = dict(missionId=mid, root=root, stage=stage, total=len(CHAINS[root]),
                  title=mission['title'], method=method, build=BUILD)
    if aid is not None:
        a = AGENTS[aid]
        if a['root'] != root:
            raise ValueError('The selected agent does not offer this mission.')
        result.update(agentId=aid, agent=a['name'], system=a['system'], career=a['career'])
        label += f" · {a['name']} ({a['system']})"
    result['label'] = f'{label} · {method}'
    return result


def identify(events):
    agents, systems, titles, stages = set(), set(), set(), set()
    for e in events:
        if e.get('source') != 'OCR' or not e.get('frame'):
            continue
        text = normalize(e['text'])
        systems.update(SYSTEM.findall(text))
        if e.get('kind') not in ('offer', 'dialog', 'goals'):
            continue
        # The station roster can show several agents. History rows can mention
        # previous missions, so require a complete heading in a mission panel.
        names = {NAMES[s] for s in NAME.findall(text)}
        if len(names) == 1:
            agents.update(names)
        for part in e['text'].split('|'):
            title = normalize(part)
            if title in TITLES:
                titles.add(title)
                stages.add(TITLES[title])
    if len(agents) != 1:
        return None, ui('Show one career agent name in the mission window.', 'Покажите имя одного карьерного агента в окне задания.')
    aid = agents.pop()
    a = AGENTS[aid]
    if normalize(a['system']) not in systems:
        return None, ui('The agent’s home system was not confirmed.', 'Не удалось подтвердить систему агента.')
    if len(stages) != 1 or not titles:
        return None, ui('Show one full mission title and its stage number.', 'Покажите полный заголовок одного задания с номером этапа.')
    stage, total = stages.pop()
    chain = CHAINS[a['root']]
    if total != len(chain) or not 1 <= stage <= total:
        return None, ui('The stage number does not fit the agent’s chain.', 'Номер этапа не соответствует цепочке агента.')
    m = chain[stage - 1]
    if not titles.issubset(variants(m, 'title')):
        return None, ui('The title and agent chain disagree.', 'Заголовок не соответствует цепочке агента.')
    return identity(m['id'], aid, 'automatic'), None


def catalog_path():
    if option('RECORDER_MISSIONS'):
        return Path(option('RECORDER_MISSIONS'))
    if option('RECORDER_EDEN_ROOT'):
        root = Path(option('RECORDER_EDEN_ROOT'))
        for relative in ('content/Agents', 'src/Eden.World/Agents', 'Agents', ''):
            path = root / relative / CATALOG
            if path.is_file():
                return path
        return root / 'content/Agents' / CATALOG
    return None


def definition(match):
    if not match:
        return None, 'unmapped'
    path = catalog_path()
    if path is None:
        return None, ui('No Eden catalog configured. Identification only.', 'Каталог Eden не настроен. Доступно только определение задания.')
    try:
        catalog = json.loads(path.read_text(encoding='utf-8-sig'))
        if catalog.get('build', BUILD) != BUILD:
            return None, 'Catalog build mismatch. Comparison skipped.'
        mid = match['missionId']
        m, = [r for r in catalog['missions'] if r['missionId'] == mid]
        root, stage, _ = STAGES[mid]
        chain = CHAINS[root]
        links = m['chain']
        expected = {a['id'] for a in AGENTS.values() if a['root'] == root}
        if (set(m['fixedAgentIds']) != expected or links['rootMissionId'] != root
                or links['previousMissionId'] != (chain[stage-2]['id'] if stage > 1 else 0)
                or links['nextMissionId'] != (chain[stage]['id'] if stage < len(chain) else 0)):
            return None, 'Catalog chain mismatch. Comparison skipped.'
        return m, 'available'
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None, 'Catalog unavailable or incompatible. Check the file and mission ID.'


def choose():
    def pick(title, items, describe):
        print(title)
        for i, item in enumerate(items, 1):
            print(f'  {i:2}  {describe(item)}')
        while True:
            value = input(ui('Number (Enter to cancel): ', 'Номер (Enter для отмены): ')).strip()
            if not value:
                raise SystemExit(ui('Selection cancelled.', 'Выбор отменён.'))
            if value.isdecimal() and 1 <= int(value) <= len(items):
                return items[int(value)-1]
            print(ui('Choose a number from the list.', 'Укажите номер из списка.'))

    system = pick(ui('Career system', 'Система'), sorted({a['system'] for a in AGENTS.values()}), str)
    agents = sorted((a for a in AGENTS.values() if a['system'] == system), key=lambda a: a['career'])
    agent = pick(ui('Career agent', 'Карьерный агент'), agents, lambda a: f"{a['career']} · {a['name']}")
    mission = pick(ui('Mission','Миссия'), CHAINS[agent['root']], lambda m: f"{m['title']} · {m['id']}")
    return identity(mission['id'], agent['id'])
