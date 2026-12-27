"""Read local Windows connection ownership without opening a socket."""
import ctypes as C
from ctypes import wintypes as W
from pathlib import Path
from settings import ui
from socket import ntohs
import struct, os, subprocess
from client_source import CLIENTS

kernel=C.windll.kernel32
kernel.OpenProcess.restype=W.HANDLE
kernel.QueryFullProcessImageNameW.argtypes=[W.HANDLE,W.DWORD,W.LPWSTR,C.POINTER(W.DWORD)]
kernel.CloseHandle.argtypes=[W.HANDLE]

def path_for(pid):
    h=kernel.OpenProcess(0x1000,False,pid)
    if not h:return None
    try:
        buf=C.create_unicode_buffer(32768)
        size=W.DWORD(len(buf))
        if kernel.QueryFullProcessImageNameW(h,0,buf,C.byref(size)):return Path(buf.value)
    finally:kernel.CloseHandle(h)

def processes():
    ids=(W.DWORD*8192)()
    used=W.DWORD()
    if not kernel.K32EnumProcesses(ids,C.sizeof(ids),C.byref(used)):raise C.WinError()
    return {pid:p for pid in ids[:used.value//4] if (p:=path_for(pid)) and p.name.lower() in ('exefile.exe','loglite.exe')}

def ensure_logger():
    # A running LogLite may still be starting and have no listening socket yet.
    try:
        if check()!='none':return
        path=Path(os.environ['LOCALAPPDATA'])/'eve-online'/'LogLite.exe'
        if not path.is_file():return ui('LogLite was not found. Open it from the official launcher.', 'LogLite не найден. Откройте его через официальный лаунчер.')
        subprocess.Popen([str(path)],cwd=path.parent)
    except (OSError,KeyError):
        return ui('Could not start LogLite. Open it manually.', 'Не удалось запустить LogLite. Откройте его вручную.')


def tcp_rows():
    # IPv4 TCP_TABLE_OWNER_PID_ALL. Only retain rows related to the local LogLite port.
    size=W.DWORD(16384)
    for _ in range(4):
        buf=C.create_string_buffer(size.value)
        rc=C.windll.iphlpapi.GetExtendedTcpTable(buf,C.byref(size),False,2,5,0)
        if rc==122:continue
        if rc:raise C.WinError(rc)
        for i in range(struct.unpack_from('<I',buf)[0]):
            state,ip,port,peer,remote,pid=struct.unpack_from('<6I',buf,4+i*24)
            port,remote=ntohs(port&65535),ntohs(remote&65535)
            if 3273 in (port,remote):yield state,ip,port,peer,remote,pid
        return
    raise OSError('TCP table changed')

def classify(rows,lookup,client=None,source='TQ'):
    owners={r[5] for r in rows if r[2]==3273 and r[0] in (2,5)}
    loggers={pid for pid in owners if (p:=lookup(pid)) and p.name.lower()=='loglite.exe'}
    if not loggers:return 'busy' if owners else 'none'
    pairs={(peer,rport,addr,lport) for state,addr,lport,peer,rport,pid in rows
           if state==5 and pid in loggers and lport==3273}
    for state,addr,lport,peer,rport,pid in rows:
        if state==5 and (addr,lport,peer,rport) in pairs:
            if source in CLIENTS and client in (None,pid) and lookup(pid)==CLIENTS[source]:return 'connected'
    return 'waiting' if any(r[0]==2 and r[5] in loggers for r in rows) else 'starting'

def check(client=None,source='TQ'):
    try:
        result=classify(list(tcp_rows()),path_for,client,source)
        if result!='none':return result
        if any(p.name.lower()=='loglite.exe' for p in processes().values()):return 'starting'
        return 'none'
    except OSError:return 'unknown'

MESSAGES={
 'connected':(ui('LogLite connected', 'LogLite подключён'),ui('While docked, click Start and return to the game.', 'На станции нажмите «Старт» и вернитесь в игру.')),
 'waiting':(ui('LogLite is open', 'LogLite открыт'),ui('Waiting for the selected client to connect.', 'Ожидаю подключения выбранного клиента.')),
 'starting':(ui('LogLite is starting', 'LogLite запущен'),ui('Waiting for LogLite to be ready.', 'Ожидаю готовности LogLite.')),
 'busy':(ui('LogLite port in use', 'Порт LogLite занят'),ui('Check which application is using port 3273.', 'Проверьте, какое приложение использует порт 3273.')),
 'none':(ui('LogLite not found', 'LogLite не найден'),ui('Open LogLite from the official launcher.', 'Откройте LogLite через официальный лаунчер.')),
 'unknown':(ui('Connection check unavailable', 'Проверка недоступна'),ui('Check the LogLite connection manually.', 'Проверьте подключение LogLite вручную.'))}
