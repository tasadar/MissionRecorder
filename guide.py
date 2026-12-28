"""Capture guidance only. No inputs sent to the game."""
from datetime import datetime
import json,re,subprocess,tempfile
from pathlib import Path
from PIL import ImageOps

STEPS=[
    ('notifications','Show notifications','Open your recent EVE notifications.'),
    ('before','Show starting standings','Open your standings history.'),
    ('offer','Show the mission offer','Show the agent name, system, full mission title, and rewards.'),
    ('flight','Complete the mission','Click Done after you turn in the mission.'),
    ('after','Show final standings','Reopen your standings history after turn-in.'),
    ('finish','Click Stop','')]
def standings_header(words):
    # Notifications can mention standings changes. Look for the actual table.
    for date in words:
        if date['text'].casefold() not in ('date','дата'):continue
        h=max(1,date.get('h',14))
        row=[w for w in words if 0<w['x']-date['x']<32*h and abs(w['y']-date['y'])<=h*.6]
        fields=[w['text'].casefold() for w in sorted(row,key=lambda w:w['x'])]
        if fields[:2] in (['change','reason'],['изменение','причина']):return True
    return False

def empty_standings(words):
    # A new pilot sees a message below and to the right of the Standings tab.
    # OCR can return "No" after the rest of the line, so read by position.
    tabs=[w for w in words if w['text'].casefold()=='standings']
    for start in words:
        if start['text'].casefold()!='no':continue
        x,y,h=start['x'],start['y'],max(1,start.get('h',14))
        if not any(0<x-tab['x']<60*h and 2*h<y-tab['y']<30*h for tab in tabs):continue
        row=[w for w in words if 0<w['x']-x<20*h and abs(w['y']-y)<=h*.6]
        fields=[w['text'].casefold() for w in sorted(row,key=lambda w:w['x'])]
        if fields[:3]==['standing','changes','from']:return True
    return False

def evidence(words):
    text=' '.join(b['text'] for b in words)
    flags=set()
    for key,pattern in [

        ('standing',r'\b(?:standings|отношения|стендинг)\b'),
        ('rewards',r'\b(?:rewards|granted items|награда|награды|вознаграждение)\b'),
        ('objectives',r'\b(?:objectives|mission briefing|accept|цели|принять|описание задания)\b'),
        ('agent',r'(?:request mission|запросить задание)'),
        ('done',r'(?:mission completed|задание выполнено|задание завершено)')]:
        if re.search(pattern,text,re.I):flags.add(key)
    if 'standing' in flags and (standings_header(words) or empty_standings(words)):flags.add('history')
    # A hover label also contains the word 'notifications'. Require a history title
    # or a standalone heading accompanied by dated entries in the same column.
    for w in words:
        if not re.fullmatch(r'notification[s]?|история|уведомления|оповещения|нотификации',w['text'],re.I):continue
        x,y=w.get('x',0),w.get('y',0)
        nearby=[b for b in words if abs(b.get('x',0)-x)<410]
        heading=' '.join(b['text'] for b in sorted(nearby,key=lambda b:b.get('x',0)) if abs(b.get('y',0)-y)<12)
        items=' '.join(b['text'] for b in nearby if 12<b.get('y',0)-y<590)
        if re.search(r'notification history|история (?:уведомлений|оповещений)',heading,re.I):
            flags.add('notifications')
        elif re.fullmatch(r'notifications|уведомления|оповещения|нотификации',heading.strip(),re.I) and re.search(r'\b(?:ago|назад|today|сегодня)\b',items,re.I):
            flags.add('notifications')
    return flags

def covered(rect,size,words=()):
    x,y,r,b=rect;W,H=size
    def crosses(l,t,right,bottom):
        return x<right and r>l and y<bottom and b>t
    if not crosses(0,0,W,H):return False
    # Always reserve the tracker, central dialogs, ship HUD and right-hand overview.
    zones=[(.01,.04,.143,.52),(.25,.20,.775,.82),(.31,.82,.71,1),(.72,0,1,.77),(.78,.77,1,1)]
    if any(crosses(l*W,t*H,rr*W,bb*H) for l,t,rr,bb in zones):return True
    for v in words:
        xx,yy=v['x'],v['y']
        if re.fullmatch(r'overview|обзор',v['text'],re.I) and crosses(xx-45,yy-40,xx+W*.26,yy+H*.5):return True
        if re.fullmatch(r'notifications|уведомления|standings|objectives|награды|rewards',v['text'],re.I) and crosses(xx-60,yy-45,xx+W*.18,yy+H*.23):return True
    return False

def scan(im,rect,lang='en-US'):
    # Do not let prompts in the overlay satisfy their own OCR checks.
    im=im.convert('L')
    im.paste(0,rect)
    with tempfile.TemporaryDirectory(prefix='eden-guide-') as tmp:
        path=Path(tmp)/'frame.png'
        ImageOps.invert(im.point(lambda v:min(255,v*1.7))).save(path,compress_level=1)
        subprocess.run(['powershell.exe','-NoProfile','-ExecutionPolicy','RemoteSigned','-File',
                        str(Path(__file__).with_name('words.ps1')),tmp,lang],
                       creationflags=subprocess.CREATE_NO_WINDOW,timeout=12,check=True,
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        words=json.loads(Path(str(path)+'.'+lang+'.json').read_text(encoding='utf-8-sig'))
    return evidence(words),covered(rect,im.size,words)

class Guide:
    def __init__(self):
        self.pos=0
        self.entries=[]
        self.clear_seen=False
    @property
    def key(self):return STEPS[self.pos][0]
    def advance(self,stamp,why):
        if self.pos==len(STEPS)-1:return
        self.entries.append(dict(stage=self.key,stamp=stamp,via=why))
        self.pos+=1
    def check(self,flags,stamp):
        key=self.key
        if key=='flight':
            if 'agent' not in flags and 'done' not in flags:self.clear_seen=True
            # A completed entry in an old standing history is not proof of turn-in.
            if self.clear_seen and 'agent' in flags and 'rewards' not in flags:
                self.advance(stamp,'ocr-agent')
        elif ((key=='notifications' and 'notifications' in flags)
              or (key in ('before','after') and {'standing','history'}<=flags)
              or (key=='offer' and {'rewards','objectives'}<=flags)):
            self.advance(stamp,'ocr')

def check_export(path,cap):
    try:
        if path.stat().st_mtime<cap['start']:return False
        with path.open(encoding='utf-8-sig',errors='replace') as stream:
            for line in stream:
                row=line.split('\t',7)
                if len(row)<8 or row[2]!=str(cap['pid']):continue
                try:t=datetime.fromisoformat(row[1]).timestamp()
                except (ValueError,OSError):continue
                if cap['start']-1<=t<=cap['end']+1:return True
    except OSError:pass
    return False
