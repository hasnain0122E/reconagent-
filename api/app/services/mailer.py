"""Outgoing mail through the Mailtrap sandbox only (CLAUDE.md). Tests replace `send`."""

import asyncio
import smtplib
from email.message import EmailMessage

from app.config import get_settings


class MailNotConfigured(Exception):
    pass


def _send(message: EmailMessage) -> None:
    settings = get_settings()
    if not (settings.smtp_host and settings.smtp_user and settings.smtp_password):
        raise MailNotConfigured("SMTP settings are missing")
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=30) as smtp:
        smtp.starttls()
        smtp.login(settings.smtp_user, settings.smtp_password)
        smtp.send_message(message)


async def send(to: str, subject: str, body: str, message_id: str) -> None:
    message = EmailMessage()
    message["From"] = get_settings().mail_from
    message["To"] = to
    message["Subject"] = subject
    message["Message-ID"] = f"<{message_id}@reconagent>"
    message.set_content(body)
    await asyncio.to_thread(_send, message)
