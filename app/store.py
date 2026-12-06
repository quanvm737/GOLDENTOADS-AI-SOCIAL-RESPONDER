import json
import sqlite3
import threading
from datetime import datetime, timedelta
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
            if "received_at" not in [c[1] for c in self.db.execute("PRAGMA table_info(events)")]:
                self.db.execute("ALTER TABLE events ADD COLUMN received_at TEXT")      # DB cũ: thêm cột giờ nhận
            self.db.execute("CREATE TABLE IF NOT EXISTS claims(message_id TEXT PRIMARY KEY)")
            self.db.execute("CREATE TABLE IF NOT EXISTS admin_knowledge(id INTEGER PRIMARY KEY AUTOINCREMENT,"
                            " data TEXT, active INTEGER DEFAULT 1)")
            self.db.execute("CREATE TABLE IF NOT EXISTS staff_replies(message_id TEXT PRIMARY KEY, status TEXT,"
                            " text TEXT, ai_draft TEXT, created_at TEXT)")
            self.db.execute("CREATE TABLE IF NOT EXISTS answer_reviews(message_id TEXT PRIMARY KEY, verdict TEXT,"
                            " reason TEXT, note TEXT, created_at TEXT)")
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
        return self._write("INSERT OR IGNORE INTO events(event_id, message_id, raw, received_at) VALUES(?,?,?,?)",
                           (raw["event_id"], (raw.get("payload") or {}).get("message_id"),
                            json.dumps(raw, ensure_ascii=False), datetime.now().isoformat(timespec="seconds")))

    def live_status(self) -> dict:
        """Tình trạng luồng nhận trực tiếp: tốc độ, lần nhận cuối, và các sự kiện gần đây là phát lại hay mới."""
        now = datetime.now()
        total, replays = self._read("SELECT COUNT(*), COALESCE(SUM(json_extract(raw, '$.is_replay') = 1), 0) FROM events")[0]
        since = (now - timedelta(seconds=60)).isoformat(timespec="seconds")
        per_minute = self._read("SELECT COUNT(*) FROM events WHERE received_at >= ?", (since,))[0][0]
        recent = self._read("SELECT json_extract(raw, '$.is_replay'), received_at FROM events ORDER BY rowid DESC LIMIT 20")
        last = next((r[1] for r in recent if r[1]), None)
        return {"events": total, "replays": replays, "per_minute": per_minute,
                "last_event_age_s": round((now - datetime.fromisoformat(last)).total_seconds()) if last else None,
                "recent_total": len(recent), "recent_new": sum(1 for r in recent if r[0] != 1)}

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
        review = None
        if len(row) > 2 and row[2]:
            review = {"verdict": row[2], "reason": row[3], "note": row[4]}
        return {"question": json.loads(row[0]), "answer": json.loads(row[1]), "review": review}

    JOINED = ("SELECT a.question, a.answer, r.verdict, r.reason, r.note FROM answers a"
              " LEFT JOIN answer_reviews r ON r.message_id = a.message_id")

    def get(self, message_id: str) -> dict | None:
        rows = self._read(self.JOINED + " WHERE a.message_id=?", (message_id,))
        return self._row(rows[0]) if rows else None

    def recent(self, limit: int = 50, action: str | None = None, reason: str | None = None,
               contains: str | None = None, review: str | None = None, user: str | None = None,
               film_id: str | None = None, topic: str | None = None, sentiment: str | None = None,
               origin: str | None = None) -> list[dict]:
        """review: unrated (câu tự trả lời chưa chấm), reviewed (đã chấm), correct hoặc incorrect."""
        where, args = [], []
        if action:
            where.append("json_extract(a.answer, '$.action') = ?")
            args.append(action)
        if review == "unrated":
            where.append("json_extract(a.answer, '$.action') = 'auto_reply' AND r.verdict IS NULL")
        elif review == "reviewed":
            where.append("r.verdict IS NOT NULL")
        elif review in ("correct", "incorrect"):
            where.append("r.verdict = ?")
            args.append(review)
        sql = self.JOINED + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY a.rowid DESC"
        rows = [self._row(r) for r in self._read(sql, tuple(args))]
        if reason:
            rows = [r for r in rows if reason_key(r["answer"]["reason"]) == reason]
        if origin:                      # test: câu gõ thử trên dashboard (mã ASK-…); social: câu từ luồng BTC
            rows = [r for r in rows if r["question"]["message_id"].startswith("ASK-") == (origin == "test")]
        if user:
            rows = [r for r in rows if r["question"].get("user_id") == user]
        for field, wanted in (("film_id", film_id), ("topic", topic), ("sentiment", sentiment)):
            if wanted:
                rows = [r for r in rows if r["question"].get(field) == wanted]
        if contains:
            rows = [r for r in rows if contains.lower() in r["question"]["content"].lower()]
        return rows[:limit]

    def set_review(self, message_id: str, verdict: str, reason: str | None, note: str | None) -> None:
        """Nhân viên chấm một câu AI tự trả lời là đúng hay sai; chấm lại thì thay bản cũ."""
        self._write("INSERT OR REPLACE INTO answer_reviews VALUES(?,?,?,?,?)",
                    (message_id, verdict, reason, note, datetime.now().isoformat(timespec="seconds")))

    def clear_review(self, message_id: str) -> bool:
        return self._write("DELETE FROM answer_reviews WHERE message_id=?", (message_id,))

    def review_summary(self) -> dict:
        auto = "json_extract(a.answer, '$.action') = 'auto_reply'"
        auto_total = self._read(f"SELECT COUNT(*) FROM answers a WHERE {auto}")[0][0]
        rows = self._read("SELECT r.verdict, r.reason, json_extract(a.answer, '$.confidence') FROM answers a"
                          f" JOIN answer_reviews r ON r.message_id = a.message_id WHERE {auto}")
        verdicts = [v for v, _, _ in rows]
        confidence = {}
        for name in ("correct", "incorrect"):
            values = [c or 0 for v, _, c in rows if v == name]
            confidence[name] = round(sum(values) / len(values), 2) if values else None
        reasons = Counter((why or "other") for v, why, _ in rows if v == "incorrect")
        return {"auto_total": auto_total, "reviewed": len(rows), "correct": verdicts.count("correct"),
                "incorrect": verdicts.count("incorrect"),
                "accuracy": round(verdicts.count("correct") / len(rows), 3) if rows else None,
                "coverage": round(len(rows) / auto_total, 3) if auto_total else 0,
                "reasons": dict(reasons.most_common()), "avg_confidence": confidence}

    def add_reply(self, message_id: str, status: str, text: str, ai_draft: str | None) -> bool:
        """Mỗi câu chỉ được nhân viên xử lý một lần (cùng message_id không nhận hai phản hồi)."""
        return self._write("INSERT OR IGNORE INTO staff_replies VALUES(?,?,?,?,?)",
                           (message_id, status, text, ai_draft, datetime.now().isoformat(timespec="seconds")))

    def get_reply(self, message_id: str) -> dict | None:
        rows = self._read("SELECT status, text, ai_draft, created_at FROM staff_replies WHERE message_id=?", (message_id,))
        return self._reply(rows[0]) if rows else None

    @staticmethod
    def _reply(row) -> dict:
        status, text, draft, at = row
        return {"status": status, "text": text, "created_at": at, "edited": draft is not None and text != draft}

    def inbox(self, status: str | None = None, limit: int = 100) -> dict:
        """Các câu bot chuyển nhân viên, kèm trạng thái: pending (chờ), replied, rejected."""
        base = ("FROM answers a LEFT JOIN staff_replies r ON r.message_id = a.message_id"
                " WHERE json_extract(a.answer, '$.action') = 'escalate'")
        counts = {"pending": 0, "replied": 0, "rejected": 0}
        counts.update(dict(self._read(f"SELECT COALESCE(r.status, 'pending'), COUNT(*) {base} GROUP BY 1")))
        where, args = ("", ()) if not status else (" AND COALESCE(r.status, 'pending') = ?", (status,))
        rows = self._read(f"SELECT a.question, a.answer, r.status, r.text, r.ai_draft, r.created_at {base}{where}"
                          " ORDER BY a.rowid DESC LIMIT ?", (*args, limit))
        items = [{"question": json.loads(q), "answer": json.loads(a), "status": st or "pending",
                  "reply": self._reply((st, text, draft, at)) if st else None} for q, a, st, text, draft, at in rows]
        return {"counts": counts, "items": items}

    def add_admin(self, data: dict) -> str:
        with self.lock, self.db:
            cur = self.db.execute("INSERT INTO admin_knowledge(data) VALUES(?)", (json.dumps(data, ensure_ascii=False),))
            return f"ADM-{cur.lastrowid:03d}"

    def list_admin(self) -> list[dict]:
        rows = self._read("SELECT id, data FROM admin_knowledge WHERE active=1 ORDER BY id")
        return [{"code": f"ADM-{i:03d}", **json.loads(d)} for i, d in rows]

    def remove_admin(self, code: str) -> bool:
        """Chỉ tắt, không xóa hẳn: mã ADM đã từng được trích trong câu trả lời vẫn tra lại được."""
        try:
            number = int(code.removeprefix("ADM-"))
        except ValueError:
            return False
        return self._write("UPDATE admin_knowledge SET active=0 WHERE id=? AND active=1", (number,))

    def overview(self) -> dict:
        """Số liệu cho màn Tổng quan, tính trên câu từ mạng xã hội (không tính câu gõ thử, mã ASK-)."""
        from app.insights import keywords
        rows = [r for r in self.recent(1_000_000) if not str(r["question"]["message_id"]).startswith("ASK-")]
        actions = Counter(r["answer"]["action"] for r in rows)
        days: dict[str, Counter] = {}
        topics: dict[str, Counter] = {}
        for r in rows:
            action = r["answer"]["action"]
            day = str(r["question"]["created_at"])[:10]
            days.setdefault(day, Counter())[action] += 1
            topics.setdefault(r["question"].get("topic") or "__unknown__", Counter())[action] += 1
        timeline = [{"day": d, "total": sum(c.values()), "auto_reply": c["auto_reply"], "escalate": c["escalate"]}
                    for d, c in sorted(days.items())]
        topic_list = []
        for name, c in topics.items():
            answerable = sum(c.values()) - c["ignore"]
            topic_list.append({"topic": name, "total": sum(c.values()), "auto_reply": c["auto_reply"],
                               "ask_clarify": c["ask_clarify"], "escalate": c["escalate"], "ignore": c["ignore"],
                               "auto_rate": round(c["auto_reply"] / answerable, 3) if answerable else None})
        topic_list.sort(key=lambda t: (-t["total"], t["topic"]))
        # Khoảng trống kiến thức: câu bot chuyển người vì thiếu nguồn, gom theo cụm từ phổ biến nhất, mỗi câu chỉ tính một lần
        lack = ("nguồn không đủ", "không có nguồn còn hiệu lực", "độ tin cậy thấp")
        pool = [r for r in rows if r["answer"]["action"] == "escalate" and str(r["answer"].get("reason", "")).startswith(lack)]
        gaps = []
        while pool and len(gaps) < 6:
            # bỏ chữ lẻ quá ngắn ("tập", "giờ"): chung chung, không chỉ ra được cần thêm kiến thức gì
            found = [k for k in keywords([r["question"]["content"] for r in pool], top=6, min_count=3)
                     if " " in k["text"] or len(k["text"]) >= 4][:1]
            hit = [r for r in pool if found and found[0]["text"] in r["question"]["content"].lower()]
            if not hit:
                break
            q = hit[0]["question"]
            gaps.append({"text": found[0]["text"], "count": len(hit),
                         "example": {k: q.get(k) for k in ("content", "film_id", "message_id", "created_at", "topic")}})
            pool = [r for r in pool if r not in hit]
        waiting = self.inbox("pending", 1_000_000)
        urgent = [i for i in waiting["items"] if i["question"].get("priority") == "high"]
        return {"total": len(rows), "actions": dict(actions), "timeline": timeline, "topics": topic_list, "gaps": gaps,
                "attention": {"pending": waiting["counts"]["pending"], "urgent": len(urgent),
                              "sample": urgent[0]["question"]["content"] if urgent else None}}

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

    def analytics_rows(self) -> list[dict]:
        """One row per business message; keep event count separate from responses."""
        import re
        with self.lock:
            events = self.db.execute("SELECT raw FROM events ORDER BY rowid").fetchall()
            answers = self.db.execute("SELECT question, answer FROM answers").fetchall()
            replies = dict(self.db.execute("SELECT message_id, status FROM staff_replies").fetchall())
        grouped = {}
        for (raw,) in events:
            try:
                event = json.loads(raw)
                p = event.get('payload') or {}
                mid = p.get('message_id') or event.get('business_event_id')
                if not mid:
                    continue
                row = grouped.setdefault(mid, {'question': p, 'answer': None, 'event_count': 0, 'raw_labels': p})
                row['event_count'] += 1
            except (ValueError, TypeError, AttributeError):
                continue
        for question, answer in answers:
            q, a = json.loads(question), json.loads(answer)
            row = grouped.setdefault(q['message_id'], {'event_count': 0, 'raw_labels': {}})
            row.update(question=q, answer=a)
        result = []
        for mid, row in grouped.items():
            q, raw, a = row['question'], row.pop('raw_labels'), row['answer'] or {}
            episode = raw.get('episode_number') or raw.get('episode_no')
            origin = 'input' if episode is not None else 'unknown'
            if episode is None:
                match = re.search(r'\btập\s*(\d+)', q.get('content') or '', re.I)
                if match:
                    episode, origin = match[1], 'text'
            # Do not infer intent from topic, or resolve anaphora without the engine.
            row.update(message_id=mid, film_id=q.get('film_id') or '', episode=str(episode or ''),
                       episode_origin=origin, platform=q.get('platform') or '', topic=q.get('topic') or '',
                       sentiment=q.get('sentiment') or '', intent=str(raw.get('intent') or ''),
                       social_label=str(raw.get('social_label') or raw.get('social_type') or ''),
                       action=a.get('action') or 'pending',
                       status=replies.get(mid, 'pending' if a.get('action') == 'escalate' else ('processed' if a else 'waiting')),
                       label_origin='input_event' if row['event_count'] else 'manual_input')
            result.append(row)
        return sorted(result, key=lambda r: str(r['question'].get('created_at') or ''), reverse=True)


