# 智慧路口評估系統 v1.0 技術設計（DESIGN.md）

> **專案名稱**：智慧路口評估系統：兩段式左轉待轉區的 AI 規則審查代理人（國立中興大學資訊工程學系碩士班期末專題）  
> **GitHub Repository**：`https://github.com/ryanlin19960221/traffic`  
> **正式公開 Demo Site（Render）**：`https://smart-intersection-traffic.onrender.com/`  
> **實作對照基準**：Commit `a31bbb8`（核心程式零修改，詳見 `FINAL_ACCEPTANCE.md` SHA-256 核對）  
> **補充研究文件**：[Related Work 與 4×5 SWOT](docs/RELATED_WORK_AND_SWOT.md) · [Deep Research（5 思維 / 3 爭論 / 10 問題）](docs/DEEP_RESEARCH.md) · [實驗驗證報告](docs/EXPERIMENT_VALIDATION.md)

---

## 1. 問題與工作流

機車待轉區容量不足會造成緩衝區停等與直行動線交疊。分析由待轉區幾何、號誌停等區間和軌跡重建開始，再查找可能適用的法規與設計手冊。影片觀測適合用來選取後續複核片段及比較候選方案，定位為「輔助交通工程師初評與縮小人工複核範圍」，而非取代現場勘查或自動執法。

---

## 2. 八模組系統架構（①–⑧）與資料流

```mermaid
flowchart TD
    M1["① User / Application Scenario<br/>交通工程初評需求（實景 MP4 / 合成軌跡）"] --> M2["② Input / Data Acquisition<br/>OpenCV 解碼、固定鏡頭檢核、SHA-256 快取"]
    M2 --> M3["③ Vision Detection & Tracking<br/>YOLO11n (+YOLO11s NMS) + ByteTrack ID"]
    M2 --> M4["④ Spatial Calibration & ROI Analysis<br/>ORB 固定鏡位比對 / 白線四邊形 / box_scale 或 Homography"]
    M3 --> M5["⑤ Capacity, Overflow & Conflict Analytics<br/>容量 C、低速停等、OI、確認溢流、TTC、PET、偏距、box_usage"]
    M4 --> M5
    S["合成帶時相軌跡 (simulation.py)"] --> M5
    M5 --> M7["⑦ Rule-based Reasoning & Recommendation<br/>確定性規則 recommendations() + 選配本機 Ollama 草稿"]
    KB["data/legal.json (5 筆台灣官方來源)"] --> M6["⑥ Domain Knowledge Retrieval<br/>字元 1–3 gram 向量 + FAISS 相似度檢索"]
    M6 --> M7
    M7 --> M8["⑧ Dashboard, Evidence & Human Verification<br/>Streamlit 時序/鳥瞰/指標/H.264 回放 + MD/CSV/JSON 匯出"]
    M5 --> M8
```

### 各編號模組輸入、輸出與設計目的

| 模組 | 名稱 | 輸入（Input） | 輸出（Output） | 設計目的與模組關聯 |
|---|---|---|---|---|
| **①** | User / Application Scenario | 工程師評估需求、內建臺南實景或本機上傳 MP4、選填停等時段 | 選取之來源影片與分析設定 | 承接台灣路口待轉區初評情境，觸發 ② 與 ④。 |
| **②** | Input / Data Acquisition | MP4 檔案（或後端 RTSP URL）、SQLite 雜湊快取 | 原始影格序列、時間戳序列、固定鏡頭布林旗標 | 確保影片解碼與時間戳遞增；若鏡頭移動則停用固定 ROI。 |
| **③** | Vision Detection & Tracking | 單一 BGR 影格、`yolo11n.pt`（選配 `yolo11s.pt`） | `(track_id, kind, conf, xyxy)` 偵測追蹤清單 | 辨識四類機動車（機/汽/公/貨車，不含行人）並以 ByteTrack 維持跨影格 ID。 |
| **④** | Spatial Calibration & ROI Analysis | 首幀影像、多幀中位數背景、光流路徑、使用者畫布點選 | `box` / `buffer` / `lane` / `centerline` 多邊形與投影矩陣或 `box_scale` | 定位待轉區與相鄰車道並建立地面參考座標；連結 ③ 與 ⑤。 |
| **⑤** | Capacity, Overflow & Conflict Analytics | 投影後地面軌跡、ROI `Site`、停等時相區間 | `summary`（$C$, $OI$, 確認溢流, $P85$, TTC, PET, 偏距）、`frames`、`events`、`box_usage` | 分離量化容量壓力與替代安全衝突，輸出結構化證據給 ⑦ 與 ⑧。 |
| **⑥** | Domain Knowledge Retrieval | 查詢關鍵字、`data/legal.json`（5 筆官方來源） | 相關法規條目與官方原文 URL（`distance < 1.93`） | 以離線字元 1–3 gram + FAISS 索引提供可追溯法源給 ⑦ 與法規頁籤。 |
| **⑦** | Rule-based Reasoning & Recommendation | ⑤ 產出之 `summary` / `box_usage`、⑥ 檢索條目 | 分級候選方案清單（必附來源 ID）、選配 Ollama 待核對草稿 | 以確定性規則排除不適用方案（如溢流禁撤框），資料不足時輸出保守提示。 |
| **⑧** | Dashboard, Evidence & Human Verification | ⑤ 結構化結果、⑦ 評估建議、H.264 回放影片 | 互動圖表、標註回放 MP4、`assessment.md`、CSV、JSON | 以 session-only 呈現完整證據鏈，交由工程人員人工複核拍板。 |

