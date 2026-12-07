"""Bảng Films theo đúng cột BTC; các bảng khác chưa có thì không được sập hay bịa."""
import csv

import pytest

from app.engine import Engine
from app.knowledge import KnowledgeBase
from app.llm import MockLLM
from app.models import Question

HEAD = ("film_id,title,content_type,genre,subgenre,language,origin_country,age_rating,"
        "release_at,runtime_minutes,synopsis,access_tier,status").split(",")
ROWS = [
    ["FILM002", "Chuyến Xe Cuối", "movie", "Tâm lý", "Bí ẩn", "vi", "Việt Nam", "T13",
     "2026-07-26 05:38:09", "80", "Chuyến xe đêm.", "PLUS", "available"],
    ["FILM001", "Frost & Glow", "series", "Hoạt hình", "Phiêu lưu", "vi", "Việt Nam", "P",
     "2026-09-24 00:00:00", "", "Hành trình vượt băng.", "CINE", "available"],
]


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    d = tmp_path_factory.mktemp("real")
    with open(d / "films.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(HEAD)
        w.writerows(ROWS)
    return Engine(KnowledgeBase.load(d), MockLLM())


def ask(engine, content, film, topic="general_question", at="2026-10-01 10:00:00"):
    return engine.answer(Question(message_id="m", content=content, film_id=film, topic=topic, created_at=at))


@pytest.mark.parametrize("content,expect", [
    ("Phim này thuộc thể loại gì thế?", "Tâm lý"),
    ("Chuyến Xe Cuối dài bao nhiêu phút?", "80 phút"),
    ("Gói FREE có xem được phim này ko?", "PLUS"),
])
def test_film_facts_answered_from_films_table(engine, content, expect):
    a = ask(engine, content, "FILM002", topic="subscription" if "Gói" in content else "general_question")
    assert a.action == "auto_reply" and a.sources == ["FILM002"] and expect in a.answer


def test_missing_runtime_is_not_invented(engine):
    assert ask(engine, "Phim này dài bao lâu?", "FILM001").action == "escalate"


def test_missing_tables_escalate(engine):
    assert ask(engine, "Gói CINE giá bao nhiêu?", None, topic="pricing").action == "ask_clarify"      # thiếu nguồn: hỏi làm rõ rồi mới chuyển
    assert ask(engine, "Lịch phát tập 3 khi nào?", "FILM001", topic="release_schedule").action == "escalate"
