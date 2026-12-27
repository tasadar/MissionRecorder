import ctypes as C, time, sys, json, os, shutil, re
from ctypes import wintypes as W
from pathlib import Path
from settings import LOCAL, ui
if __name__ == '__main__' and len(sys.argv)>5 and sys.argv[5] in ('en','ru'):
    os.environ['RECORDER_UI']=sys.argv[5]
from client_source import CLIENTS,PREFIX,LABEL,named_source
import log_status, postprocess
import tkinter as tk
from PIL import ImageGrab,ImageStat
u=C.windll.user32
u.SetProcessDPIAware()
u.GetForegroundWindow.restype=W.HWND
from concurrent.futures import ThreadPoolExecutor
from guide import Guide,STEPS,scan,covered,check_export
pool=ThreadPoolExecutor(max_workers=1)
source='TQ'
launch_error=None
state='idle'
tick_id=None
worker=None

def reset_capture():
    global guide,worker,last_scan,last_stamp,ocr_error,blocked,extra_block,paused,last_status
    global n,client,previous,check_job,ambiguous_logs
    ambiguous_logs=False
    if worker:worker.cancel()
    guide=Guide()
    worker=last_stamp=extra_block=last_status=client=previous=check_job=None
    last_scan=n=0
    ocr_error=blocked=False
    paused=True
    tick.info={}

def next_path(path):
    match=re.search(r'[0-9]+$',path.name)
    prefix=path.name[:match.start()] if match else path.name+'-'
    digits=match[0] if match else '000'
    number=int(digits)+1
    while True:
        candidate=path.with_name(prefix+str(number).zfill(len(digits)))
        if not candidate.exists():return candidate
        number+=1

def show_source():
    text=LABEL[source]+' · '+out.name
    root.title(text)
    logger.configure(text=text,fg='#8edbd7')

def switch_source():
    global source,out,frames
    if state!='idle':return
    source='Eden' if source=='TQ' else 'TQ'
    out=next_path(out.with_name(PREFIX[source]+'-000'))
    frames=out/'frames'
    show_source()
    refresh_logger(schedule=False)

def check_logs():
    global ambiguous_logs
    try:
        games=[pid for pid,path in log_status.processes().items() if path.name.lower()=='exefile.exe']
        if len(games)>1 or (client and games!=[client]):ambiguous_logs=True
    except OSError:ambiguous_logs=True

def arm_next():
    global state,out,frames,client
    old_pid=client
    out=next_path(out)
    frames=out/'frames'
    reset_capture()
    client=old_pid
    state='armed'
    show_source()
    button.config(text=ui('Stop', 'Стоп'),command=stop,bg='#b34446')
    display(ui('Return to ', 'Вернитесь в ')+LABEL[source],ui('Show notifications for the next mission, or close this window to finish.', 'Для следующей миссии покажите уведомления. Если закончили, закройте окно.'))
    tick()

def active():
    h=u.GetForegroundWindow()
    pid=W.DWORD()
    u.GetWindowThreadProcessId(h,C.byref(pid))
    if log_status.path_for(pid.value)!=CLIENTS[source]:return
    r=W.RECT()
    p=W.POINT()
    if not u.GetClientRect(h,C.byref(r)) or not u.ClientToScreen(h,C.byref(p)) or r.right<640 or r.bottom<400:return
    return h,pid.value,(p.x,p.y,p.x+r.right,p.y+r.bottom)
def overlay_rect(box):
    # Include the frame and title bar, not just Tk's client area.
    rect=W.RECT()
    handle=u.GetAncestor(root.winfo_id(),2)
    if not u.GetWindowRect(handle,C.byref(rect)):raise OSError(ui('Could not locate the recorder panel', 'Нет координат панели'))
    return (rect.left-box[0],rect.top-box[1],rect.right-box[0],rect.bottom-box[1])

def display(title,body,action=None,command=None):
    if state=='idle' and len(CLIENTS)==2:
        action='→ Eden' if source=='TQ' else '→ TQ'
        command=switch_source
    if heading.get()!=title:heading.set(title)
    if detail.get()!=body:detail.set(body)
    if action:
        if other['text']!=action:
            other.configure(text=action,command=command)
        other.grid()
    else:other.grid_remove()

