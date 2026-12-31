# Design decisions

The [README](../README.md) describes the three architectures and the results.
This page explains why the code is built the way it is.

## How the code fits together

```
benchmarks/run_benchmark.py    chooses workloads, saves results
        |
src/scheduler.py               decides WHEN each stage runs (V1, V2, V3)
        |
src/workflow.py                defines WHAT each stage does, and times it
        |
   +----+-------------+
src/llm.py       src/cache.py -> src/tools.py -> src/database.py
```

`scheduler.py` knows nothing about SQL or prompts, and `workflow.py` knows
nothing about queues. That is what makes the comparison fair: all versions run
exactly the same stage code.

## Orchestration

### Plain asyncio instead of an agent framework

LangGraph or Celery would provide scheduling, but scheduling is the subject of
this project. Writing it by hand keeps it visible and measurable.

### V1 uses async code too

V1 could have been ordinary synchronous code. But then V1 and V2 would call the
LLM through different code, and we could not be sure that scheduling caused a
difference. V1 simply waits for each request before starting the next.

### Threads for SQLite

Python's `sqlite3` module is blocking: while it runs, the event loop cannot do
anything else. `asyncio.to_thread` moves each call to another thread. LLM calls do
not need this, because the Claude client has an async version.

### Worker count is the concurrency limit

Each V3 worker handles one request at a time, so three workers means at most
three at once. A separate limit per stage would be a second setting for the same
thing.

### Errors are stored, not raised

A failed stage records its error on the request, and later stages are skipped.
Other requests continue. In V3 this also keeps workers alive; if a worker died,
its queue might never empty and the program would hang.

### Timeouts

Each stage has a time limit. Cancelling an async task cannot stop a thread that
is already running, so SQL also has its own five-second limit, which SQLite
enforces.

## Caching

- **What is cached:** the schema and the rows returned by successful queries. LLM
  replies are not cached, because that would remove the work we are measuring.
- **Simultaneous misses:** a lock per key makes the second request wait for the
  first result instead of repeating the work.
- **Isolation:** callers get a copy, so one request cannot change another's data.
- **No expiry:** the database never changes during a run, and each run starts with
  an empty cache. With changing data, expiry would be essential.

## Safety

LLM output is untrusted input, so there are two independent checks.

1. **Validation.** SQLite compiles the query without running it and reports each
   action it would take. Only actions on a short allowlist pass. Searching for
   words like `DROP` is simpler, but would reject a search for a product named
   "Drop Cloth".
2. **Read-only connection.** SQLite refuses writes even if validation has a bug.

## Measurement

- **Waiting and running are timed separately.** Each request remembers when it
  became ready for its next stage. The gap until that stage starts is waiting
  time. This works the same way in all three versions.
- **Hidden retries are off.** The Anthropic SDK normally retries failed calls
  twice, which would add unexplained delays.
- **Answers are checked by value.** The LLM returns the requested names or numbers
  in a separate `values` field. Comparing SQL text would not work, because many
  different queries are correct.

## Deferred

These do not help compare the three architectures yet: automatic retries, SQL
repair after an error, an LLM judge, a dashboard, a shared pool of LLM workers
for V3, and serving V2 or V3 through the web API.
