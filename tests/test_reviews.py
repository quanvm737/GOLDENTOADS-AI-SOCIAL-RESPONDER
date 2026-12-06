import pytest
from fastapi.testclient import TestClient

from app.api import create_app
from app.models import Answer, Question
from app.store import Store
from tests.test_api import FakeEngine


def put(store, mid, action="auto_reply", confidence=0.9):
    q = Question(message_id=mid, content=f"hỏi {mid}", created_at="2026-10-23 10:00:00")
    store.save_answer(q, Answer(message_id=mid, action=action, answer="ok", confidence=confidence))


def filled(tmp_path):
    s = Store(tmp_path / "r.db")
    for m, conf in (("A1", 0.9), ("A2", 0.5), ("A3", 0.8), ("A4", 1.0)):
        put(s, m, confidence=conf)
    put(s, "E1", action="escalate")
    return s


def test_review_is_saved_and_can_be_changed(tmp_path):
    s = filled(tmp_path)
    s.set_review("A1", "incorrect", "outdated", "Giá cũ")
    s.set_review("A1", "correct", None, None)             # đổi ý
    assert s.get("A1")["review"]["verdict"] == "correct"
    assert s.get("A2")["review"] is None


def test_recent_carries_reviews_and_filters_by_them(tmp_path):
    s = filled(tmp_path)
    s.set_review("A1", "correct", None, None)
    s.set_review("A2", "incorrect", "wrong_fact", None)
    ids = lambda review: sorted(r["question"]["message_id"] for r in s.recent(50, review=review))
    assert ids("unrated") == ["A3", "A4"]                  # chỉ câu tự trả lời mà chưa chấm
    assert ids("correct") == ["A1"] and ids("incorrect") == ["A2"]
    assert next(r for r in s.recent(50) if r["question"]["message_id"] == "A2")["review"]["reason"] == "wrong_fact"


def test_summary_counts_accuracy_and_reasons(tmp_path):
    s = filled(tmp_path)
    assert s.review_summary()["accuracy"] is None          # chưa chấm câu nào
    s.set_review("A1", "correct", None, None)
    s.set_review("A3", "correct", None, None)
    s.set_review("A2", "incorrect", "outdated", None)
    s.set_review("A4", "incorrect", "outdated", None)
    sm = s.review_summary()
    assert (sm["auto_total"], sm["reviewed"], sm["correct"], sm["incorrect"]) == (4, 4, 2, 2)
    assert sm["accuracy"] == 0.5 and sm["coverage"] == 1.0 and sm["reasons"] == {"outdated": 2}
    assert sm["avg_confidence"] == {"correct": 0.85, "incorrect": 0.75}


@pytest.fixture()
def client(tmp_path):
    with TestClient(create_app(FakeEngine(), Store(tmp_path / "a.db"), ingest=False)) as c:
        yield c


def test_review_api_flow(client):
    mid = client.post("/ask", json={"content": "chào"}).json()["question"]["message_id"]       # FakeEngine tự trả lời
    assert client.post(f"/answers/{mid}/review", json={"verdict": "correct"}).status_code == 200
    r = client.post(f"/answers/{mid}/review", json={"verdict": "incorrect", "reason": "wrong_fact", "note": "Sai giá"})
    assert r.json()["summary"]["incorrect"] == 1
    assert client.get(f"/answers/{mid}").json()["review"]["note"] == "Sai giá"
    assert client.get("/reviews/summary").json()["accuracy"] == 0.0
    assert client.delete(f"/answers/{mid}/review").status_code == 200
    assert client.get("/reviews/summary").json()["reviewed"] == 0


def test_review_api_rejects_bad_input(client):
    ok = client.post("/ask", json={"content": "chào"}).json()["question"]["message_id"]
    bad = client.post("/ask", json={"content": "boom"}).json()["question"]["message_id"]      # lỗi → chuyển người
    assert client.post("/answers/none/review", json={"verdict": "correct"}).status_code == 404
    assert client.post(f"/answers/{bad}/review", json={"verdict": "correct"}).status_code == 422
    assert client.post(f"/answers/{ok}/review", json={"verdict": "maybe"}).status_code == 422
    assert client.post(f"/answers/{ok}/review", json={"verdict": "incorrect", "reason": "xyz"}).status_code == 422
    assert client.post(f"/answers/{ok}/review", json={"verdict": "correct", "reason": "outdated"}).status_code == 422
    assert client.post(f"/answers/{ok}/review", json={"verdict": "correct", "note": "x" * 501}).status_code == 422
    assert client.delete(f"/answers/{bad}/review").status_code == 404


def test_reviewed_filter_lists_every_rated_answer(tmp_path):
    s = filled(tmp_path)
    s.set_review("A1", "correct", None, None)
    s.set_review("A2", "incorrect", "outdated", None)
    assert sorted(r["question"]["message_id"] for r in s.recent(50, review="reviewed")) == ["A1", "A2"]


def test_answer_rows_say_who_sent_the_question(tmp_path):
    s = Store(tmp_path / "w.db")
    q = Question(message_id="W1", content="hỏi", created_at="2026-10-23 10:00:00", user_id="SOC4033", platform="facebook")
    s.save_answer(q, Answer(message_id="W1", action="auto_reply"))
    row = s.recent(5)[0]["question"]
    assert (row["user_id"], row["platform"]) == ("SOC4033", "facebook")
