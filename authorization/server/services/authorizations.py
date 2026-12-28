from base64 import urlsafe_b64encode
from hashlib import sha256
from re import fullmatch
from secrets import token_urlsafe
from time import time
from typing import NamedTuple
from uuid import UUID

from authorization.server.ports.clients import Client, Clients
from authorization.server.ports.grants import Delegation, Grant, Grants, InvalidGrant, Reused
from authorization.server.ports.tokens import Claims, InsufficientScope, InvalidToken, Tokens, WrongOrganization


class InvalidScope(Exception):
    """The requested scopes exceed the client registration or the approved grant."""


class InvalidClient(Exception):
    """Unknown registration or mismatched redirect URI. Never redirect on this error."""


class Consent(NamedTuple):
    client: Client
    organization_id: UUID
    scopes: frozenset[str]
    challenge: str


class Exchange(NamedTuple):
    client_id: str
    code: str | None = None
    redirect_uri: str | None = None
    verifier: str | None = None
    refresh: str | None = None
    scope: str | None = None


class Issued(NamedTuple):
    access_token: str
    expires_in: int
    scope: str
    refresh_token: str | None


def challenge(verifier: str) -> str:
    if not fullmatch(r"[A-Za-z0-9._~-]{43,128}", verifier):
        raise InvalidGrant
    return urlsafe_b64encode(sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")


def requested(scope: str, allowed: frozenset[str]) -> frozenset[str]:
    scopes = frozenset(scope.split(" "))
    if not scopes or not scopes <= allowed:
        raise InvalidScope
    return scopes


class Authorizations:
    def __init__(self, clients: Clients, grants: Grants, tokens: Tokens) -> None:
        self._clients = clients
        self._grants = grants
        self._tokens = tokens

    def client(self, id: str, *, redirect_uri: str | None = None) -> Client:
        client = self._clients.read(id)
        if client is None or (redirect_uri is not None and redirect_uri != client.redirect_uri):
            raise InvalidClient
        return client

    def request(
        self, client: Client, *, organization_id: UUID, scope: str, code_challenge: str,
    ) -> Consent:
        if not fullmatch(r"[A-Za-z0-9_-]{43}", code_challenge):
            raise InvalidGrant
        return Consent(client, organization_id, requested(scope, client.scopes), code_challenge)

    async def approve(self, consent: Consent, *, subject: UUID, member_id: UUID, context_id: UUID) -> str:
        """Called only after explicit consent and a live permission check by the resource owner."""
        client = self.client(consent.client.id, redirect_uri=consent.client.redirect_uri)
        if not consent.scopes or not consent.scopes <= client.scopes:
            raise InvalidScope
        code = token_urlsafe(32)
        delegation = Delegation(
            subject=subject, organization_id=consent.organization_id, member_id=member_id,
            context_id=context_id, client_id=client.id, scopes=consent.scopes,
        )
        grant = await self._grants.create(
            delegation, redirect_uri=client.redirect_uri, code=code,
            challenge=consent.challenge, refreshable=client.refreshable,
        )
        await grant.save()
        return code

    def _registered(self, grant: Grant) -> bool:
        client = self._clients.read(grant.delegation.client_id)
        return (
            client is not None and client.redirect_uri == grant.redirect_uri
            and grant.delegation.scopes <= client.scopes and (not grant.refreshable or client.refreshable)
        )

    async def _lookup(self, exchange: Exchange, *, write: bool) -> Grant:
        self.client(exchange.client_id)
        if (exchange.code is None) == (exchange.refresh is None):
            raise InvalidGrant
        grant = await self._grants.read(code=exchange.code, refresh=exchange.refresh, write=write)
        if grant is None or grant.delegation.client_id != exchange.client_id or not self._registered(grant):
            raise InvalidGrant
        if exchange.code is not None and exchange.redirect_uri != grant.redirect_uri:
            raise InvalidGrant
        return grant

    async def identify(self, exchange: Exchange) -> Delegation:
        """Return immutable facts for live checks before acquiring the grant write lock."""
        grant = await self._lookup(exchange, write=False)
        return grant.delegation

    async def exchange(self, exchange: Exchange, *, approved: Delegation) -> Issued:
        grant = await self._lookup(exchange, write=True)
        if grant.delegation != approved:
            raise InvalidGrant
        scopes = approved.scopes
        try:
            if exchange.code is not None:
                refresh = await grant.redeem(exchange.code, challenge(exchange.verifier or ""))
            else:
                if exchange.scope is not None:
                    scopes = requested(exchange.scope, approved.scopes)
                refresh = await grant.rotate(exchange.refresh or "")
        except Reused:
            await grant.revoke()
            await grant.save()
            raise

        now = int(time())
        expires = min(now + 300, int(grant.expires_at.timestamp()))
        if expires <= now:
            raise InvalidGrant
        claims = Claims(
            grant_id=grant.id, subject=approved.subject, organization_id=approved.organization_id,
            client_id=approved.client_id, scopes=scopes,
        )
        access = self._tokens.issue(claims, issued_at=now, expires_at=expires)
        await grant.save()
        return Issued(access, expires - now, " ".join(sorted(scopes)), refresh)

    async def verify(self, token: str, *, organization_id: UUID, required: frozenset[str]) -> Delegation:
        """Require a live, matching grant and explicit scopes before returning identity facts."""
        claims = self._tokens.verify(token)
        grant = await self._grants.read(id=claims.grant_id, write=False)
        if grant is None or not self._registered(grant):
            raise InvalidToken
        approved = grant.delegation
        if (
            claims.subject != approved.subject or claims.organization_id != approved.organization_id
            or claims.client_id != approved.client_id or not claims.scopes <= approved.scopes
        ):
            raise InvalidToken
        if claims.organization_id != organization_id:
            raise WrongOrganization
        if not required or not required <= claims.scopes:
            raise InsufficientScope
        return approved._replace(scopes=claims.scopes)

    async def revoke(self, client_id: str, token: str) -> None:
        """Revoke either credential and its grant. Unknown or foreign tokens reveal nothing."""
        self.client(client_id)
        if "." in token:
            try:
                claims = self._tokens.verify(token)
            except InvalidToken:
                return
            grant = await self._grants.read(id=claims.grant_id)
        else:
            grant = await self._grants.read(refresh=token)
        if grant is None or grant.delegation.client_id != client_id:
            return
        await grant.revoke()
        await grant.save()
