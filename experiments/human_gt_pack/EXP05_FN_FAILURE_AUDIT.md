# EXP05 8 幀 FN 失敗案例深度稽核報告（EXP05_FN_FAILURE_AUDIT.md）

- **稽核日期**：2026-12-21
- **稽核範圍**：`experiments/human_gt_pack/human_gt_completed.csv`（20 幀，標註者 `wu`）與系統盲測預測 `experiments/raw_results/exp05_gt_pack_system_predictions_blind.csv` 對比中之 **8 幀偽陰性（FN）**。
- **原始程式與標註零更動聲明**：本次稽核為唯讀診斷，未修改任何核心程式或人工標註答案；原始機器讀出檔案保留於 [exp05_fn_failure_audit.json](exp05_fn_failure_audit.json)。

---

## 1. 資料對齊與 ROI 一致性檢核

| 檢核項目 | 實測結果 | 說明 |
|---|---|---|
| `sample_id` / `video_file` / `frame_index` / `time_s`（CSV 內對齊） | **20 / 20 完全一致** | `time_s_max_abs_diff = 0.0` |
| W1 ROI 多邊形一致性 | **完全一致** | 人工標註盲測圖與系統 `cv2.pointPolygonTest` 皆使用同一組 `registered_scene()` 輸出之 `W1 = [[520,219],[579,208],[608,239],[540,253]]`。 |
| 盲測 JPG 與逐幀解碼對應檢查（VFR 尋址稽核） | **15/20 精確一致；5/20 具 1–3 幀 VFR 尋址微偏** | 因 `run_all_experiments.py` 擷取盲測圖時對 VFR H.264 使用 `cap.set(CAP_PROP_POS_FRAMES)`，導致 5 幀偏移（`Long_03`: f298→seq 299、f335→seq 336；`Long_11`: f293→290、f333→330、f374→371）。**經實際在正確逐幀索引重跑 `VehicleTracker`，該 5 幀之 `vt_in_w1` 依然全為 `0`**，確認對 `TP/FP/FN/TN` 結果**零影響**。 |

---

## 2. 評估指標與 Precision 分母為零說明

| 指標 | 數值 | 數學定義與備註 |
|---|---:|---|
| 混淆矩陣 (`TP / FP / FN / TN`) | `0 / 0 / 8 / 12` | 樣本總數 $N = 20$ |
| 框內機車計數 MAE | `0.4000` | $8 / 20 = 0.4000$ |
| Presence Accuracy | `60.0%` | $(TP + TN) / N = 12 / 20 = 0.6000$ |
| Presence Precision | **數學上未定義（$0/0$）**；程式回報 `0.0000` | 因系統正預測數 $TP + FP = 0$，分母為零於數學上未定義；`evaluate_human_gt.py` 採 `zero_division=0` 慣例回傳 `0.0`。 |
| Presence Recall | `0.0000` | $TP / (TP + FN) = 0 / 8 = 0.0000$ |
| Presence F1-Score | `0.0000` | 採 `zero_division=0` 回傳 `0.0`。 |

---

## 3. 逐幀失敗案例紀錄（8 幀 FN，`yolo11n.pt` 原始偵測 `conf >= 0.05`）

系統核心偵測器 `VehicleTracker.detect()`（`intersection/video.py`）僅保留 `CLASSES = {2: car, 3: motorcycle, 5: bus, 7: truck}`（**不含 `0: person`**），模型推論下限 `conf = 0.10`，並須經 ByteTrack（`new_track_thresh = 0.25`）指派追蹤或 `conf >= 0.25` 始輸出。

| Sample ID | 影片 / 實際逐幀索引 | 時間 (s) | 人工真值 (W1) | 系統預測 (W1) | YOLO11n 原始偵測（W1 內，`conf >= 0.05`） | 失敗成因分類 |
|---|---|---:|---:|---:|---|---|
| `Tainan_Long_03_f118` | `Long_03` / seq 118 | 30.750 | 1 | 0 | `person` (`conf=0.2929`, `bottom_in_w1=True`)；無 `motorcycle` | **類別誤判／僅檢出騎士 (`person`) 遭 `CLASSES` 排除** |
| `Tainan_Long_03_f154` | `Long_03` / seq 154 | 39.453 | 1 | 0 | `motorcycle` (`conf=0.0679`, `bottom_in_w1=True`)、`person` (`0.0639`) | **模型低信心度漏濾**（`< 0.10` 推論門檻） |
| `Tainan_Long_03_f190` | `Long_03` / seq 190 | 48.468 | 1 | 0 | `person` (`conf=0.0921`, `0.0663`)；無 `motorcycle` | **類別誤判／僅檢出騎士 (`person`) 遭 `CLASSES` 排除** |
| `Tainan_Long_03_f226` | `Long_03` / seq 226 | 57.890 | 1 | 0 | `motorcycle` (`conf=0.1120`, `bottom_in_w1=True`) | **模型低信心度漏濾**（`< 0.25` 且未入軌） |
| `Tainan_Long_03_f262` | `Long_03` / seq 262 | 68.375 | 1 | 0 | `motorcycle` (`conf=0.0592`, `bottom_in_w1=True`)、`person` (`0.0937`) | **模型低信心度漏濾**（`< 0.10` 推論門檻） |
| `Tainan_Long_03_f298` | `Long_03` / seq 299 (+1 VFR) | 78.468 | 1 | 0 | `person` (`conf=0.1133`, `0.0639`, `bottom_in_w1=True`)；無 `motorcycle` | **類別誤判／僅檢出騎士 (`person`) 遭 `CLASSES` 排除** |
| `Tainan_Long_03_f335` | `Long_03` / seq 336 (+1 VFR) | 87.531 | 1 | 0 | `person` (`conf=0.0707`, `bottom_in_w1=True`)；無 `motorcycle`（框外 2 輛） | **類別誤判／僅檢出騎士 (`person`) 遭 `CLASSES` 排除** |
| `Tainan_Long_11_f374` | `Long_11` / seq 371 (-3 VFR) | 87.656 | 1 | 0 | W1 內無任何 COCO 類別偵測（即使降至 `conf=0.05`） | **模型完全漏偵（具體環境成因標記 `UNRESOLVED`）** |

---

## 4. 失敗成因歸納結論
- **ROI 判定排除錯誤**：**0 / 8 幀**（所有於 W1 檢出之微弱 `motorcycle` 或 `person` 框底邊中點皆位於 W1 內，並非 ROI 座標誤判）。
- **資料對齊導致計分錯誤**：**0 / 8 幀**（5 幀存在 1–3 幀 VFR 尋址微偏，但已實測確認不影響任何一幀之 `TP/FP/FN/TN` 結果）。
- **實質模型與門檻成因**：
  1. **3 / 8 幀**：YOLO11n 雖檢出框內 `motorcycle`，但信心度僅 `0.0592–0.1120`，低於系統 `0.10 / 0.25` 門檻而遭濾除。
  2. **4 / 8 幀**：YOLO11n 於框內僅檢出 `person`（信心度 `0.0639–0.2929`）而未檢出 `motorcycle`，因系統僅追蹤四類機動車（排除 `person`）而未計入。
  3. **1 / 8 幀**（`Long_11_f374`）：即使降至 `conf=0.05` 仍無任何偵測輸出，因缺乏控制變因實驗（如固定解析度／照度對照），其具體光學或環境成因保守標記為 **`UNRESOLVED`**。
