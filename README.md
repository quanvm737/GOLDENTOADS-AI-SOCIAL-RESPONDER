# LumaPlay — AI Response Engine (SEAL Hackathon, Track 2)

Trả lời khán giả bằng thông tin có hiệu lực **tại thời điểm họ hỏi**, trích mã nguồn đã dùng; thiếu bằng chứng thì hỏi lại hoặc chuyển người.

> `data/mock/` là **dữ liệu tự bịa** để chạy thử khi chưa có file của ban tổ chức.

## Dữ liệu tra cứu
Nạp file Excel của ban tổ chức (không chạy macro), rồi đặt `DATA_DIR=data/real` trong `.env`:
```
.venv\Scripts\python -m app.import_xlsx "data\raw\<file>.xlsm" data\real
```
Quy tắc chọn nguồn: chỉ lấy dòng `Knowledge`/`Schedule_History` còn hiệu lực tại thời điểm hỏi. Bảng `QA` không có cột hiệu lực nên dòng QA có ghi ngày cụ thể không được dùng.

Đặt `DATA_DIR` trong `.env`. Mỗi bảng là một file CSV (UTF-8): `films.csv` (bắt buộc), `episodes.csv`, `schedule_history.csv`, `knowledge.csv`, `qa.csv`, `brand_policy.csv`. Bảng nào thiếu thì câu hỏi cần bảng đó được chuyển nhân viên, không đoán.
Dữ liệu của ban tổ chức để trong `data/real/` và không đưa lên Git.

## Cài đặt (Windows, Python 3.11+)
```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env
```
Trong `.env`: `LLM_MODE=real` và `LLM_API_KEY=...` để dùng DeepSeek; `mock` thì không gọi mạng.
`INGEST=on` để nhận câu hỏi từ WebSocket của BTC.

## Chạy
```
.venv\Scripts\python -m uvicorn app.api:app --port 8000
```
Dashboard: http://localhost:8000 · Tài liệu API: http://localhost:8000/docs

```
POST /ask {"content":"Gói CINE giá bao nhiêu?","created_at":"2026-10-23T23:00:00","film_id":null,"conversation_history":null}
```
Kết quả: `action` (`auto_reply`, `ask_clarify`, `escalate`, `ignore`), `answer`, `sources`, `confidence`, `checks`, `steps`.

## Kiểm thử
```
.venv\Scripts\python -m pytest
.venv\Scripts\python -m eval.run_eval
```

## Cách hoạt động
WebSocket → SQLite (lưu mọi event, mỗi `message_id` trả lời một lần) → hàng đợi → engine → API và dashboard.

Engine: lọc rác → ca nhạy cảm chuyển người → hiểu câu hỏi và ngữ cảnh → chọn nguồn theo thời điểm → viết trả lời chỉ từ nguồn → kiểm tra nguồn và con số → độ tin cậy.
