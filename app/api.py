import asyncio
import logging
import threading
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Literal
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field

from app.config import WS_URL, Settings
from app.ingest import run_ingest
from app.analyst import Analyst
from app.insights import summarize
from app.validate import validate
from eval.baseline import BaselineEngine
from eval.metrics import compute as compute_metrics
from eval.harness import EngineRunner, compare as compare_runs, run as run_eval
from eval.testset import load as load_testset
from app.models import Answer, Question

log = logging.getLogger("api")
STATIC = Path(__file__).parent / "static"


class AdminEntry(BaseModel):
    title: str = Field(max_length=300)               # câu hỏi hoặc tiêu đề
    content: str = Field(max_length=1000)            # nội dung trả lời
    film_id: str | None = None
    topic: str | None = None
    valid_from: datetime | None = None               # trống: có hiệu lực từ trước tới nay
    valid_to: datetime | None = None                 # trống: chưa hết hạn
    replaces: str | None = None                      # mã nguồn cũ bị thay từ valid_from


def stamp(value: datetime | None) -> str | None:
    return value.strftime("%Y-%m-%d %H:%M:%S") if value else None


Why = Literal["wrong_fact", "outdated", "off_topic", "tone", "should_escalate", "other"]


class Review(BaseModel):
    verdict: Literal["correct", "incorrect"]
    reason: Why | None = None                        # chỉ khi chấm sai
    note: str | None = Field(default=None, max_length=500)


class StaffReply(BaseModel):
    text: str = Field(default="", max_length=1000)
    status: Literal["replied", "rejected"] = "replied"
    ai_draft: str | None = Field(default=None, max_length=2000)


class AnalystAsk(BaseModel):
    question: str = Field(min_length=1, max_length=500)


class EvalRun(BaseModel):
    testset: str
    group: str | None = None
    compare: bool = True
    model: Literal["current", "mock"] = "current"      # current: cấu hình đang chạy (LLM trong .env nếu LLM_MODE=real); mock: AI giả lập, không gọi mạng


class Ask(BaseModel):
    content: str = Field(max_length=1000)
    film_id: str | None = None
    created_at: datetime | None = None
    conversation_history: str | None = Field(default=None, max_length=2000)
    conversation_id: str | None = None
    topic: str | None = None
    user_id: str | None = Field(default=None, max_length=64)      # người gửi giả lập khi thử trên dashboard
    platform: str | None = Field(default=None, max_length=32)
    sentiment: str | None = None
    priority: str | None = None
    spam: bool = False
    dry_run: bool = False          # true: chạy engine nhưng không lưu gì (dùng cho bộ test tự động)


