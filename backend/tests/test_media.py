"""Real media processing and HTTP contracts, entirely isolated from application data."""
import io
import json
import math
import struct
import subprocess
import tempfile
import unittest
import uuid
import wave
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit
from unittest.mock import patch

import imageio_ffmpeg
from fastapi import FastAPI
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.api.router import api_router
from backend.app.core import media_config
from backend.app.core.security import hash_token
from backend.app.core.upload_limit import UploadLimitMiddleware
from backend.app.models import AuthSession, Chats, MediaFile, Messages, Users
from backend.database.base import Base
from backend.database.session import get_session
from backend.app.services.avatars import set_avatar


def photo(format='PNG', size=(800, 600)):
    output = io.BytesIO()
    with Image.new('RGB', size, 'red') as image:
        image.save(output, format=format)
    return output.getvalue()


def audio():
    output = io.BytesIO()
    with wave.open(output, 'wb') as target:
        target.setnchannels(1); target.setsampwidth(2); target.setframerate(8000)
        target.writeframes(b''.join(struct.pack('<h', int(3000 * math.sin(2 * math.pi * 440 * i / 8000))) for i in range(8000)))
    return output.getvalue()


class MediaTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='aws-media-test-')
        root_patch = patch.object(media_config, 'MEDIA_ROOT', Path(self.temp.name))
        root_patch.start(); self.addCleanup(root_patch.stop)
        self.push = patch('backend.app.api.routes.messages.send_message_push_safely')
        self.push.start(); self.addCleanup(self.push.stop)
        self.engine = create_engine('sqlite://', poolclass=StaticPool, connect_args={'check_same_thread': False})
        Base.metadata.create_all(self.engine)
        self.factory = sessionmaker(self.engine)
        self.app = FastAPI(); self.app.add_middleware(UploadLimitMiddleware); self.app.include_router(api_router)
        def session():
            with self.factory() as db: yield db
        self.app.dependency_overrides[get_session] = session
        with self.factory() as db:
            for ident in (1, 2, 3):
                db.add(Users(id=ident, name=f'Test {ident}', username=f'@test{ident}', phone=f'+7999000000{ident}',
                             email=f'test{ident}@example.com', password_hash='test', phone_verified_at=datetime.now(timezone.utc)))
            db.flush()
            for ident in (1, 2, 3):
                db.add(AuthSession(user_id=ident, token_hash=hash_token(f'token{ident}'), expires_at=datetime.now(timezone.utc) + timedelta(days=1)))
            db.add_all([Chats(id=1, first_user_id=1, second_user_id=2), Chats(id=2, first_user_id=1, second_user_id=3)])
            db.commit()

    def tearDown(self):
        self.engine.dispose(); self.temp.cleanup()

    async def request(self, path, body=None, method='GET', user=1, extra=None, raw=None):
        url = urlsplit(path); sent = []; consumed = False
        headers = [(b'host', b'test'), (b'cookie', f'session_token=token{user}'.encode()), (b'x-media-user', str(user).encode())]
        if raw is None:
            raw = json.dumps(body).encode() if body is not None else b''
            headers.append((b'content-type', b'application/json'))
        for key, value in (extra or {}).items():
            headers = [(k,v) for k,v in headers if k != key.lower().encode()]
            headers.append((key.lower().encode(), value.encode()))
        async def receive():
            nonlocal consumed
            if consumed: return {'type': 'http.disconnect'}
            consumed = True
            return {'type': 'http.request', 'body': raw, 'more_body': False}
        async def send(message): sent.append(message)
        scope = {'type': 'http', 'asgi': {'version': '3.0', 'spec_version': '2.4'}, 'http_version': '1.1',
                 'method': method, 'scheme': 'http', 'path': url.path, 'raw_path': url.path.encode(),
                 'query_string': url.query.encode(), 'headers': headers, 'client': ('127.0.0.1', 1), 'server': ('test', 80), 'root_path': ''}
        await self.app(scope, receive, send)
        start = next(item for item in sent if item['type'] == 'http.response.start')
        content = b''.join(item.get('body', b'') for item in sent if item['type'] == 'http.response.body')
        result_headers = {key.decode(): value.decode() for key, value in start['headers']}
        return start['status'], json.loads(content) if content and result_headers.get('content-type', '').startswith('application/json') else content, result_headers

    async def upload(self, kind='photo', content=None, name='photo.png', user=1, chat=1, avatar=False):
        boundary = 'aws-test-' + uuid.uuid4().hex
        content = photo() if content is None else content
        body = f'--{boundary}\r\nContent-Disposition: form-data; name="kind"\r\n\r\n{kind}\r\n'.encode()
        body += f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode()
        body += content + f'\r\n--{boundary}--\r\n'.encode()
        return await self.request('/api/user/me/avatar' if avatar else f'/api/chats/{chat}/media', method='POST', user=user,
            raw=body, extra={'content-type': f'multipart/form-data; boundary={boundary}'})

    async def send_photo(self):
        status, upload, _ = await self.upload()
        self.assertEqual(status, 201)
        status, message, _ = await self.request('/api/chats/1/messages', {'text': 'Caption', 'attachment_ids': [upload['id']], 'client_id': str(uuid.uuid4())}, 'POST')
        self.assertEqual(status, 201)
        return upload, message

    async def test_avatar_upload_reload_replacement_and_removal(self):
        status, user, _ = await self.upload(avatar=True)
        self.assertEqual(status, 200); first = user['avatar_url']
        status, image, _ = await self.request(first, user=2)
        self.assertEqual(status, 200)
        with Image.open(io.BytesIO(image)) as result: self.assertEqual(result.size, (512, 512))
        status, profile, _ = await self.request('/api/auth/me')
        self.assertEqual(profile['avatar_url'], first)
        _, next_user, _ = await self.upload(avatar=True)
        self.assertNotEqual(next_user['avatar_url'], first)
        self.assertEqual((await self.request(first))[0], 404)
        status, user, _ = await self.request('/api/user/me/avatar', method='DELETE')
        self.assertEqual(status, 200); self.assertIsNone(user['avatar_url'])
        self.assertEqual((await self.request(next_user['avatar_url']))[0], 404)

    async def test_upload_send_range_owner_and_visibility(self):
        upload, message = await self.send_photo()
        self.assertNotEqual(upload['url'], message['media'][0]['url'])
        self.assertEqual((await self.request(upload['url'], user=2))[0], 404)
        self.assertEqual((await self.request(upload['url']))[0], 404)
        url = message['media'][0]['url']
        self.assertEqual((await self.request(url, user=3))[0], 404)
        status, data, headers = await self.request(url, user=2, extra={'Range': 'bytes=0-9'})
        self.assertEqual(status, 206); self.assertEqual(len(data), 10)
        self.assertEqual(headers['cache-control'], 'private, no-store')
        await self.request('/api/chats/1/messages/delete', {'message_ids': [message['id']], 'scope': 'self'}, 'DELETE')
        self.assertEqual((await self.request(url))[0], 404)
        self.assertEqual((await self.request(url, user=2))[0], 200)

    async def test_idempotent_send_and_cross_chat_attachment_rejection(self):
        _, upload, _ = await self.upload()
        payload = {'text': '', 'attachment_ids': [upload['id']], 'client_id': str(uuid.uuid4())}
        status, _, _ = await self.request('/api/chats/2/messages', payload, 'POST')
        self.assertEqual(status, 404)
        status, first, _ = await self.request('/api/chats/1/messages', payload, 'POST')
        self.assertEqual(status, 201)
        status, second, _ = await self.request('/api/chats/1/messages', payload, 'POST')
        self.assertEqual(status, 201); self.assertEqual(first['id'], second['id'])
        status, _, _ = await self.request('/api/chats/1/messages', {**payload, 'text': 'Changed'}, 'POST')
        self.assertEqual(status, 409)
        status, _, _ = await self.request('/api/chats/1/messages', {'attachment_ids': [upload['id']]}, 'POST')
        self.assertEqual(status, 409)
        status, edited, _ = await self.request(f"/api/chats/1/messages/{first['id']}", {'text': 'New caption'}, 'PATCH')
        self.assertEqual(status, 200); self.assertEqual(len(edited['media']), 1)

    async def test_forward_and_moment_keep_independent_media_access(self):
        _, original = await self.send_photo()
        status, copies, _ = await self.request('/api/chats/2/messages/forward', {'source_chat_id': 1, 'message_ids': [original['id']]}, 'POST')
        self.assertEqual(status, 201)
        forwarded = copies[0]
        self.assertEqual(forwarded['media'][0]['id'], original['media'][0]['id'])
        self.assertEqual((await self.request(forwarded['media'][0]['url'], user=3))[0], 200)
        status, card, _ = await self.request('/api/chats/1/moments', {'message_ids': [original['id']], 'reason': 'Keep photo'}, 'POST')
        self.assertEqual(status, 201)
        snapshot_url = card['messages'][0]['media'][0]['url']
        await self.request('/api/chats/1/messages/delete', {'message_ids': [original['id']], 'scope': 'everyone'}, 'DELETE')
        self.assertEqual((await self.request(original['media'][0]['url'], user=2))[0], 404)
        self.assertEqual((await self.request(snapshot_url, user=2))[0], 200)
        self.assertEqual((await self.request(snapshot_url, user=3))[0], 404)
        self.assertEqual((await self.request(forwarded['media'][0]['url'], user=3))[0], 200)
        _, cards, _ = await self.request('/api/chats/1/moments', user=2)
        self.assertEqual(cards[0]['messages'][0]['media'][0]['url'], snapshot_url)

    async def test_gallery_search_filename_download_and_pending_cleanup(self):
        status, upload, _ = await self.upload('file', b'<html>download only</html>', 'report.html')
        self.assertEqual(status, 201)
        _, message, _ = await self.request('/api/chats/1/messages', {'attachment_ids': [upload['id']]}, 'POST')
        status, rows, _ = await self.request('/api/chats/1/messages/search?q=REPORT', user=2)
        self.assertEqual(status, 200); self.assertEqual(rows[0]['id'], message['id'])
        status, gallery, _ = await self.request('/api/chats/1/media?kind=files', user=2)
        self.assertEqual(status, 200); self.assertEqual(gallery['items'][0]['media']['id'], upload['id'])
        status, content, headers = await self.request(message['media'][0]['url'], user=2)
        self.assertEqual(status, 200); self.assertTrue(headers['content-disposition'].startswith('attachment;'))
        self.assertEqual(headers['content-type'], 'application/octet-stream')
        _, pending, _ = await self.upload('file', b'not sent', 'draft.txt')
        status, _, _ = await self.request(f"/api/chats/1/media/uploads/{pending['id']}", method='DELETE')
        self.assertEqual(status, 204)
        self.assertEqual((await self.request(pending['url']))[0], 404)

    async def test_audio_and_circle_are_actual_playable_containers(self):
        status, voice, _ = await self.upload('voice', audio(), 'voice.wav')
        self.assertEqual(status, 201); self.assertEqual(voice['mime'], 'audio/mp4'); self.assertGreater(voice['duration'], .8)
        path = Path(self.temp.name) / 'source.mp4'
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), '-v', 'error', '-f', 'lavfi', '-i', 'color=c=blue:s=320x240:d=1', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-y', str(path)], check=True)
        status, circle, _ = await self.upload('circle', path.read_bytes(), 'circle.mp4')
        self.assertEqual(status, 201); self.assertEqual(circle['mime'], 'video/mp4'); self.assertEqual(circle['width'], 512)
        for item in (voice, circle):
            _, message, _ = await self.request('/api/chats/1/messages', {'attachment_ids': [item['id']]}, 'POST')
            status, content, _ = await self.request(message['media'][0]['url'], user=2)
            self.assertEqual(status, 200); self.assertIn(b'ftyp', content[:32])

    async def test_bad_images_account_switch_and_body_limit(self):
        self.assertEqual((await self.upload(content=b'broken'))[0], 400)
        self.assertEqual((await self.upload(content=b''))[0], 400)
        self.assertEqual((await self.upload(content=photo('BMP')))[0], 415)
        status, _, _ = await self.request('/api/user/me/avatar', method='POST', raw=b'', extra={'content-length': str(7*1024*1024)})
        self.assertEqual(status, 413)
        self.assertEqual((await self.request('/api/user/me/avatar', method='DELETE', user=2, extra={'x-media-user': '1'}))[0], 409)
        self.assertEqual((await self.upload(user=3))[0], 404)
        self.assertEqual((await self.request('/api/avatars/not-a-key.jpg'))[0], 404)

    async def test_animated_gif_and_regular_video(self):
        gif = io.BytesIO()
        with Image.new('RGB', (80, 60), 'red') as first, Image.new('RGB', (80, 60), 'blue') as second:
            first.save(gif, format='GIF', save_all=True, append_images=[second], duration=[80, 80], loop=0)
        status, upload, _ = await self.upload('photo', gif.getvalue(), 'animation.gif')
        self.assertEqual(status, 201); self.assertEqual(upload['mime'], 'image/gif')
        _, message, _ = await self.request('/api/chats/1/messages', {'attachment_ids': [upload['id']]}, 'POST')
        _, content, _ = await self.request(message['media'][0]['url'], user=2)
        with Image.open(io.BytesIO(content)) as result: self.assertEqual(result.n_frames, 2)
        _, gallery, _ = await self.request('/api/chats/1/media?kind=gif', user=2)
        self.assertEqual(gallery['items'][0]['media']['id'], upload['id'])
        path = Path(self.temp.name) / 'movie.mp4'
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), '-v', 'error', '-f', 'lavfi', '-i', 'color=c=red:s=320x240:d=1', '-c:v', 'libx264', '-y', str(path)], check=True)
        status, video, _ = await self.upload('video', path.read_bytes(), 'movie.mov')
        self.assertEqual(status, 201); self.assertEqual(video['mime'], 'video/mp4'); self.assertEqual(video['name'], 'movie.mp4')

    async def test_streamed_body_limit_and_revoked_file_access(self):
        status, _, _ = await self.request('/api/chats/1/media', method='POST', raw=b'x'*(51*1024*1024+1), extra={'content-type': 'multipart/form-data; boundary=large'})
        self.assertEqual(status, 413)
        _, message = await self.send_photo()
        await self.request('/api/auth/logout', method='POST', user=2)
        self.assertEqual((await self.request(message['media'][0]['url'], user=2))[0], 401)
        self.assertEqual((await self.request(message['media'][0]['url']))[0], 200)

    async def test_avatar_database_failure_keeps_previous_avatar_and_removes_new_file(self):
        _, previous, _ = await self.upload(avatar=True)
        with self.factory() as db:
            user = db.get(Users, 1)
            with patch.object(db, 'commit', side_effect=SQLAlchemyError('test failed commit')):
                with self.assertRaises(SQLAlchemyError): set_avatar(db, user, photo())
        with self.factory() as db: self.assertEqual(db.get(Users, 1).avatar_url, previous['avatar_url'])
        self.assertEqual(len(list((Path(self.temp.name)/'avatars').glob('*.jpg'))), 1)


if __name__ == '__main__':
    unittest.main()
