# Báo cáo Lab Ngày 27 · FinOps: Unit economics cho AI agent

Trần Việt Anh · 2A202604029 · AI20K in Action, VinUniversity

---

## 1. Mục đích của bài lab

Một AI agent không tốn tiền theo kiểu phần mềm truyền thống (server cố định). Nó tốn tiền **theo từng token, từng call, từng tool, từng log**, và chi phí tăng cùng traffic. Bài lab dạy cách quản trị chi phí đó một cách có kỷ luật (FinOps), theo một chuỗi câu hỏi:

1. **Đo đúng:** một request, một ticket tốn bao nhiêu? Nên chia cost cho đơn vị nào để thấy giá trị thật? → *Unit economics*.
2. **Thấy rõ:** tiền đi về đâu, tenant/feature/user nào tốn? → *Visibility & attribution*.
3. **Cắt giảm thông minh:** routing/cascade, prompt caching, semantic cache, log sampling. Mỗi kỹ thuật đều có bẫy riêng.
4. **Ship an toàn:** mọi lần cắt cost phải qua một **gate** tự động (chất lượng, latency, và cost thực sự giảm).

Thông điệp xuyên suốt: **tối ưu cost per *kết quả* (resolved ticket), không phải cost per token hay per call, và không bao giờ đánh đổi chất lượng/SLO mà không đo.**

## 2. Cấu trúc repo

| Thành phần | Nội dung |
|---|---|
| `finops_trace_tagging.py` | Code mẫu: gateway chặn call thiếu tag, báo cáo cost theo user/feature/tenant/plan |
| `model_cascade_pareto.py` | Code mẫu: cascade Haiku → Sonnet, quét ngưỡng, chọn ngưỡng qua eval gate |
| `semantic_cache.py` | Code mẫu: semantic cache bằng embedding Gemini (cần API key, không chạy trong lab này) |
| `exercises/common/pricing.py` | Bảng giá dùng chung (USD/1M token), hệ số cache, long-context, Batch |
| `exercises/ex01…ex07` | 7 bài tập, mỗi bài có file `.py` chứa `TODO` và file `test_*.py` tự chấm |
| `exercises/ANSWERS.md` | Câu trả lời các câu hỏi lý thuyết của từng bài |

Bảng giá dùng trong lab (USD / 1M token):

| Model | Input | Output | Cache read | Ghi chú |
|---|---:|---:|---:|---|
| Opus 5.5 | 4.00 | 20.00 | 0.05× input | |
| Sonnet 5.5 | 2.00 | 10.00 | 0.05× input | |
| Haiku 5.5 | 0.10 | 0.50 | 0.10× input | Prompt > 100k token: 0.50 / 2.50 |

Cache write: 1.25× giá input (TTL 5 phút) hoặc 2× (TTL 1 giờ). Batch API: −50%. Reasoning token tính theo giá output.

## 3. Kết quả tổng quan

- Điền đủ **33 TODO** trong 7 file, không sửa file test.
- `cd exercises && pytest -q` cho **55 passed**.
- Deliverable đã sinh ra trong `exercises/`:

| Deliverable | File |
|---|---|
| Cost ledger per resolved ticket (bài 1) | `cost_ledger.txt` |
| Showback report Markdown (bài 2) | `showback.md` |
| Router Pareto (bài 3) | `pareto.csv`, biểu đồ `pareto.png` |
| Script pass/fail cho 4 lần cắt (bài 7) | `gate_results.txt` |
| Thí nghiệm prefix trên llama.cpp (câu 4.4) | `llama_prefix_results.csv`, `llama_prefix_results.txt` |
| Semantic-cache trap với embedding Gemini (câu 5.4) | `real_embedding_results.csv`, `real_embedding_results.txt` |
| Trả lời câu hỏi | `ANSWERS.md` |

---

## 4. Từng phần: yêu cầu, cách làm, kết quả

### Bài 1 · Unit economics (`ex01_unit_economics/cost_calculator.py`)

**Yêu cầu:** tính cost của một request từ 5 loại token, áp giá long-context và Batch, rồi tính cost per resolved ticket.

