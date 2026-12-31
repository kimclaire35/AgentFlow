"""Tests that V1, V2 and V3 behave correctly and give the same answers.

asyncio.run() starts an event loop, runs one async function, and returns.
"""

import asyncio

import pytest

from benchmarks.tasks import expected_values, is_correct, load_tasks
from src.cache import Cache
from src.llm import MockLLM
from src.scheduler import run_concurrent, run_sequential, run_staged
from src.workflow import STAGES, Context

LIMIT = 5
WORKERS = {"plan": 2, "query": 1, "answer": 3}
TASKS = load_tasks()
QUESTIONS = [task["question"] for task in TASKS]


def staged(questions, context):
    # A queue of 1 makes the stages block each other, the hardest case.
    return run_staged(questions, context, WORKERS, queue_size=1)


def concurrent(questions, context):
    return run_concurrent(questions, context, LIMIT)


ALL_ARCHITECTURES = [run_sequential, concurrent, staged]


class RecordingLLM(MockLLM):
    """A mock that records what happened and how many calls overlapped."""

    def __init__(self):
        queries = {task["question"]: task["reference_sql"] for task in TASKS}
        super().__init__(queries, plan_seconds=0.01, answer_seconds=0.01)
        self.events = []
        self.active = {"plan": 0, "answer": 0}
        self.most_active = {"plan": 0, "answer": 0, "total": 0}

    async def _wait(self, step, question, seconds):
        self.events.append((step, question))
        self.active[step] += 1
        self.most_active[step] = max(self.most_active[step], self.active[step])
        total = sum(self.active.values())
        self.most_active["total"] = max(self.most_active["total"], total)
        await super()._wait(step, question, seconds)
        self.active[step] -= 1


def run(architecture, questions, db_path, llm=None, **settings):
    llm = llm or RecordingLLM()
    context = Context(llm, db_path, **settings)
    return asyncio.run(architecture(questions, context)), llm


@pytest.mark.parametrize("use_cache", [False, True])
@pytest.mark.parametrize("architecture", ALL_ARCHITECTURES)
def test_same_correct_results_in_the_same_order(architecture, use_cache, db_path):
    baseline, _ = run(run_sequential, QUESTIONS, db_path)
    requests, _ = run(architecture, QUESTIONS, db_path, cache=Cache(use_cache))

    assert [r.question for r in requests] == QUESTIONS
    assert [r.error for r in requests] == [None] * len(QUESTIONS)
    assert [r.results for r in requests] == [r.results for r in baseline]
    assert [r.answer for r in requests] == [r.answer for r in baseline]
    for task, request in zip(TASKS, requests):
        if task["graded"]:
            expected = expected_values(task, db_path)
            assert is_correct(task, request.answer.values, expected)


def test_sequential_never_overlaps_requests(db_path):
    _, llm = run(run_sequential, QUESTIONS[:3], db_path)
    assert llm.most_active["total"] == 1
    assert llm.events == [(s, q) for q in QUESTIONS[:3] for s in ("plan", "answer")]


def test_concurrent_reaches_but_never_passes_its_limit(db_path):
    _, llm = run(concurrent, QUESTIONS, db_path)
    assert llm.most_active["total"] == LIMIT


def test_staged_respects_each_stage_limit(db_path):
    _, llm = run(staged, QUESTIONS, db_path)
    assert llm.most_active["plan"] == WORKERS["plan"]
    assert 1 < llm.most_active["answer"] <= WORKERS["answer"]


@pytest.mark.parametrize("architecture", ALL_ARCHITECTURES)
def test_every_request_goes_through_the_stages_in_order(architecture, db_path):
    requests, llm = run(architecture, QUESTIONS, db_path)
    for request in requests:
        assert list(request.stage_seconds) == list(STAGES)
        steps = [step for step, question in llm.events if question == request.question]
        assert steps == ["plan", "answer"]
        # Waiting plus working accounts for the whole latency.
        total = sum(request.wait_seconds.values()) + sum(request.stage_seconds.values())
        assert total == pytest.approx(request.latency)


@pytest.mark.parametrize("architecture", ALL_ARCHITECTURES)
def test_one_failure_does_not_affect_other_requests(architecture, db_path):
    llm = RecordingLLM()
    llm.queries_by_question["bad"] = ["DELETE FROM sales"]
    questions = [QUESTIONS[0], "bad", "unknown", QUESTIONS[1]]

    requests, _ = run(architecture, questions, db_path, llm)

    assert requests[0].error is None and requests[3].error is None
    assert requests[1].error.startswith("query: InvalidQueryError")
    assert requests[2].error.startswith("plan: UnanswerableQuestionError")
    assert ("answer", "bad") not in llm.events  # later stages were skipped


@pytest.mark.parametrize("architecture", ALL_ARCHITECTURES)
def test_slow_stage_times_out_without_blocking_others(architecture, db_path):
    class SlowForOne(RecordingLLM):
        async def answer(self, question, results):
            if question == QUESTIONS[0]:
                await asyncio.sleep(60)
            return await super().answer(question, results)

    requests, _ = run(
        architecture, QUESTIONS[:3], db_path, SlowForOne(), stage_timeout=0.5
    )

    assert requests[0].error == "answer: timed out after 0.5 seconds"
    assert [r.error for r in requests[1:]] == [None, None]
