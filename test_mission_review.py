"""Synthetic regular mission captures, pairing, privacy and scene checks."""
from datetime import datetime,timezone
from pathlib import Path
import json
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from mission_evidence import card,failures,tracking
from mission_scene import groups,identify,measure,scene
from regular_audit import baseline,build,compatible,read
from postprocess import finish


PAIR=['Test Fighter','Test Battery']


def row(t,**values):
    return dict(time=datetime.fromtimestamp(t,timezone.utc).isoformat(),frame=f'frames/{t*1000}.jpg',**values)


class Safety(unittest.TestCase):
    def test_tracker(self):
        for text,expected in [('Other','hidden'),('Demo','collapsed'),('Demo | Encounter','empty'),
                              ('Demo | Encounter | view details','obscured'),
                              ('Demo | Destroy all enemies','destroyAll')]:
            self.assertEqual(card(text,'Demo')[0],expected)
        readings=[row(i,source='OCR',kind='goals',text='Demo | '+t)
                  for i,t in enumerate(['Complete Mission | Dock','Complete Mission | Start Conversation','Encounter'])]
        data=tracking(readings,'Demo',[])
        self.assertEqual(data['navigation'][1]['disappeared'],['Dock'])
        self.assertEqual(data['steps'][1]['confidence'],'single')
        self.assertEqual(data['steps'][1]['before']['frame'],readings[1]['frame'])

    def test_multiline(self):
        def message(t,pid):
            return ('1\t'+row(t)['time']+f'\t{pid}\tA\tB\tC\tD\tEXCEPTION #1\n'
                    'secret/path/missionUI.py(83) Draw\nprivate = SENSITIVE\n'
                    "Formatted exception info: AttributeError: 'NoneType' object has no attribute 'itemID'\n")
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)
            for enc in ['utf-8-sig','utf-16']:
                (f/'loglite.txt').write_text(message(1,2)+message(9,4)+message(10,2)+message(11,2)+message(30,2),encoding=enc)
                hits=failures(f,dict(pid=2,start=8,end=20),[],[row(10,kind='empty')])
                self.assertEqual(len(hits),1)
                self.assertEqual(hits[0]['count'],2)
                self.assertEqual(hits[0]['area'],'mission')
                self.assertEqual(hits[0]['events'][0]['nearby']['kind'],'empty')
                self.assertNotRegex(json.dumps(hits),'secret|SENSITIVE|NoneType')

    def test_range_reliability(self):
        self.assertIsNone(identify('Test Fighter Wreck',PAIR))
        self.assertIsNone(identify('Test Fighter',['Test Fighter 1','Test Fighter 2']))
        p,q=[row(t,span=t,rangesM=dict(zip(PAIR,[3000,5000]))) for t in (1,2)]
        self.assertIsNone(measure(PAIR,[p,q],{})['closePass'])
        q['span']=1
        self.assertEqual(measure(PAIR,[p,q],{})['closePass']['relation'],'near')
        objects=[row(t,segment=1,tab='General',name=a,rangeM=5000,red=True,track=j)
                 for t in (1,2) for j,a in enumerate(PAIR)]
        def visit():
            return scene(dict(warpIns=[row(0,kind='siteCandidate')],objects=objects),
                         dict(actors=PAIR,route=[]),dict(types={}),[])[0]
        self.assertTrue(visit()['pairs'][0]['closePass'])
        objects.append(dict(objects[0]))
        self.assertIsNone(visit()['pairs'][0]['closePass'])
        objects.pop()
        objects[0]['identity']='ambiguous'
        self.assertIsNone(visit()['pairs'][0]['closePass'])
        objects[1]['red']=False
        objects[2]['tab']='Other'
        self.assertFalse(visit()['pairs'])

    def test_occlusion(self):
        def check(counts):
            return groups([row(t,span=1,counts=dict(pilot=1,npc=n)) for t,n in enumerate(counts)])['possibleWaves']
        self.assertFalse(check([1,1,0,0,1,1]))
        self.assertFalse(check([1,1,2,1]))
        self.assertEqual(check([1,1,2,2])[0]['added'],{'npc':1})

    def test_selection(self):
        i=dict(category='regular',title='Demo',agentId=1,level=1,build=2,missionId=3,candidateIds=[3])
        self.assertTrue(compatible(i,dict(i,missionId=None,candidateIds=[2,3])))
        for field,value in [('level',2),('agentId',5),('category','career'),('build',4),('missionId',5),('title','Other')]:
            self.assertFalse(compatible(i,dict(i,**{field:value})))
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/'Local-001'
            f.mkdir()
            for n,state in enumerate(('ready','running','review','failed','queued')):
                t=f.parent/f'TQ-00{n}'
                t.mkdir()
                for name,data in [('capture',dict(start=n,pid=1,clientSource='TQ')),('analysis',dict(state=state)),
                                  ('summary',dict(identity=i)),('events',[])]:
                    (t/(name+'.json')).write_text(json.dumps(data))
            self.assertEqual([p.name for p,_ in baseline(f,i)],['TQ-000'])
            (f/'capture.json').write_text(json.dumps(dict(start=1,end=2,pid=1,clientSource='Eden')))
            with patch('regular_audit.catalog',return_value=dict(status='unavailable',types={},rooms=[])):
                data,comparison=build(f,{},dict(i,agentId=2))
            self.assertEqual(comparison['status'],'noReference')
            self.assertFalse(comparison['checks'])
            self.assertFalse(data['afterCombat'])
            browser(f,False)


