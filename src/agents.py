"""Stage 1: turn a natural-language question into a structured SQL query.

There are two generators. Both take a question and return a GeneratedQuery, so
the rest of the program does not care which one is in use.
"""

import anthropic
from pydantic import BaseModel, ValidationError

from src.database import SCHEMA

MODEL = "claude-opus-5-6"

SYSTEM_PROMPT = f"""You translate questions about an inventory into SQLite queries.

The database has these tables:
{SCHEMA}
Write a single SELECT statement that answers the question.
If these tables cannot answer the question, or the question asks to change data,
return an empty string for sql and say why in the explanation."""


class GeneratedQuery(BaseModel):
    """The structured output that every generator must return."""

    sql: str
    explanation: str


class UnanswerableQuestionError(Exception):
    """The generator worked, but has no query for this question."""


class GenerationError(Exception):
    """The generator itself failed, for example because of a network problem."""


# If the phrase appears in the question, the fake generator returns this SQL.
CANNED_QUERIES = {
    "low stock": (
        "SELECT name, quantity, reorder_level FROM inventory "
        "WHERE quantity <= reorder_level ORDER BY name"
    ),
    "total value": (
        "SELECT ROUND(SUM(quantity * unit_price), 2) AS total_value FROM inventory"
    ),
    "each category": (
        "SELECT category, SUM(quantity) AS units FROM inventory "
        "GROUP BY category ORDER BY category"
    ),
    # Unsafe on purpose, so you can watch the validation stage reject it.
    "delete": "DELETE FROM inventory",
}


def generate_sql_fake(question):
    """Look up a canned query. Free, instant, and the same every time."""
    for phrase, sql in CANNED_QUERIES.items():
        if phrase in question.lower():
            return GeneratedQuery(sql=sql, explanation=f"Canned query for '{phrase}'")
    raise UnanswerableQuestionError(
        "The fake generator only knows these phrases: " + ", ".join(CANNED_QUERIES)
    )


def generate_sql_claude(question):
    """Ask Claude for a query. Needs credentials and costs money."""
    try:
        client = anthropic.Anthropic()
        response = client.messages.parse(
            model=MODEL,
            max_tokens=16000,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": question}],
            output_format=GeneratedQuery,  # forces the reply into this shape
            output_config={"effort": "low"},  # simple task, so keep it quick
        )
    # The SDK raises TypeError when it finds no API key or login.
    except (anthropic.AnthropicError, ValidationError, TypeError) as error:
        raise GenerationError(f"Claude request failed: {error}") from error

    # Anything except "end_turn" means the reply was cut off or refused.
    if response.stop_reason != "end_turn" or response.parsed_output is None:
        raise GenerationError(f"Claude gave no usable reply: {response.stop_reason}")

    query = response.parsed_output
    if not query.sql.strip():
        raise UnanswerableQuestionError(query.explanation)
    return query
