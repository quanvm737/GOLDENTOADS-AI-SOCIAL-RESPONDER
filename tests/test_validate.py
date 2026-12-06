import csv

from app.validate import validate

FILMS = ["film_id,title,content_type,access_tier,runtime_minutes",
         "F1,Phim Một,series,CINE,", "F2,Phim Hai,movie,PLUS,", "F2,Phim Hai bản sao,movie,GOLD,90",
         "F3,,movie,FREE,80"]
EPISODES = ["episode_id,film_id,season,episode_number",
            "E1,F1,1,1", "E2,F1,1,2", "E2,F1,1,3", "E4,F9,1,1", "E5,F1,1,1"]
SCHEDULE = ["schedule_id,film_id,episode_id,announced_at,scheduled_release_at,valid_from,valid_to",
            "S1,F1,E1,2026-09-01 00:00:00,2026-09-10 00:00:00,2026-09-01 00:00:00,2026-09-05 00:00:00",
            "S2,F1,E1,2026-09-03 00:00:00,2026-09-11 00:00:00,2026-09-03 00:00:00,",
            "S3,F1,E9,2026-09-01 00:00:00,2026-09-10 00:00:00,2026-09-01 00:00:00,",
            "S4,F1,E2,01/09/2026,2026-09-10 00:00:00,2026-09-01 00:00:00,",
            "S5,F1,E2,2026-09-20 00:00:00,2026-09-10 00:00:00,2026-09-20 00:00:00,2026-09-19 00:00:00",
            "S6,F2,E2,2026-09-01 00:00:00,2026-09-10 00:00:00,2026-09-01 00:00:00,"]
KNOWLEDGE = ["category,topic,title,sub_title,content,source_id,film_id,valid_from,valid_to",
             "general,promotion,Khuyến mãi,Mã,Giảm 20%,K1,,2026-09-01 00:00:00,2026-10-01 00:00:00",
             "general,promotion,Khuyến mãi,Mã,Giảm 30%,K2,,2026-09-20 00:00:00,",
             "general,pricing,Giá,,Giá A,K3,F7,2026-09-01 00:00:00,",
             "general,pricing,Giá,,,K3,,2026-09-01 00:00:00,"]
QA = ["STT,Câu hỏi,Trả lời", "I. Tổng quan,,", "1,LumaPlay là gì?,Nền tảng xem phim.",
      "2,Mã THU20 còn không?,", "3,Tập 3 chiếu ngày nào?,Ngày 10/10/2026."]
POLICY = ["policy_id,policy_group,rule", "P1,tone,Lịch sự", "P1,tone,Lịch sự lần hai", "P2,refund,"]


def write(d, name, lines):
    with open(d / f"{name}.csv", "w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows(row.split(",") for row in lines)


def found(tmp_path):
    for name, lines in (("films", FILMS), ("episodes", EPISODES), ("schedule_history", SCHEDULE),
                        ("knowledge", KNOWLEDGE), ("qa", QA), ("brand_policy", POLICY)):
        write(tmp_path, name, lines)
    return {(i["table"], i["check"]): i for i in validate(tmp_path)}


def test_each_problem_is_reported_with_examples(tmp_path):
    r = found(tmp_path)
    assert r[("Films", "trùng mã")]["examples"] == ["F2"]
    assert r[("Films", "thiếu giá trị")]["examples"] == ["F3"]
    assert r[("Films", "gói xem không hợp lệ")]["examples"] == ["F2"]
    assert r[("Films", "phim lẻ thiếu thời lượng")]["examples"] == ["F2"]
    assert r[("Episodes", "trùng mã")]["examples"] == ["E2"]
    assert r[("Episodes", "phim không tồn tại")]["examples"] == ["E4"]
    assert r[("Episodes", "trùng số tập")]["examples"] == ["F1 mùa 1 tập 1"]
    assert r[("Schedule_History", "tập không tồn tại")]["examples"] == ["S3"]
    assert r[("Schedule_History", "sai định dạng thời gian")]["examples"] == ["S4"]
    assert r[("Schedule_History", "hết hiệu lực trước khi bắt đầu")]["examples"] == ["S5"]
    overlap = r[("Schedule_History", "hiệu lực chồng nhau")]
    assert overlap["examples"][0] == "E1: S1, S2" and overlap["count"] == 2    # E2 cũng chồng: S4 và S6 cùng còn hạn
    assert r[("Schedule_History", "tập thuộc phim khác")]["examples"] == ["S6"]
    assert r[("Knowledge", "trùng mã")]["examples"] == ["K3"]
    assert r[("Knowledge", "phim không tồn tại")]["examples"] == ["K3"]
    assert r[("Knowledge", "hiệu lực chồng nhau")]["examples"] == ["K1, K2"]
    assert r[("QA", "thiếu câu trả lời")]["examples"] == ["2"]
    assert r[("QA", "có ngày cụ thể nhưng không ghi hiệu lực")]["examples"] == ["3"]
    assert r[("Brand_Policy", "trùng mã")]["examples"] == ["P1"]
    assert r[("Brand_Policy", "thiếu giá trị")]["examples"] == ["P2"]


def test_missing_table_is_reported(tmp_path):
    write(tmp_path, "films", FILMS[:2])
    names = {(i["table"], i["check"]) for i in validate(tmp_path)}
    assert ("Knowledge", "thiếu cả bảng") in names


def test_clean_data_has_no_errors(tmp_path):
    write(tmp_path, "films", ["film_id,title,content_type,access_tier,runtime_minutes", "F1,A,movie,FREE,90"])
    for name in ("episodes", "schedule_history", "knowledge", "qa", "brand_policy"):
        write(tmp_path, name, ["x"])
    assert [i for i in validate(tmp_path) if i["severity"] == "error"] == []
