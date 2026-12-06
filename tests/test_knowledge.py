from datetime import datetime
from pathlib import Path

import pytest

from app.knowledge import KnowledgeBase

DATA = Path(__file__).parent.parent / "data" / "mock"


def at(s):
    return datetime.fromisoformat(s)


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase.load(DATA)


def test_ignores_schedule_announced_later(kb):
    assert [s.code for s in kb.schedule("FILM010", 3, at("2026-10-20 10:00:00"))] == ["SCH001"]


def test_latest_announced_wins(kb):
    assert [s.code for s in kb.schedule("FILM010", 3, at("2026-10-23 13:00:00"))] == ["SCH002"]


def test_expired_knowledge_excluded(kb):
    old = [s.code for s in kb.search("gói CINE giá bao nhiêu", None, at("2026-09-15 00:00:00"), topic="pricing")]
    new = [s.code for s in kb.search("gói CINE giá bao nhiêu", None, at("2026-10-15 00:00:00"), topic="pricing")]
    assert old[0] == "KN001" and "KN002" not in old
    assert new[0] == "KN002" and "KN001" not in new


def test_search_without_diacritics(kb):
    assert kb.search("goi premium gia bao nhieu", None, at("2026-10-15 00:00:00"))[0].code == "KN009"


def test_unknown_code_finds_nothing(kb):
    assert kb.search("lỗi V502 hả ad", None, at("2026-10-15 00:00:00"), topic="technical_issue") == []


def test_film_title_in_text(kb):
    assert kb.find_film(None, "bai say tap 3 chieu chua") == "FILM010"


def test_source_states_validity_end(kb):
    s = kb.search("mã THU20 còn hiệu lực chứ", None, at("2026-09-18 10:00:00"), topic="promotion")[0]
    assert s.code == "KN008" and "01/10/2026" in s.text
