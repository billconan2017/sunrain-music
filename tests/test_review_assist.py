# SPDX-License-Identifier: GPL-3.0-only
"""Small synthetic catalog, no files or outbound connections."""
import io
from pathlib import PurePosixPath
import json
import os
import sqlite3
import sys
import unittest
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import patch

with ExitStack() as imports:
    if os.name=='nt':
        imports.enter_context(patch.dict(sys.modules,fcntl=object()))
        for flag in ('O_NOATIME','O_NOFOLLOW','O_DIRECTORY','O_CLOEXEC'):
            if not hasattr(os,flag):
                imports.enter_context(patch.object(os,flag,0,create=True))
    import review_assist as ra
    import projected
    import reindex


class TrackNumberChecks(unittest.TestCase):
    def test_numeric_prefix_requires_independent_evidence(self):
        def result(name,**extra):
            tags={'artist':'示例歌手','title':'示例曲目','album':'测试专辑',**extra}
            return ra.extract._identity(PurePosixPath(name),tags)[-1]
        self.assertFalse(result('分类/03 - 示例曲目.flac',tracknumber='3/12'))
        self.assertFalse(result('测试专辑/03 - 示例曲目.flac'))
        self.assertTrue(result('合集/03 - 示例曲目.flac'))
        self.assertTrue(result('测试专辑/03 - 示例曲目.flac',tracknumber='8'))
        self.assertTrue(result('测试专辑/03 - 示例曲目.flac',artist='123',tracknumber='3'))
        self.assertTrue(result('合集/5566 - 示例曲目.flac',tracknumber='3'))


