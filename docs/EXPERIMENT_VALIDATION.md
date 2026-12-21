# 實驗驗證報告（EXP01–EXP05 & 自動化測試，Task 05 完整版）

- **執行日期**：2026-12-20（Commit `a31bbb8`，核心程式 SHA-256 零改動）
- **隔離環境**：Python `3.11.0` (`.venv`), `ultralytics 8.4.250`, `torch 2.16.0`, `opencv-python 5.1.0.95`, `shapely 2.2.0`, `faiss-cpu 1.16.1`, `langchain-community 0.4.2`, `pytest 9.2.0`
- **一鍵重現指令**：
  ```powershell
  .\.venv\Scripts\python.exe -m pytest -v -p no:cacheprovider
  .\.venv\Scripts\python.exe experiments\run_all_experiments.py
  ```
- **原始結果與圖表**：`experiments/raw_results/`、`experiments/figures/fig_exp01_exp02.{pdf,png}`、`experiments/human_gt_pack/`

---

## 0. 自動化測試驗證（本次實測 vs. 歷史紀錄）

| 測試輪次 | 測試數量 | 結果 | 備註 |
|---|---:|---|---|
| 歷史紀錄（`verification-report.md`, Python 3.13.0） | 15 | 15 passed | 早期版本基準 |
| **本次實測（2026-12-20, `.venv` Python 3.11.0）** | **32** | **32 passed, 0 failed**（10.07 s） | 涵蓋 `tests/test_system.py`（29 案）與 `tests/test_usage.py`（3 案），含實際 FAISS、H.264 回放與 Streamlit UI 測試；1 則上游 `langchain-community` 棄用警告。 |

> **誠實聲明**：32/32 測試通過代表程式邏輯、公式與介面流程無錯誤，**不等於真實道路場域辨識準確率**。

---

## 1. EXP01 — Synthetic Scenario Evaluation（合成情境驗證與容量敏感度）
- **Dataset**：`intersection/simulation.py` 生成之正常（4+0）、尖峰（6+2）、嚴重溢流（7+5）三種合成情境（各 450 影格、10 Hz、44.9 s、300 停等影格、待轉區 $3.0 \times 2.4 = 7.2\text{ m}^2$、參考容量 $C=6$）。
- **Metrics**：最大待轉數、OI（%）、確認溢流影格（$H$）、TTC 事件、PET 事件、平均偏距、觀測時間。
- **Baseline & Comparison**：跨三種需求壓力梯度比較，並對尖峰情境進行每車參考面積敏感度比較（$a \in \{1.0, 1.2, 1.5\}\text{ m}^2$）。
- **Results**：

| 情境 | 容量 $C$ | 最大待轉數 | OI (%) | 確認溢流影格 ($H$) | TTC 事件 | PET 事件 | 觀測時間 (s) |
|---|---:|---:|---:|---:|---:|---:|---:|
| 正常 (4+0) | 6 | 4 | **0.0%** | 0 | 0 | 0 | 44.9 |
| 尖峰 (6+2) | 6 | 8 | **57.0%** | 171 | 0 | 0 | 44.9 |
| 嚴重溢流 (7+5) | 6 | 12 | **71.0%** | 159 | **9** | **12** | 44.9 |

| 尖峰情境面積假設 $a$ ($\text{m}^2$) | 推算容量 $C$ | 確認溢流影格 ($H$) | 嚴格溢流比例 ($H/300$) | 寬鬆 OI (%) |
|---:|---:|---:|---:|---:|
| 1.0 | 7 | 0 | 0.0% | 57.0% |
| 1.2（預設） | 6 | 171 | 57.0% | 57.0% |
| 1.5 | 4 | 171 | 57.0% | 57.0% |

- **Limitations**：合成軌跡不含遮蔽、偵測誤差與真實駕駛隨機性，僅用於規則與壓力梯度驗證。

---

