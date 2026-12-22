"""Use the owner's configured SSH alias to maintain OurVerse; no credentials in source."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import uuid

APP = '/srv/ourverse/app'
ROOT = '/srv/ourverse/user-data'
PYTHON = '/srv/ourverse/venv/bin/python'
INCOMING = '/srv/ourverse/incoming'
SERVICE = 'ourverse-cloud.service'

# These programs run as the service user, inside the encrypted SSH connection.
TRANSFER = r'''
import hashlib,json,os,sys,tempfile
from pathlib import Path
operation,location=sys.argv[1:3]
if operation=='upload':
    base=Path('/srv/ourverse/incoming').resolve(strict=True)
    if not location or location in ('.','..') or '/' in location or '\\' in location:
        raise ValueError('Use a single filename inside incoming.')
    destination=base/location
    fd,temporary=tempfile.mkstemp(prefix='.codex-upload-',dir=base)
    try:
        digest=hashlib.sha256()
        with os.fdopen(fd,'wb') as output:
            while chunk:=sys.stdin.buffer.read(1024*1024):
                digest.update(chunk);output.write(chunk)
            output.flush();os.fsync(output.fileno())
        if digest.hexdigest()!=sys.argv[3]:raise ValueError('Transfer hash mismatch.')
        os.link(temporary,destination)  # Fail instead of replacing an existing file.
        print(json.dumps({'path':str(destination),'sha256':digest.hexdigest(),
                          'bytes':destination.stat().st_size}))
    finally:
        Path(temporary).unlink(missing_ok=True)
elif operation=='download':
    base=Path('/srv/ourverse').resolve(strict=True)
    source=Path(location).resolve(strict=True)
    if not source.is_relative_to(base) or not source.is_file():
        raise ValueError('Only explicit files inside /srv/ourverse may be downloaded.')
    with source.open('rb') as stream:
        while chunk:=stream.read(1024*1024):sys.stdout.buffer.write(chunk)
else:raise ValueError('Unknown transfer operation.')
'''

API = r'''
import json,sys
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode,urlsplit
from urllib.request import Request,ProxyHandler,build_opener
method,route,upload=sys.argv[1:4]
parsed=urlsplit(route)
if not route.startswith('/api/v1/') or parsed.scheme or parsed.netloc or parsed.fragment:
    raise ValueError('Use a relative /api/v1/ route.')
token=(Path('/srv/ourverse/user-data')/'.agent-token').read_text().strip()
headers={'Authorization':'Bearer '+token,'X-OurVerse-Origin':'assistant'}
body=None;stream=None
if upload:
    source=Path(upload).resolve(strict=True)
    if source.parent!=Path('/srv/ourverse/incoming').resolve(strict=True):
        raise ValueError('Upload must come from the maintenance incoming directory.')
    if method!='POST' or parsed.path!='/api/v1/assets/upload' or parsed.query:
        raise ValueError('--file only supports POST /api/v1/assets/upload.')
    route+='?'+urlencode({'filename':sys.argv[4]})
    stream=source.open('rb');body=stream
    headers.update({'Content-Type':'application/octet-stream','Content-Length':str(source.stat().st_size)})
else:
    body=sys.stdin.buffer.read() or None
    if body is not None:
        json.loads(body);headers['Content-Type']='application/json'
try:
    try:
        with build_opener(ProxyHandler({})).open(Request('http://127.0.0.1:8765'+route,
                data=body,headers=headers,method=method),timeout=600) as response:
            value=json.load(response)
    except HTTPError as error:
        sys.stdout.buffer.write(error.read());raise SystemExit(2)
    if upload:
        asset=value.get('asset',{})
        if asset.get('sha256')!=sys.argv[5]:
            raise ValueError('Imported original hash mismatch; incoming copy retained.')
        stream.close();stream=None
        source.unlink()  # Only this verified transport copy; never a library original.
    print(json.dumps(value,ensure_ascii=False,indent=2))
finally:
    if stream is not None:stream.close()
'''


def ssh_base(alias):
    if not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.@-]*', alias):
        raise ValueError('Use an SSH alias or a plain host name, without options.')
    return ['ssh', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
            '-o', 'ConnectTimeout=10', alias]


def context_path(alias):
    ssh_base(alias)  # Validate the alias before using it as a local filename.
    return Path.home()/'.ourverse'/('change-'+alias+'.json')


def current_commit():
    try:result=subprocess.run(['git','rev-parse','HEAD'],capture_output=True,text=True)
    except FileNotFoundError:return ''
    return result.stdout.strip() if result.returncode==0 else ''


def control(alias, action, body=None):
    payload=base64.urlsafe_b64encode(json.dumps(body or {},ensure_ascii=False).encode()).decode()
    result=subprocess.run(ssh_base(alias)+[shlex.join(['ourverse-collab',action,payload])],
                          input=b'',capture_output=True)
    if result.returncode:
        sys.stderr.buffer.write(result.stderr);raise RuntimeError('Collaboration command failed.')
    return json.loads(result.stdout)


def ssh_command(alias, arguments, service_user=True):
    remote = ['sudo', '-n', '-u', 'ourverse', '--'] + list(arguments) if service_user else list(arguments)
    state=context_path(alias)
    metadata={'commit':current_commit()}
    if state.exists():metadata['change_id']=json.loads(state.read_text())['change_id']
    payload=base64.urlsafe_b64encode(json.dumps(metadata).encode()).decode()
    return ssh_base(alias)+[shlex.join(['ourverse-exec',payload,'--',*remote])]


def execute(alias, arguments, *, data=None, input_file=None, capture=False, service_user=True):
    options = {'capture_output': True} if capture else {}
    if input_file is not None:
        options['stdin'] = input_file
    else:
        # Avoid waiting for input on read commands. Writers pass explicit bytes.
        options['input'] = data if data is not None else b''
    return subprocess.run(ssh_command(alias, arguments, service_user), **options)


def file_hash(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def upload(alias, local, name=None):
    local = Path(local).expanduser().resolve(strict=True)
    filename = name or (uuid.uuid4().hex + local.suffix)
    if filename in ('', '.', '..') or any(char in filename for char in ('/', '\\', '\0')):
        raise ValueError('Upload name must be a single filename.')
    with local.open('rb') as stream:
        result = execute(alias, [PYTHON, '-c', TRANSFER, 'upload', filename, file_hash(local)],
                         input_file=stream, capture=True)
    if result.returncode:
        sys.stderr.buffer.write(result.stderr)
        raise RuntimeError('Upload failed; no existing file was replaced.')
    return json.loads(result.stdout)


def download(alias, remote, local):
    local = Path(local).expanduser().absolute()
    if local.exists():raise FileExistsError('Download destination already exists.')
    fd, temporary = tempfile.mkstemp(prefix='.ourverse-download-', dir=local.parent)
    try:
        with os.fdopen(fd, 'wb') as output:
            result = subprocess.run(ssh_command(alias, [PYTHON, '-c', TRANSFER, 'download', remote]),
                                    stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.PIPE)
        if result.returncode:
            sys.stderr.buffer.write(result.stderr)
            raise RuntimeError('Download failed; partial local file was discarded.')
        # Publish atomically on the same filesystem; never replace an existing file.
        os.link(temporary, local)
        return {'path': str(local), 'sha256': file_hash(local), 'bytes': local.stat().st_size}
    finally:
        Path(temporary).unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host', default='ourverse-example', help='Existing SSH alias, configured outside Git')
    commands = parser.add_subparsers(dest='command', required=True)
    collaboration=commands.add_parser('collab')
    collaboration.add_argument('action',choices=('whoami','state','history'))
    changes=commands.add_parser('change').add_subparsers(dest='action',required=True)
    begin=changes.add_parser('begin')
    begin.add_argument('--kind',choices=('code','photos','maintenance'),required=True)
    begin.add_argument('--title',required=True);begin.add_argument('--expected',required=True)
    for action in ('finish','abort'):
        change=changes.add_parser(action);change.add_argument('--id')
        change.add_argument('--summary',required=True);change.add_argument('--test',action='append',default=[])
    commands.add_parser('status')
    for name in ('cli', 'run'):
        commands.add_parser(name).add_argument('arguments', nargs=argparse.REMAINDER)
    service = commands.add_parser('service')
    service.add_argument('action', choices=('status', 'logs', 'restart'))
    sending = commands.add_parser('upload')
    sending.add_argument('local');sending.add_argument('--name')
    receiving = commands.add_parser('download')
    receiving.add_argument('remote');receiving.add_argument('local')
    api = commands.add_parser('api')
    api.add_argument('method', choices=('GET', 'POST', 'PATCH', 'DELETE'))
    api.add_argument('route')
    source = api.add_mutually_exclusive_group()
    source.add_argument('--json', help='Local UTF-8 JSON file or - for stdin')
    source.add_argument('--file', help='One local photo, streamed to the online upload API')
    args = parser.parse_args(argv)
    try:
        if args.command=='collab':
            print(json.dumps(control(args.host,args.action),ensure_ascii=False,indent=2));return 0
        if args.command=='change':
            state=context_path(args.host)
            if args.action=='begin':
                if state.exists():raise ValueError('A local change context already exists. Inspect collab state and finish or abort it first.')
                value=control(args.host,'begin',{'kind':args.kind,'title':args.title,'expected':args.expected,'commit':current_commit()})
                state.parent.mkdir(parents=True,exist_ok=True)
                state.write_text(json.dumps(value),encoding='utf-8')
            else:
                identifier=args.id or (json.loads(state.read_text())['change_id'] if state.exists() else None)
                value=control(args.host,args.action,{'id':identifier,'summary':args.summary,'tests':args.test})
                state.unlink(missing_ok=True)
            print(json.dumps(value,ensure_ascii=False,indent=2));return 0
        if args.command in ('status', 'cli'):
            arguments = ['status'] if args.command == 'status' else args.arguments
            if not arguments:raise ValueError('Supply a domain CLI command.')
            if arguments[0] in ('serve', 'restore', 'import', 'init') or any(
                    x == '--demo' or x == '--root' or x.startswith('--root=') for x in arguments):
                raise ValueError('This entry uses the live root; offline maintenance requires an explicit run command. Use api for online photo uploads.')
            data = None
            if '--json' in arguments:
                position = arguments.index('--json') + 1
                filename = arguments[position]
                data = sys.stdin.buffer.read() if filename == '-' else Path(filename).read_bytes()
                data = json.dumps(json.loads(data.decode('utf-8-sig')), ensure_ascii=False).encode('utf-8')
                arguments = arguments[:position] + ['-'] + arguments[position+1:]
            result = execute(args.host, [PYTHON, APP+'/ourverse.py', '--root', ROOT, *arguments], data=data)
        elif args.command == 'run':
            arguments = args.arguments[1:] if args.arguments[:1] == ['--'] else args.arguments
            if not arguments:raise ValueError('Supply an executable and arguments; use /bin/sh -c explicitly when needed.')
            result = execute(args.host, ['/bin/sh', '-c', 'cd /srv/ourverse/app && exec "$@"',
                                         'ourverse-maintenance', *arguments], data=sys.stdin.buffer.read() if not sys.stdin.isatty() else b'')
        elif args.command == 'service':
            command = ['sudo', '-n'] + ({
                'status': ['/usr/bin/systemctl', 'status', SERVICE, '--no-pager'],
                'logs': ['/usr/bin/journalctl', '-u', SERVICE, '-n', '100', '--no-pager'],
                'restart': ['/usr/bin/systemctl', 'restart', SERVICE],
            }[args.action])
            result = execute(args.host, command, service_user=False)
        elif args.command == 'upload':
            print(json.dumps(upload(args.host, args.local, args.name), ensure_ascii=False));return 0
        elif args.command == 'download':
            print(json.dumps(download(args.host, args.remote, args.local), ensure_ascii=False));return 0
        else:
            data = None
            if args.json:
                data = sys.stdin.buffer.read() if args.json == '-' else Path(args.json).read_bytes()
                data = json.dumps(json.loads(data.decode('utf-8-sig')), ensure_ascii=False).encode('utf-8')
            if args.file and (args.method != 'POST' or args.route != '/api/v1/assets/upload'):
                raise ValueError('--file only supports POST /api/v1/assets/upload.')
            if args.file and not 0 < Path(args.file).stat().st_size <= 150 * 1024 * 1024:
                raise ValueError('Photo size must be between 1 byte and 150 MiB.')
            uploaded = upload(args.host, args.file) if args.file else None
            remote_args = [PYTHON, '-c', API, args.method, args.route,
                           uploaded['path'] if uploaded else '', Path(args.file).name if uploaded else '',
                           uploaded['sha256'] if uploaded else '']
            result = execute(args.host, remote_args, data=data)
        return result.returncode
    except (OSError, ValueError, RuntimeError, IndexError) as error:
        print(str(error), file=sys.stderr);return 2


if __name__ == '__main__':
    raise SystemExit(main())
