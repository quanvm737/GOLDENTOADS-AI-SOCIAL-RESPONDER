"""Run the LumaPlay Module 03 bench and write machine-readable JSON results."""
from __future__ import annotations

import argparse
import json
import math
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock

import pytest

from app.config import Settings
from bench.data_validation import validate_data
from bench.retrieval_eval import RETRIEVAL_METRIC_VERSION, evaluate_retrieval

ROOT = Path(__file__).resolve().parents[1]
BENCH_DIR = Path(__file__).parent
RESULTS_ROOT = BENCH_DIR / "results"
BASELINES_DIR = BENCH_DIR / "baselines"
_SYSTEM_TEST_LOCK = Lock()


def data_key_for(data_dir: str | Path) -> str:
    path = Path(data_dir).resolve()
    if path == (ROOT / "data" / "real").resolve():
        return "real"
    if path == (ROOT / "data" / "mock").resolve():
        return "mock"
    name = re.sub(r"[^A-Za-z0-9_-]+", "_", path.name).strip("_").lower()
    return name or "custom"


class _ResultCollector:
    def __init__(self):
        self.tests = []

    def pytest_runtest_logreport(self, report):
        if report.skipped:
            node = report.nodeid.rsplit("::", 1)[-1].split("[", 1)[0]
            group = next((label for label in ("api", "sources", "facts", "conversation", "policy", "fallback", "regression")
                          if node.startswith(f"test_{label}_")), "system")
            self.tests.append({"id": node, "group": group, "passed": False, "skipped": True,
                               "latency_ms": 0.0, "detail": str(report.longrepr)})
            return
        if report.when != "call":
            return
        node = report.nodeid.rsplit("::", 1)[-1].split("[", 1)[0]
        group = next((label for label in ("api", "sources", "facts", "conversation", "policy", "fallback", "regression")
                      if node.startswith(f"test_{label}_")), "system")
        self.tests.append({
            "id": node,
            "group": group,
            "passed": report.passed,
            "skipped": False,
            "latency_ms": round(report.duration * 1000, 3),
            "detail": "passed" if report.passed else str(getattr(report, "longreprtext", "failed"))[-1600:],
        })


def _percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    offset = (len(ordered) - 1) * fraction
    low = math.floor(offset)
    high = math.ceil(offset)
    return round(ordered[low] + (ordered[high] - ordered[low]) * (offset - low), 3)


def _run_tests(data_dir: str | Path) -> list[dict]:
    collector = _ResultCollector()
    environment_key = "LUMAPLAY_BENCH_DATA_DIR"
    with _SYSTEM_TEST_LOCK:
        previous = os.environ.get(environment_key)
        os.environ[environment_key] = str(data_dir)
        try:
            code = pytest.main(["-q", str(Path(__file__).with_name("system_tests.py"))], plugins=[collector])
        finally:
            if previous is None:
                os.environ.pop(environment_key, None)
            else:
                os.environ[environment_key] = previous
    if code != pytest.ExitCode.OK and not collector.tests:
        raise RuntimeError(f"pytest returned {code} before collecting system tests")
    return collector.tests


