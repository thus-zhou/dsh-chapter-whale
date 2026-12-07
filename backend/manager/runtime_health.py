"""Runtime identity and body limits independent of AI/browser work."""
import hashlib
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

STARTED_AT=datetime.now(timezone.utc).isoformat()
STARTUP_ID=uuid.uuid4().hex


def release_id():
    root=Path(__file__).resolve().parents[1]
    paths=[*sorted((root/'integration').glob('*.py')),*sorted((root/'manager').glob('*.py')),
        *sorted((root/'manager/static').glob('*.*')),root/'fanqie_auto_publish/publish.py',root/'fanqie_auto_publish/publication_safety.py',
        *sorted((root/'integration').glob('*.mjs')),root/'vendor/ofm-source-lock.json',
        *(root/'webnovel-writer/backend/services'/name for name in ('ai_service.py','skill_executor.py'))]
    for tree in sorted(root.glob("cw_*")):
        paths.extend(sorted(tree.rglob("*.py"), key=lambda p: p.as_posix()))
    digest=hashlib.sha256()
    for path in paths:
        if path.is_file() and not path.name.startswith('test_'):
            digest.update(path.relative_to(root).as_posix().encode());digest.update(path.read_bytes())
    return digest.hexdigest()[:16]


class RequestTooLarge(Exception):pass


class BodyLimitMiddleware:
    def __init__(self,app,limit=32*1024*1024):self.app=app;self.limit=limit
    async def __call__(self,scope,receive,send):
        from starlette.responses import JSONResponse
        if scope['type']!='http':return await self.app(scope,receive,send)
        if scope.get('method') not in {'POST','PUT','PATCH','DELETE'}:
            return await self.app(scope,receive,send)
        # P3-C12: 优先依据 Content-Length 快速拒绝超大请求，减少无谓内存缓冲。
        for key, value in scope.get('headers') or ():
            if key.lower() == b'content-length':
                try:
                    if int(value) > self.limit:
                        return await JSONResponse(
                            {'code': 'payload_too_large', 'message': '请求体超过32MB上限'},
                            status_code=413)(scope, receive, send)
                except ValueError:
                    return await JSONResponse(
                        {'code': 'invalid_length', 'message': '请求长度无效'},
                        status_code=400)(scope, receive, send)
                break
        # Reject before FastAPI's JSON/multipart parser can turn an exception
        # into a generic 400, including chunked uploads without Content-Length.
        count = 0
        chunks = []
        while True:
            message = await receive()
            if message['type'] == 'http.disconnect':
                try:
                    await send({'type': 'http.response.start', 'status': 499, 'headers': [(b'content-length', b'0')]})
                    await send({'type': 'http.response.body', 'body': b'', 'more_body': False})
                except Exception:
                    pass
                return
            count += len(message.get('body', b''))
            if count > self.limit:
                return await JSONResponse(
                    {'code': 'payload_too_large', 'message': '请求体超过32MB上限'},
                    status_code=413)(scope, receive, send)
            chunks.append(message)
            if not message.get('more_body', False):
                break
        cursor=iter(chunks)
        async def replay():
            return next(cursor,None) or await receive()
        return await self.app(scope,replay,send)
