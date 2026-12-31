"""Runs identical workloads through every architecture and saves the results.

    python -m benchmarks.run_benchmark                (mock LLM, free)
    python -m benchmarks.run_benchmark --llm claude   (real LLM, costs money)
"""

import argparse
import asyncio
import csv
import json
import time
from datetime import datetime
from pathlib import Path
from statistics import mean

from dotenv import load_dotenv

from benchmarks.tasks import build_workload, expected_values, is_correct, load_tasks
from src.agents import MODEL
from src.cache import Cache
from src.database import DB_PATH, create_database
from src.llm import ClaudeLLM, MockLLM
from src.metrics import summarize
from src.scheduler import run_concurrent, run_sequential, run_staged
from src.workflow import Context

BENCHMARK_DB = DB_PATH.parent / "benchmark.db"
RESULTS_DIR = Path(__file__).parent / "results"
ARCHITECTURES = ["v1_sequential", "v2_concurrent", "v3_staged", "v3_staged_cache"]


def read_arguments():
    parser = argparse.ArgumentParser(description="Compare V1, V2 and V3.")
    parser.add_argument("--llm", choices=["mock", "claude"], default="mock")
    parser.add_argument("--sizes", type=int, nargs="+", default=[5, 10, 20])
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument(
        "--concurrency", type=int, default=5, help="most LLM calls at once in V2 and V3"
    )
    parser.add_argument(
        "--plan-workers", type=int, default=2, help="V3 only; the rest write answers"
    )
    parser.add_argument("--query-workers", type=int, default=2, help="V3 only")
    parser.add_argument("--queue-size", type=int, default=10, help="V3 only")
    parser.add_argument("--timeout", type=float, default=60, help="seconds per stage")
    parser.add_argument(
        "--sql-delay", type=float, default=0, help="extra seconds per database call"
    )
    args = parser.parse_args()

    if min(*args.sizes, args.repeats, args.query_workers, args.queue_size) < 1:
        parser.error("sizes, repeats, query workers and queue size must be 1 or more")
    if not 1 <= args.plan_workers < args.concurrency:
        parser.error("--plan-workers must be at least 1 and less than --concurrency")
    return args


async def run_architecture(name, questions, context, args):
    if name == "v1_sequential":
        return await run_sequential(questions, context)
    if name == "v2_concurrent":
        return await run_concurrent(questions, context, args.concurrency)
    workers = {
        "plan": args.plan_workers,
        "query": args.query_workers,
        # Plan and answer workers add up to V2's limit, so that both versions
        # can make the same number of LLM calls at once.
        "answer": args.concurrency - args.plan_workers,
    }
    return await run_staged(questions, context, workers, args.queue_size)


def describe(task, request, expected):
    """One request as a dictionary for requests.json."""
    answer = request.answer
    # None means a person has to judge it, using rubric.md.
    correct = None
    if task["graded"]:
        correct = answer is not None and is_correct(task, answer.values, expected)
    return {
        "task": task["id"],
        "question": request.question,
        "correct": correct,
        "error": request.error,
        "latency": request.latency,
        "wait_seconds": request.wait_seconds,
        "stage_seconds": request.stage_seconds,
        "answer": answer.model_dump() if answer else None,
        "results": request.results,
    }


async def run_all(args, tasks):
    if args.llm == "claude":
        llm = ClaudeLLM()
    else:
        llm = MockLLM({task["question"]: task["reference_sql"] for task in tasks})
    expected = {task["id"]: expected_values(task, BENCHMARK_DB) for task in tasks}
    summaries, details = [], []

    # Architectures take turns inside each repeat, so a slow spell on the
    # computer or the network does not affect only one of them.
    for repeat in range(1, args.repeats + 1):
        for size in args.sizes:
            workload = build_workload(tasks, size)
            questions = [task["question"] for task in workload]
            for name in ARCHITECTURES:
                cache = Cache(enabled=name == "v3_staged_cache")
                context = Context(
                    llm, BENCHMARK_DB, cache, args.timeout, args.sql_delay
                )
                started = time.perf_counter()
                requests = await run_architecture(name, questions, context, args)
                wall_seconds = time.perf_counter() - started

                run = {"llm": args.llm, "architecture": name}
                run |= {"size": size, "repeat": repeat}
                described = [
                    describe(task, request, expected[task["id"]])
                    for task, request in zip(workload, requests)
                ]
                graded = [d["correct"] for d in described if d["correct"] is not None]
                summary = summarize(requests, wall_seconds, cache)
                summary["graded_requests"] = len(graded)
                summary["success_rate"] = mean(graded)
                summaries.append(run | summary)
                details += [run | d for d in described]
                print(f"repeat {repeat}, size {size}, {name}: {wall_seconds:.2f}s")
    return summaries, details


def save(args, summaries, details):
    folder = RESULTS_DIR / f"{args.llm}-{datetime.now():%Y%m%d-%H%M%S}"
    folder.mkdir(parents=True)
    with open(folder / "summary.csv", "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=summaries[0].keys())
        writer.writeheader()
        for row in summaries:
            writer.writerow(
                {k: round(v, 4) if isinstance(v, float) else v for k, v in row.items()}
            )
    settings = vars(args) | {"model": MODEL if args.llm == "claude" else "mock"}
    for filename, data in (("settings.json", settings), ("requests.json", details)):
        (folder / filename).write_text(json.dumps(data, indent=2), encoding="utf-8")
    return folder


def print_table(args, summaries):
    print(f"\n{args.llm.upper()} LLM, average of {args.repeats} repeat(s)")
    if args.llm == "mock":
        print("Speeds are simulated. 'correct' only shows that the pipeline works.")
    print(
        f"{'size':>4}  {'architecture':<16}{'avg lat':>9}{'p95 lat':>9}"
        f"{'req/s':>8}{'done':>7}{'correct':>9}{'tokens':>9}"
    )
    for size in args.sizes:
        for name in ARCHITECTURES:
            runs = [
                s for s in summaries if s["size"] == size and s["architecture"] == name
            ]

            def average(key):
                return mean(run[key] for run in runs)

            tokens = average("input_tokens") + average("output_tokens")
            print(
                f"{size:>4}  {name:<16}{average('avg_latency'):>8.2f}s"
                f"{average('p95_latency'):>8.2f}s{average('throughput'):>8.2f}"
                f"{average('completion_rate'):>7.0%}{average('success_rate'):>9.0%}"
                f"{tokens:>9.0f}"
            )


def main():
    load_dotenv()
    args = read_arguments()
    if args.llm == "claude":
        calls = sum(args.sizes) * args.repeats * len(ARCHITECTURES) * 2
        if input(f"Up to {calls} paid API calls. Type yes to continue: ") != "yes":
            return
    create_database(BENCHMARK_DB)
    summaries, details = asyncio.run(run_all(args, load_tasks()))
    folder = save(args, summaries, details)
    print_table(args, summaries)
    print(f"\nSaved to {folder}")


if __name__ == "__main__":
    main()
