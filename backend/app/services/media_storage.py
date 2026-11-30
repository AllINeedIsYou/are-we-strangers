"""Local persistent media storage. Only generated keys are used as filesystem paths."""
import re
import subprocess
import tempfile
from dataclasses import dataclass
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
from threading import BoundedSemaphore
from uuid import uuid4

import imageio_ffmpeg
from fastapi import HTTPException
from PIL import Image, ImageOps, UnidentifiedImageError

from backend.app.core import media_config

ENCODING_SLOTS = BoundedSemaphore(media_config.media_settings.AWS_MEDIA_CONCURRENCY)
UPLOAD_SLOTS = BoundedSemaphore(media_config.media_settings.AWS_MEDIA_CONCURRENCY)


@contextmanager
def upload_slot():
    if not UPLOAD_SLOTS.acquire(blocking=False):
        raise HTTPException(status_code=429, detail="Загружаем другие файлы. Попробуй ещё раз через несколько секунд")
    try:
        yield
    finally:
        UPLOAD_SLOTS.release()


@dataclass
class PreparedMedia:
    content: bytes
    extension: str
    mime: str
    duration: float | None = None
    width: int | None = None
    height: int | None = None


def storage_path(key: str, folder: str = "files") -> Path:
    if folder not in {"files", "avatars"} or not re.fullmatch(r"[a-f0-9]{32}\.[a-z0-9]{1,8}", key):
        raise HTTPException(status_code=404, detail="Файл не найден")
    return media_config.MEDIA_ROOT / folder / key


def write_file(content: bytes, extension: str, folder: str = "files") -> str:
    key = f"{uuid4().hex}.{extension}"
    path = storage_path(key, folder)
    if media_config.media_settings.AWS_MEDIA_BACKEND == 's3':
        from backend.app.services import object_storage
        object_storage.write(content, key, folder)
        return key
    path.parent.mkdir(parents=True, exist_ok=True)
    created = False
    try:
        with path.open("xb") as stream:
            created = True
            stream.write(content)
    except OSError:
        if created:
            remove_file(key, folder)
        raise
    return key


def remove_file(key: str, folder: str = "files"):
    try:
        if media_config.media_settings.AWS_MEDIA_BACKEND == 's3':
            from backend.app.services import object_storage
            from botocore.exceptions import BotoCoreError, ClientError
            try:
                object_storage.remove(key, folder)
            except (BotoCoreError, ClientError):
                import logging
                logging.getLogger(__name__).warning('Could not clean up an unused remote media file')
            return
        storage_path(key, folder).unlink(missing_ok=True)
    except OSError:
        # A failed cleanup must not turn an already committed operation into a failed upload.
        import logging
        logging.getLogger(__name__).warning("Could not clean up an unused media file")


def _image(content: bytes, avatar: bool) -> PreparedMedia:
    try:
        with Image.open(BytesIO(content)) as source:
            if source.format not in ({"JPEG", "PNG", "WEBP"} if avatar else {"JPEG", "PNG", "WEBP", "GIF"}):
                raise HTTPException(status_code=415, detail="Выбери JPEG, PNG или WebP" if avatar else "Выбери JPEG, PNG, WebP или GIF")
            if source.width * source.height > media_config.MAX_IMAGE_PIXELS:
                raise HTTPException(status_code=413, detail="Изображение больше 16 миллионов пикселей")
            if source.format == "GIF" and not avatar:
                frames, durations = [], []
                for index in range(121):
                    try:
                        source.seek(index)
                    except EOFError:
                        break
                    if index == 120 or source.width * source.height * (index + 1) > 32_000_000:
                        raise HTTPException(status_code=413, detail="GIF слишком большой или длинный")
                    frame = source.convert("RGBA")
                    frame.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
                    frames.append(frame)
                    durations.append(max(20, int(source.info.get("duration", 100))))
                output = BytesIO()
                frames[0].save(output, format="GIF", save_all=True, append_images=frames[1:],
                               duration=durations, loop=0, disposal=2)
                return PreparedMedia(output.getvalue(), "gif", "image/gif", width=frames[0].width, height=frames[0].height)
            source.load()
            image = ImageOps.exif_transpose(source).convert("RGBA")
            if avatar:
                image = ImageOps.fit(image, (512, 512), method=Image.Resampling.LANCZOS)
            else:
                image.thumbnail((2048, 2048), Image.Resampling.LANCZOS)
            flat = Image.new("RGB", image.size, "white")
            flat.paste(image, mask=image.getchannel("A"))
            output = BytesIO()
            flat.save(output, format="JPEG", quality=90)
            return PreparedMedia(output.getvalue(), "jpg", "image/jpeg", width=flat.width, height=flat.height)
    except Image.DecompressionBombError as error:
        raise HTTPException(status_code=413, detail="Слишком большое изображение") from error
    except (UnidentifiedImageError, OSError, ValueError, EOFError) as error:
        raise HTTPException(status_code=400, detail="Изображение повреждено или не поддерживается") from error


