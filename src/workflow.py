"""The agent workflow shared by all three architectures.

One request passes through three stages, always in this order:

    plan (LLM)  ->  query (SQL)  ->  answer (LLM)

The architectures in scheduler.py only decide WHEN each stage runs.
"""

import asyncio
import time
from dataclasses import dataclass, field
from pathlib import Path

from src.cache import Cache
from src.database import load_schema
from src.llm import Answer, ClaudeLLM, MockLLM
from src.tools import execute_sql, validate_sql


@dataclass
class Context:
    """What every request in a run shares."""

    llm: ClaudeLLM | MockLLM
    db_path: Path
    cache: Cache = field(default_factory=lambda: Cache(enabled=False))
    stage_timeout: float = 60
    sql_delay: float = 0  # pretend each database call takes this much longer


@dataclass
class Request:
    """Everything about one request. Requests never share this object."""

    question: str
    arrived_at: float = field(default_factory=time.perf_counter)
    queries: list[str] = field(default_factory=list)
    results: list[dict] = field(default_factory=list)
    answer: Answer | None = None
    error: str | None = None

    # Measurements
    ready_at: float = 0  # when the request became ready for its next stage
    wait_seconds: dict[str, float] = field(default_factory=dict)
    stage_seconds: dict[str, float] = field(default_factory=dict)
    llm_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0

    def __post_init__(self):
        self.ready_at = self.arrived_at

    @property
    def latency(self):
        """Seconds from arrival to the end of the last stage that ran."""
        return self.ready_at - self.arrived_at


async def call_database(context, function, *args):
    """Run a blocking database function in a thread, so other requests continue."""
    await asyncio.sleep(context.sql_delay)
    return await asyncio.to_thread(function, *args, context.db_path)


def validate_and_execute(sql, db_path):
    validate_sql(sql, db_path)
    return execute_sql(sql, db_path)


async def plan_stage(request, context):
    schema = await context.cache.get_or_compute(
        "schema", "all tables", lambda: call_database(context, load_schema)
    )
    request.llm_calls += 1
    plan, tokens = await context.llm.plan(request.question, schema)
    request.queries = plan.queries
    add_tokens(request, tokens)


async def query_stage(request, context):
    for sql in request.queries:
        rows = await context.cache.get_or_compute(
            "sql", sql, lambda: call_database(context, validate_and_execute, sql)
        )
        request.results.append({"sql": sql, "rows": rows})


async def answer_stage(request, context):
    request.llm_calls += 1
    request.answer, tokens = await context.llm.answer(request.question, request.results)
    add_tokens(request, tokens)


def add_tokens(request, tokens):
    request.input_tokens += tokens[0]
    request.output_tokens += tokens[1]


STAGES = {"plan": plan_stage, "query": query_stage, "answer": answer_stage}


async def run_stage(name, request, context):
    """Run one stage, timing it and recording any error on the request."""
    started = time.perf_counter()
    request.wait_seconds[name] = started - request.ready_at
    try:
        await asyncio.wait_for(STAGES[name](request, context), context.stage_timeout)
    except asyncio.TimeoutError:
        request.error = f"{name}: timed out after {context.stage_timeout} seconds"
    except Exception as error:
        # Catch everything, so one failed request cannot stop the others.
        request.error = f"{name}: {type(error).__name__}: {error}"
    request.ready_at = time.perf_counter()
    request.stage_seconds[name] = request.ready_at - started


async def run_request(request, context):
    """Take one request through every stage, stopping at the first error."""
    for name in STAGES:
        await run_stage(name, request, context)
        if request.error:
            return
