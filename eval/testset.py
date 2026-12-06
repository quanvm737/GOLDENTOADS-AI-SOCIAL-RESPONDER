"""Tập test và bộ so sánh Expected/Actual.

Một ca test là một dict:
  {"id": "T001", "group": "facts", "question": "...", "film_id": null, "at": "2026-10-23T23:00:00",
   "history": null, "topic": null, "sentiment": null, "priority": null, "spam": false,
   "expect": {"action": "auto_reply",              # một giá trị hoặc danh sách giá trị chấp nhận được
              "sources_include": ["KB0003"],       # các mã nguồn bắt buộc có trong câu trả lời
              "sources_exclude": [],               # các mã nguồn không được xuất hiện
              "answer_contains": ["79.000"],       # chữ bắt buộc có (bỏ qua hoa thường, dấu phân cách nghìn)
              "answer_not_contains": ["50.000"],   # chữ không được có
              "min_confidence": 0.5},              # độ tin cậy tối thiểu
   "note": "vì sao kết quả mong đợi là vậy"}
"""
import json
import re
from pathlib import Path

ACTIONS = {"auto_reply", "ask_clarify", "escalate", "ignore"}
EXPECT_KEYS = {"action", "sources_include", "sources_exclude", "answer_contains", "answer_not_contains", "min_confidence"}


def fold(text) -> str:
    """Chuẩn hóa để so sánh chữ: hạ chữ thường, bỏ dấu phân cách hàng nghìn (79.000 = 79000), gộp khoảng trắng."""
    text = re.sub(r"(?<=\d)[.,](?=\d{3}(?!\d))", "", str(text or "").lower())
    return re.sub(r"\s+", " ", text).strip()


def load(path) -> list[dict]:
    cases = json.loads(Path(path).read_text(encoding="utf-8"))
    problems, seen = [], set()
    if not isinstance(cases, list) or not cases:
        raise ValueError("Tập test phải là một danh sách không rỗng")
    for i, c in enumerate(cases):
        name = c.get("id") if isinstance(c, dict) else None
        label = name or f"dòng {i + 1}"
        if not isinstance(c, dict) or not name or not c.get("question"):
            problems.append(f"{label}: thiếu id hoặc question")
            continue
        if name in seen:
            problems.append(f"{label}: id trùng")
        seen.add(name)
        expect = c.get("expect")
        if not isinstance(expect, dict) or not expect:
            problems.append(f"{label}: thiếu expect")
            continue
        unknown = set(expect) - EXPECT_KEYS
        if unknown:
            problems.append(f"{label}: expect có khóa lạ {sorted(unknown)}")
        wanted = expect.get("action")
        for a in ([wanted] if isinstance(wanted, str) else wanted or []):
            if a not in ACTIONS:
                problems.append(f"{label}: action không hợp lệ ({a})")
    if problems:
        raise ValueError("Tập test không hợp lệ:\n- " + "\n- ".join(problems) + " (id trùng hoặc thiếu expect/action)")
    return cases


def evaluate(case: dict, answer: dict, latency_ms=None, max_latency_ms=None) -> list[dict]:
    """So từng kỳ vọng với kết quả thật. Trả danh sách {check, expected, actual, pass}."""
    expect, out = case["expect"], []
    text, sources = fold(answer.get("answer")), answer.get("sources") or []

    def add(check, expected, actual, ok):
        out.append({"check": check, "expected": expected, "actual": actual, "pass": bool(ok)})

    if "action" in expect:
        wanted = expect["action"] if isinstance(expect["action"], list) else [expect["action"]]
        add("action", " hoặc ".join(wanted), answer.get("action"), answer.get("action") in wanted)
    if expect.get("sources_include"):
        missing = [s for s in expect["sources_include"] if s not in sources]
        add("sources_include", expect["sources_include"], sources, not missing)
    if expect.get("sources_exclude"):
        found = [s for s in expect["sources_exclude"] if s in sources]
        add("sources_exclude", f"không có {expect['sources_exclude']}", sources, not found)
    if expect.get("answer_contains"):
        missing = [w for w in expect["answer_contains"] if fold(w) not in text]
        add("answer_contains", expect["answer_contains"], answer.get("answer"), not missing)
    if expect.get("answer_not_contains"):
        found = [w for w in expect["answer_not_contains"] if fold(w) in text]
        add("answer_not_contains", f"không có {expect['answer_not_contains']}", answer.get("answer"), not found)
    if "min_confidence" in expect:
        add("min_confidence", f">= {expect['min_confidence']}", answer.get("confidence"),
            (answer.get("confidence") or 0) >= expect["min_confidence"])
    if max_latency_ms is not None:
        actual = latency_ms if latency_ms is not None else answer.get("latency_ms")
        add("max_latency_ms", f"<= {max_latency_ms} ms", actual, actual is not None and actual <= max_latency_ms)
    return out


def verdict(checks: list[dict]) -> str:
    return "PASS" if checks and all(c["pass"] for c in checks) else "FAIL"
