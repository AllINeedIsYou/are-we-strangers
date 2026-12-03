from pathlib import Path
from pydantic import EmailStr, HttpUrl
from pydantic_settings import BaseSettings,SettingsConfigDict
from pydantic import SecretStr, Field, model_validator
from typing import Literal

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"

class MailSettings(BaseSettings):
    MAIL_PROVIDER: Literal['smtp', 'brevo', 'disabled'] = 'smtp'
    BREVO_API_KEY: SecretStr = SecretStr('')
    MAIL_FROM_EMAIL: EmailStr | None = None
    MAIL_FROM_NAME: str = Field(default='Are we strangers?', max_length=100)
    SMTP_HOST:str = ''
    SMTP_PORT:int = 465
    SMTP_USERNAME:EmailStr = 'unconfigured@example.com'
    SMTP_PASSWORD:SecretStr = SecretStr('')
    EMAIL_VERIFICATION_URL:HttpUrl
    PASSWORD_RESET_URL: HttpUrl

    @model_validator(mode='after')
    def cloud_mail_credentials(self):
        if self.MAIL_PROVIDER == 'brevo' and (not self.BREVO_API_KEY.get_secret_value() or self.MAIL_FROM_EMAIL is None):
            raise ValueError('Brevo requires an API key and a verified sender email')
        return self

    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
    )

mail_settings = MailSettings()
