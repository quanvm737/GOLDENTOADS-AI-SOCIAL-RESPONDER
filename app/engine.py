import time

from app.knowledge import KnowledgeBase, question_parts
from app.policy_audit import PolicyLLM, begin, capture_sources, check_policy_length, finish
from app.llm import LLMError, get_llm
from app.models import Answer, Question, Source
from app.respond import check, draft, generate, numbers
from app.understand import CLARIFICATIONS, analyze, asks_about_film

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
        audit = begin(self.kb, q)
        result = self._decide(q, lambda name, detail: steps.append({"step": name, "detail": str(detail)}), audit)
        steps.append({"step": "Dấu vết kiểm chứng", "detail": "Bản chụp quy tắc và nguồn tại lúc xử lý", "audit": finish(audit, result)})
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

    def _decide(self, q: Question, log, audit) -> Answer:
        ai_calls = 0
        def out(action, reason, answer=None, **kw):
            kw["llm_calls"] = kw.get("llm_calls", 0) + ai_calls
            log("Quyết định", f"{action}: {reason}")
            return Answer(message_id=q.message_id, action=action, reason=reason, answer=answer, **kw)

        intent = analyze(q, self.kb, self.llm)
        ai_calls = intent.llm_calls
        log("Phân loại", intent.trace)
        log("Hiểu câu hỏi", f"loại={intent.kind}, chủ đề={intent.topic}, phim={intent.film_id}, tập={intent.episode}")
        if intent.kind == "ignore":
            return out("ignore", intent.reason)
        if intent.kind == "sensitive":
            policy = self.kb.policy(intent.topic or "payment")
            return out("escalate", intent.reason, ESCALATE, sources=[policy.code] if policy else [])

        if intent.clarify_slot:
            prompt = CLARIFICATIONS[intent.clarify_slot]
            history = q.conversation_history or ""
            asked = sum(history.count(p) for p in CLARIFICATIONS.values())
            if prompt in history or asked >= 2:
                return out("escalate", "đã hỏi làm rõ nhưng vẫn thiếu thông tin", ESCALATE)
            return out("ask_clarify", "cần làm rõ: " + intent.clarify_slot, prompt)

        sources: list[Source]
        if intent.kind in ("schedule", "duration"):
            if not intent.film_id:
                if CLARIFY in (q.conversation_history or ""):
                    return out("escalate", "đã hỏi lại mà vẫn chưa rõ phim", ESCALATE)
                return out("ask_clarify", "chưa biết phim nào", CLARIFY)
            if intent.kind == "schedule":
                sources = self.kb.schedule(intent.film_id, intent.episode, q.created_at)
            else:
                info = self.kb.film_info(intent.film_id, need_runtime=True)
                sources = [info] if info else []
        else:
            sources = self.kb.search(q.content, intent.film_id, q.created_at, topic=intent.topic)
            if intent.film_id and asks_about_film(q.content):
                info = self.kb.film_info(intent.film_id)
                sources = ([info] if info else []) + sources
        if intent.kind in ("schedule", "duration"):
            answer_parts = [(q.content, sources)]
        else:
            subquestions = question_parts(q.content)
            if len(subquestions) == 1:
                answer_parts = [(q.content, sources)]
            else:
                answer_parts = []
                for subquestion in subquestions:
                    part_sources = self.kb.search(
                        subquestion, intent.film_id, q.created_at, topic=intent.topic
                    )
                    if intent.film_id and asks_about_film(subquestion):
                        info = self.kb.film_info(intent.film_id)
                        if info:
                            part_sources = [info] + part_sources
                    answer_parts.append((subquestion, part_sources))
                sources = list({s.code: s for _, group in answer_parts for s in group}.values())
        log("Nguồn hợp lệ tại " + str(q.created_at),
            ", ".join(f"{s.code} ({s.score:.2f})" for s in sources) or "không có")
        if not sources:
            return out("escalate", "không có nguồn còn hiệu lực tại thời điểm hỏi", ESCALATE)

        audit["sources"] = capture_sources(sources)
        try:
            data = generate(q, answer_parts, PolicyLLM(self.llm, audit))
        except (LLMError, ValueError) as e:
            return out("escalate", f"AI lỗi: {e}", ESCALATE, llm_calls=1)
        if not data["sufficient"]:
            return out("escalate", "nguồn không đủ để trả lời", ESCALATE,
                       llm_calls=data.get("llm_calls", 0))
        if data.get("checks"):
            audit["generation_checked"] = True
            audit["generation_problems"] = data["checks"]
            return out("escalate", "trích đoạn không hợp lệ", ESCALATE,
                       checks=data["checks"], llm_calls=data.get("llm_calls", 0))
        if not data.get("answer") or not data.get("used"):
            return out("escalate", "AI không trả về trích đoạn hợp lệ", ESCALATE,
                       checks=["thiếu câu trả lời hoặc nguồn được chọn"],
                       llm_calls=data.get("llm_calls", 0))
        problems = check(data["answer"], data["used"], sources, intent.episode)
        problems.extend(check_policy_length(audit, data["answer"]))
        audit["generation_checked"] = True
        audit["generation_problems"] = problems
        log("Kiểm tra", "; ".join(problems) or "đạt")
        if problems:
            return out("escalate", "câu trả lời không qua kiểm tra", ESCALATE, checks=problems, llm_calls=1)
        used = [s for s in sources if s.code in data["used"]]
        confidence = round(max(s.score for s in used), 2)
        if confidence < MIN_CONFIDENCE:
            return out("escalate", "độ tin cậy thấp", ESCALATE, confidence=confidence, llm_calls=1)
        return out("auto_reply", "trả lời theo nguồn", data["answer"],
                   sources=[s.code for s in used], confidence=confidence, llm_calls=1)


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
