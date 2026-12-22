"""Device installation preserves unrelated SSH state and verifies the registered actor."""
import base64
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from tools import setup_device_connection as setup

PUBLIC = 'ssh-ed25519 ' + base64.b64encode(b'\0\0\0\x0bssh-ed25519\0\0\0\x20' + bytes(32)).decode()
OTHER = 'ssh-ed25519 ' + base64.b64encode(b'\0\0\0\x0bssh-ed25519\0\0\0\x20' + bytes([1]) * 32).decode()


class DeviceSetupTests(unittest.TestCase):
    def setUp(self):
        for field, value in [('HOST', 'example.test'), ('HOST_PUBLIC', 'ssh-ed25519 Zml4dHVyZQ==')]:
            mock = patch.object(setup, field, value)
            mock.start()
            self.addCleanup(mock.stop)
        self.temp = tempfile.TemporaryDirectory(prefix='ourverse device setup ')
        self.root = Path(self.temp.name)
        self.package = self.root / 'package'
        self.package.mkdir()
        self.keyname = 'ourverse_guest_laptop_ed25519'
        (self.package / self.keyname).write_text('non-credential fixture')
        self.data = {'actor': 'guest', 'device': 'laptop', 'private_key': self.keyname,
                     'key_fingerprint': setup.fingerprint(PUBLIC), 'expires': None}
        self.manifest = self.package / 'device.json'
        self.manifest.write_text(json.dumps(self.data))
        self.home = self.root / 'home'
        self.folder = self.home / '.ssh'
        self.folder.mkdir(parents=True)
        self.verified = {'actor': 'guest', 'bootstrap': False, 'expires': None,
                         'key_fingerprint': self.data['key_fingerprint']}

    def tearDown(self):
        self.temp.cleanup()

    def install(self, *, identity=None, alias_result=None, public=None):
        final = alias_result or subprocess.CompletedProcess([], 0, json.dumps(self.verified).encode(), b'')
        with patch.object(setup, 'restrict_key'), patch.object(setup, 'public_of', return_value=public or PUBLIC), \
             patch.object(setup, 'identity', return_value=identity or self.verified), \
             patch.object(setup.subprocess, 'run', return_value=final):
            return setup.install(self.manifest, home=self.home)

    def test_install_preserves_existing_global_options_and_unrelated_hosts(self):
        old = 'ServerAliveInterval 30\nHost unrelated\n    HostName example.test\n'
        (self.folder / 'config').write_text(old)
        value = self.install()
        config = (self.folder / 'config').read_text()
        self.assertTrue(config.endswith('Host *\n' + old))
        self.assertIn('StrictHostKeyChecking yes', config)
        self.assertEqual(value['actor'], 'guest')
        self.assertFalse(value['bootstrap'])
        self.assertTrue((self.folder / self.keyname).exists())
        self.assertEqual(next(self.folder.glob('config.before-ourverse-*')).read_text(), old)

    def test_wrong_server_actor_stops_before_installing_private_key_or_config(self):
        bad = {**self.verified, 'actor': 'owner'}
        with self.assertRaises(ValueError):
            self.install(identity=bad)
        self.assertFalse((self.folder / self.keyname).exists())
        self.assertFalse((self.folder / 'config').exists())

    def test_bootstrap_expiry_and_fingerprint_are_checked(self):
        for changes in ({'bootstrap': True}, {'expires': '2030-01-01'}, {'key_fingerprint': 'wrong'}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                setup.verify_identity({**self.verified, **changes}, self.data)

    def test_wrong_package_key_is_rejected_before_network_or_install(self):
        with self.assertRaises(ValueError), patch.object(setup, 'identity') as remote:
            self.install(public=OTHER)
        remote.assert_not_called()
        self.assertFalse((self.folder / 'config').exists())

    def test_different_target_key_is_never_overwritten(self):
        target = self.folder / self.keyname
        target.write_text('existing different credential fixture')
        with patch.object(setup, 'restrict_key'), \
             patch.object(setup, 'public_of', side_effect=[PUBLIC, OTHER]), self.assertRaises(ValueError):
            setup.install(self.manifest, home=self.home)
        self.assertEqual(target.read_text(), 'existing different credential fixture')

    def test_conflicting_alias_is_preserved(self):
        old = 'Host ourverse-example\n    HostName example.test\n'
        (self.folder / 'config').write_text(old)
        with patch.object(setup, 'verify_existing_alias', side_effect=ValueError('conflict')), self.assertRaises(ValueError):
            self.install()
        self.assertEqual((self.folder / 'config').read_text(), old)
        self.assertFalse((self.folder / self.keyname).exists())

    def test_alias_verification_failure_restores_existing_config(self):
        old = b'ServerAliveInterval 30\r\nHost unrelated\r\n'
        (self.folder / 'config').write_bytes(old)
        failed = subprocess.CompletedProcess([], 255, b'', b'fixture connection failed')
        with self.assertRaises(RuntimeError):
            self.install(alias_result=failed)
        self.assertEqual((self.folder / 'config').read_bytes(), old)

    def test_repeated_installation_preserves_matching_alias(self):
        self.install()
        original = (self.folder / 'config').read_bytes()
        with patch.object(setup, 'verify_existing_alias') as verify:
            self.install()
        verify.assert_called_once()
        self.assertEqual((self.folder / 'config').read_bytes(), original)

    def test_unexpected_host_key_is_preserved(self):
        known = self.folder / 'ourverse_known_hosts'
        known.write_text('different host key fixture')
        with self.assertRaises(ValueError):
            self.install()
        self.assertEqual(known.read_text(), 'different host key fixture')


if __name__ == '__main__':
    unittest.main()
