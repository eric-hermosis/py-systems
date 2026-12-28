import builtins
from uuid import UUID

from authorization.public import Access
from organizations.server.ports.entries import Entry
from organizations.server.ports.invitations import Invitation
from organizations.server.ports.members import Member
from organizations.server.ports.organizations import Conflict, Denied, Organization, Organizations


class Workspace:
    def __init__(
        self, name: str, current: Member, members: list[Member], invitations: list[Invitation],
        activity: list[Entry], permissions: list[str], assignable: list[str], roles: dict[str, list[str]],
    ) -> None:
        self.name = name
        self.current = current
        self.members = members
        self.invitations = invitations
        self.activity = activity
        self.permissions = permissions
        self.assignable = assignable
        self.roles = roles


class Administration:
    def __init__(self, organizations: Organizations, access: Access) -> None:
        self._organizations = organizations
        self._access = access

    async def create(self, name: str, owner: UUID, display: str, email: str) -> UUID:
        """Trusted provisioning only. Public registration never grants membership."""
        organization = await self._organizations.create(name)
        await organization.members.add(owner, display, email.lower(), "Owner")
        await organization.entries.append(owner, display, "Created organization", name)
        await organization.save()
        return organization.id

    async def list(self, actor: UUID) -> builtins.list[tuple[UUID, str]]:
        return [(item.id, item.name) for item in await self._organizations.list(actor)]

    async def _authorize(
        self, actor: UUID, id: UUID, action: str, *, write: bool = True
    ) -> tuple[Organization, Member]:
        # Lock before resolving the actor. A waiting writer sees the latest role and status.
        organization = await self._organizations.read(id, write=write)
        if organization is None:
            raise Denied
        member = await organization.members.active(actor)
        if member is None or not self._access.allows(member.role, action):
            raise Denied
        return organization, member

    async def delegation(self, actor: UUID, id: UUID, scopes: frozenset[str]) -> tuple[UUID, str]:
        """Resolve live membership and check every requested operation under one shared lock."""
        organization = await self._organizations.read(id, write=False)
        if organization is None or not scopes:
            raise Denied
        member = await organization.members.active(actor)
        if member is None or not all(self._access.allows(member.role, scope) for scope in scopes):
            raise Denied
        return member.id, organization.name

    async def directory(self, actor: UUID, id: UUID, member_id: UUID) -> builtins.list[Member]:
        organization, member = await self._authorize(actor, id, "members.read", write=False)
        if member.id != member_id:
            raise Denied
        return [item for item in await organization.members.list() if item.status == "active"]

    async def activity(self, actor: UUID, id: UUID, member_id: UUID) -> builtins.list[Entry]:
        organization, member = await self._authorize(actor, id, "activity.read", write=False)
        if member.id != member_id:
            raise Denied
        return await organization.entries.list()

    async def workspace(self, actor: UUID, id: UUID) -> Workspace:
        organization, member = await self._authorize(actor, id, "members.read", write=False)
        roles = {role.name: sorted(role.permissions) for role in self._access.roles}
        permissions = roles[member.role]
        members = await organization.members.list()
        if "members.manage" not in permissions:
            members = [item for item in members if item.status == "active"]
        return Workspace(
            name=organization.name, current=member, members=members,
            invitations=await organization.invitations.list() if "invitations.manage" in permissions else [],
            activity=await organization.entries.list() if "activity.read" in permissions else [],
            permissions=permissions, assignable=self._access.assignable(member.role), roles=roles,
        )

    async def rename(self, actor: UUID, id: UUID, name: str) -> None:
        organization, member = await self._authorize(actor, id, "organization.edit")
        previous = organization.name
        await organization.rename(name)
        await organization.entries.append(actor, member.name, "Renamed organization", f"{previous} → {name}")
        await organization.save()

    async def invite(self, actor: UUID, id: UUID, name: str, email: str, role: str, days: int) -> str:
        """Return the invitation secret to the trusted delivery adapter only."""
        organization, member = await self._authorize(actor, id, "invitations.manage")
        if role not in self._access.assignable(member.role):
            raise Denied
        if days not in (1, 7, 14, 30):
            raise Conflict("Choose a valid invitation lifetime.")
        email = email.lower()
        if any(item.email == email and item.status != "removed" for item in await organization.members.list()):
            raise Conflict("This email already has a membership.")
        if any(item.email == email for item in await organization.invitations.list()):
            raise Conflict("There is already a pending invitation for this email.")
        code = await organization.invitations.create(name, email, role, days)
        await organization.entries.append(actor, member.name, f"Invited as {role}", email)
        await organization.save()
        return code

    async def revoke(self, actor: UUID, id: UUID, invitation_id: UUID) -> None:
        organization, member = await self._authorize(actor, id, "invitations.manage")
        invitations = await organization.invitations.list()
        target = next((item for item in invitations if item.id == invitation_id), None)
        if target is None:
            raise Conflict("This invitation is no longer pending.")
        if target.role not in self._access.assignable(member.role):
            raise Denied
        if not await organization.invitations.revoke(invitation_id):
            raise Conflict("This invitation has expired.")
        await organization.entries.append(actor, member.name, "Revoked invitation", target.email)
        await organization.save()

    async def accept(self, actor: UUID, code: str) -> UUID:
        organization = await self._organizations.invited(code)
        if organization is None:
            raise Conflict("This invitation is invalid or no longer available.")
        members = await organization.members.list()
        if any(item.account_id == actor and item.status != "removed" for item in members):
            raise Conflict("This account already has a membership here.")
        invitation = await organization.invitations.accept(code)
        if invitation is None:
            raise Conflict("This invitation is no longer available.")
        await organization.members.add(actor, invitation.name, invitation.email, invitation.role)
        await organization.entries.append(actor, invitation.name, "Accepted invitation", invitation.email)
        await organization.save()
        return organization.id

    async def change(
        self, actor: UUID, id: UUID, member_id: UUID, action: str, role: str | None = None
    ) -> None:
        organization, member = await self._authorize(actor, id, "members.manage")
        members = await organization.members.list()
        target = next((item for item in members if item.id == member_id), None)
        assignable = self._access.assignable(member.role)
        if target is None or target.id == member.id or target.role not in assignable:
            raise Denied
        if target.status == "removed":
            raise Conflict("This membership was removed. Send a new invitation instead.")
        match action:
            case "transfer":
                if not self._access.allows(member.role, "ownership.transfer"):
                    raise Denied
                if target.status != "active":
                    raise Conflict("Choose an active member.")
                await organization.transfer(member, target)
                summary = "Transferred ownership"
            case "role":
                if role is None or role not in assignable:
                    raise Denied
                summary = f"Changed role from {target.role} to {role}"
                await target.assign(role)
            case "suspend":
                await target.suspend()
                summary = "Suspended access"
            case "restore":
                await target.restore()
                summary = "Restored access"
            case "remove":
                await target.remove()
                summary = "Removed access"
            case _:
                raise Conflict("Unknown membership change.")
        await organization.entries.append(actor, member.name, summary, target.email)
        await organization.save()