def _container(content: bytes) -> str:
    if content.startswith(b"\x1aE\xdf\xa3"):
        return "matroska"
    if content[4:8] in (b"ftyp", b"moov", b"mdat", b"wide", b"free"):
        return "mov"
    if content.startswith(b"OggS"):
        return "ogg"
    if content.startswith(b"RIFF") and content[8:12] == b"WAVE":
        return "wav"
    if content.startswith(b"ID3") or (len(content) > 1 and content[0] == 255 and content[1] & 224 == 224):
        return "mp3"
    raise HTTPException(status_code=415, detail="Не удалось распознать аудио или видео. Можно отправить его как файл")


def _recording(content: bytes, kind: str) -> PreparedMedia:
    container = _container(content)
    voice = kind == "voice"
    maximum = 300 if voice else 60 if kind == "circle" else 600
    extension, mime = ("m4a", "audio/mp4") if voice else ("mp4", "video/mp4")
    temporary = media_config.MEDIA_ROOT / ".tmp"
    temporary.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=temporary) as directory:
        input_path, output_path = Path(directory) / "input", Path(directory) / f"output.{extension}"
        input_path.write_bytes(content)
        command = [imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-hide_banner", "-loglevel", "error",
                   "-max_alloc", "268435456", "-threads", "2", "-filter_threads", "1",
                   "-protocol_whitelist", "file,pipe", "-f", container]
        if container == "mov":
            command += ["-enable_drefs", "0", "-use_absolute_path", "0"]
        command += ["-i", str(input_path), "-t", str(maximum + 1), "-map_metadata", "-1", "-map_chapters", "-1", "-sn", "-dn"]
        if voice:
            command += ["-map", "0:a:0", "-vn", "-ac", "1", "-ar", "48000", "-c:a", "aac", "-b:a", "64k"]
        else:
            filter_value = "crop=min(iw\\,ih):min(iw\\,ih),scale=512:512,setsar=1" if kind == "circle" else "scale=w=1280:h=720:force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1"
            command += ["-map", "0:v:0", "-map", "0:a:0?", "-vf", filter_value, "-r", "30",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "25", "-pix_fmt", "yuv420p",
                        "-threads", "2", "-c:a", "aac", "-b:a", "96k"]
        command += ["-movflags", "+faststart", "-fs", str(media_config.MAX_UPLOAD_BYTES + 1),
                    "-progress", "pipe:1", "-y", str(output_path)]
        try:
            result = subprocess.run(command, capture_output=True, timeout=120, check=False)
        except subprocess.TimeoutExpired as error:
            raise HTTPException(status_code=413, detail="Запись слишком сложная для обработки. Отправь короче или как файл") from error
        if result.returncode or not output_path.exists():
            raise HTTPException(status_code=400, detail="Не удалось прочитать запись. Попробуй другой файл")
        times = re.findall(rb"out_time_us=(\d+)", result.stdout)
        duration = max((int(value) / 1_000_000 for value in times), default=0)
        if duration <= 0:
            raise HTTPException(status_code=400, detail="Запись пустая или повреждена")
        if duration > maximum + .25:
            raise HTTPException(status_code=413, detail=f"Максимальная длительность — {maximum} секунд")
        if output_path.stat().st_size >= media_config.MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Файл после обработки больше 50 МиБ")
        return PreparedMedia(output_path.read_bytes(), extension, mime, duration,
                             512 if kind == "circle" else None, 512 if kind == "circle" else None)


def prepare_media(content: bytes, kind: str, *, avatar: bool = False) -> PreparedMedia:
    limit = media_config.MAX_AVATAR_BYTES if avatar else media_config.MAX_UPLOAD_BYTES
    if not content:
        raise HTTPException(status_code=400, detail="Файл пустой")
    if len(content) > limit:
        raise HTTPException(status_code=413, detail=f"Максимальный размер — {limit // (1024 * 1024)} МиБ")
    if kind == "file":
        return PreparedMedia(content, "bin", "application/octet-stream")
    if not ENCODING_SLOTS.acquire(blocking=False):
        raise HTTPException(status_code=429, detail="Обрабатываем другие файлы. Попробуй ещё раз через несколько секунд")
    try:
        if kind == "photo":
            return _image(content, avatar)
        if kind in ("voice", "circle", "video"):
            return _recording(content, kind)
        raise HTTPException(status_code=422, detail="Неизвестный тип файла")
    finally:
        ENCODING_SLOTS.release()
