"""Registration, login, refresh-token rotation and logout."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.access import normalize_groups
from app.core.config import Settings
from app.core.errors import AuthenticationError, AuthorizationError, ConflictError, NotFoundError, ValidationFailed
from app.core.logging import get_logger
from app.core.security import TokenClaims, create_token, decode_token, hash_password, hash_token_id, verify_password
from app.db.redis import revoke_access_token
from app.models.tenant import Tenant
from app.models.user import RefreshToken, User
from app.schemas.auth import CreateUserRequest, RegisterRequest, TokenResponse, UpdateUserRequest
from app.services import account_tokens
from app.services.audit import record_audit
from app.services.mailer import send_mail

logger = get_logger(__name__)


_DOMAIN_RE = re.compile(r"^(?=.{3,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
PUBLIC_EMAIL_DOMAINS = frozenset({
    "gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com", "msn.com", "yahoo.com", "ymail.com",
    "icloud.com", "me.com", "aol.com", "proton.me", "protonmail.com", "gmx.com", "mail.com", "zoho.com", "yandex.com",
})


def sessions_revoked(user: User, claims: TokenClaims) -> bool:
    """True when the token was issued before the user's sessions were revoked (reset, takeover protection)."""
    if user.sessions_revoked_at is None:
        return False
    return claims.issued_at_ms < int(user.sessions_revoked_at.timestamp() * 1000)


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:180] or "tenant"
    return f"{slug}-{uuid.uuid4().hex[:8]}"


