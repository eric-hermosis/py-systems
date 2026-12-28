from pathlib import Path
from re import fullmatch
from urllib.parse import parse_qsl, urlencode, urlsplit
from uuid import UUID

from fastapi import Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from authorization.server.ports.clients import SCOPES, Client
from authorization.server.ports.grants import InvalidGrant
from authorization.server.services.authorizations import (
    Authorizations, Consent, Exchange, InvalidClient, InvalidScope, Issued,
)

templates = Jinja2Templates(directory=Path(__file__).resolve().parents[1] / "templates")


class OAuthError(Exception):
    def __init__(self, error: str = "invalid_request", *, location: str | None = None) -> None:
        self.error: str = error
        self.location: str | None = location


async def failure(request: Request, exc: Exception) -> Response:
    if not isinstance(exc, OAuthError):
        raise exc
    if exc.location:
        return RedirectResponse(exc.location, status_code=303)
    status = 400
    headers = {"Pragma": "no-cache"}
    if exc.error == "invalid_client" and "authorization" in request.headers:
        status = 401
        scheme = request.headers["authorization"].partition(" ")[0]
        if fullmatch(r"[A-Za-z][A-Za-z0-9._~-]{0,63}", scheme):
            headers["WWW-Authenticate"] = scheme
    return JSONResponse({"error": exc.error}, status_code=status, headers=headers)


def metadata(issuer: str) -> dict[str, object]:
    return {
        "issuer": issuer,
        "authorization_endpoint": issuer + "/oauth/authorize",
        "token_endpoint": issuer + "/oauth/token",
        "revocation_endpoint": issuer + "/oauth/revoke",
        "jwks_uri": issuer + "/oauth/jwks",
        "scopes_supported": sorted(SCOPES),
        "response_types_supported": ["code"],
        "response_modes_supported": ["query"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "token_endpoint_auth_methods_supported": ["none"],
        "revocation_endpoint_auth_methods_supported": ["none"],
        "code_challenge_methods_supported": ["S256"],
        "authorization_response_iss_parameter_supported": True,
    }


def parameters(raw: bytes) -> dict[str, str]:
    try:
        pairs = parse_qsl(
            raw.decode("utf-8"), strict_parsing=True, keep_blank_values=True, errors="strict", max_num_fields=24,
        )
    except ValueError:
        raise OAuthError from None
    if len(dict(pairs)) != len(pairs) or any("\x00" in value for _, value in pairs):
        raise OAuthError
    return {key: value for key, value in pairs if value}


async def form(request: Request, *, limit: int) -> dict[str, str]:
    types = request.headers.getlist("content-type")
    if len(types) != 1 or types[0].partition(";")[0].strip().lower() != "application/x-www-form-urlencoded":
        raise OAuthError
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > limit:
            raise OAuthError
        body.extend(chunk)
    return parameters(bytes(body))


def callback(client: Client, issuer: str, state: str, **values: str) -> str:
    return client.redirect_uri + "?" + urlencode({**values, "state": state, "iss": issuer})


def authorization(request: Request, service: Authorizations, issuer: str) -> tuple[Consent, str]:
    raw = request.scope["query_string"]
    if len(raw) > 8192 or "authorization" in request.headers:
        raise OAuthError
    fields = parameters(raw)
    try:
        client = service.client(fields["client_id"], redirect_uri=fields["redirect_uri"])
    except (KeyError, InvalidClient):
        raise OAuthError from None
    state = fields.get("state", "")
    if not fullmatch(r"[ -~]{1,512}", state):
        raise OAuthError

    def reject(error: str) -> OAuthError:
        return OAuthError(error, location=callback(client, issuer, state, error=error))

    if "response_type" not in fields or fields.get("code_challenge_method") != "S256":
        raise reject("invalid_request")
    if fields["response_type"] != "code":
        raise reject("unsupported_response_type")
    try:
        consent = service.request(
            client, organization_id=UUID(fields["organization_id"]),
            scope=fields.get("scope", ""), code_challenge=fields["code_challenge"],
        )
    except InvalidScope:
        raise reject("invalid_scope") from None
    except (InvalidGrant, ValueError, KeyError):
        raise reject("invalid_request") from None
    return consent, state


def review(request: Request, consent: Consent, subject: UUID, organization: str, csrf: str) -> Response:
    # Browsers also enforce form-action on the redirect after the consent POST.
    destination = urlsplit(consent.client.redirect_uri).netloc
    policy = (
        "default-src 'none'; style-src 'self'; base-uri 'none'; frame-ancestors 'none'; "
        f"form-action 'self' https://{destination}"
    )
    return templates.TemplateResponse(
        request=request, name="consent.html", headers={"Content-Security-Policy": policy},
        context={
            "client": consent.client, "subject": subject, "organization": organization,
            "organization_id": consent.organization_id, "csrf_token": csrf,
            "descriptions": [SCOPES[scope] for scope in sorted(consent.scopes)],
        },
    )


async def client_form(request: Request, service: Authorizations, *, limit: int) -> dict[str, str]:
    if request.scope["query_string"]:
        raise OAuthError
    fields = await form(request, limit=limit)
    if "authorization" in request.headers or "client_secret" in fields or "client_assertion" in fields:
        raise OAuthError("invalid_client")
    try:
        service.client(fields.get("client_id", ""))
    except InvalidClient:
        raise OAuthError("invalid_client") from None
    return fields


def exchange(fields: dict[str, str]) -> Exchange:
    try:
        match fields["grant_type"]:
            case "authorization_code":
                if "refresh_token" in fields or "scope" in fields:
                    raise OAuthError
                return Exchange(
                    client_id=fields["client_id"], code=fields["code"], redirect_uri=fields["redirect_uri"],
                    verifier=fields["code_verifier"],
                )
            case "refresh_token":
                if {"code", "redirect_uri", "code_verifier"} & fields.keys():
                    raise OAuthError
                return Exchange(
                    client_id=fields["client_id"], refresh=fields["refresh_token"], scope=fields.get("scope"),
                )
            case _:
                raise OAuthError("unsupported_grant_type")
    except KeyError:
        raise OAuthError from None


def issued(tokens: Issued) -> Response:
    body = {
        "access_token": tokens.access_token, "token_type": "Bearer",
        "expires_in": tokens.expires_in, "scope": tokens.scope,
    }
    if tokens.refresh_token is not None:
        body["refresh_token"] = tokens.refresh_token
    return JSONResponse(body, headers={"Cache-Control": "no-store", "Pragma": "no-cache"})
