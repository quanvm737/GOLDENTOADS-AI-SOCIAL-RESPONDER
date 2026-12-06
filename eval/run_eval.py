"""Chấm engine bằng eval/cases.json. Chạy: python -m eval.run_eval"""
import json
import sys
from pathlib import Path

from app.config import Settings
from app.engine import build_engine
from app.models import Question


def main() -> int:
    path = Path(__file__).with_name("cases.json")
    if not path.exists():
        print("Chưa có eval/cases.json")
        return 1
    sys.stdout.reconfigure(encoding="utf-8")
    settings = Settings()
    engine = build_engine(settings)
    cases = json.loads(path.read_text(encoding="utf-8"))
    actions = sourced = sourced_total = violations = 0
    for c in cases:
        q = Question(message_id=c["id"], content=c["content"], film_id=c.get("film_id"),
                     created_at=c["created_at"], conversation_history=c.get("conversation_history"),
                     topic=c.get("topic"))
        a = engine.answer(q)
        ok = a.action == c["expected_action"]
        actions += ok
        expected = c.get("expected_sources") or []
        if c["expected_action"] == "auto_reply":
            sourced_total += 1
            hit = sorted(a.sources) == sorted(expected)
            sourced += hit
            ok = ok and hit
        violations += bool(a.checks)
        if not ok:
            print(f"SAI {c['id']}: {c['content']!r} → {a.action} {a.sources} (mong {c['expected_action']} {expected}); {a.reason}")
    print(f"chế độ={settings.llm_mode} dữ liệu={settings.data_dir} số ca={len(cases)}")
    print(f"action_accuracy={actions / len(cases):.0%}")
    if sourced_total:
        print(f"source_accuracy={sourced / sourced_total:.0%}")
    print(f"bị chặn bởi kiểm tra={violations}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
