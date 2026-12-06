from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api import create_app
from app.engine import Engine
from app.knowledge import KnowledgeBase
from app.llm import MockLLM
from app.models import Answer, Question
from app.store import Store
from tests.test_api import FakeEngine

DATA = Path(__file__).parent.parent / "data" / "mock"


def put(store, mid, action="escalate", content="hỏi gì đó"):
    q = Question(message_id=mid, content=content, created_at="2026-10-23 10:00:00", film_id="FILM010")
    store.save_answer(q, Answer(message_id=mid, action=action, reason="nguồn không đủ để trả lời"))


def test_store_inbox_counts_and_filters(tmp_path):
    s = Store(tmp_path / "a.db")
    for m in ("M1", "M2", "M3"):
        put(s, m)
    put(s, "M4", action="auto_reply")
    assert s.add_reply("M1", "replied", "Chào bạn", "Nháp") is True
    assert s.add_reply("M1", "replied", "Lần hai", None) is False      # mỗi câu chỉ xử lý một lần
    assert s.add_reply("M2", "rejected", "", None) is True
    inbox = s.inbox()
    assert inbox["counts"] == {"pending": 1, "replied": 1, "rejected": 1}
    assert [i["question"]["message_id"] for i in s.inbox("pending")["items"]] == ["M3"]
    done = s.inbox("replied")["items"][0]
    assert done["reply"]["text"] == "Chào bạn" and done["reply"]["edited"] is True
    assert s.get_reply("M1")["status"] == "replied" and s.get_reply("M3") is None


@pytest.fixture()
def engine():
    return Engine(KnowledgeBase.load(DATA), MockLLM())


def ask(engine, content, film=None, topic=None):
    return Question(message_id="Q", content=content, film_id=film, topic=topic, created_at="2026-10-23 10:00:00")


def test_draft_uses_valid_sources(engine):
    d = engine.draft(ask(engine, "Gói CINE giá bao nhiêu vậy ad?", topic="pricing"))
    assert d["sources"] == ["KN002"] and "69000" in d["draft"] and d["enough"] is True and d["warnings"] == []


def test_draft_without_sources_is_only_a_holding_reply(engine):
    d = engine.draft(ask(engine, "Mình muốn xin tặng thẻ quà sinh nhật"))
    assert d["enough"] is False and d["sources"] == [] and "nhân viên" in d["draft"].lower()


def test_draft_warns_when_too_long(engine, monkeypatch):
    monkeypatch.setattr(engine.llm, "chat", lambda *a, **k: '{"answer": "' + "a" * 400 + '", "used": [], "enough": false}')
    assert any("350" in w for w in engine.draft(ask(engine, "xin chào bạn ơi"))["warnings"])


class DraftingEngine(FakeEngine):
    def draft(self, q):
        return {"draft": f"Nháp cho {q.content}", "sources": ["KN001"], "warnings": [], "enough": True}


@pytest.fixture()
def client(tmp_path):
    with TestClient(create_app(DraftingEngine(), Store(tmp_path / "a.db"), ingest=False)) as c:
        yield c


def escalated(c):
    return c.post("/ask", json={"content": "boom"}).json()["question"]["message_id"]


def test_staff_reply_flow(client):
    mid = escalated(client)
    assert client.get("/inbox").json()["counts"]["pending"] == 1
    assert client.get(f"/replies/{mid}").status_code == 404
    d = client.post(f"/inbox/{mid}/draft").json()
    assert d["draft"] == "Nháp cho boom"
    r = client.post(f"/inbox/{mid}/reply", json={"text": "Mình đã kiểm tra giúp bạn.", "ai_draft": d["draft"]})
    assert r.status_code == 200
    assert client.get(f"/replies/{mid}").json() == {"status": "replied", "text": "Mình đã kiểm tra giúp bạn."}
    assert client.get("/inbox?status=replied").json()["items"][0]["reply"]["edited"] is True
    assert client.get("/inbox").json()["counts"] == {"pending": 0, "replied": 1, "rejected": 0}
    assert client.post(f"/inbox/{mid}/reply", json={"text": "lần hai"}).status_code == 409


def test_reject_and_validation(client):
    mid = escalated(client)
    assert client.post(f"/inbox/{mid}/reply", json={"text": "  "}).status_code == 422
    assert client.post(f"/inbox/{mid}/reply", json={"text": "x" * 1001}).status_code == 422
    assert client.post("/inbox/none/reply", json={"text": "x"}).status_code == 404
    assert client.post("/inbox/none/draft").status_code == 404
    assert client.post(f"/inbox/{mid}/reply", json={"text": "", "status": "rejected"}).status_code == 200
    assert client.get(f"/replies/{mid}").json()["status"] == "rejected"


def test_only_escalated_cases_can_be_answered_by_staff(client):
    fine = client.post("/ask", json={"content": "chào"}).json()["question"]["message_id"]
    assert client.post(f"/inbox/{fine}/reply", json={"text": "x"}).status_code == 422


def test_draft_unavailable_without_engine_support(tmp_path):
    with TestClient(create_app(FakeEngine(), Store(tmp_path / "a.db"), ingest=False)) as c:
        mid = c.post("/ask", json={"content": "boom"}).json()["question"]["message_id"]
        assert c.post(f"/inbox/{mid}/draft").status_code == 501


def test_numbers_the_viewer_mentioned_are_not_warned(engine, monkeypatch):
    monkeypatch.setattr(engine.llm, "chat", lambda *a, **k: '{"answer": "Chưa có tin về phần 2.", "used": [], "enough": false}')
    assert engine.draft(ask(engine, "Bao giờ có phần 2 vậy ạ?"))["warnings"] == []
    monkeypatch.setattr(engine.llm, "chat", lambda *a, **k: '{"answer": "Phần 3 ra tháng sau.", "used": [], "enough": false}')
    assert engine.draft(ask(engine, "Bao giờ có phần 2 vậy ạ?"))["warnings"] == ["số không có trong nguồn: 3"]
