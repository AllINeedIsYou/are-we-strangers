from pathlib import Path
from typing import Literal
from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[2]


class MediaSettings(BaseSettings):
    AWS_MEDIA_ROOT: Path = BACKEND_ROOT / 'media'
    AWS_MEDIA_BACKEND: Literal['local', 's3'] = 'local'
    AWS_MEDIA_BUCKET: str = ''
    AWS_ENDPOINT_URL_S3: str = ''
    AWS_REGION: str = 'us-east-2'
    AWS_ACCESS_KEY_ID: SecretStr = SecretStr('')
    AWS_SECRET_ACCESS_KEY: SecretStr = SecretStr('')
    AWS_MEDIA_CONCURRENCY: int = Field(default=2, ge=1, le=2)
    model_config = SettingsConfigDict(env_file=BACKEND_ROOT / '.env', extra='ignore', hide_input_in_errors=True)

    @model_validator(mode='after')
    def storage_credentials(self):
        if self.AWS_MEDIA_BACKEND == 's3' and not all((self.AWS_MEDIA_BUCKET,
                self.AWS_ENDPOINT_URL_S3.startswith('https://'), self.AWS_ACCESS_KEY_ID.get_secret_value(),
                self.AWS_SECRET_ACCESS_KEY.get_secret_value())):
            raise ValueError('Private HTTPS object storage credentials are required')
        return self


media_settings = MediaSettings()
configured_root = media_settings.AWS_MEDIA_ROOT.expanduser()
MEDIA_ROOT = (configured_root if configured_root.is_absolute() else BACKEND_ROOT / configured_root).resolve()
MAX_UPLOAD_BYTES = 50 * 1024 * 1024
MAX_AVATAR_BYTES = 5 * 1024 * 1024
MAX_IMAGE_PIXELS = 16_000_000
