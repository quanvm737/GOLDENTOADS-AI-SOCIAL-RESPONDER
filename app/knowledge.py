"""Đọc bộ Films và chọn nguồn còn hiệu lực tại thời điểm hỏi.
Mọi phụ thuộc vào tên bảng/cột nằm trong file này."""
import csv
import math
import re
import unicodedata
from datetime import datetime
from pathlib import Path

from app.models import Source

PACKAGES = {"free", "cine", "plus", "premium"}
SYNONYMS = {"phi": "gia", "tien": "gia", "ko": "khong", "dk": "dang", "lag": "giat"}
STOP = set("""ad oi a ah nha nhe vay the thi la co khong duoc minh ban cho hoi giup voi xem muon
luc nay do ay mot cac nhung va hay chua gi nao bao nhieu o tren cua len xuong ha lumaplay""".split())
MIN_SCORE = 0.3


def norm(text: str) -> str:
    text = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    return "".join(c for c in text if not unicodedata.combining(c))


def tokens(text: str) -> set[str]:
    words = (SYNONYMS.get(w, w) for w in re.findall(r"[a-z0-9]+", norm(text)))
    return {w for w in words if w not in STOP}


def codes(words: set[str]) -> set[str]:
    """Mã như THU20, V502: phải khớp đúng, không đoán."""
    return {w for w in words if re.fullmatch(r"[a-z]+\d+", w)}


