"""Exercise privacy defaults and ZIP round trip without any private recordings."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from unittest.mock import patch

import share
import record

with TemporaryDirectory() as root:
    run = Path(root)/'TQ-001'
    run.mkdir()

    def put(name, value):
        (run/(name+'.json')).write_text(json.dumps(value), encoding='utf8')

    def rejected():
        try:
            share.build(run)
        except ValueError:
            return
        raise AssertionError('Expected an unavailable recording')

    secret = 'PRIVATE'
    stamp = '2026-01-01T00:00:02.500+00:00'
    row = dict(time=stamp, text=secret, frame=secret, crop=secret)
    put('capture',dict(start=1767225600,clientSource='TQ',pid=91371,clientPath=secret))
    put('analysis',dict(state='running'))
    rejected()
    put('analysis',dict(state='ready'))
    put('events',[dict(row,kind='combat',source='GameLog',actor=secret,direction='from',outcome='hit',amount='1,002'),
                  dict(row,kind='combat',source='GameLog',counterpart=secret,layer='armor',hp='10',effect='remoteRepair'),
                  dict(row,kind='objective',text='Destroy 1/2'),dict(row,kind='objective'),
                  dict(row,kind='General',source='LogLite',text='Acceleration Gate activated '+secret),
                  dict(row,kind='dialog',source='OCR',text='Mission title | '+secret)])
    put('movement',dict(objects=[dict(row,red=True,type=secret,name=secret,rangeM=4000,track=1,segment=2)],
                        pilot=[dict(row,mps=400)]))
    summary = dict(run=run.name,clientSource='TQ',identity=dict(title='Mission title',agent=secret,
                   candidateIds=[100,101,secret]),derived=dict(trackerWaves=[dict(row,added=3)]),
                   measured=dict(loot=[dict(row,ship=secret,items=[dict(label=secret,quantity=2)])],
                                 rewards=dict(offerEvidence=[dict(row,raw=secret,iskInReadingOrder=[42,secret],
                   items=[dict(name=secret,qty=3)])],credits=[dict(row,isk=98765)]),
                   standings=dict(snapshots=[dict(row,values={'Agent':'1.0'})],
                                  displayChanges=[dict(entity='Agent',before=1,after=1.1,displayDelta=0.1)],
                                  history=[dict(row,entity='Agent',reason='Mission Completed - Test',change='+0.1')])),
                   hypotheses=[dict(row,nearby=[row])])
    put('summary',summary)
    full = share.build(run)
    assert full['privacy']['personalDataFiltered'] is False
    assert secret in full['missionText']['dialog'] and secret in full['labels'].values()
    assert full['mission']['title']=='Mission title'
    assert full['observations']['snapshot-1']['values']['Agent']=='1.0'
    assert full['observations']['credit-1']['isk']==98765
    assert full['observations']['history-1']['reason']=='Mission Completed - Test'
    data = share.build(run,True)
    assert data['privacy']['personalDataFiltered'] is True
    assert data['privacy']['hiddenNames']==1 and data['privacy']['omittedSnapshots']==0
    assert data['privacy']['omittedTextFields']==3
    assert data['timeline']==full['timeline']
    assert data['observations']['credit-1']['isk']==98765
    assert data['observations']['history-1']['change']==0.1
    assert data['observations']==full['observations']
    assert data['observations']['history-1']['entity']=='Agent'
    assert data['observations']['standing-1']['entity']=='Agent'
    text = share.preview(data)
    for forbidden in (secret,'2026-01','91371','Mission title','TQ-001','frame','crop'):
        assert forbidden not in text, forbidden
    rows = json.loads(text)['timeline']
    assert all(e['ms']==2500 for e in rows)
    assert rows[0]['amount']==1002 and rows[1]['hp']==10
    assert rows[0]['actor']==rows[1]['counterpart']
    assert {e['kind'] for e in rows} == {'combat','objective','gateActivated','trackerWave',
                                         'hostileIcon','pilot','offer','possibleTrigger','wreckLoot'}
    reviewed = share.preview(full)
    assert share.preview(share.build(run))==reviewed
    path = Path(root)/'test.zip'
    share.save(path,reviewed)
    try:
        share.save(path,text)
        raise AssertionError('Overwrote an existing file')
    except FileExistsError:
        pass
    with ZipFile(path) as archive:
        assert archive.namelist()==['mission.json']
        assert archive.read('mission.json').decode()==reviewed
    put('summary',dict(summary,clientSource='Eden'))
    rejected()
    put('summary',dict(summary,identity=None))
    put('analysis',dict(state='review'))
    assert share.build(run)['analysis']=='review'

    with patch.object(share,'window') as dialog, patch.object(record,'tick') as tick, \
            patch.object(record,'out',run,create=True), patch.object(record,'root',create=True) as panel:
        record.state='record'
        record.export_recording()
        dialog.assert_not_called()
        record.state='armed'
        record.tick_id=12
        record.export_recording()
        panel.after_cancel.assert_called_once_with(12)
        dialog.assert_called_once_with(panel,run.parent)
        tick.assert_called_once()
print('OK: automatic export, privacy filter, reviewed ZIP, recording isolation and capture resume')
