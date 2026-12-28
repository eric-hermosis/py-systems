from typing import Self
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, FilePath, HttpUrl, TypeAdapter, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from authorization.server.ports.clients import SCOPES


class Schema(BaseSettings):
    authorization_schema: str = Field("authorization_schema", pattern=r"^[a-z][a-z0-9_]{0,62}$")


SCHEMA = Schema().authorization_schema


class Registration(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(pattern=r"^[A-Za-z0-9._~-]{1,128}$")
    name: str = Field(min_length=1, max_length=100)
    redirect_uri: str = Field(max_length=2048, pattern=r"^https://[!-~]+$")
    scopes: frozenset[str] = Field(min_length=1)
    refreshable: bool = False

    @model_validator(mode="after")
    def check_registration(self) -> Self:
        url = urlsplit(self.redirect_uri)
        TypeAdapter(HttpUrl).validate_python(self.redirect_uri)
        if (
            not url.hostname or url.username is not None
            or any(c in self.redirect_uri for c in "?#*\\")
        ):
            raise ValueError("Register an exact HTTPS callback without credentials, query or fragment")
        if not self.scopes <= SCOPES.keys():
            raise ValueError("Unknown client scope")
        return self


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AUTHORIZATION_", extra="forbid")

    signing_key: FilePath | None = None
    clients: tuple[Registration, ...] = ()

    @model_validator(mode="after")
    def check_clients(self) -> Self:
        if self.clients and self.signing_key is None:
            raise ValueError("Configure AUTHORIZATION_SIGNING_KEY before enabling clients")
        if len({client.id for client in self.clients}) != len(self.clients):
            raise ValueError("Duplicate client ID")
        return self
