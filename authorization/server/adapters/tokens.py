from time import time
from uuid import UUID, uuid4

from joserfc import jwt
from joserfc.errors import JoseError
from joserfc.jwk import RSAKey

from authorization.server.ports import tokens as token_ports
from authorization.server.ports.clients import SCOPES
from authorization.server.ports.tokens import Claims, InvalidToken


class Tokens(token_ports.Tokens):
    """Single issuer, audience and pinned signing algorithm for this deployment."""

    def __init__(self, *, issuer: str, audience: str, private_key: bytes) -> None:
        self._private = RSAKey.import_key(private_key)
        if not self._private.is_private or self._private.public_key.key_size < 2048:
            raise ValueError("Expected an RSA private key of at least 2048 bits")
        self._public = RSAKey.import_key(self._private.public_key)
        self._header = {"alg": "RS256", "typ": "at+jwt", "kid": self._public.thumbprint()}
        self.issuer: str = issuer
        self.audience: str = audience
        self._registry = jwt.JWTClaimsRegistry(
            iss={"essential": True, "value": issuer}, aud={"essential": True, "value": audience},
            exp={"essential": True}, iat={"essential": True}, sub={"essential": True},
            jti={"essential": True}, client_id={"essential": True}, scope={"essential": True},
            grant_id={"essential": True}, organization_id={"essential": True},
        )

    def public_key(self) -> dict[str, str]:
        return self._public.as_dict(kid=self._header["kid"], alg="RS256", use="sig")

    def issue(self, claims: Claims, *, issued_at: int, expires_at: int) -> str:
        payload = {
            "iss": self.issuer, "aud": self.audience, "sub": str(claims.subject),
            "iat": issued_at, "exp": expires_at, "jti": str(uuid4()), "client_id": claims.client_id,
            "scope": " ".join(sorted(claims.scopes)), "organization_id": str(claims.organization_id),
            "grant_id": str(claims.grant_id),
        }
        return jwt.encode(self._header, payload, self._private, algorithms=["RS256"])

    def verify(self, token: str) -> Claims:
        if len(token) > 4096 or not token.isascii():
            raise InvalidToken
        try:
            decoded = jwt.decode(token, self._public, algorithms=["RS256"])
            data = decoded.claims
            if decoded.header != self._header or not isinstance(data, dict):
                raise InvalidToken
            self._registry.validate(data)
            if (
                data["aud"] != self.audience or type(data["exp"]) is not int
                or type(data["iat"]) is not int or data["exp"] <= time()
                or not 0 < data["exp"] - data["iat"] <= 300
                or not isinstance(data["client_id"], str) or not isinstance(data["scope"], str)
            ):
                raise InvalidToken
            UUID(data["jti"])
            scopes = frozenset(data["scope"].split(" "))
            if not scopes or not scopes <= SCOPES.keys():
                raise InvalidToken
            return Claims(
                grant_id=UUID(data["grant_id"]), subject=UUID(data["sub"]),
                organization_id=UUID(data["organization_id"]), client_id=data["client_id"], scopes=scopes,
            )
        except (JoseError, ValueError, TypeError, AttributeError, KeyError, RecursionError):
            raise InvalidToken from None
