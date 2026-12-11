from typing import Annotated, Literal

from pydantic import Field, StringConstraints
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: Annotated[str, StringConstraints(pattern=r"^postgresql\+asyncpg://")]
    db_pool_size: Annotated[int, Field(ge=1)] = 10
    db_max_overflow: Annotated[int, Field(ge=0)] = 10
    db_pool_timeout_s: Annotated[int, Field(ge=1)] = 5
    db_lock_timeout_ms: Annotated[int, Field(ge=1)] = 3000
    db_statement_timeout_ms: Annotated[int, Field(ge=1)] = 10000
    generation_cost: Annotated[int, Field(gt=0)] = 10
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
