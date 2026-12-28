from authorization.server.ports import clients as client_ports
from authorization.server.settings import Registration


class Client:
    def __init__(self, registration: Registration) -> None:
        self.id: str = registration.id
        self.name: str = registration.name
        self.redirect_uri: str = registration.redirect_uri
        self.scopes: frozenset[str] = registration.scopes
        self.refreshable: bool = registration.refreshable


class Clients(client_ports.Clients):
    def __init__(self, registrations: tuple[Registration, ...]) -> None:
        self._clients: dict[str, Registration] = {client.id: client for client in registrations}

    def read(self, id: str) -> client_ports.Client | None:
        registration = self._clients.get(id)
        if registration is None:
            return None
        return Client(registration)
