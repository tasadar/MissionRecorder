"""One persistent job per recording. No OCR work runs on the capture thread."""
import argparse, json, os, re, subprocess, sys, tempfile, time
from datetime import datetime
from pathlib import Path
from settings import LOCAL, option
from client_source import source_info,LABEL

BASE=Path(__file__).resolve().parent
def ensure_index(base):
    try:
        with (base/'INDEX.md').open('x',encoding='utf8') as f:
            f.write("# Mission Recorder\n\n| Run | Mission | Reports |\n|---|---|---|\n")
    except FileExistsError:
        pass

PENDING=('queued','running')

def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))

def atomic(path,text):
    with tempfile.NamedTemporaryFile('w',encoding='utf8',newline='',dir=path.parent,delete=False) as f:
        f.write(text)
    try:os.replace(f.name,path)
    finally:Path(f.name).unlink(missing_ok=True)

def mark(folder,job,state,**extra):
    job.update(state=state,updated=datetime.now().astimezone().isoformat(timespec='seconds'),**extra)
    atomic(folder/'analysis.json',json.dumps(job,ensure_ascii=False,indent=2))

def pending(base):
    for p in (base/'Samples').glob('*/analysis.json'):
        try:
            if read(p).get('state') in PENDING:yield p.parent
        except (ValueError,OSError):continue

def launch():
    # Keep processing after the Tk window is closed, with no inherited console or pipes.
    subprocess.Popen([str(Path(sys.executable).with_name('python.exe')),'-B','-X','utf8',str(Path(__file__).resolve())],
        cwd=BASE,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW|subprocess.BELOW_NORMAL_PRIORITY_CLASS)

def resume():
    if next(pending(BASE),None):launch()

def enqueue(folder,lang,reports=False,manual=False,index_only=False):
    if folder.parent!=BASE/'Samples' or not re.fullmatch('[a-zA-Z0-9_-]+',folder.name):
        raise ValueError('Invalid sample path')
    path=folder/'analysis.json'
    if path.exists() and read(path)['state'] in PENDING:
        launch()
        return
    mark(folder,dict(run=folder.name,lang=lang,reportsOnly=reports,manualLayout=manual,indexOnly=index_only,queued=time.time()),'queued')
    launch()

def index_entry(folder,identity,state,source):
    day=datetime.fromtimestamp(read(folder/'capture.json')['start']).strftime('%Y-%m-%d')
    run=folder.name
    name=run if state=='ready' else f'\x60{run}\x60'
    label=identity['label'] if identity else 'Review needed'
    links=[('analysis.json','Error')] if state=='failed' else [
        ('overview.md','Summary'),('report.html','Report'),('summary.json','JSON')]
    if LOCAL.get('localReports') and (folder/'agent.json').is_file():
        links.insert(0,('agent.json','Brief'))
    links=[pair for pair in links if (folder/pair[0]).exists()]
    data=' · '.join(f'[{text}](Samples/{run}/{file})' for file,text in links)
    return f'| {name} · {day} · {LABEL[source]} | {label} | {data} | <!-- recorder:auto -->'

def publish(folder,identity,state,source):
    path=folder.parents[1]/'INDEX.md'
    ensure_index(path.parent)
    raw=path.read_bytes()
    lines=raw.decode('utf8').splitlines(keepends=True)
    pattern=re.compile(r'^\|\s*\x60?'+re.escape(folder.name)+r'\x60?(?=\s|\|)')
    found=[i for i,line in enumerate(lines) if pattern.match(line)]
    if len(found)>1:raise ValueError('Duplicate run in INDEX.md')
    if found and '<!-- recorder:auto -->' not in lines[found[0]]:return
    line=index_entry(folder,identity,state,source)+('\r\n' if b'\r\n' in raw else '\n')
    if found:lines[found[0]]=line
    else:
        header=next(i for i,s in enumerate(lines) if s.startswith('|---'))
        lines.insert(header+1,line)
    if path.read_bytes()!=raw:raise RuntimeError('INDEX.md changed during update')
    atomic(path,''.join(lines))

def finish(folder,source,index_only=False,selection=None,auto=False):
    import mission_match as missions
    if index_only:
        summary=read(folder/'summary.json')
        if summary['run'] != folder.name:
            raise ValueError('Cached run differs')
        identity=summary.get('identity')
    else:
        import insights
        override=folder/'selection.json'
        identity=selection
        if not auto and not selection and override.exists():
            saved=read(override)
            identity=missions.identity(saved['missionId'],saved.get('agentId'))
        reason=None
        if not identity:
            identity,reason=missions.identify(read(folder/'events.json'))
        insights.main(folder,identity,reason)
        if selection:
            atomic(override,json.dumps(selection,ensure_ascii=False))
        elif auto:
            override.unlink(missing_ok=True)
    state='ready' if identity else 'review'
    if LOCAL.get('localReports') and folder.parents[1] == Path(__file__).resolve().parent:
        from local_reports import prepare
        state,identity=prepare(folder,source,state,identity,index_only)
    elif not index_only and identity and identity.get('category')=='regular':
        import regular_audit
        regular_audit.build(folder,read(folder/'summary.json'),identity)
    publish(folder,identity,state,source)
    return state,identity


