import json
import sqlite3
import threading
from collections import Counter
from pathlib import Path

from app.models import Answer, Question


def reason_key(reason: str) -> str:
    """Gộp các lý do chỉ khác phần chi tiết sau dấu hai chấm, vd "AI lỗi: Timeout" và "AI lỗi: RateLimit"."""
    return (reason or "").split(":")[0].strip()


class Store:
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        with self.lock, self.db:
            self.db.execute("CREATE TABLE IF NOT EXISTS events(event_id TEXT PRIMARY KEY, message_id TEXT, raw TEXT)")
            self.db.execute("CREATE TABLE IF NOT EXISTS claims(message_id TEXT PRIMARY KEY)")
            self.db.execute("CREATE TABLE IF NOT EXISTS answers(message_id TEXT PRIMARY KEY, question TEXT, answer TEXT)")
            # lần chạy trước bị tắt giữa chừng: nhả các câu đã nhận nhưng chưa trả lời
            self.db.execute("DELETE FROM claims WHERE message_id NOT IN (SELECT message_id FROM answers)")

    def _write(self, sql, args) -> bool:
        with self.lock, self.db:
            return self.db.execute(sql, args).rowcount > 0

    def _read(self, sql, args=()):
        with self.lock:
            return self.db.execute(sql, args).fetchall()

    def save_event(self, raw: dict) -> bool:
        return self._write("INSERT OR IGNORE INTO events VALUES(?,?,?)",
                           (raw["event_id"], (raw.get("payload") or {}).get("message_id"),
                            json.dumps(raw, ensure_ascii=False)))

    def claim(self, message_id: str) -> bool:
        return self._write("INSERT OR IGNORE INTO claims VALUES(?)", (message_id,))

    def pending(self) -> list[Question]:
        rows = self._read("SELECT raw FROM events WHERE message_id NOT IN (SELECT message_id FROM answers)"
                          " GROUP BY message_id ORDER BY rowid")
        out = []
        for (raw,) in rows:
            try:
                out.append(Question.from_event(json.loads(raw)))
            except (ValueError, KeyError, TypeError):
                continue
        return out

    def save_answer(self, q: Question, a: Answer) -> None:
        self._write("INSERT OR IGNORE INTO answers VALUES(?,?,?)",
                    (q.message_id, q.model_dump_json(), a.model_dump_json()))

    @staticmethod
    def _row(row) -> dict:
        return {"question": json.loads(row[0]), "answer": json.loads(row[1])}

    def get(self, message_id: str) -> dict | None:
        rows = self._read("SELECT question, answer FROM answers WHERE message_id=?", (message_id,))
        return self._row(rows[0]) if rows else None

    def recent(self, limit: int = 50, action: str | None = None, reason: str | None = None,
               contains: str | None = None) -> list[dict]:
        sql = "SELECT question, answer FROM answers"
        args: tuple = ()
        if action:
            sql, args = sql + " WHERE json_extract(answer, '$.action') = ?", (action,)
        rows = [self._row(r) for r in self._read(sql + " ORDER BY rowid DESC", args)]
        if reason:
            rows = [r for r in rows if reason_key(r["answer"]["reason"]) == reason]
        if contains:
            rows = [r for r in rows if contains.lower() in r["question"]["content"].lower()]
        return rows[:limit]

    def stats(self) -> dict:
        answers = [json.loads(r[0]) for r in self._read("SELECT answer FROM answers")]
        by_reason: dict[str, dict[str, int]] = {}
        for a in answers:
            group = by_reason.setdefault(a["action"], {})
            key = reason_key(a["reason"])
            group[key] = group.get(key, 0) + 1
        replied = [a["confidence"] for a in answers if a["action"] == "auto_reply"]
        return {"total": len(answers),
                "events": self._read("SELECT COUNT(*) FROM events")[0][0],
                "by_action": dict(Counter(a["action"] for a in answers)),
                "by_reason": by_reason,
                "avg_confidence": round(sum(replied) / len(replied), 2) if replied else 0}
