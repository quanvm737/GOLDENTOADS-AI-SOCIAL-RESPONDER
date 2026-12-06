import time

from app.knowledge import KnowledgeBase, question_parts
from app.llm import LLMError, get_llm
from app.models import Answer, Question, Source
from app.respond import check, draft, generate, numbers
from app.understand import Intent, analyze, asks_about_film

ESCALATE = "LumaPlay đã ghi nhận và chuyển câu hỏi của bạn đến nhân viên hỗ trợ."
CLARIFY = "Bạn đang hỏi về phim nào ạ? Cho LumaPlay xin tên phim nhé."
MIN_CONFIDENCE = 0.5


class Engine:
    def __init__(self, kb: KnowledgeBase, llm):
        self.kb = kb
        self.llm = llm

    def answer(self, q: Question) -> Answer:
        start = time.perf_counter()
        steps: list[dict] = []
        result = self._decide(q, lambda name, detail: steps.append({"step": name, "detail": str(detail)}))
        result.steps = steps
        result.latency_ms = int((time.perf_counter() - start) * 1000)
        return result

    def draft(self, q: Question) -> dict:
        """Nháp cho nhân viên duyệt. Khác answer(): ca nhạy cảm cũng được soạn, và luôn cần người xem trước khi gửi."""
        intent = analyze(q, self.kb)
        sources = _draft_sources(self.kb, q, intent)
        data = draft(q, sources, self.llm)
        by_code = {s.code: s for s in sources}
        used = [c for c in data["used"] if c in by_code]
        text = data["draft"]
        # Con số chính khách nêu (vd "phần 2") được phép lặp lại trong nháp
        asked = numbers(q.content) | ({intent.episode} if intent.episode else set())
        warnings = [p for p in check(text, used or list(by_code), sources, None)
                    if p not in ("không trích nguồn nào", "câu trả lời trống")
                    and not (p.startswith("số không có trong nguồn: ") and int(p.rsplit(": ", 1)[1]) in asked)]
        if len(text) > 350:
            warnings.append(f"dài {len(text)} ký tự, chính sách POL007 giới hạn 350")
        return {"draft": text, "enough": data["enough"], "sources": used, "warnings": warnings,
                "offered": [s.code for s in sources]}

    def _decide(self, q: Question, log) -> Answer:
        def out(action, reason, answer=None, **kw):
            log("Quyết định", f"{action}: {reason}")
            return Answer(message_id=q.message_id, action=action, reason=reason, answer=answer, **kw)

        intent = analyze(q, self.kb)
        log("Hiểu câu hỏi", f"loại={intent.kind}, chủ đề={intent.topic}, phim={intent.film_id}, tập={intent.episode}")
        if intent.kind == "ignore":
            return out("ignore", intent.reason)
        if intent.kind == "sensitive":
            policy = self.kb.policy(intent.topic or "payment")
            return out("escalate", intent.reason, ESCALATE, sources=[policy.code] if policy else [])

        parts = question_parts(q.content)
        evidence: list[tuple[str, list[Source]]] = []
        for part in parts:
            part_question, part_intent = q, intent
            if len(parts) > 1:
                part_question = q.model_copy(update={"content": part + "?", "film_id": intent.film_id, "topic": None})
                part_intent = analyze(part_question, self.kb)
            if part_intent.kind in ("schedule", "duration") and not part_intent.film_id:
                if CLARIFY in (q.conversation_history or ""):
                    return out("escalate", "đã hỏi lại mà vẫn chưa rõ phim", ESCALATE)
                return out("ask_clarify", "chưa biết phim nào", CLARIFY)
            evidence.append((part, self._sources(part_question, part_intent)))
        all_sources = {source.code: source for _, sources in evidence for source in sources}
        log("Nguồn hợp lệ tại " + str(q.created_at),
            ", ".join(f"{s.code} ({s.score:.2f})" for s in all_sources.values()) or "không có")
        if any(not sources for _, sources in evidence):
            return out("escalate", "không có nguồn còn hiệu lực tại thời điểm hỏi", ESCALATE)

        try:
            data = generate(q, evidence, self.llm)
        except (LLMError, ValueError) as e:
            return out("escalate", f"AI lỗi: {e}", ESCALATE, llm_calls=1)
        if not data["sufficient"]:
            return out("escalate", "nguồn không đủ để trả lời", ESCALATE, llm_calls=data["llm_calls"])
        problems = data["checks"]
        log("Kiểm tra", "; ".join(problems) or "đạt")
        if problems:
            return out("escalate", "câu trả lời không qua kiểm tra", ESCALATE, checks=problems, llm_calls=1)
        selected = data["selected"]
        score = min(s.score for s in selected)
        confidence = round(score, 2)
        if score < MIN_CONFIDENCE:
            return out("escalate", "độ tin cậy thấp", ESCALATE, confidence=confidence, llm_calls=1)
        return out("auto_reply", "trả lời theo nguồn", data["answer"],
                   sources=list(dict.fromkeys(s.code for s in selected)), confidence=confidence, llm_calls=1)

    def _sources(self, q: Question, intent: Intent) -> list[Source]:
        if intent.kind == "schedule":
            return self.kb.schedule(intent.film_id, intent.episode, q.created_at)
        if intent.kind == "duration":
            info = self.kb.film_info(intent.film_id, need_runtime=True)
            return [info] if info else []
        sources = self.kb.search(q.content, intent.film_id, q.created_at, topic=intent.topic)
        if intent.film_id and asks_about_film(q.content):
            info = self.kb.film_info(intent.film_id)
            if info:
                sources.insert(0, info)
        return sources


def _draft_sources(kb: KnowledgeBase, q: Question, intent) -> list[Source]:
    film_id = intent.film_id or kb.find_film(q.film_id, q.content)
    if intent.kind == "schedule" and film_id:
        sources = kb.schedule(film_id, intent.episode, q.created_at)
    else:
        sources = kb.search(q.content, film_id, q.created_at, topic=intent.topic or q.topic)
        info = kb.film_info(film_id, need_runtime=intent.kind == "duration") if film_id else None
        if info and (intent.kind == "duration" or asks_about_film(q.content)):
            sources.insert(0, info)
    policy = kb.policy(intent.topic or q.topic or "")
    return sources + ([policy] if policy else [])


def build_engine(settings) -> Engine:
    return Engine(KnowledgeBase.load(settings.data_dir), get_llm(settings))
