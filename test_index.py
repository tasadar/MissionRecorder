"""Index retries, recovery after interruption and isolation of unverifiable attempts."""
import tempfile, json
from pathlib import Path
from unittest.mock import patch
import os
os.environ['RECORDER_UI']='en'
import postprocess as q

with tempfile.TemporaryDirectory() as tmp:
    base=Path(tmp)
    index=base/'INDEX.md'
    index.write_text('| Run | Mission | Reports |\n|---|---|---|\n',encoding='utf8')
    folders=[]
    for i in range(2):
        folder=base/'Samples'/f'TQ-{i+7:03}'
        folders.append(folder)
        folder.mkdir(parents=True)
        q.atomic(folder/'capture.json',json.dumps({'start':1}))
        q.mark(folder,{'queued':i},'running' if i else 'queued')
    def process(d,job):
        if d==folders[0]:raise ValueError('incomplete')
        q.mark(d,job,'review')
        q.publish(d,None,'review','TQ')
    with patch.object(q,'BASE',base),patch.object(q,'process',process):
        q.drain(base)
    assert [q.read(d/'analysis.json')['state'] for d in folders]==['failed','review']
    assert not list(q.pending(base))
    text=index.read_text(encoding='utf8')
    assert text.count('<!-- recorder:auto -->')==2 and '| TQ-' not in text
    q.publish(folders[0],{'label':'Test'},'ready','TQ')
    text=index.read_text(encoding='utf8')
    assert text.count('<!-- recorder:auto -->')==2 and '| TQ-007 ' in text
    manual=text.replace('<!-- recorder:auto -->','manual')
    index.write_text(manual,encoding='utf8')
    q.publish(folders[0],None,'failed','TQ')
    assert index.read_text(encoding='utf8')==manual
print('OK: recovered pending run, failed job isolated, provisional rows excluded, no duplicate, manual notes preserved')