---

## 3. Implementation Mapping（程式碼逐一對照表）

| Module ID | Module | Python File | Class / Function | Input | Output | Evidence |
|---|---|---|---|---|---|---|
| ① | User / Application Scenario | `app.py` | `main()`, `video_panel()` | 使用者互動事件、上傳/內建 MP4 | `st.session_state.mp4_workspace` | `tests/test_system.py::test_streamlit_mp4_only` |
| ② | Input / Data Acquisition | `intersection/video.py`, `intersection/storage.py` | `open_capture()`, `preview()`, `waiting_windows()`, `Runs.detections()` | 影片路徑 / bytes、時相設定 | `cv2.VideoCapture`、首幀 RGB、快取紀錄 | `test_mp4_preview_and_invalid_input`, `test_cached_detections_require_identical_video` |
| ③ | Vision Detection & Tracking | `intersection/video.py` | `VehicleTracker.__init__()`, `VehicleTracker.detect()`, `analyze_video()` | BGR 影格、YOLO11 權重 | `(tid, kind, conf, xyxy)` 與 `records` | `test_duplicate_vehicle_boxes_and_unassigned_detections`, EXP05 |
| ④ | Spatial Calibration & ROI Analysis | `intersection/roi_detection.py`, `intersection/geometry.py`, `app.py` | `sample_road()`, `registered_scene()`, `find_boxes()`, `waiting_boxes()`, `edit_regions()`, `Site`, `box_scale()`, `project()` | RGB 影格、畫布點選、控制點 | ROI 多邊形、單應矩陣 $H$ / `box_scale`、面積與容量 $C$ | `test_homography_and_capacity`, `test_one_metre_width_is_independent_of_order_and_image_size`, `test_two_registered_waiting_boxes_in_same_frame` |
| ⑤ | Capacity, Overflow & Conflict Analytics | `intersection/analysis.py`, `intersection/usage.py`, `intersection/simulation.py` | `Analysis.step()`, `Analysis.velocity()`, `ttc()`, `Analysis.update_pet()`, `Analysis.result()`, `box_usage()`, `run_simulation()` | 地面座標 `Vehicle` 清單、停等旗標 `waiting` | `summary`, `frames`, `events`, `tracks`, `box_usage` | `test_time_to_collision`, `test_pet_observed_departure`, `test_pet_detection_loss_is_not_departure`, `test_dwell_and_unknown_phase`, `test_simulation_order_and_conflicts`, EXP01–EXP03 |
| ⑥ | Domain Knowledge Retrieval | `intersection/legal.py`, `data/legal.json` | `terms()`, `CharacterEmbeddings`, `index()`, `retrieve()` | 查詢字串、5 筆官方 JSON 語料 | 符合 `distance < 1.93` 之法規 Metadata 清單 | `test_database_exports_and_retrieval`, EXP04 |
| ⑦ | Rule-based Reasoning & Recommendation | `intersection/legal.py` | `recommendations()`, `result_advice()`, `make_assessment()`, `local_llm()` | `summary`, `box_usage`, `metric_box`, 選配 Ollama 模型名 | 分級建議清單（含 `stage`, `text`, `sources`）與來源陣列 | `test_distinct_boxes_and_crossing_advice`, `test_overflow_prevents_removal_review`, EXP04 |
| ⑧ | Dashboard, Evidence & Human Verification | `app.py`, `intersection/replay.py`, `intersection/storage.py` | `results_panel()`, `bev_chart()`, `straight_lanes()`, `write_replay()`, `csv_bytes()`, `report_markdown()`, `Runs` | `result`, `assessment`, `records` | H.264 回放 MP4、Plotly 圖表、MD/CSV/JSON 下載 | `test_replay_preserves_detection_frames_and_timestamps`, `test_results_only_in_current_session` |

