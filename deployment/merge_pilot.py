"""Merge a stopped pilot into a separately restored library, keeping stable memory IDs."""
import argparse
import contextlib
import json
import os
import sqlite3
from pathlib import Path
from ourverse.core import Store, PEOPLE_LINKS


def merge(source_root, target_root, excluded):
    source_root, target_root = Path(source_root).resolve(), Path(target_root).resolve()
    if source_root == target_root:
        raise ValueError('Source and target must be separate')
    for root in (source_root, target_root):
        if not (root / 'data/ourverse.sqlite3').is_file():
            raise ValueError('Both existing databases are required')
        if (root / '.server-info.json').exists():
            raise ValueError('Stop the application cleanly before merging')
    source, target = Store(source_root, bootstrap=False), Store(target_root, bootstrap=False)
    before = target.status()['counts']
    all_memories = source.list('memories')
    memories = [m for m in all_memories if m['id'] not in excluded]
    collections = {entity: source.list(entity) for entity in ('places', 'people', 'life_periods', 'activities', 'activity_stops')}
    collections['memories'] = memories
    kept_assets = {p['asset_id'] for m in memories for p in m['photos']}
    kept_assets.update(r['cover_asset_id'] for rows in collections.values() for r in rows if r.get('cover_asset_id'))
    omitted_assets = {p['asset_id'] for m in all_memories if m['id'] in excluded for p in m['photos']} - kept_assets
    assets = [a for a in source.list('assets') if a['id'] not in omitted_assets]
    checkpoint = target_root / '.pilot-merge-map.json'
    planned = {entity: [r['id'] for r in rows] for entity, rows in collections.items()}
    if checkpoint.exists():
        saved_plan = json.loads(checkpoint.read_text(encoding='utf-8'))
        if saved_plan['source'] != str(source_root) or saved_plan['records'] != planned:
            raise ValueError('Pilot changed since the merge checkpoint')
    else:
        for entity, ids in planned.items():
            if set(ids) & {r['id'] for r in target.list(entity)}:
                raise ValueError('A pilot ID collides with an existing library record')
        checkpoint.write_text(json.dumps({'source': str(source_root), 'records': planned}, ensure_ascii=False), encoding='utf-8')
    asset_map, newly_imported = {}, set()
    for a in assets:
        result = target.import_file(source.safe_path(a['original_relpath']), source_name=a['original_filename'], origin='imported')
        asset_map[a['id']] = result['asset']['id']
        if not result['duplicate']:
            newly_imported.add(a['id'])
    readonly = {'created_at', 'updated_at', 'deleted_at', 'time_range_start_utc', 'time_range_end_utc', 'captured_at_utc'}

    def clone(entity, record):
        with target.connect() as c:
            columns = {r[1] for r in c.execute('PRAGMA table_info(' + entity + ')')}
        body = {k: v for k, v in record.items() if k in columns - readonly}
        if body.get('cover_asset_id'):
            body['cover_asset_id'] = asset_map[body['cover_asset_id']]
        if entity in PEOPLE_LINKS:
            body['people'] = record['people']
        if entity == 'memories':
            body['photos'] = []
            for link in record['photos']:
                new = {k: v for k, v in link.items() if k in {'asset_id', 'relation_kind', 'display_level', 'is_cover', 'sort_order', 'caption', 'caption_author_id'}}
                new['asset_id'] = asset_map[link['asset_id']]
                with target.connect() as c:
                    other_primary = c.execute("SELECT 1 FROM memory_assets WHERE asset_id=? AND memory_id<>? AND relation_kind='primary'", (new['asset_id'], record['id'])).fetchone()
                if other_primary:
                    new['relation_kind'] = 'reference'
                body['photos'].append(new)
            body['notes'] = record['notes']
            body['milestones'] = record['milestones']
        existing = any(r['id'] == record['id'] for r in target.list(entity))
        target.put(entity, body, id=record['id'] if existing else None, origin='imported')
        # Maintenance-only timestamp preservation after normal domain validation.
        with target.connect(True) as c:
            c.execute('UPDATE ' + entity + ' SET created_at=?,updated_at=? WHERE id=?',
                      (record['created_at'], record['updated_at'], record['id']))

    pending = list(collections['places'])
    while pending:
        ready = [p for p in pending if not p.get('parent_id') or any(q['id'] == p['parent_id'] for q in target.list('places'))]
        if not ready:
            raise ValueError('Unresolvable place hierarchy')
        for place in ready:
            clone('places', place)
            pending.remove(place)
    for entity in ('people', 'life_periods', 'activities', 'activity_stops', 'memories'):
        for record in collections[entity]:
            clone(entity, record)
    # Preserve manually edited asset metadata only for new assets, never overwrite a
    # matching historical original's metadata with unknown pilot defaults.
    protected = {'sha256', 'original_relpath', 'original_filename', 'mime_type', 'byte_size', 'width', 'height',
                 'processing_state', 'processing_error', 'exif_json', 'exif_datetime_original', 'exif_offset', 'exif_gps_latitude', 'exif_gps_longitude'}
    with target.connect() as c:
        asset_columns = {r[1] for r in c.execute('PRAGMA table_info(assets)')}
    for a in assets:
        if a['id'] in newly_imported:
            metadata = {k: v for k, v in a.items() if k in asset_columns - readonly - protected - {'id'}}
            metadata['people'] = a['people']
            target.put('assets', metadata, id=asset_map[a['id']], origin='imported')
            with target.connect(True) as c:
                c.execute('UPDATE assets SET created_at=?,updated_at=? WHERE id=?', (a['created_at'], a['updated_at'], asset_map[a['id']]))
    with source.connect() as c:
        explicit = {r['key']: json.loads(r['value']) for r in c.execute('SELECT key,value FROM app_settings') if r['key'] in {'title', 'relationship_start', 'display_timezone'}}
    if explicit:
        target.settings(explicit)
    # Copy live phone sessions only after the pilot has stopped. Never log tokens.
    with contextlib.closing(sqlite3.connect(source_root / '.cloud-auth.sqlite3')) as a:
        with contextlib.closing(sqlite3.connect(target_root / '.cloud-auth.sqlite3')) as b:
            a.backup(b)
    os.chmod(target_root / '.cloud-auth.sqlite3', 0o600)
    result = target.check()
    if not result['ok']:
        raise ValueError('Merged library integrity failed')
    return {'before': before, 'after': target.status()['counts'], 'pilot_memories_preserved': len(memories),
            'pilot_assets_considered': len(assets), 'new_originals': len(newly_imported),
            'excluded_synthetic_memories': len(all_memories)-len(memories), 'integrity': result,
            'phone_sessions_preserved': True, 'asset_id_map': asset_map}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source', required=True)
    p.add_argument('--target', required=True)
    p.add_argument('--exclude-memory', action='append', default=[])
    p.add_argument('--output', required=True)
    args = p.parse_args()
    result = merge(args.source, args.target, set(args.exclude_memory))
    Path(args.output).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: v for k, v in result.items() if k != 'asset_id_map'}, ensure_ascii=False))


if __name__ == '__main__':
    main()
