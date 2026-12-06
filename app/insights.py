"""Thống kê từ các bình luận đã xử lý: từ khóa, phim, chủ đề, cảm xúc."""
import re
from collections import Counter

STOP = set("""ad admin ơi oi ạ nhé nha nhỉ hả hen hén mình bạn em anh chị tôi của là và có không khong được
này đó ấy kia cho với thì mà rồi vậy đã đang sẽ những các một cái nào gì sao thế bao nhiêu lắm quá
rất cũng còn hay hoặc nếu khi lúc như để ở trong trên dưới ra vào lên xuống nữa đi lại thôi chứ
ơiii luôn nè nhen ha hả ko k dc đc lumaplay ơi minh giup khong duoc cho voi nhe nha oi hỏi muốn xin giúp nhờ biết thấy xem mở làm mấy đâu dù chỗ thêm báo cảm ơn mọi người hôm nay vẫn chưa hai lần dùng""".split())


def _tokens(text: str) -> list[str]:
    """Chữ hợp lệ giữ nguyên; từ đệm, số, ký hiệu thành "" để không ghép cụm qua chúng."""
    out = []
    for piece in re.findall(r"[^\W_]+|\s+|.", text.lower()):
        if piece.isspace():
            continue
        out.append(piece if not piece.isdigit() and piece.isalnum() and len(piece) > 1 and piece not in STOP else "")
    return out


def keywords(texts: list[str], top: int = 60, min_count: int = 3) -> list[dict]:
    """Cụm hai chữ đi liền nhau thắng chữ lẻ ("gia hạn" thay vì "gia" và "hạn")."""
    single, pairs = Counter(), Counter()
    for text in texts:
        seq = _tokens(text)
        single.update(w for w in seq if w)
        pairs.update((a, b) for a, b in zip(seq, seq[1:]) if a and b)
    left = dict(single)
    found: Counter = Counter()
    for (a, b), n in sorted(pairs.items(), key=lambda x: (-x[1], x[0])):
        if n >= min_count and left[a] > 0 and left[b] > 0 and n * 2 >= min(single[a], single[b]):
            found[f"{a} {b}"] = n
            left[a] -= n
            left[b] -= n
    found.update({w: n for w, n in left.items() if n >= min_count})
    return [{"text": w, "count": n} for w, n in sorted(found.items(), key=lambda x: (-x[1], x[0]))[:top]]


def summarize(rows: list[dict], titles: dict[str, str], top: int = 60, min_count: int = 3) -> dict:
    """rows: kết quả Store.recent. Bỏ spam khỏi mọi thống kê."""
    rows = [r for r in rows if r["answer"]["reason"] != "spam"]
    films = Counter(r["question"]["film_id"] for r in rows if r["question"].get("film_id"))
    return {
        "total": len(rows),
        "words": keywords([r["question"]["content"] for r in rows], top, min_count),
        "films": [{"film_id": f, "title": titles.get(f, f), "count": n} for f, n in films.most_common(10)],
        "topics": dict(Counter(r["question"]["topic"] for r in rows if r["question"].get("topic")).most_common()),
        "sentiments": dict(Counter(r["question"]["sentiment"] for r in rows if r["question"].get("sentiment")).most_common()),
    }
