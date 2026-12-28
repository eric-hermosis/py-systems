from authorization.server.ports.roles import Role, Roles


class Access:
    """Evaluate a trusted membership snapshot. The caller resolves its resource scope."""

    def __init__(self, roles: Roles) -> None:
        self.roles: tuple[Role, ...] = roles.list()

    def allows(self, role: str, action: str) -> bool:
        return any(item.name == role and item.allows(action) for item in self.roles)

    def assignable(self, role: str) -> list[str]:
        if not self.allows(role, "members.manage"):
            return []
        return [
            item.name for item in self.roles
            if item.name != "Owner" and (item.name != "Admin" or self.allows(role, "admins.manage"))
        ]