## 2. EXP02 — Overflow Detection Ablation（溢流判定消融比較）
- **Dataset**：12 組獨立預設標籤之受控合成行為軌跡（各 5.0 s @ 10 Hz，6 組停等溢流正例 [0.4–5.0 s]、6 組非溢流負例 [36/15/3 km/h 路過、0.3 s 禮讓、區外停等、格內停等]）。
- **Metrics**：Precision、Recall、F1-Score、FP、FN、FPR、Duration MAE (s)。
- **Baseline & Comparison**：Baseline A（僅位置）vs. Baseline B（位置＋速度 `<2 km/h`）vs. Proposed（位置＋速度＋`dwell=0.5 s`）vs. Sensitivity（`dwell=3.0 s`）。
- **Results**：

| 方法 | TP | FP | FN | TN | Precision | Recall | F1 | FPR | Duration MAE (s) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Baseline A：僅位置 | 6 | 4 | 0 | 2 | 0.600 | 1.000 | 0.750 | 66.7% | 0.675 |
| **Baseline B：位置＋速度** | 5 | 0 | 1 | 6 | **1.000** | **0.833** | **0.909** | **0.0%** | **0.208** |
| Proposed：+停等 0.5 s（預設） | 4 | 0 | 2 | 6 | 1.000 | 0.667 | 0.800 | 0.0% | 0.408 |
| Sensitivity：+停等 3.0 s | 2 | 0 | 4 | 6 | 1.000 | 0.333 | 0.500 | 0.0% | 1.083 |

- **Trade-off 誠實解讀**：在此 12 組短時合成樣本中，**Proposed（F1=0.800）並非最高分**（Baseline B 以 0.909 最高），因為速度滑動窗（0.15–0.65 s）已能濾除路過與 0.3 s 禮讓，額外加上 0.5 s 停等門檻會導致 0.8 s 短暫停等漏判（FN+1）；而若設為 3.0 s 則 Recall 暴跌至 0.333。此結果呈現「抗短暫雜訊 vs. 判定延遲」之真實取捨。
- **Limitations**：屬合成行為消融，真實道路場域之最佳門檻仍待人工標註驗證。

---

## 3. EXP03 — TTC / PET Algorithm Validation（衝突公式與邊界驗證）
- **Dataset**：11 組可人工手算預期結果之受控測試案例。
- **Metrics**：公式解析值精確比對通過率（Pass / Fail）。
- **Results**：**11 / 11（100%）全數通過**，涵蓋小客車相向接近（$r=1.3\text{ m}$, 1.0 s）、公車/貨車相向接近（$r=1.7\text{ m}$, 1.0 s）、車輛遠離（None）、軌跡錯開（None）、平行等速（None）、分離靜止（None）、接觸重疊（0.0 s）、PET 異車種可觀測離開（0.3 s）、前車追蹤遺失（0 事件）、同車種忽略（0 事件），以及 $\Delta t > 0.6\text{ s}$ 歷史重置與非遞增時間戳拋出 `ValueError`。
- **Limitations**：僅驗證數學公式與邊界防呆正確性，不等於實景影像衝突辨識準確率。

---

## 4. EXP04 — Domain Knowledge Agent Evaluation（領域知識代理人驗證）
- **Dataset**：`data/legal.json`（5 筆台灣官方來源：`R191`, `R174`, `R185`, `S99`, `G1`）、6 組檢索查詢與 5 組結構化工程情境。
- **Metrics**：Top-1 檢索命中率、規則一致性通過率、法規引用有效與可追溯率。
- **Results**：
  - **FAISS 端到端檢索（5 筆語料庫範圍內檢驗）**：領域內 **5 / 5（100%）** 精準命中 Top-1（註：此為 5 筆內建語料之檢索正確率，**不可解讀為一般台灣交通法規合規率**）；領域外中文查詢「`zyxw987 量子力學料理食譜`」因 1-gram 單字「量」與 `R185` 摘要「應考量人行道的銜接」重疊，於門檻 $d < 1.93$ 下發生誤檢（總通過 5/6）。
  - **規則引擎與引用追溯**：**5 / 5（100%）** 通過（確認溢流禁止撤框檢討、達容量保留容量、資訊不足輸出保守建議「保留現有動線」、多框使用分流、純衝突引用 `G1`），引用有效率 **100%**。
  - **選配 Ollama 適用範圍**：實測本機 `127.0.0.1:11434` 未啟動 Ollama 模型，故未執行無知識 LLM 基線對照（絕不虛構對照數據）。
