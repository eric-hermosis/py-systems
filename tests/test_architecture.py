import ast
from graphlib import CycleError
from inspect import signature
from pathlib import Path

import pytest

from application.graph import DEPENDENCIES, build_order
from authorization.server.adapters import roles
from authorization.server.ports.roles import Roles
from organizations.server.adapters import deliveries, entries, invitations, members, organizations
from organizations.server.ports.deliveries import Deliveries
from organizations.server.ports.entries import Entries
from organizations.server.ports.invitations import Invitations
from organizations.server.ports.members import Members
from organizations.server.ports.organizations import Organizations

ROOT = Path(__file__).resolve().parents[1]


def test_public_dependencies() -> None:
    discovered = {folder.parent.name for folder in ROOT.glob("*/server") if folder.is_dir()}
    assert set(DEPENDENCIES) == discovered
    for service, dependencies in DEPENDENCIES.items():
        for path in (ROOT / service / "server").rglob("*.py"):
            tree = ast.parse(path.read_text())
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    imports = [node.module or ""]
                elif isinstance(node, ast.Import):
                    imports = [entry.name for entry in node.names]
                else:
                    continue
                for module in imports:
                    name = module.partition(".")[0]
                    if name == "server":
                        name = "authentication"
                    assert name != "application", path
                    if name in discovered and name != service:
                        assert name in dependencies and module == f"{name}.public", (path, module)
                    if path.parent.name in {"ports", "services"}:
                        assert name not in {"fastapi", "sqlalchemy"}, path


def test_graph() -> None:
    order = build_order(DEPENDENCIES)
    assert order.index("authorization") < order.index("organizations")
    with pytest.raises(ValueError):
        build_order({"test": {"missing"}})
    with pytest.raises(CycleError):
        build_order({"a": {"b"}, "b": {"c"}, "c": {"a"}})
    with pytest.raises(CycleError):
        build_order({"a": {"a"}})


@pytest.mark.parametrize("port,adapter", [
    (Organizations, organizations.Organizations),
    (Members, members.Members),
    (Invitations, invitations.Invitations),
    (Entries, entries.Entries),
    (Deliveries, deliveries.Deliveries),
    (Roles, roles.Roles),
])
def test_port_signatures(port: type, adapter: type) -> None:
    for method in port.__abstractmethods__:
        assert signature(getattr(port, method)) == signature(getattr(adapter, method))