def report_time(value):
    """Compare zoned and naive input consistently; naive values are Vietnam time."""
    from datetime import timezone, timedelta
    if not value:
        return None
    try:
        t = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        return t.replace(tzinfo=timezone(timedelta(hours=7))) if t.tzinfo is None else t
    except ValueError:
        return None


def filter_report(rows, filters):
    start, end = report_time(filters.get('start')), report_time(filters.get('end'))
    out = []
    for row in rows:
        at = report_time(row['question'].get('created_at'))
        if (start and (not at or at < start)) or (end and (not at or at > end)):
            continue
        if any(filters.get(key) and (row.get(key) or '__unknown__') != filters[key]
               for key in ('film_id', 'episode', 'platform', 'topic', 'intent', 'sentiment', 'action', 'social_label')):
            continue
        needle = (filters.get('search') or '').casefold()
        if needle and needle not in (row['message_id'] + ' ' + row['question'].get('content', '') + ' ' + str((row['answer'] or {}).get('answer') or '')).casefold():
            continue
        out.append(row)
    return out


def summarize_report(rows):
    from app.insights import keywords
    import math
    from datetime import timezone, timedelta
    total = len(rows)
    answered = [r for r in rows if r['answer']]
    actions = Counter(r['action'] for r in rows)
    latencies = sorted(r['answer'].get('latency_ms', 0) for r in answered)
    confidence = Counter()
    for r in answered:
        if r['action'] == 'auto_reply':
            v = r['answer'].get('confidence', 0)
            confidence['< 0.5' if v < .5 else '0.5 – <0.8' if v < .8 else '0.8 – 1.0'] += 1
    timeline = Counter()
    for r in rows:
        at = report_time(r['question'].get('created_at'))
        timeline[at.astimezone(timezone(timedelta(hours=7))).strftime('%Y-%m-%d') if at else 'Chưa xác định'] += 1
    groups = {}
    for row in rows:
        if row['question'].get('spam') or row.get('topic') == 'spam' or (row.get('answer') or {}).get('reason') == 'spam':
            continue
        groups.setdefault(row.get('topic') or '__unknown__', []).append(row['question'].get('content', ''))
    keyword_groups = [{'topic': topic, 'comments': len(texts),
                       'words': keywords(texts, top=8, min_count=1)}
                      for topic, texts in sorted(groups.items(), key=lambda item: (-len(item[1]), item[0]))]
    return {'total': total, 'processed': len(answered), 'waiting': total-len(answered),
            'events': sum(r['event_count'] for r in rows),
            'retry_events': sum(max(0, r['event_count']-1) for r in rows),
            'support_pending': sum(r['action']=='escalate' and r['status']=='pending' for r in rows),
            'auto_reply_pct': round(100*actions['auto_reply']/len(answered), 1) if answered else 0,
            'support_pct': round(100*actions['escalate']/len(answered), 1) if answered else 0,
            'avg_latency_ms': round(sum(latencies)/len(latencies)) if latencies else 0,
            'p95_latency_ms': latencies[math.ceil(.95*len(latencies))-1] if latencies else 0,
            'keyword_groups': keyword_groups,
            'keywords': keywords([r['question'].get('content', '') for r in rows
                                  if not r['question'].get('spam') and r.get('topic') != 'spam'
                                  and (r.get('answer') or {}).get('reason') != 'spam']),
            'distributions': {key: dict(Counter(r.get(key) or 'Chưa xác định' for r in rows))
                              for key in ('action','platform','topic','intent','sentiment','social_label','film_id','episode')},
            'confidence': dict(confidence), 'timeline': dict(sorted(timeline.items())),
            'handoff_reasons': dict(Counter(reason_key(r['answer'].get('reason')) for r in answered if r['action']=='escalate'))}
