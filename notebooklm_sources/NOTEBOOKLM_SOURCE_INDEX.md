# NOTEBOOKLM_SOURCE_INDEX — NotebookLM 重新分析凍結版匯入來源索引（Submission Freeze）

> **使用目的**：供組員將以下已同步、無矛盾之最新專案資料直接匯入 NotebookLM，重新生成最新版「專案解析（DIC3）＋ Infographic」資訊圖表。  
> **重要說明**：本次任務依規定**不自行生成新版 DIC3 報告或資訊圖表**；所有純文字檔皆以 **UTF-8** 編碼輸出，並移除舊版 `WaitingBox_IEEE_v2.pdf` 等過期檔案，避免新舊版本互相干擾。

---

## 建議匯入順序與來源對照表（共 12 項）

| 匯入順序 | 本資料夾來源檔名（或連結） | 原始檔路徑 | 來源用途 | 對應教師要求 | 對應原始解析圖缺口 |
|---:|---|---|---|---|---|
| **01** | `01_README.txt` | `README.md` | 專題總覽、正式 Render Demo Site、YouTube Demo（10:17）與安裝測試指令 | GitHub with Demo Site + Final Video | 補齊正式 Demo Site 網址、YouTube 連結與文件導覽 |
| **02** | `02_DESIGN.txt` | `DESIGN.md` | 八模組架構 ①–⑧、Implementation Mapping、流程圖、行號偽代碼、**公式勘誤表** | DESIGN.md + System Architecture | 補齊模組編號、`.py` 實作對照並修正原圖 OI/TTC/PET 公式誤植 |
| **03** | `03_WaitingBox_IEEE_v3.pdf` | `paper/WaitingBox_IEEE_v3.pdf` | 最新實機編譯之 5 頁 IEEE Conference Paper（含 A2Z Intro G–L、4×5 SWOT、EXP01–05） | Conference Style Draft (A–Z) | 補齊 A2Z Intro G/I/J/L、SWOT、Simulation Baseline Comparison |
| **04** | `04_RELATED_WORK_AND_SWOT.txt` | `docs/RELATED_WORK_AND_SWOT.md` | 16 筆已查證研究文獻（50% AI + 50% Domain）、Article Summary Table、完整 4×5 SWOT 與 16 vs 17 對帳 | Related Work (M–O) + 4×5 SWOT | 補齊 4×5 SWOT（含已核實之 Wen 2005 與張瓊文等 2008） |
| **05** | `05_DEEP_RESEARCH.txt` | `docs/DEEP_RESEARCH.md` | 完整 5 核心思維模式、3 專業爭論、10 深度理解問題 | Deep Research | 補齊原圖標示「尚缺」之完整 Deep Research |
| **06** | `06_EXPERIMENT_VALIDATION.txt` | `docs/EXPERIMENT_VALIDATION.md` | 32/32 `pytest` 與 EXP01–EXP05 完整驗證（含 Baseline 消融與已完成之 20 幀人工盲測評估） | Experiments (Q–V) + Human GT | 補齊 Baseline 量化比較與 20 幀獨立人工真值實測 |
| **07** | `07_期末專題提案作業規範.pdf` | `第一組.../參考資料/期末專題提案作業規範.pdf` | 教師原始評分與繳交規範基準 | 評分基準對照 | 讓 NotebookLM 依據官方標準重評 |
| **08** | `08_A2Z_outline_example.pdf` | `第一組.../參考資料/A2Z outline example (1).pdf` | 教師 2020 A–Z SOP 論文結構基準 | A–Z 結構檢核 | 讓 NotebookLM 逐項核對 A–Z 完成度 |
| **09** | `09_智慧路口評估系統_期末專題報告.pptx` | `第一組.../智慧路口評估系統_期末專題報告.pptx` | 現有已完成之期末專題簡報（>20 頁，依規定不修改） | Final PPT (>20 pages) | 保留現有簡報作為交付證據 |
| **10** | `10_YOUTUBE_DEMO_LINK.txt`（並於 NotebookLM 直接新增 `https://smart-intersection-traffic.onrender.com/` 與 `https://youtu.be/duuM3CSzVmc`） | Render Demo Site + YouTube 公開影片 | 正式公開 Render Demo Site 與 10:17（617 秒）專題報告影片 | Demo Site + Final Video (>10 min) | 補齊正式雲端 Demo Site 與 YouTube 影片證據 |
| **11** | `11_FINAL_ACCEPTANCE.txt` | `FINAL_ACCEPTANCE.md` | 21 項原始缺口修補前後總對照表、六項繳交成果狀態與未完成誠實揭露 | 總驗收與缺口追蹤 | 讓 NotebookLM 清楚區分 PASS 與仍為 PARTIAL 之項目 |
| **12** | `12_DEVELOPMENT_LOG.txt` | `docs/DEVELOPMENT_LOG.md` | 三層區分之開發紀錄（Original Logs 清單 / Development Summary / Git History） | 對話開發 Log 匯出 | 補齊真實可追溯開發紀錄並標註人工匯出待補項 |

---

## 匯入操作步驟
1. 在 NotebookLM 建立全新筆記本（或先移除舊筆記本中的 `WaitingBox_IEEE_v2.pdf` 與舊版 `README.md`/`DESIGN.md`）。
2. 依序上傳本資料夾內的 `01`–`12` 檔案，並透過「新增 YouTube 來源」加入 `https://youtu.be/duuM3CSzVmc`。
3. 複製本資料夾中的 `NOTEBOOKLM_PROJECT_ANALYSIS_PROMPT.txt` 貼入 NotebookLM 對話框，執行嚴格且誠實的重新驗收與資訊圖表規劃。
