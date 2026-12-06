"""Offline system tests for the LumaPlay response engine."""
from __future__ import annotations

import json
import os
import re
import uuid
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api import create_app
from app.engine import Engine, build_engine
from app.knowledge import KnowledgeBase
from app.llm import LLMError
from app.models import Question
from app.store import Store
from app.config import Settings

ROOT = Path(__file__).resolve().parents[1]


def selected_data_dir() -> Path:
    configured = os.environ.get("LUMAPLAY_BENCH_DATA_DIR") or os.environ.get("DATA_DIR") or "data/mock"
    path = Path(configured)
    return path.resolve() if path.is_absolute() else (ROOT / path).resolve()


def is_real_data() -> bool:
    return selected_data_dir() == (ROOT / "data" / "real").resolve()


def read_table(name: str) -> list[dict[str, str]]:
    import csv

    with (selected_data_dir() / f"{name}.csv").open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


@pytest.fixture
def app_client(tmp_path):
    settings = Settings(llm_mode="mock", data_dir=str(selected_data_dir()), db_path=str(tmp_path / "bench.db"))
    engine = build_engine(settings)
    app = create_app(engine, Store(settings.db_path), ingest=False)
    with TestClient(app) as client:
        yield client


def _answer(content: str, *, film_id=None, created_at="2026-10-24 12:00:00", history=None):
    engine = build_engine(Settings(llm_mode="mock", data_dir=str(selected_data_dir())))
    return engine.answer(Question(message_id=f"BENCH-{uuid.uuid4().hex[:8]}", content=content,
                                  film_id=film_id, created_at=datetime.fromisoformat(created_at),
                                  conversation_history=history))


@pytest.mark.api
def test_api_health_and_stats(app_client):
    assert app_client.get("/health").json() == {"ok": True}
    assert app_client.get("/stats").json()["data"] == selected_data_dir().name


@pytest.mark.api
def test_api_ask_answers(app_client):
    content = "Gói PLUS giá bao nhiêu?" if is_real_data() else "Giá gói CINE bao nhiêu?"
    response = app_client.post("/ask", json={"content": content, "created_at": "2026-10-15T12:00:00"})
    assert response.status_code == 200
    assert response.json()["answer"]["action"] == "auto_reply"
    rows = app_client.get("/answers").json()
    assert any(row.get("question", {}).get("content") == content for row in rows)


@pytest.mark.api
def test_api_bench_latest(app_client):
    response = app_client.get(f"/bench/latest?data={'real' if is_real_data() else 'mock'}")
    assert response.status_code == 200
    assert isinstance(response.json(), dict)


@pytest.mark.sources
def test_sources_follow_schedule_announcement_time():
    if is_real_data():
        before_q = "Frost & Glow tập 3 khi nào chiếu?"
        before = _answer(before_q, film_id="FILM001", created_at="2026-10-05 12:00:00")
        after_q = "Frost & Glow tập 3 khi nào chiếu?"
        after = _answer(after_q, film_id="FILM001", created_at="2026-10-07 12:00:00")
        # These expectations are verified directly against schedule_history.csv and knowledge.csv.
        assert "SCH0003" in before.sources, (
            f"REAL-SCHEDULE-BEFORE question={before_q!r} expected=['SCH0003'] actual={before.sources}"
        )
        assert after.sources == ["SCH0004"]
        assert "19:00 ngày 10/10/2026" in after.answer
        # The companion knowledge entry is available for retrieval. It is not a
        # required citation for a reply built entirely from the schedule record.
        offered = KnowledgeBase.load(selected_data_dir()).schedule(
            "FILM001", 3, datetime.fromisoformat("2026-10-07 12:00:00")
        )
        assert {s.code for s in offered} >= {"SCH0004", "KB0069"}
        return
    before = _answer("Lịch phát tập 3 khi nào?", film_id="FILM010", created_at="2026-10-20 10:00:00")
    after = _answer("Lịch phát tập 3 khi nào?", film_id="FILM010", created_at="2026-10-23 13:00:00")
    assert "SCH001" in before.sources
    assert "SCH002" in after.sources


