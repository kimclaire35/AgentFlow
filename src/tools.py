"""Stages 2 and 3: check that a query is read-only, then run it.

LLM output is untrusted input. We never run it just because it looks right.
"""

import sqlite3
from contextlib import closing

from src.database import open_read_only

MAX_ROWS = 100

# Everything a query may do. Anything not listed here is refused.
ALLOWED_ACTIONS = {
    sqlite3.SQLITE_SELECT,  # use a SELECT statement
    sqlite3.SQLITE_READ,  # read a column
    sqlite3.SQLITE_FUNCTION,  # call a function such as SUM()
}


class InvalidQueryError(Exception):
    """The SQL is not read-only, or SQLite cannot run it."""


def allow_only_reads(action, *details):
    """SQLite calls this once for each thing a query wants to do."""
    if action in ALLOWED_ACTIONS:
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def validate_sql(sql, db_path):
    """Raise InvalidQueryError unless sql is one valid, read-only SELECT."""
    if not sql.strip().lower().startswith("select"):
        raise InvalidQueryError("Only SELECT statements are allowed")

    with closing(open_read_only(db_path)) as connection:
        connection.set_authorizer(allow_only_reads)
        try:
            # EXPLAIN makes SQLite check the query without running it. This also
            # catches typos, unknown columns, and two statements in one string.
            connection.execute("EXPLAIN " + sql)
        except sqlite3.Error as error:
            raise InvalidQueryError(f"Query rejected: {error}") from error


def execute_sql(sql, db_path):
    """Run a validated query and return at most MAX_ROWS rows as dictionaries."""
    with closing(open_read_only(db_path)) as connection:
        connection.row_factory = sqlite3.Row  # lets us use column names
        try:
            rows = connection.execute(sql).fetchmany(MAX_ROWS)
        except sqlite3.Error as error:
            raise InvalidQueryError(f"Query failed: {error}") from error
    return [dict(row) for row in rows]
