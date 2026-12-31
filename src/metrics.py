"""Turns a list of finished requests into summary numbers."""

import math
from statistics import mean

from src.workflow import STAGES


def percentile(values, percent):
    """The smallest value that at least `percent`% of the values do not exceed."""
    position = math.ceil(len(values) * percent / 100)
    return sorted(values)[position - 1]


def summarize(requests, wall_seconds, cache):
    """Summarize one run. Times are in seconds."""
    latencies = [request.latency for request in requests]
    completed = sum(request.error is None for request in requests)
    summary = {
        "wall_seconds": wall_seconds,
        "avg_latency": mean(latencies),
        "p95_latency": percentile(latencies, 95),
        "throughput": completed / wall_seconds,  # completed requests per second
        "completion_rate": completed / len(requests),
        "llm_calls": sum(request.llm_calls for request in requests),
        "input_tokens": sum(request.input_tokens for request in requests),
        "output_tokens": sum(request.output_tokens for request in requests),
    }
    for name in STAGES:
        # Requests that failed earlier never reached this stage, so skip them.
        reached = [request for request in requests if name in request.stage_seconds]
        for label, attribute in (("wait", "wait_seconds"), ("run", "stage_seconds")):
            times = [getattr(request, attribute)[name] for request in reached]
            summary[f"avg_{name}_{label}"] = mean(times) if times else 0
    for kind in ("schema", "sql"):
        summary[f"{kind}_cache_hits"] = cache.hits[kind]
        summary[f"{kind}_cache_misses"] = cache.misses[kind]
    return summary