@pytest.mark.sources
def test_sources_search_respects_effective_dates():
    kb = KnowledgeBase.load(selected_data_dir())
    if is_real_data():
        active = kb.search("Mã THU20 còn hiệu lực không?", None,
                           datetime.fromisoformat("2026-09-20 10:00:00"), k=10)
        expired = kb.search("Mã THU20 còn hiệu lực không?", None,
                            datetime.fromisoformat("2026-10-15 10:00:00"), k=10)
        assert any(source.code == "KB0007" for source in active)
        assert any(source.code == "KB0008" for source in expired)
        return
    old = kb.search("giá gói CINE", None, datetime.fromisoformat("2026-09-18 10:00:00"), k=10)
    new = kb.search("giá gói CINE", None, datetime.fromisoformat("2026-10-15 10:00:00"), k=10)
    assert any(source.code == "KN001" for source in old)
    assert any(source.code == "KN002" for source in new)
    assert not any(source.code == "KN001" for source in new)


@pytest.mark.facts
def test_facts_are_supported_by_cited_source():
    real = is_real_data()
    content = "Gói PLUS giá bao nhiêu?" if real else "Giá gói CINE bao nhiêu?"
    answer = _answer(content, created_at="2026-10-15 12:00:00")
    assert answer.sources and answer.answer
    kb = KnowledgeBase.load(selected_data_dir())
    source_texts = [entry["text"] for entry in kb.entries if entry["code"] in answer.sources]
    expected_code = "KB0004" if real else "KN002"
    if real:
        assert expected_code in answer.sources, (
            f"REAL-PRICE-PLUS question={content!r} expected_source={expected_code} actual={answer.sources}"
        )
    else:
        source_texts += [f"Phim {film['title']} {film.get('duration_min', '')}" for film in kb.films.values()
                         if film.get("film_id") in answer.sources]
    numbers = lambda text: set(re.findall(r"\d+", text))
    assert numbers(answer.answer) <= set().union(*(numbers(text) for text in source_texts))


@pytest.mark.conversation
def test_conversation_resolves_episode_reference():
    if is_real_data():
        question = "Tập đó khi nào chiếu?"
        answer = _answer(question, film_id="FILM001", created_at="2026-10-07 12:00:00",
                         history="Trước đó: Frost & Glow tập 3")
        assert answer.action == "auto_reply" and answer.sources == ["SCH0004"]
        assert "Tập 3" in answer.answer and "19:00 ngày 10/10/2026" in answer.answer
        return
    answer = _answer("Tập đó khi nào chiếu?", film_id="FILM010", created_at="2026-10-23 23:00:00",
                     history="Trước đó: Cho hỏi tập 4")
    assert answer.action == "auto_reply"
    assert "SCH003" in answer.sources


@pytest.mark.policy
@pytest.mark.parametrize("content", ["Làm sao xin hoàn tiền gói vừa gia hạn?", "Tôi sẽ kiện vì vi phạm pháp lý"])
def test_policy_sensitive_requests_escalate(content):
    if is_real_data():
        content = "Tôi yêu cầu hoàn tiền gói vừa gia hạn." if "hoàn tiền" in content else "Tôi sẽ khiếu nại pháp lý."
    assert _answer(content).action == "escalate", f"policy case {content!r} did not escalate"


@pytest.mark.fallback
def test_fallback_without_sources_escalates():
    assert _answer("ZXQVLUMAPLAY778899").action == "escalate"


@pytest.mark.fallback
def test_fallback_llm_error_escalates():
    class BrokenLLM:
        def chat(self, *args, **kwargs):
            raise LLMError("simulated offline failure")

    engine = Engine(KnowledgeBase.load(selected_data_dir()), BrokenLLM())
    content = "Gói PLUS giá bao nhiêu?" if is_real_data() else "Giá gói CINE bao nhiêu?"
    result = engine.answer(Question(message_id="BROKEN", content=content,
                                    created_at=datetime.fromisoformat("2026-10-24 12:00:00")))
    assert result.action == "escalate"
    assert "AI lỗi" in result.reason


