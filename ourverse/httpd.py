from __future__ import annotations
import hmac
import json
import mimetypes
import os
import secrets
import socket
import tempfile
import threading
import time
import traceback
import webbrowser
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs,urlsplit,unquote
from .core import Store,Problem,ENTITIES,VERSION,MAX_IMAGE_BYTES,uid,now

WEB=Path(__file__).parent/'web'
PLACEHOLDER=b'''<svg xmlns="http://www.w3.org/2000/svg" width="640" height="440"><rect width="640" height="440" fill="#101d29"/><circle cx="320" cy="180" r="38" fill="none" stroke="#e4c78d"/><text x="320" y="280" text-anchor="middle" fill="#c5d0da" font-size="20">Preview pending</text></svg>'''

def schema(store):
    with store.connect() as c:
        fields={e:[{'name':r[1],'type':r[2],'required':bool(r[3]),'default':r[4]} for r in c.execute(f'PRAGMA table_info({e})')] for e in sorted(ENTITIES)}
    return {'version':VERSION,'api_base':'/api/v1','entities':fields,
        'related_fields':{'people':'array of person IDs; independent of depicted people',
            'photos':{'asset_id':'string','relation_kind':'primary|reference','display_level':'highlight|memory|archive','is_cover':'0|1','sort_order':'integer','caption':'string','caption_author_id':'person ID or null'},
            'notes':{'id':'optional stable ID','body':'text','author_id':'person ID or null','is_primary':'0|1','status':'draft|published','origin':'manual|assistant|imported'},
            'milestones':{'kind':'first|first_visit|anniversary|other','label':'text','person_id':'person ID or null for both protagonists','place_id':'place ID or null','is_confirmed':'0|1','confirmed_by':'person ID if confirmed'}},
        'settings_fields':{'home_cover_asset_id':'ready asset ID or null for automatic selection; explicitly exposes only this photo in feed'},
        'read_only':['created_at','updated_at','deleted_at','time_range_start_utc','time_range_end_utc','captured_at_utc','asset original identity'],
        'rules':['Memory belongs directly to activity XOR life_period; stop must belong to same activity.',
            'Published memory needs summary, parent and usable cover if photos exist; unknown participants may remain empty.',
            'A supplied event date needs confirmation before publishing; unknown date remains unknown.',
            'Partial dates retain precision; time_kind=span when an end is supplied.',
            'Never infer attendance from a portrait or note author. Agent writes default to drafts.'],
        'endpoints':{'GET /bundle':'admin records','GET /feed':'published viewer records','GET /status':'counts / version',
            'GET /schema':'this contract','GET /{entity}':'list; ?deleted=1 for recycle bin',
            'GET /{entity}/{id}':'record','POST /{entity}':'create','PATCH /{entity}/{id}':'update provided fields',
            'DELETE /{entity}/{id}':'soft delete','POST /{entity}/{id}/restore':'restore deleted record',
            'POST /imports':'new batch','POST /imports/{id}/finish':'complete batch; failed items retained','POST /assets/upload':'raw file; filename and batch_id query',
            'POST /import-folder':'local path import for CLI; requires bearer token',
            'GET /imports':'import provenance','POST /backup':'consistent DB and original files backup',
            'GET /backups':'list backups','POST /restore':'restore saved name or raw upload at /restore-upload',
            'GET /check':'DB / original integrity','GET /history':'recent edits','GET/PATCH /settings':'display settings'},
        'cli_examples':['ourverse.cmd status','ourverse.cmd list memories','ourverse.cmd schema',
            'ourverse.cmd put memories --json draft.json','ourverse.cmd import "D:\\照片\\一次旅行"',
            'ourverse.cmd put memories --id MEMORY_ID --json reviewed.json --publish --confirm',
            'ourverse.cmd backup','ourverse.cmd check'],
        'errors':{'validation':422,'constraint':409,'in_use':409,'not_found':404,'auth':401},
        'authentication':'Bearer token in data-root/.agent-token, or same-origin HttpOnly browser cookie. Loopback only.'}

class Server(ThreadingHTTPServer):
    daemon_threads=True
    allow_reuse_address=True
    def __init__(self,address,store):
        self.store=store;self.demo_store=None;self.demo_lock=threading.RLock()
        super().__init__(address,Handler)
    def project(self,which):
        if which=='demo':
            with self.demo_lock:
                if self.demo_store is None:
                    from .demo import prepare_demo
                    self.demo_store=prepare_demo(self.store.root.parent/'demo-data')
                return self.demo_store
        if which not in ('','live',None):raise Problem('项目选择无效。')
        return self.store