- **Limitations**：規則引擎尚未讀入路寬與車道數；1-gram 詞袋向量具領域外誤檢風險。

---

## 5. EXP05 — Real-World Intersection Case Study 與小規模人工真值包
- **Dataset**：臺南市交通局公開路況影像 `Tainan_Long_03.mp4`、`Tainan_Long_06.mp4`、`Tainan_Long_11.mp4`（各約 90 秒）。
- **Metrics（統一定義）**：
  - `影片長度 (duration_s)`：首末解碼影格時間差（秒）
  - `實際處理影格數 (decoded_frames)`：實際解碼並送入模型推論之總影格數
  - `有效抽樣幀率 (effective_fps)`：`decoded_frames / duration_s`（公開 CCTV 實測 3.78–4.27 FPS）
  - `本機 CPU 推論速率 (processing_fps)`：`decoded_frames / processing_time_s`（實測 49.1–68.8 FPS）
  - `總推論耗時 (processing_time_s)`：全段解碼＋推論實際牆鐘秒數（5.58–7.03 s）
- **Results（2026-12-20 單模型 `yolo11n.pt` + ByteTrack 本機 CPU 實測）**：

| 影片 | 解析度 | 影片長度 (s) | 實際處理影格 | 有效抽樣 FPS | 最大間隔 (s) | $>0.6\text{ s}$ 比例 | CPU 耗時 (s) / 推論 FPS | 總 ID / 機車 ID ($\ge 2$ 幀) | 參考待轉框使用 (`box_usage`) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| `Tainan_Long_03.mp4` | 640×360 | 90.12 | 345 | 3.83 | 0.766 | 1.74% (6) | 7.03 / 49.1 | 48 / **1** | entered=0, stopped=0 |
| `Tainan_Long_06.mp4` | 640×480 | 90.06 | 340 | 3.78 | 1.281 | 4.42% (15) | 5.79 / 58.7 | 61 / **14** | entered=2, stopped=2, peak=1 |
| `Tainan_Long_11.mp4` | 640×360 | 90.02 | 384 | 4.27 | 0.703 | 0.78% (3) | 5.58 / 68.8 | 50 / **4** | entered=0, motor_crossings=1 |

