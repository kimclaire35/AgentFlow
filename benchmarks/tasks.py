"""Loads the benchmark tasks, builds workloads and checks answers."""

import json
import math
from itertools import cycle, islice
from pathlib import Path

from src.workflow import validate_and_execute

TASKS_PATH = Path(__file__).parent / "tasks.json"


def load_tasks():
    return json.loads(TASKS_PATH.read_text(encoding="utf-8"))


def build_workload(tasks, size):
    """Take `size` tasks in file order, starting again when they run out.

    The file alternates easy, medium and hard, so small workloads are mixed too.
    """
    return list(islice(cycle(tasks), size))


def expected_values(task, db_path):
    """Run the reference SQL. The first column of the last query is the answer."""
    rows = validate_and_execute(task["reference_sql"][-1], db_path)
    return [list(row.values())[0] for row in rows]


def is_correct(task, actual, expected):
    """Compare the agent's values with the expected ones."""
    actual = [normalize(value) for value in actual]
    expected = [normalize(value) for value in expected]
    if not task["ordered"]:
        actual, expected = sorted(actual, key=str), sorted(expected, key=str)
    return len(actual) == len(expected) and all(map(same, actual, expected))


def normalize(value):
    """Turn '$1,200.50' into 1200.5 and ' Laptop ' into 'laptop'."""
    text = str(value).strip().lower()
    try:
        return float(text.replace("$", "").replace(",", ""))
    except ValueError:
        return text


def same(a, b):
    if isinstance(a, float) and isinstance(b, float):
        return math.isclose(a, b, abs_tol=0.01)
    return a == b
