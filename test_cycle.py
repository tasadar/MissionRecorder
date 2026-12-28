"""Exercise the real capture/export state machine without a desktop or game."""
import json, tempfile, time
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock
from PIL import Image
import record as r
from guide import Guide, STEPS, evidence

def standings_words(labels):
    return [dict(text=text,x=x,y=100,h=14) for text,x in zip(labels.split(),(10,300,440,530))]

def empty_standings():
    # OCR may return the first word of the message last.
    return [dict(text=text,x=x,y=y,h=h) for text,x,y,h in (
        ('Standings',40,20,14),('standing',490,201,23),('changes',575,200,22),
        ('from',652,200,17),('No',460,202,17))]

for step in ('before','after'):
    guide=Guide()
    guide.pos=next(i for i,s in enumerate(STEPS) if s[0]==step)
    for labels in ('Standings changed','Standings Mission Completed','Standings Change Reason'):
        guide.check(evidence(standings_words(labels)),1)
        assert guide.key==step
    words=standings_words('Standings Date Change Reason')
    words[-1]['y']+=40
    guide.check(evidence(words),2)
    assert guide.key==step
    words[-1]['y']=100
    guide.check(evidence(words),3)
    assert guide.key!=step

    guide=Guide()
    guide.pos=next(i for i,s in enumerate(STEPS) if s[0]==step)
    words=empty_standings()
    guide.check(evidence(words[1:]),4)
    guide.check(evidence(words[:-1]),5)
    guide.check(evidence([dict(w,y=300) if w['text']=='changes' else w for w in words]),6)
    guide.check(evidence([dict(words[0],y=400),*words[1:]]),7)
    assert guide.key==step
    guide.check(evidence(words),8)
    assert guide.key==('offer' if step=='before' else 'finish')
assert 'history' in evidence(standings_words('Отношения Дата Изменение Причина'))

def export(path,pid):
    stamp=datetime.fromtimestamp(r.begin).isoformat()
    path.write_text(f"1\t{stamp}\t{pid}\ta\tb\tc\td\te\n",encoding="utf8")
    r.wait_export()
    r.wait_export()
    r.check_job.result(timeout=3)
    r.wait_export()

with tempfile.TemporaryDirectory() as tmp:
    base=Path(tmp)
    r.CLIENTS['TQ']=base/'exefile.exe'
    queued=[]
    r.postprocess.enqueue=lambda d,lang:queued.append((d,lang))
    r.root=r.button=r.status=r.logger=MagicMock()
    r.display=MagicMock()
    r.log_status.processes=lambda:{42:r.CLIENTS[r.source]}
    r.lang='en-US'
    r.docs=base/'docs'
    r.docs.mkdir()
    r.out=base/'TQ-009'
    (base/'TQ-010').mkdir()
    r.frames=r.out/'frames'
    r.active=lambda:(1,42,(0,0,1000,700))
    r.u=MagicMock()
    r.u.GetForegroundWindow.return_value=1
    r.overlay_rect=lambda box:(-800,0,-500,200)
    r.ImageGrab.grab=lambda **kwargs:Image.new('RGB',(1000,700))
    r.scan=lambda *args:(set(),False)
    r.start()
    assert r.n==1 and r.client==42
    r.guide.pos=5
    first=r.out
    (r.docs/'test.txt').write_text('x'*300)
    r.stop()
    assert r.state=='export' and (first/'gamelog.txt').exists()
    r.active=lambda:None
    assert 'clientPath' not in json.loads((first/'capture.json').read_text())
    export(first/'loglite.txt',43)
    assert r.state=='export' and r.out==first and not queued
    export(first/'loglite.txt',42)
    assert r.state=='armed' and not r.out.exists() and r.out.name=='TQ-011'
    assert r.guide.pos==0 and not r.guide.entries and r.worker is None and not r.n
    old={p:p.read_bytes() for p in first.rglob('*') if p.is_file()}
    r.active=lambda:(1,99,(0,0,1000,700))
    r.tick()
    assert r.state=='armed' and not r.out.exists()
    r.out.mkdir() # another run reserved the number while waiting
    r.active=lambda:(1,42,(0,0,1000,700))
    r.tick()
    second=r.out
    assert second.name=='TQ-012' and r.n==1 and r.guide.key=='notifications'
    r.stop()
    assert json.loads((second/'capture.json').read_text())['start']>=json.loads((first/'capture.json').read_text())['end']
    r.active=lambda:None
    export(second/'loglite.txt',42)
    assert r.state=='armed' and json.loads((second/'status.json').read_text())['stage']=='missing-gamelog'
    r.stop()
    assert r.state=='idle' and not r.out.exists()
    assert all(p.read_bytes()==v for p,v in old.items())
    assert queued==[(first,'en-US'),(second,'en-US')]
    assert r.next_path(base/'Custom').name=='Custom-001'
    print('OK: 2 cycles, export PID, client isolation, guide reset, name collisions, missing Gamelog, no empty run')
