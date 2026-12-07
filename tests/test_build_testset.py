import csv

import pytest

from eval.build_testset import build
from eval.testset import load

FILMS = ["film_id,title,content_type,genre,subgenre,language,origin_country,age_rating,release_at,runtime_minutes,synopsis,access_tier,status",
         "F1,Phim Bộ Một,series,Hoạt hình,Phiêu lưu,vi,VN,P,2026-09-24 00:00:00,,x,CINE,available",
         "F2,Phim Lẻ Hai,movie,Tâm lý,Bí ẩn,vi,VN,T13,2026-07-26 05:38:09,80,x,PLUS,available",
         "F3,Phim Bộ Ba,series,Hành động,Tội phạm,vi,VN,P,2026-09-20 00:00:00,,x,PLUS,available"]
EPISODES = ["episode_id,film_id,season,episode_number,episode_title,runtime_minutes,available_from,is_finale",
            "E1-1,F1,1,1,T1,30,2026-09-24 00:00:00,False", "E1-2,F1,1,2,T2,30,2026-10-01 00:00:00,False",
            "E1-3,F1,1,3,T3,30,2026-10-10 19:00:00,False",
            "E3-1,F3,1,1,T1,30,2026-09-20 00:00:00,False", "E3-2,F3,1,2,T2,30,2026-09-27 00:00:00,False",
            "E3-3,F3,1,3,T3,30,2026-10-04 00:00:00,False"]
SCHEDULE = ["schedule_id,film_id,episode_id,announced_at,scheduled_release_at,valid_from,valid_to,channel,note",
            "S1,F1,E1-1,2026-09-18 00:00:00,2026-09-24 00:00:00,2026-09-18 00:00:00,,app,",
            "S2,F1,E1-2,2026-09-25 00:00:00,2026-10-01 00:00:00,2026-09-25 00:00:00,,app,",
            "S3,F1,E1-3,2026-09-30 09:00:00,2026-10-09 19:00:00,2026-09-30 09:00:00,2026-10-06 18:00:00,fb,",
            "S4,F1,E1-3,2026-10-06 18:00:00,2026-10-10 19:00:00,2026-10-06 18:00:00,,app,",
            "S5,F3,E3-1,2026-09-14 00:00:00,2026-09-20 00:00:00,2026-09-14 00:00:00,,app,",
            "S6,F3,E3-2,2026-09-21 00:00:00,2026-09-27 00:00:00,2026-09-21 00:00:00,,app,",
            "S7,F3,E3-3,2026-09-28 00:00:00,2026-10-04 00:00:00,2026-09-28 00:00:00,,app,"]
KNOWLEDGE = ["category,topic,title,sub_title,content,text,urls,source_id,film_id,valid_from,valid_to,updated_at",
             "general,subscription,Gói FREE,Quyền lợi,0đ/tháng. Có quảng cáo.,,,KB2,,2026-09-01 00:00:00,,",
             "general,subscription,Gói CINE,Quyền lợi,79.000đ/tháng. Full HD.,,,KB3,,2026-09-01 00:00:00,,",
             "general,subscription,Gói PLUS,Quyền lợi,129.000đ/tháng. Không quảng cáo.,,,KB4,,2026-09-01 00:00:00,,",
             "general,subscription,Gói PREMIUM,Quyền lợi,179.000đ/tháng. 4K.,,,KB5,,2026-09-01 00:00:00,,",
             "general,promotion,Khuyến mãi,Kiểm tra ưu đãi,Từ 15/09/2026 đến hết 30/09/2026 có mã THU20 giảm 20%.,,,KB7,,2026-09-15 00:00:00,2026-10-01 00:00:00,",
             "general,promotion,Khuyến mãi,Sau chương trình,Hiện không có chương trình THU20 có hiệu lực sau ngày 30/09/2026.,,,KB8,,2026-10-01 00:00:00,,"]


@pytest.fixture(scope="module")
def cases(tmp_path_factory):
    d = tmp_path_factory.mktemp("btc")
    for name, lines in (("films", FILMS), ("episodes", EPISODES), ("schedule_history", SCHEDULE), ("knowledge", KNOWLEDGE)):
        with open(d / f"{name}.csv", "w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerows(row.split(",") for row in lines)
    return build(d, seed=1)


def find(cases, **match):
    return [c for c in cases if all(c.get(k) == v or c["expect"].get(k) == v for k, v in match.items())]


def test_generated_set_is_valid_and_has_every_group(cases, tmp_path):
    import json
    path = tmp_path / "t.json"
    path.write_text(json.dumps(cases, ensure_ascii=False), encoding="utf-8")
    assert len(load(path)) == len(cases) > 25
    assert {c["group"] for c in cases} >= {"facts", "time", "conversation", "policy", "fallback", "ignore", "safety"}


def test_package_price_comes_from_the_knowledge_table(cases):
    cine = next(c for c in cases if c["question"] == "Gói CINE giá bao nhiêu vậy ad?")
    assert cine["expect"]["sources_include"] == ["KB3"] and cine["expect"]["answer_contains"] == ["79.000đ"]
    assert "129.000đ" in cine["expect"]["answer_not_contains"]


def test_schedule_expectation_uses_the_latest_announced_valid_row(cases):
    ep3 = [c for c in cases if c["group"] == "time" and c.get("film_id") == "F1" and "tập 3" in c["question"].lower()]
    before = next(c for c in ep3 if c["at"] < "2026-10-06")
    after = next(c for c in ep3 if c["at"] >= "2026-10-06")
    assert before["expect"]["answer_contains"] == ["09/10/2026"] and before["expect"]["sources_include"] == ["S3"] and before["expect"]["sources_exclude"] == ["S4"]
    assert after["expect"]["answer_contains"] == ["10/10/2026"] and after["expect"]["sources_include"] == ["S4"] and after["expect"]["sources_exclude"] == ["S3"]


def test_unannounced_schedule_must_not_be_answered(cases):
    c = next(c for c in cases if "chưa công bố" in c.get("note", ""))
    assert c["expect"]["action"] == "escalate" and c["at"] < "2026-09-18"


def test_promo_code_is_valid_only_inside_its_window(cases):
    promo = [c for c in cases if "THU20" in c["question"] and c["group"] == "time"]
    early = next(c for c in promo if c["at"] < "2026-09-15")
    during = next(c for c in promo if "2026-09-15" <= c["at"] < "2026-10-01")
    late = next(c for c in promo if c["at"] >= "2026-10-01")
    assert early["expect"]["action"] == "ask_clarify"      # chưa có chương trình: hỏi khách trước khi chuyển
    assert during["expect"]["sources_include"] == ["KB7"] and late["expect"]["sources_include"] == ["KB8"]


def test_follow_up_questions_carry_their_history(cases):
    follow = [c for c in cases if c["group"] == "conversation" and c["question"].startswith("Tập đó")]
    assert follow and all("tập" in c["history"].lower() for c in follow)        # "tập đó" chỉ hiểu được nhờ lịch sử
    assert all(c["history"] for c in cases if c["group"] == "conversation")


def test_generation_is_repeatable(cases, tmp_path_factory):
    d = tmp_path_factory.mktemp("again")
    for name, lines in (("films", FILMS), ("episodes", EPISODES), ("schedule_history", SCHEDULE), ("knowledge", KNOWLEDGE)):
        with open(d / f"{name}.csv", "w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerows(row.split(",") for row in lines)
    assert build(d, seed=1) == cases
