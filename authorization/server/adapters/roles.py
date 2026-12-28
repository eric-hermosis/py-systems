from authorization.server.ports import roles as ports


class Role:
    def __init__(self, name: str, *permissions: str) -> None:
        self.name = name
        self.permissions = frozenset(permissions)

    def allows(self, action: str) -> bool:
        return action in self.permissions


class Roles(ports.Roles):
    """Local, deliberately small policy. There are no editable grants or wildcard roles."""

    def list(self) -> tuple[ports.Role, ...]:
        read = "members.read"
        audit = "activity.read"
        manage = ("members.manage", "invitations.manage")
        return (
            Role("Owner", read, audit, *manage, "admins.manage", "organization.edit", "ownership.transfer"),
            Role("Admin", read, audit, *manage),
            Role("Member", read),
            Role("Auditor", read, audit),
        )
