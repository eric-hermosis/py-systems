from collections.abc import AsyncIterator
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, Request

from authorization.public import Access
from authorization.server.adapters.roles import Roles
from organizations.server.adapters.deliveries import Deliveries as LocalDeliveries
from organizations.server.adapters.organizations import Organizations
from organizations.server.ports.deliveries import Deliveries
from organizations.server.services.administration import Administration
from server.controllers.dependencies import Bearer, CurrentSession, FormTokens
from server.controllers.forms import check_challenge


async def get_actor(current: CurrentSession) -> UUID:
    account, _ = current
    return account.id


async def check_write(request: Request, token: Bearer, challenges: FormTokens) -> None:
    if "authorization" in request.headers:
        raise HTTPException(401, "This endpoint requires a browser session")
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        await check_challenge(request, {}, challenges, "session:" + token)


async def get_administration(request: Request) -> AsyncIterator[Administration]:
    async with request.app.state.sessions() as session:
        yield Administration(Organizations(session), Access(Roles()))


async def get_deliveries(request: Request) -> Deliveries:
    return LocalDeliveries(request.app.state.inbox)


Mailbox = Annotated[Deliveries, Depends(get_deliveries)]
Actor = Annotated[UUID, Depends(get_actor)]
Admin = Annotated[Administration, Depends(get_administration, scope="function")]
