"""Send a fixed local backup over strictly pinned SSH; the server key cannot run a shell."""
import argparse
import json
import subprocess
import sys
import time
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state', required=True)
    parser.add_argument('--receipt', required=True)
    parser.add_argument('--probe', action='store_true')
    args = parser.parse_args()
    state = json.loads(Path(args.state).read_text(encoding='utf-8-sig'))
    receipt = json.loads(Path(args.receipt).read_text(encoding='utf-8-sig'))
    import re
    if not re.fullmatch(r'[a-zA-Z0-9_][a-zA-Z0-9_-]*@[a-zA-Z0-9][a-zA-Z0-9.-]*', state.get('destination', '')):
        raise ValueError('Set destination to user@host in the local state file.')
    source = Path(receipt['path'])
    if source.stat().st_size != receipt['bytes']:
        raise RuntimeError('Local source size no longer matches backup receipt')
    command = ['ssh.exe', '-T', '-p', '22', '-i', state['key_path'], '-o', 'BatchMode=yes',
               '-o', 'IdentitiesOnly=yes', '-o', 'StrictHostKeyChecking=yes', '-o',
               'UserKnownHostsFile=' + state['known_hosts'], '-o', 'ConnectTimeout=15',
               '-o', 'ServerAliveInterval=15', '-o', 'ServerAliveCountMax=4', state['destination']]
    error_path = Path(state['directory']) / 'ssh-transfer.stderr'
    with error_path.open('wb') as errors:
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors)
        try:
            line = process.stdout.readline()
            if not line:
                raise RuntimeError('SSH receiver did not reply; see local SSH diagnostic file')
            hello = json.loads(line)
            print(json.dumps({'receiver': hello}), flush=True)
            if hello.get('complete'):
                process.stdin.close()
            elif args.probe:
                process.stdin.close()
            else:
                offset = int(hello['offset'])
                if hello.get('bytes') != receipt['bytes'] or not 0 <= offset <= receipt['bytes']:
                    raise RuntimeError('Unexpected receive range')
                sent, started, last = offset, time.monotonic(), time.monotonic()
                with source.open('rb') as f:
                    f.seek(offset)
                    for chunk in iter(lambda: f.read(1024 * 1024), b''):
                        process.stdin.write(chunk)
                        sent += len(chunk)
                        current = time.monotonic()
                        if current - last >= 10:
                            print(json.dumps({'sent': sent, 'total': receipt['bytes'], 'percent': round(sent / receipt['bytes'] * 100, 1),
                                              'MiB_per_second': round((sent - offset) / max(current-started, 0.01) / 1024**2, 2)}), flush=True)
                            last = current
                process.stdin.close()
            replies = process.stdout.read().decode('utf-8', 'replace').strip()
            code = process.wait(timeout=180)
            if replies:
                print(replies, flush=True)
            if not args.probe and not hello.get('complete'):
                final = json.loads(replies.splitlines()[-1]) if replies else {}
                if not final.get('complete') or final.get('sha256') != receipt['sha256']:
                    raise RuntimeError('The remote backup has not been verified')
            if code and not (args.probe and code == 4):
                raise RuntimeError(f'SSH receiver exit {code}; see {error_path}')
            return 0
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=15)


if __name__ == '__main__':
    raise SystemExit(main())
