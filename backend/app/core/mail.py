from backend.app.core.mail_config import mail_settings
from email.message import EmailMessage
from smtplib import SMTP_SSL
from ssl import create_default_context
from email.utils import formataddr
import requests

def send_email(to_email:str,subject:str,text:str):
    if mail_settings.MAIL_PROVIDER == 'disabled':
        raise RuntimeError('Email delivery is not configured for this deployment')
    if mail_settings.MAIL_PROVIDER == 'brevo':
        # Fixed HTTPS origin and no redirects: credentials never follow a redirect.
        try:
            response = requests.post('https://api.brevo.com/v3/smtp/email',
                headers={'api-key': mail_settings.BREVO_API_KEY.get_secret_value(), 'Accept': 'application/json'},
                json={'sender': {'email': str(mail_settings.MAIL_FROM_EMAIL), 'name': mail_settings.MAIL_FROM_NAME},
                      'to': [{'email': to_email}], 'subject': subject, 'textContent': text},
                timeout=(5, 10), allow_redirects=False)
            if response.status_code != 201 or not isinstance(response.json().get('messageId'), str):
                raise OSError('Email provider did not accept the message')
        except (requests.RequestException, ValueError, AttributeError):
            # Do not expose the recipient, confirmation token, API key or provider body.
            raise OSError('Email delivery is temporarily unavailable') from None
        return
    message=EmailMessage()

    message['To']=to_email
    message['From']=formataddr((mail_settings.MAIL_FROM_NAME,str(mail_settings.MAIL_FROM_EMAIL or mail_settings.SMTP_USERNAME)))
    message['Subject']=subject
    message.set_content(text)

    with SMTP_SSL(
            host=mail_settings.SMTP_HOST,
            port=mail_settings.SMTP_PORT,
            context=create_default_context(),
            timeout=10,
    ) as smtp:
        smtp.login(mail_settings.SMTP_USERNAME,mail_settings.SMTP_PASSWORD.get_secret_value())
        smtp.send_message(message)

