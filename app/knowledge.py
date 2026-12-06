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
STATIC_FROM = datetime(2026, 9, 1)      # QA không có cột hiệu lực: áp dụng từ ngày mở bộ dữ liệu
# topic của câu hỏi (BTC phân tích sẵn) -> topic trong bảng Knowledge
TOPICS = {"pricing": {"pricing", "subscription"}, "technical_issue": {"technical_support"},
          "episode_availability": {"technical_support"}, "complaint": {"customer_service_policy"}}
POLICY_GROUPS = {"payment": "public_privacy"}


def norm(text: str) -> str:
    text = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    return "".join(c for c in text if not unicodedata.combining(c))


def tokens(text: str) -> set[str]:
    words = (SYNONYMS.get(w, w) for w in re.findall(r"[a-z0-9]+", norm(text)))
    return {w for w in words if w not in STOP}


def codes(words: set[str]) -> set[str]:
    """Mã như THU20, V502: phải khớp đúng, không đoán."""
    return {w for w in words if re.fullmatch(r"[a-z]+\d+", w)}


def question_parts(query: str) -> list[str]:
    """Tách câu hỏi khi các vế có những nhu cầu thông tin khác nhau."""
    parts = [part.strip() for part in re.split(r"\b(?:và|va)\b|[;?]", query, flags=re.I) if tokens(part)]
    kinds = []
    for part in parts:
        text = norm(part)
        if codes(tokens(part)):
            kinds.append("code")
        elif re.search(r"\b(gia|phi|quyen loi)\b", text):
            kinds.append("plan")
        elif re.search(r"\b(lich (phat|chieu)|tap \d+|thoi luong|dai bao lau)\b", text):
            kinds.append("film")
        elif re.search(r"\b(tai cham|giat|lag|loi phat)\b", text):
            kinds.append("playback")
        elif re.search(r"\bthanh toan\b", text):
            kinds.append("payment")
        else:
            kinds.append(None)
    if len(parts) > 1 and all(kinds) and len(set(kinds)) > 1:
        return parts
    return [query]


