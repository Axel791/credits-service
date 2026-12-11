import pytest
import pytest_asyncio

from tests.conftest import isolated_database

database_invariants = pytest_asyncio.fixture(autouse=True)(isolated_database)


@pytest.fixture
def require_generation_references() -> bool:
    # Standalone billing repository tests can charge arbitrary references.
    return False
