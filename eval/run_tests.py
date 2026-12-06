"""Chạy tập test và lập Test Report.

Ví dụ:
  python -m eval.run_tests --testset eval/testset.real.json --data data/real          # engine trong tiến trình (dùng AI theo .env)
  python -m eval.run_tests --api http://localhost:8000                                # gọi API đang chạy (POST /ask, không lưu gì)
  python -m eval.run_tests --testset eval/testset.mock.json --data data/mock --llm mock --compare --min-pass 0.9

Mentor muốn thử đầu vào khác: sửa hoặc thêm ca trong file JSON của tập test rồi chạy lại cùng lệnh.
"""
import argparse
import sys
from datetime import datetime
from pathlib import Path

from app.config import Settings
from app.engine import build_engine
from eval.baseline import BaselineEngine
from eval.harness import ApiRunner, EngineRunner, compare, run, write_reports
from eval.testset import load


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--testset", default="eval/testset.real.json", help="file JSON tập test")
    ap.add_argument("--api", help="địa chỉ API đang chạy; bỏ trống thì chạy engine trong tiến trình")
    ap.add_argument("--data", help="thư mục dữ liệu tra cứu (mặc định theo DATA_DIR trong .env)")
    ap.add_argument("--llm", choices=["mock", "real"], help="ghi đè LLM_MODE (mock: không gọi AI thật)")
    ap.add_argument("--compare", action="store_true", help="chạy thêm baseline trên cùng tập test và so sánh")
    ap.add_argument("--group", help="chỉ chạy một nhóm (facts, time, conversation, policy, fallback, ignore, safety)")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--max-latency-ms", type=int, help="ca nào chậm hơn mức này bị FAIL")
    ap.add_argument("--min-pass", type=float, default=0.0, help="tỷ lệ PASS tối thiểu (0..1); thấp hơn thì thoát với mã lỗi 1")
    ap.add_argument("--out", default="reports")
    ap.add_argument("--name", help="tên file báo cáo")
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")

    cases = load(args.testset)
    if args.group:
        cases = [c for c in cases if c.get("group") == args.group]
        if not cases:
            print(f"Không có ca nào thuộc nhóm {args.group}")
            return 2
    name = args.name or f"test-report-{datetime.now():%Y%m%d-%H%M%S}"
    meta = {"testset": args.testset, "số ca": len(cases)}
    runs: dict[str, dict] = {}
    if args.api:
        runs["Hệ thống đầy đủ"] = run(cases, ApiRunner(args.api, name="api"), args.max_latency_ms, args.workers, {**meta, "chế độ": f"API {args.api}"})
        if args.compare:
            print("(--compare cần chạy trong tiến trình, bỏ qua khi dùng --api)")
    else:
        settings = Settings()
        if args.data:
            settings.data_dir = args.data
        if args.llm:
            settings.llm_mode = args.llm
        engine = build_engine(settings)
        meta |= {"chế độ": "engine trong tiến trình", "dữ liệu": settings.data_dir, "LLM": settings.llm_mode}
        runs["Hệ thống đầy đủ"] = run(cases, EngineRunner(engine, "engine"), args.max_latency_ms, args.workers, meta)
        if args.compare:
            runs["Baseline (chỉ tìm kiếm từ khóa)"] = run(cases, EngineRunner(BaselineEngine(engine.kb), "baseline"), args.max_latency_ms, args.workers, meta)

    main_run = runs["Hệ thống đầy đủ"]
    comparison = compare(runs) if len(runs) > 1 else None
    paths = write_reports(main_run, args.out, name, comparison)
    s = main_run["summary"]
    print(f"Test Report: {s['passed']}/{s['total']} PASS ({round(s['pass_rate'] * 100)}%) · trễ TB {s['latency_avg_ms']} ms, p95 {s['latency_p95_ms']} ms · {s['llm_calls']} lượt gọi AI")
    for g, v in s["by_group"].items():
        print(f"  {g:13} {v['passed']}/{v['total']}")
    if comparison:
        print("So sánh:", ", ".join(f"{n} = {v}" for n, v in comparison["overall"].items()))
    for r in main_run["results"]:
        if r["verdict"] == "FAIL":
            print(f"\nFAIL {r['id']} [{r['group']}] {r['question']}")
            for c in (x for x in r["checks"] if not x["pass"]):
                print(f"   {c['check']}: expected {c['expected']} | actual {c['actual']}")
    print("\nĐã ghi:", ", ".join(str(p) for p in paths.values()))
    return 0 if s["pass_rate"] >= args.min_pass else 1


if __name__ == "__main__":
    sys.exit(main())
