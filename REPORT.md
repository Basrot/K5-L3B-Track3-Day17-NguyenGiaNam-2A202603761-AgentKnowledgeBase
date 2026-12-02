# Báo cáo Lab Day 17 — Agent Knowledge Base

> Sao chép tệp này thành `REPORT.md` ở gốc repo. Tối đa 4 trang. Mỗi nhận định nên dẫn về một con số hoặc một câu hỏi cụ thể (`q11`, `q14`…).

**Họ tên:** Nguyen Gia Nam · **MSSV:** 2A202603761 · **Provider / model:** `LLM_PROVIDER=openai` (OpenAI-compatible Ollama endpoint), `MODEL_STRONG=lab-gemma3:4b-ctx8192`, `MODEL_FAST=lab-gemma3:4b-ctx8192`

## 0. Đọc repo (mục 0.1)

1. Benchmark chạy cùng 25 câu qua từng hệ thống, dùng cùng generator và cách chấm; `run_one()` reset token usage riêng cho mỗi câu và phép chấm judge không tính vào token/latency của hệ thống. `llm.imap()` cộng usage từ worker threads vào bộ đếm của thread gọi, để lượt chạy song song không làm mất usage.
2. Ví dụ metadata trong `data/raw/graph-nexus-basics-map-mode.md`: `title`, `section`, `prev`, `next`, `links`, `symbols`. `prev`/`next` là thứ tự tài liệu; `links` giúp agentic đi theo liên kết và tạo cạnh graph; `symbols` tạo node/edge API trong graph.
3. Có 6 loại: `single_hop` (13), `multi_hop` (4), `aggregation` (2), `cross_component` (3), `conflict` (1), `unanswerable` (2). Dựa trên yêu cầu ghép nhiều trang, nhóm `cross_component` là nhóm có thể dự đoán flat sẽ khó nhất; kết quả flat đạt 67% ở nhóm này và 100% ở năm nhóm còn lại.

## 1. Khám phá corpus

| Section | Số trang |
|---|---|
| about | 5 |
| basics | 8 |
| best-practices | 7 |
| examples | 13 |
| features | 12 |
| graph-nexus | 3 |
| installing | 10 |
| integrations | 6 |
| site | 1 |
| timeline-js | 24 |
| timeline-react | 21 |

Trang dài nhất: `graph-nexus-timeline-js-api` (41,246 ký tự) · ngắn nhất: `examples-teammessages` (105 ký tự) · 16 trang gần trùng (threshold Jaccard 5-word shingles ≥ 0.5) · Top symbol: `Chart.load` (12 trang).

Nhận xét: corpus có 110 trang nhưng độ dài rất lệch nhau, từ 105 đến 41,246 ký tự; các trang API dài dễ bị cắt qua nhiều chunk. Có 16 cặp gần trùng và các câu hỏi như q09/q10/q11/q14 cần ghép thông tin từ nhiều trang, vì vậy một chunk đúng chủ đề chưa chắc đủ để trả lời đủ các phần câu hỏi.

## 2. Chunking, BM25, flat RAG

| Câu hỏi | Gold page | `fixed` top-6 có gold? | `heading` top-6 có gold? |
|---|---|---|---|
| q06 | `graph-nexus-features-self-links`; `graph-nexus-features-graph-centrality` | Có (2/2) | Có (2/2) |
| q09 | `graph-nexus-basics-map-mode`; `graph-nexus-basics-combos` | Có (1/2) | Có (1/2) |
| q10 | `graph-nexus-features-3d-view`; `graph-nexus-basics-map-mode` | Có (1/2) | Có (1/2) |
| q11 | `graph-nexus-features-pdf-export`; `graph-nexus-about-security`; `graph-nexus-integrations-third-party-libraries` | Có (2/3) | Có (3/3) |
| q14 | `graph-nexus-timeline-react-migration`; `graph-nexus-timeline-js-migration` | Có (2/2) | Có (2/2) |

Breadcrumb đưa tiêu đề/phân cấp section vào nội dung chunk, giúp query khớp tên chủ đề dù đoạn gốc không nhắc lại tên trang. Tokenizer tách tên dotted API và `camelCase` thành từ nhỏ hơn (ví dụ `GraphNexus.webGLSupport` thành `graph`, `nexus`, `web`, `gl`, `support`), nên truy vấn chỉ chứa một phần tên vẫn có thể khớp BM25.

Giới hạn chunking: 24/808 heading chunks dài hơn `max_chars=2000`; chunk dài nhất là 3,577 ký tự vì có đoạn văn dài không được tách bởi dòng trống. Benchmark bên dưới được chạy với implementation và corpus chunk hiện tại.

