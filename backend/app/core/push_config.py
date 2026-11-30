from pathlib import Path
from urllib.parse import urlsplit

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class PushSettings(BaseSettings):
    WEB_PUSH_PUBLIC_KEY: str = ""
    WEB_PUSH_PRIVATE_KEY: SecretStr = SecretStr("")
    WEB_PUSH_SUBJECT: str = ""

    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True,
    )

    @property
    def enabled(self) -> bool:
        return bool(self.WEB_PUSH_PUBLIC_KEY and self.WEB_PUSH_PRIVATE_KEY.get_secret_value()
                    and self.WEB_PUSH_SUBJECT)


push_settings = PushSettings()


def validate_push_endpoint(value: str) -> str:
    """Only browser push providers may receive an outbound request from our server."""
    try:
        url = urlsplit(value)
        host = url.hostname or ""
        allowed = host in {"fcm.googleapis.com", "web.push.apple.com", "updates.push.services.mozilla.com"}
        allowed = allowed or host.endswith(".push.services.mozilla.com") or host.endswith(".notify.windows.com")
        if (url.scheme != "https" or not allowed or url.port not in (None, 443)
                or url.username is not None or url.password is not None or "#" in value
                or any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in value)):
            raise ValueError
    except ValueError:
        raise ValueError("Нужен HTTPS-адрес службы push-уведомлений браузера") from None
    return value
