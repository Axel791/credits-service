import pytest_asyncio

from tests.conftest import isolated_database

database_invariants = pytest_asyncio.fixture(autouse=True)(isolated_database)
