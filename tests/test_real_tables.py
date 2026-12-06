"""Đọc đúng cột thật của file Excel BTC (dữ liệu trong test là bản rút gọn tự viết)."""
from datetime import datetime

import openpyxl
import pytest

from app.import_xlsx import convert
from app.knowledge import KnowledgeBase

SHEETS = {
    "Films": [["film_id", "title", "content_type", "runtime_minutes", "access_tier"],
              ["FILM001", "Frost & Glow", "series", None, "CINE"],
              ["FILM002", "Chuyến Xe Cuối", "movie", 80.0, "PLUS"]],
    "Episodes": [["episode_id", "film_id", "season", "episode_number"],
                 ["EP001-03", "FILM001", 1.0, 3.0]],
    "Schedule_History": [
        ["schedule_id", "film_id", "episode_id", "announced_at", "scheduled_release_at",
         "valid_from", "valid_to", "channel", "note"],
        ["SCH0003", "FILM001", "EP001-03", "2026-09-30 09:00:00", "2026-10-09 19:00:00",
         "2026-09-30 09:00:00", "2026-10-06 18:00:00", "facebook", "Lịch cũ trước khi điều chỉnh."],
        ["SCH0004", "FILM001", "EP001-03", "2026-10-06 18:00:00", "2026-10-10 19:00:00",
         "2026-10-06 18:00:00", None, "official_app", "Lịch cập nhật."]],
    "Knowledge": [
        ["category", "topic", "title", "sub_title", "content", "source_id", "film_id", "valid_from", "valid_to"],
        ["general", "subscription", "Gói FREE", "Quyền lợi", "0đ/tháng.", "KB0002", None, "2026-09-01 00:00:00", None],
        ["general", "subscription", "Gói CINE", "Quyền lợi", "79.000đ/tháng.", "KB0003", None, "2026-09-01 00:00:00", None],
        ["general", "subscription", "Gói PLUS", "Quyền lợi", "129.000đ/tháng.", "KB0004", None, "2026-09-01 00:00:00", None],
        ["general", "subscription", "Gói PREMIUM", "Quyền lợi", "179.000đ/tháng.", "KB0005", None, "2026-09-01 00:00:00", None],
        ["general", "subscription", "Hủy tự gia hạn", "Hướng dẫn", "Vào Tài khoản.", "KB0011", None, "2026-09-01 00:00:00", None],
        ["general", "technical_support", "Mã lỗi V502", "Phát video", "Lỗi tải trình phát.", "KB0025", None, "2026-09-01 00:00:00", None],
        ["catalog", "release_schedule", "Frost & Glow", "Tập 3 - thông báo cũ", "Dự kiến 19:00 ngày 09/10/2026. Lịch này hết hiệu lực từ 18:00 ngày 06/10/2026.",
         "KB0068", "FILM001", "2026-09-30 09:00:00", "2026-10-06 18:00:00"],
        ["catalog", "release_schedule", "Frost & Glow", "Tập 3 - lịch cập nhật", "Phát 19:00 ngày 10/10/2026.",
         "KB0069", "FILM001", "2026-10-06 18:00:00", None]],
    "QA": [["STT", "Câu hỏi", "Trả lời"],
           ["I. Tổng quan", None, None],
           [2.0, "Xem LumaPlay trên thiết bị nào?", "Điện thoại, web, tablet và smart TV."],
           [12.0, "Frost & Glow tập 3 phát ngày nào?", "19:00 ngày 10/10/2026."]],
    "Brand_Policy": [["policy_id", "policy_group", "rule", "effective_from"],
                     ["POL003", "public_privacy", "Không yêu cầu OTP.", "2026-09-01 00:00:00"],
                     ["POL004", "refund", "Không tự cam kết hoàn tiền.", "2026-09-01 00:00:00"]],
}


@pytest.fixture(scope="module")
def kb(tmp_path_factory):
    d = tmp_path_factory.mktemp("xlsx")
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, rows in SHEETS.items():
        ws = wb.create_sheet(name)
        for r in rows:
            ws.append(r)
    wb.save(d / "btc.xlsx")
    convert(d / "btc.xlsx", d / "out")
    return KnowledgeBase.load(d / "out")


def at(s):
    return datetime.fromisoformat(s)


def codes(sources):
    return [s.code for s in sources]


def test_whole_numbers_have_no_decimal(kb):
    assert "80 phút" in kb.film_info("FILM002").text


def test_old_schedule_before_change(kb):
    found = kb.schedule("FILM001", 3, at("2026-10-05 10:00:00"))
    assert codes(found) == ["SCH0003", "KB0068"] and "09/10/2026" in found[0].text


def test_later_knowledge_is_not_leaked_into_old_schedule(kb):
    text = " ".join(s.text for s in kb.schedule("FILM001", 3, at("2026-10-05 10:00:00")))
    assert "hết hiệu lực" not in text and "Lịch cũ" not in text and "06/10" not in text


def test_schedule_states_weekday(kb):
    assert "thứ Sáu (thứ 6)" in kb.schedule("FILM001", 3, at("2026-10-05 10:00:00"))[0].text


def test_new_schedule_after_change(kb):
    found = kb.schedule("FILM001", 3, at("2026-10-07 10:00:00"))
    assert codes(found) == ["SCH0004", "KB0069"] and "10/10/2026" in found[0].text


def test_price_of_named_package(kb):
    top = kb.search("Gói CINE giá bao nhiêu vậy ad?", "FILM002", at("2026-10-23 10:00:00"), topic="pricing")[0]
    assert top.code == "KB0003" and "Gói CINE" in top.text and "79.000" in top.text


def test_price_list_has_all_packages(kb):
    found = codes(kb.search("Cho xin bảng giá mới nhất", None, at("2026-10-23 10:00:00"), topic="pricing"))
    assert {"KB0002", "KB0003", "KB0004", "KB0005"} <= set(found) and "KB0011" not in found


def test_error_code_with_event_topic(kb):
    found = kb.search("Màn hình cứ xoay vòng, lỗi V502 hả ad", None, at("2026-10-24 10:00:00"), topic="technical_issue")
    assert codes(found) == ["KB0025"]


def test_static_qa_is_a_source(kb):
    found = kb.search("xem trên thiết bị nào", None, at("2026-10-01 10:00:00"))
    assert codes(found) == ["QA-2"]


def test_dated_qa_without_validity_is_not_used(kb):
    found = kb.search("Frost & Glow tập 3 phát ngày nào", "FILM001", at("2026-10-01 10:00:00"))
    assert "QA-12" not in codes(found)


def test_policy_groups(kb):
    assert kb.policy("refund").code == "POL004" and kb.policy("payment").code == "POL003"