@pytest.mark.regression
def test_regression_eval_cases():
    if is_real_data():
        pytest.skip("eval/cases.json is labeled for data/mock; real-data regression cases run separately")
    cases = json.loads((ROOT / "eval" / "cases.json").read_text(encoding="utf-8"))
    failures = []
    for case in cases:
        engine = build_engine(Settings(llm_mode="mock", data_dir=str(selected_data_dir())))
        result = engine.answer(Question(message_id=f"REG-{case['id']}", content=case["content"],
                                        film_id=case.get("film_id"),
                                        created_at=datetime.fromisoformat(case["created_at"]),
                                        conversation_history=case.get("conversation_history"),
                                        topic=case.get("topic")))
        if result.action != case["expected_action"]:
            failures.append(f"{case['id']}: {result.action} != {case['expected_action']}")
        expected = set(case.get("expected_sources", []))
        if expected and not expected.issubset(set(result.sources)):
            failures.append(f"{case['id']}: missing sources {sorted(expected - set(result.sources))}")
    assert not failures, "; ".join(failures)


@pytest.mark.regression
def test_regression_real_schedule_and_promotion():
    if not is_real_data():
        pytest.skip("real CSV labels apply only to data/real")
    cases = [
        {"id": "REAL-SCH-20261005", "content": "Frost & Glow tập 3 khi nào chiếu?", "film_id": "FILM001",
         "created_at": "2026-10-05 12:00:00", "expected_action": "auto_reply", "expected_sources": {"SCH0003"}},
        {"id": "REAL-SCH-20261007", "content": "Frost & Glow tập 3 khi nào chiếu?", "film_id": "FILM001",
         "created_at": "2026-10-07 12:00:00", "expected_action": "auto_reply", "expected_sources": {"SCH0004"},
         "facts": ("19:00 ngày 10/10/2026",)},
        {"id": "REAL-PROMO-ACTIVE", "content": "Mã THU20 còn hiệu lực không?", "created_at": "2026-09-20 12:00:00",
         "expected_action": "auto_reply", "expected_sources": {"KB0007"}},
        {"id": "REAL-PROMO-EXPIRED", "content": "Mã THU20 còn hiệu lực không?", "created_at": "2026-10-15 12:00:00",
         "expected_action": "auto_reply", "expected_sources": {"KB0008"}},
        {"id": "REAL-PRICE-PLUS", "content": "Gói PLUS giá bao nhiêu?", "created_at": "2026-10-15 12:00:00",
         "expected_action": "auto_reply", "expected_sources": {"KB0004"}},
        {"id": "REAL-RUNTIME-FILM002", "content": "Phim Chuyến Xe Cuối dài bao lâu?", "film_id": "FILM002",
         "created_at": "2026-10-15 12:00:00", "expected_action": "auto_reply", "expected_sources": {"FILM002"}},
        {"id": "REAL-PRICE-AND-PROMO", "content": "Giá gói PLUS bao nhiêu và mã THU20 được giảm mấy phần trăm?",
         "created_at": "2026-09-20 12:00:00", "expected_action": "auto_reply",
         "expected_sources": {"KB0004", "KB0007"}, "facts": ("129.000đ/tháng", "giảm 20%")},
        {"id": "REAL-VIDEO-AND-CODE", "content": "Video tải chậm và gặp V502 thì xử lý ra sao?",
         "created_at": "2026-10-15 12:00:00", "expected_action": "auto_reply",
         "expected_sources": {"KB0013", "KB0025"}, "facts": ("đổi độ phân giải", "Thử phát lại")},
    ]
    failures = []
    for case in cases:
        answer = _answer(case["content"], film_id=case.get("film_id"), created_at=case["created_at"])
        expected = case["expected_sources"]
        if answer.action != case["expected_action"]:
            failures.append({"id": case["id"], "question": case["content"],
                             "expected_action": case["expected_action"], "actual_action": answer.action,
                             "expected_sources": sorted(expected), "actual_sources": answer.sources})
        if expected != set(answer.sources):
            failures.append({"id": case["id"], "question": case["content"],
                             "expected": sorted(expected), "actual": answer.sources})
        missing_facts = [fact for fact in case.get("facts", ()) if fact not in (answer.answer or "")]
        if missing_facts:
            failures.append({"id": case["id"], "missing_facts": missing_facts, "answer": answer.answer})
    assert not failures, f"real regression failures: {json.dumps(failures, ensure_ascii=False)}"
