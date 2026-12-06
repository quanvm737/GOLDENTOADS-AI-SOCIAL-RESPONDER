"""Nhận Social_Events từ WebSocket của BTC. Chỉ nhận, không gửi gì."""
import asyncio
import json
import logging

import websockets

from app.models import Question

log = logging.getLogger("ingest")


def handle_message(raw: str, store, queue) -> None:
    """Lưu ngay mọi event (kể cả dòng retry); mỗi message_id chỉ đưa vào hàng đợi một lần."""
    try:
        msg = json.loads(raw)
        if msg.get("type") != "event" or msg["payload"].get("pipeline_stage") != "ANALYZED_ONLY":
            return
        q = Question.from_event(msg)
    except (ValueError, KeyError, TypeError, AttributeError):
        log.warning("bỏ qua bản tin không đọc được")
        return
    if store.save_event(msg) and store.claim(q.message_id):
        queue.put_nowait(q)


async def run_ingest(url: str, store, queue, status: dict) -> None:
    delay = 1
    while True:
        try:
            async with websockets.connect(url, max_size=2**22) as ws:
                status["connected"], delay = True, 1
                async for raw in ws:
                    handle_message(raw, store, queue)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.warning("mất kết nối: %s", type(e).__name__)
        status["connected"] = False
        await asyncio.sleep(delay)
        delay = min(delay * 2, 30)
