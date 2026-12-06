# LumaPlay — AI Response Engine

SEAL Hackathon · Bảng 2 "Social Responder" · Đội **goldentoads**

Trả lời bình luận của khán giả bằng thông tin **có hiệu lực tại đúng thời điểm họ hỏi**, ghi rõ mã nguồn đã dùng. Thiếu bằng chứng thì hỏi lại hoặc chuyển nhân viên, không đoán.

LumaPlay là nền tảng giả lập trong đề thi; mọi giá, lịch và chính sách đều là dữ liệu mô phỏng.

## Mục lục
1. [Bài toán và cách giải](#1-bài-toán-và-cách-giải)
2. [Kiến trúc](#2-kiến-trúc)
3. [Cài đặt và chạy](#3-cài-đặt-và-chạy)
4. [Dữ liệu](#4-dữ-liệu)
5. [Engine xử lý một câu hỏi](#5-engine-xử-lý-một-câu-hỏi)
6. [API](#6-api)
7. [Hai màn hình và kịch bản demo](#7-hai-màn-hình-và-kịch-bản-demo)
8. [Độ tin cậy, an toàn, xử lý lỗi](#8-độ-tin-cậy-an-toàn-xử-lý-lỗi)
9. [Kiểm thử](#9-kiểm-thử)
10. [Cấu trúc mã nguồn](#10-cấu-trúc-mã-nguồn)
11. [Giới hạn hiện tại](#11-giới-hạn-hiện-tại)
12. [Lỗi thường gặp](#12-lỗi-thường-gặp)

## 1. Bài toán và cách giải

Khán giả hỏi về giá gói, lịch phát tập, khuyến mãi, lỗi xem phim. Thông tin thay đổi theo thời gian: lịch bị dời, mã giảm giá hết hạn. Một bot trả lời bằng bản mới nhất, hoặc bằng bản cũ, đều có thể sai.

| Yêu cầu của đề | Cách làm |
|---|---|
| Tìm nguồn khớp câu hỏi, phim, tập, thời điểm | Lọc theo hiệu lực tại `created_at` trước, rồi mới chấm độ khớp |
| Trả lời ngắn, đúng, ghi mã nguồn thực sự dùng | AI chỉ được viết từ các dòng nguồn được cấp; sau đó mã kiểm tra lại |
| Hiểu ngữ cảnh hội thoại, hỏi lại hoặc chuyển người | Đọc `conversation_history` để hiểu "tập đó"; chưa rõ phim thì hỏi lại một lần |
| Đầu ra gồm trả lời, nguồn, độ tin cậy, hành động | `answer`, `sources`, `confidence`, `action`, kèm `reason`, `checks`, `steps` |

Ví dụ trên dữ liệu của ban tổ chức, cùng câu hỏi "Lịch phát tập 3 khi nào?" cho phim Frost & Glow:

| Thời điểm hỏi | Trả lời | Nguồn |
|---|---|---|
| 05/10/2026 | 19:00 ngày 09/10/2026 | `SCH0003` |
| 07/10/2026 | 19:00 ngày 10/10/2026 | `SCH0004`, `KB0069` |

## 2. Kiến trúc

Một ứng dụng Python duy nhất, lưu bằng SQLite. Không cần Docker hay máy chủ cơ sở dữ liệu.

```
WebSocket BTC ──► ingest ──► SQLite (lưu event) ──► hàng đợi ──► 8 worker ──┐
                                                                            ▼
Người thử ──► Dashboard / POST /ask ─────────────────────────────────────► Engine
                                                                            │
                                        CSV tra cứu (nạp vào bộ nhớ) ◄──────┤
                                        DeepSeek (viết câu trả lời)  ◄──────┘
                                                                            │
                                        SQLite (lưu câu trả lời) ◄──────────┘
                                                   │
                                        GET /answers, /stats, Dashboard
```

- **Nhận và xử lý tách rời:** ingest chỉ lưu và xếp hàng, nên AI chậm không làm nghẽn việc nhận.
- **Song song:** 8 worker lấy câu hỏi từ hàng đợi trong bộ nhớ.
- **`POST /ask`** gọi thẳng engine và trả kết quả ngay, không qua hàng đợi.

## 3. Cài đặt và chạy

Phát triển và kiểm thử trên Windows với Python 3.14.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env
.venv\Scripts\python -m uvicorn app.api:app --port 8000
```

Mở http://localhost:8000 (màn khách hàng), http://localhost:8000/admin (màn quản trị) hoặc http://localhost:8000/docs (tài liệu API).

Với `.env` mẫu, app chạy bằng dữ liệu tự soạn trong `data/mock/` và AI giả lập, không cần key. Để chạy với dữ liệu của ban tổ chức và AI thật:

```powershell
.venv\Scripts\python -m app.import_xlsx "data\raw\<tên file>.xlsm" data\real
```

rồi sửa `.env` và khởi động lại app.

### Biến môi trường (`.env`)

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `LLM_MODE` | `mock` | `real` gọi DeepSeek; `mock` không gọi mạng, trả nguyên văn nguồn đầu tiên |
| `LLM_API_KEY` | trống | Key DeepSeek, bắt buộc khi `real` |
| `LLM_BASE_URL` | `https://api.deepseek.com` | Địa chỉ API kiểu OpenAI |
| `LLM_MODEL` | `deepseek-chat` | Tên model |
| `DATA_DIR` | `data/mock` | Thư mục chứa các CSV tra cứu |
| `DB_PATH` | `data/app.db` | File SQLite. Đổi tên file để bắt đầu danh sách trống |
| `INGEST` | `off` | `on` để nhận câu hỏi từ WebSocket |
| `WS_URL` | kênh Bảng 2 của BTC | Chỉ đổi khi BTC đổi địa chỉ |

`.env` không được đưa lên Git. Mỗi người dùng key của mình.

## 4. Dữ liệu

### Nạp file của ban tổ chức
`app/import_xlsx.py` đọc file Excel (không chạy macro) và ghi mỗi bảng thành một CSV, giữ nguyên tên cột. File gốc và `data/real/` không đưa lên Git.

| Bảng | Số dòng trong file được cấp | Dùng để |
|---|---|---|
| `Films` | 540 | Tên phim, thể loại, độ tuổi, gói xem, thời lượng phim lẻ |
| `Episodes` | 3.097 | Đổi `episode_id` thành số tập |
| `Schedule_History` | 3.098 | Lịch phát theo từng lần công bố |
| `Knowledge` | 3.663 | Giá gói, khuyến mãi, thanh toán, hỗ trợ kỹ thuật, lịch dạng văn bản |
| `QA` | 21 | Hỏi đáp chung |
| `Brand_Policy` | 12 | Trích chính sách khi chuyển nhân viên |

`Automation_Policy` không được nạp: file ghi bảng này dành cho Track 3.

`films.csv` là bắt buộc. Bảng khác thiếu thì câu hỏi cần bảng đó được chuyển nhân viên.

### Quy tắc chọn nguồn theo thời điểm (T = lúc hỏi)

| Nguồn | Điều kiện được dùng |
|---|---|
| `Knowledge` | `valid_from <= T < valid_to` (`valid_to` trống là còn hiệu lực) |
| `Schedule_History` | `announced_at <= T`, còn trong khoảng hiệu lực; mỗi tập lấy lần công bố mới nhất |
| `QA` | Không có cột hiệu lực, coi là áp dụng từ 01/09/2026. **Dòng có ghi ngày cụ thể bị bỏ qua**, vì không biết nó đúng ở thời điểm nào |
| `Films` | Thông tin mô tả phim, không có phiên bản |

Cột `Episodes.available_from` là lịch **cuối cùng**, nên không dùng để trả lời lịch: dùng nó sẽ lộ thông tin mà lúc hỏi chưa ai biết. Vì lý do tương tự, câu "lịch này hết hiệu lực từ..." trong nguồn lịch được bỏ đi khi nguồn đó còn đang hiệu lực.

### Chấm độ khớp
Câu hỏi được bỏ dấu, nên gõ không dấu vẫn tìm được. Điểm dựa trên tỷ lệ từ khóa trùng (từ hiếm nặng hơn), cộng thêm khi chủ đề câu hỏi khớp chủ đề của nguồn. Mã như `THU20`, `V502`, `E103` phải khớp đúng. Hỏi gói nào thì loại nguồn của gói khác. Lấy tối đa 5 nguồn có điểm từ 0,3.

## 5. Engine xử lý một câu hỏi

Dùng các trường BTC đã phân tích sẵn (`topic`, `sentiment`, `priority`, `spam`) cùng một số luật:

1. **Bỏ qua** (`ignore`): spam, chỉ có emoji, lời khen hoặc cảm ơn, tiết lộ nội dung phim, chuyện ngoài lề, góp ý không phải câu hỏi.
2. **Chuyển người ngay** (`escalate`): hoàn tiền, pháp lý, bảo mật, mức ưu tiên cao, báo bị trừ tiền, khiếu nại bản quyền. Trường hợp này không gọi AI.
3. **Xác định phim và tập:** tên phim viết trong câu được ưu tiên hơn `film_id` của bài đăng; "tập đó/này/ấy" lấy số tập từ lịch sử hội thoại.
4. **Chọn nguồn** theo loại câu hỏi: lịch phát, thời lượng, hoặc tìm trong `Knowledge`, `QA`, `Films`.
5. Hỏi lịch hoặc thời lượng mà chưa biết phim: **hỏi lại** (`ask_clarify`); đã hỏi lại mà vẫn chưa rõ thì chuyển người.
6. Không có nguồn còn hiệu lực: **chuyển người**.
7. **AI viết câu trả lời** chỉ từ các dòng nguồn, trả JSON `{sufficient, answer, used}`.
8. **Kiểm tra bằng mã** (không dùng AI): có trích nguồn; mã trích phải nằm trong danh sách đã cấp; mọi con số trong câu trả lời phải có trong nguồn đã trích (hoặc là số tập đang hỏi); không chứa đường link.
9. **Độ tin cậy** là điểm khớp cao nhất của các nguồn đã trích. Dưới 0,5 thì chuyển người.

### Bốn hành động

| `action` | Nghĩa |
|---|---|
| `auto_reply` | Trả lời tự động, có nguồn |
| `ask_clarify` | Hỏi lại cho rõ |
| `escalate` | Chuyển nhân viên |
| `ignore` | Không phản hồi |

## 6. API

| Phương thức | Đường dẫn | Việc |
|---|---|---|
| `POST` | `/ask` | Hỏi một câu |
| `GET` | `/answers?limit=50` | Các câu trả lời mới nhất; lọc thêm bằng `action`, `reason`, `contains` (từ khóa) |
| `GET` | `/answers/{message_id}` | Một câu trả lời |
| `GET` | `/stats` | Số lượng theo hành động, độ tin cậy trung bình, trạng thái WebSocket |
| `GET` | `/films` | Danh sách phim |
| `GET` | `/health` | Kiểm tra app còn chạy |
| `GET` | `/` | Màn khách hàng |
| `GET` | `/admin` | Màn quản trị |
| `GET` | `/insights` | Từ khóa, phim, chủ đề, cảm xúc của các câu đã xử lý (bỏ spam) |

### Hỏi một câu

```json
POST /ask
{
  "content": "Lịch phát tập 3 khi nào?",
  "film_id": "FILM001",
  "created_at": "2026-10-07T10:00:00",
  "conversation_history": null,
  "topic": null
}
```

Chỉ `content` là bắt buộc (tối đa 1.000 ký tự). Bỏ `created_at` thì lấy giờ hiện tại.

Kết quả (rút gọn; câu chữ do AI viết nên có thể khác đôi chút):

```json
{
  "question": { "message_id": "ASK-…", "content": "Lịch phát tập 3 khi nào?" },
  "answer": {
    "action": "auto_reply",
    "answer": "Tập 3 của Frost & Glow phát lúc 19:00 ngày 10/10/2026, thứ Bảy.",
    "sources": ["SCH0004", "KB0069"],
    "confidence": 1.0,
    "reason": "trả lời theo nguồn",
    "checks": [],
    "llm_calls": 1,
    "steps": [ { "step": "Hiểu câu hỏi", "detail": "…" } ]
  }
}
```

`steps` ghi lại engine hiểu gì, chọn nguồn nào, kiểm tra ra sao và quyết định gì.

### Nhận câu hỏi qua WebSocket
Đặt `INGEST=on`. App:
- chỉ **nhận**, không gửi gì lên kênh;
- chỉ xử lý event có `pipeline_stage = ANALYZED_ONLY`;
- lưu mọi event ngay khi đến, kể cả bản gửi lại;
- mỗi `message_id` chỉ trả lời một lần;
- mất kết nối thì thử lại, giãn dần từ 1 đến 30 giây.

Với `LLM_MODE=real`, mỗi câu cần AI sẽ tốn lượt gọi DeepSeek.

## 7. Hai màn hình và kịch bản demo

**Màn khách hàng (`/`):** khung chat như khán giả nhìn thấy: hỏi, nhận câu trả lời kèm mã nguồn, hỏi nối tiếp. Mục "Cài đặt demo" cho chọn phim và thời điểm hỏi.

**Màn quản trị (`/admin`):** đám mây từ khóa người xem hay nhắc, phim được hỏi nhiều, phân bố chủ đề và cảm xúc; ô đếm theo hành động và lý do (bấm để lọc); danh sách câu trực tiếp kèm nguồn, độ tin cậy; bảng thử câu hỏi bên dưới.

Trong bảng thử ở màn quản trị, cột trái để đóng vai khán giả: câu hỏi, phim của bài đăng, thời điểm hỏi, câu trước đó. Cột phải hiện câu trả lời, nguồn, độ tin cậy, lý do. Các nút mẫu được soạn cho **dữ liệu của ban tổ chức** (`DATA_DIR=data/real`).

| Ca | Nút | Điều cần thấy |
|---|---|---|
| Đúng thời điểm | "Trước khi dời lịch", rồi "Sau khi dời lịch" | Hai đáp án khác nhau: 09/10 và 10/10 |
| Hỏi nối tiếp | "Hỏi nối tiếp" | Hiểu "tập đó" là tập 3 của Frost & Glow |
| Thiếu thông tin | "Thiếu phim" | Hỏi lại tên phim |
| Khuyến mãi theo hạn | "Mã còn hạn", rồi "Mã hết hạn" | Cùng mã THU20, kết luận khác nhau |
| Ca nhạy cảm | "Nhạy cảm" | Chuyển nhân viên, không hứa hoàn tiền |

## 8. Độ tin cậy, an toàn, xử lý lỗi

- **Chống bịa:** lọc nguồn trước khi AI thấy; kiểm tra mã nguồn và con số sau khi AI viết. Không đạt thì chuyển người.
- **Chống chèn lệnh:** bình luận và lịch sử được đặt trong thẻ riêng, hướng dẫn cho AI nói rõ đó là dữ liệu, không phải lệnh. Đây là biện pháp giảm rủi ro, không phải bảo đảm tuyệt đối.
- **Dữ liệu cá nhân:** email và số điện thoại Việt Nam bị che trước khi gửi cho AI. Loại dữ liệu khác chưa được che.
- **AI lỗi hoặc chậm:** chờ tối đa 10 giây mỗi lần, thử 3 lần, vẫn lỗi thì chuyển người. AI trả sai định dạng cũng chuyển người.
- **Lỗi bất ngờ trong engine:** ghi log và chuyển người.
- **Tắt giữa chừng:** khi mở lại, câu đã nhận mà chưa trả lời được xử lý tiếp.

## 9. Kiểm thử

```powershell
.venv\Scripts\python -m pytest
```

Test không gọi mạng và không cần file của ban tổ chức. Gồm: chọn nguồn theo thời điểm, đọc đúng cột của file Excel, luật định tuyến, kiểm tra câu trả lời, thử lại khi AI lỗi, lưu trữ chống trùng, nhận WebSocket, API.

Chạy bộ ca mẫu trong `eval/cases.json` (soạn theo dữ liệu `data/mock`):

```powershell
$env:DATA_DIR="data/mock"; .venv\Scripts\python -m eval.run_eval
```

Kết quả in ra tỷ lệ đúng hành động, đúng nguồn và số câu bị bước kiểm tra chặn. Các ca này do đội tự soạn và dùng để chỉnh luật, nên **không phản ánh chất lượng trên dữ liệu thật**.

## 10. Cấu trúc mã nguồn

```
app/
  api.py          API, hàng đợi, worker
  ingest.py       Nhận WebSocket
  engine.py       Điều phối các bước và quyết định hành động
  understand.py   Hiểu câu hỏi bằng luật
  knowledge.py    Đọc bảng tra cứu, chọn nguồn theo thời điểm
  respond.py      Gọi AI viết câu trả lời và kiểm tra lại
  llm.py          Kết nối DeepSeek và bản giả lập
  store.py        SQLite
  import_xlsx.py  Đổi file Excel thành CSV
  models.py       Kiểu dữ liệu dùng chung
  config.py       Cấu hình từ .env
  static/         Dashboard
data/mock/        Dữ liệu tự soạn để chạy thử
eval/             Ca mẫu và bộ chấm
tests/            Test tự động
```

## 11. Giới hạn hiện tại

- Chưa đo tỷ lệ trả lời đúng trên dữ liệu của ban tổ chức; mới hỏi thử một số câu.
- Hiểu câu hỏi bằng luật và từ khóa: cách nói lạ, teencode nặng hoặc câu quá mơ hồ có thể bị chuyển người hoặc hiểu sai.
- Câu có `priority = high` luôn chuyển người, kể cả câu đơn giản.
- Độ tin cậy là điểm khớp nguồn, không phải xác suất câu trả lời đúng.
- Bước kiểm tra bắt được số và mã nguồn sai, không bắt được mọi lỗi diễn đạt.
- Câu trả lời chỉ lưu và hiển thị, chưa đăng ngược lên mạng xã hội, nên chưa có giới hạn tốc độ đăng.
- Hàng đợi nằm trong bộ nhớ của một tiến trình; chưa đo tải. Muốn mở rộng cần hàng đợi ngoài và nhiều tiến trình.
- API và hai màn hình chưa có đăng nhập, chỉ nên chạy trên máy nội bộ.

## 12. Lỗi thường gặp

| Hiện tượng | Cách xử lý |
|---|---|
| `Không thấy ...films.csv` | `DATA_DIR` trỏ sai, hoặc chưa chạy `app.import_xlsx` |
| `Thiếu LLM_API_KEY` | Điền key vào `.env`, hoặc đặt `LLM_MODE=mock` |
| Nút mẫu toàn chuyển nhân viên | Đang dùng `data/mock`; đổi sang `data/real` |
| Mọi câu cần AI đều `AI lỗi` | Kiểm tra mạng, key và số dư DeepSeek |
| Cổng 8000 đã dùng | Thêm `--port 8001` |
| Sửa `.env` không có tác dụng | Khởi động lại app |