def refresh_logger(schedule=True):
    if schedule:root.after(2500,refresh_logger)
    if state=='record':
        check_logs()
        if client:
            connected=log_status.check(client,source)=='connected'
            logger.configure(text=LABEL[source]+' · '+out.name+('' if connected else ui(' · LogLite disconnected', ' · Нет связи с LogLite')),
                             fg='#8edbd7' if connected else '#ffce80')
        return
    if state!='idle':return
    show_source()
    result=log_status.check(source=source)
    title,body=log_status.MESSAGES[result]
    if shutil.disk_usage(out.parent).free<3*1024**3:
        display(ui('Free up disk space', 'Освободите место'),ui('Recording requires at least 3 GiB of free space.', 'Для записи нужно не менее 3 ГиБ.'))
    elif result=='connected':
        display(ui('Click Start while docked', 'Нажмите «Старт» на станции'),'')
    elif result=='waiting':
        display(ui('LogLite is open', 'LogLite открыт'),ui('Waiting for ', 'Ожидаю подключения ')+LABEL[source]+ui(' to connect. Restart the client if it is already open.', '. Если игра уже открыта, перезапустите клиент.'))
    else:
        display(title,launch_error if result=='none' and launch_error else body)

def save_guide():
    (out/'guide.json').write_text(json.dumps(dict(stage=guide.key,checks=guide.entries),
                                          ensure_ascii=False,indent=2),encoding='utf8')
def advance():
    if state=='record' and not blocked and n:
        guide.advance(last_stamp,'user')
        save_guide()
        show_step()
def show_step():
    if paused:
        display(ui('Return to ', 'Вернитесь в ')+LABEL[source],ui('Click the game window to resume recording.', 'Щёлкните в окне игры, чтобы продолжить запись.'))
        return
    if blocked:
        display(ui('Move the recorder panel', 'Переместите окно'),ui('Drag the title bar to an empty area at the top or to another monitor.', 'Перетащите за заголовок в свободное место сверху или на другой монитор.'))
        return
    key,title,body=STEPS[guide.pos]
    if ocr_error:body=ui('OCR unavailable. Check this step manually.', 'OCR недоступен. Проверьте вручную.')
    display(title,body,ui('Done', 'Сдано') if key=='flight' else (ui('Next', 'Далее') if key!='finish' else None),advance)

def start():
    global state,begin
    if state!='idle':return
    try:out.mkdir()
    except FileExistsError:
        display(ui('Recording folder already exists', 'Папка уже занята'),ui('Start a recording with a different name.', 'Запустите запись с новым именем.'));return
    reset_capture()
    frames.mkdir()
    state='record'; begin=time.time()
    button.config(text=ui('Stop', 'Стоп'),command=stop,bg='#b34446')
    display(ui('Return to ', 'Вернитесь в ')+LABEL[source],ui('Checking the panel position.', 'Проверю расположение панели.'))
    tick()

def process_frame(im,box,t):
    global n,worker,last_scan,submitted,blocked,last_stamp,ocr_error,extra_block
    last_stamp=int(t*1000)
    rect=overlay_rect(box)
    # Save the visible original, including any occlusion; mask the recorder in OCR only.
    im.save(frames/f'{last_stamp}.jpg',quality=91,subsampling=0)
    n+=1
    if worker and worker.done():
        oldrect,step,stamp=submitted
        try:
            flags,obstructed=worker.result()
            ocr_error=False
            if oldrect==rect and step==guide.pos:
                extra_block=rect if obstructed else None
                if not obstructed:
                    guide.check(flags,stamp)
                    if step!=guide.pos:save_guide()
        except Exception:
            ocr_error=True
        worker=None
    blocked=covered(rect,im.size) or extra_block==rect
    if not worker and t-last_scan>=2.5 and not covered(rect,im.size) and guide.key!='finish':
        last_scan=t
        submitted=rect,guide.pos,last_stamp
        worker=pool.submit(scan,im,rect,lang)
    show_step()