def create_app(engine, store, ingest: bool, ws_url: str = WS_URL, workers: int = 8) -> FastAPI:
    status = {"connected": False}

    def process(q: Question, save: bool = True) -> Answer:
        try:
            a = engine.answer(q)
        except Exception as e:
            log.exception("lỗi xử lý %s", q.message_id)
            a = Answer(message_id=q.message_id, action="escalate", reason=f"lỗi hệ thống: {type(e).__name__}",
                       answer="LumaPlay đã chuyển câu hỏi của bạn đến nhân viên hỗ trợ.")
        if save:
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
        dry_run = data.pop("dry_run")
        data["created_at"] = data["created_at"] or datetime.now().replace(microsecond=0)
        q = Question(message_id=f"{'EVAL' if dry_run else 'ASK'}-{uuid.uuid4().hex[:10]}", **data)
        a = process(q, save=not dry_run)
        return {"question": q, "answer": a}

    @app.get("/answers")
    def answers(limit: int = 50, action: str | None = None, reason: str | None = None,
                contains: str | None = None, review: Literal["unrated", "reviewed", "correct", "incorrect"] | None = None,
                user: str | None = None, film_id: str | None = None, topic: str | None = None,
                sentiment: str | None = None, origin: Literal["social", "test"] | None = None):
        return store.recent(max(1, min(limit, 500)), action, reason, contains, review, user, film_id, topic, sentiment, origin)

    @app.post("/answers/{message_id}/review")
    def review_answer(message_id: str, body: Review):
        """Nhân viên chấm câu AI tự trả lời: đúng hay sai (kèm lý do nếu sai)."""
        row = store.get(message_id)
        if not row:
            raise HTTPException(404, "Không có câu này")
        if row["answer"]["action"] != "auto_reply":
            raise HTTPException(422, "Chỉ chấm các câu bot tự trả lời")
        if body.verdict == "correct" and body.reason:
            raise HTTPException(422, "Chấm đúng thì không có lý do sai")
        store.set_review(message_id, body.verdict, body.reason, (body.note or "").strip() or None)
        return {"summary": store.review_summary()}

    @app.delete("/answers/{message_id}/review")
    def clear_review(message_id: str):
        if not store.clear_review(message_id):
            raise HTTPException(404, "Câu này chưa được chấm")
        return {"summary": store.review_summary()}

    @app.get("/overview")
    def overview():
        """Số liệu cho các biểu đồ ở màn Tổng quan (không tính câu gõ thử)."""
        return store.overview()

    @app.get("/reviews/summary")
    def reviews_summary():
        return store.review_summary()

    def sync_admin():
        kb = getattr(engine, "kb", None)
        if kb:
            kb.set_admin(store.list_admin())

    sync_admin()

    @app.get("/knowledge/admin")
    def admin_list():
        return store.list_admin()

    @app.post("/knowledge/admin")
    def admin_add(body: AdminEntry):
        kb = getattr(engine, "kb", None)
        if kb is None:
            raise HTTPException(501, "Engine không có kho kiến thức")
        title, content = body.title.strip(), body.content.strip()
        if not title or not content:
            raise HTTPException(422, "Cần có câu hỏi hoặc tiêu đề, và nội dung trả lời")
        if body.valid_from and body.valid_to and body.valid_to <= body.valid_from:
            raise HTTPException(422, "Hạn kết thúc phải sau thời điểm bắt đầu")
        if body.film_id and body.film_id not in kb.films:
            raise HTTPException(422, f"Không có phim {body.film_id}")
        if body.replaces:
            known = {e["code"] for e in kb.entries}
            if body.replaces not in known:
                raise HTTPException(422, f"Không có nguồn {body.replaces} để thay")
            if not body.valid_from:
                raise HTTPException(422, "Thay nguồn cũ thì phải nói rõ thay từ lúc nào")
        code = store.add_admin({"title": title, "content": content, "film_id": body.film_id or None,
                                "topic": body.topic or None, "valid_from": stamp(body.valid_from),
                                "valid_to": stamp(body.valid_to), "replaces": body.replaces or None})
        sync_admin()
        return {"code": code}

    @app.delete("/knowledge/admin/{code}")
    def admin_remove(code: str):
        if not store.remove_admin(code):
            raise HTTPException(404, "Không có mục này")
        sync_admin()
        return {"removed": code}

    @app.get("/inbox")
    def inbox(status: Literal["pending", "replied", "rejected"] | None = None, limit: int = 100):
        return store.inbox(status, max(1, min(limit, 500)))

    @app.post("/inbox/{message_id}/draft")
    def inbox_draft(message_id: str):
        """AI soạn nháp cho nhân viên. Chỉ là gợi ý: chưa gửi gì cho khách."""
        row = store.get(message_id)
        if not row:
            raise HTTPException(404, "Không có câu này")
        if not hasattr(engine, "draft"):
            raise HTTPException(501, "Engine không hỗ trợ soạn nháp")
        try:
            return engine.draft(Question(**row["question"]))
        except Exception as e:
            log.warning("soạn nháp lỗi %s: %s", message_id, type(e).__name__)
            raise HTTPException(502, "AI chưa soạn được nháp, bạn tự viết giúp nhé")

    @app.post("/inbox/{message_id}/reply")
    def inbox_reply(message_id: str, body: StaffReply):
        row = store.get(message_id)
        if not row:
            raise HTTPException(404, "Không có câu này")
        if row["answer"]["action"] != "escalate":
            raise HTTPException(422, "Chỉ trả lời tay các câu bot đã chuyển nhân viên")
        text = body.text.strip()
        if body.status == "replied" and not text:
            raise HTTPException(422, "Chưa có nội dung trả lời")
        if not store.add_reply(message_id, body.status, text, body.ai_draft):
            raise HTTPException(409, "Câu này đã được xử lý rồi")
        return {"status": body.status}

    @app.get("/replies/{message_id}")
    def reply(message_id: str):
        """Màn khách hàng hỏi: nhân viên đã trả lời chưa?"""
        found = store.get_reply(message_id)
        if not found:
            raise HTTPException(404, "Chưa có phản hồi")
        return {"status": found["status"], "text": found["text"]}

    eval_dir = Path(__file__).resolve().parent.parent / "eval"
    job = {"state": "idle"}

    @app.get("/evaluation/testsets")
    def evaluation_testsets():
        """Các tập test trong thư mục eval/ (testset*.json)."""
        out = []
        for p in sorted(eval_dir.glob("testset*.json")):
            try:
                cases = load_testset(p)
            except Exception:
                continue
            groups: dict[str, int] = {}
            for c in cases:
                groups[c.get("group", "")] = groups.get(c.get("group", ""), 0) + 1
            out.append({"name": p.name, "cases": len(cases), "groups": groups})
        return out

    def _evaluate(path, group, compare_baseline, model="current"):
        try:
            cases = [c for c in load_testset(path) if not group or c.get("group") == group]
            kb = getattr(engine, "kb", None)
            target = engine
            if model == "mock" and kb:
                from app.engine import Engine
                from app.llm import MockLLM
                target = Engine(kb, MockLLM())
            label = "mock" if model == "mock" else ("real" if type(getattr(engine, "llm", None)).__name__ != "MockLLM" else "mock")
            runs = {"Hệ thống đầy đủ": run_eval(cases, EngineRunner(target, "api"), workers=4, meta={"testset": path.name, "model": label})}
            if compare_baseline and kb:
                runs["Baseline (chỉ tìm kiếm từ khóa)"] = run_eval(cases, EngineRunner(BaselineEngine(kb), "baseline"), workers=4)
            main = runs["Hệ thống đầy đủ"]
            job.update(state="done", summary=main["summary"], meta=main["meta"], results=main["results"], metrics=compute_metrics(main["results"]),
                       comparison=compare_runs(runs) if len(runs) > 1 else None, finished_at=datetime.now().isoformat(timespec="seconds"))
        except Exception as e:
            log.exception("lỗi chạy đánh giá")
            job.update(state="error", error=f"{type(e).__name__}: {e}")

    @app.post("/evaluation/run")
    def evaluation_run(body: EvalRun):
        path = (eval_dir / body.testset).resolve()
        if path.parent != eval_dir or not path.name.startswith("testset") or path.suffix != ".json" or not path.exists():
            raise HTTPException(422, "Tập test không hợp lệ")
        cases = load_testset(path)
        if body.group and not any(c.get("group") == body.group for c in cases):
            raise HTTPException(422, "Không có nhóm này trong tập test")
        if job.get("state") == "running":
            raise HTTPException(409, "Đang có một lượt đánh giá chạy")
        job.clear()
        job.update(state="running", started_at=datetime.now().isoformat(timespec="seconds"), testset=path.name, total=len(cases))
        threading.Thread(target=_evaluate, args=(path, body.group, body.compare, body.model), daemon=True).start()
        return {"state": "running"}

    @app.get("/evaluation/status")
    def evaluation_status():
        return job

    @app.post("/analyst/ask")
    def analyst_ask(body: AnalystAsk):
        """Admin hỏi AI về dữ liệu đã có. AI chọn công cụ tra cứu, code chạy, AI viết lại, code kiểm tra số."""
        llm, kb = getattr(engine, "llm", None), getattr(engine, "kb", None)
        if llm is None or kb is None:
            raise HTTPException(503, "Engine chưa có AI hoặc dữ liệu tra cứu")
        return Analyst(store, kb, llm).ask(body.question)

    @app.get("/validation")
    def validation():
        """Kiểm tra dữ liệu tra cứu: thiếu, trùng, sai định dạng, sai liên kết, hiệu lực chồng nhau."""
        kb = getattr(engine, "kb", None)
        return validate(kb.data_dir) if kb and kb.data_dir else []

    @app.get("/insights")
    def insights():
        """Từ khóa, phim, chủ đề, cảm xúc của các câu đã xử lý (bỏ spam)."""
        kb = getattr(engine, "kb", None)
        titles = {k: v["title"] for k, v in kb.films.items()} if kb else {}
        return summarize(store.recent(5000), titles)

    def report_selection(request):
        from app.store import filter_report, report_time
        keys = ('start', 'end', 'film_id', 'episode', 'platform', 'topic', 'intent', 'sentiment', 'action', 'social_label', 'search')
        filters = {k: request.query_params[k] for k in keys if request.query_params.get(k)}
        for k in ('start', 'end'):
            if filters.get(k) and not report_time(filters[k]):
                raise HTTPException(422, 'Thời điểm lọc không hợp lệ')
        if filters.get('start') and filters.get('end') and report_time(filters['start']) > report_time(filters['end']):
            raise HTTPException(422, 'Thời điểm kết thúc phải sau bắt đầu')
        all_rows = store.analytics_rows()
        return all_rows, filter_report(all_rows, filters), filters

    @app.get('/analytics')
    def analytics(request: Request, page: int = 1, page_size: int = 30):
        from app.store import summarize_report
        all_rows, rows, filters = report_selection(request)
        size = max(1, min(page_size, 100))
        pages = max(1, (len(rows)+size-1)//size)
        page = max(1, min(page, pages))
        facets = {k: sorted({r.get(k) or '__unknown__' for r in all_rows}) for k in
                  ('film_id','episode','platform','topic','intent','sentiment','action','social_label')}
        return {'summary': summarize_report(rows), 'rows': rows[(page-1)*size:page*size],
                'page': page, 'pages': pages, 'filters': filters, 'facets': facets,
                'generated_at': datetime.now().astimezone().isoformat(),
                'notes': 'Tỷ lệ tính trên câu đã xử lý. Điểm confidence là độ khớp nguồn. Tập suy từ chữ được ghi riêng; không suy intent từ topic.'}

    @app.get('/reports/export')
    def export_report(request: Request, format: Literal['csv', 'xlsx'] = 'csv'):
        import csv
        import io
        import json
        from app.store import summarize_report
        _, rows, filters = report_selection(request)
        now = datetime.now().astimezone().isoformat()
        metadata = {'exported_at': now, 'filters': json.dumps(filters, ensure_ascii=False),
                    'records': len(rows), 'timezone': 'Asia/Ho_Chi_Minh; end inclusive',
                    'confidence_note': 'Điểm khớp nguồn, không phải xác suất đúng',
                    'ratio_denominator': 'processed messages'}
        headers = ['message_id','created_at','question','answer','film_id','episode','episode_origin',
                   'platform','topic','intent','social_label','sentiment','label_origin','action','status',
                   'confidence','latency_ms','sources','reason','checks','event_count','exported_at','filters']
        def safe(v):
            v = '' if v is None else str(v)
            return "'"+v if v.lstrip().startswith(('=', '+', '-', '@')) or v.startswith(('\t','\r')) else v
        values = []
        for r in rows:
            q, a = r['question'], r['answer'] or {}
            d = {**r, 'created_at': q.get('created_at'), 'question': q.get('content'), 'answer': a.get('answer'),
                 'confidence': a.get('confidence'), 'latency_ms': a.get('latency_ms'),
                 'sources': ', '.join(a.get('sources', [])), 'reason': a.get('reason'),
                 'checks': '; '.join(a.get('checks', [])), 'exported_at': now, 'filters': metadata['filters']}
            values.append([safe(d.get(h)) for h in headers])
        if format == 'csv':
            stream = io.StringIO(newline='')
            writer = csv.writer(stream)
            writer.writerow(['# '+k+'='+safe(v) for k,v in metadata.items()])
            writer.writerow(headers)
            writer.writerows(values)
            content, media = stream.getvalue().encode('utf-8-sig'), 'text/csv; charset=utf-8'
        else:
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill
            book = Workbook()
            ws = book.active
            ws.title = 'Responses'
            ws.append(headers)
            for row in values:
                ws.append(row)
            ws.freeze_panes = 'A2'
            ws.auto_filter.ref = ws.dimensions
            for cell in ws[1]:
                cell.font = Font(bold=True, color='23301D')
                cell.fill = PatternFill('solid', fgColor='D8ED9A')
            for col in ws.columns:
                ws.column_dimensions[col[0].column_letter].width = min(50, max(15,len(str(col[0].value))+3))
            meta = book.create_sheet('Report info')
            for k,v in metadata.items():
                meta.append([k, safe(v)])
            summary = book.create_sheet('Summary')
            for k,v in summarize_report(rows).items():
                summary.append([k, json.dumps(v, ensure_ascii=False) if isinstance(v,(dict,list)) else v])
            stream = io.BytesIO()
            book.save(stream)
            content, media = stream.getvalue(), 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        return Response(content, media_type=media, headers={'Content-Disposition': f'attachment; filename="lumaplay-report.{format}"'})

    @app.get('/policies')
    def company_policies():
        from app.policy_audit import policies
        return {"policies": policies(getattr(engine, 'kb', None)), "read_only": True,
                "note": "Bộ quy tắc đang nạp. Bản trả lời mới lưu riêng nội dung và phiên bản đã cung cấp cho AI."}

    @app.get('/analytics/evidence/{message_id}')
    def evidence(message_id: str):
        import csv
        import json
        from app.store import report_time
        row = store.get(message_id)
        if not row:
            raise HTTPException(404, 'Chưa có câu trả lời')
        audit = next((step['audit'] for step in row['answer'].get('steps', [])
                      if isinstance(step.get('audit'), dict) and step['audit'].get('schema_version') == 1), None)
        if audit is not None:
            return {**row, 'audit': audit, 'snapshot': True,
                    'evidence': [{'code': item['code'], 'found': True, 'records': [
                        {'table': item['table'], 'record': item, 'time_eligible': None,
                         'time_note': 'Bản chụp nguồn đã trích tại thời điểm xử lý.'}]
                    } for item in audit.get('sources', []) if item.get('used')],
                    'warning': 'Đây là bản chụp nguồn và quy tắc lúc xử lý; không phải tra lại kho hiện tại.'}
        codes = row['answer'].get('sources', [])
        found = {code: [] for code in codes}
        kb = getattr(engine, 'kb', None)
        folder = getattr(kb, 'data_dir', '')
        at = report_time(row['question'].get('created_at'))
        def record(code, table, data):
            start = data.get('valid_from') or data.get('effective_from')
            end, announced = data.get('valid_to'), data.get('announced_at')
            dates = [(start, 'start'), (end, 'end'), (announced, 'announced')]
            malformed = any(value and not report_time(value) for value,_ in dates)
            eligible = None
            if not malformed and at and any(v for v,_ in dates):
                eligible = all(not value or (at < report_time(value) if kind=='end' else report_time(value) <= at) for value,kind in dates)
            found[code].append({'table': table, 'record': data, 'time_eligible': eligible,
                                'time_note': 'Sai định dạng thời gian' if malformed else 'Chỉ kiểm tra cửa sổ thời gian; chưa xác nhận đúng nội dung hoặc bản ưu tiên.'})
        if folder:
            for table in ('knowledge','qa','schedule_history','episodes','films','brand_policy'):
                path = Path(folder)/f'{table}.csv'
                if not path.is_file():
                    continue
                with path.open(encoding='utf-8-sig', newline='') as f:
                    for data in csv.DictReader(f):
                        code = (data.get('source_id') or data.get('knowledge_id') or data.get('qa_id') or
                                ('QA-'+data['STT'] if table=='qa' and data.get('STT') else None) or
                                data.get('schedule_id') if table in ('knowledge','qa','schedule_history') else
                                data.get({'episodes':'episode_id','films':'film_id','brand_policy':'policy_id'}[table]))
                        if code in found:
                            record(code, table, data)
        for number, payload, enabled in store._read('SELECT id, data, active FROM admin_knowledge'):
            code = f'ADM-{number:03d}'
            if code in found:
                record(code, 'admin_knowledge', {**json.loads(payload), 'active': enabled})
        return {**row, 'evidence': [{'code': code, 'found': bool(items), 'records': items} for code,items in found.items()],
                'snapshot': False, 'audit': None, 'warning': 'Tra bản ghi trong kho hiện tại, không phải bản chụp tại lúc AI trả lời. Không tìm thấy nguồn không đồng nghĩa nguồn chưa từng tồn tại.'}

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
                "waiting": app.state.queue.qsize(), "live": store.live_status()}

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
