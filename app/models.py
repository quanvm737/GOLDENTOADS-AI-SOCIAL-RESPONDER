from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

Action = Literal["auto_reply", "ask_clarify", "escalate", "ignore"]


class Question(BaseModel):
    message_id: str
    content: str
    created_at: datetime
    film_id: str | None = None
    conversation_id: str | None = None
    parent_message_id: str | None = None
    conversation_history: str | None = None
    user_id: str | None = None
    platform: str | None = None
    topic: str | None = None
    sentiment: str | None = None
    priority: str | None = None
    spam: bool = False
    event_id: str | None = None

    @classmethod
    def from_event(cls, msg: dict) -> "Question":
        p = msg["payload"]
        return cls(
            **{k: p.get(k) for k in (
                "message_id", "content", "created_at", "film_id", "conversation_id",
                "parent_message_id", "conversation_history", "platform", "topic",
                "sentiment", "priority",
            )},
            user_id=p.get("social_user_id"),
            spam=bool(p.get("spam")),
            event_id=msg.get("event_id"),
        )


class Source(BaseModel):
    code: str                      # mã nguồn để trích dẫn, vd "KN001", "SCH003"
    table: str                     # Knowledge | QA | Schedule_History | Brand_Policy | Films | Episodes
    text: str
    score: float = 1.0
    valid_from: datetime | None = None
    valid_to: datetime | None = None


class Answer(BaseModel):
    message_id: str
    action: Action
    answer: str | None = None
    sources: list[str] = Field(default_factory=list)   # chỉ mã nguồn thực sự dùng
    confidence: float = 0.0
    reason: str = ""
    checks: list[str] = Field(default_factory=list)    # lỗi kiểm tra, rỗng là đạt
    llm_calls: int = 0
    latency_ms: int = 0
    steps: list[dict] = Field(default_factory=list)    # [{"step": str, "detail": str}]
