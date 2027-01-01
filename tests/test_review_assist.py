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

    def verified_change(self,filename,title,artist,folder='样本歌手/测试专辑',
                        old_title=None,old_artist=None,reason=ra._AD_REASON):
        with self.db:
            self.db.execute("UPDATE files SET path=? WHERE id=?",
                            ('音频/01 华语歌手/'+folder+'/'+filename,self.audio))
            self.db.execute("""UPDATE tracks SET meta=json_set(meta,'$.artist',?,'$.title',?,'$.reason',?)
                               WHERE id=?""",(artist if old_artist is None else old_artist,
                                              title if old_title is None else old_title,reason,self.audio))
        row=next(r for r in ra.pending(self.db,verified=True) if r['id']==self.audio)
        return dict(id=row['id'],stamp=row['stamp'],verified=True,
                    patch=dict(artist=artist,title=title),evidence='核对完整文件名、歌手目录和原署名')

    def test_explicit_verified_promotions_only(self):
        for args in (
            ('Artist - Title.mp3','Title','Artist','Artist乐团/专辑'),
            ('Title.mp3','Title','Artist乐团','Artist乐团/专辑'),
            ('11.样本曲目.flac','样本曲目','样本歌手','样本歌手/2008-专辑'),
            ('样本歌手 - 样本曲目.flac','样本曲目','样本歌手','样本歌手',None,'007.样本歌手'),
            ('样本歌手 - 样本曲目.flac','样本曲目','样本歌手','样本歌手',None,''),
        ):
            with self.subTest(args=args):
                change=self.verified_change(*args)
                self.assertFalse(ra.pending(self.db)[0]['eligible'])
                self.assertTrue(ra.pending(self.db,verified=True)[0]['eligible'])
                self.assertEqual(ra.preview(self.db,[change])['count'],1)
                self.assertFalse(ra.preview(self.db,[dict(change,verified=1)])['count'])
                del change['verified']
                self.assertFalse(ra.preview(self.db,[change])['count'])
        for extras in (dict(old_artist='另一位'),dict(old_title='同名(现场)'),
                       dict(folder='另一位/专辑'),dict(reason=ra._AD_REASON+'，文件损坏')):
            change=self.verified_change('样本歌手 - 样本曲目.flac','样本曲目','样本歌手',**extras)
            self.assertFalse(ra.preview(self.db,[change])['count'])
        change=self.verified_change('样本曲目 (现场).mp3','样本曲目','样本歌手')
        self.assertFalse(ra.preview(self.db,[change])['count'])

    def test_genre_watermark_requires_full_match_and_credit_proof(self):
        for genre,ok in [('流行',False),('Pop [example.com]',False),
                         ('[example.com分享]',True),('example.net收藏',True)]:
            with self.db:
                self.db.execute("UPDATE tracks SET meta=json_set(meta,'$.genre',?) WHERE id=?",
                                (genre,self.audio))
            item=self.verified_change('样本歌手 - 样本曲目.flac','样本曲目','样本歌手',
                                      old_artist='样本歌手[example.com分享]')
            item['patch']['genre']=''
            self.assertEqual(bool(ra.preview(self.db,[item])['count']),ok)
            item['patch']['artist']='同名歌手'
            self.assertEqual(ra.preview(self.db,[item])['count'],0)

    def test_old_encoding_needs_exact_corroboration(self):
        for original,codec in (('缘','gbk'),('繁體歌曲','big5'),('みちづれ','gbk')):
            broken=original.encode(codec).decode('latin1')
            self.assertIn(original,ra.legacy_readings(broken))
            change=self.verified_change('11 '+original+'.mp3',original,'样本歌手',
                                        old_title=broken,reason='旧编码需核对')
            self.assertEqual(ra.preview(self.db,[change])['count'],1)
            del change['verified']
            self.assertFalse(ra.preview(self.db,[change])['count'])
            conflict=self.verified_change('11 不同作品.mp3','不同作品','样本歌手',old_title=broken)
            self.assertFalse(ra.preview(self.db,[conflict])['count'])
        broken_artist='樣本歌手'.encode('big5').decode('latin1')
        change=self.verified_change('01.歌名.mp3','歌名','样本歌手',old_artist=broken_artist)
        self.assertEqual(ra.preview(self.db,[change])['count'],1)
        self.assertFalse(ra.legacy_readings('�'))

    def test_numbered_placeholder_needs_concordant_catalog(self):
        change=self.verified_change('样本歌手 - 样本曲目.mp3','样本曲目','样本歌手',old_title='06 音轨06',
                                    reason='文件名与内嵌标题或版本不一致')
        self.assertFalse(ra.preview(self.db,[change])['count'])
        change['catalog']=dict(provider='外部曲库',record_id=9123,title='样本曲目',artist='样本歌手',
                               duration=200.1,unique=True)
        self.assertEqual(ra.preview(self.db,[change])['count'],1)
        self.assertFalse(ra._TRACK.fullmatch('06 音轨02'))

    def test_catalog_for_generic_title_rechecks_unique_credits_and_duration(self):
        change=self.verified_change('03.样本曲目.mp3','样本曲目','样本歌手',old_title='音轨 03',
                                    reason='曲名不明确')
        self.assertFalse(ra.preview(self.db,[change])['count'])
        catalog=dict(provider='外部曲库',record_id='ex_123',title='样本曲目',artist='样本歌手',
                     duration=201.5,unique=True)
        for invalid in (dict(unique=1),dict(duration=201.51),dict(duration=float('nan')),
                        dict(title='样本曲目 (现场)'),dict(artist='别的歌手'),dict(record_id='https://example.org')):
            self.assertFalse(ra.preview(self.db,[dict(change,catalog=dict(catalog,**invalid))])['count'])
        change['catalog']=catalog
        plan=ra.preview(self.db,[change])
        self.assertEqual(plan['count'],1,plan)
        with patch.object(ra,'_observe',side_effect=self.observe):
            result=ra.publish(self.db,plan)
        row=ra._get(self.db,self.audio)
        self.assertIn('ex_123',row['comment'])
        self.assertEqual(json.loads(row['meta'])['title'],'样本曲目')
        ra.studio.change(self.db,'tester',dict(batch=result['batch'],request_id='undo_catalog'),undo=True)
        reverted=ra._get(self.db,self.audio)
        # Studio rebuilds unconfirmed suggestions on undo. Its immutable
        # import still preserves the exact original credit.
        self.assertEqual(json.loads(reverted['original'])['title'],'音轨 03')
        self.assertEqual(reverted['state'],'pending')
        self.assertFalse(json.loads(reverted['meta']).get('locks'))

    def test_verified_never_bypasses_drafts_locks_or_lyrics(self):
        for sql in ("INSERT INTO studio_decision SELECT id,1,'pending','draft','{}' FROM tracks",
                    "UPDATE tracks SET meta=json_set(meta,'$.locks',json_array('title'))",
                    "UPDATE lyrics SET candidate='{}'",
                    "UPDATE lyrics SET doc=json_set(doc,'$.lines',json_array(1))"):
            with self.subTest(sql=sql):
                change=self.verified_change('03.样本曲目.mp3','样本曲目','样本歌手')
                self.db.execute(sql)
                row=next(r for r in ra.pending(self.db,verified=True) if r['id']==self.audio)
                self.assertFalse(row['eligible'])
                self.assertFalse(ra.preview(self.db,[dict(change,stamp=row['stamp'])])['count'])
                self.db.rollback()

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
