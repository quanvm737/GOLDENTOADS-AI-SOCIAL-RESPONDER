"""Hệ thống đối chứng (baseline) cho cùng tập test.

Chỉ tìm kiếm từ khóa trong nguồn còn hiệu lực và trả nguyên văn nguồn đứng đầu. Không có luật hiểu câu hỏi,
không hiểu ngữ cảnh hội thoại, không chọn lịch theo thời điểm, không AI, không kiểm tra. Dùng để cho thấy
phần giá trị mà các tầng còn lại của hệ thống đầy đủ mang lại.
"""
from app.models import Answer


class BaselineEngine:
    def __init__(self, kb):
        self.kb = kb

    def answer(self, q) -> Answer:
        sources = self.kb.search(q.content, q.film_id, q.created_at, topic=q.topic)
        if not sources:
            return Answer(message_id=q.message_id, action="escalate", reason="không có nguồn", answer="Đã chuyển nhân viên.")
        top = sources[0]
        return Answer(message_id=q.message_id, action="auto_reply", answer=top.text, sources=[top.code],
                      confidence=round(top.score, 2), reason="baseline: nguồn khớp nhất")
