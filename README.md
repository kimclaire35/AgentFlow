# AgentFlow

AgentFlow is a small learning project about the systems underneath AI agents. It
runs the same SQL agent under three execution architectures and measures the
difference.

**Research question:** How do workflow scheduling and caching affect the
performance and reliability of multi-stage LLM applications under concurrent
workloads?

**Status:** All three architectures and the benchmark work. The results so far
use a **simulated LLM**. No real-model results have been collected yet.

## The agent

The agent answers questions about a made-up inventory database with four tables:
inventory, suppliers, purchase orders and sales. Every request goes through the
same three stages:

```
question -> PLAN (LLM)  ->  QUERY (SQL)  ->  ANSWER (LLM) -> answer + evidence
            write 1 to 5    check that each   explain the
            SQL queries     is read-only,     results
                            then run it
```

## The three architectures

They share the agent, prompts, model, database and SQL tools. Only the
scheduling differs.

**V1, sequential.** One request at a time. This is the baseline.

```
request 1: plan > query > answer
request 2:                        plan > query > answer
```

**V2, concurrent.** Up to N whole requests at a time, limited by one semaphore.
While one request waits for the LLM, others make progress.

```
                 +-> slot 1: plan > query > answer
all requests --> +-> slot 2: plan > query > answer
                 +-> slot N: plan > query > answer
```

**V3, staged.** Each stage has its own bounded queue and its own workers. A full
queue makes the stage before it wait, which is called backpressure. An optional
cache remembers the schema and SQL results.

```
requests -> [queue] -> plan workers -> [queue] -> query workers -> [queue] -> answer workers
                            |                          |
                            +-------- cache -----------+
```

## Setup

You need Python 3.10 or newer. These commands are for Windows PowerShell:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
Copy-Item .env.example .env
.venv\Scripts\python -m src.database
```

On macOS or Linux, use `.venv/bin/python` and `cp`.

Run the tests, which never call a real LLM:

```powershell
.venv\Scripts\python -m pytest
```

## Run the benchmark

```powershell
# Mock LLM: free, takes about 1.5 minutes
.venv\Scripts\python -m benchmarks.run_benchmark

# The second experiment below: a slower database
.venv\Scripts\python -m benchmarks.run_benchmark --sizes 20 --sql-delay 0.1

