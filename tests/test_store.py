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


def fill(tmp_path):
    s = Store(tmp_path / "f.db")
    rows = [("auto_reply", "trả lời theo nguồn"), ("escalate", "ca nhạy cảm, cần nhân viên"),
            ("escalate", "ca nhạy cảm, cần nhân viên"), ("escalate", "AI lỗi: Timeout"),
            ("escalate", "AI lỗi: RateLimit"), ("ignore", "spam")]
    for i, (action, reason) in enumerate(rows):
        s.save_answer(Question(message_id=f"M{i}", content=f"q{i}", created_at="2026-10-23 10:00:00"),
                      Answer(message_id=f"M{i}", action=action, reason=reason))
    return s


def test_stats_count_reasons_per_action(tmp_path):
    reasons = fill(tmp_path).stats()["by_reason"]
    assert reasons["escalate"] == {"ca nhạy cảm, cần nhân viên": 2, "AI lỗi": 2}
    assert reasons["ignore"] == {"spam": 1}


def test_recent_filters_by_action_and_reason(tmp_path):
    s = fill(tmp_path)
    assert len(s.recent(50, action="escalate")) == 4
    assert [r["question"]["content"] for r in s.recent(50, action="escalate", reason="AI lỗi")] == ["q4", "q3"]
    assert s.recent(50, reason="spam")[0]["answer"]["action"] == "ignore"
    assert s.recent(50, action="auto_reply", reason="spam") == []


def test_recent_filters_by_word(tmp_path):
    s = fill(tmp_path)
    assert [r["question"]["content"] for r in s.recent(50, contains="Q3")] == ["q3"]
