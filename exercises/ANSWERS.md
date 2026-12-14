# Bài làm Ngày 27 · FinOps

Họ tên: Trần Việt Anh
Mã sinh viên: 2A202604029

> Trả lời ngắn gọn, dẫn số liệu bạn chạy được. Câu hỏi đầy đủ nằm trong README của từng bài.
> `pytest -q`: **55 passed**. Output đối chiếu: `cost_ledger.txt` (bài 1), `showback.md` (bài 2),
> `pareto.csv` (bài 3), `gate_results.txt` (bài 7).

## Bài 1 · Unit economics

1. Per call: B (Haiku) **$0.0005** so với A (Sonnet) **$0.0100**, tức rẻ hơn **20 lần**. Per resolved ticket: B **$0.6486** so với A **$0.1652**, tức đắt hơn **≈3.9 lần**.
   Với B, tổng cost 100 ticket là $45.40, trong đó **human escalation chiếm $45.00 (≈99%)** (30 ticket × $1.50). Model chỉ tốn $0.20 và tool $0.20.
   B rẻ per call nhưng chỉ giải quyết được 70/100 ticket, nên 30 ticket còn lại phải chuyển sang người.
2. Gọi H là chi phí escalation/ticket. Ta có A = (3.2 + 8H)/92 và B = (0.4 + 30H)/70. Cho hai vế bằng nhau: 224 + 560H = 36.8 + 2760H, suy ra **H ≈ $0.085**, khi đó cả hai cùng ≈ $0.0422/resolved ticket.
   Chỉ khi một lần escalate rẻ hơn khoảng 8.5 cent thì Haiku mới có lời. Với bất kỳ chi phí người thật nào, Sonnet đều thắng.
3. "Requests served" và "per token" chỉ đo **đầu vào**, không đo **kết quả**. Chúng bỏ qua retry (B gọi 4 call/ticket so với 3 của A), tool cost, và đặc biệt là chi phí của ticket thất bại (escalation, khách bỏ đi).
   Một tối ưu làm giảm $/token có thể làm tăng $/kết quả kinh doanh, như ví dụ trên: rẻ hơn 20× per call nhưng đắt hơn 3.9× per resolved ticket. Unit economics phải chia cho đơn vị giá trị (resolved ticket), không chia cho đơn vị tiêu thụ.

## Bài 2 · Visibility & attribution

1. Report (chỉ prod) trả lời: **acme tốn nhất, $0.1320 (40.8%)**. Sau đó là lawfirm $0.1160 (35.8%), startup_x $0.0487 (15.1%) và `(untagged)` $0.0270 (8.3%).
   Tuy nhiên chênh lệch acme và lawfirm chỉ $0.016, nhỏ hơn phần untagged $0.027 (req-012 không có cả tag tenant lẫn team_id). Nếu khoản đó thực ra thuộc lawfirm thì lawfirm mới là tenant tốn nhất. Vì vậy câu trả lời **chưa chắc chắn** khi untagged lớn hơn khoảng cách giữa hai hạng đầu.
   Ngoài ra, lawfirm đã nhờ fallback `team_id` mới gom được req-010 ($0.036). Dev/staging (req-006 $0.15, lớn hơn mọi tenant) bị loại khỏi showback và cần một báo cáo riêng.
2. Luật ở gateway:
   - Với `env:prod`, gateway **tự điền** tag từ metadata của virtual key/API key (tenant, feature mặc định của service) thay vì tin client. Khi vẫn thiếu `user_id`/`feature`/`model` thì **reject 400** kèm thông báo rõ ràng.
   - Để không chặn nhầm: triển khai theo 2 pha. Pha đầu là *soft mode* 1–2 tuần, chỉ log/cảnh báo và đếm `untagged_share` theo service. Sau đó mới *enforce*.
   - Cho phép giá trị hệ thống hợp lệ (ví dụ `user_id=system:batch`) cho các job không có người dùng.
   - Dev/staging chỉ cảnh báo.
