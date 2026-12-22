"""Per-key SSH attribution and cooperative change history, separate from photo data."""
import argparse
import base64
from contextlib import contextmanager
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import shlex
import sqlite3
import subprocess
import sys
import tarfile
import uuid

ACTORS = {'owner': '管理员', 'guest': '协作者'}
PYTHON = '/srv/ourverse/venv/bin/python'
APP = Path('/srv/ourverse/app')
STATE = Path.home()/'channel/state'
GATEWAY = Path.home()/'channel/collaboration.py'


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')


def encoded(value):
    return base64.urlsafe_b64encode(json.dumps(value, ensure_ascii=False).encode()).decode()


def decoded(value):
    if len(value) > 100000:raise ValueError('Control message too large.')
    result = json.loads(base64.urlsafe_b64decode(value).decode())
    if not isinstance(result, dict):raise ValueError('Expected an object.')
    return result


def fingerprint(public):
    fields = public.strip().split()
    if len(fields) not in (2, 3) or fields[0] != 'ssh-ed25519':
        raise ValueError('One plain Ed25519 public key is required.')
    raw = base64.b64decode(fields[1], validate=True)
    if len(raw) != 51 or raw[:19] != b'\0\0\0\x0bssh-ed25519\0\0\0\x20':
        raise ValueError('Invalid Ed25519 public key.')
    return 'SHA256:'+base64.b64encode(hashlib.sha256(raw).digest()).decode().rstrip('=')


def key_line(actor, public, expires=None):
    key = fingerprint(public)
    command = shlex.join([PYTHON, str(GATEWAY), 'gateway', '--actor', actor, '--key', key])
    options = ['restrict', 'command="'+command.replace('"', '\\"')+'"']
    if expires:
        stamp = dt.datetime.fromisoformat(expires).astimezone(dt.timezone.utc)
        options.append('expiry-time="'+stamp.strftime('%Y%m%d%H%M%SZ')+'"')
    return ','.join(options)+' '+' '.join(public.split()[:2])+' ourverse-'+actor+'-codex'


def source_files(app):
    root_names = {'ourverse.py', 'check_runtime.py', 'requirements.txt', 'requirements-cloud.txt',
                  'ourverse.cmd', 'Start_OurVerse.cmd'}
    extensions = {'.py', '.sql', '.js', '.css', '.html', '.svg', '.txt', '.example'}
    for path in sorted(app.rglob('*')):
        relative = path.relative_to(app)
        if any(x.startswith('.') or x in ('__pycache__', 'demo-source', 'user-data', 'pilot-data',
                                           'demo-data', 'runtime', 'site-packages') for x in relative.parts):continue
        selected = (len(relative.parts) == 1 and relative.name in root_names) or (
            relative.parts[0] in ('ourverse', 'tests', 'deployment', 'tools') and path.suffix in extensions)
        if selected and path.is_file():
            if path.is_symlink() or not path.resolve().is_relative_to(app.resolve()):
                raise ValueError('Source links are not allowed: '+str(relative))
            yield relative.as_posix(), path


