"""Offline tests using invented OCR words and inventory badges."""
import unittest
from PIL import Image, ImageDraw
from loot import parse, openings, grid_rows, inventory, by_ship, by_source, restore_names


def sample(tree='Pilot Drone Wrec', qty='100', stacks=1):
    return [dict(x=x*2,y=y*2,text=text) for x,y,text in [
        (15,15,tree),(20,79,str(stacks)),(45,79,'Item'),(488,78,'Loot'),(533,77,'All'),
        (20,136,'Pilot Drone Wreck'),(43,201,'Test'),(40,227,'Rounds'),
        (173,212,'12345'+qty),(265,212,'6789')]]


class LootTest(unittest.TestCase):
    def test_warehouse(self):
        words = sample('Warehouse 1 393 m','1')
        words[5]['text']='Warehouse'
        words[1]['y']=words[2]['y']=184
        words[3]['y']=words[4]['y']=140
        row = parse(words,set())
        restore_names([row],[dict(kind='offer',text='Item 1 x Test Rounds Large | Objective')],[])
        self.assertEqual(row['sourceType'],'warehouse')
        self.assertEqual(row['items'][0]['ocrLabel'],'Test Rounds')
        self.assertEqual(by_source([row]),{'Warehouse':dict(openings=1,units={'Test Rounds Large':1})})
        self.assertEqual(by_ship([row]),{})

    def test_container(self):
        words = sample('Giant Secure Cont…')
        words[5]['text']='Giant Secure Container'
        row = parse(words,set())
        self.assertEqual(row['sourceType'],'container')
        self.assertEqual(row['sourceName'],'Giant Secure Container')
        self.assertIsNone(row['ship'])
        other = parse(sample('Cargo Container 1.2 km'),set())
        self.assertEqual(other['sourceName'],'Cargo Container')
        self.assertEqual(len(openings([(0,row),(505,other)])),2)
        words[0]['text']='Other cargo'
        self.assertTrue(parse(words,set())['review'])

    def test_catalog(self):
        row = parse(sample(),set())
        restore_names([row],[],['Test Rounds','Test Rounds Blueprint'])
        self.assertEqual(row['items'][0]['label'],'Test Rounds')
        restore_names([row],[],['Test Rounds Large','Test Rounds Small'])
        self.assertTrue(row['review'])
        self.assertEqual(row['items'][0]['label'],'Test Rounds')
        row = parse(sample(),set())
        restore_names([row],[],['Test Rounds Large'])
        self.assertEqual(row['items'][0]['label'],'Test Rounds Large')
        self.assertEqual(row['items'][0]['nameSource'],'catalog')

    def test_stack_and_source(self):
        row = parse(sample(),set())
        self.assertEqual(row['ship'],'Pilot Drone')
        self.assertEqual(row['items'],[dict(label='Test Rounds',quantity=100)])
        self.assertFalse(row['review'])

    def test_uncertain(self):
        self.assertIsNone(parse(sample()[:3],set()))
        row = parse(sample('Other cargo',''),{'Pilot Drone'})
        self.assertIsNone(row['ship'])
        self.assertIsNone(row['items'][0]['quantity'])
        self.assertTrue(row['review'])
        self.assertTrue(parse(sample(stacks=3),set())['review'])

    def test_openings(self):
        row = parse(sample(),set())
        one = parse(sample(qty='1'),set())
        found = openings([(0,row),(510,row),(1020,one),(1530,None),(2040,one)])
        self.assertEqual([r['items'][0]['quantity'] for r in found],[100,1])
        self.assertEqual(by_ship(found+[parse(sample(qty=''),set())]),
                         {'Pilot Drone':dict(openings=2,units={'Test Rounds':101})})
        self.assertEqual(openings([(0,row),(5000,row)])[1]['stamp'],5000)

    def test_grid(self):
        self.assertIsNone(inventory(Image.new('RGB',(800,600)),1))
        body = Image.new('L',(560,560))
        ImageDraw.Draw(body).rectangle((89,297,94,309),fill=255)
        self.assertEqual(list(grid_rows(body,4)),[42,222])


if __name__=='__main__':
    unittest.main()
