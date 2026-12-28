"""Compose the independently owned identity, grant and organization checks."""
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from json import dumps
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response, Security
from fastapi.responses import RedirectResponse
from fastapi.security import OAuth2AuthorizationCodeBearer, SecurityScopes

from application.controllers import Activity, Member
from application.dependencies import Admin, get_administration
from authorization.public import (
    Authorizations, Delegation, InsufficientScope, InvalidGrant, InvalidScope, InvalidToken, WrongOrganization,
)
from authorization.server.adapters.clients import Clients
from authorization.server.adapters.grants import Grants
from authorization.server.adapters.tokens import Tokens
from authorization.server.controllers import oauth
from authorization.server.ports.clients import SCOPES
from authorization.server.settings import Settings
from organizations.server.ports.organizations import Denied
from server.controllers.dependencies import (
    AuthenticationService, FormTokens, check_client, get_accounts, get_current_session, get_token,
)
from server.controllers.forms import check_challenge


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.authorization
    issuer = app.state.settings.api.public_origin
    if settings.signing_key is None:
        raise RuntimeError("Missing authorization signing key")
    app.state.tokens = Tokens(
        issuer=issuer, audience=issuer + "/api/organizations", private_key=settings.signing_key.read_bytes(),
    )
    app.state.clients = Clients(settings.clients)
    yield


router = APIRouter(lifespan=lifespan, include_in_schema=False)
resources = APIRouter(prefix="/api/organizations")
bearer = OAuth2AuthorizationCodeBearer(
    authorizationUrl="/oauth/authorize", tokenUrl="/oauth/token", scopes=SCOPES, auto_error=False,
)


def install(app: FastAPI, settings: Settings) -> None:
    if settings.signing_key is None:
        return
    app.state.authorization = settings
    app.state.machine_posts = frozenset({"/oauth/token", "/oauth/revoke"})
    app.add_exception_handler(oauth.OAuthError, oauth.failure)
    app.include_router(router)
    app.include_router(resources)


async def get_authorizations(request: Request) -> AsyncIterator[Authorizations]:
    state = request.app.state
    async with state.sessions() as session:
        yield Authorizations(state.clients, Grants(session), state.tokens)


Service = Annotated[Authorizations, Depends(get_authorizations, scope="function")]
authorization_session = asynccontextmanager(get_authorizations)
identity_session = asynccontextmanager(get_accounts)
organization_session = asynccontextmanager(get_administration)


@router.get("/.well-known/oauth-authorization-server")
async def metadata(request: Request) -> dict[str, object]:
    return oauth.metadata(request.app.state.tokens.issuer)


@router.get("/oauth/jwks")
async def jwks(request: Request) -> dict[str, list[dict[str, str]]]:
    return {"keys": [request.app.state.tokens.public_key()]}


@router.api_route("/oauth/authorize", methods=["GET", "POST"], dependencies=[Depends(check_client)])
async def authorize(
    request: Request, service: Service, authentication: AuthenticationService, challenges: FormTokens,
) -> Response:
    issuer = request.app.state.tokens.issuer
    consent, state = oauth.authorization(request, service, issuer)
    client = consent.client
    try:
        token = await get_token(request)
        account, session = await get_current_session(authentication, token)
    except HTTPException as error:
        if request.method != "GET" or error.status_code not in {401, 403}:
            raise
        # A cross-site navigation cannot resume a SameSite=Strict session.
        return oauth.templates.TemplateResponse(
            request=request, name="consent.html",
            context={"client": client, "continuation": "/oauth/authorize?" + request.url.query},
        )

    try:
        async with organization_session(request) as admin:
            member, name = await admin.delegation(account.id, consent.organization_id, consent.scopes)
    except Denied:
        return RedirectResponse(oauth.callback(client, issuer, state, error="access_denied"), status_code=303)

    # Bind the one-use confirmation to everything shown, including the exact request and login.
    binding = dumps([issuer, request.url.query, client.name, client.refreshable, str(member), name])
    context = "consent:" + token + ":" + sha256(binding.encode()).hexdigest()
    if request.method == "GET":
        expires = min(session.expires_at, datetime.now(UTC) + timedelta(minutes=5))
        csrf = await challenges.create(context, expires)
        return oauth.review(request, consent, account.id, name, csrf)

    fields = await oauth.form(request, limit=request.app.state.settings.api.max_body_bytes)
    await check_challenge(request, fields, challenges, context)
    if fields.keys() != {"decision"} or fields["decision"] not in {"approve", "deny"}:
        raise oauth.OAuthError
    if not await challenges.delete(context):
        raise HTTPException(403, "Expired consent")
    if fields["decision"] == "deny":
        return RedirectResponse(oauth.callback(client, issuer, state, error="access_denied"), status_code=303)
    code = await service.approve(consent, subject=account.id, member_id=member, context_id=session.id)
    return RedirectResponse(oauth.callback(client, issuer, state, code=code), status_code=303)


