from app.insights import keywords, summarize


def words(found):
    return {w["text"]: w["count"] for w in found}


def test_common_phrase_beats_its_parts():
    texts = ["Có mã giảm giá nào không ad", "mã giảm giá còn không ạ", "Cho mình hỏi mã giảm giá",
             "mã giảm giá THU20"]
    found = words(keywords(texts, min_count=3))
    assert found.get("giảm giá") == 4 and "giảm" not in found and "giá" not in found


def test_filler_words_and_numbers_are_dropped():
    texts = ["ad ơi mình muốn hỏi 123", "ad ơi cho mình hỏi nhé"] * 3
    assert words(keywords(texts, min_count=2)) == {}


def test_rare_words_are_dropped_and_top_is_limited():
    texts = ["phụ đề tiếng Nhật"] + ["gia hạn tự động"] * 5 + ["lỗi xoay vòng"] * 4
    found = keywords(texts, top=1, min_count=3)
    assert len(found) == 1 and found[0]["count"] == 5 and found[0]["text"] in {"gia hạn", "tự động"}


def test_summary_counts_films_topics_and_skips_spam():
    rows = [{"question": {"content": "Gói CINE giá bao nhiêu", "film_id": "F1", "topic": "pricing", "sentiment": "neutral"},
             "answer": {"action": "auto_reply", "reason": "trả lời theo nguồn"}},
            {"question": {"content": "Gói CINE giá bao nhiêu", "film_id": "F1", "topic": "pricing", "sentiment": "neutral"},
             "answer": {"action": "auto_reply", "reason": "trả lời theo nguồn"}},
            {"question": {"content": "nhận quà ngay", "film_id": "F2", "topic": "spam", "sentiment": "neutral"},
             "answer": {"action": "ignore", "reason": "spam"}}]
    s = summarize(rows, {"F1": "Phim Một", "F2": "Phim Hai"}, min_count=2)
    assert s["films"] == [{"film_id": "F1", "title": "Phim Một", "count": 2}]
    assert s["topics"] == {"pricing": 2} and s["sentiments"] == {"neutral": 2}
    assert s["total"] == 2 and "nhận quà" not in words(s["words"])


def test_promo_code_stays_whole():
    found = words(keywords(["Mã THU20 còn dùng được không", "THU20 hết hạn chưa"] * 2, min_count=3))
    assert found.get("thu20") == 4 and not any(w.startswith("mã thu") for w in found)
