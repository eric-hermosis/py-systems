from collections.abc import Awaitable, Callable

from fastapi import Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.routing import APIRoute
from starlette.types import Message, Receive, Scope, Send

from organizations.server.ports.organizations import Conflict


async def redirect_loopback(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Uvicorn advertises the bind address. Keep all demo cookies on localhost."""
    origin = request.app.state.settings.api.origin
    if (
        origin.host == "localhost"
        and request.scope["scheme"] == "https"
        and request.method in {"GET", "HEAD"}
        and request.headers.getlist("host") == [f"127.0.0.1:{origin.port}"]
        and (request.url.path in {"/", "/sign-in", "/sign-up", "/account", "/app"}
             or request.url.path.startswith("/app/"))
    ):
        return RedirectResponse(
            request.url.replace(hostname="localhost"), status_code=307,
            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
        )
    return await call_next(request)


def problem(status: int, kind: str, detail: str) -> JSONResponse:
    return JSONResponse(
        {"type": f"/problems/{kind}", "status": status, "detail": detail},
        status_code=status, media_type="application/problem+json",
    )


async def denied(request: Request, exc: Exception) -> Response:
    return problem(403, "denied", "You do not have access to this operation.")


async def conflict(request: Request, exc: Exception) -> Response:
    return problem(409, "conflict", str(exc) if isinstance(exc, Conflict) else "Change rejected.")


class BoundedRoute(APIRoute):
    """Bound streamed JSON before FastAPI reads or validates the payload."""

    async def handle(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["method"] != "POST":
            await super().handle(scope, receive, send)
            return

        request = Request(scope, receive)
        if request.headers.get("content-type", "").partition(";")[0].strip().lower() != "application/json":
            await problem(415, "media-type", "Expected JSON.")(scope, receive, send)
            return

        limit = request.app.state.settings.api.max_body_bytes
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > limit:
                await problem(413, "size", "Request too large.")(scope, receive, send)
                return
            body.extend(chunk)

        async def replay() -> Message:
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        await super().handle(scope, replay, send)