class Comparison(unittest.TestCase):
    def test_regular_pipeline(self):
        identity=dict(category='regular',title='Demo',label='Demo',build=1,agentId=2,
                      agent='Demo Agent',level=1,missionId=3,candidateIds=[3])
        catalog=dict(status='available',types={},rooms=[dict(id=10,objects=[
            dict(id=11,typeId=12,name='Beacon',entry=True,gate=False,entities=[],
                 positionM=dict(x=1,y=2,z=3),guard=None)])])
        with tempfile.TemporaryDirectory() as tmp, patch('regular_audit.catalog',return_value=catalog), \
                patch('insights.main'):
            for run,source,dist,goal in [('TQ-001','TQ',5000,'Return to agent'),
                                         ('Local-001','Eden',60000,'Encounter')]:
                f=Path(tmp)/'Samples'/run
                f.mkdir(parents=True)
                events=[row(100,source='LogLite',kind='info',text='StopWarpIndication')]
                events.extend(row(t,source='GameLog',kind='combat',text='',actor=a)
                              for t,a in enumerate(PAIR,101))
                events.extend(row(t,source='OCR',kind='goals',text='Demo | '+goal) for t in (103,105))
                objects=[row(t,name=a,rangeM=r,red=True,segment=1,tab='General',track=a)
                         for t in (101,102) for a,r in zip(PAIR,[3000,dist])]
                for key,value in dict(capture=dict(pid=1,start=99,end=109,clientSource=source),
                                      movement=dict(objects=objects),events=events,analysis=dict(state='ready'),
                                      summary=dict(identity=identity,clientSource=source)).items():
                    (f/(key+'.json')).write_text(json.dumps(value))
                (f/'report.html').write_text('<h1>Timeline</h1>')
                (f/'overview.md').write_text('# Overview')
                self.assertEqual(finish(f,source,selection=identity)[0],'ready')
                self.assertIn('comparison.html',(f/'report.html').read_text(encoding='utf-8'))
                self.assertTrue((f/'implementation.md').exists())
                browser(f)
            result=read(f/'comparison.json')
            self.assertEqual(result['reference'],'TQ-001')
            self.assertEqual(result['trackerGaps'][0]['observed'],'empty')
            geometry=next(x for x in result['checks'] if '.geometry.' in x['field'])
            self.assertEqual((geometry['tq'],geometry['eden'],geometry['status']),('near','separated','review'))


# Execute the actual inline chart with a minimal local DOM. No network or browser session.
def browser(folder,has_data=True):
    script=(folder/'comparison.html').read_text(encoding='utf-8').split('<script>')[1].split('</script>')[0]
    mock="""
    class Element {
      constructor(){this.selectedIndex=0;this.children=[]}
      appendChild(n){this.children.push(n)}
      setAttribute(k,v){this[k]=v}
      replaceChildren(){this.children=[]}
    }
    class SVGElement extends Element{}
    const nodes={plot:new SVGElement(),map:new SVGElement()};
    const document={getElementById:k=>nodes[k]??=new Element(),createElement:()=>new Element(),
        createElementNS:()=>new SVGElement()};
    """
    test="""
    slider.value=4;slider.oninput();visit.onchange();el('room').onchange();
    if(!el('readings').children.length)throw Error('Missing panels');
    """
    if has_data:
        test+="""
        el('bounds').children.at(-1).children[0].onclick();
        if(!el('key').children.length||!plot.children.some(n=>n.r))throw Error('Missing plot');
        if(!el('readings').children.at(-1).children.some(n=>n.href))throw Error('Missing frame link');
        """
    subprocess.run(['node'],input=(mock+script+test).encode(),check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)


if __name__=='__main__':
    unittest.main()