---

## 4. 系統處理流程圖與具行號核心偽代碼

```mermaid
flowchart TD
    Start([開始：載入 MP4 或合成軌跡]) --> CamCheck{固定鏡頭檢核<br/>背景光流位移 <= 2 px?}
    CamCheck -- 否（移動鏡頭） --> TrackOnly[停用固定 ROI，僅執行全畫面追蹤]
    CamCheck -- 是（固定鏡頭） --> ROI[ORB 鏡位比對 / 白線偵測 + 畫布確認 ROI 與尺度]
    ROI --> LoopStart{尚有未讀影格且<br/>t < 秒數上限?}
    LoopStart -- 是（Loop） --> Detect[YOLO11n/s + ByteTrack 取得 ID 與車種]
    Detect --> GapCheck{異常檢查：dt > 0.6 s<br/>或時間戳非遞增?}
    GapCheck -- 非遞增 --> Err([例外處理：拋出 ValueError])
    GapCheck -- dt > 0.6 s --> Reset[清除速度、停等計時、departures 與 active_ttc]
    GapCheck -- 正常連續 --> Metrics[更新速度、格內 Bt、格外低速停等候選 Ut、OI、Ft、TTC、PET]
    Reset --> Metrics
    Metrics --> LoopStart
    LoopStart -- 否（結束迴圈） --> Aggregate[彙整 summary、box_usage 與 H.264 標註回放]
    Aggregate --> Agent[FAISS 檢索 data/legal.json + recommendations 規則推理]
    Agent --> InfoCheck{資訊不足或<br/>無有效停等時相?}
    InfoCheck -- 是 --> Conservative[OI 標「無法判定」，輸出保守建議「保留現有動線」]
    InfoCheck -- 否 --> Tiered[輸出分級候選方案（附來源 ID）與選配 Ollama 草稿]
    Conservative --> Human[Human Verification：工程師觀看回放、核對現場與下載報告]
    Tiered --> Human
    TrackOnly --> Human
```

### 核心偽代碼（Numbered Pseudocode）

```text
01  載入來源、ROI 標定資料、參考尺度與選填停等區間 waiting_windows
02  若為固定鏡頭且具標定點，建立單應矩陣 H（UI 介面採待轉格短邊 1 m 比例換算）
03  將待轉區 (box)、緩衝區 (buffer)、車道 (lane) 與中心線投影至地面座標
04  計算待轉區面積 A 與參考容量 C = floor(A / bike_area + 1e-10)
05  初始化 YOLO11n（若有 YOLO11s 則併入 NMS）與獨立 ByteTrack 追蹤器
06  for 每個時間遞增影格 (t, frame_t) do
07      偵測 car / motorcycle / bus / truck 並由 ByteTrack 指派追蹤 ID
08      if 相鄰影格間隔 dt > 0.6 s (max_gap) then 重置速度、停等計時與衝突歷史
09      取各車邊界框底邊中點投影至地面 (x, y)，以 0.15–0.65 s 滑動窗估算速度 v
10      統計待轉格內機車數 Bt；計算飽和率 100 * Bt / C
11      在有效停等時相 W 內，對緩衝區且不在格內、||v|| < 2 km/h 持續 >= 0.5 s 之機車計為 Ut
12      更新寬鬆代理指標 Pt = 1[Bt > C or Ut > 0] 與嚴格確認溢流 Ft = 1[t∈W and Bt >= C and Ut > 0]
13      計算外側車道汽/公/貨車至中心線最短距離之影格平均偏距
14      if Ft == 1 then 計算車道車輛與 Ut 之圓形接觸 TTC (r=1.3/1.7 m)，記錄 < 1.5 s 並合併最小值
15      以 1 m 網格追蹤同 ID 可觀測離開（不含 ID 消失）與異車種進入，合併 0 < PET < 1.5 s 最小值
16  end for
17  計算 OI = 100 * sum(Pt for t∈W) / |W|（|W|=0 則為 None）、P85 與固定鏡位 box_usage
18  以 1–3 字元 n-gram + FAISS 檢索 data/legal.json (distance < 1.93)
19  執行 recommendations() 產出附官方來源 ID 建議；若資訊不足則輸出保守提示
20  編碼 H.264 標註回放並於 Streamlit 呈現圖表、報表與下載，交由工程師人工複核
```