class ReviewAssistTest(unittest.TestCase):
    def setUp(self):
        db=self.db=sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.row_factory=sqlite3.Row
        ra.libdb.setup(db)
        ra.studio.setup(db)
        for stmt in reindex.SCHEMA:db.execute(stmt)
        projected.setup(db)
        ra.online.setup(db)
        with db:
            self.audio=self.seed(1,'audio','单曲','mp3')
            self.video=self.seed(2,'video','MV','mp4')
        self.before=ra.pending(db)
        self.changes=[dict(id=r['id'],stamp=r['stamp'],patch=dict(artist='样本歌手'),evidence='文件名与目录相符')
                      for r in self.before]

    def seed(self,n,kind,form,extension):
        key=f'{n:024x}'
        path=f'{kind}/样本歌手/第{n}项.{extension}'
        self.db.execute("""INSERT INTO files(id,path,sig,attachments,ver,kind,ext,size,stage,checked)
            VALUES(?,?,'[1,2,3,4,5]','[]','v1',?,?,512,1,123)""",(key,path,kind,extension))
        m=dict(id=key,title=f'第{n}项',artist='',album='',genre='',year='',language='',tags=[],
               review=True,kind=kind,format=extension,form=form,duration=200,metadata_source='local',
               reason='曲名或歌手缺失、乱码或不明确',lyric_revision='seed',lyric_status='review')
        self.db.execute("""INSERT INTO tracks(id,tab,meta,form,lyric_status)
          VALUES(?,'review',?,?,'review')""",(key,json.dumps(m),form))
        self.db.execute("""INSERT INTO lyrics(id,doc) VALUES(?,?)""",
                        (key,json.dumps(dict(status='review',lines=[],reason='unconfirmed'))))
        if kind=='audio':
            for k in ('lyrics','cover'):
                self.db.execute("INSERT INTO xb_remote(id,kind,status,priority) VALUES(?,?,'skip',20)",(key,k))
        return key

    def observe(self,row,patch):
        self.assertFalse(self.db.in_transaction)
        return dict(status='none',lines=[],reason='no_sources')

    def test_apply_replay_undo(self):
        db=self.db
        with patch.object(ra,'_observe',side_effect=self.observe):
            plan=ra.preview(db,self.changes)
            self.assertEqual(plan['count'],2,plan)
            result=ra.publish(db,plan)
            self.assertTrue(ra.publish(db,plan)['replayed'])
        self.assertEqual(ra.pending(db),[])
        self.assertEqual(db.execute("SELECT count(*) FROM xb_artist_members WHERE name='样本歌手'").fetchone()[0],2)
        self.assertEqual(db.execute("SELECT count(*) FROM xb_song WHERE tab IN ('audio','video')").fetchone()[0],2)
        self.assertEqual(db.execute("SELECT status FROM xb_remote WHERE kind='cover'").fetchone()[0],'pending')
        self.assertEqual(db.execute("SELECT status FROM xb_remote WHERE kind='lyrics'").fetchone()[0],'pending')
        self.assertEqual(db.execute("SELECT count(*) FROM studio_changes").fetchone()[0],2)
        ra.studio.change(db,'tester',dict(batch=result['batch'],request_id='undo_assist_1'),undo=True)
        self.assertEqual(db.execute("SELECT count(*) FROM xb_song WHERE tab='review'").fetchone()[0],2)
        self.assertEqual(len(ra.pending(db)),2)
        self.assertEqual(db.execute("SELECT count(*) FROM tracks WHERE json_extract(meta,'$.artist')=''").fetchone()[0],2)
        with self.assertRaises(ra.studio.Conflict):ra.publish(db,plan)

    def test_hold_locks_existing_text_and_unknown_credit(self):
        a,v=self.changes
        for sql in (
            """UPDATE tracks SET meta=json_set(meta,'$.locks',json_array('title'))""",
            "UPDATE lyrics SET candidate='{}'",
            "UPDATE lyrics SET doc=json_set(doc,'$.lines',json_array(1))",
            "UPDATE files SET checked=0",
            "UPDATE files SET ver='other'",
            "UPDATE files SET stage=2",
            """UPDATE tracks SET meta=json_set(meta,'$.artist','另一个人')""",
            "INSERT INTO xb_todo SELECT id,1 FROM tracks",
            "INSERT INTO studio_reports SELECT id,'listener',1,'test',0 FROM tracks",
            "INSERT INTO studio_decision SELECT id,1,'pending','draft','{}' FROM tracks",
        ):
            with self.subTest(sql=sql):
                self.db.execute(sql)
                self.assertEqual(ra.preview(self.db,[a,v])['count'],0)
                self.db.rollback()
        for update in ({'artist':'群星'},{'artist':'候选','title':'错误名称'},
                       {'artist':'候选','form':'MV'},{'artist':'候选','year':'2023-2024'},
                       {'artist':'候选','locks':'title'},{'artist':'候选','album':''}):
            self.assertEqual(ra.preview(self.db,[dict(a,patch=update)])['count'],0)
        with self.assertRaises(ValueError):ra.preview(self.db,[a,a])

    def test_only_exact_filename_repairs(self):
        def check(old_title,old_artist,filename,title='示例甲',person='歌手乙',key=None):
            key=key or self.video
            with self.db:
                self.db.execute("UPDATE files SET path=? WHERE id=?",(filename,key))
                self.db.execute("""UPDATE tracks SET meta=json_set(meta,'$.artist',?,'$.title',?)
                                   WHERE id=?""",(old_artist,old_title,key))
            row=next(r for r in ra.pending(self.db) if r['id']==key)
            item=dict(id=key,stamp=row['stamp'],patch=dict(artist=person,title=title),evidence='明确文件名')
            return ra.preview(self.db,[item])['count']
        self.assertEqual(check('歌手乙','示例音乐','002.示例甲-歌手乙.mp4'),1)
        self.assertEqual(check('歌手乙','歌手丙','002.示例甲-歌手乙.mp4'),0)
        self.assertEqual(check('歌手乙','示例音乐','002.示例甲-其他人.mp4'),0)
        self.assertEqual(check('歌手乙','示例音乐','示例甲-歌手乙.mp4'),0)
        self.assertEqual(check('示例甲','歌手乙','示例甲 (Live)-歌手乙.mp4','示例甲 (Live)'),1)
        self.assertEqual(check('示例甲','歌手乙','示例甲 (Live)-歌手乙.mp4','示例甲 (伴奏)'),0)
        self.assertEqual(check('01.示例甲-歌手乙','歌手乙','示例甲-歌手乙.mp4'),1)
        self.assertEqual(check('示例甲','歌手乙[example.com分享]','示例甲-歌手乙.mp4'),1)
        self.assertEqual(check('示例甲','高端音质 音乐随行','示例甲-歌手乙.mp3',key=self.audio),1)
        self.assertEqual(check('示例甲','高端音质 音乐随行','示例甲-歌手丙.mp3',key=self.audio),0)

    def test_snapshot_changed_before_write_rolls_back_all(self):
        plan=ra.preview(self.db,self.changes)
        def race(row,patch):
            if row['id']==self.video:
                with self.db:
                    self.db.execute("UPDATE files SET sig='[]' WHERE id=?",(self.video,))
            return self.observe(row,patch)
        with patch.object(ra,'_observe',side_effect=race),self.assertRaises(ra.studio.Conflict):
            ra.publish(self.db,plan)
        self.assertEqual(self.db.execute("SELECT count(*) FROM studio_changes").fetchone()[0],0)
        self.assertEqual(self.db.execute("SELECT count(*) FROM tracks WHERE tab='review'").fetchone()[0],2)

    def test_stale_plan_wrong_evidence_and_unreadable_file(self):
        plan=ra.preview(self.db,self.changes)
        with patch.object(ra.libdb,'access',side_effect=OSError()),self.assertRaises(ra.studio.Conflict):
            ra.publish(self.db,plan)
        plan['items'][0]['evidence']='changed'
        with self.assertRaises(ra.studio.Conflict):ra.publish(self.db,plan)
        self.assertEqual(self.db.execute("SELECT count(*) FROM studio_changes").fetchone()[0],0)

    def test_existing_local_attachment_is_rechecked(self):
        with self.db:
            self.db.execute("UPDATE files SET attachments=? WHERE id=?",
                            (json.dumps([['audio/样本歌手/第1项.lrc',[1,2,3,4,5]]]),self.audio))
        a=ra.pending(self.db)[0]
        plan=ra.preview(self.db,[dict(self.changes[0],stamp=a['stamp'])])
        reader=SimpleNamespace(tags={},info=SimpleNamespace(length=200))
        def fake_open(path,sig):
            self.assertFalse(self.db.in_transaction)
            return io.BytesIO(b'abc')
        with (patch.object(ra.libdb,'access',side_effect=fake_open) as op,
              patch.dict(ra.extract._READERS,mp3=lambda fp:reader),
              patch.object(ra.extract,'_lyrics',return_value=dict(status='static',lines=[{'text':'测试编号'}])) as resolve):
            ra.publish(self.db,plan)
        self.assertEqual(op.call_count,2)
        self.assertEqual(resolve.call_args.args[0]['artist'],'样本歌手')
        self.assertEqual(self.db.execute("SELECT lyric_status FROM tracks WHERE id=?",(self.audio,)).fetchone()[0],'static')
        self.assertNotEqual(self.db.execute("SELECT status FROM xb_remote WHERE kind='lyrics'").fetchone()[0],'pending')
