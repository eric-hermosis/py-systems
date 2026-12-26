from dotenv import load_dotenv
from pydantic import Field, SecretBytes, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

load_dotenv()


class Cryptography(BaseSettings):
    username_hmac_key: SecretBytes = Field(min_length=32)
    email_hmac_key: SecretBytes    = Field(min_length=32)
    phone_hmac_key: SecretBytes    = Field(min_length=32)
    code_hmac_key: SecretBytes     = Field(min_length=32)

    model_config = SettingsConfigDict(env_prefix="AUTH_", hide_input_in_errors=True)

    @model_validator(mode="after")
    def separate_keys(self) -> "Cryptography":
        keys = (self.username_hmac_key, self.email_hmac_key, self.phone_hmac_key, self.code_hmac_key)
        if len(set(keys)) != len(keys):
            raise ValueError("Username, email, phone and code HMAC keys must be different")
        return self


class Database(BaseSettings):
    driver: str = Field(...)
    host: str   = Field("localhost")
    port: int   = Field(5432)
    account: str   = Field(...)
    name: str   = Field(...)
    password: SecretStr = Field(...)

    model_config = SettingsConfigDict(env_prefix='DATABASE_')

    @property
    def uri(self) -> SecretStr: 
        return SecretStr(f"{self.driver}://{self.account}:{self.password.get_secret_value()}"f"@{self.host}:{self.port}/{self.name}")

class API(BaseSettings):
    host: str = Field("localhost", description="API host")
    port: int = Field(8000, description="API port")

    model_config = SettingsConfigDict(env_prefix='API_')

class Settings(BaseSettings):
    database: Database = Field(default_factory=Database) 
    api: API           = Field(default_factory=API)
