"""Tests for the validation and execution stages."""

import sqlite3

import pytest

from src.database import open_read_only
from src.tools import MAX_ROWS, InvalidQueryError, execute_sql, validate_sql


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT name FROM inventory",
        "  select COUNT(*) from inventory;",
        # A simple search for the word "drop" would wrongly reject this one.
        "SELECT quantity FROM inventory WHERE name = 'Drop Cloth'",
        "WITH east AS (SELECT * FROM inventory WHERE warehouse = 'East') "
        "SELECT COUNT(*) FROM east",
    ],
)
def test_read_only_queries_are_accepted(sql, db_path):
    validate_sql(sql, db_path)  # passes if no error is raised


@pytest.mark.parametrize(
    "sql",
    [
        "",
        "DELETE FROM inventory",
        "UPDATE inventory SET quantity = 0",
        "DROP TABLE inventory",
        "WITH x AS (SELECT 1) DELETE FROM inventory",
        "PRAGMA user_version = 5",
        "SELECT 1; DROP TABLE inventory",  # two statements
        "SELECT missing_column FROM inventory",
        "SELECT FROM WHERE",  # broken syntax
        # Would loop forever if we ran it.
        "SELECT * FROM (WITH RECURSIVE n(x) AS "
        "(SELECT 1 UNION ALL SELECT x + 1 FROM n) SELECT x FROM n)",
    ],
)
def test_invalid_queries_are_rejected(sql, db_path):
    with pytest.raises(InvalidQueryError):
        validate_sql(sql, db_path)


def test_connection_refuses_writes_even_without_validation(db_path):
    connection = open_read_only(db_path)
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        connection.execute("DELETE FROM inventory")
    connection.close()


def test_results_are_limited(db_path):
    # 10 items x 10 items x 10 items = 1000 rows without the limit
    rows = execute_sql("SELECT a.id FROM inventory a, inventory b, inventory c", db_path)
    assert len(rows) == MAX_ROWS


def test_slow_query_is_stopped(db_path):
    # Joining sales to itself five times makes 120 ** 5 combinations.
    slow = "SELECT COUNT(*) FROM sales a, sales b, sales c, sales d, sales e"
    with pytest.raises(InvalidQueryError, match="interrupted"):
        execute_sql(slow, db_path, max_seconds=0.1)
