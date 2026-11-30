"""Cloud adapter contracts with fake storage; never touches local or cloud data."""
import io
import unittest
from unittest.mock import Mock, patch

from botocore.exceptions import ClientError
from fastapi import HTTPException

from backend.app.services import object_storage, media_storage
from backend.app.core.media_config import media_settings

KEY = 'a' * 32 + '.pdf'


class StorageTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.fake = Mock()
        p = patch.object(object_storage, 'client', return_value=self.fake)
        p.start(); self.addCleanup(p.stop)
        p = patch.object(media_settings, 'AWS_MEDIA_BACKEND', 's3')
        p.start(); self.addCleanup(p.stop)

    async def test_range_stream_and_unicode_download_close_body(self):
        body = Mock()
        body.iter_chunks.return_value = [b'abc']
        self.fake.get_object.return_value = {'Body': body, 'ContentLength': 3, 'ContentRange': 'bytes 1-3/8'}
        response = object_storage.response(KEY, 'application/pdf', 'Документ.pdf', 'attachment', byte_range='bytes=1-3')
        self.assertEqual(response.status_code, 206)
        self.assertEqual(response.headers['content-range'], 'bytes 1-3/8')
        self.assertIn("filename*=UTF-8''%D0", response.headers['content-disposition'])
        self.assertEqual(b''.join([part async for part in response.body_iterator]), b'abc')
        body.close.assert_called_once()
        self.assertEqual(self.fake.get_object.call_args.kwargs['Range'], 'bytes=1-3')

    async def test_generated_upload_and_remote_cleanup(self):
        with patch.object(media_storage, 'storage_path') as path:
            key = media_storage.write_file(b'bytes', 'pdf')
            self.assertRegex(key, r'^[a-f0-9]{32}\.pdf$')
            path.return_value.open.assert_not_called()
        self.assertEqual(self.fake.put_object.call_args.kwargs['Key'], 'files/' + key)
        media_storage.remove_file(key)
        self.assertEqual(self.fake.delete_object.call_args.kwargs['Key'], 'files/' + key)

    async def test_missing_object_and_bad_ranges_do_not_leak_provider_details(self):
        self.fake.get_object.side_effect = ClientError({'Error': {'Code': 'NoSuchKey', 'Message': 'private detail'}}, 'GetObject')
        with self.assertRaises(HTTPException) as result:
            object_storage.response(KEY, 'application/pdf')
        self.assertEqual(result.exception.status_code, 404)
        self.assertNotIn('private detail', result.exception.detail)
        self.fake.reset_mock()
        for value in ('bytes=0-1,4-5', 'x', 'bytes=-'):
            with self.assertRaises(HTTPException) as result:
                object_storage.response(KEY, 'application/pdf', byte_range=value)
            self.assertEqual(result.exception.status_code, 416)
        self.fake.get_object.assert_not_called()
        with self.assertRaises(HTTPException):
            object_storage.response('../secret', 'text/plain')

    async def test_provider_failure_keeps_upload_retryable_and_cleanup_nonfatal(self):
        error = ClientError({'Error': {'Code': 'AccessDenied'}}, 'PutObject')
        self.fake.put_object.side_effect = error
        with self.assertRaises(HTTPException) as result:
            media_storage.write_file(b'bytes', 'pdf')
        self.assertEqual(result.exception.status_code, 503)
        self.fake.delete_object.side_effect = error
        media_storage.remove_file(KEY)