## 3. Agentic loop

| Câu | Số bước | Chuỗi hành động | Dừng vì |
|---|---|---|---|
| q01 (dừng ngay) | 1 judge round | `answer` (`sufficient=True`) | Evidence ban đầu đã đủ |
| Query thử: “Which pages does the Map Mode documentation link to?” | 2 judge rounds | `follow_links(graph-nexus-basics-map-mode)` (thêm 1 evidence) → `answer` (`sufficient=True`) | Dừng vì sau khi theo liên kết, evidence đã đủ để trả lời |
| q24 (unanswerable) | 4 judge rounds trong trace replay | `search(graph-nexus-licensing)` → `search(graph-nexus commercial license pricing)` → `search(graph-nexus commercial license pricing developer seat)` → lặp search cuối nhưng thêm 0 evidence | Dừng vì tìm kiếm cuối không thêm evidence (`added=0`), không phải vì judge đánh dấu đủ. Trace replay này khác số bước 3 lưu trong benchmark cũ |

Agentic trung bình dùng thêm 1.2 lời gọi LLM mỗi câu so với flat (2.2 so với 1.0), thêm 922 input tokens và 43 output tokens mỗi câu (benchmark 25 câu; trung bình làm tròn).

## 4. Compiled wiki

- Mâu thuẫn kiểm tra được trên trang gốc: trang `graph-nexus-features-pdf-export` ghi “None. The PDF writer is built into Nexus, so there is nothing extra to install, import or load with a script tag.” Trong khi `graph-nexus-about-security` và `graph-nexus-integrations-third-party-libraries` nói PDF export dùng PDFKit, có thể dùng thêm SVG-to-PDFKit. Đây là mâu thuẫn trong tài liệu nguồn; cần nêu cả hai phía khi trả lời q11.
- Chi phí index wiki (`out/index_costs.json`): 131 lời gọi, 200,349 token vào / 36,386 token ra; ghi nhận 110 trang, 22 topic và 16 trang gần trùng. Giá được cấu hình là 0 USD/1M token nên chi phí báo cáo là 0 USD, không phải báo giá thị trường.

## 5. Knowledge graph

| Loại node / quan hệ | Số lượng | Lớp |
|---|---|---|
| Page node | 110 | deterministic |
| Section node | 11 | deterministic |
| Symbol node | 266 | deterministic |
| Object node | 11 | deterministic |
| Entity node (Feature/Option/Event/Component/Value/Mode/Method/Library) | 405 | LLM |
| `IN_SECTION`, `NEXT`, `LINKS_TO`, `MENTIONS`, `MEMBER_OF` edges | 1,401 | deterministic |
| Semantic relation edges | 616 | LLM |
| `MENTIONED_IN`, `RELATED` edges | 1,388 | derived |
| **Tổng graph** | **803 node / 3,405 edge** | **3 lớp** |

- Triple hợp lệ trong graph: 616. Tỉ lệ triple bị loại do sai ontology / sai evidence: chưa có log số triple đề xuất trước bộ lọc, nên không thể tính chính xác từ artifact hiện tại.
- Ba triple hữu ích để truy vấn chéo: `Self Links -[DEFAULT_IS]-> disabled` (evidence nói mặc định bị discard); `centrality metrics -[IGNORES]-> Self Links`; `map mode -[REQUIRES]-> Leaflet`. Chúng lần lượt hỗ trợ các câu về mặc định, PageRank/degree và map mode.
- Ví dụ triple có vẻ sai lọt qua: `Graph -[REQUIRES]-> GraphNexus.getGraphEngine` từ `graph-nexus-api`, evidence là “Described in Combos Concepts · Self Links”. Dòng đó chỉ là nhãn/mục tham khảo trong API index, không chứng minh quan hệ REQUIRES; bộ lọc evidence kiểm tra độ trùng từ, không kiểm tra ngữ nghĩa quan hệ.

## 6. GraphRAG

- q11: subgraph có 203 node, 513 edge; các trang nguồn của ba gold page (`graph-nexus-features-pdf-export`, `graph-nexus-about-security`, `graph-nexus-integrations-third-party-libraries`) đều xuất hiện trong context GraphRAG. Top-6 chunk heading của flat cũng có đủ 3 trang gold; top-6 fixed có 2/3 (thiếu trang PDF Export).
- Bỏ hub cut-off khi expand q11 làm subgraph tăng từ 203 node / 513 edge lên 337 node / 963 edge. Chất lượng câu trả lời không được đo lại trong artifact hiện có; số node/edge tăng không tự chứng minh câu trả lời tốt hơn.

