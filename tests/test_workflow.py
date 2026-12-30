"""Tests for the whole workflow, using the fake generator (no API calls)."""

import pytest
from fastapi.testclient import TestClient

from src import api
from src.agents import GeneratedQuery, UnanswerableQuestionError, generate_sql_fake
from src.orchestrator import run_workflow
from src.tools import InvalidQueryError, execute_sql


def test_question_returns_matching_rows(db_path):
    result = run_workflow("Which items are low stock?", generate_sql_fake, db_path)

    names = [row["name"] for row in result["rows"]]
    assert names == ["Monitor", "Office Chair", "Pen Pack", "USB-C Cable"]
    assert result["sql"].startswith("SELECT")


def test_unsafe_sql_is_stopped_and_data_survives(db_path):
    def unsafe_generator(question):
        return GeneratedQuery(sql="DELETE FROM inventory", explanation="unsafe")

    with pytest.raises(InvalidQueryError):
        run_workflow("anything", unsafe_generator, db_path)

    rows = execute_sql("SELECT COUNT(*) AS total FROM inventory", db_path)
    assert rows == [{"total": 10}]


def test_unknown_question_is_reported(db_path):
    with pytest.raises(UnanswerableQuestionError):
        run_workflow("What is the weather?", generate_sql_fake, db_path)


@pytest.mark.parametrize(
    "question, expected_status",
    [("What is the total value?", 200), ("Please delete everything", 422), ("", 422)],
)
def test_api_status_codes(question, expected_status, db_path, monkeypatch):
    # monkeypatch swaps these for one test, so your real settings are not used.
    monkeypatch.setattr(api, "DB_PATH", db_path)
    monkeypatch.setattr(api, "generate_sql", generate_sql_fake)

    response = TestClient(api.app).post("/query", json={"question": question})

    assert response.status_code == expected_status
