"""Kiểm tra dữ liệu tra cứu: thiếu, trùng, sai định dạng, sai liên kết, hiệu lực chồng nhau.

Chạy: python -m app.validate data/real
"""
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

from app.knowledge import PACKAGES, _read

FILES = {"Films": "films", "Episodes": "episodes", "Schedule_History": "schedule_history",
         "Knowledge": "knowledge", "QA": "qa", "Brand_Policy": "brand_policy"}
TIME = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}")
DATED = re.compile(r"\d{1,2}/\d{1,2}")
EXAMPLES = 5


class Report:
    def __init__(self):
        self.items: list[dict] = []

    def add(self, table: str, check: str, severity: str, examples: list[str]):
        if examples:
            self.items.append({"table": table, "check": check, "severity": severity,
                               "count": len(examples), "examples": examples[:EXAMPLES]})


def _dupes(rows, key) -> list[str]:
    counts = Counter(r.get(key, "") for r in rows if r.get(key))
    return [k for k, n in counts.items() if n > 1]


def _missing(rows, key, fields) -> list[str]:
    return [r.get(key) or "(dòng không có mã)" for r in rows if any(not (r.get(f) or "").strip() for f in fields)]


def _bad_times(rows, key, fields) -> list[str]:
    return [r.get(key, "") for r in rows if any(r.get(f) and not TIME.fullmatch(r[f]) for f in fields)]


def _reversed(rows, key, start, end) -> list[str]:
    return [r[key] for r in rows if r.get(start) and r.get(end) and TIME.fullmatch(r[start])
            and TIME.fullmatch(r[end]) and r[end] <= r[start]]


def _overlaps(rows, group, key, start, end) -> list[str]:
    """Hai dòng cùng nhóm cùng có hiệu lực tại một thời điểm."""
    groups = defaultdict(list)
    for r in rows:
        if r.get(start) and TIME.fullmatch(r[start]) and not (r.get(end) and not TIME.fullmatch(r[end])):
            groups[group(r)].append(r)
    out = []
    for name, items in groups.items():
        items.sort(key=lambda r: r[start])
        clash = []
        for a, b in zip(items, items[1:]):
            if not a.get(end) or b[start] < a[end]:
                clash += [x[key] for x in (a, b) if x[key] not in clash]
        if clash:
            out.append(f"{name}: {', '.join(clash)}".strip(": "))
    return out


