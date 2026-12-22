"""Shared local domain service. HTTP and CLI use this exact implementation."""
from __future__ import annotations
import contextlib
import hashlib
import io
import json
import mimetypes
import os
import re
import secrets
import shutil
import sqlite3
import tarfile
import tempfile
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from PIL import Image, ImageOps, UnidentifiedImageError
try:
    from pillow_heif import register_heif_opener
    register_heif_opener()
except ImportError:
    pass

VERSION = '1.2.1'
ENTITIES = {'people','places','life_periods','activities','activity_stops','memories','assets'}
PEOPLE_LINKS = {'life_periods':('life_period_people','life_period_id'),
                'activities':('activity_people','activity_id'),
                'activity_stops':('stop_people','stop_id'),
                'memories':('memory_people','memory_id'),'assets':('asset_people','asset_id')}
TIME_ENTITIES = {'life_periods','activities','activity_stops','memories'}
PHOTO_EXTS = {'.jpg','.jpeg','.png','.webp','.gif','.tif','.tiff','.bmp','.heic','.heif','.cr3'}
MAX_IMAGE_BYTES = 150 * 1024 * 1024
Image.MAX_IMAGE_PIXELS = 100_000_000

class Problem(Exception):
    def __init__(self, message, code='validation', status=422, details=None):
        super().__init__(message)
        self.message, self.code, self.status, self.details = message, code, status, details
    def json(self):
        return {'error':{'code':self.code,'message':self.message,'details':self.details}}

def now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')

def uid():
    return str(uuid.uuid4())


def open_photo(path):
    """Decode display pixels; a CR3 original is retained, using its embedded JPEG."""
    path=Path(path)
    if path.suffix.lower()!='.cr3':return Image.open(path)
    data=path.read_bytes()
    if data[4:8]!=b'ftyp' or b'crx ' not in data[:32]:
        raise ValueError('不是可识别的 Canon CR3 文件。')
    best=None;area=0;offset=0
    while True:
        start=data.find(b'\xff\xd8\xff',offset)
        if start<0:break
        end=data.find(b'\xff\xd9',start+3)
        offset=start+3
        if end<0:continue
        candidate=data[start:end+2]
        try:
            with Image.open(io.BytesIO(candidate)) as image:
                size=image.width*image.height
                if size>area and image.width>=160 and image.height>=160:
                    image.verify()
                    best=candidate;area=size
        except (OSError,ValueError,Image.DecompressionBombError):continue
    if best is None:raise ValueError('CR3 原件已保留，但没有可读取的内嵌预览。')
    return Image.open(io.BytesIO(best))

def precision(raw):
    if not raw:
        return 'unknown'
    return {4:'year',7:'month',10:'day',16:'minute',19:'second'}.get(len(raw),'invalid')

def time_window(raw, level, zone='Asia/Shanghai'):
    if level=='unknown' and raw is None:
        return None,None
    formats={'year':r'\d{4}','month':r'\d{4}-\d{2}','day':r'\d{4}-\d{2}-\d{2}',
             'minute':r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}',
             'second':r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}'}
    if level not in formats or not isinstance(raw,str) or not re.fullmatch(formats[level],raw):
        raise Problem('时间值与精度不一致；支持年、年月、日期、分钟或秒。')
    try:
        z=ZoneInfo(zone)
        if level=='year':
            start=datetime(int(raw),1,1); end=start.replace(year=start.year+1)
        elif level=='month':
            y,m=map(int,raw.split('-'));start=datetime(y,m,1)
            end=datetime(y+(m==12),1 if m==12 else m+1,1)
        else:
            start=datetime.fromisoformat(raw)
            end=start+{'day':timedelta(days=1),'minute':timedelta(minutes=1),'second':timedelta(seconds=1)}[level]
        # Ambiguous or nonexistent wall time requires explicit correction, not silent fold selection.
        for dt in (start,end):
            if dt.replace(tzinfo=z,fold=0).utcoffset()!=dt.replace(tzinfo=z,fold=1).utcoffset():
                raise Problem('该当地时间处于夏令时跳变或重叠，请改用明确的时间或 UTC 时区。')
            if dt.replace(tzinfo=z).astimezone(timezone.utc).astimezone(z).replace(tzinfo=None)!=dt:
                raise Problem('该当地时间不存在，请核对时区与时间。')
        convert=lambda x:x.replace(tzinfo=z).astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        return convert(start),convert(end)
    except (ValueError,OverflowError,ZoneInfoNotFoundError,TypeError) as e:
        raise Problem('日期或时区无效，请检查后再保存。',details=str(e))

def normalized_clock(record, incoming):
    start=record.get('time_start') or None;end=record.get('time_end') or None
    sp=incoming.get('time_start_precision',precision(start)) if 'time_start' in incoming else record.get('time_start_precision',precision(start))
    ep=incoming.get('time_end_precision',precision(end)) if 'time_end' in incoming else record.get('time_end_precision',precision(end))
    sp='unknown' if start is None else sp;ep='unknown' if end is None else ep
    zone=record.get('time_zone') or 'Asia/Shanghai'
    try: ZoneInfo(zone)
    except (ZoneInfoNotFoundError,ValueError): raise Problem('时区无效。')
    kind=record.get('time_kind') or ('point' if not end else 'span')
    if end and not start: raise Problem('填写结束时间前请先填写开始时间。')
    if kind=='point' and (end or record.get('is_ongoing')): raise Problem('时间点不能同时设置结束时间或仍在持续。')
    if record.get('is_ongoing') and end: raise Problem('仍在持续时请清空结束时间。')
    lower,upper=time_window(start,sp,zone)
    if end:
        end_lower,upper=time_window(end,ep,zone)
        if end_lower < lower: raise Problem('结束时间不能早于开始时间。')
    if record.get('is_ongoing'): upper=None
    return dict(time_start=start,time_end=end,time_start_precision=sp,time_end_precision=ep,
                time_zone=zone,time_kind=kind,time_range_start_utc=lower,time_range_end_utc=upper,
                time_confirmation=record.get('time_confirmation','unknown') if start else 'unknown',
                time_source=record.get('time_source','unknown') if start else 'unknown')

