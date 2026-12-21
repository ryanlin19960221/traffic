# EXP05 小規模人工真值標註說明（`Tainan_Long_03` & `Tainan_Long_11`，20 幀盲測包）

本標註包專為建立**獨立人工真值（Human Ground Truth）**設計，嚴格禁止將 YOLO 或任何 AI 輸出當作人工真值。

## 1. 抽樣設計與盲測原則
- **來源影片**：`Tainan_Long_03.mp4`（90.12 s, 345 幀）與 `Tainan_Long_11.mp4`（90.02 s, 384 幀），皆為臺南中山路與民族路二段／南桿公開路況影像。
- **抽樣方法**：每段影片扣除首尾 10 幀後採**等間距系統抽樣 10 幀**，合計 **20 幀**（位於 `frames/`）。
- **嚴格盲測**：影格中僅繪製參考待轉區綠框 `W1`，**完全不顯示任何 YOLO 偵測框、信心度或追蹤 ID**。系統預測結果另存於 `../raw_results/exp05_gt_pack_system_predictions_blind.csv`。

## 2. 兩種簡易標註操作方式（任選其一，約 3–5 分鐘）
- **方式 A（推薦，圖文並茂）**：雙擊開啟本資料夾之 `blind_annotator.html`，逐張檢視 20 張圖片並填寫欄位，完成後按「匯出 `human_gt_completed.csv`」並存回本資料夾。
- **方式 B（Excel / CSV）**：直接開啟 `human_gt_template.csv`，對照 `frames/` 圖片填寫後另存為 `human_gt_completed.csv`（UTF-8）。

## 3. 欄位定義（逐欄說明）
1. `annotator_id`：標註員代號（如 `wu`、`lin`），不可留白。
2. `gt_waiting_phase`：依路口車流與號誌狀況判斷該影格是否屬待轉停等時段（`1`=是、`0`=否、`U`=單幀無法判讀）。
3. `gt_in_box_motorcycles`：綠框 `W1` 內部（輪胎接地點在框內或框線上）可見機車數（非負整數：`0, 1, 2, ...`）。
4. `gt_outside_waiting_motorcycles`：緊鄰 `W1` 外部緩衝區、目視疑似停等之機車數（非負整數）。
5. `gt_overflow_event`：該影格是否認定發生待轉區溢流（`1`=是、`0`=否）。
6. `occlusion_or_note`：夜間眩光、低解析度模糊、公車遮蔽等備註（選填）。

## 4. 評估範圍與嚴格限制（重要！）
填寫完成並存為 `human_gt_completed.csv` 後，執行：
```powershell
.\.venv\Scripts\python.exe experiments\human_gt_pack\evaluate_human_gt.py
```
- **僅計算與單幀標註相符之指標**：待轉區內「是否有機車（Occupancy Presence）」之 **Precision、Recall、F1-Score**，以及框內機車計數 **MAE**。
- **嚴格禁止過度宣稱**：單張離散抽樣影格**無法驗證**停等持續時間（`dwell >= 0.5 s`）、跨影格追蹤指標（MOTA / IDF1）、邊界框精準度（mAP）或 TTC / PET 衝突準確率。
