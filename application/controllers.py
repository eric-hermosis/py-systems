from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from application.dependencies import Actor, Admin, Mailbox, check_write
from application.http import BoundedRoute

router = APIRouter(prefix="/api", route_class=BoundedRoute, dependencies=[Depends(check_write)])

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Rename(Payload):
    name: Name


class Invite(Payload):
    name: Name
    email: str = Field(max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
    role: str
    days: Literal[1, 7, 14, 30] = 7


class Accept(Payload):
    code: str = Field(min_length=1, max_length=128)


class Change(Payload):
    action: Literal["suspend", "restore", "remove", "transfer", "role"]
    role: str | None = None


class Summary(BaseModel):
    id: UUID
    name: str


class Member(BaseModel):
    id: UUID
    name: str
    email: str
    role: str
    status: Literal["active", "suspended", "removed"]
    joined_at: datetime


class Invitation(Summary):
    email: str
    role: str
    expires_at: datetime


class Activity(BaseModel):
    actor: str
    action: str
    subject: str
    created_at: datetime


class Workspace(BaseModel):
    name: str
    current: Member
    members: list[Member]
    invitations: list[Invitation]
    activity: list[Activity]
    permissions: list[str]
    assignable: list[str]
    roles: dict[str, list[str]]


@router.get("/organizations", operation_id="organizations")
async def organizations(actor: Actor, admin: Admin) -> list[Summary]:
    return [Summary(id=id, name=name) for id, name in await admin.list(actor)]


@router.get("/organizations/{id}", operation_id="workspace")
async def workspace(actor: Actor, admin: Admin, id: UUID) -> Workspace:
    data = await admin.workspace(actor, id)
    return Workspace.model_validate(data, from_attributes=True)


@router.post("/organizations/{id}", operation_id="rename", status_code=204)
async def rename(actor: Actor, admin: Admin, id: UUID, values: Rename) -> None:
    await admin.rename(actor, id, values.name)


@router.post("/organizations/{id}/invitations", operation_id="invite", status_code=204)
async def invite(mailbox: Mailbox, actor: Actor, admin: Admin, id: UUID, values: Invite) -> None:
    code = await admin.invite(actor, id, values.name, values.email, values.role, values.days)
    try:
        await mailbox.send(values.email, code)
    except OSError:
        raise HTTPException(503, "Invitation saved but delivery failed. Revoke it before trying again.") from None


@router.delete("/organizations/{id}/invitations/{invitation_id}", operation_id="revokeInvitation", status_code=204)
async def revoke(actor: Actor, admin: Admin, id: UUID, invitation_id: UUID) -> None:
    await admin.revoke(actor, id, invitation_id)


@router.post("/invitations/accept", operation_id="accept")
async def accept(actor: Actor, admin: Admin, values: Accept) -> UUID:
    return await admin.accept(actor, values.code)


@router.post("/organizations/{id}/members/{member_id}", operation_id="changeMember", status_code=204)
async def change(actor: Actor, admin: Admin, id: UUID, member_id: UUID, values: Change) -> None:
    await admin.change(actor, id, member_id, values.action, values.role)
