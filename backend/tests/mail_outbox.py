"""Read password-reset links from the development mail outbox (MAIL_BACKEND=outbox)."""

from __future__ import annotations

import re
from email import message_from_bytes, policy
from pathlib import Path


def messages_to(email: str) -> list[str]:
    """Bodies of the messages written to the outbox for this address, newest first."""
    from app.core.config import get_settings

    outbox = Path(get_settings().mail_outbox_dir)
    bodies = []
    for path in sorted(outbox.glob("*.eml"), key=lambda p: p.stat().st_mtime, reverse=True):
        msg = message_from_bytes(path.read_bytes(), policy=policy.default)
        if msg["To"].lower() == email.lower():
            bodies.append(msg.get_content())
    return bodies


def latest_token(email: str, kind: str) -> str:
    """kind: 'reset_token'. Returns the token from the newest message to this address that carries one."""
    for body in messages_to(email):
        match = re.search(rf"{kind}=([A-Za-z0-9_\-]+)", body)
        if match:
            return match.group(1)
    raise AssertionError(f"no {kind} email for {email}")