## 7. Benchmark

Dán bảng chính từ `out/benchmark.md`:

| system | accuracy | gold-page recall | latency (s) | LLM calls | tokens in / out | cost / q (USD) | errors |
|---|---|---|---|---|---|---|---|
| closed_book | 50% | 0% | 15.40 | 1.0 | 55 / 75 | 0.0000 | 0 |
| flat | 96% | 93% | 58.53 | 1.0 | 1065 / 115 | 0.0000 | 0 |
| agentic | 92% | 92% | 130.10 | 2.2 | 1987 / 158 | 0.0000 | 0 |
| wiki | 84% | 100% | 36.33 | 1.0 | 1361 / 63 | 0.0000 | 0 |
| graph | 90% | 93% | 66.28 | 1.0 | 2597 / 103 | 0.0000 | 0 |
| hybrid | 96% | 98% | 46.54 | 1.0 | 2698 / 98 | 0.0000 | 0 |

1. Theo bảng theo loại câu, flat và agentic đạt 100% ở `multi_hop` và `aggregation`; hybrid đạt 100% ở `cross_component` (flat/agentic/wiki/graph đạt 67%). Ở q10, hybrid được 1.0 còn flat 0.0; ở q11 flat và hybrid 1.0 trong khi graph/wiki 0.5.
2. Recall không bảo đảm accuracy: q11 wiki và graph đều có gold-page recall 100%, nhưng điểm answer chỉ 0.5; tìm đúng trang vẫn có thể bỏ sót hoặc trình bày sai mâu thuẫn trong câu trả lời.
3. Với giá local 0 USD/1M token, không thể tính hòa vốn tiền. Theo tổng token/query, wiki dùng 1,424 so với flat 1,180; graph dùng 2,700 so với flat 1,180. Cả hai đều không tiết kiệm tổng token mỗi câu hỏi, nên không có điểm hòa vốn theo tổng token; kết luận theo USD cần giá input/output thật của provider.
4. Đối chiếu độc lập các câu q01, q02, q03, q05, q08 với expected và nội dung trang nguồn: 5/5 câu trả lời flat nêu đúng các ý chính mà judge chấm. Đây là lượt rà hỗ trợ bằng công cụ; người nộp nên tự đọc lại 5 câu trước khi nộp. Judge dùng cùng model `lab-gemma3:4b-ctx8192` với generator nên có thể thiên lệch theo cách diễn đạt/kiến thức của model.

Bootstrap paired trên điểm 25 câu (1,000 lần lấy mẫu lại, seed 17): chênh lệch accuracy `hybrid − flat` là 0 điểm %, CI 95% [−8, 10]; `graph − flat` là −6 điểm %, [−18, 6]; `wiki − flat` là −12 điểm %, [−24, 2]; `agentic − flat` là −4 điểm %, [−16, 8]. Cả bốn khoảng đều chứa 0, nên mẫu 25 câu này chưa cho bằng chứng rõ về khác biệt accuracy so với flat.

Giới hạn: 25 câu, một bộ corpus giả lập và một lần chạy benchmark; giá token đặt 0/0 để phản ánh model local, không phải giá API thương mại. Judge dùng cùng model với generator. Log benchmark lưu số vòng agentic nhưng không lưu trace hành động, nên một số mục trace không thể tái dựng sau lần chạy.

## 8. Khuyến nghị

> Với bộ tài liệu SDK công ty, hybrid là lựa chọn phù hợp khi ưu tiên recall và câu hỏi ghép nhiều thành phần: trong run này hybrid đạt 96% accuracy, recall 98%, và 100% trên `cross_component`; flat cũng đạt 96% accuracy nhưng recall 93%. Đổi lại hybrid dùng trung bình 2,698 input tokens mỗi câu so với 1,065 của flat, nên cần benchmark với giá model và tải truy vấn thực tế trước khi triển khai. Nếu chi phí/độ đơn giản quan trọng hơn truy hồi quan hệ, flat là baseline hợp lý cho corpus này.

Bonus: global summaries đạt 1.0 trên cả hai câu aggregation (q07, q21), đáp ứng điều kiện +5. Hybrid tăng 12.5 điểm phần trăm so với flat trên nhóm `multi_hop + cross_component + conflict` (8 câu), thấp hơn ngưỡng 15 điểm nên bonus “graph thắng có lý do” chưa đạt.
