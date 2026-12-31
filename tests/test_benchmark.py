"""Tests for the task list, the answer checker and the summary numbers."""

import pytest

from benchmarks.tasks import build_workload, is_correct, load_tasks
from src.cache import Cache
from src.metrics import percentile, summarize
from src.workflow import Request

UNORDERED = {"ordered": False}
ORDERED = {"ordered": True}


def test_there_are_five_tasks_per_difficulty():
    levels = [task["id"].split("-")[0] for task in load_tasks()]
    assert {level: levels.count(level) for level in levels} == {
        "easy": 5,
        "medium": 5,
        "hard": 5,
    }


def test_workload_repeats_tasks_when_it_runs_out():
    assert build_workload(["a", "b", "c"], 5) == ["a", "b", "c", "a", "b"]


@pytest.mark.parametrize(
    "task, actual, expected, correct",
    [
        (UNORDERED, ["desk", " Laptop "], ["Laptop", "Desk"], True),
        (ORDERED, ["Desk", "Laptop"], ["Laptop", "Desk"], False),
        (UNORDERED, ["$1,200.50"], [1200.5], True),
        (UNORDERED, ["1200"], [1200.5], False),
        (UNORDERED, ["Laptop"], ["Laptop", "Desk"], False),  # incomplete
        (UNORDERED, ["Laptop", "Desk"], ["Laptop"], False),  # extra item
        (UNORDERED, [], ["Laptop"], False),
    ],
)
def test_answer_checker(task, actual, expected, correct):
    assert is_correct(task, actual, expected) == correct


def test_percentile():
    values = list(range(20, 0, -1))  # 20 down to 1
    assert percentile(values, 95) == 19
    assert percentile(values, 100) == 20
    assert percentile([7], 95) == 7


def test_summary_counts_failures():
    good = Request("a", arrived_at=0)
    good.ready_at = 2
    bad = Request("b", arrived_at=0, error="plan: failed")
    bad.ready_at = 4

    summary = summarize([good, bad], wall_seconds=4, cache=Cache())

    assert summary["avg_latency"] == 3
    assert summary["completion_rate"] == 0.5
    assert summary["throughput"] == 0.25  # only the completed request counts
