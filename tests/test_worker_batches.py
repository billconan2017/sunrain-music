"""Synthetic rows only. No live disks, sockets or scheduler threads."""
from contextlib import ExitStack
import os
import sqlite3
import sys
import unittest
from unittest.mock import patch

with ExitStack() as imports:
    if os.name=='nt':
        imports.enter_context(patch.dict(sys.modules,fcntl=object()))
        for name in ('O_NOATIME','O_NOFOLLOW','O_DIRECTORY','O_CLOEXEC'):
            if not hasattr(os,name):
                imports.enter_context(patch.object(os,name,0,create=True))
    import worker
    import online


class Batches(unittest.TestCase):
    def setUp(self):
        c=self.c=sqlite3.connect(':memory:')
        self.addCleanup(c.close)
        c.row_factory=sqlite3.Row
        worker.setup(c)
        worker.studio.setup(c)
        for sql in worker.reindex.SCHEMA:c.execute(sql)
        worker.projected.setup(c)
        online.setup(c)
        with c:
            for i in range(8):
                key=f'{i:024x}'
                path=f'音频/歌手/艺人 - 样本{i}.mp3'
                c.execute("INSERT INTO files(id,path,sig,attachments,ver,kind,ext,size,stage) VALUES(?,?,'[]','[]','v','audio','mp3',1000,1)",(key,path))
                c.execute('INSERT INTO xb_todo VALUES(?,?)',(key,1))
        for name,value in [('guard',lambda:None),('sleep',lambda _:None),('host',lambda:(100,50,80,0))]:
            task=patch.object(worker,name,value)
            task.start();self.addCleanup(task.stop)
        pause=patch.object(worker,'DATA')
        pause.start();self.addCleanup(pause.stop)
        worker.DATA.__truediv__.return_value.exists.return_value=False
        self.g=worker.Gate()

    def read(self,r):
        self.assertFalse(self.c.in_transaction)
        return (dict(artist='艺人',title='样本'+r['id'][-1],album='',format='mp3',kind='audio',
                     form='单曲',review=False,tags=[],duration=160,language='',genre='',year=''),
                dict(status='none',lines=[]),None)

    def test_batch_and_foreground(self):
        self.c.execute('UPDATE xb_todo SET priority=100 WHERE rowid=2')
        self.c.commit()
        with patch.object(worker.scan,'read',self.read):
            self.assertTrue(worker.read_batch(self.c,self.g))
            self.assertEqual(self.c.execute('SELECT rowid FROM files WHERE checked>0').fetchone()[0],2)
            self.assertEqual(worker.state(self.c,'deep_done'),'1')
            self.g.playing_until=0
            worker.read_batch(self.c,self.g)
            self.assertEqual(worker.state(self.c,'deep_done'),'7')
            worker.read_batch(self.c,self.g)
            self.assertFalse(worker.read_batch(self.c,self.g))
        self.assertEqual(self.c.execute('SELECT count(*) FROM xb_song').fetchone()[0],8)

    def test_recheck_and_rollback(self):
        rows=list(self.c.execute('SELECT * FROM files ORDER BY rowid LIMIT 4'))
        data=[(r,*self.read(r),'') for r in rows]
        with self.c:
            self.c.execute("UPDATE files SET ver='replacement' WHERE rowid=1")
            self.c.execute("INSERT INTO studio_decision VALUES(?,1,'published','','{}')",(rows[1]['id'],))
        with patch.object(worker.online,'enqueue',side_effect=RuntimeError('rollback')):
            with self.assertRaises(RuntimeError):worker.commit_results(self.c,data)
        self.assertEqual(self.c.execute('SELECT count(*) FROM xb_todo').fetchone()[0],8)
        self.assertEqual(self.c.execute('SELECT count(*) FROM tracks').fetchone()[0],0)
        worker.commit_results(self.c,data)
        worker.commit_results(self.c,data)  # Duplicate result cannot reapply.
        self.assertEqual(worker.state(self.c,'deep_done'),'2')
        self.assertEqual(self.c.execute('SELECT count(*) FROM xb_todo').fetchone()[0],5)
        self.assertEqual(self.c.execute('SELECT error FROM xb_failed').fetchone()[0],'manual')

    def test_retry_fairness(self):
        net=online.Online(self.c)
        self.addCleanup(net.pool.shutdown)
        with self.c:
            self.c.executemany("INSERT INTO xb_remote(id,kind,status,priority,due) VALUES(?,'cover',?,?,?)",
                [('cold','pending',20,0),('old','retry',20,0),('later','retry',20,4000000000)])
        self.assertEqual([net.next_job()[0] for _ in range(4)],['cold','cold','cold','old'])
        self.c.execute("UPDATE xb_remote SET priority=100 WHERE id='cold'")
        net.fresh=3
        self.assertEqual(net.next_job()[0],'cold')
        self.c.execute("DELETE FROM xb_remote WHERE id='cold'")
        self.assertEqual(net.next_job()[0],'old')
        self.c.execute("DELETE FROM xb_remote WHERE id='old'")
        self.assertIsNone(net.next_job())

    def test_resource_gate(self):
        with patch.object(worker,'host',side_effect=[(200,150,90,60),(300,250,87,120),(400,350,85,180)]):
            self.assertTrue(self.g.wait(self.c))
        self.assertEqual(worker.state(self.c,'paused'),'')
        self.assertEqual(self.g.pressure(),2)