async def active_login(request: Request, delegation: Delegation) -> bool:
    # This read never resumes a session or moves its idle deadline.
    async with identity_session(request) as accounts:
        account = await accounts.read(id=delegation.subject)
        return account is not None and await account.sessions.read(delegation.context_id) is not None


@router.post("/oauth/token", dependencies=[Depends(check_client)])
async def token(request: Request) -> Response:
    try:
        async with authorization_session(request) as service:
            fields = await oauth.client_form(request, service, limit=request.app.state.settings.api.max_body_bytes)
            exchange = oauth.exchange(fields)
            approved = await service.identify(exchange)
        if not await active_login(request, approved):
            raise InvalidGrant
        async with organization_session(request) as admin:
            member, _ = await admin.delegation(approved.subject, approved.organization_id, approved.scopes)
            if member != approved.member_id:
                raise InvalidGrant
        async with authorization_session(request) as service:
            return oauth.issued(await service.exchange(exchange, approved=approved))
    except (InvalidGrant, Denied):
        raise oauth.OAuthError("invalid_grant") from None
    except InvalidScope:
        raise oauth.OAuthError("invalid_scope") from None


@router.post("/oauth/revoke", dependencies=[Depends(check_client)])
async def revoke_token(request: Request, service: Service) -> Response:
    fields = await oauth.client_form(request, service, limit=request.app.state.settings.api.max_body_bytes)
    if "token" not in fields:
        raise oauth.OAuthError
    await service.revoke(fields["client_id"], fields["token"])
    return Response(status_code=200)


async def delegated(
    request: Request, id: UUID, security_scopes: SecurityScopes,
    token: Annotated[str | None, Depends(bearer)],
) -> Delegation:
    if len(request.headers.getlist("authorization")) > 1 or "access_token" in request.query_params:
        raise HTTPException(400, headers={"WWW-Authenticate": 'Bearer error="invalid_request"'})
    if not token:
        raise HTTPException(401, headers={"WWW-Authenticate": "Bearer"})
    try:
        async with authorization_session(request) as service:
            grant = await service.verify(token, organization_id=id, required=frozenset(security_scopes.scopes))
        if not await active_login(request, grant):
            raise InvalidToken
    except InvalidToken:
        raise HTTPException(401, headers={"WWW-Authenticate": 'Bearer error="invalid_token"'}) from None
    except WrongOrganization:
        raise Denied from None
    except InsufficientScope:
        challenge = f'Bearer error="insufficient_scope", scope="{security_scopes.scope_str}"'
        raise HTTPException(403, headers={"WWW-Authenticate": challenge}) from None
    return grant


@resources.get("/{id}/members", operation_id="delegatedMembers")
async def members(
    id: UUID, admin: Admin, grant: Annotated[Delegation, Security(delegated, scopes=["members.read"])],
) -> list[Member]:
    items = await admin.directory(grant.subject, id, grant.member_id)
    return [Member.model_validate(item, from_attributes=True) for item in items]


@resources.get("/{id}/activity", operation_id="delegatedActivity")
async def activity(
    id: UUID, admin: Admin, grant: Annotated[Delegation, Security(delegated, scopes=["activity.read"])],
) -> list[Activity]:
    items = await admin.activity(grant.subject, id, grant.member_id)
    return [Activity.model_validate(item, from_attributes=True) for item in items]
