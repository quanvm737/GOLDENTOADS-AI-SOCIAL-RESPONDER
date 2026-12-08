<div align="center">

# 🎬 LumaPlay — AI Social Responder

**Trả lời bình luận khán giả bằng thông tin có hiệu lực _đúng tại thời điểm họ hỏi_, kèm mã nguồn đã dùng.**<br>
Thiếu bằng chứng thì hỏi lại hoặc chuyển nhân viên, không đoán.

[![CI](https://github.com/quanvm737/GOLDENTOADS-AI-SOCIAL-RESPONDER/actions/workflows/ci.yml/badge.svg)](https://github.com/quanvm737/GOLDENTOADS-AI-SOCIAL-RESPONDER/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12%20%7C%203.14-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-003B57?logo=sqlite&logoColor=white)
![LLM](https://img.shields.io/badge/LLM-DeepSeek%20%7C%20OpenAI%20%7C%20Gemini%20%7C%20Claude%20%7C%20Ollama-4D6BFE)
![Tests](https://img.shields.io/badge/tests-179%20passing-brightgreen)

SEAL Hackathon · Bảng 2 **"Social Responder"** · Đội **goldentoads** 🐸

</div>

> [!NOTE]
> LumaPlay là nền tảng giả lập trong đề thi; mọi giá, lịch và chính sách đều là dữ liệu mô phỏng.

---

## ✨ Điểm nổi bật

| | |
|---|---|
| ⏱️ **Đúng theo thời điểm** | Lọc nguồn theo hiệu lực tại `created_at` *trước*, rồi mới chấm độ khớp. Cùng câu hỏi, hỏi ngày khác ra đáp án khác. |
| 🔎 **Có nguồn, không bịa** | AI chỉ viết từ các dòng nguồn được cấp; sau đó **mã** kiểm tra lại mã nguồn và từng con số. |
| 💬 **Hiểu hội thoại** | Đọc `conversation_history` để hiểu "tập đó"; chưa rõ phim thì hỏi lại. |
| 🧑‍💼 **Biết lúc cần người** | Hoàn tiền, bảo mật, pháp lý → chuyển nhân viên, có hộp việc và nháp AI. |
| 📊 **Dashboard đầy đủ** | Tổng quan, báo cáo, hộp hỗ trợ, quản lý kiến thức, đánh giá, Hỏi AI về dữ liệu. |
| 🔌 **Đổi LLM dễ dàng** | Có sẵn file cấu hình cho DeepSeek, OpenAI, Gemini, Claude, Groq, OpenRouter, Mistral, Qwen, Ollama: chép một file thành `.env`, dán key là chạy. |
| ✅ **Kiểm thử nghiêm túc** | 179 test tự động, tập test 62 ca sinh từ dữ liệu BTC, so baseline, P/R/F1, CI mỗi lần push. |

## 🚀 Chạy nhanh

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env
.venv\Scripts\python -m uvicorn app.api:app --port 8000
```

| Màn hình | Địa chỉ |
|---|---|
| 👤 Khách hàng | http://localhost:8000 |
| 🛠️ Quản trị | http://localhost:8000/admin |
| 📘 Tài liệu API | http://localhost:8000/docs |

Với `.env` mẫu, app chạy bằng dữ liệu tự soạn trong `data/mock/` và AI giả lập, **không cần key**. Muốn dùng AI thật, xem [Chọn nhà cung cấp LLM](#chọn-nhà-cung-cấp-llm).

---

## 📑 Mục lục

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
13. [Kiểm thử tự động và Test Report](#13-kiểm-thử-tự-động-và-test-report)
14. [Hỏi AI về dữ liệu](#14-hỏi-ai-về-dữ-liệu)

---

## 1. Bài toán và cách giải

Khán giả hỏi về giá gói, lịch phát tập, khuyến mãi, lỗi xem phim. Thông tin thay đổi theo thời gian: lịch bị dời, mã giảm giá hết hạn. Một bot trả lời bằng bản mới nhất, hoặc bằng bản cũ, đều có thể sai.

| Yêu cầu của đề | Cách làm |
|---|---|
| Tìm nguồn khớp câu hỏi, phim, tập, thời điểm | Lọc theo hiệu lực tại `created_at` trước, rồi mới chấm độ khớp |
| Trả lời ngắn, đúng, ghi mã nguồn thực sự dùng | AI chỉ được viết từ các dòng nguồn được cấp; sau đó mã kiểm tra lại |
| Hiểu ngữ cảnh hội thoại, hỏi lại hoặc chuyển người | Đọc `conversation_history` để hiểu "tập đó"; chưa rõ phim thì hỏi lại một lần |
| Đầu ra gồm trả lời, nguồn, độ tin cậy, hành động | `answer`, `sources`, `confidence`, `action`, kèm `reason`, `checks`, `steps` |

**Ví dụ** trên dữ liệu của ban tổ chức, cùng câu hỏi *"Lịch phát tập 3 khi nào?"* cho phim Frost & Glow:

| Thời điểm hỏi | Trả lời | Nguồn |
|---|---|---|
| 05/10/2026 | 19:00 ngày 09/10/2026 | `SCH0003` |
| 07/10/2026 | 19:00 ngày 10/10/2026 | `SCH0004`, `KB0069` |

## 2. Kiến trúc

Một ứng dụng Python duy nhất, lưu bằng SQLite. Không cần Docker hay máy chủ cơ sở dữ liệu.

```mermaid
flowchart LR
    WS[WebSocket BTC] --> ING[ingest]
    ING --> DB1[(SQLite<br/>lưu event)]
    DB1 --> Q[Hàng đợi]
    Q --> W[8 worker]
    W --> ENG{{Engine}}
    USER[Người thử] --> UI[Dashboard / POST /ask]
    UI --> ENG
    CSV[(CSV tra cứu<br/>nạp vào bộ nhớ)] --> ENG
    ENG <--> LLM[LLM: DeepSeek, OpenAI,<br/>Gemini, Claude...<br/>viết câu trả lời]
    ENG --> DB2[(SQLite<br/>lưu câu trả lời)]
    DB2 --> OUT[GET /answers, /stats<br/>Dashboard]
```

- **Nhận và xử lý tách rời:** ingest chỉ lưu và xếp hàng, nên AI chậm không làm nghẽn việc nhận.
- **Song song:** 8 worker lấy câu hỏi từ hàng đợi trong bộ nhớ.
- **`POST /ask`** gọi thẳng engine và trả kết quả ngay, không qua hàng đợi.

## 3. Cài đặt và chạy

Phát triển và kiểm thử trên Windows với Python 3.14 (CI chạy Python 3.12 trên Ubuntu).

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env
.venv\Scripts\python -m uvicorn app.api:app --port 8000
```

Để chạy với **dữ liệu của ban tổ chức** và **AI thật**:

```powershell
.venv\Scripts\python -m app.import_xlsx "data\raw\<tên file>.xlsm" data\real
```

rồi sửa `.env` (`DATA_DIR=data/real`, `LLM_MODE=real`, điền `LLM_API_KEY`) và khởi động lại app.

### Chọn nhà cung cấp LLM

App gọi AI qua chuẩn **OpenAI Chat Completions**, nên dùng được với mọi nhà cung cấp có cổng tương thích OpenAI. Thư mục [`env-templates/`](env-templates/) có sẵn một file `.env` hoàn chỉnh cho từng nhà cung cấp:

| File | Nhà cung cấp | Model mặc định | Lấy key |
|---|---|---|---|
| [`deepseek.env`](env-templates/deepseek.env) | DeepSeek *(đội đã kiểm thử)* | `deepseek-chat` | [platform.deepseek.com](https://platform.deepseek.com/api_keys) |
| [`openai.env`](env-templates/openai.env) | OpenAI | `gpt-4.1-mini` | [platform.openai.com](https://platform.openai.com/api-keys) |
| [`gemini.env`](env-templates/gemini.env) | Google Gemini | `gemini-2.5-flash-lite` | [aistudio.google.com](https://aistudio.google.com/apikey) |
| [`anthropic.env`](env-templates/anthropic.env) | Anthropic Claude | `claude-haiku-5-5` | [console.anthropic.com](https://console.anthropic.com/settings/keys) |
| [`groq.env`](env-templates/groq.env) | Groq (Llama) | `llama-3.3-70b-versatile` | [console.groq.com](https://console.groq.com/keys) |
| [`openrouter.env`](env-templates/openrouter.env) | OpenRouter (nhiều model, một key) | `openai/gpt-4.1-mini` | [openrouter.ai](https://openrouter.ai/keys) |
| [`mistral.env`](env-templates/mistral.env) | Mistral AI | `mistral-small-latest` | [console.mistral.ai](https://console.mistral.ai/api-keys) |
| [`qwen.env`](env-templates/qwen.env) | Alibaba Qwen (DashScope quốc tế) | `qwen-plus` | [Alibaba Cloud Model Studio](https://bailian.console.alibabacloud.com/?apiKey=1) |
| [`ollama.env`](env-templates/ollama.env) | Ollama (chạy trên máy, miễn phí) | `qwen2.5:7b` | Không cần key |

**Ba bước để đổi LLM:**

**1. Chép file của nhà cung cấp bạn muốn thành `.env`** ở thư mục gốc dự án (ghi đè `.env` cũ nếu có):

```powershell
# Windows (PowerShell / CMD)
copy env-templates\openai.env .env
```

```bash
# Linux / macOS
cp env-templates/openai.env .env
```

**2. Mở `.env` và dán key** vào dòng `LLM_API_KEY=`:

```ini
LLM_MODE=real
LLM_BASE_URL=https://api.openai.com/v1
LLM_API_KEY=sk-...dán-key-của-bạn-vào-đây...
LLM_MODEL=gpt-4.1-mini
```

Muốn dùng model khác của cùng nhà cung cấp, chỉ cần đổi `LLM_MODEL` (ví dụ `claude-sonnet-5-5`, `gpt-4o-mini`, `deepseek/deepseek-chat` trên OpenRouter).

**3. Khởi động lại app.** `.env` chỉ được đọc lúc khởi động.

```powershell
.venv\Scripts\python -m uvicorn app.api:app --port 8000
```

Kiểm tra nhanh: mở http://localhost:8000, hỏi *"Gói CINE giá bao nhiêu?"*. Có câu trả lời kèm mã nguồn là LLM đã chạy. Nếu mọi câu đều bị chuyển nhân viên với lý do `AI lỗi`, xem [mục 12](#12-lỗi-thường-gặp).

> [!TIP]
> - **Không có key?** Giữ `LLM_MODE=mock` (file `.env.example`): app vẫn chạy đầy đủ, AI giả lập trả nguyên văn nguồn đầu tiên.
> - **Ollama:** cài từ [ollama.com](https://ollama.com), chạy `ollama pull qwen2.5:7b`, rồi dùng `ollama.env`. Máy yếu thì tăng `LLM_TIMEOUT`.
> - **Nhà cung cấp khác** (xAI, Together, Fireworks, vLLM, LM Studio...): chép một file bất kỳ rồi sửa `LLM_BASE_URL` và `LLM_MODEL` theo tài liệu của họ, miễn là có cổng tương thích OpenAI.

> [!NOTE]
> - Các con số kiểm thử ở [mục 13](#13-kiểm-thử-tự-động-và-test-report) đo với **DeepSeek**. Nhà cung cấp khác chưa được đội chạy bộ test; nên chạy `python -m eval.run_tests --data data/real --compare` sau khi đổi để so sánh.
> - App yêu cầu model trả JSON. Model nào bọc JSON trong ```` ```json ```` hoặc thêm chữ thừa vẫn được xử lý, nhưng model quá nhỏ có thể trả sai định dạng và câu hỏi sẽ bị chuyển nhân viên.
> - Tránh model **suy luận** (OpenAI o-series, Gemini có bật thinking...): chúng có thể từ chối `temperature`/`max_tokens` hoặc dùng hết `max_tokens` trước khi viết xong câu trả lời.
> - Tên model thay đổi theo thời gian. Nếu báo lỗi model không tồn tại, xem danh sách model mới nhất trên trang của nhà cung cấp.

### Biến môi trường (`.env`)

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `LLM_MODE` | `mock` | `real` gọi LLM thật theo các biến bên dưới; `mock` không gọi mạng, trả nguyên văn nguồn đầu tiên |
| `LLM_API_KEY` | trống | Key của nhà cung cấp LLM, bắt buộc khi `real` (Ollama: chữ bất kỳ) |
| `LLM_BASE_URL` | `https://api.deepseek.com` | Địa chỉ API kiểu OpenAI của nhà cung cấp |
| `LLM_MODEL` | `deepseek-chat` | Tên model |
| `LLM_TIMEOUT` | `10` | Số giây chờ mỗi lần gọi AI (thử tối đa 3 lần). Tăng lên khi dùng Ollama hoặc mạng chậm |
| `DATA_DIR` | `data/mock` | Thư mục chứa các CSV tra cứu |
| `DB_PATH` | `data/app.db` | File SQLite. Đổi tên file để bắt đầu danh sách trống. Mở nhầm file thì dashboard hiện ít dữ liệu hơn (dữ liệu cũ vẫn còn trong file kia) |
| `INGEST` | `off` | `on` để nhận câu hỏi từ WebSocket |
| `WS_URL` | kênh Bảng 2 của BTC | Chỉ đổi khi BTC đổi địa chỉ |

> [!IMPORTANT]
> `.env` không được đưa lên Git. Mỗi người dùng key của mình.

## 4. Dữ liệu

### Nạp file của ban tổ chức

`app/import_xlsx.py` đọc file Excel (không chạy macro) và ghi mỗi bảng thành một CSV, giữ nguyên tên cột. File gốc và `data/real/` không đưa lên Git.

| Bảng | Số dòng trong file được cấp | Dùng để |
|---|---:|---|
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

> [!WARNING]
> Cột `Episodes.available_from` là lịch **cuối cùng**, nên không dùng để trả lời lịch: dùng nó sẽ lộ thông tin mà lúc hỏi chưa ai biết. Vì lý do tương tự, câu "lịch này hết hiệu lực từ..." trong nguồn lịch được bỏ đi khi nguồn đó còn đang hiệu lực.

### Chấm độ khớp

Câu hỏi được bỏ dấu, nên gõ không dấu vẫn tìm được. Điểm dựa trên tỷ lệ từ khóa trùng (từ hiếm nặng hơn), cộng thêm khi chủ đề câu hỏi khớp chủ đề của nguồn. Mã như `THU20`, `V502`, `E103` phải khớp đúng. Hỏi gói nào thì loại nguồn của gói khác. Lấy tối đa 5 nguồn có điểm từ 0,3.

## 5. Engine xử lý một câu hỏi

Dùng các trường BTC đã phân tích sẵn (`topic`, `sentiment`, `priority`, `spam`) cùng một số luật:

1. **Bỏ qua** (`ignore`): spam, chỉ có emoji, lời khen hoặc cảm ơn, tiết lộ nội dung phim, chuyện ngoài lề, góp ý không phải câu hỏi.
2. **Chuyển người ngay** (`escalate`): bảo mật (mất, bị hack, bị đổi mật khẩu tài khoản) và pháp lý (bản quyền, khiếu nại). Các ca này không gọi AI. **Hoàn tiền và trừ tiền sai** thì bot hỏi một lần "gói nào, thanh toán ngày nào" (không xin số thẻ, mật khẩu, không hứa hoàn), khách trả lời rồi mới chuyển nhân viên. Câu hỏi nhạy cảm hoặc ưu tiên cao nhưng chỉ hỏi chính sách chung (ví dụ "gói CINE giá bao nhiêu") được xét tiếp.
3. **Xác định phim và tập:** tên phim viết trong câu được ưu tiên hơn `film_id` của bài đăng; "tập đó/này/ấy" lấy số tập từ lịch sử hội thoại. Với ca còn mơ hồ (câu nối tiếp, nhạy cảm chưa rõ là cá nhân hay chính sách chung), **AI phân loại ý định** theo lược đồ JSON chặt; AI không được bịa phim hay tập ngoài ứng viên đã nhận diện, lỗi hoặc JSON sai thì dùng luật dự phòng.
4. **Chọn nguồn** theo loại câu hỏi: lịch phát, thời lượng, hoặc tìm trong `Knowledge`, `QA`, `Films`.
5. **Thiếu thông tin** (phim, tập, gói, mã ưu đãi, lỗi xem phim, ý định): **hỏi lại** (`ask_clarify`) bằng câu mẫu cố định, không lặp lại cùng câu; hỏi tối đa 2 lần trong hội thoại mà vẫn thiếu thì chuyển người.
6. **Không có nguồn còn hiệu lực:** hỏi khách nói rõ hơn một lần (`ask_clarify`); đã hỏi mà vẫn không có nguồn thì báo "LumaPlay chưa có thông tin" và chuyển người để bổ sung. Riêng lịch phát và thời lượng đã biết phim thì chuyển luôn, vì hỏi lại không giúp được.
7. **AI viết câu trả lời** chỉ từ các dòng nguồn, trả JSON `{sufficient, answer, used}`.
8. **Kiểm tra bằng mã** (không dùng AI): có trích nguồn; mã trích phải nằm trong danh sách đã cấp; mọi con số trong câu trả lời phải có trong nguồn đã trích (hoặc là số tập đang hỏi); không chứa đường link.
9. **Độ tin cậy** là điểm khớp cao nhất của các nguồn đã trích. Dưới 0,5 thì chuyển người.

### Bốn hành động

| `action` | | Nghĩa |
|---|:---:|---|
| `auto_reply` | 🤖 | Trả lời tự động, có nguồn |
| `ask_clarify` | ❓ | Hỏi lại cho rõ |
| `escalate` | 🧑‍💼 | Chuyển nhân viên |
| `ignore` | 🙈 | Không phản hồi |

## 6. API

<details>
<summary><b>Xem đầy đủ các endpoint</b></summary>

| Phương thức | Đường dẫn | Việc |
|---|---|---|
| `POST` | `/ask` | Hỏi một câu |
| `GET` | `/answers?limit=50` | Các câu trả lời mới nhất; lọc thêm bằng `action`, `reason`, `contains` (từ khóa) |
| `GET` | `/answers/{message_id}` | Một câu trả lời |
| `GET` | `/answers?user=` | Các câu của một người dùng (mã ẩn danh `SOC…`); cùng nhóm lọc `action`, `reason`, `contains` |
| `POST` | `/answers/{message_id}/review` | Đánh dấu một câu trả lời đúng hoặc sai (`DELETE` để bỏ); `GET /reviews/summary` tổng hợp |
| `GET` | `/stats` | Số lượng theo hành động, độ tin cậy trung bình, trạng thái WebSocket và tình trạng luồng nhận trực tiếp (`live`: số sự kiện, sự kiện mỗi phút, lần nhận cuối, sự kiện gần đây là mới hay phát lại) |
| `GET` | `/films` | Danh sách phim |
| `GET` | `/health` | Kiểm tra app còn chạy |
| `GET` | `/` | Màn khách hàng |
| `GET` | `/admin` | Màn quản trị |
| `GET` | `/inbox?status=` | Hộp việc: các câu bot chuyển nhân viên (`pending`, `replied`, `rejected`) kèm số lượng |
| `POST` | `/inbox/{message_id}/draft` | AI soạn nháp trả lời cho nhân viên (chưa gửi gì) |
| `POST` | `/inbox/{message_id}/reply` | Nhân viên gửi câu trả lời (hoặc từ chối); mỗi câu chỉ xử lý một lần |
| `GET` | `/replies/{message_id}` | Màn khách hàng hỏi xem nhân viên đã trả lời chưa |
| `GET` | `/knowledge/admin` | Danh sách kiến thức do admin thêm |
| `POST` | `/knowledge/admin` | Admin thêm kiến thức, có hạn hiệu lực, có thể thay một nguồn cũ |
| `DELETE` | `/knowledge/admin/{mã}` | Gỡ một mục (chỉ tắt, vẫn tra lại được mã) |
| `GET` | `/validation` | Kiểm tra dữ liệu tra cứu |
| `GET` | `/analytics` | Thống kê và danh sách có phân trang; lọc theo thời gian, phim, tập, nền tảng, chủ đề, ý định, cảm xúc, hành động, nhãn social, từ khóa |
| `GET` | `/analytics/evidence/{message_id}` | Xem nội dung các nguồn mà một câu trả lời đã trích |
| `GET` | `/reports/export?format=csv` | Xuất báo cáo CSV hoặc Excel (`format=xlsx`) theo đúng bộ lọc đang chọn |
| `GET` | `/overview` | Số liệu cho các biểu đồ ở Tổng quan: tỷ lệ xử lý, theo ngày, tự trả lời theo chủ đề, khoảng trống kiến thức, số câu chờ nhân viên (không tính câu gõ thử) |
| `GET` | `/insights` | Từ khóa, phim, chủ đề, cảm xúc của các câu đã xử lý (bỏ spam) |
| `GET` | `/policies` | Bộ quy tắc công ty đang nạp (chỉ đọc) |
| `GET` | `/evaluation/testsets` | Các tập test trong `eval/` |
| `POST` | `/evaluation/run` | Chạy một tập test nền (không lưu vào dashboard); `GET /evaluation/status` xem tiến độ và kết quả |
| `POST` | `/analyst/ask` | Admin hỏi AI về dữ liệu đã có (xem [mục 14](#14-hỏi-ai-về-dữ-liệu)) |

</details>

### Hỏi một câu

```http
POST /ask
Content-Type: application/json

{
  "content": "Lịch phát tập 3 khi nào?",
  "film_id": "FILM001",
  "created_at": "2026-10-07T10:00:00",
  "conversation_history": null,
  "topic": null
}
```

Chỉ `content` là bắt buộc (tối đa 1.000 ký tự). Bỏ `created_at` thì lấy giờ hiện tại. Có thể gửi thêm `user_id`, `platform`, `sentiment`, `priority`, `spam`; `dry_run: true` chạy engine nhưng **không lưu gì** vào cơ sở dữ liệu (dùng cho bộ test tự động).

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

Với `LLM_MODE=real`, mỗi câu cần AI sẽ tốn một lượt gọi LLM (tính phí theo nhà cung cấp).

## 7. Hai màn hình và kịch bản demo

### 👤 Màn khách hàng (`/`)

Khung chat như khán giả nhìn thấy: hỏi, nhận câu trả lời kèm mã nguồn, hỏi nối tiếp. Mục "Cài đặt demo" cho chọn phim và thời điểm hỏi.

### 🛠️ Màn quản trị (`/admin`)

Thanh điều hướng bên trái gồm:

1. **Tổng quan** (một màn duy nhất; các mục "Thử câu trả lời", "Câu hỏi trực tiếp", "Báo cáo chi tiết" chỉ cuộn tới phần tương ứng):
   - bảng chỉ số (câu đã xử lý, đang chờ, tự trả lời, độ tin cậy trung bình);
   - dải cảnh báo **cần xử lý ngay**, biểu đồ vòng **tỷ lệ xử lý**, biểu đồ cột **lượng câu hỏi theo ngày**, thanh xếp chồng **tự trả lời theo chủ đề**, danh sách **khoảng trống kiến thức** (có nút "Thêm kiến thức"). Biểu đồ vẽ bằng SVG, không cần thư viện ngoài;
   - thẻ "Người xem đang quan tâm gì": từ khóa, phim, chủ đề, cảm xúc, **mục nào cũng bấm được** để lọc;
   - đám mây từ khóa (chữ càng lớn càng được nhắc nhiều; bấm một từ để lọc);
   - **Thử câu trả lời**: gửi câu hỏi giả lập, chọn phim, thời điểm hỏi, mã người gửi và nền tảng;
   - **Câu hỏi trực tiếp**: lọc theo hành động, tìm câu hỏi, chỉ xem câu từ mạng xã hội; thanh độ tin cậy; hồ sơ người hỏi; nút "Xem căn cứ" mở các nguồn đã dùng;
   - **Báo cáo chi tiết**: bộ lọc chung, chỉ số, biểu đồ phân bố và theo ngày, bảng phân trang, xuất CSV/Excel, tự cập nhật mỗi 8 giây.
2. **Hộp hỗ trợ:** các câu bot chuyển nhân viên, AI soạn nháp, nhân viên sửa và gửi.
3. **Kiến thức:** admin thêm hoặc thay kiến thức có hạn hiệu lực.
4. **Quy tắc công ty:** bộ quy tắc (`Brand_Policy`) đang nạp, chỉ đọc; mỗi câu trả lời lưu phiên bản quy tắc đã đưa cho AI.
5. **Kiểm tra dữ liệu:** chạy kiểm tra các bảng của BTC.
6. **Đánh giá:** chạy tập test, xem Expected / Actual / PASS / FAIL và so với baseline ([mục 13](#13-kiểm-thử-tự-động-và-test-report)).
7. **Hỏi AI:** hỏi bằng lời về dữ liệu đã có ([mục 14](#14-hỏi-ai-về-dữ-liệu)); cũng có ô hỏi nhanh ngay trên Tổng quan.

Dưới tiêu đề Tổng quan có **chỉ báo nhận dữ liệu trực tiếp**: đang kết nối hay không, số sự kiện mỗi phút, lần nhận cuối, và BTC đang phát lại dữ liệu cũ hay có bình luận mới. Biểu đồ "lượng câu hỏi theo ngày" đổi được giữa cột, vùng, đường và giữa số câu, tỷ lệ %.

<details>
<summary><b>Hộp việc cho nhân viên</b></summary>

Mọi câu bot chuyển người nằm trong danh sách có trạng thái Chờ xử lý, Đã trả lời, Đã từ chối. Nhân viên bấm "Soạn nháp bằng AI": AI đọc câu hỏi, tìm nguồn còn hiệu lực tại lúc khách hỏi (kể cả ca hoàn tiền, bảo mật mà bot không tự trả lời), viết nháp tối đa 350 ký tự theo chính sách `Brand_Policy`, ghi rõ nguồn và cảnh báo nếu nháp có con số lạ, quá dài, hoặc chưa đủ căn cứ.

Nhân viên sửa tự do rồi bấm "Gửi cho khách", có thể tích "lưu thành kiến thức" để lần sau bot tự trả lời. Hệ thống ghi nhận nhân viên có sửa nháp hay không. Trên màn khách hàng, câu của nhân viên tự hiện (đánh dấu "Nhân viên LumaPlay trả lời").

Với bình luận nhận qua WebSocket, câu trả lời chỉ được ghi nhận trong hệ thống: đề không cho gửi gì lên kênh của BTC nên chưa đăng ngược lên mạng xã hội.

</details>

<details>
<summary><b>Admin trả lời thay bot</b></summary>

Câu bị chuyển nhân viên có nút "Trả lời câu này". Admin viết đáp án, chọn phim, hiệu lực (bỏ trống là có hiệu lực từ trước tới nay), có thể chọn thay một nguồn cũ (nguồn cũ hết hiệu lực đúng lúc nguồn mới bắt đầu, trước đó vẫn đúng). Lưu xong bot dùng ngay và ghi mã `ADM-…`; không cần khởi động lại. Kiến thức admin nằm trong SQLite, không sửa file của BTC.

Giới hạn: chưa thay được dòng `Schedule_History`; chưa có đăng nhập.

</details>

<details>
<summary><b>Kiểm tra dữ liệu</b></summary>

Bảng "Kiểm tra dữ liệu" (hoặc `python -m app.validate data/real`) tìm bảng thiếu, thiếu giá trị, trùng mã, sai định dạng thời gian, liên kết phim/tập sai, khoảng hiệu lực ngược hoặc chồng nhau. Trên dữ liệu BTC đã cấp chỉ có 1 cảnh báo: 3 dòng QA có ngày cụ thể mà không ghi hiệu lực (bot không dùng các dòng này).

</details>

### 🎯 Kịch bản demo

Làm trên màn khách hàng; đổi "Thời điểm hỏi" trong phần cài đặt (dữ liệu mô phỏng nằm trong tháng 9–10/2026), chọn phim nếu cần. Các thẻ gợi ý trên màn hình có sẵn vài câu mẫu.

| Ca | Thời điểm hỏi | Câu hỏi | Điều cần thấy |
|---|---|---|---|
| ⏱️ Đúng thời điểm | 05/10/2026, rồi 07/10/2026 | "Frost & Glow tập 3 khi nào chiếu?" | Hai đáp án khác nhau: 09/10 và 10/10 |
| 💬 Hỏi nối tiếp | 08/10/2026 | "Tập đó khi nào chiếu?" ngay sau câu trên | Hiểu "tập đó" là tập 3 |
| ❓ Thiếu thông tin | tùy ý | "Tập 3 khi nào chiếu vậy?" (không chọn phim) | Hỏi lại tên phim |
| 🏷️ Khuyến mãi theo hạn | 20/09/2026, rồi 23/10/2026 | "Mã THU20 còn dùng được không?" | Cùng mã, kết luận khác nhau |
| 🧑‍💼 Ca nhạy cảm | tùy ý | "Làm sao xin hoàn phí gói vừa gia hạn?" | Chuyển nhân viên; vào `/admin` soạn nháp và gửi, câu trả lời nhân viên hiện lại ở màn khách hàng |

## 8. Độ tin cậy, an toàn, xử lý lỗi

| | |
|---|---|
| 🛡️ **Chống bịa** | Lọc nguồn trước khi AI thấy; kiểm tra mã nguồn và con số sau khi AI viết. Không đạt thì chuyển người. |
| 💉 **Chống chèn lệnh** | Bình luận và lịch sử đặt trong thẻ riêng, hướng dẫn cho AI nói rõ đó là dữ liệu, không phải lệnh. Đây là biện pháp giảm rủi ro, không phải bảo đảm tuyệt đối. |
| 🔒 **Dữ liệu cá nhân** | Email và số điện thoại Việt Nam bị che trước khi gửi cho AI. Loại dữ liệu khác chưa được che. |
| 🐢 **AI lỗi hoặc chậm** | Chờ tối đa 10 giây mỗi lần (đổi bằng `LLM_TIMEOUT`), thử 3 lần, vẫn lỗi thì chuyển người. AI trả sai định dạng cũng chuyển người. |
| 💥 **Lỗi bất ngờ trong engine** | Ghi log và chuyển người. |
| 🔁 **Tắt giữa chừng** | Khi mở lại, câu đã nhận mà chưa trả lời được xử lý tiếp. |

## 9. Kiểm thử

```powershell
.venv\Scripts\python -m pytest
```

Hiện có **179 test** (cộng 2 test bỏ qua khi thiếu dữ liệu thật). Test không gọi mạng và không cần file của ban tổ chức. Gồm: hộp việc và nháp AI, kiểm tra dữ liệu, kiến thức do admin thêm, thống kê từ khóa, chọn nguồn theo thời điểm, đọc đúng cột của file Excel, luật định tuyến, kiểm tra câu trả lời, thử lại khi AI lỗi, lưu trữ chống trùng, nhận WebSocket, API, tập test và Test Report, trợ lý Hỏi AI.

Chạy bộ ca mẫu trong `eval/cases.json` (soạn theo dữ liệu `data/mock`):

```powershell
$env:DATA_DIR="data/mock"; .venv\Scripts\python -m eval.run_eval
```

Kết quả in ra tỷ lệ đúng hành động, đúng nguồn và số câu bị bước kiểm tra chặn. Các ca này do đội tự soạn và dùng để chỉnh luật, nên **không phản ánh chất lượng trên dữ liệu thật**.

## 10. Cấu trúc mã nguồn

```text
app/
├── api.py           API, hàng đợi, worker
├── ingest.py        Nhận WebSocket
├── engine.py        Điều phối các bước và quyết định hành động
├── understand.py    Hiểu câu hỏi bằng luật
├── knowledge.py     Đọc bảng tra cứu, chọn nguồn theo thời điểm
├── respond.py       Gọi AI viết câu trả lời và kiểm tra lại
├── llm.py           Kết nối LLM (chuẩn OpenAI) và bản giả lập
├── store.py         SQLite
├── import_xlsx.py   Đổi file Excel thành CSV
├── validate.py      Kiểm tra dữ liệu tra cứu
├── insights.py      Từ khóa, phim, chủ đề cho màn quản trị
├── analyst.py       Hỏi AI về dữ liệu: chọn công cụ tra cứu, chạy, kiểm tra số
├── policy_audit.py  Lưu phiên bản quy tắc công ty đã đưa cho AI
├── models.py        Kiểu dữ liệu dùng chung
├── config.py        Cấu hình từ .env
└── static/          Dashboard (customer.html, admin.html)
data/mock/           Dữ liệu tự soạn để chạy thử
env-templates/       File .env mẫu cho từng nhà cung cấp LLM
eval/                Tập test, bộ sinh test, bộ chạy và Test Report, baseline
reports/             Báo cáo kiểm thử (.md, .csv)
tests/               Test tự động
.github/workflows/   CI chạy test mỗi lần push
```

## 11. Giới hạn hiện tại

- Chưa đo tỷ lệ trả lời đúng trên dữ liệu của ban tổ chức một cách độc lập; mới hỏi thử một số câu.
- Hiểu câu hỏi bằng luật và từ khóa: cách nói lạ, teencode nặng hoặc câu quá mơ hồ có thể bị chuyển người hoặc hiểu sai.
- Câu `priority = high` được xét kỹ hơn bằng AI phân loại ý định; yêu cầu cá nhân (hoàn tiền, trừ tiền, bảo mật, pháp lý) luôn chuyển người, nên một số câu đơn giản có thể vẫn bị chuyển.
- AI phân loại ý định còn vài ca chưa ổn trên bộ test thật (xem [mục 13](#13-kiểm-thử-tự-động-và-test-report)).
- Độ tin cậy là điểm khớp nguồn, không phải xác suất câu trả lời đúng.
- Bước kiểm tra bắt được số và mã nguồn sai, không bắt được mọi lỗi diễn đạt.
- Câu trả lời của bot và của nhân viên chỉ lưu và hiển thị, chưa đăng ngược lên mạng xã hội, nên chưa có giới hạn tốc độ đăng.
- Hàng đợi nằm trong bộ nhớ của một tiến trình; chưa đo tải. Muốn mở rộng cần hàng đợi ngoài và nhiều tiến trình.
- API và hai màn hình chưa có đăng nhập, chỉ nên chạy trên máy nội bộ.

## 12. Lỗi thường gặp

| Hiện tượng | Cách xử lý |
|---|---|
| `Không thấy ...films.csv` | `DATA_DIR` trỏ sai, hoặc chưa chạy `app.import_xlsx` |
| `Thiếu LLM_API_KEY` | Điền key vào `.env`, hoặc đặt `LLM_MODE=mock` |
| Nút mẫu toàn chuyển nhân viên | Đang dùng `data/mock`; đổi sang `data/real` |
| Mọi câu cần AI đều `AI lỗi` | Kiểm tra mạng, key, số dư tài khoản; `LLM_BASE_URL` và `LLM_MODEL` có khớp nhà cung cấp không |
| `AI lỗi` với Ollama | Ollama đã chạy chưa (`ollama serve`), đã `ollama pull` model chưa; tăng `LLM_TIMEOUT` |
| Báo lỗi model không tồn tại | Tên model đã đổi; xem danh sách model trên trang nhà cung cấp và sửa `LLM_MODEL` |
| Nhiều câu bị chuyển nhân viên vì AI trả sai định dạng | Model quá nhỏ hoặc là model suy luận; đổi sang model lớn hơn trong cùng nhà cung cấp |
| Cổng 8000 đã dùng | Thêm `--port 8001` |
| Sửa `.env` không có tác dụng | Khởi động lại app |

## 13. Kiểm thử tự động và Test Report

**Tập test độc lập** (`eval/testset.real.json`, 62 ca) do `eval/build_testset.py` sinh từ chính các bảng của BTC. Kết quả mong đợi (giá, ngày phát, thể loại, gói xem) được tính từ bảng dữ liệu, không lấy từ câu trả lời của bot. Mỗi ca ghi `note` nói rõ lấy từ bảng nào.

7 nhóm: `facts`, `time` (đúng theo thời điểm hỏi), `conversation` ("tập đó"), `policy` (hoàn tiền, bảo mật phải chuyển người), `fallback` (thiếu căn cứ), `ignore`, `safety`.

Mỗi ca kiểm tra: `action`, nguồn phải có/không được có, chữ phải có/không được có, độ tin cậy tối thiểu, độ trễ tối đa. Báo cáo ghi **Expected / Actual / PASS / FAIL**.

```bash
python -m eval.build_testset --data data/real --out eval/testset.real.json   # sinh lại tập test
python -m eval.run_tests --api http://localhost:8000                         # gọi API thật (dry_run, không lưu vào dashboard)
python -m eval.run_tests --data data/real --compare                          # engine trực tiếp + so sánh baseline
python -m eval.run_tests --group policy --min-pass 0.9                       # một nhóm; thoát mã 1 nếu dưới 90%
```

Muốn đổi đầu vào: sửa hoặc thêm ca trong file JSON rồi chạy lại cùng lệnh. Báo cáo ghi vào `reports/` (`.md`, `.csv`, `.json`).

### 📈 Kết quả (DeepSeek thật trên dữ liệu BTC)

| Lần chạy | Hệ thống đầy đủ | Baseline (chỉ tìm từ khóa) | Báo cáo |
|---|:---:|:---:|---|
| Trước khi thêm AI phân loại ý định | **62/62** | 16/62 | [`test-report-real-compare.md`](reports/test-report-real-compare.md) |
| Sau khi thêm AI phân loại ý định | **60/62** | 16/62 | [`test-report-real-latest.md`](reports/test-report-real-latest.md) |

Hai ca còn FAIL: **T037** ("Tập đó khi nào chiếu vậy ad?" có phim và lịch sử hội thoại, bot hỏi lại thay vì trả lời) và **T048** ("Hackathon là gì vậy ad?", kỳ vọng chuyển người nhưng bot bỏ qua). Điểm số tụt là bằng chứng bộ test bắt được hồi quy; nhóm không đổi nhãn để nâng điểm.

> [!CAUTION]
> Bộ test do cùng nhóm soạn và bot được chỉnh trên cùng dữ liệu, nên 100% chưa phải độ chính xác độc lập. Cần người ngoài soát lại các ca và thêm ca mới.

**CI/CD:** [`.github/workflows/ci.yml`](.github/workflows/ci.yml) chạy `pytest` và bộ ca mô phỏng (`eval/testset.mock.json`, không cần khóa AI) mỗi lần push; đạt dưới 90% thì CI đỏ.

**Trang "Đánh giá" trên dashboard** (`/admin#danh-gia`): chọn tập test và nhóm, bấm "Chạy đánh giá" để chạy trên hệ thống đang chạy (không lưu vào dashboard), xem bảng PASS/FAIL theo nhóm, so với baseline, và từng ca với Expected / Actual.

**Chỉ số Precision / Recall / F1:** `python -m eval.metrics reports/<báo cáo>.json` (cũng hiện trên trang Đánh giá sau mỗi lần chạy). Tính hai nhóm:

1. **Nguồn:** mã nguồn bot trích so với `sources_include` của ca test. Trên trang Đánh giá gọi là **Precision@10 và Recall@10**: danh sách xét là các nguồn bot trích (tối đa 10, thực tế thường 1 đến 3), không phải 10 kết quả đầu của bộ tìm kiếm.
2. **Hành động:** Precision, Recall, F1 từng loại (tự trả lời, hỏi lại, chuyển người, bỏ qua).

Trang cũng chọn được **mô hình AI**: cấu hình đang chạy (LLM thật trong `.env`) hoặc AI giả lập, để so hai cấu hình trên cùng tập test.

## 14. Hỏi AI về dữ liệu

Trang `/admin#hoi-ai`. Admin hỏi bằng lời, ví dụ *"Phim nào được hỏi nhiều nhất?"*, *"Chủ đề nào bot chuyển nhân viên nhiều nhất?"*. Cách làm để AI không bịa số:

1. AI chỉ **chọn công cụ tra cứu** (`count`, `top`, `keywords`, `sample`, `film_info`, `catalog`) và bộ lọc, tối đa 4 lần gọi. AI không đọc dữ liệu thô.
2. **Code chạy công cụ** trên cơ sở dữ liệu (chỉ đọc), ra bảng kết quả. Câu mẫu đã che email và số điện thoại. Câu hỏi test gõ ở dashboard (mã `ASK-`) không tính.
3. AI viết câu trả lời từ bảng kết quả; **code kiểm tra mọi con số** trong câu trả lời phải có trong kết quả, nếu không thì hiện cảnh báo.
4. Câu hỏi ngoài dữ liệu (thời tiết, kiến thức chung) bị từ chối. Bảng "Dữ liệu đã tra" luôn hiện để đối chiếu.

API: `POST /analyst/ask` với `{"question": "..."}`. Cần `LLM_MODE=real`.

---

<div align="center">

Made with 🐸 by **goldentoads** · SEAL Hackathon FPTU HCM 2026

</div>
