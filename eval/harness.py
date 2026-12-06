"""Chạy tập test trên hệ thống thật và lập Test Report (Expected / Actual / PASS / FAIL)."""
import csv
import json
import statistics
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from app.models import Question
from eval.testset import evaluate, verdict

FIELDS = ("topic", "sentiment", "priority")


class EngineRunner:
    """Gọi thẳng engine trong cùng tiến trình (cùng mã với API)."""
    def __init__(self, engine, name="engine"):
        self.engine, self.name = engine, name

    def ask(self, case: dict) -> dict:
        q = Question(message_id=f"EVAL-{case['id']}", content=case["question"], created_at=case.get("at") or "2026-10-23T23:00:00",
                     film_id=case.get("film_id"), conversation_history=case.get("history"), spam=bool(case.get("spam")),
                     **{k: case.get(k) for k in FIELDS})
        return self.engine.answer(q).model_dump(mode="json")


class ApiRunner:
    """Gọi API thật qua HTTP (POST /ask, dry_run để không lưu gì vào dashboard)."""
    def __init__(self, base_url, client=None, name="api"):
        import httpx
        self.name, self.base = name, base_url.rstrip("/")
        self.client = client or httpx.Client(timeout=90)

    def ask(self, case: dict) -> dict:
        body = {"content": case["question"], "film_id": case.get("film_id"), "created_at": case.get("at"),
                "conversation_history": case.get("history"), "spam": bool(case.get("spam")), "dry_run": True,
                **{k: case.get(k) for k in FIELDS}}
        r = self.client.post(f"{self.base}/ask", json=body)
        r.raise_for_status()
        return r.json()["answer"]


def _commit() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=5).stdout.strip() or None
    except Exception:
        return None


def run_case(case: dict, runner, max_latency_ms=None) -> dict:
    start, error, answer = time.perf_counter(), None, {}
    try:
        answer = runner.ask(case)
    except Exception as e:                               # engine hỏng thì ca đó FAIL, không làm dừng cả đợt
        error = f"{type(e).__name__}: {e}"
    elapsed = round((time.perf_counter() - start) * 1000)
    checks = evaluate(case, answer, latency_ms=elapsed, max_latency_ms=max_latency_ms) if not error else \
        [{"check": "chạy được", "expected": "không lỗi", "actual": error, "pass": False}]
    return {"id": case["id"], "group": case.get("group", ""), "question": case["question"], "at": case.get("at"),
            "film_id": case.get("film_id"), "history": case.get("history"), "expect": case["expect"], "note": case.get("note", ""),
            "actual": {k: answer.get(k) for k in ("action", "answer", "sources", "confidence", "reason")} if answer else {},
            "checks": checks, "verdict": verdict(checks), "error": error, "elapsed_ms": elapsed, "llm_calls": answer.get("llm_calls") or 0}


def run(cases: list[dict], runner, max_latency_ms=None, workers: int = 1, meta: dict | None = None) -> dict:
    started = datetime.now()
    if workers > 1:
        with ThreadPoolExecutor(workers) as pool:
            results = list(pool.map(lambda c: run_case(c, runner, max_latency_ms), cases))
    else:
        results = [run_case(c, runner, max_latency_ms) for c in cases]
    groups: dict[str, dict] = {}
    for r in results:
        g = groups.setdefault(r["group"] or "khác", {"total": 0, "passed": 0})
        g["total"] += 1
        g["passed"] += r["verdict"] == "PASS"
    times = sorted(r["elapsed_ms"] for r in results)
    passed = sum(r["verdict"] == "PASS" for r in results)
    summary = {"total": len(results), "passed": passed, "failed": len(results) - passed,
               "pass_rate": round(passed / len(results), 3) if results else 0, "by_group": groups,
               "latency_avg_ms": round(statistics.mean(times)) if times else 0,
               "latency_p95_ms": times[min(len(times) - 1, int(len(times) * 0.95))] if times else 0,
               "llm_calls": sum(r["llm_calls"] for r in results)}
    return {"meta": {"started_at": started.isoformat(timespec="seconds"), "commit": _commit(), "runner": getattr(runner, "name", ""), **(meta or {})},
            "summary": summary, "results": results}


def compare(runs: dict[str, dict]) -> dict:
    """Bảng đối chiếu nhiều lần chạy (ví dụ hệ thống đầy đủ và baseline) trên cùng tập test."""
    cell = lambda g: f"{g['passed']}/{g['total']}"
    groups: dict[str, dict] = {}
    for name, res in runs.items():
        for g, v in res["summary"]["by_group"].items():
            groups.setdefault(g, {})[name] = cell(v)
    return {"overall": {n: cell({"passed": r["summary"]["passed"], "total": r["summary"]["total"]}) for n, r in runs.items()}, "groups": groups}