**Cách làm:**
- `rates_for`: model lạ thì `raise ValueError`. Nếu model có trong `LONG_CONTEXT` và `prompt_tokens` **>** threshold thì trả giá long-context. Prompt tokens gồm cả token cache read/write, nên cache không giúp né ngưỡng long-context.
- `request_cost`: `uncached × in + cache_write × in × write_mult[ttl] + cache_read × in × read_mult[model] + (output + reasoning) × out`, chia 1M. Nếu `batch=True` thì nhân 0.5.
- `ticket_cost`: tổng mọi call (kể cả retry) + tool cost + human escalation cost.
- `cost_per_resolved_ticket`: **tổng cost của tất cả ticket** (cả ticket thất bại) chia **số ticket agent giải quyết được**. Không có ticket nào resolved thì trả `inf`.

**Kết quả:**

| Cấu hình | $/call | Resolved | $/resolved ticket |
|---|---:|---:|---:|
| A · Sonnet, 3 call/ticket | $0.0100 | 92/100 | **$0.1652** |
| B · Haiku, 4 call/ticket | $0.0005 | 70/100 | $0.6486 |

Haiku rẻ hơn **20×** per call nhưng đắt hơn **3.9×** per resolved ticket, vì 99% cost của B là chi phí chuyển 30 ticket sang người. Hai cấu hình chỉ hoà nhau khi chi phí escalation ≈ $0.085/ticket.

### Bài 2 · Visibility & attribution (`ex02_attribution/attribution.py`)

**Yêu cầu:** từ 12 dòng log gateway (dạng LiteLLM SpendLogs), kiểm tag bắt buộc, map sang bảng chuẩn FOCUS, sinh showback report.

**Cách làm:**
- `parse_tags`: tách `"key:value"` ở dấu `:` đầu tiên, bỏ tag hỏng (không có `:`, key hoặc value rỗng), chấp nhận `None`.
- `missing_required_tags`: `user_id` lấy từ `log["user"]`, `feature` từ tag, `model` từ `log["model"]`. Giá trị rỗng hoặc `None` tính là thiếu.
- `to_focus_row`: đổi tên trường sang FOCUS (`ChargePeriodStart`, `ServiceName`, `ConsumedQuantity`, `BilledCost`…). `tenant` fallback sang `team_id`, `env` fallback sang `"unknown"`.
- `showback_markdown`: lọc `env == prod`, cộng `BilledCost` theo tag, gom giá trị rỗng vào `(untagged)`, sắp xếp giảm dần, thêm dòng tổng.
- `untagged_share`: phần spend prod của các log thiếu ít nhất một tag bắt buộc.

**Kết quả (prod):**

| tenant | Cost | Share |
|---|---:|---:|
| acme | $0.1320 | 40.8% |
| lawfirm | $0.1160 | 35.8% |
| startup_x | $0.0487 | 15.1% |
| (untagged) | $0.0270 | 8.3% |

5.8% spend prod thiếu tag bắt buộc (req-007 thiếu `user_id`, req-008 thiếu `feature`). Phần untagged ($0.027) lớn hơn khoảng cách acme và lawfirm ($0.016), nên câu "ai tốn nhất" chưa thể trả lời chắc chắn. Đây là lý do phải ép tag ngay ở gateway.

### Bài 3 · Routing & cascade theo Pareto (`ex03_cascade_pareto/cascade.py`)

**Yêu cầu:** mọi ticket thử Haiku trước. Nếu confidence < ngưỡng thì escalate lên Sonnet (trả **cả hai** call). Quét ngưỡng, dựng đường Pareto, chọn ngưỡng rẻ nhất vẫn qua gate 90% resolution.

**Cách làm:**
- `evaluate_cascade`: luôn cộng cost Haiku. Khi escalate thì cộng thêm Sonnet và dùng đáp án Sonnet. Ticket sai thì cộng `human_cost_usd`. Trả về resolution rate, escalation rate, total cost, cost per resolved.
- `large_only`: baseline gọi thẳng Sonnet.
- `sweep`: chạy `evaluate_cascade` cho từng ngưỡng 0.0 → 1.0.
- `pareto_frontier`: loại điểm bị *dominate* (có điểm khác vừa rẻ hơn hoặc bằng, vừa resolution cao hơn hoặc bằng, và hơn hẳn ở ít nhất một tiêu chí).
- `choose_threshold`: trong các điểm qua gate, chọn `cost_per_resolved` nhỏ nhất. Hoà thì chọn resolution cao hơn.

