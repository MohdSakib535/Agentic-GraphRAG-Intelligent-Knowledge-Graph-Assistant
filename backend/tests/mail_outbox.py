"""Read verification / reset links from the development mail outbox (MAIL_BACKEND=outbox)."""

from __future__ import annotations

import re
from email import message_from_bytes, policy
from pathlib import Path

API = "/api/v1"


def latest_token(email: str, kind: str) -> str:
    """kind: 'verify_token' or 'reset_token'. Returns the token from the newest matching message."""
    from app.core.config import get_settings

    outbox = Path(get_settings().mail_outbox_dir)
    for path in sorted(outbox.glob("*.eml"), key=lambda p: p.stat().st_mtime, reverse=True):
        msg = message_from_bytes(path.read_bytes(), policy=policy.default)
        if msg["To"].lower() != email.lower():
            continue
        match = re.search(rf"{kind}=([A-Za-z0-9_\-]+)", msg.get_content())
        if match:
            return match.group(1)
    raise AssertionError(f"no {kind} email for {email}")


def confirm_latest_verification(client, email: str) -> None:
    r = client.post(f"{API}/auth/verify-email/confirm", json={"token": latest_token(email, "verify_token")})
    assert r.status_code == 200 and r.json()["email_verified"] is True, r.text
