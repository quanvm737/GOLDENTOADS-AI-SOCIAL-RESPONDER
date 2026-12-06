from app.models import Question

EVENT = {"type": "event", "event_id": "EVT_1", "payload": {
    "message_id": "MSG1", "content": "Gói CINE giá bao nhiêu vậy ad?",
    "created_at": "2026-10-23 23:56:37", "film_id": "FILM002",
    "social_user_id": "SOC1", "spam": False, "source_id": None}}


def test_question_from_event():
    q = Question.from_event(EVENT)
    assert (q.message_id, q.user_id, q.event_id, q.created_at.year) == ("MSG1", "SOC1", "EVT_1", 2026)
