"""Exercise the SSH helper's actual transfer/API programs against disposable roots."""
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from PIL import Image
from starlette.testclient import TestClient
from ourverse.cloud import create_app
from tools.ourverse_cloud import API, TRANSFER


class CloudAccessTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='ourverse-access-test-')
        self.base = Path(self.temporary.name)
        self.incoming = self.base/'incoming';self.incoming.mkdir()
        self.transfer = TRANSFER.replace("Path('/srv/ourverse/incoming')", 'Path('+repr(str(self.incoming))+')')
        self.transfer = self.transfer.replace("Path('/srv/ourverse')", 'Path('+repr(str(self.base))+')')

    def tearDown(self):
        self.temporary.cleanup()

    def call_transfer(self, *arguments, data=b''):
        return subprocess.run([sys.executable, '-c', self.transfer, *arguments],
                              input=data, capture_output=True)

    def test_binary_roundtrip_and_existing_destination_is_preserved(self):
        data = bytes(range(256))*4097
        name = "测试 'binary'.dat"
        digest = hashlib.sha256(data).hexdigest()
        result = self.call_transfer('upload', name, digest, data=data)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['sha256'], digest)
        received = self.call_transfer('download', str(self.incoming/name))
        self.assertEqual(received.returncode, 0, received.stderr)
        self.assertEqual(received.stdout, data)
        denied = self.call_transfer('upload', name, hashlib.sha256(b'other').hexdigest(), data=b'other')
        self.assertNotEqual(denied.returncode, 0)
        self.assertEqual((self.incoming/name).read_bytes(), data)

    def test_mismatched_hash_and_path_escape_leave_no_files(self):
        for name, digest in (('wrong.bin', '0'*64), ('../outside.bin', hashlib.sha256(b'x').hexdigest())):
            result = self.call_transfer('upload', name, digest, data=b'x')
            self.assertNotEqual(result.returncode, 0)
        self.assertEqual(list(self.incoming.iterdir()), [])

    def test_download_refuses_a_file_outside_the_server_root(self):
        with tempfile.NamedTemporaryFile(delete=False) as fixture:
            path=Path(fixture.name);fixture.write(b'outside fixture')
        try:
            result = self.call_transfer('download', str(path))
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, b'')
        finally:
            path.unlink()

    def online_upload(self, original_name, content):
        root = self.base/'data'
        app = create_app(root, 'https://example.test', pilot=False)
        source = self.incoming/'transport.bin';source.write_bytes(content)
        with TestClient(app, client=('127.0.0.1', 4242)) as client:
            class Bridge(BaseHTTPRequestHandler):
                def do_POST(self):
                    body = self.rfile.read(int(self.headers.get('Content-Length', '0')))
                    headers = dict(self.headers);headers['Host'] = '127.0.0.1:8765'
                    response = client.post(self.path, content=body, headers=headers)
                    self.send_response(response.status_code)
                    self.send_header('Content-Length', str(len(response.content)))
                    self.end_headers();self.wfile.write(response.content)

                def log_message(self, *args):pass

            server = ThreadingHTTPServer(('127.0.0.1', 0), Bridge)
            worker = threading.Thread(target=server.serve_forever, daemon=True);worker.start()
            program = API.replace("Path('/srv/ourverse/user-data')", 'Path('+repr(str(root))+')')
            program = program.replace("Path('/srv/ourverse/incoming')", 'Path('+repr(str(self.incoming))+')')
            program = program.replace('http://127.0.0.1:8765', 'http://127.0.0.1:'+str(server.server_port))
            try:
                result = subprocess.run([sys.executable, '-c', program, 'POST', '/api/v1/assets/upload',
                    str(source), original_name, hashlib.sha256(content).hexdigest()], capture_output=True)
            finally:
                server.shutdown();server.server_close();worker.join(timeout=5)
        return result, app.state.store, source

    def test_online_photo_upload_preserves_bytes_name_and_draft_boundary(self):
        image = io.BytesIO();Image.new('RGB', (32, 24), '#225577').save(image, 'JPEG')
        content = image.getvalue()
        result, store, source = self.online_upload("测试 ü'猫.jpg", content)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn(store.token.encode(), result.stdout+result.stderr)
        asset = json.loads(result.stdout)['asset']
        self.assertEqual(asset['original_filename'], "测试 ü'猫.jpg")
        self.assertEqual(store.safe_path(asset['original_relpath']).read_bytes(), content)
        self.assertFalse(source.exists())
        self.assertEqual(store.status()['counts']['memories'], 0)
        self.assertEqual(store.status()['counts']['assets'], 1)

    def test_rejected_photo_keeps_transport_copy_for_recovery(self):
        result, store, source = self.online_upload('unsupported.txt', b'not an image')
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertTrue(source.exists())
        self.assertEqual(store.status()['counts']['assets'], 0)
        self.assertNotIn(store.token.encode(), result.stdout+result.stderr)


if __name__ == '__main__':
    unittest.main()
