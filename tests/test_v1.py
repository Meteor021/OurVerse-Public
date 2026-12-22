"""Meaningful local V1 workflow tests; every test uses disposable data."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.request import Request,urlopen
from urllib.error import HTTPError

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PIL import Image
from ourverse.core import Store,Problem,time_window
from ourverse.httpd import Server

class DomainTests(unittest.TestCase):
    def test_unknown_attendance_can_publish_without_inventing_people(self):
        m=self.memory(people=[],time_start='2026-06',time_source='folder_name')
        e=next(e for e in self.store.feed()['events'] if e['id']==m['id'])
        self.assertEqual(e['people'],[])
        self.assertEqual((e['date'],e['datePrecision']),('2026-06','month'))

    def test_cr3_embedded_preview_retains_original_and_restores(self):
        raw=self.base/'camera.CR3'
        raw.write_bytes(b'\x00\x00\x00\x18ftypcrx \x00\x00\x00\x01crx isom'+self.image().read_bytes())
        asset=self.store.import_file(raw)['asset']
        self.assertEqual(asset['processing_state'],'ready')
        self.assertEqual(self.store.safe_path(asset['original_relpath']).read_bytes(),raw.read_bytes())
        self.assertTrue(self.store.import_file(raw)['duplicate'])
        (self.store.root/'source-documents').mkdir()
        (self.store.root/'source-documents'/'回忆.docx').write_bytes(b'original document')
        (self.store.root/'import-receipt.json').write_text('{"rule":"folder first"}',encoding='utf-8')
        backup=self.store.backup()
        self.store.restore_backup(backup['path'])
        self.assertEqual(self.store.get('assets',asset['id'])['processing_state'],'ready')
        self.assertEqual((self.store.root/'source-documents'/'回忆.docx').read_bytes(),b'original document')
        self.assertEqual(json.loads((self.store.root/'import-receipt.json').read_text())['rule'],'folder first')
        self.assertTrue(self.store.check()['ok'])

    def test_reimport_restores_deleted_asset_without_duplication(self):
        path=self.image();asset=self.store.import_file(path)['asset']
        self.store.remove('assets',asset['id'])
        result=self.store.import_file(path)
        self.assertTrue(result['duplicate']);self.assertEqual(result['asset']['id'],asset['id'])
        self.assertEqual(len(self.store.list('assets')),1)

    def test_exif_offset_retained_without_assuming_iana_timezone(self):
        exif=Image.Exif();exif[36867]='2026:10:03 18:30:00';exif[36881]='+08:00'
        asset=self.store.import_file(self.image(exif=exif))['asset']
        self.assertEqual(asset['exif_offset'],'+08:00')
        self.assertIsNone(asset['capture_time_zone'])
        self.assertEqual(asset['capture_time_confirmation'],'suggested')

    def test_reimport_repairs_corrupted_original_with_verified_source(self):
        path=self.image();asset=self.store.import_file(path)['asset']
        self.store.safe_path(asset['original_relpath']).write_bytes(b'changed')
        self.assertFalse(self.store.check()['ok'])
        self.store.import_file(path)
        self.assertTrue(self.store.check()['ok'])

    def test_deleted_stop_ordinal_reused_with_stable_restore_id(self):
        a=self.activity();body={'activity_id':a['id'],'sequence_no':1,'place_id':self.cities['示例地点甲'],'people':self.people}
        first=self.store.put('activity_stops',body);self.store.remove('activity_stops',first['id'])
        second=self.store.put('activity_stops',body)
        self.store.remove('activity_stops',first['id'],restore=True)
        stops=self.store.get('activities',a['id'])['stops']
        self.assertEqual({s['id'] for s in stops},{first['id'],second['id']})
        self.assertEqual(len({s['sequence_no'] for s in stops}),2)

    def test_failed_import_item_and_retry_batch_status(self):
        good=self.image();bad=Path(self.temp.name)/'empty.jpg';bad.write_bytes(b'')
        result=self.store.import_batch([good,bad])
        self.assertEqual(result['status'],'partial')
        batch=self.store.import_history()[0]
        self.assertEqual({i['status'] for i in batch['items']},{'copied','failed'})
        bad.write_bytes(good.read_bytes())
        self.assertEqual(self.store.import_batch([good,bad],batch_id=result['batch_id'])['status'],'completed')

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='ourverse-test-')
        self.base=Path(self.temp.name);self.store=Store(self.base/'project')
        self.people=[p['id'] for p in self.store.list('people')]
        self.stage=self.store.list('life_periods')[0]['id']
        self.cities={p['name']:p['id'] for p in self.store.list('places')}
    def tearDown(self):self.temp.cleanup()
    def activity(self,**updates):
        return self.store.put('activities',{'title':'假设旅行','kind':'travel','people':self.people,
          'life_period_id':self.stage,'time_start':'2027-08-01','time_end':'2027-08-10',
          'time_confirmation':'confirmed','time_source':'manual',**updates})
    def memory(self,**updates):
        return self.store.put('memories',{'title':'假设记忆','summary':'只在测试中使用','life_period_id':self.stage,
          'people':self.people,'time_start':'2027-08-05','time_confirmation':'confirmed',
          'time_source':'manual','status':'published',**updates})
    def image(self,name='photo.jpg',color='red',exif=None):
        p=self.base/name;im=Image.new('RGB',(640,440),color)
        if exif:im.save(p,exif=exif)
        else:im.save(p)
        return p
    def test_bootstrap_has_no_invented_memories_or_dates(self):
        self.assertEqual(self.store.list('memories'),[])
        self.assertEqual(self.store.list('activities'),[])
        self.assertIsNone(self.store.get('life_periods',self.stage)['time_start'])
        self.assertEqual(set(self.cities),{'示例城市','示例地点甲','示例地点乙'})
    def test_persistence_after_new_service_instance(self):
        m=self.memory(notes=[{'body':'长故事\n第二行','author_id':self.people[0],'is_primary':1,'status':'published'}])
        fresh=Store(self.store.root)
        self.assertEqual(fresh.get('memories',m['id'])['notes'][0]['body'],'长故事\n第二行')
        self.assertEqual(len(fresh.feed()['events']),1)
    def test_daily_without_photo_or_actual_place(self):
        m=self.memory()
        self.assertIsNone(m['effective_place_id'])
        self.assertEqual(m['photos'],[])
    def test_unknown_time_is_saved_without_fake_date(self):
        m=self.memory(time_start=None)
        self.assertIsNone(m['time_range_start_utc'])
        self.assertEqual(self.store.feed()['events'][0]['date'],'')
    def test_month_precision_preserved(self):
        m=self.memory(time_start='2027-08')
        self.assertEqual(m['time_start_precision'],'month')
        self.assertEqual(m['time_range_end_utc'],'2027-08-31T16:00:00Z')
    def test_invalid_date_and_dst_ambiguity_rejected(self):
        for value,level,zone in [('2027-02-30','day','Asia/Shanghai'),('2026-11-01T01:30','minute','America/New_York'),('2026-03-08T02:30','minute','America/New_York')]:
            with self.subTest(value=value),self.assertRaises(Problem):time_window(value,level,zone)
    def test_unconfirmed_date_cannot_publish(self):
        with self.assertRaises(Problem):self.memory(time_confirmation='suggested')
        self.assertEqual(self.store.list('memories'),[])
    def test_draft_remains_outside_public_feed(self):
        m=self.memory(status='draft',summary='')
        self.assertEqual(self.store.feed()['events'],[])
        self.store.put('memories',{'summary':'补充概括','status':'published'},id=m['id'])
        self.assertEqual(len(self.store.feed()['events']),1)
    def test_independent_overlapping_home_visits(self):
        for person,city in zip(self.people,['示例地点甲','示例地点乙']):
            a=self.activity(kind='home_visit',people=[person]);s=self.store.put('activity_stops',{'activity_id':a['id'],'sequence_no':1,'place_id':self.cities[city],'place_confirmation':'confirmed','people':[person]})
            self.memory(activity_id=a['id'],life_period_id=None,stop_id=s['id'],people=[person])
        feed=self.store.feed()['events']
        self.assertEqual({e['place'] for e in feed},{self.cities['示例地点甲'],self.cities['示例地点乙']})
        self.assertTrue(all(len(e['people'])==1 for e in feed))
    def test_four_stops_three_places_one_trip(self):
        a=self.activity();k=self.store.put('places',{'name':'中转站甲','kind':'city'});l=self.store.put('places',{'name':'中转站乙','kind':'city'})
        for i,p in enumerate([self.cities['示例地点甲'],k['id'],l['id'],self.cities['示例地点甲']],1):
            self.store.put('activity_stops',{'activity_id':a['id'],'sequence_no':i,'place_id':p,'people':self.people})
        trip=self.store.get('activities',a['id'])
        self.assertEqual(len(trip['stops']),4);self.assertEqual(len({s['place_id'] for s in trip['stops']}),3)
    def test_stop_missing_place_reports_field_and_retry_keeps_user_input(self):
        a=self.activity(time_start=None,time_end=None)
        body={'activity_id':a['id'],'sequence_no':1,'place_id':None,'title':'','note':'1',
              'time_start':'2025-01-10','time_kind':'span','time_confirmation':'confirmed','time_source':'manual'}
        for missing in ({'place_id':None},{}):
            payload={k:v for k,v in body.items() if k!='place_id'};payload.update(missing)
            with self.assertRaises(Problem) as result:self.store.put('activity_stops',payload)
            self.assertEqual(result.exception.status,422)
            self.assertEqual(result.exception.details['field'],'place_id')
            self.assertIn('新增城市',result.exception.message)
        self.assertEqual(self.store.list('activity_stops'),[])
        saved=self.store.put('activity_stops',{**body,'place_id':self.cities['示例城市']})
        self.assertEqual((saved['title'],saved['note'],saved['time_start']),('','1','2025-01-10'))

    def test_stop_missing_activity_is_actionable(self):
        with self.assertRaises(Problem) as result:
            self.store.put('activity_stops',{'place_id':self.cities['示例城市'],'sequence_no':1})
        self.assertEqual(result.exception.status,422)
        self.assertEqual(result.exception.details['field'],'activity_id')
        self.assertEqual(self.store.list('activity_stops'),[])

    def test_stop_sequence_requires_positive_integer(self):
        a=self.activity()
        for sequence in (None,0,-1,1.5,True,'1'):
            with self.subTest(sequence=sequence),self.assertRaises(Problem) as result:
                self.store.put('activity_stops',{'activity_id':a['id'],'place_id':self.cities['示例城市'],'sequence_no':sequence})
            self.assertEqual(result.exception.details['field'],'sequence_no')
        self.assertEqual(self.store.list('activity_stops'),[])

    def test_stop_duplicate_ordinal_names_existing_station_without_overwriting_it(self):
        a=self.activity();body={'activity_id':a['id'],'place_id':self.cities['示例城市'],'sequence_no':1}
        first=self.store.put('activity_stops',body)
        with self.assertRaises(Problem) as result:
            self.store.put('activity_stops',{**body,'place_id':self.cities['示例地点甲']})
        self.assertEqual(result.exception.status,409);self.assertEqual(result.exception.details['field'],'sequence_no')
        self.assertEqual(result.exception.details['next_sequence_no'],2);self.assertIn('示例城市',result.exception.message)
        self.assertEqual(self.store.get('activity_stops',first['id'])['place_id'],self.cities['示例城市'])
        self.store.put('activity_stops',{'note':'同一站可以编辑'},id=first['id'])
        second=self.store.put('activity_stops',{**body,'sequence_no':2})
        self.assertNotEqual(first['id'],second['id']);self.assertEqual(first['place_id'],second['place_id'])

    def test_new_city_needs_no_coordinates_and_preserves_identity_on_return(self):
        p=self.store.put('places',{'name':'北京','kind':'city','confirmation':'confirmed'})
        self.assertIsNone(p['latitude']);self.assertIsNone(p['longitude']);self.assertEqual(p['coordinate_precision'],'unknown')
        a=self.activity()
        for sequence in (1,2):self.store.put('activity_stops',{'activity_id':a['id'],'place_id':p['id'],'sequence_no':sequence})
        restarted=Store(self.store.root)
        self.assertEqual([s['place_id'] for s in restarted.get('activities',a['id'])['stops']],[p['id'],p['id']])
        self.assertTrue(restarted.check()['ok'])
    def test_wrong_trip_stop_and_double_parent_rejected(self):
        a=self.activity();b=self.activity();s=self.store.put('activity_stops',{'activity_id':a['id'],'sequence_no':1,'place_id':self.cities['示例地点甲'],'people':self.people})
        with self.assertRaises(Problem):self.memory(activity_id=b['id'],life_period_id=None,stop_id=s['id'])
        with self.assertRaises(Problem):self.memory(activity_id=a['id'])
    def test_attendance_subset_is_validated(self):
        a=self.activity(people=[self.people[0]])
        with self.assertRaises(Problem):self.memory(activity_id=a['id'],life_period_id=None)
        s=self.store.put('activity_stops',{'activity_id':a['id'],'sequence_no':1,'place_id':self.cities['示例地点甲'],'people':[self.people[0]]})
        with self.assertRaises(Problem):self.store.put('activity_stops',{'people':self.people},id=s['id'])
    def test_child_date_range_protected_but_coarse_overlap_allowed(self):
        a=self.activity()
        with self.assertRaises(Problem):self.memory(activity_id=a['id'],life_period_id=None,time_start='2027-08-12')
        m=self.memory(activity_id=a['id'],life_period_id=None,time_start='2027-08')
        self.assertEqual(m['time_start'],'2027-08')
        self.memory(activity_id=a['id'],life_period_id=None,time_start='2027-08-06')
        with self.assertRaises(Problem):self.store.put('activities',{'time_end':'2027-08-03'},id=a['id'])
    def test_parent_members_cannot_invalidate_existing_children(self):
        a=self.activity();self.memory(activity_id=a['id'],life_period_id=None)
        with self.assertRaises(Problem):self.store.put('activities',{'people':[self.people[0]]},id=a['id'])
    def test_place_ancestry_and_cycle(self):
        a=self.activity();s=self.store.put('activity_stops',{'activity_id':a['id'],'sequence_no':1,'place_id':self.cities['示例地点甲'],'people':self.people})
        spot=self.store.put('places',{'name':'某湖','kind':'spot','parent_id':self.cities['示例地点甲']})
        m=self.memory(activity_id=a['id'],life_period_id=None,stop_id=s['id'],place_id=spot['id'],place_confirmation='confirmed')
        self.assertEqual(self.store.feed()['events'][0]['cityId'],self.cities['示例地点甲'])
        with self.assertRaises(Problem):self.store.put('memories',{'place_id':self.cities['示例地点乙']},id=m['id'])
        with self.assertRaises(Problem):self.store.put('places',{'parent_id':spot['id']},id=self.cities['示例地点甲'])
    def test_duplicate_import_uses_one_original(self):
        p=self.image();a=self.store.import_file(p);b=self.store.import_file(p)
        self.assertEqual(a['asset']['id'],b['asset']['id']);self.assertTrue(b['duplicate'])
        self.assertEqual(len(list((self.store.root/'media'/'originals').rglob('*.jpg'))),1)
    def test_import_exif_suggestion_does_not_assign_event_time(self):
        exif=Image.Exif();exif[36867]='2026:09:20 21:49:52'
        a=self.store.import_file(self.image(exif=exif))['asset']
        self.assertEqual(a['capture_time_confirmation'],'suggested');self.assertIsNone(a['capture_time_zone'])
        corrected=self.store.put('assets',{'captured_at_local':'2027-08-05T18:42','capture_time_zone':'Asia/Shanghai','capture_time_confirmation':'confirmed'},id=a['id'])
        self.assertEqual(corrected['exif_datetime_original'],'2026:09:20 21:49:52')
        self.assertEqual(corrected['captured_at_utc'],'2027-08-05T10:42:00Z')
    def test_portrait_members_and_photographer_independent(self):
        a=self.store.import_file(self.image())['asset']
        self.store.put('assets',{'people':[self.people[1]],'photographer_person_id':self.people[0]},id=a['id'])
        m=self.memory(photos=[{'asset_id':a['id'],'display_level':'highlight','is_cover':1}])
        self.assertEqual(len(m['people']),2);self.assertEqual(self.store.get('assets',a['id'])['people'],[self.people[1]])
    def test_primary_owner_reference_caption_and_atomic_rollback(self):
        a=self.store.import_file(self.image())['asset']
        m=self.memory(photos=[{'asset_id':a['id'],'display_level':'highlight','is_cover':1,'caption':'第一段故事的照片备注'}])
        with self.assertRaises(Problem):self.memory(photos=[{'asset_id':a['id'],'display_level':'highlight','is_cover':1}])
        n=self.memory(photos=[{'asset_id':a['id'],'display_level':'highlight','is_cover':1,'relation_kind':'reference','caption':'另一段备注'}])
        self.assertNotEqual(m['photos'][0]['caption'],n['photos'][0]['caption'])
        with self.assertRaises(Problem):self.store.put('memories',{'summary':'不应提交','photos':[{'asset_id':a['id'],'display_level':'archive','is_cover':1}]},id=m['id'])
        self.assertEqual(self.store.get('memories',m['id'])['summary'],m['summary'])
    def test_cover_is_selected_not_just_first_highlight(self):
        a=self.store.import_file(self.image())['asset'];b=self.store.import_file(self.image('second.jpg','blue'))['asset']
        m=self.memory(photos=[{'asset_id':a['id'],'display_level':'highlight','is_cover':0},{'asset_id':b['id'],'display_level':'highlight','is_cover':1}])
        self.assertTrue(self.store.feed()['events'][0]['photos'][1]['cover'])
    def test_notes_keep_ids_authors_and_order_on_edit(self):
        m=self.memory(notes=[{'body':'我的故事','author_id':self.people[0],'is_primary':1,'status':'published'},{'body':'伙伴的感想','author_id':self.people[1],'status':'published'}])
        notes=m['notes'];notes[1]['body']='修改后的感想'
        n=self.store.put('memories',{'notes':notes},id=m['id'])
        self.assertEqual([x['id'] for x in n['notes']],[x['id'] for x in m['notes']]);self.assertEqual(n['notes'][1]['author_id'],self.people[1])
    def test_milestone_person_city_and_confirmation(self):
        m=self.memory(place_id=self.cities['示例地点甲'],place_confirmation='confirmed',milestones=[{'kind':'first_visit','label':'伙伴第一次到示例地点甲','person_id':self.people[1],'place_id':self.cities['示例地点甲']}])
        self.assertFalse(self.store.feed()['events'][0]['newCity'])
        ks=m['milestones'];ks[0].update(is_confirmed=1,confirmed_by=self.people[1]);self.store.put('memories',{'milestones':ks},id=m['id'])
        self.assertTrue(self.store.feed()['events'][0]['newCity'])
    def test_solo_memory_cannot_confirm_joint_milestone(self):
        with self.assertRaises(Problem):self.memory(people=[self.people[0]],milestones=[{'kind':'first','label':'共同第一次','is_confirmed':1,'confirmed_by':self.people[0]}])
    def test_soft_delete_restore_keeps_photo_note_identity(self):
        a=self.store.import_file(self.image())['asset'];m=self.memory(photos=[{'asset_id':a['id'],'display_level':'highlight','is_cover':1}],notes=[{'body':'留存故事','is_primary':1,'status':'published'}])
        self.store.remove('memories',m['id']);self.assertEqual(self.store.feed()['events'],[])
        self.assertTrue(self.store.media(a['id'],'original')[0].exists())
        self.store.remove('memories',m['id'],restore=True)
        self.assertEqual(self.store.get('memories',m['id'])['notes'][0]['id'],m['notes'][0]['id'])
    def test_referenced_container_and_original_cannot_delete(self):
        a=self.store.import_file(self.image())['asset'];m=self.memory(photos=[{'asset_id':a['id'],'display_level':'highlight','is_cover':1}])
        with self.assertRaises(Problem):self.store.remove('assets',a['id'])
        with self.assertRaises(Problem):self.store.remove('life_periods',self.stage)
        self.store.remove('memories',m['id'])
        with self.assertRaises(Problem):self.store.remove('assets',a['id'])
    def test_reorder_stops_preserves_ids_and_memories(self):
        a=self.activity();stops=[self.store.put('activity_stops',{'activity_id':a['id'],'sequence_no':i,'place_id':self.cities['示例地点甲'],'people':self.people}) for i in range(1,4)]
        self.memory(activity_id=a['id'],life_period_id=None,stop_id=stops[0]['id'])
        order=[s['id'] for s in reversed(stops)];self.store.reorder_stops(a['id'],order)
        self.assertEqual([s['id'] for s in self.store.get('activities',a['id'])['stops']],order)
        with self.assertRaises(Problem):self.store.reorder_stops(a['id'],order[:2])
    def test_complete_backup_restore_including_unicode(self):
        a=self.store.import_file(self.image('照片.jpg'))['asset'];m=self.memory(title='一段中文记忆🌅',photos=[{'asset_id':a['id'],'display_level':'highlight','is_cover':1,'caption':'这张照片的备注'}],notes=[{'body':'多行故事\n第二行','is_primary':1,'status':'published'}])
        backup=self.store.backup();other=Store(self.base/'恢复到新目录');result=other.restore_backup(backup['path'])
        self.assertTrue(result['restored']);self.assertTrue(other.check()['ok'])
        restored=other.get('memories',m['id']);self.assertEqual(restored['notes'][0]['body'],'多行故事\n第二行')
        self.assertEqual(restored['photos'][0]['caption'],'这张照片的备注');self.assertTrue(other.media(a['id'],'display')[0].exists())
    def test_backup_restore_closes_every_database_connection(self):
        asset=self.store.import_file(self.image('备份照片.jpg'))['asset']
        memory=self.memory(photos=[{'asset_id':asset['id'],'display_level':'highlight','is_cover':1}])
        other=Store(self.base/'连接释放恢复')
        connections=[];connect=sqlite3.connect
        def retain_connection(*args,**kwargs):
            connection=connect(*args,**kwargs);connections.append(connection)
            return connection
        # Retain references so garbage collection cannot hide an unclosed SQLite handle.
        with patch('ourverse.core.sqlite3.connect',side_effect=retain_connection):
            backup=self.store.backup();result=other.restore_backup(backup['path'])
        self.assertTrue(result['restored']);self.assertEqual(other.get('memories',memory['id'])['id'],memory['id'])
        self.assertTrue(other.check()['ok']);self.assertTrue(connections)
        for connection in connections:
            with self.assertRaises(sqlite3.ProgrammingError):connection.execute('SELECT 1')
        self.assertEqual(list(other.root.glob('ourverse-restore-*')),[])
    def test_corrupt_backup_never_replaces_current_records(self):
        m=self.memory();bad=self.base/'bad.ovbackup'
        with tarfile.open(bad,'w:gz') as tar:
            raw=b'{"format":"OurVerseBackup","version":1,"files":{"data/ourverse.sqlite3":"bad"}}'
            info=tarfile.TarInfo('manifest.json');info.size=len(raw);tar.addfile(info,io.BytesIO(raw))
        with self.assertRaises(Problem):self.store.restore_backup(bad)
        self.assertEqual(self.store.get('memories',m['id'])['title'],m['title'])

    def test_transparent_png_preview_appearance_survives_restore(self):
        photo=self.base/'transparent.png';Image.new('RGBA',(64,64),(200,80,30,0)).save(photo)
        asset=self.store.import_file(photo)['asset'];before=Image.open(self.store.media(asset['id'],'display')[0]).getpixel((32,32))
        backup=self.store.backup();self.store.restore_backup(backup['path'])
        after=Image.open(self.store.media(asset['id'],'display')[0]).getpixel((32,32))
        self.assertEqual(before,after);self.assertTrue(all(channel>245 for channel in after))

    def test_demo_backup_cannot_overwrite_live_project(self):
        memory=self.memory();demo=Store(self.base/'demo',demo=True,bootstrap=False)
        backup=demo.backup()
        with self.assertRaises(Problem) as error:self.store.restore_backup(backup['path'])
        self.assertEqual(error.exception.code,'backup_project')
        self.assertEqual(self.store.get('memories',memory['id'])['title'],memory['title'])
        self.assertEqual(self.store.backups(),[])

    def test_valid_hash_incomplete_database_rejected_before_overwrite(self):
        memory=self.memory();candidate=self.base/'incomplete.sqlite3'
        with contextlib.closing(sqlite3.connect(candidate)) as connection,connection:
            connection.executescript('CREATE TABLE assets(original_relpath TEXT,sha256 TEXT); PRAGMA user_version=2;')
        data=candidate.read_bytes();manifest={'format':'OurVerseBackup','version':1,'files':{'data/ourverse.sqlite3':hashlib.sha256(data).hexdigest()}}
        bad=self.base/'incomplete.ovbackup'
        with tarfile.open(bad,'w:gz') as tar:
            for name,content in [('manifest.json',json.dumps(manifest).encode()),('data/ourverse.sqlite3',data)]:
                info=tarfile.TarInfo(name);info.size=len(content);tar.addfile(info,io.BytesIO(content))
        with self.assertRaises(Problem):self.store.restore_backup(bad)
        self.assertEqual(self.store.get('memories',memory['id'])['title'],memory['title'])
        self.assertEqual(self.store.backups(),[])
    def test_backup_path_traversal_rejected(self):
        bad=self.base/'unsafe.ovbackup'
        with tarfile.open(bad,'w:gz') as tar:
            info=tarfile.TarInfo('../escape.txt');info.size=1;tar.addfile(info,io.BytesIO(b'x'))
        with self.assertRaises(Problem):self.store.restore_backup(bad)
        self.assertFalse((self.store.root.parent/'escape.txt').exists())
    def test_integrity_finds_altered_original(self):
        a=self.store.import_file(self.image())['asset'];self.store.media(a['id'],'original')[0].write_bytes(b'altered')
        self.assertFalse(self.store.check()['ok'])
        with self.assertRaises(Problem):self.store.backup()
    def test_import_batch_retry_preserves_provenance(self):
        folder=self.base/'输入';folder.mkdir();self.image().replace(folder/'a.jpg');result=self.store.import_batch([folder]);again=self.store.import_batch([folder],batch_id=result['batch_id'])
        self.assertTrue(again['results'][0]['duplicate'])
        self.assertEqual(len(self.store.import_history()[0]['items']),1)
    def test_heic_preview_actual_decoder(self):
        p=self.base/'iphone.heic'
        Image.new('RGB',(160,120),'green').save(p,format='HEIF')
        result=self.store.import_file(p)['asset']
        self.assertEqual(result['processing_state'],'ready');self.assertTrue(self.store.media(result['id'],'display')[0].is_file())
    def test_cli_default_draft_and_json_exit_errors(self):
        script=Path(__file__).parents[1]/'ourverse.py';draft=self.base/'draft.json';draft.write_text(json.dumps({'title':'智能体草稿','summary':'先确认','life_period_id':self.stage,'people':self.people,'time_start':'2027-08-05','status':'published'}))
        cmd=[sys.executable,str(script),'--root',str(self.store.root)]
        r=subprocess.run(cmd+['put','memories','--json',str(draft)],capture_output=True,text=True)
        self.assertEqual(r.returncode,0,r.stdout+r.stderr);saved=json.loads(r.stdout);self.assertEqual(saved['status'],'draft');self.assertEqual(saved['time_confirmation'],'suggested')
        r=subprocess.run(cmd+['put','memories','--id',saved['id'],'--json',str(draft),'--publish','--confirm'],capture_output=True,text=True)
        self.assertEqual(r.returncode,0,r.stdout+r.stderr)
        r=subprocess.run(cmd+['get','memories','not-found'],capture_output=True,text=True);self.assertEqual(r.returncode,2);self.assertEqual(json.loads(r.stdout)['error']['code'],'not_found')
    def test_cli_missing_stop_place_returns_validation_and_field(self):
        a=self.activity();script=Path(__file__).parents[1]/'ourverse.py'
        r=subprocess.run([sys.executable,str(script),'--root',str(self.store.root),'put','activity_stops','--json','-'],
            input=json.dumps({'activity_id':a['id'],'sequence_no':1}),capture_output=True,text=True)
        self.assertEqual(r.returncode,2);error=json.loads(r.stdout)['error']
        self.assertEqual(error['code'],'validation');self.assertEqual(error['details']['field'],'place_id')
        self.assertEqual(self.store.list('activity_stops'),[])

class HTTPTests(DomainTests):
    # Reuse the full domain suite with a running HTTP server, proving concurrent service coexistence.
    def setUp(self):
        super().setUp();self.server=Server(('127.0.0.1',0),self.store)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.url='http://127.0.0.1:'+str(self.server.server_port)
    def tearDown(self):self.server.shutdown();self.server.server_close();super().tearDown()
    def request(self,path,method='GET',body=None,headers=None):
        hdr={'Authorization':'Bearer '+self.store.token,**(headers or {})}
        if isinstance(body,dict):body=json.dumps(body).encode();hdr['Content-Type']='application/json'
        return urlopen(Request(self.url+path,data=body,headers=hdr,method=method),timeout=20)
    def test_http_create_publish_and_media(self):
        a=self.store.import_file(self.image())['asset']
        body={'title':'HTTP记忆','summary':'接口创建','life_period_id':self.stage,'people':self.people,'status':'published','photos':[{'asset_id':a['id'],'display_level':'highlight','is_cover':1}]}
        with self.request('/api/v1/memories','POST',body) as r:m=json.load(r)
        with self.request('/api/v1/feed') as r:self.assertEqual(json.load(r)['events'][0]['id'],m['id'])
        with self.request(a['display_url']) as r:self.assertEqual(r.headers['Content-Type'],'image/jpeg');self.assertGreater(len(r.read()),100)
    def test_http_unauthenticated_and_cross_origin_denied(self):
        with self.assertRaises(HTTPError) as cm:urlopen(self.url+'/api/v1/bundle')
        self.assertEqual(cm.exception.code,401)
        with self.assertRaises(HTTPError) as cm:self.request('/api/v1/bundle',headers={'Origin':'https://evil.example'})
        self.assertEqual(cm.exception.code,403)
    def test_http_raw_photo_upload_and_invalid_fields(self):
        with self.request('/api/v1/assets/upload?filename=photo.jpg','POST',self.image().read_bytes()) as r:self.assertEqual(json.load(r)['asset']['processing_state'],'ready')
        with self.assertRaises(HTTPError) as cm:self.request('/api/v1/people','POST',{'display_name':'x','role':'other','made_up':'bad'})
        self.assertEqual(cm.exception.code,422)
    def test_http_stop_validation_and_duplicate_errors_are_actionable(self):
        a=self.activity();body={'activity_id':a['id'],'sequence_no':1,'place_id':None}
        with self.assertRaises(HTTPError) as result:self.request('/api/v1/activity_stops','POST',body)
        self.assertEqual(result.exception.code,422)
        self.assertEqual(json.load(result.exception)['error']['details']['field'],'place_id')
        with self.request('/api/v1/activity_stops','POST',{**body,'place_id':self.cities['示例城市']}) as r:first=json.load(r)
        with self.assertRaises(HTTPError) as result:self.request('/api/v1/activity_stops','POST',{**body,'place_id':self.cities['示例地点甲']})
        self.assertEqual(result.exception.code,409);error=json.load(result.exception)['error']
        self.assertIn('示例城市',error['message']);self.assertEqual(error['details']['existing_id'],first['id'])
        self.assertEqual(len(self.store.list('activity_stops')),1)
    def test_http_path_import_requires_agent_authorization(self):
        token=self.store.token;cookie={'Cookie':'ourverse_session='+token,'Authorization':''}
        with self.assertRaises(HTTPError) as cm:self.request('/api/v1/import-folder','POST',{'paths':[str(self.image())]},cookie)
        self.assertEqual(cm.exception.code,401)

    def test_http_keepalive_actions_then_bundle(self):
        import http.client
        batch=self.store.import_batch([self.image()])
        memory=self.memory();self.store.remove('memories',memory['id'])
        client=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=10)
        headers={'Authorization':'Bearer '+self.store.token,'Content-Type':'application/json'}
        try:
            for route in ('backup','imports/'+batch['batch_id']+'/finish','memories/'+memory['id']+'/restore'):
                client.request('POST','/api/v1/'+route,body='{}',headers=headers)
                response=client.getresponse();result=json.loads(response.read())
                self.assertIn(response.status,(200,201));self.assertNotIn('error',result)
                client.request('GET','/api/v1/bundle',headers=headers)
                response=client.getresponse();self.assertEqual(response.status,200)
                self.assertIn('memories',json.loads(response.read()))
        finally:client.close()

if __name__=='__main__':
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(DomainTests)
    suite.addTests(HTTPTests(name) for name in HTTPTests.__dict__ if name.startswith('test_http_'))
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)
