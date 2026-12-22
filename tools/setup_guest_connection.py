"""On Guest's computer, replace a short-lived bootstrap key with a newly generated local key."""
import argparse
import base64
import json
import os
from pathlib import Path
import re
import shlex
import subprocess

HOST = os.getenv('OURVERSE_SSH_HOST', '')
HOST_PUBLIC = os.getenv('OURVERSE_SSH_HOST_KEY', '')


def require_host():
    if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9.-]*', HOST) or not re.fullmatch(r'ssh-ed25519 [a-zA-Z0-9+/]+=*', HOST_PUBLIC):
        raise ValueError('Set OURVERSE_SSH_HOST and verified OURVERSE_SSH_HOST_KEY (ssh-ed25519 + base64).')


def restrict_key(path):
    if os.name=='nt':
        user=subprocess.check_output(['whoami'],text=True).strip()
        for extra in (['/inheritance:r','/grant:r',user+':(F)'],
                      ['/remove:g','*S-1-1-0','*S-1-5-11','*S-1-5-32-545']):
            subprocess.run(['icacls',str(path),*extra],check=True,capture_output=True)
    else:path.chmod(0o600)


def main():
    require_host()
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bootstrap-key',type=Path,required=True)
    args=parser.parse_args()
    bootstrap=args.bootstrap_key.expanduser().resolve(strict=True)
    folder=Path.home()/'.ssh';folder.mkdir(mode=0o700,exist_ok=True)
    known=folder/'ourverse_known_hosts'
    expected=HOST+' '+HOST_PUBLIC+'\n'
    if known.exists() and known.read_text().strip()!=expected.strip():
        raise ValueError('Existing dedicated host key differs; verify it before proceeding.')
    known.write_text(expected,encoding='ascii')
    restrict_key(bootstrap)
    def config_path(path):return '"'+path.as_posix().replace('"','\\"')+'"'

    def call(key,action,body=None):
        payload=base64.urlsafe_b64encode(json.dumps(body or {}).encode()).decode()
        command=['ssh','-i',str(key),'-o','IdentitiesOnly=yes','-o','BatchMode=yes',
                 '-o','StrictHostKeyChecking=yes','-o','HostKeyAlgorithms=ssh-ed25519',
                 '-o','UserKnownHostsFile='+config_path(known),'-o','ConnectTimeout=10',
                 'ourverse-maint@'+HOST,shlex.join(['ourverse-collab',action,payload])]
        result=subprocess.run(command,input=b'',capture_output=True)
        if result.returncode:
            raise RuntimeError(result.stderr.decode(errors='replace'))
        return json.loads(result.stdout)

    temporary=call(bootstrap,'whoami')
    if temporary['actor']!='guest' or not temporary['bootstrap']:
        raise ValueError('Expected Guest bootstrap credentials, not another actor or a permanent key.')
    key=folder/'ourverse_guest_ed25519'
    if not key.exists():
        subprocess.run(['ssh-keygen','-t','ed25519','-N','','-C','ourverse-guest-codex','-f',str(key)],
                       check=True,capture_output=True)
    restrict_key(key)
    public=Path(str(key)+'.pub').read_text().strip()
    registered=call(bootstrap,'key-register',{'public':public})
    verified=call(key,'whoami')
    if verified['actor']!='guest' or verified['bootstrap'] or verified['key_fingerprint']!=registered['new_key']:
        raise ValueError('New identity verification failed; bootstrap was not revoked.')
    config=folder/'config'
    old=config.read_text(encoding='utf-8-sig') if config.exists() else ''
    block=('Host ourverse-example\n    HostName '+HOST+'\n    User ourverse-maint\n    Port 22\n'
           '    IdentityFile '+config_path(key)+'\n    IdentitiesOnly yes\n    BatchMode yes\n'
           '    StrictHostKeyChecking yes\n    HostKeyAlgorithms ssh-ed25519\n'
           '    UserKnownHostsFile '+config_path(known)+'\n    ForwardAgent no\n    RequestTTY no\n')
    if re.search(r'^\s*Host\s+.*\bourverse-example\b',old,re.M):
        # Never overwrite an unrelated alias. A completed prior setup is safe to reuse.
        result=subprocess.run(['ssh','-G','ourverse-example'],capture_output=True,text=True,check=True)
        if key.as_posix().lower() not in result.stdout.replace('\\','/').lower():
            raise ValueError('Alias ourverse-example already exists with another identity. Keep the bootstrap and inspect config.')
    else:
        if old:(folder/'config.before-ourverse-guest').write_text(old,encoding='utf-8')
        config.write_text(block+'\n'+old,encoding='utf-8')
    call(key,'key-revoke',{'key':temporary['key_fingerprint']})
    print(json.dumps({'configured':True,'actor':'guest','name':'协作者','alias':'ourverse-example',
                      'key_fingerprint':verified['key_fingerprint'],'bootstrap_revoked':True},ensure_ascii=False,indent=2))


if __name__=='__main__':main()
