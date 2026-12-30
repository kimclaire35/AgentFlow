# Architecture

## Current design

```
HTTP request
   |
api.py            checks the input, maps errors to status codes
   |
orchestrator.py   calls each stage in order
   |-- 1. generate   agents.py   question -> GeneratedQuery(sql, explanation)
   |-- 2. validate   tools.py    raises an error unless the SQL is read-only
   |-- 3. execute    tools.py    SQL -> rows
```

Each stage is an ordinary function. Later passes can change *when* stages run
without changing *what* they do, which keeps the benchmark comparison fair.

## Decisions

### Plain functions instead of an agent framework

LangGraph or Celery would provide scheduling, but scheduling is the subject of this project. Writing it by hand keeps it visible and measurable.

### SQLite instead of PostgreSQL

SQLite is one file with no server to install. The cost is that it runs inside our process and queries on this data take very little time, so it does not behave like a busy production database.

### A fake LLM beside the real one

Real calls cost money, vary in speed, and can return different SQL each time. The fake makes tests free and repeatable. Both are functions with the same input and output, so the orchestrator accepts either.

### Structured output

The LLM must return an object with `sql` and `explanation` fields. The alternative is searching for SQL inside free-form text, which breaks when the wording changes.

### Two independent safety checks

LLM output is untrusted input.

1. **Validation.** SQLite compiles the query without running it and reports each
   action it would take. Only actions on a short allowlist pass. Searching for
   words like `DROP` is simpler, but would reject a search for a product named
   "Drop Cloth".
2. **Read-only connection.** SQLite refuses writes even if validation has a bug.

**Known limit:** there is no query timeout yet. A valid but very slow `SELECT`,
such as one joining the table to itself many times, could tie up the server.

### Synchronous code first

`asyncio` only helps when there is something else to do while waiting. The
sequential version comes first because it is the baseline for every comparison.

"Sequential" describes the stages within one workflow. FastAPI runs ordinary
`def` endpoints in a thread pool, so several HTTP requests can still overlap. The
benchmark baseline must therefore call `run_workflow` in a loop, not through the
API.

## Roadmap

| Pass | Goal | New files |
|---|---|---|
| 1 (done) | Sequential workflow, validation, tests | `api.py`, `orchestrator.py`, `agents.py`, `tools.py`, `database.py` |
| 2 | Time each stage; benchmark the sequential baseline | `src/metrics.py`, `benchmarks/` |
| 3 | Run workflows concurrently with `asyncio`; add timeouts and retries | changes to existing files |
| 4 | Limit concurrency per stage; add a cache | `src/scheduler.py`, `src/cache.py` |
| 5 | Run the full experiment and write it up | `docs/findings.md`, perhaps `dashboard/` |

## Experiment plan

### What is compared

Scheduling and caching are separate ideas. If they were only tested together, we
could not tell which one caused an improvement, so each is tested alone:

| Configuration | Concurrent | Per-stage limits | Cache |
|---|---|---|---|
| A. Sequential | no | no | no |
| B. Concurrent | yes | no | no |
| C. Scheduled | yes | yes | no |
| D. Concurrent + cache | yes | no | yes |
| E. Scheduled + cache | yes | yes | yes |

Run each one at several load levels, such as 1, 5, 20 and 50 workflows at once.
Repeat every run and report the spread, not just the best result.

### What is measured

- **Speed:** workflows per second, and median and 95th percentile latency
- **Reliability:** share of workflows that succeed, and number of retries
- **Resource use:** time spent waiting and running in each stage, and tokens used
- **Caching:** hit rate, always reported beside the speed results

### Things that could mislead us

- **One slow stage.** The LLM call will probably take nearly all the time. With a
  single bottleneck, per-stage scheduling may look much like one overall limit.
  A second LLM stage, such as summarizing the rows, would give the scheduler a
  real choice to make.
- **Unrealistic repetition.** The cache hit rate depends on how often questions
  repeat in the test data. Choose that rate on purpose and test several.
- **A noisy real API.** Run the main experiment on a simulated LLM with a set
  delay, failure rate and rate limit. Then confirm the main result with a small
  number of real calls.
- **Hidden retries.** The Anthropic SDK retries failed requests twice by default.
  Turn that off, or count those retries, before measuring reliability.
