"""Homepage selection publishes one chosen photo, without exposing draft stories."""
import tempfile
import unittest
from pathlib import Path
from PIL import Image
from ourverse.core import Store, Problem


class HomeCoverTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='ourverse-cover-test-')
        self.base = Path(self.tmp.name)
        self.store = Store(self.base/'library', bootstrap=False)
        self.assets = []
        for i, color in enumerate(('red', 'blue')):
            photo = self.base/f'{i}.jpg'
            Image.new('RGB', (80, 60), color).save(photo)
            self.assets.append(self.store.import_file(photo)['asset']['id'])

    def tearDown(self):
        self.tmp.cleanup()

    def test_select_and_clear_preserve_other_settings_and_survive_reopen(self):
        self.store.settings({'title':'Our home','home_cover_asset_id':self.assets[0]})
        reopened = Store(self.store.root, bootstrap=False)
        self.assertEqual(reopened.settings()['home_cover_asset_id'], self.assets[0])
        self.assertEqual([a['id'] for a in reopened.feed()['assets']], [self.assets[0]])
        reopened.settings({'home_cover_asset_id':None})
        self.assertEqual(reopened.settings()['title'], 'Our home')
        self.assertEqual(reopened.feed()['assets'], [])

    def test_draft_selection_exposes_only_chosen_asset(self):
        draft = self.store.put('memories', {'title':'Private draft','summary':'Private words',
            'photos':[{'asset_id':a} for a in self.assets]})
        self.assertEqual(self.store.feed()['assets'], [])
        self.store.settings({'home_cover_asset_id':self.assets[0]})
        feed = self.store.feed()
        self.assertEqual(feed['events'], [])
        self.assertEqual([a['id'] for a in feed['assets']], [self.assets[0]])
        self.assertEqual(self.store.get('memories',draft['id'])['status'], 'draft')

    def test_invalid_and_deleted_assets_do_not_replace_saved_settings(self):
        self.store.settings({'home_cover_asset_id':self.assets[0]})
        for value in ('missing', '', 12, [], {}):
            with self.assertRaises(Problem):
                self.store.settings({'title':'Should not change','home_cover_asset_id':value})
        self.store.remove('assets',self.assets[1])
        with self.assertRaises(Problem):
            self.store.settings({'home_cover_asset_id':self.assets[1]})
        self.assertEqual(self.store.settings()['title'], 'OurVerse')
        self.assertEqual(self.store.settings()['home_cover_asset_id'],self.assets[0])

    def test_deleted_selected_asset_falls_back_without_feed_leak(self):
        self.store.settings({'home_cover_asset_id':self.assets[0]})
        self.store.remove('assets',self.assets[0])
        self.assertIsNone(self.store.feed()['settings']['home_cover_asset_id'])
        self.assertEqual(self.store.feed()['assets'], [])

    def test_preview_failure_is_rejected(self):
        photo = self.base/'broken.jpg'
        photo.write_bytes(b'not an image')
        asset = self.store.import_file(photo)['asset']
        with self.assertRaises(Problem):
            self.store.settings({'home_cover_asset_id':asset['id']})


if __name__ == '__main__':
    unittest.main()