3. Bắt đầu bằng **showback**: dữ liệu còn 5.8% spend prod thiếu tag bắt buộc và 8.3% không có tenant, nên tính tiền thật (chargeback) sẽ gây tranh cãi.
   Rủi ro của showback là **không có hậu quả tài chính nên các team có thể phớt lờ báo cáo**. Cách giảm thiểu: kèm budget/alert theo tenant, và chuyển sang chargeback khi untagged < 1% và số liệu đã được các team đồng ý.

## Bài 3 · Routing & cascade theo Pareto

1. Với gate 90%, ngưỡng được chọn là **0.6**: resolution 90.5%, escalate 17.4%, **$0.00199/resolved**. Baseline gọi thẳng Sonnet là $0.00819, nên ngưỡng này **tiết kiệm ≈75.7%**.
   Quét mịn bước 0.01 cho ngưỡng 0.58 ($0.00191, ≈76.7%), nhưng resolution chỉ vừa đúng 90.0%.
2. Khi `human_cost_usd=1.5`, ngưỡng tối ưu (qua gate) **nhảy lên 1.0**, với $0.03454/resolved. Lý do: một ticket thất bại tốn $1.50, gấp khoảng 500 lần một call Sonnet ($0.003), nên tối đa hoá resolution quan trọng hơn mọi khoản tiết kiệm token.
   Thậm chí **mọi ngưỡng cascade đều đắt hơn Sonnet-only** ($0.03413): ở 1.0 ta trả thêm một call Haiku vô ích, còn ở ngưỡng thấp ta mất nhiều ticket. Quét mịn cho kết quả tốt nhất là 0.92 ($0.03415), vẫn không thắng baseline.
   Kết luận: khi chi phí thất bại cao, **chọn model mạnh** chứ không cascade.
3. Với human cost = 0, cascade đắt hơn Sonnet-only khi **ngưỡng ≥ 0.98**. Ví dụ ngưỡng 1.0 escalate 100% với $0.00860, tức +5% so với $0.00819.
   Cơ chế: ticket bị escalate **trả cả Haiku lẫn Sonnet**. Cost/ticket ≈ C_H + e·C_S, so với C_S của baseline, nên cascade lỗ khi tỉ lệ escalate e > 1 − C_H/C_S = 1 − 1/20 = **95%**. Lúc đó resolution cũng không cao hơn baseline, vì cùng dùng câu trả lời của Sonnet.
4. Trước khi lên production cần kiểm thêm:
   - **Calibration** của confidence Haiku trên traffic thật (confidence giả lập không phản ánh thực tế).
   - Phân phối ticket thật (tỉ lệ dễ/khó), và chất lượng theo phân khúc (tenant lớn, loại ticket khó).
   - Biên an toàn: 90.5% chỉ hơn gate 0.5%, trong khi với n=1000 khoảng tin cậy ≈ ±1.8%.
   - Latency p95 tăng do ticket escalate phải chờ 2 call (xem bài 7).
   - Chi phí escalation thật.
   - Chạy **shadow/canary** và theo dõi drift sau khi ship.

## Bài 4 · Prompt caching

1. Với Sonnet, hit rate hoà vốn là **20.8%** ở TTL 5 phút (h = 0.25/1.20) và **51.3%** ở TTL 1 giờ (h = 1/1.95). Với Haiku ở TTL 5 phút là 21.7%.
   Nên trả thêm cho TTL 1 giờ khi khoảng cách giữa các request dùng cùng prefix **thường lớn hơn 5 phút nhưng nhỏ hơn 1 giờ**, ví dụ traffic thưa (ban đêm, tenant nhỏ), agent session có người dùng suy nghĩ lâu giữa các lượt, hoặc job định kỳ. Khi đó hit rate với TTL 5m tụt dưới 20.8% còn TTL 1h giữ được trên 51%.
   Nếu traffic dày (nhiều request/phút) thì TTL 5m đã gần như luôn hit, nên trả 2× write là phí.
