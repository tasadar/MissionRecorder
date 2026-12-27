from pathlib import Path
import log_status as l
paths={1:Path('LogLite.exe'),2:Path('local/exefile.exe'),3:Path('live/exefile.exe')}
l.CLIENTS={'Eden':paths[2],'TQ':paths[3]}
listen=[(2,0,3273,0,0,1)]
local=listen+[(5,1,3273,1,8030,1),(5,1,8030,1,3273,2)]
both=local+[(5,1,3273,1,8031,1),(5,1,8031,1,3273,3)]
assert l.classify([],paths.get)=='none'
assert l.classify(listen,paths.get)=='waiting'
assert l.classify(local,paths.get)=='waiting'
assert l.classify(local,paths.get,3)=='waiting'
assert l.classify(both,paths.get,3)=='connected'
assert l.classify(both,paths.get,4)=='waiting'
assert l.classify(both,paths.get)=='connected'
assert l.classify(listen,{1:Path('other.exe')}.get)=='busy'
print('LogLite checks OK')
from unittest.mock import patch
assert l.classify(local,paths.get,source='Eden')=='connected'
assert l.classify(both,paths.get,2,'TQ')=='waiting'
assert l.classify(both,paths.get,3,'Eden')=='waiting'
assert l.classify(both,{**paths,3:Path('other/exefile.exe')}.get)=='waiting'
with patch.object(l.subprocess,'Popen') as launch,patch.object(l,'check') as check,patch.object(Path,'is_file',return_value=True):
    for status in ('waiting','connected','starting','busy','unknown'):
        check.return_value=status
        l.ensure_logger()
    launch.assert_not_called()
    check.return_value='none'
    assert l.ensure_logger() is None
    launch.assert_called_once()
    assert Path(launch.call_args.args[0][0]).name=='LogLite.exe'
    launch.side_effect=OSError()
    assert l.ensure_logger()
print('OK: startup and per-client connections')
