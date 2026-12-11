from collections.abc import Hashable

from pydantic import BaseModel, ConfigDict


class Entity(BaseModel):
    model_config = ConfigDict(validate_assignment=True, extra="forbid")

    @property
    def identity(self) -> Hashable:
        raise NotImplementedError

    # Entities are equal by identity, not by all fields as Pydantic compares models.
    def __eq__(self, other: object) -> bool:
        return (
            type(self) is type(other)
            and isinstance(other, Entity)
            and other.identity == self.identity
        )

    def __hash__(self) -> int:
        return hash(self.identity)


class AggregateRoot(Entity):
    """Consistency boundary: changed only through its methods, saved as a whole."""


class ValueObject(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
