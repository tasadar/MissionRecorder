"""Local mission export. Build new records, never copy input files or raw events."""
from datetime import datetime
import json
import math
from pathlib import Path
import re
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

import mission_match as missions
from client_source import named_source

BASE = Path(__file__).resolve().parent


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def numbers(row, fields):
    return {k: row[k] for k in fields.split()
            if type(row.get(k)) in (int, float) and math.isfinite(row[k])}


def amount(value):
    text = str(value)
    if re.fullmatch(r'[\d,.]+', text) and re.search(r'\d', text):
        return int(re.sub(r'\D', '', text))


def build(folder, filter_personal=False):
    status = folder/'analysis.json'
    job = read(status) if status.exists() else {}
    state = job['state'] if status.exists() else 'legacy'
    if state not in ('ready', 'review', 'legacy'):
        raise ValueError('Analysis is not complete')
    cap = read(folder/'capture.json')
    s = read(folder/'summary.json')
    sources = {v for v in (cap.get('clientSource'), s.get('clientSource'), named_source(folder.name))
               if v not in (None, 'unknown')}
    if (any(doc.get('run', folder.name) != folder.name for doc in (s,cap,job))
            or len(sources) > 1 or sources - {'TQ', 'Eden'}):
        raise ValueError('Conflicting recording information')
    events = read(folder/'events.json')
    movement = read(folder/'movement.json')
    measured = s['measured']
    ident = s.get('identity') or {}
    mission = numbers(ident, 'build missionId agentId level stage total root')
    if state == 'legacy' and not ident:
        mission.update(numbers(s['derived'].get('comparison',{}), 'missionId'))
    mission['candidateIds'] = [v for v in ident.get('candidateIds', []) if type(v) is int]
    privacy = dict(personalDataFiltered=filter_personal,
                   notice=('Personal data filter applied. Unknown names are pseudonyms. Free text and standing snapshots omitted.'
                           if filter_personal else 'Unfiltered. OCR and names may contain personal information.'),
                   hiddenNames=0, omittedTextFields=0, omittedSnapshots=0)
    data = dict(format='mission-observations-v2', privacy=privacy, client=next(iter(sources), 'unknown'),
                analysis=state, mission=mission, labels={}, observations={}, timeline=[],
                evidenceStatus='Unverified observations. OCR errors and unrelated transactions are possible.',
                limitations=['Times are milliseconds from capture start. Ranges are relative to the pilot.',
                             'Overview tracks are provisional within each segment. Icons do not prove kills.',
                             'Offers are OCR observations in reading order. Credits and standings may be unrelated.',
                             'Nearby events are possible triggers only.'])
    known = set(read(BASE/'career-types.json').values()) | set(read(BASE/'career-rewards.json').values())
    names = {}

    def label(value):
        if not isinstance(value, str) or not value.strip():
            return None
        if value in known:
            return value
        if value not in names:
            key = f'entity-{len(names)+1}'
            names[value] = key
            if filter_personal:
                privacy['hiddenNames'] += 1
            else:
                data['labels'][key] = value
        return names[value]

    mid = mission.get('missionId')
    aid = mission.get('agentId')
    if mid in missions.STAGES:
        mission['title'] = missions.STAGES[mid][2]['title']
    if aid in missions.AGENTS:
        agent = missions.AGENTS[aid]
        mission.update(agent=agent['name'], system=agent['system'])
    for key in ('title', 'agent', 'system'):
        if key not in mission and isinstance(ident.get(key), str):
            if filter_personal:
                privacy['omittedTextFields'] += 1
            else:
                mission[key] = ident[key]

    def elapsed(row):
        return round((datetime.fromisoformat(row['time']).timestamp() - cap['start'])*1000)

    def emit(row, kind, **values):
        data['timeline'].append(dict(ms=elapsed(row), kind=kind, **{k:v for k,v in values.items() if v is not None}))

    for row in events:
        kind = row.get('kind')
        text = row.get('text', '')
        if kind == 'combat' and row.get('source') == 'GameLog':
            fields = {}
            for key, allowed in [('direction', ('to','from')), ('outcome', ('hit','miss')),
                                 ('effect', ('remoteRepair','warpDisruptionAttempt')),
                                 ('repairDirection', ('to','from')), ('layer', ('armor','shield'))]:
                if row.get(key) in allowed:
                    fields[key] = row[key]
            for key in ('actor','target','counterpart','module'):
                if key in row:
                    fields[key] = label(row[key])
            emit(row, 'combat', amount=amount(row.get('amount')), hp=amount(row.get('hp')), **fields)
        elif kind == 'objective' and re.fullmatch(
                r'Fit to Ship|Travel to Site|Activate Gate|Destroy(?: \d+/\d+)?|Complete Mission|Return to Agent|'
                r'Approach|Talk to Agent|Acquire|Retrieve|Deliver|Use Gate|Eliminate|Kill|Activate Module', text):
            emit(row, kind, action=text)
        elif kind in ('gap','view','icons','baseline') and row.get('source') == 'Overview':
            emit(row, kind, **numbers(row,'segment count'))
        elif row.get('source') == 'LogLite':
            for prefix, action in [('Acceleration Gate activated','gateActivated'),
                                   ('StopWarpIndication','warpEnded'), ('Docking ','docking')]:
                if text.startswith(prefix):
                    emit(row, action)
                    break
    for row in s['derived'].get('trackerWaves', []):
        emit(row, 'trackerWave', **numbers(row,'added remaining total'))
    for row in s.get('hypotheses', []):
        emit(row, 'possibleTrigger', nearbyMs=[elapsed(n) for n in row.get('nearby', [])])
    for row in movement['pilot']:
        emit(row, 'pilot', **numbers(row,'mps'))
    for row in movement['objects']:
        if row.get('red') is True:
            emit(row, 'hostileIcon', type=label(row.get('type')), name=label(row.get('name')),
                 **numbers(row,'track segment rangeM'))
    for row in measured.get('loot', []):
        items = [dict(item=label(item.get('label')), **numbers(item,'quantity')) for item in row.get('items', [])]
        emit(row, 'wreckLoot', ship=label(row.get('ship')), items=items,
             review=bool(row.get('review')), **numbers(row,'stacks'))
    rewards = measured.get('rewards', {})
    for row in rewards.get('offerEvidence', []):
        items = [dict(item=label(i.get('name')), **numbers(i,'qty')) for i in row.get('items', [])]
        isk = [v for v in row.get('iskInReadingOrder', []) if type(v) is int]
        if isk or items:
            emit(row, 'offer', items=items, iskInReadingOrder=isk)
    for row in rewards.get('bounty', []):
        emit(row, 'bounty', **numbers(row,'isk'))
    data['timeline'].sort(key=lambda e:e['ms'])
    observations = data['observations']
    for i, row in enumerate(rewards.get('credits', [])):
        if type(row.get('isk')) is int:
            observations[f'credit-{i+1}'] = dict(isk=row['isk'], ms=elapsed(row))
    standings = measured.get('standings', {})
    for i, row in enumerate(standings.get('history', [])):
        value = str(row.get('change')).replace(',', '.')
        if re.fullmatch(r'[+-]?\d+\.\d+', value):
            reason = next((r for r in ('Mission Completed','Ship Kill') if r in row.get('reason','')), 'other')
            if row.get('reason') and row['reason'] != reason:
                if filter_personal:
                    privacy['omittedTextFields'] += 1
                else:
                    reason = row['reason']
            observations[f'history-{i+1}'] = dict(entity=label(row.get('entity')), change=float(value),
                                                   reason=reason, ms=elapsed(row))
    for i, row in enumerate(standings.get('displayChanges', [])):
        if row.get('displayDelta'):
            observations[f'standing-{i+1}'] = dict(entity=label(row.get('entity')), **numbers(row,'before after displayDelta'))
    snapshots = standings.get('snapshots', [])
    if filter_personal:
        privacy['omittedSnapshots'] = len(snapshots)
    else:
        for i, row in enumerate(snapshots):
            observations[f'snapshot-{i+1}'] = dict(ms=elapsed(row), values=row.get('values', {}))

    # Prefer the longest matching panel for each kind to avoid repeated OCR frames.
    title = (ident.get('title') or mission.get('title','')).split(' (')[0].casefold()
    panels = {}
    for row in events:
        kind = row.get('kind')
        text = row.get('text','')
        if (row.get('source') == 'OCR' and kind in ('dialog','offer','goals')
                and title and title in text.casefold() and len(text)>len(panels.get(kind,''))):
            panels[kind] = text
    if filter_personal:
        privacy['omittedTextFields'] += len(panels)
    else:
        data['missionText'] = panels
    return data


