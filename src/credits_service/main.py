from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from credits_service.bootstrap.dependencies import get_session
from credits_service.bootstrap.logging import configure_logging
from credits_service.bootstrap.settings import Settings
from credits_service.shared_kernel.infrastructure.db import create_engine, create_session_factory
from credits_service.shared_kernel.presentation.errors import register_exception_handlers
from credits_service.shared_kernel.presentation.health import build_health_router


def create_app(settings: Settings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        resolved = settings or Settings()
        configure_logging(resolved.log_level)
        engine = create_engine(
            url=resolved.database_url,
            pool_size=resolved.db_pool_size,
            max_overflow=resolved.db_max_overflow,
            pool_timeout_s=resolved.db_pool_timeout_s,
            lock_timeout_ms=resolved.db_lock_timeout_ms,
            statement_timeout_ms=resolved.db_statement_timeout_ms,
        )
        app.state.settings = resolved
        app.state.session_factory = create_session_factory(engine)
        try:
            yield
        finally:
            await engine.dispose()

    app = FastAPI(title="credits-service", version="0.1.0", lifespan=lifespan)
    register_exception_handlers(app, status_by_code={})
    app.include_router(build_health_router(get_session))
    return app


app = create_app()