- **對照與失敗案例分析**：歷史雙模型合併紀錄（`臺南長影片驗證.md`，`yolo11n + yolo11s`）在 `Long_03` / `Long_11` 檢出 30 / 31 個機車 ID，而本次單模型 `yolo11n.pt` 僅檢出 1 / 4 個，明確揭露 640×360 廣角下輕量單模型對遠距機車嚴重漏偵；此外三片皆存在 $>0.6\text{ s}$ 跳幀，不宜直接視為連續軌跡真值。
- **20 幀實景盲測人工真值評估結果（已完成，`experiments/human_gt_pack/`）**：
  - **抽樣與完整性**：採等間距系統抽樣，自 `Tainan_Long_03.mp4`（夜間 640×360）與 `Tainan_Long_11.mp4`（640×360）各抽取 10 幀（共 **20 幀**）不含 AI 偵測框之盲測影格，由組員（`annotator_id = wu`）完成 **20 / 20 幀完整填寫（0 缺漏）**，保存於 [human_gt_completed.csv](../experiments/human_gt_pack/human_gt_completed.csv)，經 [evaluate_human_gt.py](../experiments/human_gt_pack/evaluate_human_gt.py) 自動產出 [human_gt_evaluation_result.json](../experiments/human_gt_pack/human_gt_evaluation_result.json)。
  - **不確定樣本與欄位分布**：
    - `gt_waiting_phase`：**20 / 20 幀皆標註為 `U`（不確定／無法判讀）**，因為公開路側 CCTV 鏡頭未涵蓋號誌燈頭，直接證實實景無外部號誌同步時無法計算時相限定 OI。
    - `gt_in_box_motorcycles`：共 **8 幀正例**（`Tainan_Long_03` 7 幀各 1 輛、`Tainan_Long_11` 第 374 幀 1 輛）與 **12 幀零車負例**；`gt_outside_waiting_motorcycles` 與 `gt_overflow_event` 於 20 幀皆為 `0`。
    - 遮蔽／環境備註：`Tainan_Long_03_f010` 記錄夜間低照度影像條件。
  - **量化評估指標（單模型 `yolo11n.pt` 盲測預測 vs. 人工真值）**：

| 評估指標 | 數值 | 說明 |
|---|---:|---|
| 評估樣本數 (`evaluated_frames`) | **20** | 100% 完整標註（`Long_03` 10 幀＋`Long_11` 10 幀） |
| 框內機車計數 MAE (`in_box_count_mae`) | **0.4000** | 20 幀共漏計 8 輛框內機車（$8/20 = 0.40$） |
| Presence Accuracy | **60.0%** | $(TP + TN) / N = 12 / 20 = 0.6000$ |
| 混淆矩陣 (`TP / FP / FN / TN`) | **0 / 0 / 8 / 12** | 零誤報（陰性特異度 12/12 = 100%），但 8 幀有車樣本全數漏偵 |
| Presence Precision | **數學未定義 ($0/0$)**；程式回報 `0.0000` | 因系統正預測數 $TP+FP=0$，分母為零；`evaluate_human_gt.py` 採 `zero_division=0` 慣例回報 `0.0` |
| Presence Recall | **0.0000** | $0 / 8 = 0.0000$ |
| Presence F1-Score | **0.0000** | 採 `zero_division=0` 慣例回報 `0.0` |

  - **8 幀 FN 深度失敗案例稽核（詳見 [EXP05_FN_FAILURE_AUDIT.md](../experiments/human_gt_pack/EXP05_FN_FAILURE_AUDIT.md)）**：
    1. **對齊與 ROI 核對**：20/20 筆 `sample_id`、`frame_index`、`time_s` 與 `W1` ROI 完全一致；**0 幀屬 ROI 判定排除錯誤**。另發現 5 幀因 VFR H.264 隨機尋址具 1–3 幀微偏，經在實際逐幀索引重跑 `VehicleTracker` 確認 `vt_in_w1` 全仍為 `0`，對最終評分**零影響**。
    2. **實質成因拆解（原始 `yolo11n.pt` `conf >= 0.05` 檢視）**：**3 幀**（`Long_03` f154/f226/f262）有框內 `motorcycle` 偵測但信心度僅 `0.0592–0.1120` 低於系統 `0.10/0.25` 門檻遭濾除；**4 幀**（`Long_03` f118/f190/f298/f335）於框內僅檢出 `person`（`conf=0.0639–0.2929`）而遭 `CLASSES` 排除；**1 幀**（`Long_11_f374`）於 `conf=0.05` 下仍無任何偵測輸出，其具體環境成因保守標記為 `UNRESOLVED`。
    3. **嚴格禁止過度解讀**：本組 20 幀為單張靜態影格標註，**僅能衡量單幀「待轉框內佔用有無」與「框內計數 MAE」**，**絕不可解讀為跨影格追蹤（MOTA/IDF1）、邊界框 mAP、停等持續時間，或 TTC/PET 衝突準確率**。
