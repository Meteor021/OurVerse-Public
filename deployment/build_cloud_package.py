"""Build an allowlisted source-only cloud package, excluding all private datasets."""
import argparse
import hashlib
import json
import zipfile
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--version', default='0.2')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    destination = root / 'deployment' / f'OurVerse_Cloud_Pilot_v{args.version}.zip'
    files = {name: root / name for name in ('ourverse.py', 'requirements.txt', 'requirements-cloud.txt', 'check_runtime.py', 'THIRD_PARTY_NOTICES.txt')}
    for path in (root / 'ourverse').glob('*.py'):
        files[path.relative_to(root).as_posix()] = path
    files['ourverse/schema.sql'] = root / 'ourverse/schema.sql'
    for path in (root / 'ourverse/web').rglob('*'):
        if path.is_file() and path.suffix in ('.js', '.css', '.html', '.svg'):
            files[path.relative_to(root).as_posix()] = path
    for path in (root / 'tests').glob('test*.py'):
        files[path.relative_to(root).as_posix()] = path
    for name in ('seed_pilot.py', 'DEPLOY_CLOUD_PILOT_v0.2.md'):
        files['deployment/' + name] = root / 'deployment' / name
    manifest = {'package_version': args.version, 'app_base_version': '1.1.0', 'private_dataset_included': False,
                'files': {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in sorted(files.items())}}
    with zipfile.ZipFile(destination, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, path in sorted(files.items()):
            archive.write(path, name)
        archive.writestr('MANIFEST.json', json.dumps(manifest, ensure_ascii=False, indent=2))
    with zipfile.ZipFile(destination) as archive:
        assert archive.testzip() is None
        assert set(archive.namelist()) == set(files) | {'MANIFEST.json'}
        for name, digest in manifest['files'].items():
            assert hashlib.sha256(archive.read(name)).hexdigest() == digest
    print(json.dumps({'path': str(destination), 'bytes': destination.stat().st_size, 'files': len(files) + 1,
                      'sha256': hashlib.sha256(destination.read_bytes()).hexdigest()}, ensure_ascii=False))


if __name__ == '__main__':
    main()
