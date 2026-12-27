"""One persistent job per recording. No OCR work runs on the capture thread."""
import argparse, json, os, re, subprocess, sys, tempfile, time
from datetime import datetime
from pathlib import Path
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
    day=datetime.fromtimestamp(read(folder/'capture.json')['start']).strftime('%d.%m.%Y')
    run=folder.name
    name=run if state=='ready' else f'\x60{run}\x60'
    label=identity['label'] if identity else 'Требуется сверка'
    links=[('analysis.json','Ошибка')] if state=='failed' else [
        ('overview.md','Сводка'),('report.html','Отчёт'),('summary.json','JSON')]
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

def finish(folder,source,index_only=False):
    ensure_index(folder.parents[1])
    if index_only:
        if read(folder/'summary.json')['run'] != folder.name:
            raise ValueError('Cached run differs')
    else:
        import insights
        insights.main(folder,0)
    publish(folder,None,'review',source)
    return 'review',None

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
    cmd=['pwsh','-NoProfile','-NonInteractive','-File',str(BASE/'Analyze.ps1'),
         '-Run',folder.name,'-Lang',job['lang'],'-EventsOnly']
    if job['reportsOnly']:cmd.append('-ReportsOnly')
    if job['manualLayout']:cmd.append('-ManualLayout')
    if not job.get('indexOnly'):
        subprocess.run(cmd,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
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
                try:publish(folder,None,'failed',source_info(folder)['clientSource'])
                except (OSError,ValueError,KeyError,StopIteration):pass

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--run')
    ap.add_argument('--lang',choices=['en-US','ru'])
    ap.add_argument('--reports-only',action='store_true')
    ap.add_argument('--index-only',action='store_true')
    ap.add_argument('--manual-layout',action='store_true')
    args=ap.parse_args()
    if args.run:
        if not re.fullmatch('[a-zA-Z0-9_-]+',args.run):ap.error('Invalid run')
        d=BASE/'Samples'/args.run
        if not (d/'capture.json').exists():ap.error('No capture')
        enqueue(d,args.lang or read(d/'capture.json').get('language','en-US'),args.reports_only,args.manual_layout,args.index_only)
    else:drain(BASE)