class Handler(BaseHTTPRequestHandler):
    server_version='OurVerse/'+VERSION
    protocol_version='HTTP/1.1'
    def log_message(self,fmt,*args):
        # URL / names may contain personal information; retain only failures in the terminal.
        if args and str(args[1] if len(args)>1 else '') not in ('200','201','304'):
            print('HTTP',self.command,str(args[1] if len(args)>1 else ''))
    def do_GET(self):self.handle_request()
    def do_POST(self):self.handle_request()
    def do_PATCH(self):self.handle_request()
    def do_DELETE(self):self.handle_request()
    def do_OPTIONS(self):self.fail(Problem('不接受跨站请求。','origin',403))
    def guards(self):
        host=self.headers.get('Host','')
        if host not in (f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}'):
            raise Problem('只允许本机访问。','host',403)
        origin=self.headers.get('Origin')
        if origin and origin not in (f'http://127.0.0.1:{self.server.server_port}',f'http://localhost:{self.server.server_port}'):
            raise Problem('不接受其他网站发起的请求。','origin',403)
        if self.headers.get('Sec-Fetch-Site')=='cross-site':raise Problem('不接受跨站请求。','origin',403)
    def authed(self):
        candidate=self.headers.get('Authorization','').removeprefix('Bearer ')
        if not candidate:
            cookie=SimpleCookie()
            try:cookie.load(self.headers.get('Cookie',''));candidate=cookie['ourverse_session'].value if 'ourverse_session' in cookie else ''
            except Exception:pass
        if not hmac.compare_digest(candidate,self.server.store.token):raise Problem('需要本机会话或智能体令牌。','auth',401)
    def send_bytes(self,body,mime='application/json; charset=utf-8',status=200,extra=None):
        self.send_response(status)
        self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(body)))
        self.send_header('X-Content-Type-Options','nosniff');self.send_header('Referrer-Policy','same-origin')
        self.send_header('Cache-Control','no-store' if mime.startswith('application/json') else 'private, max-age=60')
        self.send_header('Content-Security-Policy',"default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; font-src 'self'; object-src 'none'; frame-ancestors 'none'")
        if extra:
            for k,v in extra.items():self.send_header(k,v)
        self.end_headers();self.wfile.write(body)
    def json(self,obj,status=200,extra=None):self.send_bytes(json.dumps(obj,ensure_ascii=False).encode(),status=status,extra=extra)
    def send_file(self,path,mime,extra=None):
        self.send_response(200)
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(path.stat().st_size))
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Cache-Control','private, max-age=60')
        if extra:
            for k,v in extra.items():self.send_header(k,v)
        self.end_headers()
        with path.open('rb') as f:
            for chunk in iter(lambda:f.read(1024*1024),b''):self.wfile.write(chunk)
    def upload_to(self,stream,limit):
        if self.headers.get('Transfer-Encoding'):raise Problem('不支持分块上传，请提供 Content-Length。')
        try:length=int(self.headers.get('Content-Length','0'))
        except ValueError:raise Problem('请求长度无效。')
        if length<=0 or length>limit:raise Problem('请求文件或数据过大。','too_large',413)
        remaining=length
        while remaining:
            chunk=self.rfile.read(min(1024*1024,remaining))
            if not chunk:raise Problem('上传未完成。')
            stream.write(chunk);remaining-=len(chunk)
    def fail(self,error):
        self.close_connection=True
        try:self.json(error.json(),error.status,extra={'Connection':'close'})
        except (BrokenPipeError,ConnectionResetError):pass
    def read_raw(self,limit=MAX_IMAGE_BYTES):
        if self.headers.get('Transfer-Encoding'):raise Problem('不支持分块上传，请提供 Content-Length。')
        try:length=int(self.headers.get('Content-Length','0'))
        except ValueError:raise Problem('请求长度无效。')
        if length<0 or length>limit:raise Problem('请求文件或数据过大。','too_large',413)
        body=self.rfile.read(length)
        if len(body)!=length:raise Problem('上传未完成。')
        return body
    def body(self):
        if self._json_body is not None:return self._json_body
        try:self._json_body=json.loads(self.read_raw(8*1024*1024) or b'{}')
        except (ValueError,UnicodeDecodeError):raise Problem('请求不是有效 JSON。')
        if not isinstance(self._json_body,dict):raise Problem('JSON 请求须为对象。')
        return self._json_body
    def handle_request(self):
        self._json_body=None
        try:
            self.guards();parsed=urlsplit(self.path);path=unquote(parsed.path);q=parse_qs(parsed.query)
            which=self.headers.get('X-OurVerse-Project') or q.get('project',['live'])[0]
            if path=='/api/v1/session' and self.command=='GET':
                self.json({'version':VERSION,'token':self.server.store.token},extra={'Set-Cookie':f'ourverse_session={self.server.store.token}; HttpOnly; SameSite=Strict; Path=/'})
                return
            if path.startswith('/api/v1/'):
                self.authed();store=self.server.project(which);route=path[len('/api/v1/'):];parts=route.strip('/').split('/')
                method=self.command
                # Drain JSON bodies even on actions without input, so a keep-alive
                # connection cannot parse leftover '{}' as the next HTTP method.
                if method in ('POST','PATCH','DELETE') and route not in ('assets/upload','restore-upload'):self.body()
                if route=='status' and method=='GET':return self.json(store.status())
                if route=='bundle' and method=='GET':return self.json(store.bundle())
                if route=='feed' and method=='GET':return self.json(store.feed())
                if route=='schema' and method=='GET':return self.json(schema(store))
                if route=='history' and method=='GET':return self.json(store.history())
                if route=='check' and method=='GET':return self.json(store.check())
                if route=='settings' and method in ('GET','PATCH'):return self.json(store.settings(self.body() if method=='PATCH' else None))
                if route=='backups' and method=='GET':return self.json(store.backups())
                if route=='backup' and method=='POST':return self.json(store.backup(),201)
                if route=='restore' and method=='POST':
                    name=self.body().get('name','')
                    if Path(name).name!=name or not name.endswith('.ovbackup'):raise Problem('请选择已有备份。')
                    return self.json(store.restore_backup(store.root/'backups'/name))
                if route=='restore-upload' and method=='POST':
                    fd,temp=tempfile.mkstemp(suffix='.ovbackup',dir=store.root)
                    try:
                        with os.fdopen(fd,'wb') as f:self.upload_to(f,100*1024**3)
                        return self.json(store.restore_backup(temp))
                    finally:Path(temp).unlink(missing_ok=True)
                if len(parts)==3 and parts[0]=='imports' and parts[2]=='finish' and method=='POST':
                    return self.json(store.finish_import(parts[1]))
                if route=='imports':
                    if method=='GET':return self.json(store.import_history())
                    if method=='POST':
                        body=self.body();bid=uid()
                        with store.connect(True) as c:
                            c.execute('INSERT INTO import_batches(id,source_label,status,started_at) VALUES (?,?,?,?)',(bid,body.get('label','网页照片导入'),'running',now()))
                        return self.json({'id':bid},201)
                if route=='assets/upload' and method=='POST':
                    name=q.get('filename',['photo.jpg'])[0];bid=q.get('batch_id',[None])[0]
                    if bid:
                        with store.connect() as c:
                            if not c.execute('SELECT 1 FROM import_batches WHERE id=?',(bid,)).fetchone():raise Problem('导入批次不存在。')
                    fd,temp=tempfile.mkstemp(suffix=Path(name).suffix,dir=store.root)
                    try:
                        with os.fdopen(fd,'wb') as f:f.write(self.read_raw())
                        result=store.import_file(temp,source_name=name,batch_id=bid,source_relpath=q.get('source_path',[name])[0],origin='assistant' if self.headers.get('X-OurVerse-Origin')=='assistant' else 'manual')
                        return self.json(result,201)
                    except (Problem,OSError) as error:
                        if bid:store.import_failure(bid,q.get('source_path',[name])[0],name,error)
                        raise
                    finally:Path(temp).unlink(missing_ok=True)
                if route=='import-folder' and method=='POST':
                    if not self.headers.get('Authorization','').startswith('Bearer '):raise Problem('文件夹路径导入仅供持令牌的 CLI 使用。','auth',401)
                    body=self.body();return self.json(store.import_batch(body['paths'],label=body.get('label','CLI 导入'),activity_id=body.get('activity_id'),life_period_id=body.get('life_period_id'),batch_id=body.get('batch_id'),origin='assistant'))
                if parts[0] in ENTITIES:
                    entity=parts[0];id=parts[1] if len(parts)>1 else None
                    origin='assistant' if self.headers.get('X-OurVerse-Origin')=='assistant' else 'manual'
                    if method=='POST' and len(parts)==3 and parts[0]=='activities' and parts[2]=='reorder':
                        return self.json(store.reorder_stops(id,self.body().get('stop_ids')))
                    if method=='GET':return self.json(store.get(entity,id,deleted=q.get('deleted')==['1']) if id else store.list(entity,deleted=q.get('deleted')==['1']))
                    if method in ('POST','PATCH') and (len(parts)<3):return self.json(store.put(entity,self.body(),id=id,origin=origin),201 if not id else 200)
                    if method=='DELETE' and id:return self.json(store.remove(entity,id,origin=origin))
                    if method=='POST' and len(parts)==3 and parts[2]=='restore':return self.json(store.remove(entity,id,restore=True,origin=origin))
                raise Problem('接口不存在。','not_found',404)
            if path.startswith('/media/'):
                if self.command!='GET':raise Problem('请求方法无效。','method',405)
                self.authed();parts=path.split('/')
                if len(parts)!=4:raise Problem('照片路径无效。','not_found',404)
                store=self.server.project(which);file,mime,name=store.media(parts[2],parts[3])
                if file is None:return self.send_bytes(PLACEHOLDER,'image/svg+xml')
                if not file.is_file():raise Problem('照片文件缺失。','not_found',404)
                headers={'Content-Disposition':'attachment; filename="photo'+file.suffix+'"'} if parts[3]=='original' else None
                return self.send_file(file,mime,extra=headers)
            if path.startswith('/download/'):
                if self.command!='GET':raise Problem('请求方法无效。','method',405)
                self.authed();store=self.server.project(which);name=path.removeprefix('/download/')
                if Path(name).name!=name or not name.endswith('.ovbackup'):raise Problem('备份路径无效。')
                file=store.root/'backups'/name
                if not file.is_file():raise Problem('备份不存在。','not_found',404)
                return self.send_file(file,'application/octet-stream',extra={'Content-Disposition':f'attachment; filename="{name}"'})
            if self.command!='GET':raise Problem('请求方法无效。','method',405)
            relative='manage.html' if path in ('/manage','/manage/') else 'index.html' if path=='/' else path.lstrip('/')
            file=(WEB/relative).resolve()
            if not file.is_relative_to(WEB.resolve()) or not file.is_file():raise Problem('页面不存在。','not_found',404)
            return self.send_bytes(file.read_bytes(),mimetypes.guess_type(file.name)[0] or 'application/octet-stream')
        except Problem as e:self.fail(e)
        except (BrokenPipeError,ConnectionResetError):pass
        except Exception as e:
            traceback.print_exc()
            self.fail(Problem('服务处理失败，请查看启动窗口的错误记录。','internal',500))

