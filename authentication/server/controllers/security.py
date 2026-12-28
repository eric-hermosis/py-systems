import logging
from collections.abc import Awaitable, Callable
from time import monotonic
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import Request, Response
from fastapi.responses import JSONResponse

from server.settings import API

logger = logging.getLogger(__name__)


def _same_origin(request: Request, origin: str) -> bool:
    headers = request.headers
    if headers.getlist("sec-fetch-site") not in ([], ["same-origin"]):
        return False
    if "origin" in headers:
        return headers.getlist("origin") == [origin]

    referers = headers.getlist("referer")
    if len(referers) != 1:
        return False
    try:
        url = urlsplit(referers[0])
    except ValueError:
        return False
    return f"{url.scheme}://{url.netloc}" == origin


def _reject(request: Request, api: API) -> int | None:
    if request.scope["scheme"] != "https":
        return 400
    if request.headers.getlist("host") != [api.public_origin.removeprefix("https://")]:
        return 400
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return None
    # A composed application may register POST endpoints for non-browser clients.
    # Never relax browser checks for a request carrying cookies or browser origin signals.
    machine_request = (
        request.method == "POST"
        and request.scope["path"] in getattr(request.app.state, "machine_posts", ())
        and not any(name in request.headers for name in ("cookie", "origin", "referer", "sec-fetch-site"))
    )
    if not machine_request and not _same_origin(request, api.public_origin):
        return 403
    lengths = request.headers.getlist("content-length")
    if lengths:
        if len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdigit():
            return 400
        if len(lengths[0]) > 10 or int(lengths[0]) > api.max_body_bytes:
            return 413
    if "content-encoding" in request.headers:
        return 415
    return None


async def secure_requests(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    started = monotonic()
    request_id = uuid4().hex
    try:
        denied = _reject(request, request.app.state.settings.api)
        if denied:
            response = JSONResponse({"detail": "Request rejected"}, status_code=denied)
        else:
            response = await call_next(request)
    except Exception as error:
        # Do not forward SQL arguments, submitted credentials or validation inputs.
        logger.error("Request %s failed (%s)", request_id, type(error).__name__)
        response = JSONResponse({"detail": "Internal server error"}, status_code=500)

    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'none'; style-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'",
    )
    response.headers.update({
        "X-Request-ID": request_id,
        "Cache-Control": "no-store",
        "Referrer-Policy": "same-origin",
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Cross-Origin-Opener-Policy": "same-origin",
        "Cross-Origin-Resource-Policy": "same-origin",
        "Cross-Origin-Embedder-Policy": "require-corp",
        "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    })
    if request.scope["scheme"] == "https":
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    for header in ("Origin", "Sec-Fetch-Site", "Accept"):
        response.headers.add_vary_header(header)
    if request.method in {"POST", "DELETE"} or response.status_code >= 400:
        # Only log the route's declared name, never paths, query strings or submitted values.
        operation = getattr(request.scope.get("route"), "name", "unmatched")
        logger.log(
            logging.WARNING if response.status_code >= 400 else logging.INFO,
            "request=%s operation=%s status=%d elapsed_ms=%.1f",
            request_id, operation, response.status_code, (monotonic() - started) * 1000,
        )
    return response
