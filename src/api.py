"""The web API. It turns HTTP requests into workflow runs and holds no other logic.

Start it with: python -m uvicorn src.api:app --reload
"""

import os

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from src.agents import (
    GenerationError,
    UnanswerableQuestionError,
    generate_sql_claude,
    generate_sql_fake,
)
from src.database import DB_PATH
from src.orchestrator import run_workflow
from src.tools import InvalidQueryError

load_dotenv()

GENERATORS = {"fake": generate_sql_fake, "claude": generate_sql_claude}
# A misspelled setting stops the server here with a KeyError.
generate_sql = GENERATORS[os.getenv("AGENTFLOW_LLM", "fake")]

app = FastAPI(title="AgentFlow")


class QuestionRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)


@app.post("/query")
def query_inventory(request: QuestionRequest):
    try:
        return run_workflow(request.question, generate_sql, DB_PATH)
    except (UnanswerableQuestionError, InvalidQueryError) as error:
        # 422: we understood the request but cannot process it.
        raise HTTPException(status_code=422, detail=str(error))
    except GenerationError as error:
        # 502: a service we depend on failed.
        raise HTTPException(status_code=502, detail=str(error))
    except FileNotFoundError as error:
        # 503: the server is not set up yet.
        raise HTTPException(status_code=503, detail=str(error))