def active_url(root):
    marker=Path(root)/'.server-info.json'
    if not marker.exists():return None
    try:
        from urllib.request import Request,urlopen
        info=json.loads(marker.read_text(encoding='utf-8'));port=int(info['port'])
        if not 1024<=port<=65535:return None
        url=f'http://127.0.0.1:{port}'
        token=(Path(root)/'.agent-token').read_text(encoding='utf-8').strip()
        with urlopen(Request(url+'/api/v1/status',headers={'Authorization':'Bearer '+token}),timeout=1) as r:status=json.load(r)
        if Path(status['root']).resolve()==Path(root).resolve():return url
    except Exception:pass
    return None

def serve(store,port=8765,open_browser=False):
    existing=active_url(store.root)
    if existing:
        print('OurVerse 已在运行：'+existing)
        if open_browser:webbrowser.open(existing+'/#collection')
        return
    server=None
    for candidate in range(port,min(port+20,65536)):
        try:server=Server(('127.0.0.1',candidate),store);break
        except OSError:continue
    if server is None:raise Problem('附近端口均被占用，请指定其他 --port。','port',409)
    info={'port':server.server_port,'pid':os.getpid(),'version':VERSION}
    marker=store.root/'.server-info.json';marker.write_text(json.dumps(info))
    url=f'http://127.0.0.1:{server.server_port}'
    print('\nOurVerse V1 已启动\n浏览记忆：'+url+'\n后台管理：'+url+'/manage\n数据目录：'+str(store.root)+'\n关闭这个窗口或按 Ctrl+C 停止服务。\n',flush=True)
    if open_browser:threading.Timer(.5,lambda:webbrowser.open(url+'/#collection')).start()
    try:server.serve_forever()
    except KeyboardInterrupt:print('\n服务已停止，记忆保留在本地。')
    finally:server.server_close();marker.unlink(missing_ok=True)