class Journal:
    def __init__(self, state=None, app=None):
        self.state, self.app = Path(state or STATE), Path(app or APP)
        self.state.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, time TEXT, actor TEXT,
                    key_id TEXT, operation TEXT, phase TEXT, change_id TEXT, exit_code INTEGER, detail TEXT);
                CREATE TABLE IF NOT EXISTS changes(id TEXT PRIMARY KEY, actor TEXT, key_id TEXT,
                    kind TEXT, title TEXT, started TEXT, finished TEXT, status TEXT, before_id TEXT,
                    after_id TEXT, commit_id TEXT, summary TEXT, tests TEXT, diff TEXT);
                CREATE TABLE IF NOT EXISTS active(singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                    change_id TEXT REFERENCES changes(id));
                CREATE TABLE IF NOT EXISTS keys(key_id TEXT PRIMARY KEY, actor TEXT, public TEXT,
                    bootstrap INTEGER, expires TEXT, enabled INTEGER);
            ''')

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.state/'collaboration.sqlite3', timeout=30)
        db.row_factory = sqlite3.Row
        try:
            with db:yield db
        finally:db.close()

    def event(self, actor, key, operation, phase, *, change=None, code=None, detail=None):
        detail={'ssh_source_ip':os.environ.get('SSH_CONNECTION','').split(' ')[0],**(detail or {})}
        with self.connect() as db:
            db.execute('INSERT INTO events(time,actor,key_id,operation,phase,change_id,exit_code,detail) VALUES(?,?,?,?,?,?,?,?)',
                       (now(), actor, key, operation, phase, change, code, json.dumps(detail, ensure_ascii=False)))

    def snapshot(self):
        files = list(source_files(self.app))
        if not files:raise ValueError('Refusing an empty source snapshot.')
        manifest = {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in files}
        digest = hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
        folder = self.state/'versions';folder.mkdir(exist_ok=True)
        archive = folder/(digest+'.tar.gz')
        if not archive.exists():
            temporary = folder/(uuid.uuid4().hex+'.part')
            try:
                with tarfile.open(temporary, 'w:gz') as tar:
                    for name, path in files:tar.add(path, arcname=name, recursive=False)
                # Detect a source update during capture rather than recording a mixed snapshot.
                if manifest != {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in source_files(self.app)}:
                    raise ValueError('Source changed during snapshot; retry after the other writer finishes.')
                os.replace(temporary, archive)
            finally:temporary.unlink(missing_ok=True)
        (folder/(digest+'.json')).write_text(json.dumps(manifest, indent=2), encoding='utf-8')
        return digest

    def current(self):
        with self.connect() as db:
            row = db.execute('SELECT changes.* FROM active JOIN changes ON changes.id=active.change_id').fetchone()
            return dict(row) if row else None

    def begin(self, actor, key, body):
        if body.get('kind') not in ('code', 'photos', 'maintenance'):raise ValueError('Unknown change kind.')
        title = str(body.get('title') or '').strip()
        if not title or len(title) > 500:raise ValueError('A short change title is required.')
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT 1 FROM active').fetchone():raise ValueError('Another change is active; inspect it before writing.')
            revision = self.snapshot()
            if body.get('expected') != revision:
                raise ValueError('Source baseline is stale. Run collab state and reconcile local source first.')
            change = dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8]
            commit = str(body.get('commit') or '')
            if commit and (len(commit) != 40 or any(x not in '0123456789abcdef' for x in commit)):
                raise ValueError('Git revision must be a full commit ID, or empty when unknown.')
            db.execute('INSERT INTO changes(id,actor,key_id,kind,title,started,status,before_id,commit_id) VALUES(?,?,?,?,?,?,?,?,?)',
                       (change, actor, key, body['kind'], title, now(), 'active', revision, commit))
            db.execute('INSERT INTO active VALUES(1,?)', (change,))
        self.event(actor, key, 'change.begin', 'done', change=change)
        return {'change_id': change, 'actor': actor, 'before_source': revision}

    def finish(self, actor, key, body, abort=False):
        summary = str(body.get('summary') or '').strip()
        if not summary:raise ValueError('A result or abort reason is required.')
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT changes.* FROM active JOIN changes ON changes.id=active.change_id').fetchone()
            if not row or row['actor'] != actor:raise ValueError('Only the active actor may finish or abort this change.')
            if body.get('id') != row['id']:raise ValueError('Change ID does not match the active change.')
            running=db.execute("SELECT sum(CASE WHEN phase='started' THEN 1 WHEN phase='finished' THEN -1 ELSE 0 END) FROM events WHERE change_id=?",(row['id'],)).fetchone()[0] or 0
            if running and not abort:raise ValueError('Commands are still running or lost their completion event; inspect before aborting.')
            after = self.snapshot()
            folder = self.state/'versions'
            before_files = json.loads((folder/(row['before_id']+'.json')).read_text())
            after_files = json.loads((folder/(after+'.json')).read_text())
            diff = [name for name in sorted(before_files.keys() | after_files.keys()) if before_files.get(name) != after_files.get(name)]
            status = 'aborted' if abort else 'completed'
            db.execute('UPDATE changes SET finished=?,status=?,after_id=?,summary=?,tests=?,diff=? WHERE id=?',
                       (now(), status, after, summary, json.dumps(body.get('tests', []), ensure_ascii=False), json.dumps(diff), row['id']))
            db.execute('DELETE FROM active WHERE singleton=1')
        self.event(actor, key, 'change.'+status, 'done', change=row['id'])
        return {'change_id':row['id'], 'status':status, 'after_source':after, 'changed_files':diff,
                'note':'Abort records the current state; it does not roll back files or photos.' if abort else 'Recorded.'}

    def history(self):
        with self.connect() as db:
            return {'changes':[dict(row) for row in db.execute('SELECT * FROM changes ORDER BY started DESC LIMIT 50')],
                    'events':[dict(row) for row in db.execute('SELECT * FROM events ORDER BY id DESC LIMIT 100')]}

    def authorize(self, actor, requested=None):
        current = self.current()
        if not current or current['actor'] != actor:
            raise ValueError('A write requires your active change. Use collab state, then change begin.')
        if requested and requested != current['id']:raise ValueError('Stale change ID.')
        return current['id']


def classify(arguments):
    """Conservative: unknown programs require a change; metadata cannot grant read access."""
    args = list(arguments)
    if args[:6] == ['sudo', '-n', '-u', 'ourverse', '--', PYTHON]:
        tail = args[6:]
        if tail[:3] == [str(APP/'ourverse.py'), '--root', '/srv/ourverse/user-data']:
            command = tail[3] if len(tail)>3 else ''
            return 'cli.'+command, command in ('status', 'schema', 'get', 'list', 'history', 'check')
        if len(tail) >= 4 and tail[0] == '-c':
            # These exact protocol program hashes are installed from the reviewed local helper.
            from_program = hashlib.sha256(tail[1].encode()).hexdigest()
            allowed = json.loads((STATE.parent/'protocol-programs.json').read_text())
            if from_program == allowed.get('transfer') and tail[2] in ('upload', 'download'):
                return 'transfer.'+tail[2], True  # Only staging files, not production edits.
            if from_program == allowed.get('api'):
                return 'api.'+tail[2]+':'+tail[3].split('?')[0], tail[2] in ('GET', 'HEAD')
    if args in (['sudo','-n','/usr/bin/systemctl','status','ourverse-cloud.service','--no-pager'],
                ['sudo','-n','/usr/bin/journalctl','-u','ourverse-cloud.service','-n','100','--no-pager']):
        return 'service.read', True
    if args in (['id'], ['whoami'], ['pwd']):return 'identity.read', True
    return 'exec', False


def write_keys(journal):
    with journal.connect() as db:rows = list(db.execute('SELECT * FROM keys WHERE enabled=1'))
    path = Path.home()/'.ssh/authorized_keys'
    # Preserve unrelated keys; only replace this installation's managed entries.
    existing = path.read_text().splitlines() if path.exists() else []
    preserved = [line for line in existing if str(GATEWAY) not in line]
    for row in rows:
        # The initial Owner key may still be an unmanaged line during bootstrap.
        blob = row['public'].split()[1]
        preserved = [line for line in preserved if blob not in line.split()]
        preserved.append(key_line(row['actor'], row['public'], row['expires']))
    temporary = path.with_name('authorized_keys.'+uuid.uuid4().hex+'.part')
    temporary.write_text('\n'.join(preserved)+'\n', encoding='utf-8')
    temporary.chmod(0o600);os.replace(temporary, path)


def control(journal, actor, key, action, body):
    if action == 'whoami':
        with journal.connect() as db:row = db.execute('SELECT bootstrap,expires FROM keys WHERE key_id=?', (key,)).fetchone()
        return {'actor':actor,'name':ACTORS[actor],'key_fingerprint':key,
                'bootstrap':bool(row['bootstrap']) if row else None,'expires':row['expires'] if row else None,
                'channel_version':'1.0'}
    if action == 'state':return {'source_revision':journal.snapshot(),'active_change':journal.current()}
    if action == 'history':return journal.history()
    if action == 'begin':return journal.begin(actor,key,body)
    if action in ('finish','abort'):return journal.finish(actor,key,body,abort=action=='abort')
    if action == 'key-register':
        public = str(body.get('public') or '').strip();new_key = fingerprint(public)
        with journal.connect() as db:
            other = db.execute('SELECT actor FROM keys WHERE key_id=?', (new_key,)).fetchone()
            if other and other['actor'] != actor:raise ValueError('Key already belongs to another actor.')
            db.execute('INSERT INTO keys VALUES(?,?,?,?,?,?) ON CONFLICT(key_id) DO UPDATE SET enabled=1',
                       (new_key,actor,public,0,None,1))
        write_keys(journal);journal.event(actor,key,'key.register','done',detail={'new_key':new_key})
        return {'actor':actor,'new_key':new_key,'bootstrap':False}
    if action == 'key-revoke':
        target = str(body.get('key') or '')
        if target == key:raise ValueError('First verify a different key before revocation.')
        with journal.connect() as db:
            row = db.execute('SELECT actor,public FROM keys WHERE key_id=?', (target,)).fetchone()
            if not row or row['actor'] != actor:raise ValueError('Can only revoke your own registered key.')
            db.execute('UPDATE keys SET enabled=0 WHERE key_id=?', (target,))
        # Remove the revoked managed line; write_keys preserves unrelated identities.
        path=Path.home()/'.ssh/authorized_keys'
        blob=row['public'].split()[1]
        lines=[line for line in path.read_text().splitlines() if blob not in line.split()]
        temporary=path.with_name('authorized_keys.'+uuid.uuid4().hex+'.part')
        temporary.write_text('\n'.join(lines)+'\n');temporary.chmod(0o600);os.replace(temporary,path)
        journal.event(actor,key,'key.revoke','done',detail={'revoked_key':target})
        return {'revoked_key':target}
    if action == 'confirm-install':
        if actor != 'owner':raise ValueError('Installation confirmation belongs to Owner.')
        (journal.state.parent/'install-confirmed').touch();return {'confirmed':True}
    raise ValueError('Unknown collaboration action.')


def gateway(actor, key):
    os.umask(0o077)
    journal=Journal()
    with journal.connect() as db:
        registered=db.execute('SELECT * FROM keys WHERE key_id=? AND actor=? AND enabled=1',(key,actor)).fetchone()
    if not registered:raise ValueError('This key is not enabled.')
    if registered['expires'] and now() >= registered['expires']:raise ValueError('Bootstrap key expired.')
    original=os.environ.get('SSH_ORIGINAL_COMMAND','')
    parts=shlex.split(original)
    if parts[:1] == ['ourverse-collab']:
        if len(parts) not in (2,3):raise ValueError('Invalid collaboration command.')
        result=control(journal,actor,key,parts[1],decoded(parts[2]) if len(parts)==3 else {})
        print(json.dumps(result,ensure_ascii=False,indent=2));return 0
    if parts[:1] == ['ourverse-exec']:
        if len(parts)<4 or parts[2]!='--':raise ValueError('Invalid command envelope.')
        metadata=decoded(parts[1]);arguments=parts[3:]
    else:
        metadata={};arguments=parts
    if not arguments:raise ValueError('Use a command; interactive shells are disabled.')
    root_commands=(['sudo','-n','/usr/bin/systemctl','restart','ourverse-cloud.service'],
        ['sudo','-n','/usr/bin/systemctl','status','ourverse-cloud.service','--no-pager'],
        ['sudo','-n','/usr/bin/journalctl','-u','ourverse-cloud.service','-n','100','--no-pager'])
    if not (arguments[:5]==['sudo','-n','-u','ourverse','--'] or arguments in root_commands
            or arguments in (['id'],['whoami'],['pwd'])):
        raise ValueError('Only service-user commands, the three service controls, and identity reads are allowed. Use the helper; direct SFTP/shell access is disabled.')
    operation,read_only=classify(arguments)
    change=journal.authorize(actor,metadata.get('change_id')) if not read_only else None
    detail={'command_sha256':hashlib.sha256(shlex.join(arguments).encode()).hexdigest(),
            'source_commit':str(metadata.get('commit') or '')[:40]}
    journal.event(actor,key,operation,'started',change=change,detail=detail)
    try:
        result=subprocess.run(arguments)  # No re-parsing or shell evaluation of arguments.
        code=result.returncode
    except OSError:
        journal.event(actor,key,operation,'finished',change=change,code=127);raise
    journal.event(actor,key,operation,'finished',change=change,code=code)
    return code


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=['gateway'])
    parser.add_argument('--actor',choices=ACTORS,required=True);parser.add_argument('--key',required=True)
    args=parser.parse_args()
    try:return gateway(args.actor,args.key)
    except (ValueError,OSError,sqlite3.Error) as error:
        print(json.dumps({'error':str(error)},ensure_ascii=False),file=sys.stderr);return 2


if __name__=='__main__':raise SystemExit(main())
