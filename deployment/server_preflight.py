"""Probe an isolated OurVerse runtime; never opens the production data root."""
from __future__ import annotations

import argparse
import importlib.metadata
import json
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--with-tests', action='store_true', help='Run the existing disposable-data test suite.')
    args = parser.parse_args()
    app_root = Path(__file__).resolve().parent
    if not (app_root / 'ourverse.py').is_file():
        app_root = app_root.parent
    sys.path.insert(0, str(app_root))
    checks = []
    result = {
        'purpose': 'Environment verification only; not a production deployment.',
        'python': sys.version,
        'platform': platform.platform(),
        'architecture': platform.machine(),
        'libc': platform.libc_ver(),
        'disk_free_bytes': shutil.disk_usage(app_root).free,
        'production_data_opened': False,
        'packages': {},
        'checks': checks,
    }
    try:
        for name in ('Pillow', 'pillow-heif', 'tzdata'):
            result['packages'][name] = importlib.metadata.version(name)
        from PIL import Image
        from pillow_heif import register_heif_opener
        from zoneinfo import ZoneInfo
        from ourverse.core import Store

        register_heif_opener()
        ZoneInfo('Asia/Shanghai')
        checks.append({'name': 'timezone', 'ok': True})
        with tempfile.TemporaryDirectory(prefix='ourverse-preflight-') as temporary:
            base = Path(temporary)
            store = Store(base / 'scratch-data')
            image = Image.new('RGB', (320, 240), 'navy')
            formats = [('sample.jpg', 'JPEG'), ('sample.png', 'PNG'), ('sample.heic', 'HEIF')]
            for filename, kind in formats:
                path = base / filename
                image.save(path, format=kind)
                asset = store.import_file(path)['asset']
                if asset['processing_state'] != 'ready':
                    raise RuntimeError(f'{kind} preview did not become ready')
                checks.append({'name': f'{kind}_encode_import_preview', 'ok': True})

            raw = base / 'synthetic.CR3'
            raw.write_bytes(b'\x00\x00\x00\x18ftypcrx \x00\x00\x00\x01crx isom' + (base / 'sample.jpg').read_bytes())
            asset = store.import_file(raw)['asset']
            if asset['processing_state'] != 'ready':
                raise RuntimeError('Synthetic CR3 embedded-JPEG preview failed')
            checks.append({'name': 'synthetic_CR3_embedded_JPEG_import', 'ok': True,
                           'scope': 'Synthetic container only; actual camera files still need server-side verification.'})

            backup = store.backup()
            store.restore_backup(backup['path'])
            integrity = store.check()
            if not integrity['ok'] or integrity['checked_originals'] != 4:
                raise RuntimeError('Scratch backup/restore integrity failed')
            checks.append({'name': 'scratch_backup_restore_and_hashes', 'ok': True,
                           'originals': integrity['checked_originals']})
        if args.with_tests:
            test = subprocess.run(
                [sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-p', 'test_v1.py'],
                cwd=app_root, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=300,
            )
            checks.append({'name': 'existing_test_suite', 'ok': test.returncode == 0,
                           'output': (test.stdout + test.stderr)[-12000:]})
            if test.returncode:
                raise RuntimeError('Existing test suite failed; inspect checks output')
        result['ok'] = True
    except Exception as error:
        result['ok'] = False
        result['error'] = {'type': type(error).__name__, 'message': str(error)}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result['ok'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