**Kết quả:** baseline Sonnet đạt 98.3% resolution với $0.00819/resolved. Ngưỡng được chọn là **0.6**: 90.5% resolution, escalate 17.4%, **$0.00199/resolved**, tiết kiệm ≈76% cost per resolved. Code mẫu ghi 77.6% vì tính trên total cost thay vì per resolved.

![Router Pareto](exercises/pareto.png)

Hai phát hiện khi phân tích thêm:
- Ngưỡng ≥ 0.98 làm cascade **đắt hơn** Sonnet-only, vì gần như mọi ticket trả cả hai call.
- Khi chi phí người = $1.50/ticket thất bại, mọi ngưỡng cascade đều thua Sonnet-only. Lúc đó chất lượng quyết định cost.

### Bài 4 · Prompt caching (`ex04_prompt_caching/caching.py`)

**Yêu cầu:** tính cost kỳ vọng khi có cache, hit rate hoà vốn, và tác động của thứ tự các đoạn trong prompt.

**Cách làm:**
- `expected_request_cost`: phần prefix nhân hệ số kỳ vọng `h × read_mult + (1−h) × write_mult` (lần miss phải **ghi** cache với giá cao hơn). Suffix và output tính giá thường.
- `monthly_cost`: cost/request × request/ngày × 30.
- `break_even_hit_rate`: giải phương trình `h·r + (1−h)·w = 1`, được `h = (w − 1)/(w − r)`.
- `shared_prefix_tokens`: cộng token các segment giống hệt nhau từ đầu prompt, dừng ở segment khác đầu tiên.
- `simulate_hits`: khoá cache = các segment trước breakpoint. Khoá đã có thì hit, chưa có thì miss và ghi vào cache.

**Kết quả:**

| | $/request | $/tháng (100k req/ngày) |
|---|---:|---:|
| Không cache | $0.02140 | $64,200 |
| Cache hit 80% | $0.01004 | $30,120 |

- Hit rate hoà vốn với Sonnet: **20.8%** (TTL 5m) và **51.3%** (TTL 1h).
- Layout prefix ổn định đứng trước cho **9 hit/1 miss**. Layout order ID lên đầu chỉ được **2 hit/8 miss**, tức đắt hơn cả không cache.
- Sau khi cache, output chiếm ≈50% cost nên trở thành đòn bẩy tiếp theo.

**Thí nghiệm thật trên llama.cpp (câu 4.4):** cài llama.cpp b13265 (bản CPU) vào `D:\llama.cpp`, dùng model Qwen2.5-0.5B-Instruct Q4_K_M. Script `ex04_prompt_caching/llama_prefix_experiment.py` dựng prompt ~8.3k token theo hai layout và gửi cùng chuỗi 10 order. Nó đọc `cache_n` (số token tái dùng từ KV cache) và đo TTFT bằng streaming.

| Layout | Hit / miss | Token tái dùng | TTFT trung vị |
|---|---:|---:|---:|
| Prefix ổn định trước | 9 / 1 | 87.7% | 1.57 s |
| Order ID lên đầu | 2 / 8 | 20.1% | 35.0 s |

Kết quả khớp đúng mô phỏng. Khi hit, máy chỉ phải prefill ~211 token thay vì 8,299, nên TTFT nhanh hơn ≈23×. Layout sai không chỉ tốn tiền mà còn làm hỏng SLO latency.

### Bài 5 · Semantic-cache trap (`ex05_semantic_cache_trap/trap.py`)

**Yêu cầu:** trên 16 cặp câu hỏi (8 near-miss khác đáp án, 8 paraphrase cùng đáp án), đo false-hit rate của semantic cache, rồi thêm entity guard.

