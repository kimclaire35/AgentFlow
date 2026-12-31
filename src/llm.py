"""The two LLM steps of the agent: plan the queries, then write the answer.

ClaudeLLM and MockLLM have the same two methods, so every architecture can use
either one. Each method returns the output and the tokens used (input, output).
"""

import asyncio
import json
import random

import anthropic
from pydantic import BaseModel, ValidationError

from src.agents import MODEL, GenerationError, UnanswerableQuestionError

PLAN_PROMPT = """You plan SQLite queries that gather the facts needed to answer a \
question about a company's inventory.

The database has these tables:
{schema}

Return between 1 and 5 queries. Each must be a single read-only statement that
starts with SELECT or WITH, and must not depend on another query's result.
Results are cut off after 100 rows, so aggregate in SQL where you can.
If the tables cannot answer the question, or it asks to change data, return no
queries and say why in the explanation."""

ANSWER_PROMPT = """You answer a question about a company's inventory using only the \
query results provided.

- answer: a short, direct answer. For a recommendation, explain the reasoning.
- evidence: the specific figures from the results that support the answer.
- values: only the names or numbers the question asks for, in the order it asks
  for, with no units or extra words. Leave it empty for open-ended questions."""


class QueryPlan(BaseModel):
    queries: list[str]
    explanation: str


class Answer(BaseModel):
    answer: str
    evidence: list[str]
    values: list[str]


class ClaudeLLM:
    """Real model calls. Needs credentials and costs money."""

    def __init__(self):
        # No automatic retries: a hidden retry would distort our timings.
        self.client = anthropic.AsyncAnthropic(max_retries=0)

    async def plan(self, question, schema):
        system = PLAN_PROMPT.format(schema=schema)
        plan, tokens = await self._ask(system, question, QueryPlan)
        if not plan.queries:
            raise UnanswerableQuestionError(plan.explanation)
        return plan, tokens

    async def answer(self, question, results):
        message = f"Question: {question}\n\nQuery results:\n{json.dumps(results)}"
        return await self._ask(ANSWER_PROMPT, message, Answer)

    async def _ask(self, system, message, output_type):
        try:
            response = await self.client.messages.parse(
                model=MODEL,
                max_tokens=16000,
                system=system,
                messages=[{"role": "user", "content": message}],
                output_format=output_type,
                output_config={"effort": "low"},
            )
        # The SDK raises TypeError when it finds no API key or login.
        except (anthropic.AnthropicError, ValidationError, TypeError) as error:
            raise GenerationError(f"Claude request failed: {error}") from error
        if response.stop_reason != "end_turn" or response.parsed_output is None:
            raise GenerationError(f"Claude gave no usable reply: {response.stop_reason}")
        tokens = (response.usage.input_tokens, response.usage.output_tokens)
        return response.parsed_output, tokens


class MockLLM:
    """Pretends to be an LLM: waits a while, then returns a prepared reply.

    It replays known-good queries, so it can test speed but NOT answer quality.
    """

    def __init__(self, queries_by_question, plan_seconds=0.2, answer_seconds=0.3):
        self.queries_by_question = queries_by_question
        self.plan_seconds = plan_seconds
        self.answer_seconds = answer_seconds

    async def plan(self, question, schema):
        await self._wait("plan", question, self.plan_seconds)
        if question not in self.queries_by_question:
            raise UnanswerableQuestionError("The mock has no reply for this question")
        queries = self.queries_by_question[question]
        return QueryPlan(queries=queries, explanation="Mock plan"), (0, 0)

    async def answer(self, question, results):
        await self._wait("answer", question, self.answer_seconds)
        # By convention, the first column of the last query is the answer.
        values = [str(list(row.values())[0]) for row in results[-1]["rows"]]
        return Answer(answer="Mock answer", evidence=[], values=values), (0, 0)

    async def _wait(self, step, question, seconds):
        # Vary the delay by up to 30%. Seeding with the question means it takes
        # equally long in every architecture.
        rng = random.Random(step + question)
        await asyncio.sleep(seconds * (0.7 + 0.6 * rng.random()))