2. Cache key là prefix tính đến breakpoint. Khi order ID nằm **đầu** prompt, mỗi đơn hàng có prefix khác nhau ngay từ token đầu tiên (`shared_prefix_tokens` = 0), nên chỉ hit khi cùng một đơn hỏi lại (2 hit/8 miss, so với 9/1 khi prefix ổn định đứng trước).
   Mỗi miss vẫn **ghi** cache với premium 1.25×, nên hit 20% cho hệ số 0.2·0.05 + 0.8·1.25 = 1.01 > 1. Kết quả là **đắt hơn không cache**. Đây chính là ứng viên bị gate bài 7 loại (+11% cost).
3. Với hit 80%: prefix $0.00464 + suffix $0.0004 + **output $0.005**, tổng $0.01004/request. Output chiếm **≈50%** cost, so với ≈23% trước khi cache.
   Đòn bẩy tiếp theo là **giảm output/reasoning tokens**: giới hạn `max_tokens`, yêu cầu câu trả lời ngắn hoặc structured, giảm thinking budget. Sau đó là routing sang model rẻ hơn (cascade, bài 3) và Batch API (−50%) cho tác vụ offline.
4. (tuỳ chọn) Đã chạy trên **llama.cpp b13265 (CPU x64)** với model Qwen2.5-0.5B-Instruct Q4_K_M. Script: `ex04_prompt_caching/llama_prefix_experiment.py`, kết quả trong `llama_prefix_results.csv` / `.txt`.
   Thí nghiệm dùng prompt ~8.3k token (system 3k + policy 4k + tools 1k + order + question) và cùng chuỗi 10 order như `simulate_hits`. Mỗi layout chạy trên một server mới (cache sạch). Request được tính là hit khi `cache_n` (số token tái dùng từ KV cache) phủ ≥ 95% phần prefix.

   | Layout | Hit / miss | Token tái dùng | TTFT trung vị | TTFT khi hit | TTFT khi miss |
   |---|---:|---:|---:|---:|---:|
   | Prefix ổn định trước | **9 / 1** | 87.7% | **1.57 s** | 1.56 s | 35.9 s |
   | Order ID lên đầu | **2 / 8** | 20.1% | **35.0 s** | 0.11 s | 35.7 s |

   - Số hit/miss **khớp chính xác** mô phỏng `simulate_hits` (9/1 và 2/8).
   - Với layout ổn định, sau request đầu tiên mỗi request chỉ phải prefill khoảng 211 token (order + question) thay vì 8,299. TTFT giảm từ 35.9 s xuống 1.6 s, **nhanh hơn ≈23×**.
   - Với order ID lên đầu, mỗi đơn mới chỉ tái dùng được 10 token (`### ORDER … mã đơn`) trước chỗ khác nhau, nên phải prefill lại cả ~8.3k token. Chỉ 2 lần hỏi lại A1 và B2 là hit, vì toàn bộ prompt trùng nên TTFT ~0.1 s.
   - Bài học: thứ tự prefix quyết định **cả cost lẫn latency**. Trên hệ thống self-host, miss không tốn write premium nhưng tốn compute prefill và làm TTFT vượt SLO (800 ms ở bài 7).
   - Số TTFT tuyệt đối cao vì chạy CPU. Điều đáng so sánh là tỉ lệ giữa hai layout.

## Bài 5 · Semantic-cache trap

1. Ở ngưỡng 0.85: **8 hit, 7 false hit, false-hit rate 87.5%**. Chỉ 1 hit đúng ("giao hàng chủ nhật").
   Một false hit nghĩa là khách nhận câu trả lời của **người/đơn khác**: trạng thái đơn, hoàn tiền, phí ship của đơn khác, thông tin đơn của số điện thoại khác (lộ dữ liệu cá nhân), hoặc báo sai mã giảm giá còn dùng được. Hậu quả là quyết định sai, khiếu nại, mất niềm tin, và rủi ro pháp lý về dữ liệu cá nhân.
2. Ở 0.95 có **0 hit**: cache vô dụng, vì paraphrase cao nhất chỉ đạt 0.924. Ở 0.90 vẫn còn 6/7 false.
   Vấn đề gốc là near-miss (khác 1–2 chữ số) có similarity **cao hơn** hầu hết paraphrase thật (0.93 so với 0.51–0.92). Không có ngưỡng nào tách được hai nhóm, vì similarity đo độ giống bề mặt, không đo "cùng đáp án".