**Cách làm:**
- `score_pairs`: cosine similarity giữa embedding hai câu. Embedding offline dùng character trigram, có thể thay bằng embedding thật qua `embed_fn`.
- `evaluate_threshold`: một cặp là hit khi similarity ≥ ngưỡng và guard cho phép. Đếm true hit và false hit, tính `false_hit_rate = false_hits / hits`.
- `extract_entities`: regex `#?\w*\d[\w-]*` lấy mọi từ có chữ số (mã đơn, số điện thoại, mã giảm giá), bỏ `#` rồi viết hoa.
- `entity_guard`: chỉ dùng cache khi hai câu có **cùng tập entity**.

**Kết quả:**

| Ngưỡng | Hits | False hits | False-hit rate | Có entity guard |
|---:|---:|---:|---:|---|
| 0.80 | 11 | 8 | 73% | 3 hit, 0 false |
| 0.85 | 8 | 7 | **88%** | 1 hit, 0 false |
| 0.90 | 7 | 6 | 86% | 1 hit, 0 false |
| 0.95 | 0 | 0 | 0% | 0 hit |

Near-miss ("đơn #48213" vs "đơn #48291") có similarity cao hơn phần lớn paraphrase thật, nên **không ngưỡng nào cứu được**. Similarity cao không có nghĩa câu trả lời cũ vẫn đúng. Entity guard đưa false hit về 0.

**Đo với embedding thật Gemini (câu 5.4):** script `ex05_semantic_cache_trap/real_embedding.py` đọc key từ `.env`.

| Ngưỡng | Hit (đúng / sai) | False-hit rate | + entity guard |
|---:|---|---:|---|
| 0.85 | 16 (8 / 8) | 50% | 8 hit, 0 sai |
| 0.90 | 13 (8 / 5) | 38% | 8 hit, 0 sai |
| 0.95 | 5 (5 / 0) | 0% | 5 hit, 0 sai |

Embedding thật đẩy paraphrase lên 0.93–0.996, nhưng near-miss cũng lên tới 0.95. Ở ngưỡng mặc định 0.85, cả 8/8 near-miss bị trả nhầm, và hai nhóm vẫn chồng lấn (near-miss cao nhất 0.9500 > paraphrase 0.9499). Embedding càng giỏi hiểu ý thì càng coi "đơn #55501" và "đơn #55510" là một. Cấu hình tốt nhất là embedding thật + entity guard: 8/8 hit đúng, 0 sai.

### Bài 6 · Log sampling (`ex06_log_sampling/sampler.py`)

**Yêu cầu:** áp policy sampling lên 5,000 trace (mỗi trace 10 log), đo mức giảm volume và cost log.

**Cách làm:**
- `must_keep_trace` (tail sampling): giữ cả trace nếu có ERROR/WARN, latency > 10s hoặc cost > $1.
- `keep_log`: trace bình thường giữ log khi `bucket(trace_id) < KEEP_RATE[level]` (INFO 10%, DEBUG 1%). Mọi log trong cùng trace dùng **cùng một bucket**.
- `apply_policy`: danh sách `(trace_id, level)` được giữ.
- `log_cost`: `GB × $0.10 + (số event / 1M) × $1.70`, theo giá niêm yết Datadog.
- `summarize`: tổng log, log giữ, tỉ lệ giảm, số ERROR giữ được.

**Kết quả:** 50,000 log còn 8,538 (**giảm 5.9×**), giữ **98/98 ERROR**. Với 1M log/ngày, cost giảm từ $2.10 xuống $0.36/ngày. Mức giảm thấp hơn "10–100×" của slide vì 11.3% trace thuộc diện phải giữ toàn bộ, chiếm 66% số log giữ lại.

### Bài 7 · Cut-validation gate (`ex07_cut_gate/gate.py`)

**Yêu cầu:** viết script pass/fail (exit code 0/1, gắn được vào CI) cho mỗi lần cắt cost, so với baseline 100% Sonnet và file SLO.

**Cách làm:**
- `percentile` (nearest-rank): sắp xếp tăng dần, `k = ceil(p/100 × n)`, lấy phần tử thứ k. Danh sách rỗng hoặc p ∉ (0, 100] thì `ValueError`.
- `validate_cut`: 5 kiểm tra theo thứ tự cố định:
  1. eval score ≥ 0.90;
  2. eval giảm ≤ 0.02 so với baseline;
  3. p95 latency ≤ 4000 ms;
  4. p95 TTFT ≤ 800 ms;
  5. cost per resolved **phải giảm**.

