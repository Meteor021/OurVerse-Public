"""Multi-device coordination and source snapshots never touch production data."""
import base64
from concurrent.futures import ThreadPoolExecutor
import contextlib
import io
import json
import os
from pathlib import Path
import shlex
import tarfile
import tempfile
import unittest
from unittest.mock import patch
from deployment import collaboration as c

PUBLIC='ssh-ed25519 '+base64.b64encode(b'\0\0\0\x0bssh-ed25519\0\0\0\x20'+b'a'*32).decode()


class CollaborationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='ourverse-collaboration-test-')
        self.root=Path(self.temp.name);self.app=self.root/'app';self.app.mkdir()
        (self.app/'ourverse.py').write_bytes(b'print(1)\n')
        self.journal=c.Journal(self.root/'state',self.app)
        self.revision=self.journal.snapshot()

    def tearDown(self):self.temp.cleanup()

    def begin(self,actor='owner'):
        return self.journal.begin(actor,'fixture-key',{'kind':'code','title':'Fixture change','expected':self.revision})

    def test_snapshot_excludes_photos_private_roots_and_recovers_old_source(self):
        private=self.app/'ourverse/demo-source';private.mkdir(parents=True)
        (private/'private.py').write_text('private fixture')
        (self.app/'a.jpg').write_bytes(b'private fixture')
        self.assertEqual(self.journal.snapshot(),self.revision)
        change=self.begin()
        (self.app/'ourverse.py').write_text('print(2)\n')
        result=self.journal.finish('owner','fixture-key',{'id':change['change_id'],'summary':'Updated fixture','tests':['fixture test passed']})
        self.assertEqual(result['changed_files'],['ourverse.py'])
        with tarfile.open(self.journal.state/'versions'/(self.revision+'.tar.gz')) as archive:
            self.assertEqual(archive.getnames(),['ourverse.py'])
            self.assertEqual(archive.extractfile('ourverse.py').read(),b'print(1)\n')

    def test_two_actors_cannot_begin_concurrently(self):
        def attempt(actor):
            try:return self.begin(actor)['change_id']
            except ValueError:return None
        with ThreadPoolExecutor(max_workers=2) as workers:results=list(workers.map(attempt,['owner','guest']))
        self.assertEqual(sum(x is not None for x in results),1)

    def test_other_actor_cannot_write_or_finish_the_active_change(self):
        change=self.begin()
        with self.assertRaises(ValueError):self.journal.authorize('guest')
        with self.assertRaises(ValueError):self.journal.finish('guest','other',{'id':change['change_id'],'summary':'no'})
        self.assertEqual(self.journal.authorize('owner'),change['change_id'])

    def test_stale_source_baseline_is_rejected_without_acquiring_lock(self):
        (self.app/'ourverse.py').write_text('print(3)\n')
        with self.assertRaises(ValueError):self.begin()
        self.assertIsNone(self.journal.current())

    def test_abort_does_not_claim_to_undo_changed_files(self):
        change=self.begin();(self.app/'ourverse.py').write_text('print(4)\n')
        result=self.journal.finish('owner','fixture-key',{'id':change['change_id'],'summary':'Recorded unfinished fixture'},abort=True)
        self.assertEqual(result['status'],'aborted')
        self.assertEqual(result['changed_files'],['ourverse.py'])
        self.assertIsNone(self.journal.current())

    def gateway(self,args,metadata=None):
        key=c.fingerprint(PUBLIC)
        with self.journal.connect() as db:db.execute('INSERT OR REPLACE INTO keys VALUES(?,?,?,?,?,?)',(key,'owner',PUBLIC,0,None,1))
        original=shlex.join(['ourverse-exec',c.encoded(metadata or {}),'--',*args])
        with patch.object(c,'STATE',self.journal.state),patch.object(c,'APP',self.app),\
             patch.dict(os.environ,{'SSH_ORIGINAL_COMMAND':original}),\
             patch.object(c.subprocess,'run',return_value=type('Result',(),{'returncode':0})()) as run:
            code=c.gateway('owner',key)
            return code,run.call_args

    def test_client_actor_cannot_override_authenticated_key_identity(self):
        arguments=['sudo','-n','-u','ourverse','--',c.PYTHON,str(self.app/'ourverse.py'),
                   '--root','/srv/ourverse/user-data','status']
        code,_=self.gateway(arguments,{'actor':'guest'})
        self.assertEqual(code,0)
        events=self.journal.history()['events']
        self.assertTrue(events)
        self.assertEqual({x['actor'] for x in events},{'owner'})
        self.assertNotIn('sudo',str(events))  # Arguments and payloads are not copied into the log.

    def test_untracked_writes_and_maintenance_account_shell_are_rejected(self):
        with self.assertRaises(ValueError):self.gateway(['sudo','-n','-u','ourverse','--','/bin/sh','-c','echo fixture'])
        self.begin()
        with self.assertRaises(ValueError):self.gateway(['/bin/sh','-c','echo fixture'])

    def test_ssh_options_bind_actor_and_expire_bootstrap(self):
        line=c.key_line('guest',PUBLIC,'2026-11-03T00:00:00+00:00')
        self.assertIn('restrict,command=',line)
        self.assertIn('--actor guest',line)
        self.assertIn('expiry-time="20261103000000Z"',line)
        with self.assertRaises(ValueError):c.fingerprint('command="false" '+PUBLIC)


if __name__=='__main__':unittest.main()
