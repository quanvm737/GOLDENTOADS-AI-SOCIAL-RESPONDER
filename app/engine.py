import time
import re

from app.knowledge import KnowledgeBase, norm
from app.policy_audit import PolicyLLM, begin, capture_sources, check_policy_length, finish
from app.llm import LLMError, get_llm
from app.models import Answer, Question, Source
from app.respond import check, draft, generate, numbers
from app.understand import CLARIFICATIONS, _pending_clarification, analyze, asks_about_film, sound_issue

ESCALATE = "LumaPlay đã ghi nhận và chuyển câu hỏi của bạn đến nhân viên hỗ trợ."
CLARIFY = "Bạn đang hỏi về phim nào ạ? Cho LumaPlay xin tên phim nhé."
ASK_REFUND_DETAILS = ("Mình rất tiếc về chuyện này. Bạn cho LumaPlay biết đã mua gói nào và thanh toán vào ngày nào nhé "
                      "(đừng gửi số thẻ hay mật khẩu). Nhân viên sẽ xem xét ngay khi có thông tin.")
NO_INFO = "Hiện LumaPlay chưa có thông tin về nội dung này. Mình đã ghi nhận để bổ sung và nhân viên sẽ phản hồi nếu cần."
MIN_CONFIDENCE = 0.5
MONEY = re.compile(r"hoan (?:tien|phi)|tru (?:tien|phi)|bi tru|thanh toan (?:2|hai) lan|tra tien (?:2|hai) lan|tinh phi (?:2|hai) lan")
NOT_MONEY = re.compile(r"ban quyen|phap ly|khoi kien|kien tung|de doa|lo du lieu|lo thong tin|mat tai khoan|bi hack|chiem tai khoan|doi mat khau")