def tick():
    global client,paused,extra_block,last_status,state,begin,tick_id,out,frames
    tick_id=None
    if state not in ('record','armed'):return
    t=time.time()
    if shutil.disk_usage(out.parent).free<3*1024**3 or (state=='record' and t-begin>3600):
        stop()
        return
    try:
        a=active()
        captured=False
        if a and client in (None,a[1]):
            im=ImageGrab.grab(bbox=a[2],all_screens=True)
            if u.GetForegroundWindow()==a[0]:
                if state=='armed':
                    while True:
                        try:
                            out.mkdir()
                            break
                        except FileExistsError:
                            out=next_path(out)
                            show_source()
                    frames=out/'frames'
                    frames.mkdir()
                    begin=t
                    state='record'
                first=not n
                client=a[1]
                if first:check_logs()
                if paused:extra_block=None
                paused=False
                captured=True
                process_frame(im,a[2],t)
        if state=='armed':
            tick_id=root.after(500,tick)
            return
        if not captured:
            paused=True
            show_step()
        status.set(ui(f'● {n} frames', f'● {n} кадров') if captured else '')
        stage='focus' if paused else ('move' if blocked else guide.key)
        if stage!=last_status or (captured and n%20==0):
            if captured:tick.info=dict(dimensions=im.size,brightness=ImageStat.Stat(im.convert('L')).mean[0])
            (out/'status.json').write_text(json.dumps(dict(clientSource=source,run=out.name,pid=client,count=n,time=t,stage=stage,**getattr(tick,'info',{}))))
            last_status=stage
    except Exception as e:
        display(ui('Recording error', 'Ошибка записи'),type(e).__name__)
    tick_id=root.after(max(10,round(500-(time.time()-t)*1000)),tick)

def copy_path():
    root.clipboard_clear()
    root.clipboard_append(str(out/'loglite.txt'))
    display(ui('Paste the path into LogLite', 'Вставьте путь в LogLite'),ui('File → Export as text… → Ctrl+V → Save', 'File → Export as text… → Ctrl+V → Сохранить'),ui('Copy path', 'Путь'),copy_path)

def export_stage(stage):
    (out/'status.json').write_text(json.dumps(dict(clientSource=source,run=out.name,pid=client,count=n,time=time.time(),stage=stage,
        **getattr(tick,'info',{}))))

def submit_analysis():
    try:
        postprocess.enqueue(out,lang)
    except (OSError,ValueError) as exc:
        status.set(ui('Queue error · ', 'Сбой очереди · ')+type(exc).__name__)

def close_panel():
    if state=='record':
        stop()
        return
    if state=='export' and (out/'loglite.txt').is_file():submit_analysis()
    root.destroy()

def wait_export():
    global previous,check_job
    path=out/'loglite.txt'
    try:
        st=path.stat()
        current=(st.st_size,st.st_mtime_ns)
    except OSError:current=None
    if check_job and check_job.done():
        if check_job.result() and current==previous:
            export_stage('done' if (out/'gamelog.txt').exists() else 'missing-gamelog')
            status.set(out.name+(' ✓' if (out/'gamelog.txt').exists() else ui(' no GameLog', ' без Gamelog')))
            submit_analysis()
            arm_next()
            return
        check_job=None
        display(ui('Check the export', 'Проверьте экспорт'),ui('Export this session from LogLite as a text file.', 'Нужен текстовый LogLite этого сеанса.'),ui('Copy path', 'Путь'),copy_path)
    if current and current==previous and not check_job:
        check_job=pool.submit(check_export,path,cap)
    previous=current
    root.after(1600,wait_export)

