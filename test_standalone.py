"""Build standalone reports without a Server checkout or private recordings."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json, subprocess, sys
from PIL import Image
import os
os.environ['RECORDER_UI']='en'
import postprocess as q

with TemporaryDirectory() as tmp:
    base = Path(tmp) / 'Recorder'
    run = base / 'Samples' / 'TQ-001'
    run.mkdir(parents=True)
    (run / 'frames').mkdir()
    Image.new('RGB', (32, 32)).save(run / 'frames' / '1000.jpg')
    for name, value in {
        'capture': {'start': 1, 'end': 2},
        'panels-index': {'language': 'en-US', 'folder': 'panels'},
        'layout': dict(box=[0,0], grid=[0,0,10,10,1], headers={}, matched=0, sampled=0),
    }.items():
        (run / (name + '.json')).write_text(json.dumps(value))
    subprocess.run([sys.executable, '-B', '-X', 'utf8', q.BASE / 'analyze.py', run], check=True)
    with patch.object(q, 'BASE', base):
        assert q.finish(run, 'TQ') == ('review', None)
        assert q.finish(run, 'TQ', True) == ('review', None)
    index = (base / 'INDEX.md').read_text(encoding='utf8')
    assert index.count('<!-- recorder:auto -->') == 1
    assert 'Review needed' in index
    report = (run / 'report.html').read_text(encoding='utf8')
    assert all(text in report for text in ('Mission timeline', 'Mission summary', 'Watch recording'))
    player = (run / 'play.html').read_text(encoding='utf8')
    assert all(text in player for text in ('Playback', 'Play', 'Pause', 'Timeline'))
    assert 'Standings and rewards' in (run / 'overview.md').read_text(encoding='utf8')
    assert q.read(run / 'summary.json')['derived']['comparison']['status'] == 'unmapped'
    print('OK standalone reports and index')
