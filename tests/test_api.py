import json
import time

from fastapi.testclient import TestClient

from app.api import create_app
from app.models import Answer
from app.store import Store
from tests.test_store import event


class FakeEngine:
    def answer(self, q):
        if q.content == "boom":
            raise RuntimeError("x")
        return Answer(message_id=q.message_id, action="auto_reply", answer=q.content, confidence=1)


def client(tmp_path, store=None):
    return TestClient(create_app(FakeEngine(), store or Store(tmp_path / "a.db"), ingest=False))


def test_ask_and_fetch(tmp_path):
    with client(tmp_path) as c:
        r = c.post("/ask", json={"content": "chào"}).json()
        assert r["answer"]["answer"] == "chào"
        assert c.get(f"/answers/{r['question']['message_id']}").status_code == 200
        assert c.get("/answers/none").status_code == 404
        assert c.get("/stats").json()["total"] == 1


def test_empty_question_rejected(tmp_path):
    with client(tmp_path) as c:
        assert c.post("/ask", json={"content": "  "}).status_code == 422


def test_engine_error_escalates(tmp_path):
    with client(tmp_path) as c:
        assert c.post("/ask", json={"content": "boom"}).json()["answer"]["action"] == "escalate"


def test_pending_work_processed_on_start(tmp_path):
    s = Store(tmp_path / "a.db")
    s.save_event(event())
    with client(tmp_path, s) as c:
        for _ in range(50):
            if c.get("/answers/M1").status_code == 200:
                break
            time.sleep(0.05)
        assert c.get("/answers/M1").json()["answer"]["answer"] == "hi"


def test_two_screens_served(tmp_path):
    with client(tmp_path) as c:
        page = c.get("/").text
        assert "LumaPlay" in page and "/ask" in page
        assert 'id="report-filter"' in c.get("/admin").text


def test_answers_can_be_filtered(tmp_path):
    with client(tmp_path) as c:
        c.post("/ask", json={"content": "boom"})
        c.post("/ask", json={"content": "chào"})
        assert [r["answer"]["action"] for r in c.get("/answers?action=escalate").json()] == ["escalate"]
        assert len(c.get("/answers?reason=lỗi hệ thống").json()) == 1
        assert c.get("/stats").json()["by_reason"]["escalate"] == {"lỗi hệ thống": 1}


def test_insights_endpoint(tmp_path):
    with client(tmp_path) as c:
        for _ in range(3):
            c.post("/ask", json={"content": "gia hạn tự động thế nào", "film_id": "F1"})
        d = c.get("/insights").json()
        assert d["total"] == 3 and d["films"][0]["film_id"] == "F1"
        assert d["words"][0]["count"] == 3
        assert len(c.get("/answers?contains=gia hạn").json()) == 3 and c.get("/answers?contains=xyz").json() == []


def test_filtered_analytics_exports_and_evidence(tmp_path):
    import csv
    import io
    from openpyxl import load_workbook
    from app.models import Question
    from types import SimpleNamespace
    s = Store(tmp_path / 'analytics.db')
    q = Question(message_id='A1', content='=SUM(1,2)', film_id='F1', created_at='2026-10-23T10:00:00', platform='web')
    s.save_answer(q, Answer(message_id='A1', action='auto_reply', answer='Đáp án', sources=['KB1','MISSING'], confidence=.9, latency_ms=42))
    s.save_answer(q.model_copy(update={'message_id':'A2','film_id':'F2'}), Answer(message_id='A2', action='ignore'))
    (tmp_path/'knowledge.csv').write_text('source_id,content,valid_from,valid_to\nKB1,Fact,2026-01-01,2026-10-01\n',encoding='utf-8')
    engine = FakeEngine()
    engine.kb = SimpleNamespace(data_dir=str(tmp_path), set_admin=lambda rows: None)
    c = TestClient(create_app(engine,s,False))
    result = c.get('/analytics?film_id=F1').json()
    assert result['summary']['total'] == 1 and result['rows'][0]['message_id'] == 'A1'
    assert c.get('/analytics?start=bad').status_code == 422
    assert c.get('/analytics?start=2026-11-01&end=2026-10-01').status_code == 422
    content = c.get('/reports/export?film_id=F1&format=csv').content.decode('utf-8-sig')
    rows = list(csv.reader(io.StringIO(content)))
    assert 'exported_at' in rows[0][0] and len(rows)==3
    assert rows[2][2].startswith("'=")
    book = load_workbook(io.BytesIO(c.get('/reports/export?film_id=F1&format=xlsx').content))
    assert book['Responses'].max_row == 2 and book['Responses']['C2'].data_type != 'f'
    assert book['Report info']['A1'].value == 'exported_at'
    evidence = c.get('/analytics/evidence/A1').json()
    assert evidence['snapshot'] is False
    assert evidence['evidence'][0]['records'][0]['time_eligible'] is False
    assert evidence['evidence'][1]['found'] is False
    assert c.get('/analytics?film_id=missing').json()['summary']['total'] == 0


