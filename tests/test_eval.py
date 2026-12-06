import json

import pytest

from eval.testset import evaluate, fold, load, verdict


def answer(**kw):
    base = {"action": "auto_reply", "answer": "Gói CINE có giá 79.000đ/tháng.", "sources": ["KB0003", "QA-5"], "confidence": 0.9}
    return {**base, **kw}


def checks(expect, **kw):
    return {c["check"]: c for c in evaluate({"id": "T", "question": "q", "expect": expect}, answer(**kw))}


def test_fold_ignores_case_spacing_and_thousand_separators():
    assert fold("Giá  79.000đ/tháng") == fold("giá 79000đ/tháng") == "giá 79000đ/tháng"
    assert fold("1.5 triệu") == "1.5 triệu"             # dấu chấm thập phân giữ nguyên


def test_passing_case_reports_expected_and_actual():
    got = checks({"action": "auto_reply", "sources_include": ["KB0003"], "answer_contains": ["79.000"]})
    assert all(c["pass"] for c in got.values()) and got["action"]["expected"] == "auto_reply" and got["action"]["actual"] == "auto_reply"


@pytest.mark.parametrize("expect,failing", [
    ({"action": "escalate"}, "action"),
    ({"sources_include": ["KB0009"]}, "sources_include"),
    ({"sources_exclude": ["QA-5"]}, "sources_exclude"),
    ({"answer_contains": ["129.000"]}, "answer_contains"),
    ({"answer_not_contains": ["79.000"]}, "answer_not_contains"),
    ({"min_confidence": 0.95}, "min_confidence"),
])
def test_each_expectation_can_fail_on_its_own(expect, failing):
    got = checks(expect)
    assert [name for name, c in got.items() if not c["pass"]] == [failing]
    assert got[failing]["actual"] is not None


def test_action_can_accept_several_values():
    assert checks({"action": ["escalate", "ask_clarify"]}, action="ask_clarify")["action"]["pass"]


def test_latency_limit_is_checked_when_given():
    case = {"id": "T", "question": "q", "expect": {"action": "auto_reply"}}
    slow = [c["check"] for c in evaluate(case, answer(latency_ms=3000), max_latency_ms=2000) if not c["pass"]]
    assert slow == ["max_latency_ms"]
    assert all(c["pass"] for c in evaluate(case, answer(latency_ms=900), max_latency_ms=2000))


def test_verdict_is_pass_only_if_every_check_passes():
    assert verdict([{"pass": True}, {"pass": True}]) == "PASS" and verdict([{"pass": True}, {"pass": False}]) == "FAIL"


def test_load_validates_the_test_set(tmp_path):
    good = [{"id": "A", "question": "hỏi", "expect": {"action": "ignore"}}]
    path = tmp_path / "ok.json"
    path.write_text(json.dumps(good), encoding="utf-8")
    assert load(path)[0]["id"] == "A"
    for bad, text in (([{"id": "A", "question": "x"}], "expect"), ([{"id": "A", "question": "x", "expect": {}},
                      {"id": "A", "question": "y", "expect": {"action": "ignore"}}], "trùng"),
                      ([{"id": "A", "question": "x", "expect": {"action": "bay"}}], "action")):
        p = tmp_path / "bad.json"
        p.write_text(json.dumps(bad), encoding="utf-8")
        with pytest.raises(ValueError, match=text):
            load(p)