---

## 5. 公式查核與勘誤對照（實際程式碼 vs. 早期 NotebookLM 圖示）

> **重要勘誤聲明**：原 NotebookLM 自動生成的專案總覽圖左下角公式與本專案實際程式碼存在數處差異。以下一律以**經驗證之現行程式碼（`intersection/geometry.py`、`intersection/analysis.py`）為準**，並明確指出原圖誤植處，**絕不修改演算法去配合錯誤圖示**。

| 指標 | 實際程式碼公式與邏輯（Source of Truth） | 變數、單位與門檻 | 早期 NotebookLM 圖示差異勘誤 | 假設與限制 |
|---|---|---|---|---|
| **待轉區容量 $C$** | $C = \lfloor A / a + 10^{-10} \rfloor$（`geometry.py` L65） | $A$：待轉區投影面積 ($\text{m}^2$)；$a$：每車參考面積（預設 $1.2\text{ m}^2$） | 與圖示 $C = \lfloor A \div a \rfloor$ 一致 | 假設均勻空間配置，未計入長寬比與大型重機差異。 |
| **區內佔用 $N(t)$ / $B_t$** | $N(t) = \sum_i \mathbf{1}[\text{kind}_i=\text{moto} \land \mathbf{p}_i \in \text{box}]$（`analysis.py` L76） | $\mathbf{p}_i$：框底中點投影座標 ($\text{m}$) | 一致 | 邊界框抖動可能導致格線邊緣車輛反覆進出。 |
| **寬鬆代理溢流 $F(t)$ / $P_t$** | $P_t = \mathbf{1}[B_t > C \ \lor\ U_t > 0]$（`analysis.py` L90） | $U_t$：停等時相內、位於緩衝區且不在格內、$\|\mathbf{v}\|<2\text{ km/h}$ 持續 $\ge 0.5\text{ s}$ 之機車數 | 原圖僅寫 $N(t) > C$，漏列「$\lor\ U_t > 0$」條件 | 單一格內超載即觸發，不代表必有車停於格外。 |
| **嚴格確認溢流 $H(t)$ / $F_t$** | $F_t = \mathbf{1}[t \in W \ \land\ B_t \ge C \ \land\ U_t > 0]$（`analysis.py` L91） | $W$：有效停等時相影格集合；$\Delta t > 0.6\text{ s}$ 重置停等計時 | 原圖寫 $F(t) \land (v<2, \ge 0.5s)$，未區分格內條件為 $\ge C$（含等號） | 若格內未滿載但有車停格外，不計為確認溢流。 |
| **溢流指標 $OI$** | $\text{OI} = 100 \cdot \frac{\sum_{t \in W} P_t}{|W|}$（`analysis.py` L176） | 單位：`%`；$|W|=0$ 回傳 `None`（無法判定） | **原圖公式誤植**為 $\frac{1}{T}\sum \frac{\max(0, N(t)-C)}{C}$；實際程式為寬鬆條件 $P_t$ 之**影格比例** | 非均勻採樣（如公開 CCTV 跳幀）時不可直接解讀為時間比例。 |
| **碰撞時間 TTC** | 解 $\|\Delta \mathbf{p} + \Delta \mathbf{v}\,\tau\|^2 = r^2$ 之最小非負實根 $\tau$（`analysis.py` L20–L32） | $r=1.3\text{ m}$（小客車）、$1.7\text{ m}$（公車/貨車）；僅於 $F_t=1$ 時記錄 $\tau < 1.5\text{ s}$ | 原圖簡寫為 $d / \Delta v$，忽略向量內積判別式與圓形接觸半徑 $r$ | 相對等速假設，未納入加減速；非實測事故機率。 |
| **後進時間差 PET** | $\text{PET} = t_{\text{enter}} - t_{\text{exit}}$（`analysis.py` L117–L151） | $1\text{ m}\times 1\text{ m}$ 網格、異車種（機車 vs. 汽公貨）、$0 < \text{PET} < 1.5\text{ s}$；不限溢流時段 | 原圖誤寫順序為 $t_{\text{out}} - t_{\text{in}}$；實際為後車進入減前車**可觀測離開** | ID 消失不計離開（防漏偵誤報）；1 m 網格具離散誤差。 |
| **橫向偏離** | $d_t = \frac{1}{|L_t|}\sum_{v \in L_t} \text{dist}(\mathbf{p}_v, \text{centerline})$（`geometry.py` L78, `analysis.py` L93） | 單位：$\text{m}$，再跨影格取平均 `offset_m` | — | 不能單獨證明因溢流而避讓，須比對回放與基線。 |
| **BEV / Homography** | 核心：`cv2.findHomography(image, ground)`；UI：`box_scale` 短邊 $1\text{ m}$ 等比例縮放 | `m_per_px = 1.0 / shorter_opposite_edge_avg_px` | — | **實景介面使用假設尺度（1 m 短邊），未做 4 點實地透視矯正，絕不宣稱已取得精確實地公尺量測。** |

