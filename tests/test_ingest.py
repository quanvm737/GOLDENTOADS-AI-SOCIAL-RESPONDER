import asyncio
import json

from app.ingest import handle_message
from app.store import Store
from tests.test_store import event


def test_event_enqueued_once(tmp_path):
    s, queue = Store(tmp_path / "a.db"), asyncio.Queue()
    for eid in ("E1", "E1", "E2"):          # E2: dòng retry, cùng message_id
        handle_message(json.dumps(event(eid)), s, queue)
    assert queue.qsize() == 1 and s.stats()["events"] == 2


def test_non_event_ignored(tmp_path):
    s, queue = Store(tmp_path / "a.db"), asyncio.Queue()
    handle_message(json.dumps({"type": "connection_established"}), s, queue)
    other = event()
    other["payload"]["pipeline_stage"] = "RAW"
    handle_message(json.dumps(other), s, queue)
    assert queue.qsize() == 0


def test_bad_json_ignored(tmp_path):
    s, queue = Store(tmp_path / "a.db"), asyncio.Queue()
    for raw in ("not json{", "[1]", json.dumps({"type": "event", "event_id": "E9", "payload": {}})):
        handle_message(raw, s, queue)
    assert queue.qsize() == 0