def manual_report(folder,args):
    import mission_match as missions
    if not (folder/'events.json').exists():
        raise SystemExit('Analyze the recording before selecting a mission.')
    selection=None
    if args.choose:
        selection=missions.choose()
    elif args.mission:
        if args.mission not in missions.STAGES:
            raise SystemExit('Unknown career mission ID.')
        selection=missions.identity(args.mission)
    job_file=folder/'analysis.json'
    job=read(job_file) if job_file.exists() else {}
    if job.get('state') in PENDING:
        raise SystemExit('Wait for background analysis to finish.')
    source=source_info(folder)['clientSource']
    state,identity=finish(folder,source,selection=selection,auto=args.auto)
    mark(folder,job,state,run=folder.name,stage='indexed',clientSource=source,identity=identity,error=None)
    summary=read(folder/'summary.json')
    print(identity['label'] if identity else 'Review needed. '+summary['reviewReason'])
    status=summary['derived']['comparison'].get('status')
    if identity and status:print(status)


def process(folder,job):
    from guide import check_export
    cap=read(folder/'capture.json')
    source=source_info(folder)['clientSource']
    if source=='unknown' or cap.get('run',folder.name)!=folder.name:raise ValueError('Source mismatch')
    log=folder/'loglite.txt'
    for _ in range(60):
        st=log.stat()
        time.sleep(1)
        if log.stat().st_mtime_ns==st.st_mtime_ns and log.stat().st_size==st.st_size:break
    else:raise TimeoutError('LogLite still writing')
    if not check_export(log,cap):raise ValueError('LogLite PID or time mismatch')
    mark(folder,job,'running',clientSource=source,worker=os.getpid(),stage='events')
    cmd=[option('RECORDER_PWSH') or 'pwsh','-NoProfile','-NonInteractive','-File',str(BASE/'Analyze.ps1'),
         '-Run',folder.name,'-Lang',job['lang'],'-EventsOnly']
    if job['reportsOnly']:cmd.append('-ReportsOnly')
    if job['manualLayout']:cmd.append('-ManualLayout')
    if not job.get('indexOnly'):
        with (folder/'analysis.log').open('ab') as log:
            subprocess.run(cmd,check=True,stdout=subprocess.DEVNULL,stderr=log,
                           creationflags=subprocess.CREATE_NO_WINDOW|subprocess.BELOW_NORMAL_PRIORITY_CLASS)
    mark(folder,job,'running',stage='reports')
    state,identity=finish(folder,source,job.get('indexOnly',False))
    mark(folder,job,state,stage='indexed',identity=identity)

def drain(base):
    import msvcrt
    with (base/'Samples'/'.analysis.lock').open('a+b') as lock:
        lock.seek(0)
        while True:
            try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1);break
            except OSError:time.sleep(1)
        for folder in sorted(pending(base),key=lambda d:read(d/'analysis.json')['queued']):
            job=read(folder/'analysis.json')
            try:
                if folder.parent!=BASE/'Samples' or not re.fullmatch('[a-zA-Z0-9_-]+',folder.name):
                    raise ValueError('Invalid sample path')
                process(folder,job)
            except Exception as exc:
                mark(folder,job,'failed',error=type(exc).__name__)
                if LOCAL.get('localReports'):
                    from local_reports import record_error
                    record_error(folder,exc)
                try:publish(folder,None,'failed',source_info(folder)['clientSource'])
                except (OSError,ValueError,KeyError,StopIteration):pass

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--run')
    ap.add_argument('--lang',choices=['en-US','ru'])
    ap.add_argument('--reports-only',action='store_true')
    ap.add_argument('--index-only',action='store_true')
    ap.add_argument('--manual-layout',action='store_true')
    ap.add_argument('--report',action='store_true')
    choice=ap.add_mutually_exclusive_group()
    choice.add_argument('--choose',action='store_true')
    choice.add_argument('--mission',type=int)
    choice.add_argument('--auto',action='store_true')
    args=ap.parse_args()
    if args.run:
        if not re.fullmatch('[a-zA-Z0-9_-]+',args.run):ap.error('Invalid run')
        d=BASE/'Samples'/args.run
        if not (d/'capture.json').exists():ap.error('No capture')
        if args.report:
            manual_report(d,args)
            sys.exit(0)
        enqueue(d,args.lang or read(d/'capture.json').get('language','en-US'),args.reports_only,args.manual_layout,args.index_only)
    else:drain(BASE)
