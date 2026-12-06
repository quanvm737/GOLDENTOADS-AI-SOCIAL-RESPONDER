"""Hiểu câu hỏi bằng luật, tận dụng topic/priority/spam mà BTC đã phân tích sẵn."""
import re
from dataclasses import dataclass

from app.knowledge import KnowledgeBase, norm
from app.models import Question

SENSITIVE = {"refund", "legal", "security"}
SENSITIVE_WORDS = r"tru tien|hoan tien|hoan phi|doi mat khau|mat tai khoan|khieu nai|ban quyen"
QUESTION_WORDS = r"\?|bao nhieu|bao lau|khi nao|luc nao|the nao|o dau|lam sao|duoc khong|chua\b|dau roi"


@dataclass
class Intent:
    kind: str                      # ignore | sensitive | schedule | duration | search
    topic: str | None = None
    film_id: str | None = None
    episode: int | None = None
    reason: str = ""


def _episode(text: str) -> int | None:
    found = re.findall(r"\btap\s*(\d+)", text)
    return int(found[-1]) if found else None


FILM_WORDS = (r"the loai|noi dung|ke ve|do tuoi|may tuoi|ngon ngu|nuoc nao|phat hanh|"
              r"(goi|free|cine|plus|premium)\b.*\bxem\b|\bxem\b.*\bgoi\b|goi nao")


def asks_about_film(content: str) -> bool:
    """Câu hỏi mà bảng Films trả lời được."""
    return bool(re.search(FILM_WORDS, norm(content)))


def analyze(q: Question, kb: KnowledgeBase) -> Intent:
    text = norm(q.content)
    history = norm(q.conversation_history or "")
    asks = bool(re.search(QUESTION_WORDS, text))
    topic = q.topic

    if q.spam or topic == "spam":
        return Intent("ignore", topic, reason="spam")
    if not re.search(r"[a-z0-9]", text):
        return Intent("ignore", topic, reason="chỉ có emoji hoặc ký hiệu")
    if q.sentiment == "positive" and "?" not in text:
        return Intent("ignore", topic, reason="lời khen hoặc cảm ơn")
    if topic in SENSITIVE or q.priority == "high" or (topic == "payment" and q.sentiment == "negative") or re.search(SENSITIVE_WORDS, text):
        return Intent("sensitive", topic, reason="ca nhạy cảm, cần nhân viên")
    if re.search(r"cam on|thank", text) and not asks:
        return Intent("ignore", topic, reason="lời cảm ơn")
    if topic in {"spoiler", "other"} or (topic == "feedback" and not asks):
        return Intent("ignore", topic, reason="không phải câu hỏi cần trả lời")

    film_id = kb.find_film(q.film_id, q.content)
    if not film_id and re.search(r"(phim|tap) (do|nay|ay)", text):
        film_id = kb.find_film(None, q.conversation_history or "")

    episode = _episode(text)
    refers_back = re.search(r"tap (do|nay|ay)\b", text)
    if episode is None and refers_back:
        episode = _episode(history)

    if re.search(r"dai bao (lau|nhieu)|thoi luong|bao nhieu phut", text):
        return Intent("duration", topic, film_id)
    if topic in {"release_schedule", "episode_availability"} or refers_back or re.search(r"lich (phat|chieu)|\btap (\d+|moi)", text):
        return Intent("schedule", topic or "release_schedule", film_id, episode)
    if topic is None and re.search(r"\bgia\b|\bphi\b|bao nhieu tien", text):
        topic = "pricing"
    return Intent("search", topic, film_id, episode)
