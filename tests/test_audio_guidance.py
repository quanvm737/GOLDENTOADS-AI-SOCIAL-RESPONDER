from pathlib import Path

import pytest

from app.engine import Engine
from app.knowledge import KnowledgeBase
from app.llm import MockLLM
from app.models import Question

# Dữ liệu thật của BTC không nằm trong repo: máy không có thì bỏ qua (CI trên GitHub).
pytestmark = pytest.mark.skipif(not Path("data/real/films.csv").exists(), reason="không có data/real")


def test_unlabelled_audio_guidance_is_found_before_asking_device():
    kb = KnowledgeBase.load("data/real")
    kb.set_admin([{"code": "ADM-AUDIO", "title": "Cách xử lý lỗi không có tiếng",
                   "content": "Kiểm tra âm lượng và kết nối tai nghe rồi thử phát lại.",
                   "topic": None, "film_id": None}])
    q = Question(message_id="audio", content="Đang xem phim mà không có tiếng, xử lý sao",
                 created_at="2026-10-23T23:00:00")
    a = Engine(kb, MockLLM()).answer(q)
    assert a.action == "auto_reply" and "ADM-AUDIO" in a.sources
    assert "âm lượng" in a.answer


def test_audio_second_pass_respects_time_and_film():
    kb = KnowledgeBase.load("data/real")
    kb.set_admin([
        {"code": "ADM-EXPIRED", "title": "Cách xử lý lỗi không có tiếng", "content": "Kiểm tra âm lượng.", "valid_to": "2026-10-01T00:00:00"},
        {"code": "ADM-OTHER", "title": "Cách xử lý lỗi không có tiếng", "content": "Kiểm tra âm lượng.", "film_id": "FILM002"},
    ])
    q = Question(message_id="audio", content="Đang xem phim mà không có tiếng, xử lý sao",
                 film_id="FILM001", created_at="2026-10-23T23:00:00")
    a = Engine(kb, MockLLM()).answer(q)
    assert not {"ADM-EXPIRED", "ADM-OTHER"}.intersection(a.sources)
