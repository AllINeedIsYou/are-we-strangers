"""Mail provider contracts with no real accounts, database writes or deliveries."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import requests
from pydantic import SecretStr, ValidationError

from backend.app.core import mail
from backend.app.core.mail_config import MailSettings


class CloudMailTests(unittest.TestCase):
    def setUp(self):
        settings = SimpleNamespace(MAIL_PROVIDER='brevo', BREVO_API_KEY=SecretStr('fixture-secret'),
                                   MAIL_FROM_EMAIL='sender@example.com', MAIL_FROM_NAME='Are we strangers?')
        config = patch.object(mail, 'mail_settings', settings)
        config.start(); self.addCleanup(config.stop)

    def test_https_delivery_uses_verified_sender_and_never_uses_smtp(self):
        response = Mock(status_code=201)
        response.json.return_value = {'messageId': 'fixture-id'}
        with patch.object(mail.requests, 'post', return_value=response) as post, patch.object(mail, 'SMTP_SSL') as smtp:
            mail.send_email('recipient@example.com', 'Подтверждение почты', 'Ссылка с токеном')
        smtp.assert_not_called()
        args = post.call_args
        self.assertEqual(args.args[0], 'https://api.brevo.com/v3/smtp/email')
        self.assertEqual(args.kwargs['headers']['api-key'], 'fixture-secret')
        self.assertFalse(args.kwargs['allow_redirects'])
        self.assertEqual(args.kwargs['timeout'], (5, 10))
        self.assertEqual(args.kwargs['json']['sender']['email'], 'sender@example.com')
        self.assertEqual(args.kwargs['json']['to'], [{'email': 'recipient@example.com'}])
        self.assertEqual(args.kwargs['json']['textContent'], 'Ссылка с токеном')

    def test_failed_or_redirected_delivery_is_not_reported_as_sent(self):
        for status in (301, 400, 401, 429, 500):
            with self.subTest(status=status), patch.object(mail.requests, 'post', return_value=Mock(status_code=status)):
                with self.assertRaises(OSError) as caught:
                    mail.send_email('recipient@example.com', 'subject', 'private-token')
                self.assertNotIn('private-token', str(caught.exception))
                self.assertNotIn('recipient@example.com', str(caught.exception))

    def test_network_and_malformed_response_fail_without_secret_details(self):
        with patch.object(mail.requests, 'post', side_effect=requests.Timeout('fixture-secret')):
            with self.assertRaises(OSError) as caught:
                mail.send_email('recipient@example.com', 'subject', 'text')
            self.assertNotIn('fixture-secret', str(caught.exception))
        response = Mock(status_code=201)
        response.json.return_value = {}
        with patch.object(mail.requests, 'post', return_value=response):
            with self.assertRaises(OSError): mail.send_email('recipient@example.com', 'subject', 'text')

    def test_brevo_cannot_be_enabled_without_credentials_and_sender(self):
        base = dict(_env_file=None, MAIL_PROVIDER='brevo', EMAIL_VERIFICATION_URL='https://example.com/verify-email',
                    PASSWORD_RESET_URL='https://example.com/reset-password')
        for extra in ({}, {'BREVO_API_KEY': 'fixture-secret'}, {'MAIL_FROM_EMAIL': 'sender@example.com'}):
            with self.assertRaises(ValidationError): MailSettings(**base, **extra)
        settings = MailSettings(**base, BREVO_API_KEY='fixture-secret', MAIL_FROM_EMAIL='sender@example.com')
        self.assertEqual(settings.MAIL_PROVIDER, 'brevo')

    def test_confirmation_and_reset_keep_their_own_one_time_links(self):
        from backend.app.services import email_verification, password_reset
        with patch.object(email_verification, 'send_email') as send:
            email_verification.send_email_verification('recipient@example.com', 'fixture-token')
            self.assertIn('/verify-email?token=fixture-token', send.call_args.kwargs['text'])
        with patch.object(password_reset, 'send_email') as send:
            password_reset.send_email_password_reset('recipient@example.com', 'fixture-token')
            self.assertIn('/reset-password?token=fixture-token', send.call_args.kwargs['text'])