def run_bench(*, testset: str | None = None, llm_mode: str = "mock", data_dir: str | None = None,
              save_baseline: bool = False) -> dict:
    if llm_mode not in {"mock", "real"}:
        raise ValueError("llm_mode must be mock or real")
    settings = Settings(llm_mode=llm_mode, data_dir=data_dir or Settings().data_dir)
    data_key = data_key_for(settings.data_dir)
    if testset is None:
        testset = "retrieval_real" if data_key == "real" else "retrieval"
    started = datetime.now(timezone.utc)
    validation = validate_data(settings.data_dir)
    retrieval = evaluate_retrieval(settings.data_dir, testset=testset)
    retrieval_values = {key: retrieval[key] for key in (
        "precision@5", "recall@5", "precision@10", "recall@10", "f1@10")}

    baseline = None
    delta = None
    baseline_path = BASELINES_DIR / f"{data_key}.json"
    if baseline_path.exists():
        try:
            saved = json.loads(baseline_path.read_text(encoding="utf-8"))
            if (isinstance(saved, dict) and saved.get("metric_version") == RETRIEVAL_METRIC_VERSION
                    and saved.get("testset") == testset
                    and all(key in saved for key in retrieval_values)):
                baseline = {key: saved[key] for key in retrieval_values}
        except (json.JSONDecodeError, OSError):
            baseline = None
    if save_baseline:
        baseline = retrieval_values.copy()
        BASELINES_DIR.mkdir(parents=True, exist_ok=True)
        saved = {**baseline, "metric_version": RETRIEVAL_METRIC_VERSION, "testset": testset}
        baseline_path.write_text(json.dumps(saved, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if baseline is not None:
        delta = {key: round(retrieval_values[key] - float(baseline[key]), 8) for key in retrieval_values}
    retrieval_result = {
        **retrieval_values,
        "metric_version": RETRIEVAL_METRIC_VERSION,
        "case_count": retrieval["case_count"],
        "precision@10_theoretical_ceiling": retrieval["precision@10_theoretical_ceiling"],
        "baseline": baseline,
        "delta": delta,
        "evidently_report": retrieval["evidently_report"],
    }

    tests = _run_tests(settings.data_dir)
    latencies = [item["latency_ms"] for item in tests if not item.get("skipped")]
    failed_tests = sum(not item["passed"] and not item.get("skipped") for item in tests)
    skipped_tests = sum(bool(item.get("skipped")) for item in tests)
    summary = {
        "total": len(tests),
        "passed": sum(bool(item["passed"]) for item in tests),
        "failed": failed_tests,
        "skipped": skipped_tests,
        "latency_p50_ms": _percentile(latencies, 0.50),
        "latency_p95_ms": _percentile(latencies, 0.95),
    }
    run_id = started.strftime("%Y%m%dT%H%M%S.%fZ")
    result = {
        "run_id": run_id,
        "started_at": started.isoformat(),
        "config": {"llm_mode": llm_mode, "data": data_key, "data_dir": str(settings.data_dir), "testset": testset},
        "data_validation": validation,
        "retrieval": retrieval_result,
        "tests": tests,
        "summary": summary,
    }
    results_dir = RESULTS_ROOT / data_key
    results_dir.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    (results_dir / f"{run_id}.json").write_text(serialized, encoding="utf-8")
    (results_dir / "latest.json").write_text(serialized, encoding="utf-8")

    print(f"Data: {data_key} ({settings.data_dir})")
    print(f"Data validation: {'PASS' if validation['passed'] else 'FAIL'} ({validation['failed']} failed checks)")
    print(f"Precision@5={retrieval_values['precision@5']:.4f} Recall@5={retrieval_values['recall@5']:.4f} "
          f"Precision@10={retrieval_values['precision@10']:.4f} Recall@10={retrieval_values['recall@10']:.4f} "
          f"F1@10={retrieval_values['f1@10']:.4f}")
    print("Precision@10 theoretical ceiling by testset: " + " ".join(
        f"{name}={ceiling:.4f}" for name, ceiling in retrieval["precision@10_theoretical_ceiling"].items()))
    if delta is not None:
        print("Delta: " + " ".join(f"{key}={value:+.4f}" for key, value in delta.items()))
    print(f"Tests: {summary['passed']} passed, {summary['failed']} failed, {summary['skipped']} skipped; "
          f"latency p50={summary['latency_p50_ms']:.3f} ms p95={summary['latency_p95_ms']:.3f} ms")

    below_baseline = bool(delta and any(value < 0 for value in delta.values()))
    result["exit_code"] = int(not validation["passed"] or failed_tests > 0 or below_baseline)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--testset", default=None)
    parser.add_argument("--llm-mode", choices=("mock", "real"), default="mock")
    parser.add_argument("--data-dir", default=None)
    parser.add_argument("--save-baseline", action="store_true")
    args = parser.parse_args(argv)
    return run_bench(testset=args.testset, llm_mode=args.llm_mode, data_dir=args.data_dir,
                     save_baseline=args.save_baseline)["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
