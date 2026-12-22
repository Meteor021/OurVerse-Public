"""Single-process production ASGI adapter. The Windows/local server is unchanged."""
from __future__ import annotations
import argparse
import asyncio
import hashlib
import hmac
import json
import mimetypes
import os
import re
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, RedirectResponse
from starlette.routing import Route
from .cloud_auth import Auth
from .core import Store, Problem, ENTITIES, MAX_IMAGE_BYTES, VERSION, uid, now
from .httpd import WEB, schema

COOKIE = 'ourverse_cloud_session'


def create_app(root, origin, *, pilot=True):
    root = Path(root).resolve()
    public = urlsplit(origin)
    if public.scheme != 'https' or not public.hostname or public.path not in ('', '/') or public.query or public.fragment or public.username:
        raise ValueError('The public origin must be an exact HTTPS origin without path or credentials.')
    origin = origin.rstrip('/')
    store = Store(root, bootstrap=False)
    auth = Auth(root)
    photo_gate = asyncio.Semaphore(1)
    attempts = {}
    allowed_hosts = {public.netloc.lower(), '127.0.0.1:8765', 'localhost:8765'}

    async def run(fn, *args, **kwargs):
        return await run_in_threadpool(fn, *args, **kwargs)

    async def read_json(request):
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > 8 * 1024 * 1024:
                raise Problem('请求数据过大。', 'too_large', 413)
        try:
            value = json.loads(body or b'{}')
        except (ValueError, UnicodeDecodeError):
            raise Problem('请求不是有效 JSON。')
        if not isinstance(value, dict):
            raise Problem('JSON 请求须为对象。')
        return value

    def capture_options():
        stages = store.list('life_periods')
        ongoing = [stage for stage in stages if stage.get('is_ongoing')]
        default = stages[0]['id'] if len(stages) == 1 else ongoing[0]['id'] if len(ongoing) == 1 else None
        return {'life_periods': stages, 'default_life_period_id': default}

    def capture(body, username):
        key = body.get('request_id', '')
        if not isinstance(key, str) or not re.fullmatch(r'[a-zA-Z0-9_-]{16,100}', key):
            raise Problem('请刷新页面后重新提交。')
        text = str(body.get('text') or '').strip()
        asset_ids = body.get('assets', [])
        if not isinstance(asset_ids, list) or len(asset_ids) > 30 or any(not isinstance(x, str) for x in asset_ids) or len(set(asset_ids)) != len(asset_ids):
            raise Problem('每条记忆最多关联 30 张不同照片。')
        if not text and not asset_ids:
            raise Problem('写一句话，或选择至少一张照片。')
        if len(text) > 20000:
            raise Problem('文字过长，请在工作室分段整理。')
        status = body.get('status', 'draft')
        if status not in ('draft', 'published'):
            raise Problem('保存状态无效。')
        date = body.get('date') or None
        if date and (not isinstance(date, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', date)):
            raise Problem('请选择有效日期，或留空。')
        # A persisted reservation permits a safe retry after a process crash.
        digest = hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        task_id = hashlib.sha256((username + ':' + key).encode()).hexdigest()
        memory_id = 'capture-' + task_id[:48]
        with store.lock, auth.connection() as c:
            previous = c.execute('SELECT * FROM captures WHERE id=?', (task_id,)).fetchone()
            if previous and previous['digest'] != digest:
                raise Problem('这次记录已提交过其他内容，请新建下一条记录。', 'conflict', 409)
            if not previous:
                c.execute('INSERT INTO captures(id,name,digest,memory_id) VALUES (?,?,?,?)', (task_id, username, digest, memory_id))
        with store.lock:
            try:
                saved = store.get('memories', memory_id)
            except Problem as error:
                if error.code != 'not_found':
                    raise
                options = capture_options()
                stages = options['life_periods']
                stage = body.get('life_period_id')
                if not stage:
                    if not stages:
                        stages = [store.put('life_periods', {'title': '日常生活', 'people': []})]
                        options['default_life_period_id'] = stages[0]['id']
                    stage = options['default_life_period_id']
                    if not stage and status == 'published':
                        raise Problem('请选择这条日常所属的生活阶段。')
                photos = []
                for i, asset_id in enumerate(asset_ids):
                    asset = store.get('assets', asset_id)
                    photos.append({'asset_id': asset_id, 'relation_kind': 'reference' if asset['usage_count'] else 'primary',
                                   'display_level': 'highlight' if i == 0 else 'memory', 'is_cover': int(i == 0)})
                title = str(body.get('title') or '').strip() or ((date + ' 的日常') if date else '一段日常')
                saved = store.put('memories', {'id': memory_id, 'title': title, 'summary': text[:180] or '想留住的照片。',
                    'kind': 'piece', 'life_period_id': stage, 'status': status, 'people': [], 'photos': photos,
                    'time_start': date, 'time_source': 'manual' if date else 'unknown',
                    'time_confirmation': 'confirmed' if date else 'unknown',
                    'notes': [{'body': text, 'status': status, 'is_primary': 1}] if text else []})
            with auth.connection() as c:
                c.execute('UPDATE captures SET completed=1 WHERE id=?', (task_id,))
            return {'saved': True, 'memory': saved, 'duplicate': bool(previous and previous['completed'])}

    async def dispatch(request):
        path, method = request.url.path, request.method
        host = request.headers.get('host', '').lower()
        if host not in allowed_hosts:
            raise Problem('访问地址不在可信列表。', 'host', 403)
        supplied_origin = request.headers.get('origin')
        if supplied_origin and supplied_origin != origin:
            raise Problem('不接受其他网站发起的请求。', 'origin', 403)
        if request.headers.get('sec-fetch-site') == 'cross-site' and method not in ('GET', 'HEAD'):
            raise Problem('不接受跨站写入。', 'origin', 403)
        if path == '/health' and method == 'GET':
            return JSONResponse({'ok': True, 'mode': 'cloud-pilot' if pilot else 'cloud'})
        if path in ('/login', '/login.css', '/login.js') and method in ('GET', 'HEAD'):
            return FileResponse(WEB / ('login.html' if path == '/login' else path[1:]))
        if path == '/api/v1/login' and method == 'POST':
            if supplied_origin != origin or request.url.scheme != 'https':
                raise Problem('请通过本站 HTTPS 登录。', 'origin', 403)
            ip = request.client.host if request.client else 'unknown'
            stamp = time.time()
            bucket = [x for x in attempts.get(ip, []) if x > stamp - 600]
            if len(bucket) >= 8:
                raise Problem('尝试次数较多，请十分钟后重试。', 'rate_limit', 429)
            body = await read_json(request)
            name, password = body.get('username', ''), body.get('password', '')
            if not isinstance(name, str) or not isinstance(password, str) or len(name) > 80 or len(password) > 256:
                raise Problem('用户名或密码格式无效。')
            if len(attempts) > 4096:
                attempts.clear()
            attempts[ip] = bucket + [stamp]
            login = await run(auth.login, name, password)
            if not login:
                raise Problem('用户名或密码不正确。', 'auth', 401)
            attempts.pop(ip, None)
            response = JSONResponse({'authenticated': True})
            response.set_cookie(COOKIE, login[0], max_age=auth.lifetime, secure=True, httponly=True, samesite='strict', path='/')
            return response
        bearer = request.headers.get('authorization', '').removeprefix('Bearer ')
        local_agent = bool(bearer and request.client and request.client.host in ('127.0.0.1', '::1') and
                           host in ('127.0.0.1:8765', 'localhost:8765') and hmac.compare_digest(bearer, store.token))
        session = await run(auth.session, request.cookies.get(COOKIE, '')) if request.url.scheme == 'https' else None
        if not local_agent and not session:
            if path.startswith(('/api/', '/media/', '/download/')):
                raise Problem('请先登录。', 'auth', 401)
            return RedirectResponse('/login', status_code=303)
        if method not in ('GET', 'HEAD') and not local_agent:
            if supplied_origin != origin or not hmac.compare_digest(request.headers.get('x-ourverse-csrf', ''), session['csrf']):
                raise Problem('会话验证失败，请刷新页面。', 'csrf', 403)
        if request.query_params.get('project') == 'demo' or request.headers.get('x-ourverse-project') == 'demo':
            raise Problem('云端试用暂不提供演示库切换。', 'not_found', 404)
        if path == '/api/v1/session' and method == 'GET':
            return JSONResponse({'version': VERSION, 'cloud': True, 'pilot': pilot, 'username': session['name'] if session else 'agent',
                                 'csrf': session['csrf'] if session else None})
        if path == '/api/v1/logout' and method == 'POST':
            if session:
                await run(auth.logout, request.cookies[COOKIE])
            response = JSONResponse({'logged_out': True})
            response.delete_cookie(COOKIE, path='/', secure=True, httponly=True, samesite='strict')
            return response
        if path.startswith('/api/v1/'):
            route = path[len('/api/v1/'):]
            parts = route.strip('/').split('/')
            readers = {'status': store.status, 'bundle': store.bundle, 'feed': store.feed, 'schema': lambda: schema(store),
                       'history': store.history, 'check': store.check, 'backups': store.backups, 'imports': store.import_history}
            if route in readers and method == 'GET':
                result = await run(readers[route])
                if route == 'status':
                    result = {**result, 'cloud': True}
                return JSONResponse(result)
            if route == 'capture-options' and method == 'GET':
                return JSONResponse(await run(capture_options))
            if route == 'capture' and method == 'POST':
                return JSONResponse(await run(capture, await read_json(request), session['name'] if session else 'agent'), status_code=201)
            if route == 'settings' and method in ('GET', 'PATCH'):
                return JSONResponse(await run(store.settings, await read_json(request) if method == 'PATCH' else None))
            if route == 'backup' and method == 'POST':
                return JSONResponse(await run(store.backup), status_code=201)
            if route in ('restore', 'restore-upload', 'import-folder'):
                raise Problem('云端试用的整库恢复和服务器路径导入仅通过维护 CLI 操作。', 'maintenance', 403)
            if route == 'imports' and method == 'POST':
                body = await read_json(request)
                bid = uid()
                def begin():
                    with store.connect(True) as c:
                        c.execute('INSERT INTO import_batches(id,source_label,status,started_at) VALUES (?,?,?,?)',
                                  (bid, body.get('label', '手机照片导入'), 'running', now()))
                await run(begin)
                return JSONResponse({'id': bid}, status_code=201)
            if len(parts) == 3 and parts[0] == 'imports' and parts[2] == 'finish' and method == 'POST':
                return JSONResponse(await run(store.finish_import, parts[1]))
            if route == 'assets/upload' and method == 'POST':
                name = Path(request.query_params.get('filename', 'photo.jpg').replace('\\', '/')).name
                bid = request.query_params.get('batch_id')
                if bid:
                    with store.connect() as c:
                        if not c.execute('SELECT 1 FROM import_batches WHERE id=?', (bid,)).fetchone():
                            raise Problem('导入批次不存在。')
                async with photo_gate:
                    fd, temporary = tempfile.mkstemp(suffix=Path(name).suffix, dir=root)
                    try:
                        length = 0
                        with os.fdopen(fd, 'wb') as stream:
                            async for chunk in request.stream():
                                length += len(chunk)
                                if length > MAX_IMAGE_BYTES:
                                    raise Problem('单张照片不能超过 150 MiB。', 'too_large', 413)
                                stream.write(chunk)
                        if not length:
                            raise Problem('没有收到照片内容。')
                        result = await run(store.import_file, temporary, source_name=name, batch_id=bid,
                                           source_relpath=request.query_params.get('source_path', name))
                        return JSONResponse(result, status_code=201)
                    except (Problem, OSError) as error:
                        if bid:
                            await run(store.import_failure, bid, name, name, error)
                        raise
                    finally:
                        Path(temporary).unlink(missing_ok=True)
            if parts[0] in ENTITIES:
                entity, record_id = parts[0], parts[1] if len(parts) > 1 else None
                if len(parts) < 3 and method == 'GET':
                    return JSONResponse(await run(store.get, entity, record_id) if record_id else
                                        await run(store.list, entity, deleted=request.query_params.get('deleted') == '1'))
                if len(parts) < 3 and method in ('POST', 'PATCH'):
                    return JSONResponse(await run(store.put, entity, await read_json(request), id=record_id,
                                                  origin='assistant' if local_agent else 'manual'), status_code=201 if not record_id else 200)
                if len(parts) == 2 and method == 'DELETE':
                    return JSONResponse(await run(store.remove, entity, record_id))
                if len(parts) == 3 and parts[2] == 'restore' and method == 'POST':
                    return JSONResponse(await run(store.remove, entity, record_id, restore=True))
                if len(parts) == 3 and entity == 'activities' and parts[2] == 'reorder' and method == 'POST':
                    return JSONResponse(await run(store.reorder_stops, record_id, (await read_json(request)).get('stop_ids', [])))
            raise Problem('接口不存在。', 'not_found', 404)
        if path.startswith('/media/') and method in ('GET', 'HEAD'):
            parts = path.strip('/').split('/')
            if len(parts) != 3:
                raise Problem('照片地址无效。', 'not_found', 404)
            file, mime, name = await run(store.media, parts[1], parts[2])
            if not file:
                return FileResponse(WEB / 'placeholder.svg')
            if not file.is_file():
                raise Problem('照片文件缺失。', 'not_found', 404)
            return FileResponse(file, media_type=mime, filename='photo' + file.suffix if parts[2] == 'original' else None)
        if path.startswith('/download/') and method in ('GET', 'HEAD'):
            name = path[len('/download/'):]
            if Path(name).name != name or not name.endswith('.ovbackup'):
                raise Problem('备份地址无效。')
            file = root / 'backups' / name
            if not file.is_file():
                raise Problem('备份不存在。', 'not_found', 404)
            return FileResponse(file, media_type='application/octet-stream', filename=name)
        if method not in ('GET', 'HEAD'):
            raise Problem('请求方法无效。', 'method', 405)
        relative = {'/': 'index.html', '/manage': 'manage.html', '/manage/': 'manage.html', '/capture': 'capture.html'}.get(path, path.lstrip('/'))
        file = (WEB / relative).resolve()
        if not file.is_relative_to(WEB.resolve()) or not file.is_file():
            raise Problem('页面不存在。', 'not_found', 404)
        return FileResponse(file, media_type=mimetypes.guess_type(file.name)[0])

    async def endpoint(request: Request):
        try:
            response = await dispatch(request)
        except Problem as error:
            response = JSONResponse(error.json(), status_code=error.status)
        except Exception:
            import traceback
            traceback.print_exc()
            response = JSONResponse({'error': {'code': 'internal', 'message': '保存暂未完成，请稍后重试。'}}, status_code=500)
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'same-origin'
        response.headers['Content-Security-Policy'] = "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
        return response

    app = Starlette(routes=[Route('/{path:path}', endpoint, methods=['GET', 'HEAD', 'POST', 'PATCH', 'DELETE', 'OPTIONS'])])
    app.state.store, app.state.auth = store, auth
    return app


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', required=True)
    p.add_argument('--origin', required=True)
    p.add_argument('--port', type=int, default=8765)
    p.add_argument('--mode', choices=['pilot', 'live'], default='pilot')
    args = p.parse_args()
    import uvicorn
    app = create_app(args.root, args.origin, pilot=args.mode == 'pilot')
    if args.port != 8765:
        raise ValueError('Cloud pilot uses a fixed loopback port 8765.')
    marker = Path(args.root).resolve() / '.server-info.json'
    marker.write_text(json.dumps({'port': args.port, 'pid': os.getpid(), 'version': VERSION, 'mode': 'cloud'}), encoding='utf-8')
    try:
        uvicorn.run(app, host='127.0.0.1', port=args.port, workers=1, proxy_headers=True, forwarded_allow_ips='127.0.0.1', access_log=False)
    finally:
        marker.unlink(missing_ok=True)


if __name__ == '__main__':
    main()