# Real model: start small, because every request costs money
.venv\Scripts\python -m benchmarks.run_benchmark --llm claude --sizes 5 --repeats 1
```

The real model needs credentials. Either run `ant auth login`
([install the ant CLI](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart))
or set `ANTHROPIC_API_KEY` in `.env`. The script shows the maximum number of paid
calls and asks before starting.

Add `--help` to see the other settings: concurrency, workers per stage, queue
size, timeout and repeats. Each run creates a folder in `benchmarks/results/`:

| File | Contents |
|---|---|
| `summary.csv` | One row per architecture, workload size and repeat |
| `requests.json` | Every request: answer, SQL, rows, timings and errors |
| `settings.json` | The settings used |

## Method

- **Tasks:** 15 questions, five each of easy, medium and hard. Twelve have a
  checkable answer, which is compared with the result of reference SQL. Three
  ask for recommendations and are [scored by hand](benchmarks/rubric.md).
- **Workloads:** 5, 10 and 20 requests that all arrive at once. Tasks repeat
  after the fifteenth, so 20 requests include five repeats.
- **Equal LLM limits:** V2 and V3 can each make at most five LLM calls at once.
  V3 splits them into two plan and three answer workers, because answers take
  longer. V3 also has two query workers.
- **V3 runs twice,** with and without the cache, to separate the effect of
  scheduling from the effect of caching.
- **Latency** runs from arrival to the final answer, including time spent
  waiting. **Throughput** is completed requests per second.
- **Order:** architectures take turns within each of three repeats.

## Results: simulated LLM

These numbers come from a mock that waits about 0.2 s to plan and 0.3 s to
answer. They show how the **schedulers** behave. They say nothing about a real
model's speed or answer quality. Values are averages of three repeats.

**Experiment 1: normal database** ([data](benchmarks/results/mock-20261230-135546/summary.csv))

| Requests | Architecture | Avg latency | P95 latency | Requests/s |
|---|---|---|---|---|
| 5 | V1 | 1.54 s | 2.48 s | 2.02 |
| 5 | V2 | 0.49 s | 0.59 s | 8.53 |
| 5 | V3 | 0.66 s | 0.89 s | 5.59 |
| 5 | V3 + cache | 0.66 s | 0.89 s | 5.60 |
| 10 | V1 | 2.84 s | 5.22 s | 1.92 |
| 10 | V2 | 0.77 s | 1.11 s | 9.01 |
| 10 | V3 | 0.96 s | 1.45 s | 6.90 |
| 10 | V3 + cache | 0.95 s | 1.44 s | 6.93 |
| 20 | V1 | 5.52 s | 9.96 s | 1.91 |
| 20 | V2 | 1.31 s | 2.08 s | 8.89 |
| 20 | V3 | 1.50 s | 2.43 s | 7.95 |
| 20 | V3 + cache | 1.51 s | 2.43 s | 7.93 |

- **Concurrency gave the big gain.** V2 had 4 to 5 times V1's throughput.
- **V3 was slower than V2.** Its LLM capacity is divided: at the start only the
  two plan workers have anything to do, and at the end only the answer workers.
  V2 can use all five slots for either job. The gap shrank as the workload grew.
- **The cache made no visible difference.** It worked, with 28 hits per run at 20
  requests, but the query stage takes about 4 ms, so there was little to save.

**Experiment 2: 0.1 s added to every database call** ([data](benchmarks/results/mock-20261230-135528/summary.csv))

| Requests | Architecture | Avg latency | P95 latency | Requests/s |
|---|---|---|---|---|
| 20 | V1 | 8.35 s | 15.12 s | 1.26 |
| 20 | V2 | 1.98 s | 3.09 s | 5.54 |
| 20 | V3 | 2.18 s | 3.44 s | 5.70 |
| 20 | V3 + cache | 1.75 s | 2.65 s | 7.24 |

- **Scheduling alone was roughly even.** V3 had slightly higher throughput, but
  worse latency. In V2 a request keeps its slot while it waits for the database;
  V3's separate query workers leave the LLM workers free.
- **Caching now helped,** raising V3's throughput by about 27%.

## Limitations

- **No real-model results.** Real LLM calls are slower and much less regular.
- **The mock replays the reference SQL,** so its 100% success rate only shows that
  the pipeline works. All requests completed, so these runs say nothing about
  reliability either.
- **The cache rate is flattering.** The cache matches exact SQL text. A real model
  may word the same query differently and miss the cache.
- **Resources are comparable, not identical.** LLM limits match, but V3's query
  workers let it handle up to seven requests at once, against V2's five.
- **Small samples.** With 5 or 10 requests, P95 is simply the slowest request.
- **One traffic pattern.** All requests arrive together; steady traffic could
  behave differently.
- **No retries.** Failed calls are counted as failures, so rate limits on a real
  account will lower the completion rate.

## Files

| File | Purpose |
|---|---|
| `src/scheduler.py` | V1, V2 and V3 |
| `src/workflow.py` | The three stages, with timing, timeouts and error handling |
| `src/llm.py` | Claude and the mock LLM, plus the prompts |
| `src/cache.py` | The optional cache |
| `src/metrics.py` | Latency, throughput and other summary numbers |
| `src/database.py` | Tables, synthetic data and the read-only connection |
| `src/tools.py` | Validates and executes SQL |
| `benchmarks/` | Tasks, answer checker, runner, rubric and results |
| `tests/` | Automated tests |
| `src/api.py`, `src/orchestrator.py`, `src/agents.py` | The simpler single-query version from Phase 1 |

See [docs/architecture.md](docs/architecture.md) for the design decisions.

## Phase 1 web API

```powershell
.venv\Scripts\python -m uvicorn src.api:app --reload
```

Open http://127.0.0.1:8000/docs and try **POST /query** with
`Which items are low stock?`. By default this uses canned replies; set
`AGENTFLOW_LLM=claude` in `.env` to use the real model.
