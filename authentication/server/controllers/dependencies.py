from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, HTTPException, Request

from server.adapters.accounts import Accounts as PostgresAccounts
from server.ports.accounts import Account, Accounts
from server.ports.challenges import Challenges
from server.ports.limits import Action, Limits
from server.ports.sessions import Session
from server.services.authentication import Authentication
from server.services.registration import Registration
from server.settings import API


async def get_accounts(request: Request) -> AsyncIterator[Accounts]:
    state = request.app.state
    # Closing rolls back unfinished work. Only account.save() commits it.
    async with state.sessions() as session:
        yield PostgresAccounts(state.settings.cryptography, session)


async def get_limits(request: Request) -> Limits:
    return request.app.state.limits


async def get_challenges(request: Request) -> Challenges:
    return request.app.state.challenges


Repository = Annotated[Accounts, Depends(get_accounts, scope="function")]
AttemptLimits = Annotated[Limits, Depends(get_limits)]
FormTokens = Annotated[Challenges, Depends(get_challenges)]


async def get_authentication(accounts: Repository, limits: AttemptLimits) -> Authentication:
    return Authentication(accounts, limits=limits)


async def get_registration(request: Request, accounts: Repository, limits: AttemptLimits) -> Registration:
    return Registration(accounts, limits=limits, blocklist=request.app.state.blocklist)


AuthenticationService = Annotated[Authentication, Depends(get_authentication)]
RegistrationService = Annotated[Registration, Depends(get_registration)]


async def check_client(request: Request, limits: AttemptLimits) -> None:
    # Only the ASGI server, configured with trusted proxy addresses, resolves the peer.
    if request.client is None:
        raise HTTPException(400, "Missing client address")
    await limits.check(Action.CLIENT, request.client.host)


async def get_token(request: Request) -> str:
    # Resuming a session refreshes its idle deadline, even on the account page.
    if request.headers.getlist("sec-fetch-site") not in ([], ["same-origin"], ["none"]):
        raise HTTPException(403, "Cross-origin session access")
    token = request.cookies.get(API.session_cookie)
    if not token or len(token) != 64 or not token.isascii():
        raise HTTPException(401, "Authentication required")
    return token


Bearer = Annotated[str, Depends(get_token)]


async def get_current_session(authentication: AuthenticationService, token: Bearer) -> tuple[Account, Session]:
    resumed = await authentication.resume(token)
    if resumed is None:
        raise HTTPException(401, "Authentication required")
    return resumed


CurrentSession = Annotated[tuple[Account, Session], Depends(get_current_session)]