3. Entity guard chỉ bắt được từ có **chữ số**. Nó bỏ sót:
   - phủ định / đối lập ("có" vs "không", "được" vs "không được", "trước" vs "sau");
   - ngày giờ viết bằng chữ ("thứ hai" vs "thứ ba", "hôm nay" vs "ngày mai");
   - số viết bằng chữ ("hai món" vs "ba món");
   - tên riêng không có số (sản phẩm, thành phố, hạng thành viên);
   - câu phụ thuộc người hỏi ("đơn **của tôi**") và câu trả lời thay đổi theo thời gian (tồn kho, giá).
   Cần thêm: không cache câu hỏi cá nhân hoá, NER/slot extraction, và TTL ngắn cho dữ liệu động.
4. (tuỳ chọn) Đã đo bằng `gemini-embedding-001`. Script: `ex05_semantic_cache_trap/real_embedding.py`, kết quả trong `real_embedding_results.csv` / `.txt`.

   | Similarity | Near-miss (min / TB / max) | Paraphrase (min / TB / max) |
   |---|---|---|
   | Trigram offline | 0.826 / 0.898 / 0.930 | 0.509 / 0.747 / 0.924 |
   | Gemini | 0.860 / 0.908 / **0.950** | **0.930** / 0.963 / 0.996 |

   | Ngưỡng | Gemini: hit (đúng / sai) | False-hit rate | + entity guard |
   |---:|---|---:|---|
   | 0.85 | 16 (8 / **8**) | 50% | 8 hit, 0 sai |
   | 0.90 | 13 (8 / 5) | 38% | 8 hit, 0 sai |
   | 0.95 | 5 (5 / 0) | 0% | 5 hit, 0 sai |

   Kết luận: bẫy **nhẹ đi về tỉ lệ nhưng nặng thêm về mức nguy hiểm**.
   - *Nhẹ đi:* paraphrase được đẩy lên rất cao (0.93–0.996, trước là 0.51–0.92). Hai nhóm tách nhau rõ hơn tính theo trung bình, và false-hit rate ở 0.85 giảm từ 88% xuống 50%.
   - *Nặng thêm:* near-miss cũng được chấm cao hơn (trung bình 0.898 → 0.908). Ở ngưỡng mặc định 0.85 của `semantic_cache.py`, **cả 8/8 near-miss đều thành false hit** (trước là 7). Embedding thật hiểu "hủy đơn #55501" và "hủy đơn #55510" là **cùng một ý**, đúng về ngữ nghĩa nhưng sai về đáp án.
   - Hai nhóm vẫn **chồng lấn**: near-miss cao nhất ("Hủy đơn #55501/#55510", 0.9500) cao hơn 3 paraphrase thật (0.9499, 0.9461, 0.9296). Ngưỡng 0.95 cho 0 false hit chỉ là do may mắn, cách biên chưa tới 0.0001 và mất 3/8 hit đúng. Muốn đủ 8 hit đúng thì phải hạ ngưỡng xuống ≤ 0.929, và khi đó có 2 false hit.
   - Cấu hình tốt nhất là **embedding thật + entity guard ở ngưỡng 0.85–0.90**: 8/8 hit đúng, 0 sai. Embedding lo phần hiểu cách diễn đạt khác nhau, guard lo phần chi tiết quyết định đáp án.

## Bài 6 · Log sampling

1. Volume giảm từ 50,000 xuống 8,538 log, tức **≈5.9×**. Cost log cho 1M log/ngày (4 KB) giảm từ $2.10 xuống **$0.36/ngày**. Giữ đủ **98/98 ERROR**.
   Mức giảm thấp hơn "10–100×" vì:
   - 567 trace (11.3%) bị giữ 100% (369 có WARN/ERROR, 176 chậm, 45 đắt), tạo ra 5,670 log, tức 66% số log giữ lại.
   - Mỗi trace có 60% INFO giữ 10%, nên ngay cả trace bình thường cũng chỉ giảm tối đa 1/(0.6·0.1 + 0.4·0.01) ≈ 15.6×.
   Slide giả định hệ thống ít lỗi hơn và nhiều DEBUG hơn.
