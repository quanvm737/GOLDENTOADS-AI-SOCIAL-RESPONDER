import json
import time

from fastapi.testclient import TestClient

from app.api import create_app
from app.models import Answer
from app.store import Store
from tests.test_store import event


class FakeEngine:
    def answer(self, q):
        if q.content == "boom":
            raise RuntimeError("x")
        return Answer(message_id=q.message_id, action="auto_reply", answer=q.content, confidence=1)


def client(tmp_path, store=None):
    return TestClient(create_app(FakeEngine(), store or Store(tmp_path / "a.db"), ingest=False))


def test_ask_and_fetch(tmp_path):
    with client(tmp_path) as c:
        r = c.post("/ask", json={"content": "chào"}).json()
        assert r["answer"]["answer"] == "chào"
        assert c.get(f"/answers/{r['question']['message_id']}").status_code == 200
        assert c.get("/answers/none").status_code == 404
        assert c.get("/stats").json()["total"] == 1


def test_empty_question_rejected(tmp_path):
    with client(tmp_path) as c:
        assert c.post("/ask", json={"content": "  "}).status_code == 422


def test_engine_error_escalates(tmp_path):
    with client(tmp_path) as c:
        assert c.post("/ask", json={"content": "boom"}).json()["answer"]["action"] == "escalate"


def test_pending_work_processed_on_start(tmp_path):
    s = Store(tmp_path / "a.db")
    s.save_event(event())
    with client(tmp_path, s) as c:
        for _ in range(50):
            if c.get("/answers/M1").status_code == 200:
                break
            time.sleep(0.05)
        assert c.get("/answers/M1").json()["answer"]["answer"] == "hi"


def test_dashboard_served(tmp_path):
    with client(tmp_path) as c:
        assert "LumaPlay" in c.get("/").text
