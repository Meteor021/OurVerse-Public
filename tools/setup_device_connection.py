"""Install one pre-registered, device-specific OurVerse credential without third-party packages."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile

HOST = os.getenv('OURVERSE_SSH_HOST', '')
HOST_PUBLIC = os.getenv('OURVERSE_SSH_HOST_KEY', '')


def require_host():
    if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9.-]*', HOST) or not re.fullmatch(r'ssh-ed25519 [a-zA-Z0-9+/]+=*', HOST_PUBLIC):
        raise ValueError('Set OURVERSE_SSH_HOST and verified OURVERSE_SSH_HOST_KEY (ssh-ed25519 + base64).')


def fingerprint(public):
    fields = public.strip().split()
    if len(fields) not in (2, 3) or fields[0] != 'ssh-ed25519':
        raise ValueError('Expected one Ed25519 public key.')
    raw = base64.b64decode(fields[1], validate=True)
    if len(raw) != 51 or raw[:19] != b'\0\0\0\x0bssh-ed25519\0\0\0\x20':
        raise ValueError('Invalid Ed25519 public key.')
    return 'SHA256:' + base64.b64encode(hashlib.sha256(raw).digest()).decode().rstrip('=')


def restrict_key(path):
    if os.name == 'nt':
        user = subprocess.check_output(['whoami'], text=True).strip()
        for options in (['/inheritance:r', '/grant:r', user + ':(F)'],
                        ['/remove:g', '*S-1-1-0', '*S-1-5-11', '*S-1-5-32-545']):
            subprocess.run(['icacls', str(path), *options], capture_output=True, check=True)
    else:
        path.chmod(0o600)


def public_of(key):
    result = subprocess.run(['ssh-keygen', '-y', '-f', str(key)], capture_output=True, check=True)
    return result.stdout.decode('ascii').strip()


def quoted(path):
    return '"' + path.as_posix().replace('"', '\\"') + '"'


def identity(key, known):
    command = ['ssh', '-F', os.devnull, '-i', str(key), '-o', 'IdentitiesOnly=yes',
               '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
               '-o', 'HostKeyAlgorithms=ssh-ed25519', '-o', 'ConnectTimeout=12',
               '-o', 'UserKnownHostsFile=' + quoted(known),
               'ourverse-maint@' + HOST, 'ourverse-collab whoami']
    result = subprocess.run(command, input=b'', capture_output=True)
    if result.returncode:
        raise RuntimeError('Server identity check failed: ' + result.stderr.decode(errors='replace'))
    return json.loads(result.stdout)


def verify_identity(value, data):
    if (value.get('actor') != data['actor'] or value.get('bootstrap') is not False
            or value.get('expires') is not None or value.get('key_fingerprint') != data['key_fingerprint']):
        raise ValueError('Server actor, key fingerprint or credential lifetime differs from this package.')


def alias_exists(config, alias):
    for line in config.splitlines():
        fields = shlex.split(line, comments=True)
        if fields and fields[0].lower() == 'host' and alias.lower() in [x.lower() for x in fields[1:]]:
            return True
    return False


def verify_existing_alias(alias, key):
    result = subprocess.run(['ssh', '-G', alias], capture_output=True, text=True, check=True)
    fields = [line.split(maxsplit=1) for line in result.stdout.splitlines() if line.strip()]
    values = {k: v for k, v in fields if k != 'identityfile'}
    keys = [v.replace('\\', '/').strip('"').lower() for k, v in fields if k == 'identityfile']
    if (values.get('hostname') != HOST or values.get('user') != 'ourverse-maint'
            or values.get('port') != '22' or keys != [key.as_posix().lower()]):
        raise ValueError('This SSH alias already uses another configuration. Keep it; choose --alias ourverse-new-device or review its configuration first.')


def install(manifest, alias='ourverse-example', home=None):
    require_host()
    if not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]*', alias):
        raise ValueError('Use a plain SSH alias.')
    manifest = Path(manifest).resolve(strict=True)
    data = json.loads(manifest.read_text(encoding='utf-8-sig'))
    actor, device = data['actor'], data['device']
    if actor not in ('owner', 'guest') or not re.fullmatch(r'[a-z][a-z0-9_-]{0,30}', device):
        raise ValueError('Unknown actor or device name.')
    name = f'ourverse_{actor}_{device}_ed25519'
    if data['private_key'] != name or data.get('expires') is not None:
        raise ValueError('This installer requires an explicitly named permanent device credential.')
    source = manifest.parent / name
    if source.is_symlink() or not source.is_file():
        raise ValueError('The package private key must be an ordinary local file.')
    restrict_key(source)
    public = public_of(source)
    if fingerprint(public) != data['key_fingerprint']:
        raise ValueError('Package private key and public fingerprint do not match.')
    folder = Path(home or Path.home()) / '.ssh'
    folder.mkdir(mode=0o700, exist_ok=True)
    key, known, config = folder / name, folder / 'ourverse_known_hosts', folder / 'config'
    if any(p.is_symlink() for p in (key, known, config)):
        raise ValueError('Inspect linked SSH configuration files before installing.')
    expected = HOST + ' ' + HOST_PUBLIC + '\n'
    if known.exists() and known.read_text().strip() != expected.strip():
        raise ValueError('The saved OurVerse host key differs. Verify it through the trusted administrator.')
    if key.exists() and fingerprint(public_of(key)) != data['key_fingerprint']:
        raise ValueError('A different private key already exists at the target path; it was preserved.')
    original = config.read_bytes() if config.exists() else b''
    old = original.decode('utf-8-sig')
    existing = alias_exists(old, alias)
    if existing:
        verify_existing_alias(alias, key)
    # Verify the new credential before copying it or changing the user's SSH config.
    with tempfile.TemporaryDirectory(prefix='ourverse-device-verify-') as temporary:
        pinned = Path(temporary) / 'known_hosts'
        pinned.write_text(expected, encoding='ascii')
        verified = identity(source, pinned)
        verify_identity(verified, data)
    if not key.exists():
        with key.open('xb') as output:
            output.write(source.read_bytes())
    restrict_key(key)
    known.write_text(expected, encoding='ascii')
    if not existing:
        block = (f'Host {alias}\n    HostName {HOST}\n    User ourverse-maint\n    Port 22\n'
                 f'    IdentityFile {quoted(key)}\n    IdentitiesOnly yes\n    BatchMode yes\n'
                 '    StrictHostKeyChecking yes\n    HostKeyAlgorithms ssh-ed25519\n'
                 f'    UserKnownHostsFile {quoted(known)}\n    ConnectTimeout 12\n'
                 '    ForwardAgent no\n    RequestTTY no\n')
        if original:
            with tempfile.NamedTemporaryFile(prefix='config.before-ourverse-', dir=folder, delete=False) as backup:
                backup.write(original)
        # Reset the match context so pre-existing global options retain their scope.
        config.write_text(block + '\nHost *\n' + old, encoding='utf-8', newline='')
    result = subprocess.run(['ssh', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
                             alias, 'ourverse-collab whoami'], input=b'', capture_output=True)
    try:
        if result.returncode:
            raise RuntimeError(result.stderr.decode(errors='replace'))
        verify_identity(json.loads(result.stdout), data)
    except Exception:
        if not existing:
            if original:
                config.write_bytes(original)
            else:
                config.unlink()
        raise
    return {'configured': True, 'actor': actor, 'device': device, 'alias': alias,
            'key_fingerprint': verified['key_fingerprint'], 'bootstrap': False, 'expires': None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path, default=Path(__file__).with_name('device.json'))
    parser.add_argument('--alias', default='ourverse-example')
    args = parser.parse_args()
    print(json.dumps(install(args.manifest, args.alias), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
