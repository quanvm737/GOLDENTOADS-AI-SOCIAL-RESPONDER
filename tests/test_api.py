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


def test_two_screens_served(tmp_path):
    with client(tmp_path) as c:
        assert "Hỗ trợ khán giả" in c.get("/").text
        assert "Người xem đang quan tâm gì" in c.get("/admin").text


def test_answers_can_be_filtered(tmp_path):
    with client(tmp_path) as c:
        c.post("/ask", json={"content": "boom"})
        c.post("/ask", json={"content": "chào"})
        assert [r["answer"]["action"] for r in c.get("/answers?action=escalate").json()] == ["escalate"]
        assert len(c.get("/answers?reason=lỗi hệ thống").json()) == 1
        assert c.get("/stats").json()["by_reason"]["escalate"] == {"lỗi hệ thống": 1}


def test_insights_endpoint(tmp_path):
    with client(tmp_path) as c:
        for _ in range(3):
            c.post("/ask", json={"content": "gia hạn tự động thế nào", "film_id": "F1"})
        d = c.get("/insights").json()
        assert d["total"] == 3 and d["films"][0]["film_id"] == "F1"
        assert d["words"][0]["count"] == 3
        assert len(c.get("/answers?contains=gia hạn").json()) == 3 and c.get("/answers?contains=xyz").json() == []