class AuthService:
    def __init__(self, db: AsyncSession, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    async def register(self, data: RegisterRequest) -> tuple[User, TokenResponse]:
        email = data.email.lower()
        if (await self.db.execute(select(User.id).where(User.email == email))).scalar_one_or_none():
            raise ConflictError("An account with this email already exists", code="EMAIL_ALREADY_REGISTERED")
        tenant = Tenant(name=data.tenant_name.strip(), slug=_slugify(data.tenant_name))
        self.db.add(tenant)
        await self.db.flush()
        # The first user of a new tenant administers it.
        user = User(tenant_id=tenant.id, email=email, full_name=data.full_name,
                    password_hash=hash_password(data.password), role="admin")
        self.db.add(user)
        try:
            await self.db.flush()
        except IntegrityError as exc:
            await self.db.rollback()
            raise ConflictError("An account with this email already exists", code="EMAIL_ALREADY_REGISTERED") from exc
        record_audit(self.db, "auth.register", tenant_id=tenant.id, user_id=user.id, resource_type="user",
                     resource_id=str(user.id))
        tokens = await self._issue_tokens(user)
        await self.db.commit()
        await self.send_verification(user)
        return user, tokens

    async def create_user(self, admin: User | None, tenant_id: uuid.UUID, data: CreateUserRequest) -> User:
        email = data.email.lower()
        if (await self.db.execute(select(User.id).where(User.email == email))).scalar_one_or_none():
            raise ConflictError("An account with this email already exists", code="EMAIL_ALREADY_REGISTERED")
        user = User(tenant_id=tenant_id, email=email, full_name=data.full_name,
                    password_hash=hash_password(data.password), role=data.role, groups=normalize_groups(data.groups))
        self.db.add(user)
        await self.db.flush()
        record_audit(self.db, "auth.user_created", tenant_id=tenant_id, user_id=admin.id if admin else None,
                     resource_type="user", resource_id=str(user.id))
        await self.db.commit()
        await self.send_verification(user)  # the admin typed the address; its owner still has to prove it
        return user

    async def list_users(self, tenant_id: uuid.UUID) -> list[User]:
        rows = await self.db.execute(select(User).where(User.tenant_id == tenant_id).order_by(User.created_at))
        return list(rows.scalars())

    async def update_user(self, admin_id: uuid.UUID, tenant_id: uuid.UUID, user_id: uuid.UUID,
                          data: UpdateUserRequest) -> User:
        user = (await self.db.execute(select(User).where(User.id == user_id, User.tenant_id == tenant_id))).scalar_one_or_none()
        if user is None:
            raise NotFoundError("User not found", code="USER_NOT_FOUND")
        if user.id == admin_id and (data.role == "member" or data.is_active is False):
            raise ValidationFailed("Admins cannot demote or deactivate themselves", code="SELF_LOCKOUT")
        changes: dict[str, object] = {}
        if data.role is not None:
            user.role = changes["role"] = data.role
        if data.groups is not None:
            user.groups = changes["groups"] = normalize_groups(data.groups)
        if data.is_active is not None:
            user.is_active = changes["is_active"] = data.is_active
            if not data.is_active:  # revoke outstanding sessions
                await self.revoke_sessions(user)
        record_audit(self.db, "auth.user_updated", tenant_id=tenant_id, user_id=admin_id, resource_type="user",
                     resource_id=str(user.id), details=changes)
        await self.db.commit()
        return user

    async def login(self, email: str, password: str) -> tuple[User, TokenResponse]:
        user = (await self.db.execute(select(User).where(User.email == email.lower()))).scalar_one_or_none()
        # verify_password runs a dummy hash for unknown users (no user-enumeration timing oracle).
        if not verify_password(password, user.password_hash if user else None) or user is None or not user.is_active:
            logger.info("login_failed")
            raise AuthenticationError("Invalid email or password", code="INVALID_CREDENTIALS")
        user.last_login_at = datetime.now(UTC)
        record_audit(self.db, "auth.login", tenant_id=user.tenant_id, user_id=user.id)
        tokens = await self._issue_tokens(user)
        await self.db.commit()
        return user, tokens

    async def refresh(self, refresh_token: str) -> TokenResponse:
        claims = decode_token(refresh_token, "refresh", self.settings)
        record = (
            await self.db.execute(select(RefreshToken).where(RefreshToken.jti_hash == hash_token_id(claims.jti)))
        ).scalar_one_or_none()
        if record is None:
            raise AuthenticationError("Invalid refresh token", code="INVALID_TOKEN")
        if record.revoked_at is not None:
            # Reuse of a rotated token => likely theft: revoke the whole family for this user.
            await self.db.execute(
                update(RefreshToken)
                .where(RefreshToken.user_id == record.user_id, RefreshToken.revoked_at.is_(None))
                .values(revoked_at=datetime.now(UTC))
            )
            record_audit(self.db, "auth.refresh_token_reuse", tenant_id=record.tenant_id, user_id=record.user_id)
            await self.db.commit()
            raise AuthenticationError("Refresh token has been revoked", code="TOKEN_REVOKED")
        user = await self.db.get(User, record.user_id)
        if user is None or not user.is_active or str(user.tenant_id) != claims.tenant_id or sessions_revoked(user, claims):
            raise AuthenticationError("Invalid refresh token", code="INVALID_TOKEN")
        tokens = await self._issue_tokens(user)
        new_claims = decode_token(tokens.refresh_token, "refresh", self.settings)
        new_record = (
            await self.db.execute(select(RefreshToken).where(RefreshToken.jti_hash == hash_token_id(new_claims.jti)))
        ).scalar_one()
        record.revoked_at = datetime.now(UTC)
        record.replaced_by = new_record.id
        await self.db.commit()
        return tokens

    async def logout(self, user_id: uuid.UUID, tenant_id: uuid.UUID, access_jti: str, access_exp: datetime,
                     refresh_token: str | None) -> None:
        ttl = int((access_exp - datetime.now(UTC)).total_seconds())
        try:
            await revoke_access_token(access_jti, ttl)
        except Exception:
            logger.warning("access_token_revocation_failed")
        if refresh_token:
            try:
                claims = decode_token(refresh_token, "refresh", self.settings)
            except AuthenticationError:
                claims = None
            if claims is not None and claims.subject == str(user_id):
                await self.db.execute(
                    update(RefreshToken)
                    .where(RefreshToken.jti_hash == hash_token_id(claims.jti), RefreshToken.revoked_at.is_(None))
                    .values(revoked_at=datetime.now(UTC))
                )
        record_audit(self.db, "auth.logout", tenant_id=tenant_id, user_id=user_id)
        await self.db.commit()

    # ------------------------------------------------- verification & recovery
    async def revoke_sessions(self, user: User) -> None:
        """Invalidate every access and refresh token issued to this user so far."""
        now = datetime.now(UTC)
        user.sessions_revoked_at = now
        await self.db.execute(update(RefreshToken).where(RefreshToken.user_id == user.id,
                                                         RefreshToken.revoked_at.is_(None)).values(revoked_at=now))

    async def send_verification(self, user: User) -> bool:
        if user.email_verified:
            return False
        token = await account_tokens.issue("verify", user.id, self.settings.email_verification_ttl_hours * 3600)
        link = f"{self.settings.frontend_url.rstrip('/')}/?verify_token={token}"
        body = (f"Confirm your email address for {self.settings.app_name}:\n\n{link}\n\n"
                f"The link expires in {self.settings.email_verification_ttl_hours} hours. "
                "If you did not create this account, ignore this email.")
        return await send_mail(self.settings, user.email, "Confirm your email address", body, "verify_email")

    async def confirm_email(self, token: str) -> User:
        user_id = await account_tokens.consume("verify", token)
        user = await self.db.get(User, user_id) if user_id else None
        if user is None or not user.is_active:
            raise AuthenticationError("This verification link is invalid or has expired", code="INVALID_VERIFICATION_TOKEN")
        user.email_verified = True
        record_audit(self.db, "auth.email_verified", tenant_id=user.tenant_id, user_id=user.id)
        await self.db.commit()
        return user

    async def forgot_password(self, email: str) -> None:
        """Always succeeds from the caller's point of view (no account enumeration)."""
        user = (await self.db.execute(select(User).where(User.email == email.lower()))).scalar_one_or_none()
        if user is None or not user.is_active:
            logger.info("password_reset_unknown_account")
            return
        minutes = self.settings.password_reset_ttl_minutes
        token = await account_tokens.issue("reset", user.id, minutes * 60)
        link = f"{self.settings.frontend_url.rstrip('/')}/?reset_token={token}"
        body = (f"Reset your {self.settings.app_name} password:\n\n{link}\n\nThe link expires in {minutes} minutes "
                "and works once. If you did not ask for this, ignore this email - your password is unchanged.")
        record_audit(self.db, "auth.password_reset_requested", tenant_id=user.tenant_id, user_id=user.id)
        await self.db.commit()
        await send_mail(self.settings, user.email, "Reset your password", body, "password_reset")

    async def reset_password(self, token: str, new_password: str) -> None:
        user_id = await account_tokens.consume("reset", token)
        user = await self.db.get(User, user_id) if user_id else None
        if user is None or not user.is_active:
            raise AuthenticationError("This reset link is invalid or has expired", code="INVALID_RESET_TOKEN")
        user.password_hash = hash_password(new_password)
        user.email_verified = True  # the link proved control of the mailbox
        await self.revoke_sessions(user)  # sign out everyone else, including whoever knew the old password
        record_audit(self.db, "auth.password_reset", tenant_id=user.tenant_id, user_id=user.id)
        await self.db.commit()

    async def set_sso_domain(self, admin_id: uuid.UUID, tenant_id: uuid.UUID, domain: str | None) -> Tenant:
        tenant = await self.db.get(Tenant, tenant_id)
        admin = await self.db.get(User, admin_id)
        if tenant is None or admin is None:
            raise NotFoundError("Workspace not found")
        if domain is None or not domain.strip():
            tenant.sso_domain = None
            record_audit(self.db, "tenant.sso_domain_released", tenant_id=tenant_id, user_id=admin_id)
            await self.db.commit()
            return tenant
        if not self.settings.allow_sso_domain_claims:
            raise AuthorizationError("Workspace domain claims are disabled on this deployment",
                                     code="SSO_DOMAIN_CLAIMS_DISABLED")
        domain = domain.strip().lower()
        if not _DOMAIN_RE.match(domain) or domain in PUBLIC_EMAIL_DOMAINS:
            raise ValidationFailed("Enter your organisation's Google Workspace domain, e.g. example.com",
                                   code="INVALID_SSO_DOMAIN")
        # Proof of control: the admin signed in with Google as a member of that Workspace (Google's "hd" claim).
        if admin.google_hd != domain or not admin.email_verified:
            raise AuthorizationError("Sign in with a Google Workspace account of this domain to claim it",
                                     code="SSO_DOMAIN_NOT_PROVEN")
        tenant.sso_domain = domain
        try:
            await self.db.flush()
        except IntegrityError as exc:
            await self.db.rollback()
            raise ConflictError("This domain already belongs to another workspace", code="SSO_DOMAIN_TAKEN") from exc
        record_audit(self.db, "tenant.sso_domain_claimed", tenant_id=tenant_id, user_id=admin_id,
                     details={"domain": domain})
        await self.db.commit()
        return tenant

    async def _issue_tokens(self, user: User) -> TokenResponse:
        access, _ = create_token(user_id=str(user.id), tenant_id=str(user.tenant_id), role=user.role,
                                 token_type="access", settings=self.settings)
        refresh, claims = create_token(user_id=str(user.id), tenant_id=str(user.tenant_id), role=user.role,
                                       token_type="refresh", settings=self.settings)
        self.db.add(RefreshToken(user_id=user.id, tenant_id=user.tenant_id, jti_hash=hash_token_id(claims.jti),
                                 expires_at=claims.expires_at))
        await self.db.flush()
        return TokenResponse(access_token=access, refresh_token=refresh,
                             expires_in=self.settings.jwt_access_token_expire_minutes * 60)
