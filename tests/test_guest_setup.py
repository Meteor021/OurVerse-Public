"""Verify rotation ordering and preserve existing configuration without real credentials."""
import contextlib
import io
import json
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from tools import setup_guest_connection as setup


class GuestSetupTests(unittest.TestCase):
    def setUp(self):
        for field, value in [('HOST', 'example.test'), ('HOST_PUBLIC', 'ssh-ed25519 Zml4dHVyZQ==')]:
            mock = patch.object(setup, field, value)
            mock.start()
            self.addCleanup(mock.stop)
        self.temp=tempfile.TemporaryDirectory(prefix='ourverse guest setup test ')
        self.home=Path(self.temp.name)
        self.bootstrap=self.home/'bootstrap';self.bootstrap.write_text('non-credential test fixture')
        self.actions=[]

    def tearDown(self):self.temp.cleanup()

    def run_setup(self,wrong_identity=False):
        def run(args,**kwargs):
            if args[0]=='ssh-keygen':
                key=Path(args[args.index('-f')+1]);key.write_text('non-credential test fixture')
                Path(str(key)+'.pub').write_text('ssh-ed25519 fixture-public-key')
                return subprocess.CompletedProcess(args,0,b'',b'')
            if args[:2]==['ssh','-G']:
                return subprocess.CompletedProcess(args,0,'identityfile /unrelated-key\n','')
            action=shlex.split(args[-1])[1];self.actions.append(action)
            if action=='whoami':
                bootstrap=Path(args[2])==self.bootstrap
                value={'actor':'owner' if wrong_identity and not bootstrap else 'guest','bootstrap':bootstrap,
                       'key_fingerprint':'fixture-bootstrap' if bootstrap else 'fixture-permanent'}
            elif action=='key-register':value={'new_key':'fixture-permanent'}
            elif action=='key-revoke':value={'revoked_key':'fixture-bootstrap'}
            else:raise AssertionError(action)
            return subprocess.CompletedProcess(args,0,json.dumps(value).encode(),b'')
        with patch.object(Path,'home',return_value=self.home),patch.object(setup,'restrict_key'),\
             patch.object(setup.subprocess,'run',side_effect=run),\
             patch('sys.argv',['setup','--bootstrap-key',str(self.bootstrap)]),contextlib.redirect_stdout(io.StringIO()):
            setup.main()

    def test_revoke_only_after_new_local_key_identity_is_verified(self):
        folder=self.home/'.ssh';folder.mkdir()
        (folder/'config').write_text('Host unrelated\n    HostName example.test\n')
        self.run_setup()
        self.assertEqual(self.actions,['whoami','key-register','whoami','key-revoke'])
        self.assertTrue((folder/'ourverse_guest_ed25519').exists())
        self.assertIn('Host unrelated',(folder/'config').read_text())
        self.assertIn('Host ourverse-example',(folder/'config').read_text())
        self.assertIn('IdentityFile "'+(folder/'ourverse_guest_ed25519').as_posix()+'"',(folder/'config').read_text())

    def test_wrong_new_identity_keeps_bootstrap_authorized(self):
        with self.assertRaises(ValueError):self.run_setup(wrong_identity=True)
        self.assertNotIn('key-revoke',self.actions)

    def test_existing_alias_is_not_overwritten_or_bootstrap_revoked(self):
        folder=self.home/'.ssh';folder.mkdir()
        original='Host ourverse-example\n    IdentityFile /unrelated-key\n'
        (folder/'config').write_text(original)
        with self.assertRaises(ValueError):self.run_setup()
        self.assertEqual((folder/'config').read_text(),original)
        self.assertNotIn('key-revoke',self.actions)


if __name__=='__main__':unittest.main()
