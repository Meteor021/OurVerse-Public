"""Cloud boundaries exercised against disposable stores, never user-data."""
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from starlette.testclient import TestClient
from ourverse.cloud import create_app, COOKIE

ORIGIN = 'https://example.test'
PASSWORD = 'a-test-fixture-password-only'


class CloudTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='ourverse-cloud-test-')
        self.root = Path(self.temporary.name)
        self.app = create_app(self.root, ORIGIN)
        self.app.state.auth.set_user('fixture', PASSWORD)
        self.client = TestClient(self.app, base_url=ORIGIN, client=('198.51.100.5', 4242))
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.temporary.cleanup()

    def login(self):
        response = self.client.post('/api/v1/login', json={'username': 'fixture', 'password': PASSWORD}, headers={'Origin': ORIGIN})
        self.assertEqual(response.status_code, 200, response.text)
        self.csrf = self.client.get('/api/v1/session').json()['csrf']
        return response

    def post(self, path, body):
        return self.client.post('/api/v1/' + path, json=body, headers={'Origin': ORIGIN, 'X-OurVerse-CSRF': self.csrf})

    def test_home_cover_settings_require_csrf_and_share_one_asset(self):
        self.login()
        asset_id = self.photo()
        route = '/api/v1/settings'
        self.assertEqual(self.client.patch(route,json={'home_cover_asset_id':asset_id},
            headers={'Origin':ORIGIN}).status_code,403)
        headers = {'Origin':ORIGIN,'X-OurVerse-CSRF':self.csrf}
        response = self.client.patch(route,json={'home_cover_asset_id':asset_id},headers=headers)
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()['home_cover_asset_id'],asset_id)
        feed = self.client.get('/api/v1/feed').json()
        self.assertEqual([a['id'] for a in feed['assets']],[asset_id])
        self.assertEqual(feed['events'],[])
        self.assertEqual(self.client.patch(route,json={'home_cover_asset_id':'missing'},headers=headers).status_code,422)
        self.assertEqual(self.client.patch(route,json={'home_cover_asset_id':None},headers=headers).status_code,200)
        self.assertEqual(self.client.get('/api/v1/feed').json()['assets'],[])

    def capture(self, **extra):
        return self.post('capture', {'request_id': 'a-stable-request-123456', 'text': '测试日常', **extra})

    def photo(self):
        out = io.BytesIO()
        Image.new('RGB', (80, 60), 'blue').save(out, 'JPEG')
        batch = self.post('imports', {'label': 'test'}).json()['id']
        response = self.client.post('/api/v1/assets/upload?filename=phone.jpg&batch_id=' + batch, content=out.getvalue(),
                                    headers={'Origin': ORIGIN, 'X-OurVerse-CSRF': self.csrf})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()['asset']['id']

    def test_every_private_entry_requires_login(self):
        for path in ('/api/v1/session', '/api/v1/feed', '/api/v1/bundle', '/media/anything/original', '/download/fake.ovbackup'):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 401, path)
        for path in ('/', '/manage', '/capture', '/view.js', '/heart_3d.js', '/us_shapes.js', '/us_shapes.css'):
            response = self.client.get(path, follow_redirects=False)
            self.assertEqual(response.status_code, 303, path)
            self.assertEqual(response.headers['location'], '/login')
        self.assertEqual(self.client.get('/login').status_code, 200)

    def test_secure_cookie_and_no_agent_token_in_session(self):
        response = self.login()
        cookie = response.headers['set-cookie'].lower()
        for flag in ('httponly', 'secure', 'samesite=strict', 'max-age=604800'):
            self.assertIn(flag, cookie)
        session = self.client.get('/api/v1/session')
        self.assertNotIn('token', session.json())
        self.assertNotIn(self.app.state.store.token, session.text)
        self.assertEqual(session.json()['username'], 'fixture')

    def test_cross_origin_login_and_mutation_denied(self):
        self.assertEqual(self.client.post('/api/v1/login', json={'username': 'fixture', 'password': PASSWORD},
                                        headers={'Origin': 'https://evil.example'}).status_code, 403)
        self.login()
        self.assertEqual(self.client.post('/api/v1/memories', json={}, headers={'Origin': ORIGIN}).status_code, 403)
        self.assertEqual(self.client.post('/api/v1/memories', json={}, headers={'Origin': 'https://evil.example', 'X-OurVerse-CSRF': self.csrf}).status_code, 403)

    def test_host_and_external_agent_token_denied(self):
        self.assertEqual(self.client.get('/health', headers={'Host': 'evil.example'}).status_code, 403)
        self.assertEqual(self.client.get('/api/v1/status', headers={'Authorization': 'Bearer ' + self.app.state.store.token}).status_code, 401)

    def test_login_rate_limited_and_password_not_stored_plaintext(self):
        for _ in range(8):
            self.assertEqual(self.client.post('/api/v1/login', json={'username': 'fixture', 'password': 'wrong'}, headers={'Origin': ORIGIN}).status_code, 401)
        self.assertEqual(self.client.post('/api/v1/login', json={'username': 'fixture', 'password': PASSWORD}, headers={'Origin': ORIGIN}).status_code, 429)
        self.assertNotIn(PASSWORD.encode(), (self.root / '.cloud-auth.sqlite3').read_bytes())

    def test_logout_revokes_cookie(self):
        self.login()
        old = self.client.cookies.get(COOKIE)
        self.assertEqual(self.post('logout', {}).status_code, 200)
        self.client.cookies.set(COOKIE, old)
        self.assertEqual(self.client.get('/api/v1/session').status_code, 401)

    def test_password_reset_revokes_existing_sessions(self):
        self.login()
        self.app.state.auth.set_user('fixture', 'a-new-fixture-password')
        self.assertEqual(self.client.get('/api/v1/session').status_code, 401)

    def test_eight_character_password_and_shorter_password_rejection(self):
        auth = self.app.state.auth
        auth.set_user('fixture', 'Test2468')
        with self.assertRaises(ValueError):
            auth.set_user('fixture', 'Short12')
        self.assertEqual(self.client.post('/api/v1/login', json={'username': 'fixture', 'password': 'Test2468'},
                                         headers={'Origin': ORIGIN}).status_code, 200)

    def test_account_rename_keeps_capture_records_and_revokes_old_sessions(self):
        self.login()
        memory = self.capture().json()['memory']
        auth = self.app.state.auth
        auth.set_user('renamed', 'Test2468', rename_from='fixture')
        self.assertEqual(self.client.get('/api/v1/session').status_code, 401)
        self.assertIsNone(auth.login('fixture', PASSWORD))
        response = self.client.post('/api/v1/login', json={'username': 'renamed', 'password': 'Test2468'}, headers={'Origin': ORIGIN})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.app.state.store.get('memories', memory['id'])['id'], memory['id'])
        with auth.connection() as c:
            capture = c.execute('SELECT name,memory_id FROM captures').fetchone()
        self.assertEqual((capture['name'], capture['memory_id']), ('renamed', memory['id']))

    def test_account_rename_collision_leaves_original_account_and_session_intact(self):
        self.login()
        auth = self.app.state.auth
        auth.set_user('occupied', 'Other2468')
        with self.assertRaises(ValueError):
            auth.set_user('occupied', 'Test2468', rename_from='fixture')
        self.assertEqual(self.client.get('/api/v1/session').json()['username'], 'fixture')
        self.assertIsNotNone(auth.login('occupied', 'Other2468'))

    def test_session_survives_application_restart(self):
        self.login()
        token = self.client.cookies.get(COOKIE)
        second = create_app(self.root, ORIGIN)
        with TestClient(second, base_url=ORIGIN) as client:
            client.cookies.set(COOKIE, token)
            self.assertEqual(client.get('/api/v1/session').json()['username'], 'fixture')

    def test_text_only_capture_unknown_date_and_safe_repeat(self):
        self.login()
        first = self.capture()
        self.assertEqual(first.status_code, 201, first.text)
        memory = first.json()['memory']
        self.assertIsNone(memory['time_start'])
        self.assertEqual(memory['status'], 'draft')
        self.assertEqual(memory['notes'][0]['body'], '测试日常')
        second = self.capture()
        self.assertTrue(second.json()['duplicate'])
        self.assertEqual(second.json()['memory']['id'], memory['id'])
        self.assertEqual(self.app.state.store.status()['counts']['memories'], 1)

    def test_same_id_changed_payload_conflicts(self):
        self.login()
        self.assertEqual(self.capture().status_code, 201)
        self.assertEqual(self.capture(text='different').status_code, 409)

    def test_photo_capture_publish_and_authenticated_media(self):
        self.login()
        asset = self.photo()
        response = self.capture(assets=[asset], status='published', date='2026-10-26')
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()['memory']['time_confirmation'], 'confirmed')
        self.assertEqual(len(self.client.get('/api/v1/feed').json()['events']), 1)
        media = self.client.get('/media/' + asset + '/display')
        self.assertEqual(media.status_code, 200)
        self.assertEqual(media.headers['cache-control'], 'no-store')

    def test_upload_deduplicates_originals(self):
        self.login()
        self.assertEqual(self.photo(), self.photo())
        self.assertEqual(self.app.state.store.status()['counts']['assets'], 1)

    def test_failed_upload_removes_temporary_and_can_retry(self):
        self.login()
        with patch('ourverse.cloud.MAX_IMAGE_BYTES', 10):
            response = self.client.post('/api/v1/assets/upload?filename=large.jpg', content=b'x' * 11,
                                        headers={'Origin': ORIGIN, 'X-OurVerse-CSRF': self.csrf})
        self.assertEqual(response.status_code, 413)
        self.assertEqual(list(self.root.glob('tmp*')), [])
        self.photo()

    def test_remote_restore_and_path_import_are_disabled(self):
        self.login()
        for path in ('restore', 'restore-upload', 'import-folder'):
            self.assertEqual(self.post(path, {}).status_code, 403)

    def test_empty_capture_and_invalid_date_do_not_create_memory(self):
        self.login()
        self.assertEqual(self.capture(text='', assets=[]).status_code, 422)
        self.assertEqual(self.capture(date='2026-99-99').status_code, 422)
        self.assertEqual(self.app.state.store.status()['counts']['memories'], 0)

    def test_valid_local_agent_can_use_status_without_browser_session(self):
        with TestClient(self.app, base_url='http://127.0.0.1:8765', client=('127.0.0.1', 4242)) as client:
            response = client.get('/api/v1/status', headers={'Authorization': 'Bearer ' + self.app.state.store.token})
            self.assertEqual(response.status_code, 200, response.text)

    def test_cloud_cli_does_not_bootstrap_local_profile_facts(self):
        import subprocess
        import sys
        response = subprocess.run([sys.executable, 'ourverse.py', '--root', str(self.root), 'status'],
                                  capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(response.returncode, 0, response.stderr)
        self.assertEqual(self.app.state.store.status()['counts']['people'], 0)

    def test_multiple_stages_allow_quick_unassigned_draft(self):
        self.login()
        store = self.app.state.store
        store.put('life_periods', {'title': 'old stage'})
        store.put('life_periods', {'title': 'another stage'})
        response = self.capture()
        self.assertEqual(response.status_code, 201, response.text)
        self.assertIsNone(response.json()['memory']['life_period_id'])

    def test_unique_ongoing_stage_is_visible_default_after_migration(self):
        self.login()
        store = self.app.state.store
        store.put('life_periods', {'title': 'imported pilot stage'})
        current = store.put('life_periods', {'title': 'current life', 'is_ongoing': 1})
        self.assertEqual(self.client.get('/api/v1/capture-options').json()['default_life_period_id'], current['id'])
        response = self.capture(status='published')
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()['memory']['life_period_id'], current['id'])

    def test_live_mode_reports_complete_library(self):
        app = create_app(self.root, ORIGIN, pilot=False)
        with TestClient(app, base_url=ORIGIN) as client:
            self.assertEqual(client.get('/health').json()['mode'], 'cloud')


if __name__ == '__main__':
    unittest.main()
