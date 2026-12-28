from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse

from server.controllers.dependencies import (
    AuthenticationService, Bearer, CurrentSession, FormTokens, check_client,
)
from server.controllers.errors import LoginRejected
from server.controllers.forms import CredentialForm, ProtectedToken, clear_cookie, render_form, templates
from server.settings import API

router = APIRouter(tags=["Authentication"])


@router.get("/sign-in", dependencies=[Depends(check_client)])
async def sign_in(request: Request) -> Response:
    return await render_form(request, "sign-in.html")


@router.post("/sign-in", dependencies=[Depends(check_client)])
async def login(form: CredentialForm, authentication: AuthenticationService) -> Response:
    session = await authentication.login(username=form.username, password=form.password.get_secret_value())
    if session is None or session.token is None:
        raise LoginRejected

    response = RedirectResponse("/account", status_code=303)
    clear_cookie(response, API.pre_session_cookie)
    response.set_cookie(
        API.session_cookie, session.token, secure=True, httponly=True, samesite="strict", path="/"
    )
    return response


async def get_session_challenge(current: CurrentSession, token: Bearer, challenges: FormTokens) -> str:
    _, session = current
    context = "session:" + token
    csrf = await challenges.read(context)
    if csrf is None:
        csrf = await challenges.create(context, session.expires_at)
    return csrf


@router.get("/account")
async def profile(request: Request, current: CurrentSession, csrf: str = Depends(get_session_challenge)) -> Response:
    account, session = current
    summary = {"id": str(account.id), "verified": await account.is_verified()}
    if "application/json" in request.headers.get("accept", ""):
        return JSONResponse(summary, headers={"X-CSRF-Token": csrf})

    return templates.TemplateResponse(
        request=request,
        name="account.html",
        context={
            "account": summary,
            "sessions": await account.sessions.list(),
            "current": session.id,
            "csrf_token": csrf,
        },
    )


@router.get("/account/sessions")
async def sessions(current: CurrentSession, csrf: str = Depends(get_session_challenge)) -> Response:
    account, session = current
    active = await account.sessions.list()
    return JSONResponse(
        [
            {
                "id": str(item.id),
                "current": item.id == session.id,
                "created_at": item.created_at.isoformat(),
                "last_used_at": item.last_used_at.isoformat(),
                "expires_at": item.expires_at.isoformat(),
            }
            for item in active
        ],
        headers={"X-CSRF-Token": csrf},
    )


async def _revoke(
    authentication: AuthenticationService, token: str, challenges: FormTokens,
    session_id: UUID | None, *, redirect: bool,
) -> Response:
    ended = await authentication.revoke(token, session_id=session_id)
    if ended is None:
        raise HTTPException(401, "Authentication required")

    response = Response(status_code=204)
    if redirect:
        response = RedirectResponse("/sign-in" if ended else "/account", status_code=303)
    if ended:
        await challenges.delete("session:" + token)
        clear_cookie(response, API.session_cookie)
    return response


@router.post("/sign-out")
async def logout(token: ProtectedToken, authentication: AuthenticationService, challenges: FormTokens) -> Response:
    return await _revoke(authentication, token, challenges, None, redirect=True)


@router.delete("/account/sessions/{session_id}")
async def revoke(
    session_id: UUID, token: ProtectedToken, authentication: AuthenticationService, challenges: FormTokens
) -> Response:
    return await _revoke(authentication, token, challenges, session_id, redirect=False)


@router.post("/account/sessions/{session_id}/revoke")
async def revoke_from_form(
    session_id: UUID, token: ProtectedToken, authentication: AuthenticationService, challenges: FormTokens
) -> Response:
    return await _revoke(authentication, token, challenges, session_id, redirect=True)
