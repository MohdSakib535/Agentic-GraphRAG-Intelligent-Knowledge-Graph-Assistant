"""Transactional email (verification and password reset).

Backends: ``smtp`` (production), ``outbox`` (writes RFC 822 ``.eml`` files to MAIL_OUTBOX_DIR for development and
tests) and ``disabled``. Message bodies contain single-use links, so they are never logged.
"""

from __future__ import annotations

import asyncio
import smtplib
import ssl
import uuid
from email.message import EmailMessage
from pathlib import Path

from app.core.config import Settings
from app.core.logging import get_logger

logger = get_logger(__name__)


def _message(settings: Settings, to: str, subject: str, body: str) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = settings.mail_from
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    return msg


def _send_smtp(settings: Settings, msg: EmailMessage) -> None:
    if not settings.smtp_host:
        raise RuntimeError("SMTP_HOST is not configured")
    context = ssl.create_default_context()
    smtp_cls = smtplib.SMTP_SSL if settings.smtp_ssl else smtplib.SMTP
    kwargs = {"context": context} if settings.smtp_ssl else {}
    with smtp_cls(settings.smtp_host, settings.smtp_port, timeout=settings.smtp_timeout_seconds, **kwargs) as smtp:
        if settings.smtp_starttls and not settings.smtp_ssl:
            smtp.starttls(context=context)
        if settings.smtp_username:
            password = settings.smtp_password.get_secret_value() if settings.smtp_password else ""
            smtp.login(settings.smtp_username, password)
        smtp.send_message(msg)


def _write_outbox(settings: Settings, msg: EmailMessage) -> None:
    outbox = Path(settings.mail_outbox_dir)
    outbox.mkdir(parents=True, exist_ok=True)
    (outbox / f"{uuid.uuid4().hex}.eml").write_bytes(bytes(msg))


async def send_mail(settings: Settings, to: str, subject: str, body: str, kind: str) -> bool:
    """Deliver one message; failures are logged (without content) and reported as False, never raised."""
    if settings.mail_backend == "disabled":
        logger.info("mail_disabled", extra={"kind": kind})
        return False
    msg = _message(settings, to, subject, body)
    try:
        if settings.mail_backend == "smtp":
            await asyncio.to_thread(_send_smtp, settings, msg)
        else:
            await asyncio.to_thread(_write_outbox, settings, msg)
    except Exception as exc:  # delivery problems must not break sign-up or reveal anything to the caller
        logger.warning("mail_send_failed", extra={"kind": kind, "backend": settings.mail_backend,
                                                  "error": type(exc).__name__})
        return False
    logger.info("mail_sent", extra={"kind": kind, "backend": settings.mail_backend})
    return True