def when(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def vn_time(value: datetime) -> str:
    return value.strftime("%H:%M ngày %d/%m/%Y")


def weekday(value: datetime) -> str:
    day = value.weekday()
    names = ("Hai (thứ 2)", "Ba (thứ 3)", "Tư (thứ 4)", "Năm (thứ 5)", "Sáu (thứ 6)", "Bảy (thứ 7)")
    return "Chủ nhật" if day == 6 else f"thứ {names[day]}"


def without_hindsight(text: str) -> str:
    """Bỏ câu báo trước việc nguồn sẽ hết hiệu lực: lúc hỏi chưa ai biết điều đó."""
    return " ".join(x for x in re.split(r"(?<=\.)\s+", text) if "hết hiệu lực" not in x)


def _read(path: Path) -> list[dict]:
    if not path.exists():            # bảng chưa được cấp: coi như không có nguồn
        return []
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _entry(code, table, film_id, category, title, words, text, valid_from, valid_to, part="") -> dict:
    return {"code": code, "table": table, "film_id": film_id, "category": category, "title": tokens(title),
            "words": tokens(words), "text": text, "part": part, "valid_from": valid_from, "valid_to": valid_to}


def _knowledge(path: Path):
    for r in _read(path):
        title, part, body = r["title"], r.get("sub_title") or "", r["content"]
        yield _entry(r.get("source_id") or r["knowledge_id"], "Knowledge", r.get("film_id") or None,
                     r.get("topic") or r.get("category") or "", title, f"{title} {part} {body}",
                     f"{title} — {part}: {body}" if part else body,
                     when(r.get("valid_from")), when(r.get("valid_to")), part)


def _qa(path: Path):
    for r in _read(path):
        if "Câu hỏi" in r:                      # bảng thật: không có phim và không có hiệu lực
            question, answer = r["Câu hỏi"], r["Trả lời"]
            # Dòng tiêu đề mục thì không có đáp. Dòng có ngày cụ thể phụ thuộc thời điểm mà QA
            # không ghi hiệu lực, nên chỉ dùng bản có phiên bản trong Knowledge/Schedule_History.
            if not question or not answer or re.search(r"\d{1,2}/\d{1,2}", f"{question} {answer}"):
                continue
            code, film_id, start, end = f"QA-{r['STT']}", None, STATIC_FROM, None
        else:
            question, answer = r["question"], r["answer"]
            code, film_id = r["qa_id"], r.get("film_id") or None
            start, end = when(r.get("valid_from")), when(r.get("valid_to"))
        yield _entry(code, "QA", film_id, "", question, f"{question} {answer}",
                     f"Hỏi: {question} Đáp: {answer}", start, end)


def _schedule_row(r: dict, numbers: dict) -> dict:
    episode = r.get("episode_no") or numbers.get(r.get("episode_id")) or r["episode_id"].rsplit("-", 1)[-1]
    return {**r, "episode_no": int(episode), "air_at": r.get("air_at") or r["scheduled_release_at"]}


def valid(start: datetime | None, end: datetime | None, at: datetime) -> bool:
    return not (start and start > at) and not (end and at >= end)


class KnowledgeBase:
    def __init__(self, films, schedules, entries, policies):
        self.films = films
        self.schedules = schedules
        self.base_entries = entries          # từ file của BTC, không bao giờ bị sửa
        self.policy_rows = policies
        self.data_dir = ""
        self._use(entries)

    def _use(self, entries) -> None:
        df: dict[str, int] = {}
        for e in entries:
            for w in e["words"]:
                df[w] = df.get(w, 0) + 1
        self.df, self.entries = df, entries

    def set_admin(self, rows: list[dict]) -> None:
        """Gộp kiến thức do admin thêm vào bản gốc. Gọi lại với danh sách mới là thay hẳn lớp admin.
        Dòng có `replaces` làm nguồn cũ hết hiệu lực đúng lúc dòng mới bắt đầu; trước đó nguồn cũ vẫn đúng."""
        entries = [dict(e) for e in self.base_entries]
        by_code = {e["code"]: e for e in entries}
        for r in rows:
            start, end = when(r.get("valid_from")), when(r.get("valid_to"))
            old = by_code.get(r.get("replaces") or "")
            if old and start and (old["valid_to"] is None or old["valid_to"] > start):
                old["valid_to"] = start
            e = _entry(r["code"], "Admin", r.get("film_id") or None, r.get("topic") or "", r["title"],
                       f"{r['title']} {r['content']}", f"Hỏi: {r['title']}. Đáp: {r['content']}", start, end)
            entries.append(e)
            by_code[e["code"]] = e
        self._use(entries)

    @classmethod
    def load(cls, data_dir) -> "KnowledgeBase":
        d = Path(data_dir)
        if not (d / "films.csv").exists():
            raise FileNotFoundError(f"Không thấy {d / 'films.csv'}")
        films = {r["film_id"]: r for r in _read(d / "films.csv")}
        entries = [*_knowledge(d / "knowledge.csv"), *_qa(d / "qa.csv")]
        numbers = {r["episode_id"]: r["episode_number"] for r in _read(d / "episodes.csv") if r.get("episode_number")}
        schedules = [_schedule_row(r, numbers) for r in _read(d / "schedule_history.csv")]
        kb = cls(films, schedules, entries, _read(d / "brand_policy.csv"))
        kb.name = d.name
        kb.data_dir = str(d)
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
            if not valid(when(r.get("valid_from")), when(r.get("valid_to")), at):
                continue
            ep = r["episode_no"]
            if episode_no is not None and ep != episode_no:
                continue
            if ep not in latest or when(r["announced_at"]) > when(latest[ep]["announced_at"]):
                latest[ep] = r
        out = []
        for ep, r in sorted(latest.items()):
            air = when(r["air_at"])
            state = "đã tới giờ phát" if air <= at else "chưa tới giờ phát"
            note = "" if r.get("valid_to") else r.get("note", "")   # dòng sau này bị thay: ghi chú viết về sau
            out.append(Source(
                code=r["schedule_id"], table="Schedule_History", valid_from=when(r["announced_at"]),
                text=f"Tập {ep} của {self.title(film_id)} phát lúc {vn_time(air)}, {weekday(air)} ({state} tại lúc hỏi). {note}".strip(),
            ))
        if out and episode_no is not None:
            out += self._episode_notes(film_id, episode_no, at)
        return out

    def _episode_notes(self, film_id: str, episode_no: int, at: datetime) -> list[Source]:
        """Dòng Knowledge cùng tập còn hiệu lực, để trích được cả mã KB."""
        wanted = re.compile(rf"tap {episode_no}\b")
        return [Source(code=e["code"], table=e["table"], text=without_hindsight(e["text"]),
                       valid_from=e["valid_from"], valid_to=e["valid_to"])
                for e in self.entries
                if e["film_id"] == film_id and e["category"] == "release_schedule"
                and wanted.match(norm(e["part"])) and valid(e["valid_from"], e["valid_to"], at)]

    def search(self, query: str, film_id: str | None, at: datetime, k: int = 5,
               topic: str | None = None) -> list[Source]:
        parts = question_parts(query)
        if len(parts) == 1:
            return self._search_words(tokens(query), film_id, at, k, topic)
        ranked = [self._search_words(tokens(part), film_id, at, k, topic) for part in parts]
        merged: dict[str, Source] = {}
        for rank in range(max(map(len, ranked))):
            for sources in ranked:
                if rank < len(sources):
                    source = sources[rank]
                    merged.setdefault(source.code, source)
        return list(merged.values())[:k]

    def _search_words(self, asked: set[str], film_id: str | None, at: datetime,
                      k: int, topic: str | None) -> list[Source]:
        packages, wanted_codes = asked & PACKAGES, codes(asked)
        weight = {w: math.log(1 + (len(self.entries) + 1) / (1 + self.df.get(w, 0))) for w in asked}
        total = sum(weight.values()) or 1.0
        found = []
        for e in self.entries:
            if not valid(e["valid_from"], e["valid_to"], at):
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
            if e["title"] and not (e["film_id"] and e["part"]):     # tên phim không đủ để coi là khớp
                score = max(score, len(asked & e["title"]) / len(e["title"]))
            if topic and (topic == e["category"] or e["category"] in TOPICS.get(topic, ())):
                if topic == "pricing" and not packages:
                    if named or e["category"] == "pricing":
                        score = max(score, 0.6)  # hỏi bảng giá chung
                elif hit:
                    score += 0.3
            if wanted_codes:
                # The validity, film and exact-code filters already accepted this source.
                score = max(score, 0.5)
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
            group = r.get("policy_group") or r.get("topic")
            if group in (topic, POLICY_GROUPS.get(topic)):
                return Source(code=r["policy_id"], table="Brand_Policy", text=r["rule"])
        return None
