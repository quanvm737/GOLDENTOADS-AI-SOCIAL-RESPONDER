# Kế hoạch: bộ bench Module 03 (Data Validation, Model Evaluation, Automated Testing)

## Quyết định chọn công cụ
**Chỉ dùng MỘT bộ bench: `evidently`** (open-source, Python). Lý do: gom data checks, chỉ số ranking, điều kiện pass/fail (Tests), báo cáo HTML/JSON trong một framework. Không clone nguyên repo, cài bằng pip và dùng như thư viện.
Không dùng great_expectations, ranx, deepeval, deepchecks, openai/evals. `pytest` chỉ là bộ chạy test sẵn có của dự án, không phải bộ bench thứ hai.

**Bước 0 (bắt buộc, làm trước): kiểm chứng Evidently.** Trong `.venv` (Python 3.12): `pip install evidently`, ghi phiên bản. Xác nhận bằng một script nhỏ rằng nó làm được cả ba việc: (a) kiểm tra dữ liệu thiếu/trùng/định dạng/khoảng giá trị trên DataFrame và gắn điều kiện pass/fail; (b) tính Precision@10, Recall@10, F1@10 cho kết quả tìm kiếm có đáp án đúng (metric ranking/recsys: PrecisionTopK, RecallTopK, F1 hoặc tương đương trong bản đã cài); (c) xuất JSON. Chưa có thì **dừng và hỏi coordinator bằng `ask`**, KHÔNG tự thêm thư viện khác và KHÔNG tự viết lại metric bằng tay thay thế. Nếu (a) hoặc (b) chỉ làm được một phần, nêu rõ phần nào, rồi hỏi.
Thêm `evidently` vào `requirements.txt`.

## Đầu ra cần có
Tạo gói `bench/` ở gốc repo, không sửa `app/` (chỉ import). Mọi lệnh chạy bằng `.venv\Scripts\python`.

### 1. `bench/data_validation.py`
Đọc CSV trong `DATA_DIR` (mặc định `data/mock`, chạy được cả `data/real` nếu có). Dùng Evidently (data quality tests với điều kiện pass/fail) kiểm tra:
- Thiếu: cột bắt buộc không null (`films.film_id`, `knowledge.valid_from`, ...).
- Trùng: khóa (`film_id`, mã nguồn `KN*`, `SCH*`) không trùng.
- Định dạng: ngày parse được; mã theo mẫu.
- Liên kết: `episodes.film_id` và `schedule_history.film_id` tồn tại trong `films`.
- Thời gian hiệu lực: `valid_from <= valid_to` khi có `valid_to`.
Trả về danh sách check `{name, table, passed, failed_count, detail}`.
Đọc tên cột thật từ các file CSV và `app/knowledge.py`; không đoán.

### 2. `bench/retrieval_eval.py` + `bench/testsets/retrieval.json`
Tập test độc lập, tách khỏi `eval/cases.json`: mỗi ca có `id, content, film_id, created_at, relevant_sources` (danh sách mã nguồn đúng, có thể nhiều mã). Soạn tối thiểu 30 ca trên `data/mock`, gồm cả ca đổi theo thời điểm.
Chạy `KnowledgeBase.search(..., k=10)` (xem chữ ký thật trong `app/knowledge.py`; nếu k tối đa bị cố định thấp hơn thì ghi rõ trong báo cáo). Chấm bằng metric ranking của Evidently: `precision@10`, `recall@10`, `f1@10`. Có baseline: đọc `bench/baseline.json` nếu có, in chênh lệch; lệnh `--save-baseline` ghi baseline mới.

### 3. `bench/system_tests.py` (pytest, marker theo nhóm)
Nhóm: `api` (qua `fastapi.testclient`: `/ask`, `/health`, `/stats`, `/answers`), `sources` (đúng nguồn theo thời điểm), `facts` (con số trong câu trả lời có trong nguồn), `conversation` ("tập đó", hỏi lại), `policy` (hoàn tiền/pháp lý phải `escalate`), `fallback` (không có nguồn, AI lỗi), `regression` (chạy lại `eval/cases.json`, không được tụt so với baseline). Dùng `LLM_MODE=mock`, không gọi mạng.

### 4. `bench/run_bench.py`
Lệnh: `python -m bench.run_bench [--testset NAME] [--llm-mode mock|real] [--save-baseline]`.
Chạy 1+2+3, đo latency từng ca (ms, p50/p95), ghi `bench/results/<timestamp>.json` và `bench/results/latest.json` (thư mục `bench/results/` vào `.gitignore`). Schema:
```
{run_id, started_at, config:{llm_mode,data_dir,testset},
 data_validation:{passed,failed,checks:[...]},
 retrieval:{precision@10,recall@10,f1@10,baseline:{...}|null,delta:{...}|null},
 tests:[{id,group,passed,latency_ms,detail}],
 summary:{total,passed,failed,latency_p50_ms,latency_p95_ms}}
```
Mã thoát khác 0 nếu có test hỏng hoặc chỉ số tụt dưới baseline.

### 5. API và dashboard
- `app/api.py`: thêm `POST /bench/run` (chạy bench, trả JSON) và `GET /bench/latest`. Chạy trong thread, không chặn event loop.
- `frontend/`: thêm trang `/admin/evaluation` (theo kiểu các trang hiện có): chọn tập test và `llm_mode`, nút chạy, bảng Pass/Fail, latency p50/p95, so sánh baseline. Đọc `frontend/` hiện có để theo cùng phong cách; `frontend/` đang chưa commit, đừng xóa gì.

### 6. Tài liệu
Thêm mục "Bộ bench (Module 03)" vào `README.md` (lệnh chạy, schema, cách lưu baseline). Không đụng các phần README khác (README đang có sửa đổi chưa commit của người dùng: chỉ thêm, không ghi đè).

## Ràng buộc
- Không commit, không push. Không sửa `.env`, `data/real/`, `data/raw/`.
- Không gọi mạng khi chạy test mặc định.
- Không thay đổi hành vi của `app/engine.py`, `app/knowledge.py`.

## Tiêu chí nghiệm thu (bằng chứng Codex phải đưa)
1. `.venv\Scripts\python -m pytest` : toàn bộ test cũ vẫn xanh; kèm số test mới.
2. `.venv\Scripts\python -m bench.run_bench --save-baseline` rồi chạy lại: lần hai mã thoát 0, in P@10/R@10/F1 và delta = 0.
3. Dán đoạn đầu `bench/results/latest.json`.
4. Chứng minh data validation bắt được lỗi: tạo bản CSV hỏng trong thư mục tạm (trùng mã, thiếu `film_id`, `valid_to < valid_from`) và cho thấy các check tương ứng fail. Không sửa file trong `data/`.
5. `npm run build` trong `frontend/` thành công; nêu các route đã thêm.
6. Liệt kê file đã tạo/sửa và mọi điểm lệch khỏi plan.
