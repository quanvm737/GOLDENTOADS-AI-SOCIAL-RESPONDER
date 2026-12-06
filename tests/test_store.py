from app.models import Answer, Question
from app.store import Store

Q = Question(message_id="M1", content="hi", created_at="2026-10-23 10:00:00")
A = Answer(message_id="M1", action="auto_reply", answer="ok", confidence=0.8)


def event(eid="E1", mid="M1"):
    return {"type": "event", "event_id": eid, "payload": {
        "message_id": mid, "content": "hi", "created_at": "2026-10-23 10:00:00",
        "pipeline_stage": "ANALYZED_ONLY"}}


def test_claim_once(tmp_path):
    s = Store(tmp_path / "a.db")
    assert s.claim("M1") is True and s.claim("M1") is False


def test_duplicate_event(tmp_path):
    s = Store(tmp_path / "a.db")
    assert s.save_event(event()) is True and s.save_event(event()) is False


def test_save_and_get(tmp_path):
    s = Store(tmp_path / "a.db")
    s.save_answer(Q, A)
    assert s.get("M1")["answer"]["answer"] == "ok"
    assert s.recent()[0]["question"]["content"] == "hi"
    assert s.stats()["by_action"] == {"auto_reply": 1}


def test_restart_keeps_unanswered_work(tmp_path):
    s = Store(tmp_path / "a.db")
    s.save_event(event())
    s.claim("M1")
    again = Store(tmp_path / "a.db")
    assert [q.message_id for q in again.pending()] == ["M1"]
    assert again.claim("M1") is True