def _cell(value, limit=240) -> str:
    text = " ".join(str(value if value is not None else "").split()).replace("|", "\\|")
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _expected_text(expect: dict) -> str:
    parts = []
    for k, v in expect.items():
        parts.append(f"{k}={'/'.join(v) if isinstance(v, list) and k == 'action' else v}")
    return "; ".join(parts)


def write_reports(result: dict, out_dir, name: str, comparison: dict | None = None) -> dict[str, Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    s, meta = result["summary"], result["meta"]
    lines = [f"# Test Report — {name}", "", "| | |", "|---|---|"]
    lines += [f"| {k} | {_cell(v)} |" for k, v in meta.items() if v is not None]
    lines += ["", f"## Kết quả: **{s['passed']}/{s['total']} PASS** ({round(s['pass_rate'] * 100)}%), {s['failed']} FAIL", "",
              f"Độ trễ trung bình {s['latency_avg_ms']} ms, p95 {s['latency_p95_ms']} ms; tổng số lượt gọi AI: {s['llm_calls']}.", "",
              "| Nhóm | PASS | Tổng | Tỷ lệ |", "|---|---|---|---|"]
    lines += [f"| {g} | {v['passed']} | {v['total']} | {round(v['passed'] / v['total'] * 100)}% |" for g, v in s["by_group"].items()]
    if comparison:
        names = list(comparison["overall"])
        lines += ["", "## So sánh với baseline (cùng tập test)", "", "| Nhóm | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
        lines += [f"| {g} | " + " | ".join(row.get(n, "-") for n in names) + " |" for g, row in comparison["groups"].items()]
        lines += ["| **Tổng** | " + " | ".join(f"**{comparison['overall'][n]}**" for n in names) + " |"]
    failed = [r for r in result["results"] if r["verdict"] == "FAIL"]
    lines += ["", f"## Các ca FAIL ({len(failed)})", ""]
    if failed:
        lines += ["| ID | Nhóm | Câu hỏi | Kiểm tra | Expected | Actual |", "|---|---|---|---|---|---|"]
        for r in failed:
            for c in (x for x in r["checks"] if not x["pass"]):
                lines.append(f"| {r['id']} | {r['group']} | {_cell(r['question'], 90)} | {c['check']} | {_cell(c['expected'])} | {_cell(c['actual'], 300)} |")
    else:
        lines.append("Không có ca nào FAIL.")
    lines += ["", "## Toàn bộ ca", "", "| ID | Nhóm | Câu hỏi | Thời điểm | Expected | Actual (action · nguồn) | Kết quả |", "|---|---|---|---|---|---|---|"]
    for r in result["results"]:
        a = r["actual"] or {}
        lines.append(f"| {r['id']} | {r['group']} | {_cell(r['question'], 80)} | {_cell(r['at'])} | {_cell(_expected_text(r['expect']), 200)} | "
                     f"{_cell(str(a.get('action')) + ' · ' + ','.join(a.get('sources') or []))} | {'✅ PASS' if r['verdict'] == 'PASS' else '❌ FAIL'} |")
    paths = {"md": out / f"{name}.md", "csv": out / f"{name}.csv", "json": out / f"{name}.json"}
    paths["md"].write_text("\n".join(lines) + "\n", encoding="utf-8")
    cols = ["id", "group", "question", "at", "film_id", "expected_action", "actual_action", "expected_sources", "actual_sources",
            "expected_contains", "actual_answer", "verdict", "failed_checks", "elapsed_ms", "llm_calls", "note"]
    with paths["csv"].open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, cols)
        w.writeheader()
        for r in result["results"]:
            a, e = r["actual"] or {}, r["expect"]
            act = e.get("action")
            w.writerow({"id": r["id"], "group": r["group"], "question": r["question"], "at": r["at"], "film_id": r["film_id"],
                        "expected_action": "/".join(act) if isinstance(act, list) else act, "actual_action": a.get("action"),
                        "expected_sources": ",".join(e.get("sources_include") or []), "actual_sources": ",".join(a.get("sources") or []),
                        "expected_contains": "; ".join(e.get("answer_contains") or []), "actual_answer": a.get("answer"),
                        "verdict": r["verdict"], "failed_checks": "; ".join(c["check"] for c in r["checks"] if not c["pass"]),
                        "elapsed_ms": r["elapsed_ms"], "llm_calls": r["llm_calls"], "note": r["note"]})
    paths["json"].write_text(json.dumps({**result, **({"comparison": comparison} if comparison else {})}, ensure_ascii=False, indent=1), encoding="utf-8")
    return paths
