from sqlalchemy.exc import DBAPIError

# lock_not_available (lock_timeout), deadlock_detected, query_canceled (statement_timeout),
# serialization_failure
TRANSIENT_SQLSTATES = frozenset({"55P03", "40P01", "57014", "40001"})


def _candidates(exc: DBAPIError) -> tuple[object, ...]:
    # SQLAlchemy wraps asyncpg errors; the original asyncpg exception is the cause.
    return (exc.orig, getattr(exc.orig, "__cause__", None))


def sqlstate_of(exc: DBAPIError) -> str | None:
    for candidate in _candidates(exc):
        for attr in ("sqlstate", "pgcode"):
            value = getattr(candidate, attr, None)
            if isinstance(value, str):
                return value
    return None


def constraint_name_of(exc: DBAPIError) -> str | None:
    for candidate in _candidates(exc):
        value = getattr(candidate, "constraint_name", None)
        if isinstance(value, str):
            return value
    return None


def is_transient(exc: DBAPIError) -> bool:
    return sqlstate_of(exc) in TRANSIENT_SQLSTATES