def when(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def vn_time(value: datetime) -> str:
    return value.strftime("%H:%M ngày %d/%m/%Y")


def _read(path: Path) -> list[dict]:
    if not path.exists():            # bảng chưa được cấp: coi như không có nguồn
        return []
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


class KnowledgeBase:
    def __init__(self, films, schedules, entries, policies):
        self.films = films
        self.schedules = schedules
        self.entries = entries
        self.policy_rows = policies
        self.df: dict[str, int] = {}
        for e in entries:
            for w in e["words"]:
                self.df[w] = self.df.get(w, 0) + 1

    @classmethod
    def load(cls, data_dir) -> "KnowledgeBase":
        d = Path(data_dir)
        if not (d / "films.csv").exists():
            raise FileNotFoundError(f"Không thấy {d / 'films.csv'}")
        films = {r["film_id"]: r for r in _read(d / "films.csv")}
        entries = []
        for table, file, key, title, body in (
            ("Knowledge", "knowledge.csv", "knowledge_id", "title", "content"),
            ("QA", "qa.csv", "qa_id", "question", "answer"),
        ):
            for r in _read(d / file):
                entries.append({
                    "code": r[key], "table": table, "film_id": r.get("film_id") or None,
                    "category": r.get("category") or "", "title": tokens(r[title]),
                    "words": tokens(f"{r[title]} {r[body]}"),
                    "text": r[body] if table == "Knowledge" else f"Hỏi: {r[title]}. Đáp: {r[body]}",
                    "valid_from": when(r.get("valid_from")), "valid_to": when(r.get("valid_to")),
                })
        kb = cls(films, _read(d / "schedule_history.csv"), entries, _read(d / "brand_policy.csv"))
        kb.name = d.name
        return kb

    def find_film(self, film_id: str | None, text: str) -> str | None:
        """Tên phim viết trong câu thắng; không có thì theo film_id của bài đăng."""
        haystack = f" {norm(text)} "
        best, size = None, 0
        for fid, film in self.films.items():
            for name in [film["title"], *(film.get("aliases") or "").split("|")]:
                n = norm(name).strip()
                if n and len(n) > size and f" {n} " in re.sub(r"[^a-z0-9&]+", " ", haystack):
                    best, size = fid, len(n)
        return best or film_id

    def title(self, film_id: str) -> str:
        return self.films.get(film_id, {}).get("title", film_id)

    def film_info(self, film_id: str, need_runtime: bool = False) -> Source | None:
        film = self.films.get(film_id)
        if not film:
            return None
        runtime = film.get("runtime_minutes") or film.get("duration_min")
        if need_runtime and not runtime:
            return None
        parts = [f"Phim {film['title']}"]
        if runtime:
            parts.append(f"thời lượng {runtime} phút")
        kind = {"movie": "phim lẻ", "series": "phim bộ"}.get(film.get("content_type") or "")
        genre = ", ".join(x for x in (film.get("genre"), film.get("subgenre")) if x)
        for label, value in (("loại", kind), ("thể loại", genre), ("ngôn ngữ", film.get("language")),
                             ("sản xuất", film.get("origin_country")), ("độ tuổi", film.get("age_rating")),
                             ("thuộc gói", film.get("access_tier")), ("trạng thái", film.get("status"))):
            if value:
                parts.append(f"{label} {value}")
        text = "; ".join(parts) + "."
        released = when(film.get("release_at"))
        if released:
            text += f" Phát hành {vn_time(released)}."
        if film.get("synopsis"):
            text += f" Nội dung: {film['synopsis']}"
        return Source(code=film_id, table="Films", text=text)

    def schedule(self, film_id: str, episode_no: int | None, at: datetime) -> list[Source]:
        latest: dict[int, dict] = {}
        for r in self.schedules:
            if r["film_id"] != film_id or when(r["announced_at"]) > at:
                continue
            ep = int(r["episode_no"])
            if episode_no is not None and ep != episode_no:
                continue
            if ep not in latest or when(r["announced_at"]) > when(latest[ep]["announced_at"]):
                latest[ep] = r
        out = []
        for ep, r in sorted(latest.items()):
            air = when(r["air_at"])
            state = "đã tới giờ phát" if air <= at else "chưa tới giờ phát"
            out.append(Source(
                code=r["schedule_id"], table="Schedule_History", valid_from=when(r["announced_at"]),
                text=f"Tập {ep} của {self.title(film_id)} phát lúc {vn_time(air)} ({state} tại lúc hỏi). {r.get('note', '')}".strip(),
            ))
        return out

    def search(self, query: str, film_id: str | None, at: datetime, k: int = 4,
               topic: str | None = None) -> list[Source]:
        asked = tokens(query)
        packages, wanted_codes = asked & PACKAGES, codes(asked)
        weight = {w: math.log(1 + (len(self.entries) + 1) / (1 + self.df.get(w, 0))) for w in asked}
        total = sum(weight.values()) or 1.0
        found = []
        for e in self.entries:
            if e["valid_from"] and e["valid_from"] > at or e["valid_to"] and at >= e["valid_to"]:
                continue
            if e["film_id"] and e["film_id"] != film_id:
                continue
            if wanted_codes and not wanted_codes & e["words"]:
                continue
            named = e["title"] & PACKAGES
            if packages and named and not packages & named:
                continue
            hit = asked & e["words"]
            score = sum(weight[w] for w in hit) / total
            if e["title"]:
                score = max(score, len(asked & e["title"]) / len(e["title"]))
            if topic and topic == e["category"]:
                if topic == "pricing" and not packages:
                    score = max(score, 0.6)      # hỏi bảng giá chung
                elif hit:
                    score += 0.3
            if score >= MIN_SCORE:
                text = e["text"]
                if e["valid_to"]:
                    text += f" (Hiệu lực đến {vn_time(e['valid_to'])}.)"
                found.append(Source(code=e["code"], table=e["table"], text=text, score=min(score, 1.0),
                                    valid_from=e["valid_from"], valid_to=e["valid_to"]))
        found.sort(key=lambda s: (-s.score, -(s.valid_from or datetime.min).timestamp() if s.valid_from else 0))
        return found[:k]

    def policy(self, topic: str) -> Source | None:
        for r in self.policy_rows:
            if r["topic"] == topic:
                return Source(code=r["policy_id"], table="Brand_Policy", text=r["rule"])
        return None