class Store:
    def __init__(self, root, *, demo=False, bootstrap=True):
        self.root=Path(root).expanduser().resolve()
        self.root.mkdir(parents=True,exist_ok=True)
        self.dbpath=self.root/'data'/'ourverse.sqlite3'
        self.dbpath.parent.mkdir(parents=True,exist_ok=True)
        self.lock=threading.RLock();self.demo=demo
        for folder in ('media/originals','media/derived','backups'):
            (self.root/folder).mkdir(parents=True,exist_ok=True)
        self.token_path=self.root/'.agent-token'
        if not self.token_path.exists():
            fd=os.open(self.token_path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
            with os.fdopen(fd,'w') as f:f.write(secrets.token_urlsafe(36))
        self.token=self.token_path.read_text(encoding='utf-8').strip()
        with self.connect() as c:
            if not c.execute("SELECT name FROM sqlite_master WHERE name='memories'").fetchone():
                c.executescript((Path(__file__).parent/'schema.sql').read_text(encoding='utf-8'))
            if c.execute('PRAGMA user_version').fetchone()[0] > 2:
                raise Problem('数据库版本高于当前程序，请使用较新程序。','version',409)
            c.executescript('''CREATE TABLE IF NOT EXISTS app_settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS audit_log(id TEXT PRIMARY KEY,entity TEXT NOT NULL,entity_id TEXT,
                    action TEXT NOT NULL,origin TEXT NOT NULL,changed_at TEXT NOT NULL,snapshot_json TEXT);
                PRAGMA user_version=2;''')
        if bootstrap and not self.list('people'):
            self.initialize()

    @contextlib.contextmanager
    def connect(self,write=False):
        with self.lock:
            c=sqlite3.connect(self.dbpath,timeout=30)
            c.row_factory=sqlite3.Row
            c.execute('PRAGMA foreign_keys=ON');c.execute('PRAGMA busy_timeout=30000')
            try:
                if write:c.execute('BEGIN IMMEDIATE')
                yield c
                c.commit()
            except Exception:
                c.rollback();raise
            finally:c.close()

    def initialize(self):
        # Editable placeholders for a new local library.
        pids={}
        for name in ('示例城市','示例地点甲','示例地点乙'):
            pids[name]=self.put('places',{'name':name,'kind':'city','confirmation':'confirmed'})['id']
        people=[]
        for role,name,home in [('me','我','示例地点甲'),('partner','伙伴','示例地点乙')]:
            people.append(self.put('people',{'display_name':name,'role':role,'home_place_id':pids[home]})['id'])
        self.put('life_periods',{'title':'示例生活阶段','usual_place_id':pids['示例城市'],'people':people,
                               'description':'可在工作室修改地点、人物和阶段。','is_ongoing':1})

    def setting(self,key,default=None):
        with self.connect() as c:
            r=c.execute('SELECT value FROM app_settings WHERE key=?',(key,)).fetchone()
            return json.loads(r[0]) if r else default

    def settings(self,updates=None):
        allowed={'title','relationship_start','display_timezone','home_cover_asset_id'}
        if updates is not None:
            if not isinstance(updates,dict) or set(updates)-allowed:raise Problem('设置字段无效。')
            if updates.get('relationship_start'):time_window(updates['relationship_start'],'day')
            if 'display_timezone' in updates:
                try:ZoneInfo(updates['display_timezone'])
                except Exception:raise Problem('展示时区无效。')
            with self.connect(True) as c:
                if 'home_cover_asset_id' in updates:
                    asset_id=updates['home_cover_asset_id']
                    if asset_id is not None:
                        if not isinstance(asset_id,str) or not asset_id:raise Problem('请选择有效的首页封面照片。')
                        asset=self._active(c,'assets',asset_id)
                        if asset['processing_state']!='ready':raise Problem('首页封面需要已生成预览的照片。')
                for key,value in updates.items():
                    c.execute('INSERT INTO app_settings VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',
                              (key,json.dumps(value,ensure_ascii=False)))
        return {k:self.setting(k,v) for k,v in {'title':'OurVerse','relationship_start':None,'display_timezone':'Asia/Shanghai','home_cover_asset_id':None}.items()}

    def _entity(self,entity):
        if entity not in ENTITIES:raise Problem('不支持的对象类型。','not_found',404)

    def _active(self,c,table,id):
        r=c.execute(f'SELECT * FROM {table} WHERE id=? AND deleted_at IS NULL',(id,)).fetchone()
        if not r:raise Problem('关联对象不存在或已在回收站：'+table,'reference',422,{'id':id})
        return dict(r)

    def _people(self,c,entity,id):
        table,col=PEOPLE_LINKS[entity]
        return [r[0] for r in c.execute(f'SELECT person_id FROM {table} WHERE {col}=? ORDER BY person_id',(id,))]

    def _read(self,c,entity,row):
        r=dict(row);r['people']=self._people(c,entity,r['id']) if entity in PEOPLE_LINKS else []
        if entity=='assets':
            suffix='?project=demo' if self.demo else ''
            r['thumb_url']=f'/media/{r["id"]}/thumbnail{suffix}'
            r['display_url']=f'/media/{r["id"]}/display{suffix}'
            r['original_url']=f'/media/{r["id"]}/original{suffix}'
            r['usage_count']=c.execute('SELECT count(*) FROM memory_assets WHERE asset_id=?',(r['id'],)).fetchone()[0]
        if entity=='memories':
            r['photos']=[dict(x) for x in c.execute('SELECT * FROM memory_assets WHERE memory_id=? ORDER BY sort_order,asset_id',(r['id'],))]
            r['notes']=[dict(x) for x in c.execute('SELECT * FROM memory_notes WHERE memory_id=? AND deleted_at IS NULL ORDER BY sort_order,created_at',(r['id'],))]
            r['milestones']=[dict(x) for x in c.execute('SELECT * FROM memory_milestones WHERE memory_id=? AND deleted_at IS NULL ORDER BY created_at',(r['id'],))]
            context=c.execute('SELECT effective_place_id,effective_place_source,effective_place_confirmation,activity_title,life_period_title FROM memory_context WHERE id=?',(r['id'],)).fetchone()
            if context:r.update(dict(context))
        if entity=='activities':
            r['stops']=[self._read(c,'activity_stops',x) for x in c.execute('SELECT * FROM activity_stops WHERE activity_id=? AND deleted_at IS NULL ORDER BY sequence_no',(r['id'],))]
            r['memory_count']=c.execute('SELECT count(*) FROM memories WHERE activity_id=? AND deleted_at IS NULL',(r['id'],)).fetchone()[0]
        return r

    def list(self,entity,*,deleted=False):
        self._entity(entity)
        with self.connect() as c:
            where='deleted_at IS NOT NULL' if deleted else 'deleted_at IS NULL'
            rows=c.execute(f'SELECT * FROM {entity} WHERE {where} ORDER BY created_at,id').fetchall()
            return [self._read(c,entity,r) for r in rows]

    def get(self,entity,id,*,deleted=False):
        self._entity(entity)
        with self.connect() as c:
            r=c.execute(f'SELECT * FROM {entity} WHERE id=?',(id,)).fetchone()
            if not r or (r['deleted_at'] and not deleted):raise Problem('记录不存在。','not_found',404)
            return self._read(c,entity,r)

    def _descendant(self,c,child,parent):
        seen=set()
        while child and child not in seen:
            if child==parent:return True
            seen.add(child)
            row=c.execute('SELECT parent_id FROM places WHERE id=?',(child,)).fetchone()
            child=row[0] if row else None
        return False

    def _within(self,child,parent):
        if not parent:return
        a,b=child.get('time_range_start_utc'),child.get('time_range_end_utc')
        x,y=parent.get('time_range_start_utc'),parent.get('time_range_end_utc')
        coarse={'year','month'}
        if child.get('time_start_precision') in coarse or parent.get('time_start_precision') in coarse:
            if (a and y and a>=y) or (b and x and b<=x):raise Problem('粗精度时间与所选活动 / 停留站不相交，请核对归属。')
            return
        if a and x and a<x:raise Problem('发生时间早于所选活动 / 停留站，请核对时间或归属。')
        if b and y and b>y:raise Problem('发生时间超出所选活动 / 停留站，请核对时间或归属。')

    def _validate(self,c,entity,r,extra):
        if entity=='activity_stops':
            if not r.get('activity_id'):
                raise Problem('请选择这一站所属的活动。',details={'field':'activity_id'})
            if not r.get('place_id'):
                raise Problem('请选择停留地点；没有所需城市时，可点击“新增城市 / 地点”。',details={'field':'place_id'})
            sequence=r.get('sequence_no')
            if isinstance(sequence,bool) or not isinstance(sequence,int) or not 0<sequence<2**63:
                raise Problem('站次顺序号须为大于 0 的整数。',details={'field':'sequence_no'})
            occupied=c.execute('''SELECT s.id,p.name FROM activity_stops s JOIN places p ON p.id=s.place_id
                WHERE s.activity_id=? AND s.sequence_no=? AND s.id<>? AND s.deleted_at IS NULL''',
                (r['activity_id'],sequence,r['id'])).fetchone()
            if occupied:
                next_no=c.execute('''SELECT COALESCE(MAX(sequence_no),0)+1 FROM activity_stops
                    WHERE activity_id=? AND deleted_at IS NULL''',(r['activity_id'],)).fetchone()[0]
                raise Problem(f'这个活动已有第 {sequence} 站“{occupied["name"]}”。可改用第 {next_no} 站，或编辑已有站次。',
                    'constraint',409,{'field':'sequence_no','existing_id':occupied['id'],'next_sequence_no':next_no})
        for key in ('title','name','display_name'):
            if key=='title' and entity=='activity_stops':continue
            if key in r and not str(r[key] or '').strip():raise Problem('标题 / 名称不能为空。')
        if entity in TIME_ENTITIES:r.update(normalized_clock(r,extra['incoming']))
        if entity in PEOPLE_LINKS:
            for pid in extra['people']:self._active(c,'people',pid)
        # All named references must exist and be active.
        references={'place_id':'places','usual_place_id':'places','home_place_id':'places','parent_id':'places',
                    'life_period_id':'life_periods','activity_id':'activities','cover_asset_id':'assets',
                    'photographer_person_id':'people','capture_place_id':'places','created_by':'people'}
        for key,table in references.items():
            if r.get(key):self._active(c,table,r[key])
        if entity=='places':
            if r.get('parent_id') and self._descendant(c,r['parent_id'],r['id']):raise Problem('地点上级不能形成循环。')
            for key in ('latitude','longitude'):
                if r.get(key) is not None:r[key]=float(r[key])
            if (r.get('latitude') is None)!=(r.get('longitude') is None):raise Problem('经纬度需要一起填写或一起清空。')
            if r.get('latitude') is None:r['coordinate_precision']='unknown'
            elif r.get('coordinate_precision','unknown')=='unknown':raise Problem('填写坐标后请选择坐标精度。')
        if entity=='activity_stops':
            parent=self._active(c,'activities',r['activity_id'])
            allowed=set(self._people(c,'activities',r['activity_id']))
            if not set(extra['people'])<=allowed:raise Problem('这一站的参与者须在活动名单中。')
            self._within(r,parent)
        if entity=='memories':
            if r.get('activity_id') and r.get('life_period_id'):raise Problem('请只选择活动或直接生活阶段中的一项。')
            parent=None;allowed=None
            if r.get('stop_id'):
                stop=self._active(c,'activity_stops',r['stop_id'])
                if stop['activity_id']!=r.get('activity_id'):raise Problem('停留站不属于所选活动。')
                parent=stop;allowed=set(self._people(c,'activity_stops',stop['id']))
                if r.get('place_id') and not self._descendant(c,r['place_id'],stop['place_id']):
                    raise Problem('记忆地点需属于所选停留站；跨城请更换站次或选择活动总览。')
            elif r.get('activity_id'):
                parent=self._active(c,'activities',r['activity_id']);allowed=set(self._people(c,'activities',r['activity_id']))
            if allowed is not None and not set(extra['people'])<=allowed:raise Problem('记忆参与者须在所选活动 / 站名单中。')
            self._within(r,parent)
            if not r.get('place_id'):r['place_confirmation']='unknown'
            if r.get('status')=='published':
                if not r.get('summary','').strip():raise Problem('发布前请填写一句概括。')
                # A historical collection may have unknown attendance. Keep an
                # empty list visible as unknown rather than inventing a person.
                if not (r.get('activity_id') or r.get('life_period_id')):raise Problem('发布前请选择生活阶段或活动。')
                if r.get('time_start') and r.get('time_confirmation')!='confirmed' and not self.demo:
                    raise Problem('发布前请确认记忆发生时间；也可清空后保留待补时间。')
                if extra['photos'] and not any(x.get('is_cover') and x.get('display_level')=='highlight' for x in extra['photos']):
                    raise Problem('带照片的记忆需要一张精选封面。')
            for photo in extra['photos']:
                asset=self._active(c,'assets',photo.get('asset_id'))
                if r.get('status')=='published' and photo.get('is_cover') and asset['processing_state']!='ready':
                    raise Problem('封面照片尚不可预览，请选择已处理照片。')
                if photo.get('caption_author_id'):self._active(c,'people',photo['caption_author_id'])
            for note in extra['notes']:
                if not str(note.get('body','')).strip():raise Problem('正文或感想不能为空。')
                if note.get('author_id'):self._active(c,'people',note['author_id'])
            for k in extra['milestones']:
                if not str(k.get('label','')).strip():raise Problem('里程碑需要文字标签。')
                if k.get('person_id'):
                    if k['person_id'] not in extra['people']:raise Problem('里程碑的主体须为记忆参与者。')
                elif k.get('is_confirmed'):
                    protagonists={x[0] for x in c.execute("SELECT id FROM people WHERE role IN ('me','partner') AND deleted_at IS NULL")}
                    if not protagonists<=set(extra['people']):raise Problem('共同里程碑需两位主角都参与。')
                if k.get('place_id'):self._active(c,'places',k['place_id'])
                if k.get('kind')=='first_visit' and not k.get('place_id'):raise Problem('首访里程碑需要选择地点。')
                if k.get('is_confirmed'):
                    if not k.get('confirmed_by'):raise Problem('确认里程碑时请选择确认者。')
                    self._active(c,'people',k['confirmed_by']);k['confirmed_at']=k.get('confirmed_at') or now()
            # Referenced photos may keep their own capture dates outside the event; no forced rewrite.
        if entity=='assets':
            if not r.get('capture_place_id'):r['capture_place_confirmation']='unknown'
            raw=r.get('captured_at_local') or None;r['captured_at_local']=raw
            level=extra['incoming'].get('captured_precision',precision(raw)) if 'captured_at_local' in extra['incoming'] else r.get('captured_precision',precision(raw))
            r['captured_precision']='unknown' if raw is None else level
            if raw:
                lower,_=time_window(raw,level,r.get('capture_time_zone') or 'Asia/Shanghai')
                r['captured_at_utc']=lower if r.get('capture_time_zone') and level in ('minute','second') else None
            else:r['captured_at_utc']=None;r['capture_time_confirmation']='unknown'
        # Existing child records must remain valid after editing a container or its member list.
        if entity in ('activities','activity_stops'):
            column='activity_id' if entity=='activities' else 'stop_id'
            children=c.execute(f'SELECT * FROM memories WHERE {column}=? AND deleted_at IS NULL',(r['id'],)).fetchall()
            for child in children:
                if entity=='activities' and child['stop_id']:continue
                if not set(self._people(c,'memories',child['id']))<=set(extra['people']):raise Problem('已有记忆含被移除的参与者，请先调整记忆。')
                self._within(dict(child),r)
                if entity=='activity_stops' and child['place_id'] and not self._descendant(c,child['place_id'],r['place_id']):
                    raise Problem('已有记忆地点不属于新的停留地点，请先调整记忆。')
            if entity=='activities':
                for child in c.execute('SELECT * FROM activity_stops WHERE activity_id=? AND deleted_at IS NULL',(r['id'],)):
                    if not set(self._people(c,'activity_stops',child['id']))<=set(extra['people']):raise Problem('已有停留站含被移除的参与者，请先调整站次。')
                    self._within(dict(child),r)
        if entity in ('activities','life_periods') and r.get('cover_asset_id'):
            query='m.activity_id=?' if entity=='activities' else '(m.life_period_id=? OR a.life_period_id=?)'
            params=(r['cover_asset_id'],r['id']) if entity=='activities' else (r['cover_asset_id'],r['id'],r['id'])
            if not c.execute(f'SELECT 1 FROM memory_assets ma JOIN memories m ON m.id=ma.memory_id LEFT JOIN activities a ON a.id=m.activity_id WHERE ma.asset_id=? AND {query} AND m.deleted_at IS NULL',params).fetchone():
                raise Problem('封面须来自这个活动或生活阶段内的记忆。')

    def put(self,entity,incoming,*,id=None,origin='manual'):
        self._entity(entity)
        if not isinstance(incoming,dict):raise Problem('输入须为 JSON 对象。')
        if entity=='assets' and not id:raise Problem('照片请使用导入接口。')
        try:
            with self.connect(True) as c:
                current=self._read(c,entity,self._active(c,entity,id)) if id else {}
                id=id or incoming.get('id') or uid()
                if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',id):raise Problem('ID 格式无效。')
                columns={x[1] for x in c.execute(f'PRAGMA table_info({entity})')}
                extra_keys={'people','photos','notes','milestones'}
                allowed=columns-{'created_at','updated_at','deleted_at','time_range_start_utc','time_range_end_utc','captured_at_utc'}
                if entity=='assets':allowed-= {'sha256','original_relpath','original_filename','mime_type','byte_size','width','height','processing_state','processing_error','exif_json','exif_datetime_original','exif_offset','exif_gps_latitude','exif_gps_longitude'}
                bad=set(incoming)-allowed-extra_keys
                if bad:raise Problem('未知或只读字段：'+', '.join(sorted(bad)))
                defaults={x[1]:x[4] for x in c.execute(f'PRAGMA table_info({entity})') if x[4] is not None}
                r={k:v for k,v in current.items() if k in columns}
                # SQLite constant defaults are copied for validation; audit timestamps are service generated.
                for k,v in defaults.items():
                    if k not in r and not v.startswith('('):
                        r[k]=v[1:-1] if v.startswith("'") else int(v) if v.isdigit() else v
                r.update({k:v for k,v in incoming.items() if k in columns});r['id']=id;r['updated_at']=now()
                r.setdefault('created_at',now())
                selected=incoming.get('people',current.get('people'))
                if selected is None and entity in PEOPLE_LINKS:
                    if entity=='memories':
                        parent_entity,parent_id=next(((t,r[k]) for t,k in [('activity_stops','stop_id'),('activities','activity_id'),('life_periods','life_period_id')] if r.get(k)),(None,None))
                        selected=self._people(c,parent_entity,parent_id) if parent_entity else []
                    elif entity=='activity_stops':selected=self._people(c,'activities',r.get('activity_id'))
                    else:selected=[]
                selected=selected or []
                if not isinstance(selected,list) or len(selected)!=len(set(selected)):raise Problem('参与者须为不重复的 ID 列表。')
                extra={'incoming':incoming,'people':selected,'photos':incoming.get('photos',current.get('photos',[])),
                       'notes':incoming.get('notes',current.get('notes',[])),
                       'milestones':incoming.get('milestones',current.get('milestones',[]))}
                for key in ('photos','notes','milestones'):
                    if not isinstance(extra[key],list) or any(not isinstance(x,dict) for x in extra[key]):raise Problem(key+' 须为对象列表。')
                self._validate(c,entity,r,extra)
                if entity=='activity_stops':
                    # Retained deleted stations must not block reuse of an ordinal.
                    reserved=c.execute('SELECT id FROM activity_stops WHERE activity_id=? AND sequence_no=? AND deleted_at IS NOT NULL',(r['activity_id'],r['sequence_no'])).fetchone()
                    if reserved:
                        spare=c.execute('SELECT COALESCE(MAX(sequence_no),0)+100 FROM activity_stops WHERE activity_id=?',(r['activity_id'],)).fetchone()[0]
                        c.execute('UPDATE activity_stops SET sequence_no=?,updated_at=? WHERE id=?',(spare,now(),reserved['id']))
                        self._audit(c,'activity_stops',reserved['id'],'release_deleted_ordinal',origin,{'sequence_no':spare})
                for key in r:
                    if isinstance(r[key],(dict,list)):raise Problem('字段类型无效：'+key)
                if current:
                    fields=[k for k in r if k not in ('id','created_at')]
                    c.execute(f'UPDATE {entity} SET '+','.join(k+'=?' for k in fields)+' WHERE id=?',tuple(r[k] for k in fields)+(id,))
                else:
                    fields=list(r);c.execute(f'INSERT INTO {entity}('+','.join(fields)+') VALUES ('+','.join('?' for _ in fields)+')',tuple(r.values()))
                if entity in PEOPLE_LINKS:
                    table,col=PEOPLE_LINKS[entity]
                    # Incremental membership updates preserve child composite foreign keys.
                    old=set(self._people(c,entity,id));new=set(selected)
                    for pid in old-new:c.execute(f'DELETE FROM {table} WHERE {col}=? AND person_id=?',(id,pid))
                    for pid in new-old:
                        if entity=='activity_stops':c.execute('INSERT INTO stop_people(stop_id,activity_id,person_id) VALUES (?,?,?)',(id,r['activity_id'],pid))
                        else:c.execute(f'INSERT INTO {table}({col},person_id) VALUES (?,?)',(id,pid))
                if entity=='memories':self._memory_links(c,id,extra,origin)
                self._audit(c,entity,id,'update' if current else 'create',origin,r)
            return self.get(entity,id)
        except sqlite3.IntegrityError as e:
            missing=re.search(r'NOT NULL constraint failed: \w+\.(\w+)',str(e))
            if missing:
                field=missing.group(1)
                label={'title':'名称','name':'地点名称','display_name':'显示名字','kind':'类型',
                       'activity_id':'所属活动','place_id':'停留地点','sequence_no':'站次顺序号'}.get(field,field)
                raise Problem(f'请填写必填项“{label}”后再保存。',details={'field':field})
            raise Problem('保存未完成：关联记录或唯一性要求不符合规则，请核对当前表单。','constraint',409,str(e))
        except (TypeError,ValueError,KeyError) as e:
            raise Problem('字段类型或必填信息不完整。',details=str(e))

    def _memory_links(self,c,id,extra,origin):
        c.execute('DELETE FROM memory_assets WHERE memory_id=?',(id,))
        for index,p in enumerate(extra['photos']):
            c.execute('''INSERT INTO memory_assets(memory_id,asset_id,relation_kind,display_level,is_cover,sort_order,caption,caption_author_id)
                      VALUES (?,?,?,?,?,?,?,?)''',(id,p['asset_id'],p.get('relation_kind','primary'),p.get('display_level','memory'),
                      int(bool(p.get('is_cover'))),p.get('sort_order',index),p.get('caption',''),p.get('caption_author_id')))
        # Notes / milestone IDs survive normal edits; removed entries are soft-deleted.
        for key,table in [('notes','memory_notes'),('milestones','memory_milestones')]:
            existing={r[0] for r in c.execute(f'SELECT id FROM {table} WHERE memory_id=? AND deleted_at IS NULL',(id,))}
            keep=set()
            if key=='notes':c.execute('UPDATE memory_notes SET is_primary=0 WHERE memory_id=?',(id,))
            for i,obj in enumerate(extra[key]):
                oid=obj.get('id') or uid()
                owner=c.execute(f'SELECT memory_id FROM {table} WHERE id=?',(oid,)).fetchone()
                if owner and owner[0]!=id:raise Problem('正文 / 里程碑 ID 属于另一条记忆。')
                keep.add(oid)
                if key=='notes':
                    vals={'memory_id':id,'author_id':obj.get('author_id'),'body':obj['body'],'origin':obj.get('origin',origin),
                          'is_primary':int(bool(obj.get('is_primary'))),'sort_order':obj.get('sort_order',i),
                          'status':obj.get('status','draft'),'updated_at':now(),'deleted_at':None}
                else:
                    vals={'memory_id':id,'kind':obj.get('kind','other'),'label':obj['label'],'person_id':obj.get('person_id'),
                          'place_id':obj.get('place_id'),'is_confirmed':int(bool(obj.get('is_confirmed'))),
                          'confirmed_by':obj.get('confirmed_by'),'confirmed_at':obj.get('confirmed_at'),
                          'updated_at':now(),'deleted_at':None}
                if owner:
                    c.execute(f'UPDATE {table} SET '+','.join(k+'=?' for k in vals)+' WHERE id=?',tuple(vals.values())+(oid,))
                else:
                    vals={'id':oid,**vals};c.execute(f'INSERT INTO {table}('+','.join(vals)+') VALUES ('+','.join('?' for _ in vals)+')',tuple(vals.values()))
            for oid in existing-keep:c.execute(f'UPDATE {table} SET deleted_at=?,updated_at=? WHERE id=?',(now(),now(),oid))

    def _audit(self,c,entity,id,action,origin,snapshot):
        c.execute('INSERT INTO audit_log VALUES (?,?,?,?,?,?,?)',(uid(),entity,id,action,origin,now(),json.dumps(snapshot,ensure_ascii=False)))

    def remove(self,entity,id,*,restore=False,origin='manual'):
        self._entity(entity)
        with self.connect(True) as c:
            row=c.execute(f'SELECT * FROM {entity} WHERE id=?',(id,)).fetchone()
            if not row:raise Problem('记录不存在。','not_found',404)
            if restore:
                # Revalidate parent references and membership before restoring.
                r=dict(row);extra={'incoming':{},'people':self._people(c,entity,id),
                    'photos':[],'notes':[],'milestones':[]}
                if entity=='memories':
                    full=self._read(c,entity,row)
                    extra.update({k:full[k] for k in ('photos','notes','milestones')})
                self._validate(c,entity,r,extra)
            else:
                children={'life_periods':[('activities','life_period_id'),('memories','life_period_id')],
                          'activities':[('activity_stops','activity_id'),('memories','activity_id')],
                          'activity_stops':[('memories','stop_id')]}.get(entity,[])
                for table,col in children:
                    if c.execute(f'SELECT 1 FROM {table} WHERE {col}=? AND deleted_at IS NULL',(id,)).fetchone():
                        raise Problem('请先迁移或移除这个容器下的内容。','in_use',409)
                if entity in ('places','people','assets'):
                    # Preserve every reference, including recoverable contents in the recycle bin.
                    for table in [x[0] for x in c.execute("SELECT name FROM sqlite_master WHERE type='table'")]:
                        if entity=='assets' and table in ('asset_variants','asset_people','import_items'):continue
                        for fk in c.execute(f'PRAGMA foreign_key_list({table})'):
                            if fk['table']==entity and c.execute(f'SELECT 1 FROM {table} WHERE {fk["from"]}=?',(id,)).fetchone():
                                raise Problem('这条资料仍被内容或可恢复记录引用，请先解除关联。','in_use',409)
            stamp=None if restore else now()
            c.execute(f'UPDATE {entity} SET deleted_at=?,updated_at=? WHERE id=?',(stamp,now(),id))
            self._audit(c,entity,id,'restore' if restore else 'delete',origin,dict(row))
        return {'id':id,'deleted':not restore}

    def safe_path(self,relative):
        path=(self.root/relative).resolve()
        if not path.is_relative_to(self.root):raise Problem('文件路径越界。','path',403)
        return path

    def import_file(self,source,*,batch_id=None,source_name=None,source_relpath=None,origin='manual'):
        source=Path(source)
        size=source.stat().st_size
        if not (0<size<=MAX_IMAGE_BYTES):raise Problem('单张照片须在 150 MB 以内且非空。')
        name=Path(source_name or source.name).name
        ext=Path(name).suffix.lower()
        if ext not in PHOTO_EXTS:raise Problem('请选择支持的图片文件格式。')
        h=hashlib.sha256()
        with source.open('rb') as f:
            for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
        digest=h.hexdigest()
        with self.connect() as c:existing=c.execute('SELECT id,original_relpath,deleted_at FROM assets WHERE sha256=?',(digest,)).fetchone()
        if existing:
            path=self.safe_path(existing['original_relpath'])
            if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest()!=digest:
                path.parent.mkdir(parents=True,exist_ok=True)
                repair=path.with_name(path.name+'.'+uid()+'.part')
                try:
                    shutil.copyfile(source,repair)
                    if hashlib.sha256(repair.read_bytes()).hexdigest()!=digest:raise Problem('原图修复校验失败。')
                    os.replace(repair,path)
                finally:repair.unlink(missing_ok=True)
                with self.connect(True) as c:self._audit(c,'assets',existing['id'],'repair_original',origin,{'sha256':digest})
            if existing['deleted_at']:self.remove('assets',existing['id'],restore=True,origin=origin)
            result=self.get('assets',existing['id']);duplicate=True
        else:
            id=uid();rel=f'media/originals/{digest[:2]}/{digest}{ext}';dest=self.safe_path(rel);dest.parent.mkdir(parents=True,exist_ok=True)
            temp=dest.with_name(dest.name+'.'+uid()+'.part')
            try:
                shutil.copyfile(source,temp)
                if hashlib.sha256(temp.read_bytes()).hexdigest()!=digest:raise Problem('复制后的照片校验失败。')
                os.replace(temp,dest)
            finally:temp.unlink(missing_ok=True)
            values=dict(id=id,sha256=digest,original_relpath=rel,original_filename=name,
                        mime_type=mimetypes.guess_type(name)[0] or 'application/octet-stream',byte_size=size)
            variants=[]
            try:
                with open_photo(dest) as im:
                    im.load();values['width'],values['height']=im.size
                    exif=im.getexif();raw=exif.get(36867) or exif.get(306);nested={}
                    try:nested=exif.get_ifd(34665);raw=nested.get(36867) or raw
                    except Exception:pass
                    offset=nested.get(36881) or exif.get(36881)
                    if offset:values['exif_offset']=str(offset)
                    metadata={str(k):str(v)[:4000] for k,v in exif.items()}
                    if nested:metadata['ExifIFD']={str(k):str(v)[:4000] for k,v in nested.items()}
                    values['exif_json']=json.dumps(metadata,ensure_ascii=False)
                    if raw:
                        values['exif_datetime_original']=str(raw)
                        try:
                            dt=datetime.strptime(str(raw),'%Y:%m:%d %H:%M:%S')
                            values.update(captured_at_local=dt.isoformat(),captured_precision='second',
                                          capture_time_source='exif',capture_time_confirmation='suggested')
                        except ValueError:pass
                    try:
                        gps=exif.get_ifd(34853)
                        deg=lambda arr:float(arr[0])+float(arr[1])/60+float(arr[2])/3600
                        values['exif_gps_latitude']=deg(gps[2])*(-1 if gps.get(1)=='S' else 1)
                        values['exif_gps_longitude']=deg(gps[4])*(-1 if gps.get(3)=='W' else 1)
                    except Exception:pass
                    if ext=='.cr3':
                        metadata['preview_source']='CR3 embedded JPEG; original RAW retained'
                        values['exif_json']=json.dumps(metadata,ensure_ascii=False)
                    im=ImageOps.exif_transpose(im)
                    if im.mode in ('RGBA','LA') or 'transparency' in im.info:
                        bg=Image.new('RGB',im.size,'white');alpha=im.convert('RGBA');bg.paste(alpha,mask=alpha.getchannel('A'));im=bg
                    else:im=im.convert('RGB')
                    folder=self.root/'media'/'derived'/id;folder.mkdir(parents=True,exist_ok=True)
                    for kind,limit,quality in [('thumbnail',480,82),('display',2000,90)]:
                        picture=im.copy();picture.thumbnail((limit,limit))
                        path=folder/(kind+'.jpg');picture.save(path,'JPEG',quality=quality,optimize=True)
                        variants.append((id,kind,path.relative_to(self.root).as_posix(),'image/jpeg',picture.width,picture.height,path.stat().st_size))
                    values['processing_state']='ready'
            except (UnidentifiedImageError,OSError,ValueError,Image.DecompressionBombError) as e:
                values.update(processing_state='unsupported' if ext in {'.heic','.heif'} else 'failed',processing_error=str(e)[:500])
            try:
                with self.connect(True) as c:
                    c.execute('INSERT INTO assets('+','.join(values)+') VALUES ('+','.join('?' for _ in values)+')',tuple(values.values()))
                    c.executemany('INSERT INTO asset_variants(asset_id,kind,relpath,mime_type,width,height,byte_size) VALUES (?,?,?,?,?,?,?)',variants)
                    self._audit(c,'assets',id,'import',origin,{'sha256':digest,'original_filename':name})
                result=self.get('assets',id);duplicate=False
            except sqlite3.IntegrityError:
                with self.connect() as c:row=c.execute('SELECT id FROM assets WHERE sha256=?',(digest,)).fetchone()
                if not row:raise
                result=self.get('assets',row[0]);duplicate=True
        if batch_id:
            with self.connect(True) as c:
                c.execute('''INSERT INTO import_items(id,batch_id,source_relpath,source_filename,asset_id,status)
                    VALUES (?,?,?,?,?,?) ON CONFLICT(batch_id,source_relpath) DO UPDATE SET asset_id=excluded.asset_id,status=excluded.status,error_message=NULL,updated_at=excluded.updated_at''',
                    (uid(),batch_id,source_relpath or name,name,result['id'],'duplicate' if duplicate and result['processing_state']=='ready' else 'unsupported' if result['processing_state']=='unsupported' else 'failed' if result['processing_state']=='failed' else 'copied'))
        return {'asset':result,'duplicate':duplicate}

    def import_failure(self,batch_id,relative,name,error):
        with self.connect(True) as c:
            c.execute('''INSERT INTO import_items(id,batch_id,source_relpath,source_filename,status,error_message)
                VALUES (?,?,?,?,?,?) ON CONFLICT(batch_id,source_relpath) DO UPDATE SET status='failed',error_message=excluded.error_message,updated_at=excluded.updated_at''',
                (uid(),batch_id,relative,name,'failed',str(error)[:2000]))

    def finish_import(self,batch_id):
        with self.connect(True) as c:
            if not c.execute('SELECT 1 FROM import_batches WHERE id=?',(batch_id,)).fetchone():raise Problem('导入批次不存在。','not_found',404)
            failed=c.execute("SELECT count(*) FROM import_items WHERE batch_id=? AND status IN ('failed','unsupported')",(batch_id,)).fetchone()[0]
            state='partial' if failed else 'completed'
            c.execute('UPDATE import_batches SET status=?,finished_at=?,updated_at=? WHERE id=?',(state,now(),now(),batch_id))
        return {'batch_id':batch_id,'status':state,'failed_or_unsupported':failed}

    def import_batch(self,paths,*,label='照片导入',activity_id=None,life_period_id=None,origin='manual',batch_id=None):
        if activity_id and life_period_id:raise Problem('导入目标不能同时选择活动和生活阶段。')
        bid=batch_id or uid();files=[]
        for path in paths:
            p=Path(path).expanduser().resolve()
            if p.is_dir():files.extend((x,x.relative_to(p).as_posix()) for x in sorted(p.rglob('*')) if x.is_file() and not x.is_symlink() and x.suffix.lower() in PHOTO_EXTS)
            elif p.is_file():files.append((p,p.name))
            else:raise Problem('导入路径不存在：'+str(p))
        if not files:raise Problem('没有找到可导入照片。')
        with self.connect(True) as c:
            if activity_id:self._active(c,'activities',activity_id)
            if life_period_id:self._active(c,'life_periods',life_period_id)
            existing=c.execute('SELECT id FROM import_batches WHERE id=?',(bid,)).fetchone()
            if not existing:c.execute('INSERT INTO import_batches(id,source_label,target_activity_id,target_life_period_id,status,started_at) VALUES (?,?,?,?,?,?)',
                (bid,label,activity_id,life_period_id,'running',now()))
            else:c.execute("UPDATE import_batches SET status='running',error_message=NULL WHERE id=?",(bid,))
        results=[]
        for p,relative in files:
            try:results.append(self.import_file(p,batch_id=bid,source_relpath=str(p) if len(paths)>1 else relative,origin=origin))
            except (Problem,OSError) as e:
                results.append({'error':str(e),'source':relative})
                self.import_failure(bid,str(p) if len(paths)>1 else relative,p.name,e)
        finished=self.finish_import(bid)
        return {**finished,'results':results}

    def media(self,id,kind):
        asset=self.get('assets',id)
        if kind=='original':return self.safe_path(asset['original_relpath']),asset['mime_type'],asset['original_filename']
        if kind not in ('thumbnail','display'):raise Problem('图片类型无效。','not_found',404)
        with self.connect() as c:r=c.execute('SELECT relpath,mime_type FROM asset_variants WHERE asset_id=? AND kind=?',(id,kind)).fetchone()
        if r:return self.safe_path(r['relpath']),r['mime_type'],id+'.jpg'
        return None,'image/svg+xml','pending.svg'

    def status(self):
        with self.connect() as c:
            counts={table:c.execute(f'SELECT count(*) FROM {table} WHERE deleted_at IS NULL').fetchone()[0] for table in ENTITIES}
            counts['published']=c.execute("SELECT count(*) FROM memories WHERE status='published' AND deleted_at IS NULL").fetchone()[0]
            counts['drafts']=counts['memories']-counts['published']
            counts['unassigned_assets']=c.execute('SELECT count(*) FROM assets a WHERE deleted_at IS NULL AND NOT EXISTS(SELECT 1 FROM memory_assets ma WHERE ma.asset_id=a.id)').fetchone()[0]
            counts['pending_time']=c.execute('SELECT count(*) FROM memories WHERE deleted_at IS NULL AND time_start IS NULL').fetchone()[0]
        return {'version':VERSION,'database_version':2,'demo':self.demo,'root':str(self.root),'counts':counts,'settings':self.settings()}

    def bundle(self):
        return {'status':self.status(),**{t:self.list(t) for t in ENTITIES}}

    def feed(self):
        data=self.bundle();assets={a['id']:a for a in data['assets']};places={p['id']:p for p in data['places']}
        with self.connect() as c:flags={r['memory_id']:dict(r) for r in c.execute('SELECT * FROM memory_visual_flags')}
        memories=[]
        for m in data['memories']:
            if m['status']!='published':continue
            p=places.get(m.get('effective_place_id'));a=flags.get(m['id'],{})
            city=p;seen=set()
            while city and city['kind']!='city' and city.get('parent_id') and city['id'] not in seen:
                seen.add(city['id']);city=places.get(city['parent_id'])
            photos=[]
            for link in m['photos']:
                asset=assets.get(link['asset_id'])
                if asset:
                    photos.append({'asset':{'id':asset['id'],'name':asset['original_filename'],'thumb':asset['thumb_url'],
                        'display':asset['display_url'],'original':asset['original_url']},'level':link['display_level'],
                        'caption':link['caption'],'captionAuthorId':link['caption_author_id'],'cover':link['is_cover']})
            # US can group by known city name even if its coordinates are unknown; WORLD has a separate flag.
            memories.append({'id':m['id'],'title':m['title'],'summary':m['summary'],'date':m['time_start'] or '',
                'dateEnd':m['time_end'],'datePrecision':m['time_start_precision'],'rangeStart':m['time_range_start_utc'],
                'rangeEnd':m['time_range_end_utc'],'place':p['id'] if p else None,'kind':m['kind'],
                'first':bool(a.get('is_first')),'newCity':bool(a.get('is_new_city')),'treasured':bool(m['is_treasured']),
                'demo':self.demo,'photos':photos,'people':m['people'],'chapter':m.get('activity_title') or m.get('life_period_title') or '',
                'activityId':m['activity_id'],'stopId':m['stop_id'],
                'cityId':city['id'] if city else None,'cityName':city['name'] if city else None,
                'notes':[n for n in m['notes'] if n['status']=='published'],
                'milestones':[k for k in m['milestones'] if k['is_confirmed']],
                'locationConfirmed':m.get('effective_place_confirmation')=='confirmed'})
        viewplaces=[]
        for p in places.values():
            ms=[m for m in memories if m['place']==p['id']]
            if not ms:continue
            photo=next((link['asset']['id'] for m in ms for link in m['photos'] if link.get('cover')),None)
            viewplaces.append({'id':p['id'],'name':p['name'],'en':p['name'],'lat':p['latitude'],'lon':p['longitude'],
                'cover':photo,'note':('城市中心示意' if p['coordinate_precision']=='city_center' else '近似坐标' if p['coordinate_precision']=='approximate' else '已记录地点' if p['coordinate_precision']=='exact' else '坐标待补'),
                'mapVisible':p['confirmation']=='confirmed' and p['latitude'] is not None and any(m['locationConfirmed'] for m in ms)})
        public_asset_ids={p['asset']['id'] for m in memories for p in m['photos']}
        settings=dict(data['status']['settings'])
        home_cover=assets.get(settings.get('home_cover_asset_id'))
        if home_cover and home_cover['processing_state']=='ready':
            # Explicitly selecting a homepage photo exposes only that asset, never its draft memory.
            public_asset_ids.add(home_cover['id'])
        else:
            settings['home_cover_asset_id']=None
        public_activity_ids={m['activityId'] for m in memories if m['activityId']}
        return {'events':memories,'places':viewplaces,'assets':[{'id':a['id'],'name':a['original_filename'],'thumb':a['thumb_url'],'display':a['display_url']} for a in assets.values() if a['id'] in public_asset_ids],
                'people':data['people'],'activities':[a for a in data['activities'] if a['id'] in public_activity_ids or a['status']=='published'],
                'placeDirectory':[{'id':p['id'],'name':p['name']} for p in places.values()],
                'settings':settings,'demo':self.demo}

    def backup(self,destination=None):
        stamp=datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+secrets.token_hex(3)
        target=Path(destination).expanduser().resolve() if destination else self.root/'backups'/f'OurVerse-{stamp}.ovbackup'
        target.parent.mkdir(parents=True,exist_ok=True)
        with self.lock,tempfile.TemporaryDirectory(prefix='ourverse-backup-') as tmp:
            snapshot=Path(tmp)/'ourverse.sqlite3'
            with self.connect() as source,contextlib.closing(sqlite3.connect(snapshot)) as dest,dest:source.backup(dest)
            with contextlib.closing(sqlite3.connect(snapshot)) as c,c:originals=list(c.execute('SELECT original_relpath,sha256 FROM assets'))
            manifest={'format':'OurVerseBackup','version':1,'app_version':VERSION,'created_at':now(),'demo':self.demo,'files':{}}
            manifest['files']['data/ourverse.sqlite3']=hashlib.sha256(snapshot.read_bytes()).hexdigest()
            for relative,digest in originals:
                p=self.safe_path(relative)
                if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest()!=digest:raise Problem('备份前原图校验失败：'+relative,'integrity',409)
                manifest['files'][relative]=digest
            supplements=[]
            for p in [self.root/'import-receipt.json',*sorted((self.root/'source-documents').glob('*'))]:
                if p.is_file() and not p.is_symlink():
                    relative=p.relative_to(self.root).as_posix()
                    with p.open('rb') as stream:manifest['files'][relative]=hashlib.file_digest(stream,'sha256').hexdigest()
                    supplements.append(relative)
            temporary=target.with_name(target.name+'.part')
            try:
                with tarfile.open(temporary,'w:gz') as tar:
                    tar.add(snapshot,arcname='data/ourverse.sqlite3',recursive=False)
                    for relative,_ in originals:tar.add(self.safe_path(relative),arcname=relative,recursive=False)
                    for relative in supplements:tar.add(self.safe_path(relative),arcname=relative,recursive=False)
                    raw=json.dumps(manifest,ensure_ascii=False).encode();info=tarfile.TarInfo('manifest.json');info.size=len(raw);tar.addfile(info,io.BytesIO(raw))
                os.replace(temporary,target)
            finally:temporary.unlink(missing_ok=True)
        with target.open('rb') as stream:
            digest=hashlib.file_digest(stream,'sha256').hexdigest()
        return {'path':str(target),'name':target.name,'bytes':target.stat().st_size,'originals':len(originals),'sha256':digest}

    def restore_backup(self,path):
        path=Path(path).expanduser().resolve()
        with self.lock,tempfile.TemporaryDirectory(prefix='ourverse-restore-',dir=self.root) as tmp:
            dest=Path(tmp)
            try:
                with tarfile.open(path,'r:gz') as tar:
                    members=tar.getmembers()
                    if len(members)>100_000 or sum(m.size for m in members)>100*1024**3:raise Problem('备份体积或文件数超出限制。')
                    names=[m.name for m in members]
                    if len(set(names))!=len(names):raise Problem('备份含重复文件路径。')
                    for member in members:
                        p=(dest/member.name).resolve()
                        if not member.isfile() or '\\' in member.name or not p.is_relative_to(dest):raise Problem('备份含不安全路径或链接。')
                        if member.name not in ('manifest.json','data/ourverse.sqlite3','import-receipt.json') and not member.name.startswith(('media/originals/','source-documents/')):
                            raise Problem('备份含未允许文件。')
                        p.parent.mkdir(parents=True,exist_ok=True)
                        with tar.extractfile(member) as src,p.open('wb') as out:shutil.copyfileobj(src,out)
                manifest=json.loads((dest/'manifest.json').read_text(encoding='utf-8'))
                if bool(manifest.get('demo',False))!=self.demo:
                    raise Problem('演示库备份和正式记忆备份请在对应项目中恢复。','backup_project',422)
                if manifest.get('format')!='OurVerseBackup' or manifest.get('version')!=1:raise Problem('备份格式不兼容。')
                if set(names)!={'manifest.json',*manifest['files'].keys()}:raise Problem('备份文件清单不一致。')
                for relative,digest in manifest['files'].items():
                    if hashlib.sha256((dest/relative).read_bytes()).hexdigest()!=digest:raise Problem('备份校验失败：'+relative)
                candidate=dest/'data'/'ourverse.sqlite3'
                with contextlib.closing(sqlite3.connect(candidate)) as c,c:
                    if c.execute('PRAGMA user_version').fetchone()[0]!=2:raise Problem('备份数据库版本不兼容。')
                    if c.execute('PRAGMA integrity_check').fetchone()[0]!='ok' or c.execute('PRAGMA foreign_key_check').fetchall():raise Problem('备份数据库损坏。')
                    with self.connect() as current:
                        expected=list(current.execute("SELECT name,type FROM sqlite_master WHERE type IN ('table','view','trigger','index') AND name NOT LIKE 'sqlite_%'"))
                        actual={(r[0],r[1]) for r in c.execute("SELECT name,type FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'")}
                        for object in expected:
                            name,kind=object['name'],object['type']
                            if (name,kind) not in actual:raise Problem('备份缺少数据库结构：'+name)
                            if kind=='table':
                                wanted=[tuple(r)[1:6] for r in current.execute(f'PRAGMA table_info({name})')]
                                found=[tuple(r)[1:6] for r in c.execute(f'PRAGMA table_info({name})')]
                                if wanted!=found:raise Problem('备份数据字段不兼容：'+name)
                    originals=list(c.execute('SELECT original_relpath,sha256 FROM assets'))
                    if {x[0] for x in originals}!={x for x in manifest['files'] if x.startswith('media/originals/')}:
                        raise Problem('原图清单和数据库不一致。')
                # All validation completes before touching the current project.
                before=self.backup()
                staged_media=dest/'media'/'originals';staged_media.mkdir(parents=True,exist_ok=True)
                saved_media=self.root/'media'/'originals-before-restore'
                if saved_media.exists():shutil.rmtree(saved_media)
                os.replace(self.root/'media'/'originals',saved_media)
                try:
                    os.replace(staged_media,self.root/'media'/'originals')
                    os.replace(candidate,self.dbpath)
                except Exception:
                    shutil.rmtree(self.root/'media'/'originals',ignore_errors=True)
                    os.replace(saved_media,self.root/'media'/'originals');raise
                shutil.rmtree(saved_media,ignore_errors=True)
                # Supplementary source documents are inert files, validated above.
                supplementary=self.root/'source-documents'
                if supplementary.exists():shutil.rmtree(supplementary)
                if (dest/'source-documents').exists():os.replace(dest/'source-documents',supplementary)
                (self.root/'import-receipt.json').unlink(missing_ok=True)
                if (dest/'import-receipt.json').exists():os.replace(dest/'import-receipt.json',self.root/'import-receipt.json')
                shutil.rmtree(self.root/'media'/'derived',ignore_errors=True);(self.root/'media'/'derived').mkdir(parents=True,exist_ok=True)
                # Restore includes all text and original identities; previews are regenerated without re-importing identities.
                with self.connect(True) as c:c.execute('DELETE FROM asset_variants')
                for relative,digest in originals:self.regenerate(digest)
                return {'restored':True,'originals':len(originals),'safety_backup':before['name'],'status':self.status()}
            except (tarfile.TarError,ValueError,KeyError,OSError,sqlite3.DatabaseError) as e:
                raise Problem('无法恢复备份：'+str(e),'backup',422)

    def regenerate(self,sha256):
        with self.connect() as c:row=c.execute('SELECT id,original_relpath FROM assets WHERE sha256=?',(sha256,)).fetchone()
        try:
            with open_photo(self.safe_path(row['original_relpath'])) as source:
                im=ImageOps.exif_transpose(source)
                if im.mode in ('RGBA','LA') or 'transparency' in im.info:
                    background=Image.new('RGB',im.size,'white');alpha=im.convert('RGBA');background.paste(alpha,mask=alpha.getchannel('A'));im=background
                else:im=im.convert('RGB')
                folder=self.root/'media'/'derived'/row['id'];folder.mkdir(parents=True,exist_ok=True)
                with self.connect(True) as c:
                    for kind,limit,quality in [('thumbnail',480,82),('display',2000,90)]:
                        pic=im.copy();pic.thumbnail((limit,limit));p=folder/(kind+'.jpg');pic.save(p,'JPEG',quality=quality,optimize=True)
                        c.execute('INSERT OR REPLACE INTO asset_variants(asset_id,kind,relpath,mime_type,width,height,byte_size) VALUES (?,?,?,?,?,?,?)',
                                  (row['id'],kind,p.relative_to(self.root).as_posix(),'image/jpeg',pic.width,pic.height,p.stat().st_size))
                    c.execute("UPDATE assets SET processing_state='ready',processing_error=NULL WHERE id=?",(row['id'],))
        except Exception as e:
            with self.connect(True) as c:c.execute("UPDATE assets SET processing_state='unsupported',processing_error=? WHERE id=?",(str(e),row['id']))

    def check(self):
        errors=[]
        with self.connect() as c:
            integrity=c.execute('PRAGMA integrity_check').fetchone()[0]
            if integrity!='ok':errors.append(integrity)
            errors.extend(str(tuple(r)) for r in c.execute('PRAGMA foreign_key_check'))
            assets=list(c.execute('SELECT id,original_relpath,sha256 FROM assets'))
        for a in assets:
            p=self.safe_path(a['original_relpath'])
            if not p.is_file():errors.append('原图缺失：'+a['id'])
            elif hashlib.sha256(p.read_bytes()).hexdigest()!=a['sha256']:errors.append('原图哈希变化：'+a['id'])
        return {'ok':not errors,'checked_originals':len(assets),'errors':errors}

    def history(self):
        with self.connect() as c:return [dict(r) for r in c.execute('SELECT id,entity,entity_id,action,origin,changed_at FROM audit_log ORDER BY changed_at DESC,rowid DESC LIMIT 200')]

    def reorder_stops(self,activity_id,ids):
        if not isinstance(ids,list) or len(ids)!=len(set(ids)):raise Problem('站次顺序须为不重复的 ID 列表。')
        with self.connect(True) as c:
            self._active(c,'activities',activity_id)
            rows=c.execute('SELECT id,sequence_no FROM activity_stops WHERE activity_id=? AND deleted_at IS NULL',(activity_id,)).fetchall()
            if set(ids)!={r['id'] for r in rows}:raise Problem('请提供这个活动全部有效站次。')
            offset=max([r['sequence_no'] for r in rows] or [0])+len(ids)+100
            for i,id in enumerate(ids):c.execute('UPDATE activity_stops SET sequence_no=? WHERE id=?',(offset+i,id))
            # Deleted stop identities are retained; avoid their reserved ordinal values.
            occupied={r[0] for r in c.execute('SELECT sequence_no FROM activity_stops WHERE activity_id=? AND deleted_at IS NOT NULL',(activity_id,))}
            next_no=1
            for id in ids:
                while next_no in occupied:next_no+=1
                c.execute('UPDATE activity_stops SET sequence_no=?,updated_at=? WHERE id=?',(next_no,now(),id));next_no+=1
            self._audit(c,'activities',activity_id,'reorder','manual',{'stop_ids':ids})
        return self.get('activities',activity_id)

    def backups(self):
        return [{'name':p.name,'bytes':p.stat().st_size,'modified_at':datetime.fromtimestamp(p.stat().st_mtime,timezone.utc).isoformat()} for p in sorted((self.root/'backups').glob('*.ovbackup'),reverse=True)]

    def import_history(self):
        with self.connect() as c:
            return [{'batch':dict(b),'items':[dict(x) for x in c.execute('SELECT * FROM import_items WHERE batch_id=?',(b['id'],))]} for b in c.execute('SELECT * FROM import_batches ORDER BY created_at DESC LIMIT 50')]