---

## 6. 檢索、工程建議與勘誤紀錄

LangChain 以中文字元 1–3 gram 向量建立 FAISS 索引（`intersection/legal.py`）。離線預設以量化結果與來源摘要選用確定性規則模板；Ollama 可選配接收量化結果及檢索證據，補充一份待複核草稿。資料庫內的法規條目優先於設計參考，保留官方原文網址，實務引用應核對最新版本與現場適用條件。

**法條勘誤**：早期提案文件曾把《道路交通標誌標線號誌設置規則》第 174、191 條用途標反。經核對全國法規資料庫原文，官方**第 174 條**為「車種專用車道標線」，**第 191 條**為「機慢車左（右）轉待轉區線」。[第 174 條](https://law.moj.gov.tw/LawClass/LawSingle.aspx?pcode=K0040014&flno=174) · [第 191 條](https://law.moj.gov.tw/LawClass/LawSingle.aspx?pcode=K0040014&flno=191)

---

## 7. 驗證摘要與系統限制

- **自動化測試與五項實驗（EXP01–EXP05）**：詳見 [實驗驗證報告](docs/EXPERIMENT_VALIDATION.md)。隔離 `.venv` 環境下 `pytest` **32/32 通過**；EXP01 驗證三情境 OI（0%/57%/71%）與容量敏感度（$a \in \{1.0, 1.2, 1.5\}\text{ m}^2$）；EXP02 完成 12 組受控行為消融（揭露 0.5 s vs. 3.0 s 取捨）；EXP03 11/11 公式與邊界通過；EXP04 驗證 FAISS（揭露中文 1-gram 領域外誤檢）與規則 100% 溯源；EXP05 重跑臺南長片並建置 `Tainan_Long_03` 與 `Tainan_Long_11` 小規模人工真值標註包（`experiments/human_gt_pack/`）。
- **核心限制**：（1）UI 介面採短邊 1 m 估計尺度，缺獨立實測地面控制點；（2）未偵測行人；（3）規則引擎尚未讀入路寬／車道數；（4）已完成 20 幀單幀盲測人工真值評估（`MAE=0.40`, `TP=0, FP=0, FN=8, TN=12`, `Precision=Recall=F1=0.00`；20/20 幀號誌相態為 `U`），量化證實單模型 `yolo11n.pt` 於 640×360 夜間廣角 CCTV 存在嚴重遠距漏偵，且單幀標註不可外推為跨影格追蹤或 TTC/PET 準確率；（5）已正式部署公開 Render Demo Site（`https://smart-intersection-traffic.onrender.com/`，`/_stcore/health` 驗證 `200 ok` 且已人工操作確認正常），並同步提供 10:17 YouTube 展示影片（`https://youtu.be/duuM3CSzVmc`）。
