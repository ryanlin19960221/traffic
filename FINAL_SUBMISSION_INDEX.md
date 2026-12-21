# FINAL_SUBMISSION_INDEX — 期末專題六項正式繳交成果總索引

- **專題名稱**：智慧路口評估系統：兩段式左轉待轉區的 AI 規則審查代理人
- **組別／組員**：第一組（林丞斌、吳奕霆）｜國立中興大學資訊工程學系碩士班
- **凍結日期**：2026-12-21

---

## 六項正式繳交成果對照表

| 項次 | 教師規定成果 | 正式交付位置 / 連結 | 目前狀態 | 備註與版本關係 |
|---:|---|---|---|---|
| **1** | **GitHub with Demo Site** | GitHub 正式發布分支：`https://github.com/ryanlin19960221/traffic/tree/release/final-submission`<br>Render Demo Site：`https://smart-intersection-traffic.onrender.com/` | `PASS` | Render 部署之核心程式碼與 `origin/main`（`09c251d`）及 `release/final-submission` 的 14 個核心檔案 SHA-256 **100% 一致**；已通過 `HTTP 200`、`/_stcore/health = ok`、32/32 `pytest` 與使用者人工操作確認正常。 |
| **2** | **Conference Style Draft** | [paper/WaitingBox_IEEE_v3.pdf](paper/WaitingBox_IEEE_v3.pdf)（LaTeX 原始碼：[paper/WaitingBox_IEEE_v3.tex](paper/WaitingBox_IEEE_v3.tex)、[paper/references.bib](paper/references.bib)） | `PASS` | 5 頁 IEEE 雙欄實機編譯版，作者已正式確認為 `Cheng-Pin Lin and Yi-Ting Wu`（LIN, CHENG-PIN），含 A–Z 結構、4×5 SWOT、EXP01–05、20 幀盲測人工真值＋8 幀 FN 深度稽核與 17 筆已查證文獻。 |
| **3** | **Video 10 min** | `https://youtu.be/duuM3CSzVmc` | `PASS` | `yt-dlp` 實測標題 `智慧路口評估 期末報告DEMO 10min`、片長 **`10:17`（617 秒）**、`public`。 |
| **4** | **PPT 20 pages** | [智慧路口評估系統_期末專題報告.pptx](第一組：基於%20YOLO%20區域感測與知識代理人之台灣路口機車待轉區溢流與車道空間配置評估系統/智慧路口評估系統_期末專題報告.pptx) | `PASS` | 原始 21 頁簡報，依規定保留原檔零修改。 |
| **5** | **Report（DIC3）＋ Infographic** | 凍結匯入來源：[notebooklm_sources/](notebooklm_sources/)（索引：[NOTEBOOKLM_SOURCE_INDEX.md](notebooklm_sources/NOTEBOOKLM_SOURCE_INDEX.md)、嚴格 Prompt：[NOTEBOOKLM_PROJECT_ANALYSIS_PROMPT.txt](notebooklm_sources/NOTEBOOKLM_PROJECT_ANALYSIS_PROMPT.txt)） | `PARTIAL`（待匯入 NotebookLM 生成） | 12 份 UTF-8 最新來源已同步（含 Render Demo 網址與 8 幀 FN 稽核結果），由組員自行匯入 NotebookLM 產出最新版 DIC3 資訊圖表。 |
| **6** | **對話開發 Log 匯出** | [docs/DEVELOPMENT_LOG.md](docs/DEVELOPMENT_LOG.md) | `PARTIAL`（待歸檔早期原始檔） | 嚴格區分 Original Conversation Logs 清單、Development Summary 與 Git History；本機 Antigravity 原始逐字紀錄路徑已列出，供組員去敏匯出。 |

---

## Render Demo Site 驗收紀錄（已通過）

- 正式網址：`https://smart-intersection-traffic.onrender.com/`
- 驗收狀態：已通過 `HTTP 200` 與 `/_stcore/health = 200 ok` 公開存取驗證，並已由使用者於瀏覽器實際操作確認首頁、分析流程與結果呈現皆正常運作。