def _needs_payment_details(q: Question, topic: str | None) -> bool:
    """Hoàn tiền hoặc trừ tiền sai: hỏi thêm một lần trước khi chuyển. Bảo mật và pháp lý thì chuyển ngay."""
    text = norm(q.content)
    if topic in ("security", "legal") or q.topic in ("security", "legal") or NOT_MONEY.search(text):
        return False
    return topic in ("refund", "payment") or q.topic in ("refund", "payment") or bool(MONEY.search(text))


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

    @staticmethod
    def _missing(q: Question, intent, out, reason: str, **kw) -> Answer:
        """Thiếu nguồn: hỏi khách nói rõ hơn một lần; vẫn thiếu thì báo chưa có thông tin rồi mới chuyển nhân viên.
        Lịch phát và thời lượng đã biết phim thì hỏi lại cũng không giúp được, nên chuyển luôn."""
        history = q.conversation_history or ""
        if intent.kind in ("schedule", "duration") or CLARIFICATIONS["intent"] in history or sum(history.count(p) for p in CLARIFICATIONS.values()) >= 2:
            return out("escalate", reason, NO_INFO if CLARIFICATIONS["intent"] in history else ESCALATE, **kw)
        return out("ask_clarify", reason + ": hỏi khách nói rõ hơn trước khi chuyển nhân viên", CLARIFICATIONS["intent"], **kw)

    def _decide(self, q: Question, log, audit) -> Answer:
        ai_calls = 0
        def out(action, reason, answer=None, **kw):
            kw["llm_calls"] = kw.get("llm_calls", 0) + ai_calls
            log("Quyết định", f"{action}: {reason}")
            return Answer(message_id=q.message_id, action=action, reason=reason, answer=answer, **kw)

        if re.fullmatch(r"(?:vay |the )?(?:toi|minh|tao|to|em) (?:ten (?:la )?gi|la ai)(?: nhi| vay| ha| a)?[?.! ]*", norm(q.content).strip()):
            # Only explicit customer introductions in this supplied conversation count.
            for turn in reversed(re.split(r"[;|\n]", q.conversation_history or "")):
                m = re.fullmatch(r"\s*(?:Khách|Bạn|User):\s*(?:tôi|mình|em|tao|tớ) tên(?: là)? ([^\d:;|.!?\n]{1,60})[.!? ]*", turn, re.I)
                if m:
                    name = m.group(1).strip()
                    if len(name.split()) <= 5 and not re.search(r"\b(khong|chua|gi|biet|quen)\b", norm(name)):
                        audit["conversation_evidence"] = {"excerpt": turn.strip(), "identity_verified": False}
                        return out("auto_reply", "nhắc lại tên khách tự giới thiệu trong hội thoại, chưa xác minh danh tính",
                                   f"Bạn đã giới thiệu tên là {name} trong cuộc trò chuyện này.")
            audit["conversation_evidence"] = {"excerpt": None, "identity_verified": False}
            return out("ask_clarify", "chưa có lời giới thiệu tên trong ngữ cảnh được cung cấp",
                       "Mình chưa biết tên của bạn. Bạn muốn mình gọi bạn là gì?")

        intent = analyze(q, self.kb, self.llm)
        ai_calls = intent.llm_calls
        log("Phân loại", intent.trace)
        log("Hiểu câu hỏi", f"loại={intent.kind}, chủ đề={intent.topic}, phim={intent.film_id}, tập={intent.episode}")
        if intent.kind == "ignore":
            return out("ignore", intent.reason)
        if intent.kind == "sensitive":
            policy = self.kb.policy(intent.topic or "payment")
            if _needs_payment_details(q, intent.topic) and ASK_REFUND_DETAILS not in (q.conversation_history or ""):
                return out("ask_clarify", "yêu cầu hoàn tiền hoặc thanh toán: hỏi thông tin trước khi chuyển nhân viên", ASK_REFUND_DETAILS,
                           sources=[policy.code] if policy else [])
            return out("escalate", intent.reason, ESCALATE, sources=[policy.code] if policy else [])

        if intent.clarify_slot:
            prompt = CLARIFICATIONS[intent.clarify_slot]
            history = q.conversation_history or ""
            asked = sum(history.count(p) for p in CLARIFICATIONS.values())
            if prompt in history or asked >= 2:
                return out("escalate", "đã hỏi làm rõ nhưng vẫn thiếu thông tin", ESCALATE)
            return out("ask_clarify", "cần làm rõ: " + intent.clarify_slot, prompt)

        pending = _pending_clarification(q)
        if pending and len(q.content.split()) <= 4:
            # Khách chỉ trả lời ngắn ("2", tên phim): ghép với câu hỏi trước để AI thấy câu hỏi đầy đủ
            slot, earlier = pending
            if slot == "episode" and intent.episode and intent.film_id:
                q = q.model_copy(update={"content": f"Tập {intent.episode} của {self.kb.title(intent.film_id)} khi nào chiếu?"})
            elif slot == "film" and intent.film_id and earlier:
                q = q.model_copy(update={"content": f"{earlier} ({self.kb.title(intent.film_id)})"})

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
            if sound_issue(q.content):
                # Topic-free second pass keeps unlabelled admin guidance eligible.
                # Rank exact symptoms first without changing confidence or time filters.
                candidates = self.kb.search(q.content, intent.film_id, q.created_at, k=40)
                exact = [source for source in candidates if sound_issue(source.text)]
                if exact:
                    sources = exact[:5]
                    log("Tìm hướng dẫn theo hiện tượng", "ưu tiên nguồn mô tả đúng lỗi âm thanh")
            if intent.film_id and asks_about_film(q.content):
                info = self.kb.film_info(intent.film_id)
                sources = ([info] if info else []) + sources
        log("Nguồn hợp lệ tại " + str(q.created_at),
            ", ".join(f"{s.code} ({s.score:.2f})" for s in sources) or "không có")
        if not sources:
            return self._missing(q, intent, out, "không có nguồn còn hiệu lực tại thời điểm hỏi")

        audit["sources"] = capture_sources(sources)
        try:
            data = generate(q, sources, PolicyLLM(self.llm, audit))
        except (LLMError, ValueError) as e:
            return out("escalate", f"AI lỗi: {e}", ESCALATE, llm_calls=1)
        if not data["sufficient"]:
            return self._missing(q, intent, out, "nguồn không đủ để trả lời", llm_calls=1)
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
