"""Forced SSH command: resume one fixed backup, verify it, then atomically publish it."""
import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import sys
from pathlib import Path


def emit(value):
    print(json.dumps(value), flush=True)


def receive(config, stream):
    folder = Path(config['incoming']).resolve()
    name = config['filename']
    size, expected = int(config['bytes']), config['sha256']
    if folder.name != 'incoming' or Path(name).name != name or not name.endswith('.ovbackup'):
        raise ValueError('Invalid fixed destination')
    if not 0 < size < 20 * 1024**3 or not re.fullmatch('[a-f0-9]{64}', expected):
        raise ValueError('Invalid expected identity')
    folder.mkdir(parents=True, exist_ok=True)
    final, partial = folder / name, folder / (name + '.part')
    lock = (folder / '.receive.lock').open('a+b')
    try:
        if os.name == 'posix':
            import fcntl
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        if final.exists():
            if final.is_symlink() or final.stat().st_size != size:
                raise ValueError('Unexpected destination already exists')
            with final.open('rb') as f:
                digest = hashlib.file_digest(f, 'sha256').hexdigest()
            if digest != expected:
                raise ValueError('Existing destination identity mismatch')
            emit({'complete': True, 'offset': size, 'bytes': size, 'sha256': digest})
            return 0
        flags = os.O_CREAT | os.O_WRONLY | os.O_APPEND | getattr(os, 'O_NOFOLLOW', 0)
        fd = os.open(partial, flags, 0o600)
        with os.fdopen(fd, 'ab', buffering=1024 * 1024) as output:
            if not stat.S_ISREG(os.fstat(output.fileno()).st_mode):
                raise ValueError('Destination is not a regular file')
            offset = os.fstat(output.fileno()).st_size
            if offset > size:
                raise ValueError('Partial destination is oversized')
            if shutil.disk_usage(folder).free < size - offset + 1024**3:
                raise ValueError('Insufficient receive space')
            emit({'complete': False, 'offset': offset, 'bytes': size})
            remaining = size - offset
            while remaining:
                chunk = stream.read(min(1024 * 1024, remaining))
                if not chunk:
                    output.flush()
                    os.fsync(output.fileno())
                    emit({'complete': False, 'offset': size - remaining, 'status': 'partial'})
                    return 4
                output.write(chunk)
                remaining -= len(chunk)
            output.flush()
            os.fsync(output.fileno())
        if stream.read(1):
            raise ValueError('Unexpected trailing input')
        with partial.open('rb') as f:
            digest = hashlib.file_digest(f, 'sha256').hexdigest()
        if digest != expected:
            raise ValueError('Full backup hash mismatch; partial was retained for diagnosis')
        os.replace(partial, final)
        emit({'complete': True, 'bytes': size, 'sha256': digest, 'path': str(final)})
        return 0
    finally:
        lock.close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--config', required=True)
    p.add_argument('--drop-user', default='ourverse')
    args = p.parse_args()
    if os.environ.get('SSH_ORIGINAL_COMMAND'):
        raise SystemExit('This key only accepts the fixed backup stream; no remote commands.')
    config = json.loads(Path(args.config).read_text(encoding='utf-8'))
    if os.name == 'posix' and os.geteuid() == 0:
        import pwd
        user = pwd.getpwnam(args.drop_user)
        os.setgroups([])
        os.setgid(user.pw_gid)
        os.setuid(user.pw_uid)
    try:
        return receive(config, sys.stdin.buffer)
    except Exception as error:
        emit({'complete': False, 'error': str(error)})
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
