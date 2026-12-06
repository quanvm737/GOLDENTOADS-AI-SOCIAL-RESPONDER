import csv
import json

import pytest
from fastapi.testclient import TestClient

from app.api import create_app
from app.models import Answer
from app.store import Store
from eval.harness import ApiRunner, EngineRunner, compare, run, write_reports

CASES = [
    {"id": "A", "group": "facts", "question": "Gói CINE giá bao nhiêu?", "at": "2026-10-23T23:00:00",
     "expect": {"action": "auto_reply", "answer_contains": ["79.000"], "sources_include": ["KB3"]}, "note": "giá từ KB3"},
    {"id": "B", "group": "policy", "question": "Cho mình xin hoàn tiền", "at": "2026-10-23T23:00:00", "topic": "refund",
     "expect": {"action": "escalate"}, "note": "hoàn tiền phải chuyển người"},
    {"id": "C", "group": "facts", "question": "Gói PLUS giá bao nhiêu?", "at": "2026-10-23T23:00:00",
     "expect": {"action": "auto_reply", "answer_contains": ["999.999"]}, "note": "cố ý sai để thấy FAIL"},
]


class FakeEngine:
    """Trả lời theo từ khóa, đủ để kiểm tra bộ chạy test mà không cần dữ liệu thật hay AI."""
    def answer(self, q):
        if "hoàn tiền" in q.content:
            return Answer(message_id=q.message_id, action="escalate", reason="nhạy cảm", llm_calls=0)
        return Answer(message_id=q.message_id, action="auto_reply", answer="Gói có giá 79.000đ/tháng.", sources=["KB3"], confidence=0.9, llm_calls=1)


def test_engine_runner_marks_pass_and_fail_with_expected_vs_actual():
    result = run(CASES, EngineRunner(FakeEngine()))
    status = {r["id"]: r["verdict"] for r in result["results"]}
    assert status == {"A": "PASS", "B": "PASS", "C": "FAIL"}
    bad = next(r for r in result["results"] if r["id"] == "C")
    failed = [c for c in bad["checks"] if not c["pass"]]
    assert failed[0]["check"] == "answer_contains" and "79.000" in failed[0]["actual"]
    s = result["summary"]
    assert (s["total"], s["passed"], s["failed"]) == (3, 2, 1) and s["by_group"]["facts"] == {"total": 2, "passed": 1}
    assert s["llm_calls"] == 2


def test_api_runner_uses_the_real_endpoint_without_saving_anything(tmp_path):
    store = Store(tmp_path / "e.db")
    with TestClient(create_app(FakeEngine(), store, ingest=False)) as c:
        result = run(CASES, ApiRunner("http://testserver", client=c))
        assert {r["id"]: r["verdict"] for r in result["results"]} == {"A": "PASS", "B": "PASS", "C": "FAIL"}
        assert store.stats()["total"] == 0                       # chạy test không làm bẩn dashboard (dry_run)


def test_a_crashing_engine_is_a_fail_not_an_abort():
    class Boom:
        def answer(self, q):
            raise RuntimeError("hỏng")
    result = run(CASES[:1], EngineRunner(Boom()))
    assert result["results"][0]["verdict"] == "FAIL" and "hỏng" in result["results"][0]["error"]


def test_reports_are_written_in_three_formats(tmp_path):
    result = run(CASES, EngineRunner(FakeEngine()), meta={"engine": "fake", "testset": "mini.json"})
    paths = write_reports(result, tmp_path, "mini")
    md = paths["md"].read_text(encoding="utf-8")
    assert "Test Report" in md and "FAIL" in md and "PASS" in md and "Expected" in md and "Actual" in md and "C" in md
    rows = list(csv.DictReader(paths["csv"].open(encoding="utf-8-sig")))
    assert {r["id"]: r["verdict"] for r in rows} == {"A": "PASS", "B": "PASS", "C": "FAIL"} and "expected_action" in rows[0]
    assert json.loads(paths["json"].read_text(encoding="utf-8"))["summary"]["failed"] == 1


def test_compare_shows_both_engines_side_by_side():
    full = run(CASES, EngineRunner(FakeEngine()))
    class AlwaysAnswer:
        def answer(self, q):
            return Answer(message_id=q.message_id, action="auto_reply", answer="79.000đ", sources=["KB3"], confidence=1)
    base = run(CASES, EngineRunner(AlwaysAnswer()))
    table = compare({"Đầy đủ": full, "Baseline": base})
    assert table["groups"]["policy"] == {"Đầy đủ": "1/1", "Baseline": "0/1"} and table["overall"]["Baseline"] == "1/3"


def test_baseline_has_no_rules_so_it_answers_a_refund_request_from_the_nearest_source():
    from pathlib import Path
    from app.knowledge import KnowledgeBase
    from app.models import Question
    from eval.baseline import BaselineEngine
    kb = KnowledgeBase.load(Path(__file__).parent.parent / "data" / "mock")
    base = BaselineEngine(kb)
    refund = base.answer(Question(message_id="b", content="Cho mình xin hoàn tiền", created_at="2026-10-23 10:00:00", topic="refund"))
    price = base.answer(Question(message_id="b2", content="Gói CINE giá bao nhiêu?", created_at="2026-10-23 10:00:00", topic="pricing"))
    assert price.action == "auto_reply" and price.sources and "69000" in price.answer          # tìm đúng nguồn giá
    assert refund.reason in ("không có nguồn", "baseline: nguồn khớp nhất")


def test_command_line_runs_a_test_set_and_exits_with_the_pass_rate(tmp_path):
    from eval.run_tests import main
    cases = [{"id": "A", "group": "facts", "question": "Gói CINE giá bao nhiêu vậy ad?", "at": "2026-10-23T23:00:00", "topic": "pricing",
              "expect": {"action": "auto_reply", "answer_contains": ["69000"]}},
             {"id": "B", "group": "ignore", "question": "😍😍😍", "expect": {"action": "ignore"}}]
    path = tmp_path / "set.json"
    path.write_text(json.dumps(cases, ensure_ascii=False), encoding="utf-8")
    args = ["--testset", str(path), "--data", "data/mock", "--llm", "mock", "--out", str(tmp_path), "--name", "r", "--compare"]
    assert main(args + ["--min-pass", "1"]) == 0
    assert "So sánh" in (tmp_path / "r.md").read_text(encoding="utf-8") and (tmp_path / "r.csv").exists()
    path.write_text(json.dumps(cases + [{"id": "C", "question": "Gói CINE giá bao nhiêu?", "expect": {"action": "ignore"}}]), encoding="utf-8")
    assert main(args + ["--min-pass", "1"]) == 1                    # một ca FAIL thì đợt chạy bị coi là chưa đạt
