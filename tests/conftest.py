"""Shared test setup. pytest loads this file automatically."""

import pytest

from src.database import create_database


@pytest.fixture
def db_path(tmp_path):
    """Give each test its own new database in a temporary folder."""
    path = tmp_path / "test.db"
    create_database(path)
    return path
