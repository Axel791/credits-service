from typing import ClassVar


class DomainError(Exception):
    """Business error. `code` is part of the API contract, HTTP status is chosen by presentation."""

    code: ClassVar[str] = "DOMAIN_ERROR"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message