**Kết quả:**

| Ứng viên | Cost | Kết quả | Lý do |
|---|---:|---|---|
| Cascade ngưỡng 0.6 | −76% | **PASS** | |
| 100% Haiku | −94% | FAIL | eval 0.818: `eval_below_min`, `eval_regression` |
| Scale-to-zero ban đêm | −17% | FAIL | cold start: p95 latency 9.4s, TTFT 8.9s |
| Cache + order ID lên đầu | +11% | FAIL | `no_savings` |

Ứng viên duy nhất qua gate chính là ngưỡng đã chọn ở bài 3. Bốn ứng viên minh hoạ bốn kiểu thất bại: chất lượng, độ trễ, bẫy cache, và cắt cost mà không thực sự rẻ hơn.

---

## 5. Giải thích các định nghĩa

| Thuật ngữ | Giải thích |
|---|---|
| **FinOps** | Quản trị tài chính cho hạ tầng cloud/AI: kỹ thuật, tài chính và sản phẩm cùng chịu trách nhiệm về chi phí, ra quyết định dựa trên số liệu chi phí theo thời gian thực. |
| **Unit economics** | Phân tích chi phí (và doanh thu) trên **một đơn vị giá trị**: một ticket được giải quyết, một tài liệu được tóm tắt… Nó trả lời câu hỏi "mỗi kết quả tốn bao nhiêu?" thay vì "tháng này tốn bao nhiêu?". |
| **Token** | Đơn vị văn bản mà LLM xử lý và tính tiền, khoảng ¾ từ tiếng Anh. Giá niêm yết theo **MTok** (1 triệu token). |
| **Input / Output token** | Token gửi vào (prompt, context, lịch sử, định nghĩa tool) và token model sinh ra. Output thường đắt hơn input khoảng 5 lần. |
| **Reasoning (thinking) token** | Token model dùng để "suy nghĩ" trước khi trả lời. Người dùng không thấy nhưng vẫn tính theo giá output. |
| **Uncached input** | Phần input tính giá đầy đủ vì không được đọc từ cache. |
| **Cost per request / per call** | Chi phí một lần gọi model. Dễ đo nhưng dễ đánh lừa, vì không tính retry, tool hay thất bại. |
| **Cost per resolved ticket** | Tổng chi phí **mọi** ticket (model + tool + người xử lý ticket thất bại) chia **số ticket agent giải quyết được**. Đây là thước đo chính của lab. |
| **Resolution rate** | Tỉ lệ ticket agent giải quyết đúng, không cần người. |
| **Human escalation** | Chuyển ticket agent không giải quyết được sang nhân viên, với chi phí giả định $1.50/ticket trong lab. |
| **Long-context pricing** | Khi prompt vượt một ngưỡng (Haiku: 100k token), **cả** input và output bị tính giá cao hơn. |
| **Batch API** | Gửi request xử lý bất đồng bộ (không cần trả lời ngay), đổi lại giảm 50% giá. |
| **Agent loop** | Vòng lặp của agent: gọi model, gọi tool, gọi model lại… Một ticket gồm nhiều call. |
| **Tag / trace tagging** | Gắn metadata (`user_id`, `feature`, `model`, `tenant`, `env`) vào mỗi LLM call để biết tiền đi về đâu. Invoice của provider không có các thông tin này, nên phải gắn ở **gateway**. |
| **Gateway (LLM gateway)** | Lớp proxy đứng giữa ứng dụng và provider (ví dụ LiteLLM): định tuyến, ghi log spend, ép tag, giới hạn ngân sách. |
| **Tenant** | Một khách hàng/tổ chức dùng chung hệ thống multi-tenant (acme, lawfirm…). |
| **Cost attribution** | Phân bổ chi phí cho đúng chủ thể (tenant, feature, user, team). |
| **FOCUS** | *FinOps Open Cost and Usage Specification*: chuẩn mở về định dạng dữ liệu chi phí (`BilledCost`, `ServiceName`, `ConsumedQuantity`…), giúp gộp hoá đơn từ nhiều provider vào cùng một bảng. |
| **Showback** | Báo cáo cho mỗi team/tenant biết họ đã tiêu bao nhiêu, nhưng **không** tính tiền thật. Mục đích là tạo nhận thức. |
| **Chargeback** | Thực sự trừ hoặc tính chi phí vào ngân sách của team/tenant. Đòi hỏi dữ liệu attribution rất chính xác. |
| **Untagged share** | Tỉ lệ spend không gán được cho ai vì thiếu tag. Đây là chỉ số chất lượng của attribution. |
| **Model routing** | Chọn model phù hợp cho mỗi request (rẻ cho việc dễ, mạnh cho việc khó). |
| **Cascade** | Một dạng routing: thử model nhỏ/rẻ trước, nếu không đủ tự tin thì **escalate** lên model lớn. Request bị escalate phải trả cả hai call. |
| **Confidence threshold** | Ngưỡng độ tự tin quyết định có escalate hay không. Ngưỡng cao làm escalate nhiều hơn: đắt hơn nhưng đúng hơn. |
| **Escalation rate** | Tỉ lệ request bị đẩy lên model lớn. |
| **Pareto frontier** | Tập các cấu hình **không bị dominate**: không có cấu hình nào khác vừa rẻ hơn vừa tốt hơn. Đường cong này cho thấy trade-off cost và chất lượng. Chỉ nên chọn điểm nằm trên đường này. |
| **Dominate** | Cấu hình A dominate B khi A không tệ hơn B ở mọi tiêu chí và tốt hơn hẳn ở ít nhất một tiêu chí. |
| **Eval gate** | Điều kiện chất lượng tối thiểu (ví dụ resolution ≥ 90%) mà mọi lựa chọn tối ưu cost phải thoả. |
| **Eval set** | Tập dữ liệu có nhãn dùng để đo chất lượng trước khi ship. |
| **Calibration** | Mức độ confidence của model khớp với xác suất đúng thực tế. Cascade chỉ đáng tin khi confidence được calibrate. |
| **Prompt caching (prefix cache)** | Provider lưu trạng thái đã xử lý của phần **đầu** prompt. Request sau có cùng prefix thì đọc lại với giá rẻ (0.05–0.1×) thay vì xử lý lại. |
| **Cache write premium** | Lần đầu (miss) phải **ghi** prefix vào cache với giá cao hơn input thường (1.25× với TTL 5 phút, 2× với TTL 1 giờ). |
| **Cache hit / miss, hit rate** | Hit là prefix đã có trong cache, miss là chưa có. Hit rate là tỉ lệ hit. |
| **TTL (time-to-live)** | Thời gian cache còn hiệu lực sau lần dùng cuối. |
| **Cache breakpoint** | Vị trí trong prompt đánh dấu "cache đến đây". Mọi thứ trước breakpoint phải giống hệt nhau thì mới hit. |
| **Break-even hit rate** | Hit rate tối thiểu để cache có lời: `h = (w − 1)/(w − r)`. Dưới mức này, bật cache **đắt hơn** không cache. |
| **Prefix ordering** | Nguyên tắc đặt phần ổn định (system prompt, policy, tool) **trước**, phần thay đổi (mã đơn, câu hỏi) **sau**, để tối đa hit rate. |
| **Semantic cache** | Cache theo **ý nghĩa**: câu mới đủ giống (embedding similarity ≥ ngưỡng) với câu đã trả lời thì trả lại câu trả lời cũ mà không gọi LLM. |
| **Embedding / cosine similarity** | Embedding là vector biểu diễn ý nghĩa văn bản. Cosine similarity đo độ giống giữa hai vector, từ −1 đến 1. |
| **Near-miss** | Hai câu gần như giống hệt nhưng khác một chi tiết quyết định (mã đơn, số điện thoại), nên đáp án **khác nhau**. |
| **Paraphrase** | Hai câu diễn đạt khác nhau nhưng **cùng** ý và cùng đáp án. |
| **False hit / false-hit rate** | Cache trả câu trả lời cũ cho một câu thực ra cần đáp án khác. False-hit rate = false hit / tổng hit. Đây là lỗi nguy hiểm: trả sai thông tin, có thể lộ dữ liệu của khách khác. |
| **Entity guard** | Luật bổ sung cho semantic cache: chỉ cho hit khi hai câu có cùng các entity quan trọng (mã đơn, số điện thoại, mã giảm giá). |
| **Trace / span / log** | Trace là toàn bộ hành trình một request qua agent. Mỗi bước hoặc tool call sinh log. Agent sinh rất nhiều log (≈10/request), nên chi phí observability tăng nhanh. |
| **Log level** | Mức độ của log: DEBUG < INFO < WARN < ERROR. |
| **Log sampling** | Chỉ lưu một phần log để giảm chi phí ingest, index và lưu trữ. |
| **Head sampling** | Quyết định giữ hay bỏ **ngay khi request bắt đầu**. Rẻ, nhưng chưa biết request có lỗi, chậm hay đắt. |
| **Tail sampling** | Đợi trace kết thúc rồi mới quyết định, nên giữ được 100% trace lỗi, chậm, đắt (outlier). |
| **Deterministic bucket** | Hash `trace_id` thành số trong [0, 1), dùng chung cho mọi log của một trace, để giữ hoặc bỏ **nguyên trace** một cách nhất quán. |
| **Ingest / index cost** | Chi phí nạp log (theo GB) và đánh chỉ mục để tìm kiếm (theo số event). Trong lab dùng giá Datadog: $0.10/GB và $1.70/1M event. |
| **SLO (Service Level Objective)** | Mục tiêu chất lượng dịch vụ cam kết, ví dụ p95 latency ≤ 4s, p95 TTFT ≤ 800 ms, eval ≥ 0.90. |
| **Latency / p95** | Latency là thời gian xử lý trọn request. p95 là giá trị mà 95% request nhanh hơn, phản ánh trải nghiệm ở "đuôi" tốt hơn giá trị trung bình. |
| **Nearest-rank percentile** | Cách tính percentile: sắp xếp tăng dần, lấy phần tử thứ `ceil(p/100 × n)`. |
| **KV cache / prefill** | Prefill là bước model xử lý toàn bộ prompt trước khi sinh token đầu tiên, chi phí tỉ lệ với số token. KV cache lưu kết quả prefill, nên request sau có cùng prefix bỏ qua được phần đó. Đây là cơ chế bên dưới của prompt caching. |
| **TTFT (time-to-first-token)** | Thời gian đến khi token đầu tiên được trả về. Quyết định cảm giác "phản hồi nhanh" khi streaming. |
| **Cold start / scale-to-zero** | Scale-to-zero tắt hết máy khi không có traffic để tiết kiệm. Cold start là độ trễ lớn khi phải bật lại máy và nạp model. |
| **Cut-validation gate** | Script tự động pass/fail cho mỗi lần cắt cost: chất lượng không giảm quá mức, SLO được giữ, cost **thực sự giảm**. Exit code 0/1 để chặn trong CI. |
| **Baseline** | Cấu hình hiện tại (100% Sonnet) dùng làm mốc so sánh. |
| **Regression** | Chất lượng của phiên bản mới giảm so với baseline. |

---

## 6. Bài học rút ra

1. **Đơn vị đo quyết định kết luận.** Rẻ per call (Haiku −95%) có thể đắt per kết quả (+290%).
2. **Không đo được thì không tối ưu được.** Tag phải được ép ở gateway, nếu không câu hỏi "ai tốn nhất?" không có lời giải.
3. **Mỗi kỹ thuật cắt cost đều có bẫy.** Cascade trả hai lần call. Cache phải trả write premium và phụ thuộc thứ tự prefix. Semantic cache trả nhầm đáp án. Head sampling mất outlier. Scale-to-zero gây cold start.
4. **Chất lượng và chi phí thất bại thường lớn hơn chi phí token.** Khi một ticket thất bại tốn $1.50, model mạnh lại là lựa chọn rẻ nhất.
5. **Ship bằng gate, không ship bằng niềm tin.** Trong 4 ứng viên cắt cost, chỉ 1 ứng viên qua được eval, SLO và cost.
