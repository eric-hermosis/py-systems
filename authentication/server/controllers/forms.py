from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from secrets import compare_digest, token_hex
from typing import Annotated
from urllib.parse import parse_qsl

from fastapi import Depends, HTTPException, Request, Response
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, SecretStr

from server.controllers.dependencies import Bearer, FormTokens
from server.ports.challenges import Challenges
from server.services.registration import Registration
from server.settings import API, SERVER

templates = Jinja2Templates(directory=SERVER / "templates")


def clear_cookie(response: Response, name: str) -> None:
    response.delete_cookie(name, secure=True, httponly=True, samesite="strict", path="/")


async def render_form(
    request: Request, template: str, *, error: str | None = None, status: int = 200
) -> Response:
    api = request.app.state.settings.api
    challenges: Challenges = request.app.state.challenges
    pre = request.cookies.get(API.pre_session_cookie, "")
    csrf = None
    if len(pre) == 64 and pre.isascii():
        csrf = await challenges.read("pre:" + pre)
    if csrf is None:
        pre = token_hex(32)
        expires = datetime.now(UTC) + timedelta(seconds=api.pre_session_seconds)
        csrf = await challenges.create("pre:" + pre, expires)
    response = templates.TemplateResponse(
        request=request,
        name=template,
        context={"csrf_token": csrf, "error": error, "policy": Registration},
        status_code=status,
    )
    response.set_cookie(
        API.pre_session_cookie, pre, max_age=api.pre_session_seconds,
        secure=True, httponly=True, samesite="strict", path="/",
    )
    return response


async def _fields(request: Request) -> dict[str, str]:
    # Bound the actual stream before parsing, including requests without Content-Length.
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > request.app.state.settings.api.max_body_bytes:
            raise HTTPException(413, "Request too large")
        body.extend(chunk)

    if not body:
        return {}
    media = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    if media != "application/x-www-form-urlencoded":
        raise HTTPException(415, "Expected form data")
    try:
        pairs = parse_qsl(
            body.decode("utf-8"), strict_parsing=True, keep_blank_values=True, errors="strict", max_num_fields=3
        )
    except ValueError:
        raise HTTPException(422, "Invalid form") from None
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise HTTPException(422, "Duplicate form field")
    return fields


async def check_challenge(
    request: Request, fields: dict[str, str], challenges: Challenges, context: str
) -> None:
    tokens = request.headers.getlist("x-csrf-token")
    if "csrf_token" in fields:
        tokens.append(fields.pop("csrf_token"))
    if len(tokens) != 1 or not tokens[0].isascii() or len(tokens[0]) != 64:
        raise HTTPException(403, "Invalid form token")
    expected = await challenges.read(context)
    if expected is None or not compare_digest(expected, tokens[0]):
        raise HTTPException(403, "Invalid form token")


class Credentials(BaseModel):
    username: str
    password: SecretStr


async def get_credentials(request: Request, challenges: FormTokens) -> AsyncIterator[Credentials]:
    pre = request.cookies.get(API.pre_session_cookie)
    if not pre or len(pre) != 64 or not pre.isascii():
        raise HTTPException(403, "Invalid form token")
    fields = await _fields(request)
    context = "pre:" + pre
    await check_challenge(request, fields, challenges, context)
    if fields.keys() != {"username", "password"}:
        raise HTTPException(422, "Expected username and password")
    maximum = request.app.state.settings.api.max_login_password_chars
    if (
        not 1 <= len(fields["username"]) <= Registration.max_username_length
        or not 1 <= len(fields["password"]) <= maximum
    ):
        raise HTTPException(422, "Invalid credential length")

    slots = request.app.state.password_slots
    if slots.locked():
        raise HTTPException(503, "Please try again", headers={"Retry-After": "1"})
    async with slots:
        # Only one request can consume this pre-session, even across workers.
        if not await challenges.delete(context):
            raise HTTPException(403, "Expired form")
        yield Credentials(username=fields["username"], password=fields["password"])


async def get_protected_token(request: Request, token: Bearer, challenges: FormTokens) -> str:
    fields = await _fields(request)
    await check_challenge(request, fields, challenges, "session:" + token)
    if fields:
        raise HTTPException(422, "Unexpected form field")
    return token


CredentialForm = Annotated[Credentials, Depends(get_credentials, scope="function")]
ProtectedToken = Annotated[str, Depends(get_protected_token)]
