from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

from credits_service.shared_kernel.domain.types import PositiveCredits


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
    )

    database_url: SecretStr = Field(exclude=True, repr=False)
    db_pool_size: Annotated[int, Field(ge=1)] = 10
    db_max_overflow: Annotated[int, Field(ge=0)] = 10
    db_pool_timeout_s: Annotated[int, Field(ge=1)] = 5
    db_lock_timeout_ms: Annotated[int, Field(ge=1)] = 3000
    db_statement_timeout_ms: Annotated[int, Field(ge=1)] = 10000
    generation_cost: PositiveCredits = 10
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    @model_validator(mode="before")
    @classmethod
    def protect_validation_input(cls, data: object) -> object:
        # Pydantic's structured validation errors retain the original field input.
        if not isinstance(data, dict):
            return data
        fields = {key: value for key, value in data.items() if key in cls.model_fields}
        if isinstance(url := fields.get("database_url"), str):
            fields["database_url"] = SecretStr(url)
        return fields

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: SecretStr) -> SecretStr:
        try:
            driver = make_url(value.get_secret_value()).drivername
        except (ArgumentError, ValueError):
            raise ValueError("DATABASE_URL must be a valid postgresql+asyncpg URL") from None
        if driver != "postgresql+asyncpg":
            raise ValueError("DATABASE_URL must use postgresql+asyncpg")
        return value
