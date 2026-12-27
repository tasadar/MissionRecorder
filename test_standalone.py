"""Build standalone reports without a Server checkout or private recordings."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
import postprocess as q

with TemporaryDirectory() as tmp:
    base = Path(tmp) / 'Recorder'
    run = base / 'Samples' / 'TQ-001'
    run.mkdir(parents=True)
    (run / 'report.html').write_text('<html><body></body></html>')
    for name, value in {
        'capture': {'start': 1},
        'events': [],
        'panels-index': {'language': 'en-US'},
        'layout': dict(box=[0,0], grid=[0,0,10,10,1], headers={}, matched=0, sampled=0),
    }.items():
        (run / (name + '.json')).write_text(json.dumps(value))
    with patch.object(q, 'BASE', base):
        assert q.finish(run, 'TQ') == ('review', None)
        assert q.finish(run, 'TQ', True) == ('review', None)
    index = (base / 'INDEX.md').read_text(encoding='utf8')
    assert index.count('<!-- recorder:auto -->') == 1
    assert (run / 'overview.md').exists()
    assert q.read(run / 'summary.json')['derived']['comparison']['status'] == 'unmapped'
    print('OK standalone reports and index')