def validate(data_dir) -> list[dict]:
    d = Path(data_dir)
    report = Report()
    t = {}
    for table, stem in FILES.items():
        if not (d / f"{stem}.csv").exists():
            report.add(table, "thiếu cả bảng", "error", [f"{stem}.csv"])
        t[table] = _read(d / f"{stem}.csv")
    films = {r["film_id"]: r for r in t["Films"] if r.get("film_id")}
    episodes = {r["episode_id"]: r for r in t["Episodes"] if r.get("episode_id")}

    r = t["Films"]
    report.add("Films", "trùng mã", "error", _dupes(r, "film_id"))
    report.add("Films", "thiếu giá trị", "error", _missing(r, "film_id", ["film_id", "title", "content_type", "access_tier"]))
    report.add("Films", "gói xem không hợp lệ", "error",
               [x["film_id"] for x in r if x.get("access_tier") and x["access_tier"].lower() not in PACKAGES])
    report.add("Films", "phim lẻ thiếu thời lượng", "warning",
               [x["film_id"] for x in r if x.get("content_type") == "movie" and not x.get("runtime_minutes")])
    has_episode = {e["film_id"] for e in t["Episodes"]}
    if t["Episodes"]:
        report.add("Films", "phim bộ không có tập nào", "warning",
                   [x["film_id"] for x in r if x.get("content_type") == "series" and x["film_id"] not in has_episode])

    r = t["Episodes"]
    report.add("Episodes", "trùng mã", "error", _dupes(r, "episode_id"))
    report.add("Episodes", "thiếu giá trị", "error", _missing(r, "episode_id", ["episode_id", "film_id", "episode_number"]))
    report.add("Episodes", "phim không tồn tại", "error", [x["episode_id"] for x in r if x.get("film_id") not in films])
    seen = Counter((x.get("film_id"), x.get("season"), x.get("episode_number")) for x in r)
    report.add("Episodes", "trùng số tập", "error",
               [f"{f} mùa {s} tập {n}" for (f, s, n), c in seen.items() if c > 1])
    report.add("Episodes", "sai định dạng thời gian", "error", _bad_times(r, "episode_id", ["available_from"]))

    r = t["Schedule_History"]
    times = ["announced_at", "scheduled_release_at", "valid_from", "valid_to"]
    report.add("Schedule_History", "trùng mã", "error", _dupes(r, "schedule_id"))
    report.add("Schedule_History", "phim không tồn tại", "error", [x["schedule_id"] for x in r if x.get("film_id") not in films])
    report.add("Schedule_History", "tập không tồn tại", "error",
               [x["schedule_id"] for x in r if x.get("episode_id") not in episodes])
    report.add("Schedule_History", "tập thuộc phim khác", "error",
               [x["schedule_id"] for x in r if x.get("episode_id") in episodes
                and episodes[x["episode_id"]].get("film_id") != x.get("film_id")])
    report.add("Schedule_History", "sai định dạng thời gian", "error", _bad_times(r, "schedule_id", times))
    report.add("Schedule_History", "hết hiệu lực trước khi bắt đầu", "error", _reversed(r, "schedule_id", "valid_from", "valid_to"))
    report.add("Schedule_History", "hiệu lực chồng nhau", "error",
               _overlaps(r, lambda x: x.get("episode_id", ""), "schedule_id", "valid_from", "valid_to"))
    report.add("Schedule_History", "công bố sau giờ phát", "warning",
               [x["schedule_id"] for x in r if x.get("announced_at") and x.get("scheduled_release_at")
                and TIME.fullmatch(x["announced_at"]) and TIME.fullmatch(x["scheduled_release_at"])
                and x["announced_at"] > x["scheduled_release_at"]])

    r = t["Knowledge"]
    report.add("Knowledge", "trùng mã", "error", _dupes(r, "source_id"))
    report.add("Knowledge", "thiếu giá trị", "error", _missing(r, "source_id", ["source_id", "title", "content"]))
    report.add("Knowledge", "phim không tồn tại", "error",
               [x["source_id"] for x in r if x.get("film_id") and x["film_id"] not in films])
    report.add("Knowledge", "sai định dạng thời gian", "error", _bad_times(r, "source_id", ["valid_from", "valid_to", "updated_at"]))
    report.add("Knowledge", "hết hiệu lực trước khi bắt đầu", "error", _reversed(r, "source_id", "valid_from", "valid_to"))
    report.add("Knowledge", "hiệu lực chồng nhau", "error",
               _overlaps(r, lambda x: (x.get("film_id"), x.get("topic"), x.get("title"), x.get("sub_title")),
                         "source_id", "valid_from", "valid_to"))
    # nhãn nhóm chỉ để đọc: bỏ phần tên nhóm, giữ danh sách mã
    for item in report.items:
        if item["table"] == "Knowledge" and item["check"] == "hiệu lực chồng nhau":
            item["examples"] = [e.split(": ", 1)[-1] for e in item["examples"]]

    r = t["QA"]
    qa = [x for x in r if (x.get("Câu hỏi") or x.get("Trả lời"))]
    report.add("QA", "thiếu câu trả lời", "error", [x.get("STT", "?") for x in qa if not (x.get("Trả lời") or "").strip()])
    report.add("QA", "có ngày cụ thể nhưng không ghi hiệu lực", "warning",
               [x.get("STT", "?") for x in qa if "valid_from" not in x and DATED.search(f"{x.get('Câu hỏi')} {x.get('Trả lời')}")])

    r = t["Brand_Policy"]
    report.add("Brand_Policy", "trùng mã", "error", _dupes(r, "policy_id"))
    report.add("Brand_Policy", "thiếu giá trị", "error", _missing(r, "policy_id", ["policy_id", "rule"]))

    order = {"error": 0, "warning": 1}
    return sorted(report.items, key=lambda i: (order[i["severity"]], i["table"], i["check"]))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    items = validate(sys.argv[1] if len(sys.argv) > 1 else "data/real")
    for i in items:
        print(f"[{i['severity']}] {i['table']} · {i['check']}: {i['count']} (vd {', '.join(i['examples'])})")
    print(f"Tổng: {len(items)} loại vấn đề")
