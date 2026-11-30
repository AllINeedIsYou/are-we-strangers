"""Private object storage, served only after the existing route authorization."""
import re
from functools import lru_cache
from urllib.parse import quote

from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import HTTPException
from starlette.responses import StreamingResponse

from backend.app.core.media_config import media_settings


@lru_cache(maxsize=1)
def client():
    import boto3
    return boto3.client('s3', endpoint_url=media_settings.AWS_ENDPOINT_URL_S3,
        region_name=media_settings.AWS_REGION,
        aws_access_key_id=media_settings.AWS_ACCESS_KEY_ID.get_secret_value(),
        aws_secret_access_key=media_settings.AWS_SECRET_ACCESS_KEY.get_secret_value(),
        config=Config(signature_version='s3v4', s3={'addressing_style': 'path'},
                      connect_timeout=10, read_timeout=30, retries={'max_attempts': 2},
                      request_checksum_calculation='when_required', response_checksum_validation='when_required'))


def object_key(key, folder):
    if folder not in {'files', 'avatars'} or not re.fullmatch(r'[a-f0-9]{32}\.[a-z0-9]{1,8}', key):
        raise HTTPException(status_code=404, detail='Файл не найден')
    return f'{folder}/{key}'


def write(content, key, folder):
    target = object_key(key, folder)
    try:
        client().put_object(Bucket=media_settings.AWS_MEDIA_BUCKET, Key=target, Body=content)
    except (BotoCoreError, ClientError):
        raise HTTPException(status_code=503, detail='Хранилище временно недоступно. Повтори отправку') from None


def remove(key, folder):
    client().delete_object(Bucket=media_settings.AWS_MEDIA_BUCKET, Key=object_key(key, folder))


def response(key, mime, name=None, disposition='inline', folder='files', byte_range=None):
    options = {'Bucket': media_settings.AWS_MEDIA_BUCKET, 'Key': object_key(key, folder)}
    if byte_range:
        match = re.fullmatch(r'bytes=(\d*)-(\d*)', byte_range)
        if not match or not any(match.groups()):
            raise HTTPException(status_code=416)
        options['Range'] = byte_range
    try:
        result = client().get_object(**options)
    except ClientError as error:
        code = error.response.get('Error', {}).get('Code')
        status = 404 if code in {'NoSuchKey', 'NotFound', '404'} else 416 if code == 'InvalidRange' else 503
        raise HTTPException(status_code=status, detail='Файл не найден' if status == 404 else 'Не удалось прочитать файл') from None
    except BotoCoreError:
        raise HTTPException(status_code=503, detail='Хранилище временно недоступно') from None
    body = result['Body']
    def chunks():
        try:
            yield from body.iter_chunks(chunk_size=64 * 1024)
        finally:
            body.close()
    headers = {'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff',
               'Accept-Ranges': 'bytes', 'Content-Length': str(result['ContentLength'])}
    if name:
        headers['Content-Disposition'] = f"{disposition}; filename*=UTF-8''{quote(name, safe='')}"
    if result.get('ContentRange'):
        headers['Content-Range'] = result['ContentRange']
    return StreamingResponse(chunks(), status_code=206 if result.get('ContentRange') else 200,
                             media_type=mime, headers=headers)
