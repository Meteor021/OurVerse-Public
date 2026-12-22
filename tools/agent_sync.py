"""Read shared agent instructions and changes since this computer's last successful fetch."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

try:
    from . import ourverse_cloud as cloud
except ImportError:  # python tools/agent_sync.py, or the two scripts in an onboarding folder
    import ourverse_cloud as cloud


DOCUMENTS = ('AGENTS.md', 'docs/AGENT_STATE.md')


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def changes_since(rows, previous):
    """Compare entire records, including active -> completed transitions with the same ID."""
    fingerprints = {row['id']: digest(row) for row in rows}
    changed = [row for row in rows if previous.get(row['id']) != fingerprints[row['id']]]
    # No common anchor means the limited server window cannot prove complete coverage.
    gap = bool(previous) and not (previous.keys() & fingerprints.keys())
    return changed, fingerprints, gap


def read_domain(alias, command):
    result = cloud.execute(alias, [cloud.PYTHON, cloud.APP+'/ourverse.py', '--root', cloud.ROOT,
                                   command], capture=True)
    if result.returncode:
        raise RuntimeError('Cannot read cloud '+command+': '+result.stderr.decode(errors='replace'))
    return json.loads(result.stdout)


def collect(alias):
    identity = cloud.control(alias, 'whoami')
    if identity['actor'] not in ('owner', 'guest'):
        raise ValueError('Unexpected SSH actor; inspect the connection before continuing.')
    start = cloud.control(alias, 'state')
    history = cloud.control(alias, 'history')['changes']
    documents = {}
    with tempfile.TemporaryDirectory(prefix='ourverse-agent-sync-') as temporary:
        for index, name in enumerate(DOCUMENTS):
            local = Path(temporary)/str(index)
            cloud.download(alias, cloud.APP+'/'+name, local)
            documents[name] = {'sha256': cloud.file_hash(local), 'content': local.read_text(encoding='utf-8')}
    status = read_domain(alias, 'status')
    audit = read_domain(alias, 'history')
    end = cloud.control(alias, 'state')
    latest = cloud.control(alias, 'history')['changes']
    if start != end or history != latest:
        raise RuntimeError('A shared change occurred during sync. Retry and read the new state; checkpoint unchanged.')
    # Browser edits do not take the SSH lease. Always re-read each target record before writing.
    return {'identity': identity, 'state': end, 'changes': latest, 'domain_audit': audit,
            'status': status, 'documents': documents}


def summarize(value, previous):
    changes, change_hashes, change_gap = changes_since(value['changes'], previous.get('changes', {}))
    audit, audit_hashes, audit_gap = changes_since(value['domain_audit'], previous.get('domain_audit', {}))
    hashes = {name: item['sha256'] for name, item in value['documents'].items()}
    first = not previous
    report = {
        'identity': value['identity'], 'state': value['state'], 'status': value['status'],
        'first_fetch_on_this_computer': first, 'previous_fetch_utc': previous.get('fetched_at'),
        'source_changed_since_fetch': None if first else previous.get('source_revision') != value['state']['source_revision'],
        'documents_changed_since_fetch': [name for name, sha in hashes.items()
                                           if previous.get('documents', {}).get(name) != sha],
        'new_or_updated_changes': changes,
        'domain_changes_in_window': len(audit),
        'domain_changes': audit[:10] if first else audit,
        'history_gap': {'collaboration': change_gap, 'domain': audit_gap},
        'history_limits': {'collaboration': 50, 'domain': 200},
        'documents': value['documents'],
        'notes': [
            'Checkpoint means successfully fetched, not read, approved, or permission to write.',
            'Read both documents and relevant change summaries on every task, including a new chat.',
            'First fetch shows at most 10 domain audit rows; use cli history for the full current 200-row window.',
            'A history gap requires investigation before writes; limited windows do not prove no older changes.',
            'Re-read target records before writing. Browser updates can occur outside the SSH write lease.',
            'Git commit, cloud source revision and photo data are separate; sync never pulls or deploys code.',
        ],
    }
    checkpoint = {'fetched_at': datetime.now(timezone.utc).isoformat(),
                  'source_revision': value['state']['source_revision'], 'documents': hashes,
                  'changes': change_hashes, 'domain_audit': audit_hashes}
    return report, checkpoint


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host', default='ourverse-example')
    parser.add_argument('--no-checkpoint', action='store_true', help='Read without advancing this computer fetch baseline')
    args = parser.parse_args(argv)
    try:
        cloud.ssh_base(args.host)
        value = collect(args.host)
        path = Path.home()/'.ourverse'/('sync-'+args.host+'-'+value['identity']['actor']+'.json')
        previous = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
        if previous.get('key_fingerprint') != value['identity']['key_fingerprint']:
            previous = {}  # A different key is a fresh observation baseline.
        report, checkpoint = summarize(value, previous)
        checkpoint['key_fingerprint'] = value['identity']['key_fingerprint']
        print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
        if any(report['history_gap'].values()):
            raise RuntimeError('History window no longer contains the previous baseline. Investigate the gap; checkpoint unchanged.')
        if not args.no_checkpoint:
            path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                              prefix='.sync-', delete=False) as stream:
                temporary = Path(stream.name)
                json.dump(checkpoint, stream, ensure_ascii=False, indent=2)
            try:
                os.replace(temporary, path)
            finally:
                temporary.unlink(missing_ok=True)
        return 0
    except (OSError, ValueError, RuntimeError, KeyError) as error:
        print(str(error), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
