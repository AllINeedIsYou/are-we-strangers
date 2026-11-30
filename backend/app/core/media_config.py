from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[2]


class MediaSettings(BaseSettings):
    AWS_MEDIA_ROOT: Path = BACKEND_ROOT / 'media'
    model_config = SettingsConfigDict(env_file=BACKEND_ROOT / '.env', extra='ignore', hide_input_in_errors=True)


configured_root = MediaSettings().AWS_MEDIA_ROOT.expanduser()
MEDIA_ROOT = (configured_root if configured_root.is_absolute() else BACKEND_ROOT / configured_root).resolve()
MAX_UPLOAD_BYTES = 50 * 1024 * 1024
MAX_AVATAR_BYTES = 5 * 1024 * 1024
MAX_IMAGE_PIXELS = 16_000_000
