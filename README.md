# AgentFlow

AgentFlow is a learning project about the systems underneath AI agents. Created to learn how tasks are scheduled, how resources are used, how failures are handled, and how
performance is measured.

**Research question:** How do workflow scheduling and caching affect the performance and reliability of multi-stage LLM applications under concurrent workloads?

**Status:** Pass 1 of 5. One sequential workflow works from start to finish.
There are no benchmark results yet. See the
[architecture and roadmap](docs/architecture.md).

## What it does today

```
question -> generate SQL -> validate as read-only -> execute -> rows
```

It answers questions about a small, made-up inventory database. By default it
uses a fake LLM with canned answers, so it runs offline and for free.

## Setup

You need Python 3.10 or newer. These commands are for Windows PowerShell:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
Copy-Item .env.example .env
.venv\Scripts\python -m src.database
```

On macOS or Linux, use `.venv/bin/python` and `cp`.

## Run

```powershell
.venv\Scripts\python -m uvicorn src.api:app --reload
```

Open http://127.0.0.1:8000/docs, choose **POST /query**, then **Try it out**.

| Question | Result with the fake LLM |
|---|---|
| `Which items are low stock?` | 4 rows |
| `What is the total value?` | 1 row |
| `How many units in each category?` | 3 rows |
| `Delete everything` | Rejected by the validation stage |

## Test

```powershell
.venv\Scripts\python -m pytest
```

The tests never call a real LLM.

## Use Claude

Set `AGENTFLOW_LLM=claude` in `.env`, then sign in one of these ways:

- Run `ant auth login` ([install the ant CLI](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart)).
- Set `ANTHROPIC_API_KEY` in `.env`.

Restart the server afterwards. Each question is then a paid API call.

## Files

| File | Purpose |
|---|---|
| `src/api.py` | Web endpoint; turns errors into HTTP status codes |
| `src/orchestrator.py` | Runs the stages in order |
| `src/agents.py` | Generates SQL, using the fake LLM or Claude |
| `src/tools.py` | Validates and executes SQL |
| `src/database.py` | Table schema, sample data, read-only connection |
| `tests/` | Tests for the stages, the workflow and the API |
| `docs/architecture.md` | Design decisions, roadmap and experiment plan |