2. Dùng chung `bucket(trace_id)` thì cả trace được giữ hoặc bỏ **nhất quán**: trace giữ lại có đủ mọi bước INFO của agent loop để đọc từ đầu đến cuối (DEBUG giữ ⊂ INFO giữ vì 0.01 < 0.1).
   Tung đồng xu riêng cho từng log sẽ tạo ra trace thủng lỗ chỗ, không debug được. Hash cũng là tất định: mọi service tính ra cùng một quyết định mà không cần phối hợp, và chạy lại cho cùng kết quả.
3. Head sampling quyết định **ngay khi request bắt đầu**, lúc chưa biết latency, cost hay có lỗi không. Nó sẽ bỏ ngẫu nhiên khoảng 90% trace chậm hơn 10s và trace > $1 (và cả trace lỗi), mà đó chính là các outlier cần điều tra nhất.
   Tail sampling buffer cả trace rồi mới quyết định dựa trên kết quả cuối.
4. Một số cách mà không vỡ ngân sách:
   - Giữ **metrics tổng hợp** (counter/histogram latency, token, cost theo feature/tenant) cho 100% request, vì rẻ hơn raw log nhiều.
   - Giữ một **reservoir cố định**, ví dụ N trace bình thường mỗi feature mỗi giờ, thay vì một tỉ lệ %.
   - Bật sampling động (tăng tạm tỉ lệ cho một tenant/feature khi đang điều tra).
   - Đưa log bình thường vào kho rẻ (ingest/archive nhưng không index, rehydrate khi cần), retention ngắn hơn, và đặt budget cap.

## Bài 7 · Cut-validation gate

1. Rẻ nhất là **100% Haiku**: $0.00049/resolved (−94%). Nó bị loại vì eval 0.818 < 0.90 (`eval_below_min`) và giảm 0.102 > 0.02 so với baseline (`eval_regression`).
   Rẻ per call nhưng chất lượng sụp. Như bài 1 đã cho thấy, ticket thất bại sẽ chuyển chi phí sang người.
   Chỉ **cascade ngưỡng 0.6 PASS** (−76% cost, eval 0.905, p95 latency 3,900 ms, TTFT 700 ms).
2. Scale-to-zero FAIL vì cold start: p95 latency 9,400 ms > 4,000 ms và p95 TTFT 8,900 ms > 800 ms. Một vài cách giữ phần lớn tiết kiệm:
   - Giữ **min 1 replica ấm** ban đêm thay vì 0. Phần lớn tiết kiệm đến từ việc thu từ N replica về 1.
   - Khi replica đang khởi động, **route tạm sang API managed** (fallback) để không request nào phải chờ cold start.
   - Pre-warm theo lịch trước giờ traffic tăng.
3. Mọi thay đổi đều mang rủi ro: regression, thêm độ phức tạp, thêm việc vận hành. Một "lần cắt cost" không giảm cost thì chỉ có rủi ro mà không có lợi ích.
   Ở đây cost còn **tăng 11%**, vì cache write premium với hit rate ≈ 0 (bài 4). Nếu không có gate, cấu hình sai này lặng lẽ đội hoá đơn mà eval/latency vẫn đẹp. Cost bằng nhau cũng fail vì không có lý do để ship.
4. Vị trí gắn script:
   - Làm **required check trong CI** cho mọi PR đổi cấu hình router/gateway, prompt, model version, cache layout hay hạ tầng serving. Exit code 1 thì chặn merge.
   - Chạy lại ở bước pre-deploy/canary trên traffic thật trước khi rollout toàn bộ.
   - Chạy định kỳ (nightly) để bắt drift.

   Quyền override thuộc về người chịu trách nhiệm chất lượng sản phẩm, ví dụ product owner **cùng** eng lead (2 người duyệt). Không phải người viết thay đổi, cũng không phải riêng FinOps. Override phải ghi lý do, có thời hạn và được lưu audit log.
