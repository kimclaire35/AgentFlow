"""Runs the workflow stages in order: generate, validate, execute."""

from src.tools import execute_sql, validate_sql


def run_workflow(question, generate_sql, db_path):
    """Answer one question, one stage at a time.

    generate_sql is a function, passed in so that tests can supply their own.
    If a stage raises an error, the later stages never run.
    """
    query = generate_sql(question)
    validate_sql(query.sql, db_path)
    rows = execute_sql(query.sql, db_path)
    return {
        "question": question,
        "sql": query.sql,
        "explanation": query.explanation,
        "rows": rows,
    }
