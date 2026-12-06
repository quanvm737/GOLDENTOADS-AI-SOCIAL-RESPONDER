from fastapi.testclient import TestClient

from app.api import create_app
from app.models import Answer, Question
from app.store import Store
from tests.test_api import FakeEngine


def put(store, mid, action, reason="", topic=None, day="2026-10-23", content=None, film="F1", priority=None):
    q = Question(message_id=mid, content=content or f"hỏi {mid}", created_at=f"{day} 10:00:00", topic=topic, film_id=film, priority=priority)
    store.save_answer(q, Answer(message_id=mid, action=action, reason=reason))


def filled(tmp_path):
    s = Store(tmp_path / "o.db")
    put(s, "M1", "auto_reply", topic="pricing", day="2026-10-23")
    put(s, "M2", "auto_reply", topic="pricing", day="2026-10-23")
    put(s, "M3", "escalate", "ca nhạy cảm, cần nhân viên", topic="refund", day="2026-10-24", priority="high")
    put(s, "M4", "ignore", "spam", topic="spam", day="2026-10-24")
    put(s, "M5", "ask_clarify", "chưa biết phim nào", topic="release_schedule", day="2026-10-24")
    for i in range(3):
        put(s, f"G{i}", "escalate", "nguồn không đủ để trả lời", topic="content_request", day="2026-10-25",
            content=f"Có phụ đề tiếng Nhật không {i}")
    put(s, "ASK-1", "auto_reply", topic="pricing", day="2026-10-26")            # câu gõ thử: không tính
    return s


def test_actions_and_timeline_ignore_dashboard_tests(tmp_path):
    o = filled(tmp_path).overview()
    assert o["actions"] == {"auto_reply": 2, "ask_clarify": 1, "escalate": 4, "ignore": 1} and o["total"] == 8
    assert [(d["day"], d["total"], d["auto_reply"], d["escalate"]) for d in o["timeline"]] == [
        ("2026-10-23", 2, 2, 0), ("2026-10-24", 3, 0, 1), ("2026-10-25", 3, 0, 3)]


def test_auto_rate_per_topic_leaves_out_ignored_questions(tmp_path):
    topics = {t["topic"]: t for t in filled(tmp_path).overview()["topics"]}
    assert topics["pricing"]["auto_rate"] == 1.0 and topics["refund"]["auto_rate"] == 0.0
    assert topics["spam"]["auto_rate"] is None and topics["pricing"]["total"] == 2
    assert [t["topic"] for t in filled(tmp_path).overview()["topics"]][0] == "content_request"      # nhiều câu nhất đứng đầu


def test_knowledge_gaps_group_unanswerable_questions(tmp_path):
    gaps = filled(tmp_path).overview()["gaps"]
    assert len(gaps) == 1 and gaps[0]["count"] == 3          # một khoảng trống, không lặp lại thành "phụ đề" rồi "tiếng nhật"
    assert gaps[0]["example"]["content"].startswith("Có phụ đề tiếng Nhật") and gaps[0]["example"]["film_id"] == "F1"


def test_attention_counts_waiting_questions_and_urgent_ones(tmp_path):
    s = filled(tmp_path)
    assert s.overview()["attention"]["pending"] == 4 and s.overview()["attention"]["urgent"] == 1
    s.add_reply("M3", "replied", "Đã xử lý", None)
    assert s.overview()["attention"] == {"pending": 3, "urgent": 0, "sample": None}


def test_overview_endpoint(tmp_path):
    with TestClient(create_app(FakeEngine(), filled(tmp_path), ingest=False)) as c:
        d = c.get("/overview").json()
        assert d["total"] == 8 and set(d) >= {"actions", "topics", "timeline", "gaps", "attention"}


def test_gaps_skip_short_generic_words(tmp_path):
    s = Store(tmp_path / "g.db")
    for i in range(4):
        put(s, f"X{i}", "escalate", "nguồn không đủ để trả lời", content=f"Mình hỏi giờ nhé {i}")
    assert s.overview()["gaps"] == []
