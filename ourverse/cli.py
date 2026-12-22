import argparse
import json
import sys
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from .core import Store,Problem,ENTITIES,VERSION
from .httpd import serve,schema,active_url

DEFAULT_ROOT=Path(__file__).resolve().parents[1]/'user-data'

def emit(value):
    print(json.dumps(value,ensure_ascii=False,indent=2))

def main(argv=None):
    parser=argparse.ArgumentParser(prog='ourverse',description='OurVerse V1 本地服务与智能体 CLI；写入默认草稿，JSON 输入输出。')
    parser.add_argument('--root',default=str(DEFAULT_ROOT),help='项目数据目录，可使用独立测试目录')
    parser.add_argument('--demo',action='store_true',help='独立演示库')
    sub=parser.add_subparsers(dest='command',required=True)
    p=sub.add_parser('serve');p.add_argument('--port',type=int,default=8765);p.add_argument('--open',action='store_true')
    for cmd in ('init','status','schema','check','history'):sub.add_parser(cmd)
    p=sub.add_parser('list');p.add_argument('entity',choices=sorted(ENTITIES));p.add_argument('--deleted',action='store_true')
    p=sub.add_parser('get');p.add_argument('entity',choices=sorted(ENTITIES));p.add_argument('id')
    p=sub.add_parser('put');p.add_argument('entity',choices=sorted(ENTITIES));p.add_argument('--id');p.add_argument('--json',default='-',help='JSON 文件或 - 读取 stdin');p.add_argument('--publish',action='store_true');p.add_argument('--confirm',action='store_true')
    for cmd in ('delete','restore-record'):
        p=sub.add_parser(cmd);p.add_argument('entity',choices=sorted(ENTITIES));p.add_argument('id')
    p=sub.add_parser('import');p.add_argument('paths',nargs='+');p.add_argument('--label',default='智能体照片导入');p.add_argument('--activity');p.add_argument('--life-period');p.add_argument('--batch-id')
    p=sub.add_parser('backup');p.add_argument('--output')
    p=sub.add_parser('restore');p.add_argument('backup')
    args=parser.parse_args(argv)
    root=Path(args.root).expanduser().resolve()
    try:
        if args.demo:
            from .demo import prepare_demo
            store=prepare_demo(root.parent/'demo-data')
        else:store=Store(root,bootstrap=not (root/'.cloud-auth.sqlite3').exists())
        url=active_url(root if args.demo else store.root) if args.command!='serve' else None
        api_token=(root/'.agent-token').read_text().strip() if args.demo and url else store.token
        def api(method,path,body=None):
            headers={'Authorization':'Bearer '+api_token,'X-OurVerse-Origin':'assistant','Content-Type':'application/json','X-OurVerse-Project':'demo' if args.demo else 'live'}
            raw=json.dumps(body,ensure_ascii=False).encode() if body is not None else None
            with urlopen(Request(url+'/api/v1/'+path,data=raw,headers=headers,method=method),timeout=300) as response:return json.load(response)
        command=args.command
        if command=='serve':serve(store,args.port,args.open);return 0
        if command in ('init','status'):result=api('GET','status') if url else store.status()
        elif command=='schema':result=api('GET','schema') if url else schema(store)
        elif command=='check':result=api('GET','check') if url else store.check()
        elif command=='history':result=api('GET','history') if url else store.history()
        elif command=='list':result=api('GET',args.entity+('?deleted=1' if args.deleted else '')) if url else store.list(args.entity,deleted=args.deleted)
        elif command=='get':result=api('GET',args.entity+'/'+args.id) if url else store.get(args.entity,args.id)
        elif command=='put':
            body=json.loads(sys.stdin.read() if args.json=='-' else Path(args.json).read_text(encoding='utf-8-sig'))
            if args.entity in ('memories','activities','life_periods'):body['status']='published' if args.publish else 'draft'
            if body.get('time_start'):body['time_confirmation']='confirmed' if args.confirm else 'suggested'
            if body.get('place_id'):body.setdefault('place_confirmation','confirmed' if args.confirm else 'suggested')
            for note in body.get('notes',[]):note['origin']='assistant';note.setdefault('status','draft')
            if not args.confirm:
                for milestone in body.get('milestones',[]):milestone['is_confirmed']=0
            result=api('PATCH' if args.id else 'POST',args.entity+('/'+args.id if args.id else ''),body) if url else store.put(args.entity,body,id=args.id,origin='assistant')
        elif command in ('delete','restore-record'):
            restore=command=='restore-record'
            result=api('POST' if restore else 'DELETE',args.entity+'/'+args.id+('/restore' if restore else ''),{} if restore else None) if url else store.remove(args.entity,args.id,restore=restore,origin='assistant')
        elif command=='import':
            body={'paths':[str(Path(x).expanduser().resolve()) for x in args.paths],'label':args.label,'activity_id':args.activity,'life_period_id':args.life_period,'batch_id':args.batch_id}
            result=api('POST','import-folder',body) if url else store.import_batch(body['paths'],label=args.label,activity_id=args.activity,life_period_id=args.life_period,batch_id=args.batch_id,origin='assistant')
        elif command=='backup':
            result=api('POST','backup',{}) if url else store.backup(args.output)
            if url and args.output:
                import shutil
                shutil.copyfile(result['path'],args.output);result['path']=str(Path(args.output).resolve())
        elif command=='restore':
            if url:
                headers={'Authorization':'Bearer '+api_token,'Content-Type':'application/octet-stream','X-OurVerse-Project':'demo' if args.demo else 'live'}
                backup_path=Path(args.backup)
                headers['Content-Length']=str(backup_path.stat().st_size)
                with backup_path.open('rb') as stream:
                    with urlopen(Request(url+'/api/v1/restore-upload',data=stream,headers=headers,method='POST'),timeout=3600) as r:result=json.load(r)
            else:result=store.restore_backup(args.backup)
        emit(result)
        return 3 if isinstance(result,dict) and (result.get('ok') is False or result.get('status')=='partial') else 0
    except Problem as e:emit(e.json());return 2
    except HTTPError as e:
        try:emit(json.loads(e.read()))
        except Exception:emit({'error':{'code':'http','message':str(e)}})
        return 2
    except (ValueError,OSError) as e:emit({'error':{'code':'input','message':str(e)}});return 2
