import contextlib
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from PIL import Image
from ourverse.core import Store
from ourverse.cloud_auth import Auth
from deployment.receive_backup import receive
from deployment.merge_pilot import merge


class TransferTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.content = b'fixed test archive identity' * 500
        self.config = {'incoming': str(self.root / 'incoming'), 'filename': 'test.ovbackup', 'bytes': len(self.content), 'sha256': hashlib.sha256(self.content).hexdigest()}

    def tearDown(self):
        self.temporary.cleanup()

    def test_resume_and_atomic_publish(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(receive(self.config, io.BytesIO(self.content[:123])), 4)
            self.assertFalse((self.root / 'incoming/test.ovbackup').exists())
            self.assertEqual(receive(self.config, io.BytesIO(self.content[123:])), 0)
            self.assertEqual((self.root / 'incoming/test.ovbackup').read_bytes(), self.content)
            self.assertEqual(receive(self.config, io.BytesIO(b'')), 0)

    def test_wrong_hash_is_never_published(self):
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(ValueError):
            receive(self.config, io.BytesIO(b'x' * len(self.content)))
        self.assertFalse((self.root / 'incoming/test.ovbackup').exists())

    def test_destination_escape_is_rejected(self):
        with self.assertRaises(ValueError):
            receive({**self.config, 'filename': '../escape.ovbackup'}, io.BytesIO(self.content))

    def test_merge_preserves_phone_and_auth_without_synthetic_sample(self):
        pilot, target = Store(self.root / 'pilot-data', bootstrap=False), Store(self.root / 'user-data', bootstrap=False)
        stage = target.put('life_periods', {'title': 'existing stage'})
        original = target.put('memories', {'title': 'existing history', 'summary': 'kept', 'life_period_id': stage['id'], 'status': 'published'})
        phone_stage = pilot.put('life_periods', {'title': 'phone stage'})
        photo = self.root / 'phone.jpg'
        Image.new('RGB', (60, 40), 'green').save(photo)
        asset = pilot.import_file(photo)['asset']
        memory = pilot.put('memories', {'title': 'phone note', 'summary': 'new story', 'life_period_id': phone_stage['id'],
            'status': 'published', 'photos': [{'asset_id': asset['id'], 'display_level': 'highlight', 'is_cover': 1}]})
        fake = pilot.put('memories', {'title': 'synthetic excluded', 'summary': 'test only', 'life_period_id': phone_stage['id']})
        auth = Auth(pilot.root)
        auth.set_user('owner', 'a-fixture-password-only')
        session, _ = auth.login('owner', 'a-fixture-password-only')
        result = merge(pilot.root, target.root, {fake['id']})
        self.assertEqual(result['pilot_memories_preserved'], 1)
        self.assertEqual(target.get('memories', memory['id'])['summary'], 'new story')
        self.assertEqual(target.get('memories', memory['id'])['created_at'], memory['created_at'])
        self.assertEqual(target.get('memories', original['id'])['summary'], 'kept')
        self.assertEqual(len(target.list('memories')), 2)
        self.assertIsNotNone(Auth(target.root).session(session))
        merge(pilot.root, target.root, {fake['id']})
        self.assertEqual(len(target.list('memories')), 2)
        self.assertEqual(target.get('memories', memory['id'])['photos'][0]['relation_kind'], 'primary')


if __name__ == '__main__':
    unittest.main()