def preview(data):
    return json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)


def save(path, text):
    # Exclusive creation protects existing reports. Use a fixed timestamp and member name.
    with Path(path).open('xb') as stream:
        try:
            with ZipFile(stream, 'w') as archive:
                archive.writestr(ZipInfo('mission.json'), text.encode('utf8'), compress_type=ZIP_DEFLATED)
        except Exception:
            stream.close()
            Path(path).unlink(missing_ok=True)
            raise


def window(parent=None, samples=BASE/'Samples'):
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox
    from tkinter.scrolledtext import ScrolledText

    win = tk.Toplevel(parent) if parent else tk.Tk()
    win.title('Export for mission development')
    win.geometry('860x640')
    win.minsize(630, 480)
    if parent:
        win.transient(parent)
        win.grab_set()
    main = ttk.Frame(win, padding=14)
    main.pack(fill='both', expand=True)
    top = ttk.Frame(main)
    top.pack(fill='x')
    ttk.Label(top, text='Recording').pack(side='left')
    picker = ttk.Combobox(top, state='readonly', width=24)
    picker.pack(side='left', padx=8)
    info = tk.StringVar()
    ttk.Label(main, textvariable=info,wraplength=600).pack(anchor='w', pady=8)
    filtered = tk.BooleanVar(win,False)
    warning = tk.StringVar()
    ttk.Checkbutton(main,text='Filter personal data',variable=filtered,
                    command=lambda: load()).pack(anchor='w')
    ttk.Label(main,textvariable=warning,wraplength=600).pack(anchor='w',pady=6)
    output = ScrolledText(main, wrap='word',state='disabled')
    output.pack(fill='both',expand=True,pady=6)
    bottom = ttk.Frame(main)
    bottom.pack(fill='x')
    ttk.Label(bottom,text='Preview of mission.json · local ZIP only · no automatic upload').pack(side='left')
    current = {}

    def load(event=None):
        current.clear()
        action.configure(state='disabled')
        output.configure(state='normal')
        output.delete('1.0','end')
        output.configure(state='disabled')
        warning.set('Filter on. Unrecognized names, free text and standing snapshots are hidden. '
                    'Amounts and standing changes remain visible.' if filtered.get() else
                    'Filter off. Names, OCR text, payments and standings may contain private information. '
                    'Check the preview before sharing.')
        if not picker.get():
            info.set('No recordings found. Refresh after recording.')
            return
        try:
            folder = samples/picker.get()
            status = folder/'analysis.json'
            if status.exists() and read(status)['state'] in ('queued','running'):
                info.set('Analysis in progress. Click Refresh when it finishes.')
                return
            data = build(folder,filtered.get())
            text = preview(data)
            output.configure(state='normal')
            output.insert('1.0',text)
            output.configure(state='disabled')
            output.yview_moveto(0)
            current.update(data=data,text=text)
            info.set(f"{data['client']} · {data['analysis']} · {len(data['timeline'])} observations · "
                     + data['mission'].get('title','Mission '+str(data['mission'].get('missionId') or 'unknown')))
            action.configure(state='normal')
        except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError):
            info.set('Report unavailable. Refresh after analysis or check the recording files.')

    def refresh():
        runs = sorted(samples.glob('*/capture.json'),key=lambda f:f.stat().st_mtime,reverse=True)
        values = [f.parent.name for f in runs]
        picker.configure(values=values)
        if picker.get() not in values:
            picker.set(values[0] if values else '')
        load()

    def write():
        data = current['data']
        mission = data['mission']
        suffix = mission.get('missionId') or 'observations'
        path = filedialog.asksaveasfilename(parent=win,defaultextension='.zip',filetypes=[('ZIP','*.zip')],
                    initialfile=f"{data['client']}_Mission_{suffix}.zip",confirmoverwrite=False)
        if not path:
            return
        try:
            save(path,current['text'])
        except FileExistsError:
            messagebox.showwarning('File exists','Choose a new file name.',parent=win)
        except OSError:
            messagebox.showerror('Save failed','Check folder permissions and free space.',parent=win)
        else:
            messagebox.showinfo('ZIP saved',f'Saved locally to {path}\nNothing was uploaded.',parent=win)
            win.destroy()

    refresh_button = ttk.Button(top,text='Refresh',command=refresh)
    refresh_button.pack(side='left')
    action = ttk.Button(bottom,text='Save ZIP…',command=write)
    action.pack(side='right')
    picker.bind('<<ComboboxSelected>>',load)
    refresh()
    if parent:
        parent.wait_window(win)
    else:
        win.mainloop()


if __name__ == '__main__':
    window()