def test_answers_can_be_filtered_by_sender(tmp_path):
    store = Store(tmp_path / "s.db")
    from app.models import Question
    for mid, user in (("S1", "SOC1"), ("S2", "SOC2")):
        store.save_answer(Question(message_id=mid, content="hi", created_at="2026-10-23 10:00:00", user_id=user),
                          Answer(message_id=mid, action="auto_reply"))
    with client(tmp_path, store) as c:
        assert [r["question"]["message_id"] for r in c.get("/answers?user=SOC2").json()] == ["S2"]


def test_answers_filtered_by_film_topic_sentiment(tmp_path):
    store = Store(tmp_path / "t.db")
    from app.models import Question
    for mid, film, topic, sentiment in (("T1", "F1", "pricing", "neutral"), ("T2", "F2", "refund", "negative")):
        store.save_answer(Question(message_id=mid, content="hi", created_at="2026-10-23 10:00:00", film_id=film, topic=topic,
                                   sentiment=sentiment), Answer(message_id=mid, action="auto_reply"))
    with client(tmp_path, store) as c:
        ids = lambda q: [r["question"]["message_id"] for r in c.get("/answers?" + q).json()]
        assert ids("film_id=F2") == ["T2"] and ids("topic=pricing") == ["T1"] and ids("sentiment=negative&film_id=F2") == ["T2"]


def test_ask_keeps_the_sender_given_by_the_tester(tmp_path):
    with client(tmp_path) as c:
        c.post("/ask", json={"content": "xin chào", "user_id": "SOC9999", "platform": "tiktok"})
        row = c.get("/answers?user=SOC9999").json()[0]["question"]
        assert (row["user_id"], row["platform"]) == ("SOC9999", "tiktok")
        assert c.get("/answers?origin=social").json() == [] and len(c.get("/answers?origin=test").json()) == 1


def test_stats_carry_the_live_feed_status(tmp_path):
    with client(tmp_path) as c:
        assert set(c.get("/stats").json()["live"]) >= {"events", "per_minute", "last_event_age_s", "recent_new"}


def test_evaluation_page_lists_runs_and_reports(tmp_path):
    import json as _json, time as _time
    with client(tmp_path) as c:
        sets = c.get("/evaluation/testsets").json()
        assert any(s["name"] == "testset.mock.json" and s["cases"] > 0 for s in sets)
        assert c.post("/evaluation/run", json={"testset": "../app/api.py"}).status_code == 422       # chỉ nhận file trong eval/
        assert c.post("/evaluation/run", json={"testset": "testset.mock.json", "group": "khong-co"}).status_code == 422
        assert c.get("/evaluation/status").json()["state"] == "idle"
        assert c.post("/evaluation/run", json={"testset": "testset.mock.json"}).json()["state"] in ("running", "done")
        for _ in range(100):
            st = c.get("/evaluation/status").json()
            if st["state"] != "running":
                break
            _time.sleep(0.1)
        assert st["state"] == "done" and st["summary"]["total"] > 0 and st["results"][0]["checks"]
        assert set(st["metrics"]) == {"sources", "actions"} and set(st["metrics"]["actions"]["per_action"]) == {"auto_reply", "ask_clarify", "escalate", "ignore"}
        assert c.get("/stats").json()["total"] == 0                       # chạy đánh giá không lưu vào dashboard


def test_analyst_endpoint_answers_from_the_stored_data(tmp_path):
    import json as _json
    from tests.test_analyst import KB, Scripted, put
    store = Store(tmp_path / "an.db")
    put(store, 1, "Phim Một tập 1 khi nào", "F1", "auto_reply")
    engine = FakeEngine()
    engine.kb, engine.llm = KB(), Scripted(_json.dumps({"calls": [{"tool": "count", "args": {}}]}), "Có 1 câu hỏi.")
    with TestClient(create_app(engine, store, ingest=False)) as c:
        out = c.post("/analyst/ask", json={"question": "Có bao nhiêu câu?"}).json()
        assert out["verified"] and out["calls"][0]["result"]["total_questions"] == 1
        assert c.post("/analyst/ask", json={"question": ""}).status_code == 422
    with client(tmp_path) as c:                                       # engine không có AI
        assert c.post("/analyst/ask", json={"question": "x"}).status_code == 503


def test_evaluation_can_run_with_the_mock_model(tmp_path):
    import time as _time
    from pathlib import Path
    from app.engine import Engine
    from app.knowledge import KnowledgeBase
    from app.llm import MockLLM
    kb = KnowledgeBase.load(Path(__file__).parent.parent / "data" / "mock")
    with TestClient(create_app(Engine(kb, MockLLM()), Store(tmp_path / "m.db"), ingest=False)) as c:
        assert c.post("/evaluation/run", json={"testset": "testset.mock.json", "model": "mock", "compare": False}).json()["state"] == "running"
        for _ in range(100):
            st = c.get("/evaluation/status").json()
            if st["state"] != "running":
                break
            _time.sleep(0.1)
        assert st["state"] == "done" and st["meta"]["model"] == "mock" and st["summary"]["total"] > 0
        assert c.post("/evaluation/run", json={"testset": "testset.mock.json", "model": "gpt-x"}).status_code == 422
