from inspect import signature
from time import time
from uuid import uuid4

import pytest
from joserfc import jwt
from joserfc.jwk import RSAKey
from pydantic import ValidationError

from authorization.server.adapters import clients, grants, tokens
from authorization.server.ports.clients import Clients
from authorization.server.ports.grants import Grant, Grants
from authorization.server.ports.tokens import Claims, InvalidToken, Tokens
from authorization.server.settings import Registration


@pytest.mark.parametrize("port,adapter", [(Clients, clients.Clients), (Grants, grants.Grants), (Tokens, tokens.Tokens)])
def test_port_signatures(port: type, adapter: type) -> None:
    for method in port.__abstractmethods__:
        assert signature(getattr(port, method)) == signature(getattr(adapter, method))


def test_root_signature() -> None:
    for name in ("redeem", "rotate", "revoke", "save"):
        assert signature(getattr(Grant, name)) == signature(getattr(grants.Grant, name))


@pytest.mark.parametrize("uri", [
    "http://client.example/cb", "https://*.example/cb", "https://client.example/cb#token",
    "https://user@client.example/cb", "https://client.example/cb?next=evil",
])
def test_registration(uri: str) -> None:
    with pytest.raises(ValidationError):
        Registration(id="test", name="Test", redirect_uri=uri, scopes=frozenset({"members.read"}))


def test_token_profile() -> None:
    private = RSAKey.generate_key()
    service: Tokens = tokens.Tokens(
        issuer="https://server.example", audience="directory", private_key=private.as_bytes(private=True),
    )
    now = int(time())
    claims = Claims(uuid4(), uuid4(), uuid4(), "reports", frozenset({"members.read"}))
    token = service.issue(claims, issued_at=now, expires_at=now + 100)
    assert service.verify(token) == claims
    decoded = jwt.decode(token, private, algorithms=["RS256"])
    for key in ("exp", "sub", "iss", "aud", "jti", "iat", "scope", "client_id", "grant_id", "organization_id"):
        payload = decoded.claims.copy()
        del payload[key]
        with pytest.raises(InvalidToken):
            service.verify(jwt.encode(decoded.header, payload, private))
    for change in (
        {"iss": "https://other.example"}, {"aud": "other"}, {"iat": now + 60},
        {"exp": now - 1, "iat": now - 100}, {"scope": "admins.manage"}, {"sub": "unknown"},
        {"scope": ["members.read"]}, {"exp": now + 600},
    ):
        with pytest.raises(InvalidToken):
            service.verify(jwt.encode(decoded.header, {**decoded.claims, **change}, private))
    for header in ({"typ": "JWT"}, {"kid": "unknown"}, {"alg": "RS512"}):
        with pytest.raises(InvalidToken):
            service.verify(jwt.encode({**decoded.header, **header}, decoded.claims, private, algorithms=["RS256", "RS512"]))
    other = RSAKey.generate_key()
    for invalid in ("malformed", "a.b.c", jwt.encode(decoded.header, decoded.claims, other)):
        with pytest.raises(InvalidToken):
            service.verify(invalid)
