from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from PIL import Image
from calibrate import labels, write
from insights import overview
from warp import measurements, windows, first_reading, report

STOP = 'StopWarpIndication  autopilot = 0'
GATE = 'Acceleration Gate activated to 123'

class WarpTests(unittest.TestCase):
    def test_boundaries(self):
        markers = [(1, STOP), (1.5, GATE), (12, STOP), (25, STOP+' Destination: Station'),
                   (30, GATE), (32, 'Adding ballpark'), (35, STOP)]
        arrivals = windows(markers, [999, 1000, 1499, 1500, 11999, 12001, 12500,
                                     13000, 13500, 25001, 37001])
        self.assertEqual([(a['kind'],a['frames']) for a in arrivals],
                         [('siteCandidate',[1000,1499]), ('gate',[12001,12500,13000]),
                          ('siteCandidate',[])])
        self.assertEqual(windows([(1,GATE)], [1200]), [])

    def test_overview(self):
        def word(x,y,text):
            return dict(x=x,y=y,text=text)
        words = [word(30,100,'Distance'),word(150,100,'Name')]
        scanner = [word(20,300,'Name'),word(100,300,'Type'),word(200,300,'Distance')]
        self.assertEqual(labels(scanner+[word(10,10,'Overview')]+words)[1],100)
        layout = dict(box=[0,0],grid=[0,120,20,36,5],headers=dict(distance=30,name=150),headerY=100)
        for i,(dist,name) in enumerate([('1.2 AU','Planet'),('2 а.е.','Star'),('0 m','Gate'),
                                       ('3,5 km','Drone'),('4 км','Drone')]):
            y = 136+i*36
            words.extend([word(30,y,dist),word(150,y,name)])
        stamp = datetime.fromtimestamp(100010,timezone.utc).isoformat()
        panel = dict(time=stamp,source='OCR',kind='overview',tab='General',profile='General',
                     segment=1,crop='panel.png',frame='frames/100010200.jpg')
        with TemporaryDirectory() as tmp:
            d=Path(tmp)
            (d/'frames').mkdir()
            Image.new('RGB',(300,320)).save(d/panel['frame'])
            write(d/'panel.png.en-US.json',words)
            objs=overview(d,[panel],layout,'en-US')
        events=[dict(time=stamp,source='LogLite',text=STOP,kind='space'),panel]
        a=measurements(events,objs,[],[100009900,100010100,100010200,100010300])
        first=first_reading(a[0])
        self.assertEqual(first['delayMs'],200)
        self.assertEqual([o['rangeM'] for o in first['objects']],[0,3500,4000])
        lines='\n'.join(report(a,lambda e:e.get('frame','')))
        self.assertIn('Drone · 3500, 4000 m',lines)
        self.assertNotIn('Planet',lines)
        self.assertNotIn('Star',lines)

if __name__=='__main__':
    unittest.main()
