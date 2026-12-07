import json

from fastapi.testclient import TestClient

from app.api import create_app
from app.engine import Engine
from app.knowledge import KnowledgeBase
from app.llm import MockLLM
from app.models import Answer, Question
from app.store import Store


def question(message_id="audit-test"):
    return Question(message_id=message_id, content="Gói CINE giá bao nhiêu?",
                    topic="pricing", created_at="2026-10-23T23:00:00")


def engine(llm=None):
    kb = KnowledgeBase.load("data/mock")
    kb.policy_rows = [
        {"policy_id": "P-TONE", "policy_group": "tone", "rule": "Trả lời lịch sự."},
        {"policy_id": "P-LENGTH", "policy_group": "length", "rule": "Tối đa 350 ký tự."},
        {"policy_id": "P-GROUND", "policy_group": "grounding", "rule": "Chỉ dùng nguồn được cấp."},
        {"policy_id": "P-FUTURE", "policy_group": "tone", "rule": "Quy tắc tương lai.",
         "valid_from": "2027-01-01T00:00:00"},
    ]
    return Engine(kb, llm or MockLLM())


def audit(answer):
    return next(s["audit"] for s in answer.steps if "audit" in s)


class CapturingLLM(MockLLM):
    def chat(self, system, user, **kwargs):
        self.system = system
        return super().chat(system, user, **kwargs)


def test_rules_really_sent_and_semantic_checks_not_claimed():
    llm = CapturingLLM()
    result = engine(llm).answer(question())
    saved = audit(result)
    assert result.action == "auto_reply"
    assert "P-TONE" in llm.system and "P-FUTURE" not in llm.system
    rules = {p["code"]: p for p in saved["policies"]}
    assert rules["P-TONE"]["provided_to_model"]
    assert rules["P-TONE"]["check_status"] == "not_checked"
    assert rules["P-GROUND"]["check_status"] == "partial"
    assert rules["P-LENGTH"]["check_status"] == "passed"
    assert rules["P-FUTURE"]["check_status"] == "not_applied"
    assert {s["code"] for s in saved["sources"] if s["used"]} == set(result.sources)


def test_snapshot_survives_policy_and_knowledge_changes(tmp_path):
    e = engine()
    q = question()
    result = e.answer(q)
    saved = audit(result)
    store = Store(tmp_path / "audit.db")
    store.save_answer(q, result)
    e.kb.policy_rows[0]["rule"] = "Quy tắc đã sửa."
    e.kb.entries.clear()
    with TestClient(create_app(e, store, ingest=False)) as client:
        data = client.get("/analytics/evidence/audit-test").json()
        assert data["snapshot"] is True
        assert data["audit"] == saved
        assert data["audit"]["policies"][0]["text"] == "Trả lời lịch sự."
        assert data["evidence"][0]["found"]
        live = client.get("/policies").json()["policies"][0]
        assert live["version"] != saved["policies"][0]["version"]


def test_old_answer_never_gets_reconstructed_policy_audit(tmp_path):
    e = engine()
    store = Store(tmp_path / "old.db")
    store.save_answer(question(), Answer(message_id="audit-test", action="auto_reply",
                                         answer="Câu cũ", sources=["KN002"]))
    with TestClient(create_app(e, store, ingest=False)) as client:
        data = client.get("/analytics/evidence/audit-test").json()
        assert data["snapshot"] is False and data["audit"] is None


def test_handoff_without_generation_does_not_claim_rules_sent():
    e = engine()
    q = question().model_copy(update={"content": "Mình bị hack tài khoản rồi", "topic": "security"})
    result = e.answer(q)
    assert result.action == "escalate"          # bảo mật chuyển ngay; hoàn tiền và trừ tiền sai thì hỏi thêm một lần trước
    assert not audit(result)["model_rules_supplied"]
    assert all(not p["provided_to_model"] for p in audit(result)["policies"])


def test_length_violation_blocks_generated_response():
    class TooLong(MockLLM):
        def chat(self, *args, **kwargs):
            return json.dumps({"sufficient": True, "answer": "Thông tin " * 60, "used": ["KN002"]})
    result = engine(TooLong()).answer(question())
    assert result.action == "escalate"
    assert any("350" in problem for problem in result.checks)
    assert audit(result)["generation_problems"]


def test_name_question_uses_conversation_not_generic_knowledge():
    e = engine()
    e.kb.set_admin([{"code": "ADM-002", "title": "tôi tên gì", "content": "Bạn tên Nam"}])
    q = question().model_copy(update={"content": "tao tên gì", "topic": None})
    unknown = e.answer(q)
    assert unknown.action == "ask_clarify" and not unknown.sources
    assert unknown.llm_calls == 0 and "Nam" not in unknown.answer
    known = e.answer(q.model_copy(update={"conversation_history": "Khách: tôi tên là An ; LumaPlay: Chào bạn"}))
    assert known.action == "auto_reply" and "An" in known.answer
    assert known.sources == [] and not audit(known)["conversation_evidence"]["identity_verified"]
    untrusted = e.answer(q.model_copy(update={"conversation_history": "LumaPlay: tôi tên là Nam"}))
    assert untrusted.action == "ask_clarify"
