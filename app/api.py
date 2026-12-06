import asyncio
import logging
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from app.config import WS_URL, Settings
from app.ingest import run_ingest
from app.insights import summarize
from app.models import Answer, Question

log = logging.getLogger("api")
STATIC = Path(__file__).parent / "static"


class Ask(BaseModel):
    content: str = Field(max_length=1000)
    film_id: str | None = None
    created_at: datetime | None = None
    conversation_history: str | None = Field(default=None, max_length=2000)
    conversation_id: str | None = None
    topic: str | None = None


def create_app(engine, store, ingest: bool, ws_url: str = WS_URL, workers: int = 8) -> FastAPI:
    status = {"connected": False}

    def process(q: Question) -> Answer:
        try:
            a = engine.answer(q)
        except Exception as e:
            log.exception("lỗi xử lý %s", q.message_id)
            a = Answer(message_id=q.message_id, action="escalate", reason=f"lỗi hệ thống: {type(e).__name__}",
                       answer="LumaPlay đã chuyển câu hỏi của bạn đến nhân viên hỗ trợ.")
        store.save_answer(q, a)
        return a

    async def worker(queue):
        while True:
            q = await queue.get()
            try:
                await asyncio.to_thread(process, q)
            except Exception:
                log.exception("không lưu được %s", q.message_id)
            finally:
                queue.task_done()

    @asynccontextmanager
    async def lifespan(app):
        queue = asyncio.Queue()
        app.state.queue = queue
        for q in store.pending():
            if store.claim(q.message_id):
                queue.put_nowait(q)
        tasks = [asyncio.create_task(worker(queue)) for _ in range(workers)]
        if ingest:
            tasks.append(asyncio.create_task(run_ingest(ws_url, store, queue, status)))
        yield
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    app = FastAPI(title="LumaPlay AI Response Engine", lifespan=lifespan)

    @app.post("/ask")
    def ask(body: Ask):
        if not body.content.strip():
            raise HTTPException(422, "Câu hỏi trống")
        data = body.model_dump()
        data["created_at"] = data["created_at"] or datetime.now().replace(microsecond=0)
        q = Question(message_id=f"ASK-{uuid.uuid4().hex[:10]}", **data)
        a = process(q)
        return {"question": q, "answer": a}

    @app.get("/answers")
    def answers(limit: int = 50, action: str | None = None, reason: str | None = None,
                contains: str | None = None):
        return store.recent(max(1, min(limit, 500)), action, reason, contains)

    @app.get("/insights")
    def insights():
        """Từ khóa, phim, chủ đề, cảm xúc của các câu đã xử lý (bỏ spam)."""
        kb = getattr(engine, "kb", None)
        titles = {k: v["title"] for k, v in kb.films.items()} if kb else {}
        return summarize(store.recent(5000), titles)

    @app.get("/answers/{message_id}")
    def one(message_id: str):
        row = store.get(message_id)
        if not row:
            raise HTTPException(404, "Chưa có câu trả lời")
        return row

    @app.get("/stats")
    def stats():
        kb = getattr(engine, "kb", None)
        return {**store.stats(), "data": getattr(kb, "name", ""), "ingest": ingest, "connected": status["connected"],
                "waiting": app.state.queue.qsize()}

    @app.get("/films")
    def films():
        kb = getattr(engine, "kb", None)
        return [{"film_id": k, "title": v["title"]} for k, v in kb.films.items()] if kb else []

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.get("/", response_class=HTMLResponse)
    def customer_screen():
        return (STATIC / "customer.html").read_text(encoding="utf-8")

    @app.get("/admin", response_class=HTMLResponse)
    def admin_screen():
        return (STATIC / "admin.html").read_text(encoding="utf-8")

    return app


def __getattr__(name):
    """`uvicorn app.api:app` dựng app từ cấu hình; test import file này không dựng gì."""
    if name != "app":
        raise AttributeError(name)
    from app.engine import build_engine
    from app.store import Store

    s = Settings()
    built = create_app(build_engine(s), Store(s.db_path), ingest=s.ingest == "on", ws_url=s.ws_url)
    globals()["app"] = built
    return built
