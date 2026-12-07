"""Tính Precision / Recall / F1 từ một báo cáo .json của eval.run_tests (chỉ đọc, không gọi engine).

1) Nguồn: so các mã nguồn bot trích với `sources_include` của ca test.
2) Hành động: so action thực tế với action mong đợi, theo từng loại (auto_reply, ask_clarify, escalate, ignore).

Chạy: python -m eval.metrics reports/test-report-real-latest.json
"""
import json
import sys

ACTIONS = ("auto_reply", "ask_clarify", "escalate", "ignore")


def _prf(tp: int, fp: int, fn: int) -> dict:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return {"precision": round(p, 3), "recall": round(r, 3), "f1": round(2 * p * r / (p + r), 3) if p + r else 0.0, "tp": tp, "fp": fp, "fn": fn}


def source_metrics(results: list[dict]) -> dict:
    tp = fp = fn = cases = hits = 0
    for r in results:
        want = set(r["expect"].get("sources_include") or [])
        if not want:
            continue
        got = set((r["actual"] or {}).get("sources") or [])
        cases += 1
        hit = len(want & got)
        tp, fp, fn = tp + hit, fp + len(got - want), fn + len(want - got)
        hits += want <= got
    return {"cases": cases, "all_expected_sources_found": f"{hits}/{cases}", **_prf(tp, fp, fn)}


def action_metrics(results: list[dict]) -> dict:
    per = {a: {"tp": 0, "fp": 0, "fn": 0} for a in ACTIONS}
    correct = total = 0
    for r in results:
        wanted = r["expect"].get("action")
        if not wanted:
            continue
        wanted = wanted if isinstance(wanted, list) else [wanted]
        got = (r["actual"] or {}).get("action")
        total += 1
        ok = got in wanted
        correct += ok
        truth = got if ok else wanted[0]            # ca chấp nhận nhiều hành động: nếu đúng thì coi như khớp
        for a in ACTIONS:
            per[a]["tp"] += ok and truth == a
            per[a]["fp"] += (got == a) and not ok
            per[a]["fn"] += (truth == a) and not ok
    return {"accuracy": f"{correct}/{total}", "per_action": {a: _prf(**v) for a, v in per.items()}}


def compute(results: list[dict]) -> dict:
    return {"sources": source_metrics(results), "actions": action_metrics(results)}


def main(path: str) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    results = json.load(open(path, encoding="utf-8"))["results"]
    m = compute(results)
    s, a = m["sources"], m["actions"]
    print(f"NGUỒN ({s['cases']} ca có nguồn mong đợi): Precision {s['precision']:.1%} · Recall {s['recall']:.1%} · F1 {s['f1']:.1%} · đủ nguồn {s['all_expected_sources_found']}")
    print(f"HÀNH ĐỘNG: đúng {a['accuracy']}")
    for k, v in a["per_action"].items():
        print(f"  {k:12} P {v['precision']:.1%}  R {v['recall']:.1%}  F1 {v['f1']:.1%}   (đúng {v['tp']}, nhầm vào {v['fp']}, bỏ sót {v['fn']})")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "reports/test-report-real-latest.json")
