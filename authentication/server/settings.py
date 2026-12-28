from pathlib import Path
from typing import ClassVar, Self

from pydantic import AliasChoices, Field, FilePath, HttpUrl, SecretBytes, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL

SERVER = Path(__file__).resolve().parent


class Environment(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=SERVER.parent / ".env",
        extra="ignore",
        hide_input_in_errors=True,
        populate_by_name=True,
    )


class Schema(Environment):
    # SQLAlchemy binds the table and function names once per process.
    authentication_schema: str = Field("authentication_schema", pattern=r"^[a-z][a-z0-9_]{0,62}$")


SCHEMA = Schema().authentication_schema


class Cryptography(Environment):
    username_hmac_key: SecretBytes = Field(min_length=32)
    email_hmac_key: SecretBytes = Field(min_length=32)
    phone_hmac_key: SecretBytes = Field(min_length=32)
    code_hmac_key: SecretBytes = Field(min_length=32)

    model_config = SettingsConfigDict(env_prefix="AUTH_")

    @model_validator(mode="after")
    def separate_keys(self) -> Self:
        keys = (self.username_hmac_key, self.email_hmac_key, self.phone_hmac_key, self.code_hmac_key)
        if len(set(keys)) != len(keys):
            raise ValueError("Username, email, phone and code HMAC keys must be different")
        return self


class Database(Environment):
    driver: str = "postgresql+asyncpg"
    host: str = "localhost"
    port: int = Field(5432, ge=1, le=65535)
    account: str = Field(validation_alias=AliasChoices("DATABASE_ACCOUNT", "DATABASE_USER"))
    name: str
    password: SecretStr

    model_config = SettingsConfigDict(env_prefix="DATABASE_")

    @property
    def url(self) -> URL:
        return URL.create(
            self.driver,
            username=self.account,
            password=self.password.get_secret_value(),
            host=self.host,
            port=self.port,
            database=self.name,
        )


class API(Environment):
    origin: HttpUrl = "https://localhost:8000"
    max_body_bytes: int = Field(16384, ge=1024, le=65536)
    pre_session_seconds: int = Field(600, ge=60, le=1800)
    password_workers: int = Field(4, ge=1, le=32)
    max_login_password_chars: int = Field(1024, ge=72, le=4096)
    session_cookie: ClassVar[str] = "__Host-session"
    pre_session_cookie: ClassVar[str] = "__Host-pre"

    model_config = SettingsConfigDict(env_prefix="API_")

    @model_validator(mode="after")
    def secure_origin(self) -> Self:
        url = self.origin
        if (
            url.scheme != "https" or url.username or url.password or url.path != "/"
            or url.query is not None or url.fragment is not None
        ):
            raise ValueError("API_ORIGIN must be an HTTPS origin without credentials, path or query")
        return self

    @property
    def public_origin(self) -> str:
        return str(self.origin).removesuffix("/")


class RateLimits(Environment):
    window_seconds: int = Field(60, ge=1, le=3600)
    client: int = Field(60, ge=1)
    login: int = Field(10, ge=1)
    registration: int = Field(5, ge=1)

    model_config = SettingsConfigDict(env_prefix="LIMITS_")


class Settings(Environment):
    model_config = SettingsConfigDict(env_prefix="AUTHENTICATION_")

    password_blocklist: FilePath | None = None
    database: Database = Field(default_factory=Database)
    api: API = Field(default_factory=API)
    cryptography: Cryptography = Field(default_factory=Cryptography)
    limits: RateLimits = Field(default_factory=RateLimits)