def stop():
    global state,cap,previous,check_job,tick_id
    if state not in ('record','armed'):return
    if tick_id is not None:
        root.after_cancel(tick_id)
        tick_id=None
    if not n:
        if state=='record':
            # Only remove empty directories reserved by this attempt.
            try:
                frames.rmdir()
                out.rmdir()
            except OSError:pass
        state='idle'
        button.config(text=ui('Start', 'Старт'),command=start,bg='#206960')
        status.set(ui('Ready', 'До старта'))
        display(ui('Recording stopped', 'Запись остановлена'),ui('Click Start for a new mission.', 'Нажмите «Старт» для новой миссии.'));return
    state='export'
    show_source()
    end=time.time()
    check_logs()
    cap=dict(start=begin,end=end,pid=client,frames=n,clientSource=source,
             run=out.name,language=lang,ambiguousGamelog=ambiguous_logs)
    if LOCAL.get('saveClientPath') and out.parent.parent == Path(__file__).resolve().parent:
        cap['clientPath']=str(CLIENTS[source])
    save_guide()
    logs=[]
    for f in docs.glob('*.txt'):
        try:st=f.stat()
        except OSError:continue
        if st.st_mtime>=begin and st.st_size>200:logs.append(f)
    if len(logs)==1 and not ambiguous_logs:
        try:shutil.copyfile(logs[0],out/'gamelog.txt')
        except OSError:pass
    (out/'capture.json').write_text(json.dumps(cap))
    button.config(text=ui('Close', 'Закрыть'),command=close_panel,bg='#206960')
    status.set('Gamelog ✓' if (out/'gamelog.txt').exists() else ui('No GameLog', 'Нет Gamelog'))
    display(ui('Export the LogLite log', 'Сохраните LogLite'),ui('Click Copy path. In LogLite, choose File → Export as text… and paste the path into the file name field.', 'File → Export as text… Нажмите «Путь» и вставьте в имя файла.'),ui('Copy path', 'Путь'),copy_path)
    export_stage('export')
    previous=check_job=None
    wait_export()

if __name__=='__main__':
    out=Path(sys.argv[1]).resolve()
    frames=out/'frames'
    out.parent.mkdir(parents=True,exist_ok=True)
    source='Eden' if 'Local' in sys.argv[4:] or ('TQ' not in sys.argv[4:] and named_source(out.name)=='Eden') else 'TQ'
    if named_source(out.name) not in ('unknown',source):raise ValueError('Run/client mismatch')
    if source not in CLIENTS:
        raise SystemExit('Configure the selected client before recording.')
    launch_error=log_status.ensure_logger()
    try:postprocess.resume()
    except OSError:pass
    docs=Path(sys.argv[2])/'EVE'/'logs'/'Gamelogs'
    lang=sys.argv[3] if len(sys.argv)>3 else 'en-US'
    reset_capture()
    root=tk.Tk()
    root.attributes('-topmost',True)
    root.resizable(False,False)
    root.configure(bg='#16212d')
    heading=tk.StringVar()
    detail=tk.StringVar()
    status=tk.StringVar(value=ui('Ready', 'До старта'))
    import tkinter.font as tkfont
    font=tkfont.Font(family='Segoe UI',size=9)
    width=max(380,min(root.winfo_screenwidth()-60,font.measure('0'*47)))
    def message_label(variable,face,color,row):
        label=tk.Label(root,textvariable=variable,font=face,wraplength=width-36,justify='left',
                       bg='#16212d',fg=color,anchor='w')
        label.grid(row=row,column=0,columnspan=3,padx=14,pady=(8 if row==0 else 3,2),sticky='ew')
        return label
    header=message_label(heading,('Segoe UI',10,'bold'),'white',0)
    body_label=message_label(detail,font,'#bad0dd',1)
    logger=tk.Label(root,font=('Segoe UI',8),bg='#16212d',anchor='w')
    logger.grid(row=2,column=0,columnspan=3,padx=14,pady=(2,4),sticky='ew')
    tk.Label(root,textvariable=status,font=('Segoe UI',8),bg='#16212d',fg='#8edbd7',anchor='w').grid(row=3,column=0,padx=12,sticky='w')
    root.rowconfigure(1,minsize=font.metrics('linespace')*2+10)
    opts=dict(width=10,pady=1,bd=0,fg='white',font=('Segoe UI',9),cursor='hand2')
    other=tk.Button(root,bg='#334759',**opts)
    other.grid(row=3,column=1,padx=3,pady=5)
    button=tk.Button(root,text=ui('Start', 'Старт'),command=start,bg='#206960',**opts)
    button.grid(row=3,column=2,padx=7,pady=5)
    root.columnconfigure(0,weight=1,minsize=width-2*(font.measure('0'*10)+28))
    root.columnconfigure(1,minsize=84)
    root.columnconfigure(2,minsize=90)
    root.minsize(width,1)
    show_source()
    refresh_logger()
    root.update_idletasks()
    root.geometry(f'+{max(0,(root.winfo_screenwidth()-root.winfo_width())//2)}+25')
    root.protocol('WM_DELETE_WINDOW',close_panel)
    root.mainloop()
    pool.shutdown(wait=False,cancel_futures=True)
