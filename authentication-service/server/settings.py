from dotenv import load_dotenv 
from pydantic import SecretStr
from pydantic import Field
from pydantic import SecretStr, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

load_dotenv()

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