from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse

from server.controllers.forms import clear_cookie, render_form
from server.ports.accounts import UsernameTaken
from server.ports.limits import RateLimited
from server.services.authentication import SessionNotFound
from server.services.registration import InvalidCredentials
from server.settings import API


class LoginRejected(Exception):
    pass


def sign_in_redirect() -> RedirectResponse:
    response = RedirectResponse("/sign-in", status_code=303)
    clear_cookie(response, API.pre_session_cookie)
    return response


def install_handlers(app: FastAPI) -> None:
    @app.exception_handler(LoginRejected)
    async def rejected(request: Request, exc: LoginRejected) -> Response:
        return await render_form(request, "sign-in.html", error="Invalid credentials.", status=401)

    @app.exception_handler(InvalidCredentials)
    async def invalid(request: Request, exc: InvalidCredentials) -> Response:
        return await render_form(
            request, "sign-up.html", error="Choose a valid username and a stronger password.", status=422
        )

    @app.exception_handler(UsernameTaken)
    async def conflict(request: Request, exc: UsernameTaken) -> Response:
        # Do not disclose username ownership through status, location or body.
        return sign_in_redirect()

    @app.exception_handler(RequestValidationError)
    async def validation(request: Request, exc: RequestValidationError) -> Response:
        return JSONResponse({"detail": "Invalid request"}, status_code=422)

    @app.exception_handler(SessionNotFound)
    async def missing(request: Request, exc: SessionNotFound) -> Response:
        return JSONResponse({"detail": "Session not found"}, status_code=404)

    @app.exception_handler(RateLimited)
    async def throttled(request: Request, exc: RateLimited) -> Response:
        return JSONResponse(
            {"detail": "Too many requests"}, status_code=429, headers={"Retry-After": str(exc.retry_after)}
        )
