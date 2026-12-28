from pydantic import Field
from pydantic_settings import BaseSettings


class Schema(BaseSettings):
    organizations_schema: str = Field("organizations_schema", pattern=r"^[a-z][a-z0-9_]{0,62}$")


SCHEMA = Schema().organizations_schema
