import tempfile
import unittest
from pathlib import Path
from records import RecordBook
from server import Arena

class RecordsTests(unittest.TestCase):
    def test_cross_race_top_three_and_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            book = RecordBook(Path(folder)/'records.sqlite3')
            def finish(race, name, seconds, status='finished'):
                return book.add(race,dict(id='player',name=name,model='policy',status=status,finish=seconds))
            finish('1','A',20); finish('2','B',18); finish('3','C',22)
            self.assertEqual([r['finish'] for r in book.top()], [18,20,22])
            finish('4','慢鸭',30)
            self.assertEqual([r['finish'] for r in book.top()], [18,20,22,30])
            finish('5','新纪录',15)
            finish('6','同成绩',20)
            finish('7','第七名',35)
            self.assertEqual([r['name'] for r in book.top()], ['新纪录','B','A','同成绩','C','慢鸭'])
            self.assertFalse(finish('5','重复通知',1))
            for status in ['fallen','out','timeout','running']:
                self.assertFalse(finish(status,status,1,status))
            for seconds in [None,0,-1,61,float('nan'),float('inf')]:
                self.assertFalse(finish(str(seconds),'无效',seconds))
            restarted = Arena('/unused',folder)
            self.assertEqual([r['finish'] for r in restarted.state()['records']], [15,18,20,20,22,30])
            restarted.phase='lobby'; restarted.players.clear(); restarted.tick=0
            self.assertEqual([r['finish'] for r in restarted.state()['records']], [15,18,20,20,22,30])
