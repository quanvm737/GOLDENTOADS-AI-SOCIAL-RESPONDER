from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api import create_app
from app.engine import Engine
from app.knowledge import KnowledgeBase
from app.llm import MockLLM
from app.store import Store

DATA = Path(__file__).parent.parent / "data" / "mock"


def at(s):
    return datetime.fromisoformat(s)


def codes(sources):
    return [s.code for s in sources]


@pytest.fixture()
def kb():
    return KnowledgeBase.load(DATA)


def row(code="ADM-001", **kw):
    base = {"code": code, "title": "Có tặng thẻ quà sinh nhật không", "content": "Có, thẻ quà sinh nhật được tặng vào ngày sinh.",
            "film_id": None, "topic": None, "valid_from": None, "valid_to": None, "replaces": None}
    return {**base, **kw}


def test_admin_entry_is_found_and_cited(kb):
    assert kb.search("tặng thẻ quà sinh nhật có không", None, at("2026-10-23 10:00:00")) == []
    kb.set_admin([row()])
    found = kb.search("tặng thẻ quà sinh nhật có không", None, at("2026-10-23 10:00:00"))
    assert codes(found) == ["ADM-001"] and found[0].table == "Admin" and "ngày sinh" in found[0].text


def test_admin_entry_respects_its_validity(kb):
    kb.set_admin([row(valid_from="2026-10-10 00:00:00", valid_to="2026-10-20 00:00:00")])
    ask = lambda t: codes(kb.search("tặng thẻ quà sinh nhật có không", None, at(t)))
    assert ask("2026-10-05 00:00:00") == [] and ask("2026-10-15 00:00:00") == ["ADM-001"] and ask("2026-10-25 00:00:00") == []


def test_replacing_closes_the_old_source_at_that_moment(kb):
    old = kb.search("gói CINE giá bao nhiêu", None, at("2026-10-15 00:00:00"), topic="pricing")[0].code
    kb.set_admin([row(title="Gói CINE giá bao nhiêu", content="Gói CINE giá 99.000đ/tháng.",
                      valid_from="2026-10-10 00:00:00", replaces=old)])
    before = codes(kb.search("gói CINE giá bao nhiêu", None, at("2026-10-05 00:00:00"), topic="pricing"))
    after = codes(kb.search("gói CINE giá bao nhiêu", None, at("2026-10-15 00:00:00"), topic="pricing"))
    assert old not in after and after[0] == "ADM-001"
    kb.set_admin([])
    assert kb.search("gói CINE giá bao nhiêu", None, at("2026-10-15 00:00:00"), topic="pricing")[0].code == old
    assert before  # trước ngày thay thế vẫn trả lời bằng nguồn cũ


def test_store_keeps_admin_entries(tmp_path):
    s = Store(tmp_path / "a.db")
    code = s.add_admin({"title": "t", "content": "c", "film_id": None, "topic": None,
                        "valid_from": None, "valid_to": None, "replaces": None})
    assert code == "ADM-001" and [r["code"] for r in s.list_admin()] == ["ADM-001"]
    assert Store(tmp_path / "a.db").list_admin()[0]["title"] == "t"
    assert s.remove_admin("ADM-001") is True and s.list_admin() == [] and s.remove_admin("ADM-001") is False


@pytest.fixture()
def client(tmp_path):
    engine = Engine(KnowledgeBase.load(DATA), MockLLM())
    with TestClient(create_app(engine, Store(tmp_path / "a.db"), ingest=False)) as c:
        yield c


def ask(c, text):
    return c.post("/ask", json={"content": text, "created_at": "2026-10-23T10:00:00"}).json()["answer"]


def test_admin_answer_changes_the_next_reply(client):
    assert ask(client, "Có tặng thẻ quà sinh nhật không ad?")["action"] == "ask_clarify"      # chưa có nguồn: hỏi làm rõ trước khi chuyển người
    r = client.post("/knowledge/admin", json={"title": "Có tặng thẻ quà sinh nhật không",
                                              "content": "Có, thẻ quà sinh nhật được tặng vào ngày sinh."})
    assert r.status_code == 200 and r.json()["code"] == "ADM-001"
    a = ask(client, "Có tặng thẻ quà sinh nhật không ad?")
    assert a["action"] == "auto_reply" and a["sources"] == ["ADM-001"]
    assert client.delete("/knowledge/admin/ADM-001").status_code == 200
    assert ask(client, "Có tặng thẻ quà sinh nhật không ad?")["action"] == "ask_clarify"


@pytest.mark.parametrize("body", [
    {"title": "", "content": "x"}, {"title": "x", "content": " "},
    {"title": "x", "content": "y", "valid_from": "2026-10-10 00:00:00", "valid_to": "2026-10-01 00:00:00"},
    {"title": "x", "content": "y", "film_id": "FILM999"},
    {"title": "x", "content": "y", "replaces": "NOPE", "valid_from": "2026-10-10 00:00:00"},
    {"title": "x", "content": "y", "replaces": "KN002"},
])
def test_bad_admin_entries_are_rejected(client, body):
    assert client.post("/knowledge/admin", json=body).status_code == 422


def test_admin_entries_are_listed_and_survive_restart(tmp_path):
    store = Store(tmp_path / "a.db")
    with TestClient(create_app(Engine(KnowledgeBase.load(DATA), MockLLM()), store, ingest=False)) as c:
        c.post("/knowledge/admin", json={"title": "Có tặng thẻ quà sinh nhật không", "content": "Có, tặng vào ngày sinh."})
        assert [e["code"] for e in c.get("/knowledge/admin").json()] == ["ADM-001"]
    with TestClient(create_app(Engine(KnowledgeBase.load(DATA), MockLLM()), Store(tmp_path / "a.db"), ingest=False)) as c:
        assert ask(c, "Có tặng thẻ quà sinh nhật không ad?")["sources"] == ["ADM-001"]
