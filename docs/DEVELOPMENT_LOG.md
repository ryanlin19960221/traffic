# 開發紀錄與 AI 協作日誌（DEVELOPMENT_LOG.md）

> **學術誠信聲明**：本文件嚴格區分 **(1) 原始對話紀錄（Original Conversation Logs）**、**(2) 開發摘要（Development Summary）** 與 **(3) Git 實作歷史（Git History）**。所有摘要與記錄皆基於實際執行歷程，**絕不以摘要冒充原始對話，亦絕不虛構不存在的歷史對話**。

---

## 1. Original Conversation Logs（原始對話紀錄與匯出清單）

本系統開發橫跨多個對話工具與工作階段；受限於跨帳號與本機沙盒檔案結構，本倉庫僅記錄可定位之本機對話檔路徑與人工匯出清單，供組員於正式繳交時一併歸檔至 `docs/raw_chat_exports/`（或評審檢視）：

| 對話來源 | 涵蓋開發階段 | 取得 / 匯出狀態 | 檔案位置或人工匯出方式 |
|---|---|---|---|
| **Antigravity 本工作階段完整逐字紀錄** | Gap Remediation、EXP01–05 重跑、IEEE v3 編譯、Submission Freeze | 本機已存檔（未直接置入 Git，避免體積與個資外洩） | 本機原始檔：`C:\Users\dds85\.gemini\antigravity\brain\41e19ea0-284b-469f-b9fb-3cd7ae8deba7\.system_generated\logs\transcript.jsonl`（精簡版）與 `transcript_full.jsonl`（完整版）；繳交前請由組員確認去敏後匯出。 |
| **ChatGPT 分享連結（早期規劃與系統討論）** | 專題題目發想、Proposal 構思、初步系統與論文草稿 | 需組員手動匯出 | 由原分享連結 `https://chatgpt.com/share/6b228a18-11f4-83e8-b0b6-b8cbe892c7e0` 或 ChatGPT `Settings → Data Controls → Export data` 匯出原始 HTML/JSON。 |
| **早期 IDE / AI 程式實作對話** | `app.py`、`intersection/*.py`、`tests/*.py` 撰寫與除錯 | 需組員手動匯出 | 由負責程式實作之組員（林丞斌）自開發環境匯出 `v1.0` 與 `usage.py` 開發期間之原始對話紀錄。 |

> **嚴正說明**：以下第 2 節僅為便於閱讀之「開發摘要（Development Summary）」，**不可取代**上述原始對話檔作為教師「對話開發 Log 匯出」之唯一原始紀錄。

---

## 2. Development Summary（實作與缺口修補開發摘要）

### 案例 A：公式勘誤與核心程式零修改原則
- **原始需求**：修正原 NotebookLM 總覽圖中指出之缺口，同時確保核心程式不被任意修改。
- **AI 建議**：逐行比對原圖公式與 `intersection/analysis.py`、`geometry.py`，發現原圖將 OI 誤寫為 $\frac{1}{T}\sum\frac{\max(0, N(t)-C)}{C}$、TTC 簡寫為 $d/\Delta v$、PET 順序誤寫為 $t_{\text{out}}-t_{\text{in}}$。建議鎖定 14 個核心檔案 SHA-256 零修改，改於 `DESIGN.md` 與論文中建立公式勘誤對照表。
- **人工決策**：採用（遵守不修改核心演算法與門檻原則）。
- **驗證結果**：14 個核心檔案 SHA-256 前後 100% 一致；`pytest` 32/32 通過。

### 案例 B：補齊 A2Z 缺口、4×5 SWOT 與完整 Deep Research
- **原始需求**：補齊原檢核圖標示「尚缺」或「部分」之 Introduction G–L、4×5 SWOT、Deep Research（5 思維 / 3 爭論 / 10 問題）與八模組 Implementation Mapping。
- **AI 建議**：線上核實交通部公路局（`https://stat.thb.gov.tw/`）統計數據（2025 年 12 月 14,674,347 輛、2024 年 12 月 14,656,084 輛）、核實 `Wen (2005)`（溫仁億臺大碩論）與 `張瓊文等 (2008)`（《運輸計劃季刊》37 卷 3 期）完整書目，並納入 2025–2026 前沿文獻。
- **實際修改**：新增 `docs/RELATED_WORK_AND_SWOT.md`、`docs/DEEP_RESEARCH.md`，全面強化 `DESIGN.md` 與 `paper/WaitingBox_IEEE_v3.tex`。
- **驗證結果**：17 筆 BibTeX 全數查證且 100% 具真實來源；16 筆 Related Work 與 17 筆論文引用差異已明確對帳。

### 案例 C：隔離環境建置、EXP01–EXP05 重跑與真實缺陷發現
- **遇到的錯誤**：直接執行全域 Python `pytest` 時缺少 `shapely`、`langchain-community`、`faiss-cpu`、`lap`；且工作站未安裝 `xelatex` / `pdflatex`。
- **修正歷程**：
  1. 建立 Python 3.11 隔離 `.venv` 安裝 `requirements-dev.txt` 與 `matplotlib`，重跑 `pytest`（32 passed）。
  2. 安裝獨立可攜式 `Tectonic 0.17.0` 於 `%LOCALAPPDATA%\Programs\tectonic`（不污染專案目錄），實際編譯並逐頁檢查 5 頁 IEEE 雙欄 PDF。
  3. 撰寫 `experiments/run_all_experiments.py` 重跑 EXP01–EXP05，並自 `Tainan_Long_03` 與 `Tainan_Long_11` 系統抽樣 20 幀無 AI 框之盲測影格建立 `experiments/human_gt_pack/` 與離線盲測標註頁 `blind_annotator.html`。
- **發現與限制**：EXP02 誠實呈現 Proposed (0.5 s) F1=0.800 低於 Baseline B (0.909)；EXP04 發現中文 1-gram「量」領域外誤檢 `R185`（並明確區分 5/5 語料庫檢索命中不等於一般法規合規率）；EXP05 發現單模型 `yolo11n.pt` 在 640×360 廣角漏偵遠距機車。

### 案例 D：Submission Freeze 最終事實核對與 YouTube 實測
- **原始需求**：確認 YouTube 影片實際片長是否超過 10 分鐘、統一 EXP05 指標定義、標記作者英文拼寫待確認項目，並凍結 NotebookLM 匯入來源。
- **修正歷程**：
  1. 透過 `yt-dlp` 實測 `https://youtu.be/duuM3CSzVmc`，確認實際片長為 **617 秒（10:17，public）**，標題 `智慧路口評估 期末報告DEMO 10min`，符合 >10 分鐘要求。
  2. 統一 EXP05 指標欄位定義（`duration_s`、`decoded_frames`、`effective_fps`、`processing_fps`、`processing_time_s`），確保實驗報告、論文、README 與 DESIGN 完全一致。
  3. 凍結 `notebooklm_sources/`（12 份 UTF-8 乾淨來源＋嚴格防漂白提示詞 `NOTEBOOKLM_PROJECT_ANALYSIS_PROMPT.txt`）。
  4. 記錄先前 `feat/final-deliverables` 分支因 commit `5cae062` 含 161.57 MB 影片超逾 GitHub 100 MB 上限致推送遭拒之風險，留待使用者決定處理方式後再推送。

---

## 3. Git History（可查證之 Git 倉庫提交歷程）

以下透過 `git log --oneline --date=short` 實際查證自倉庫建立至基準分支 `feat/final-deliverables` 之完整提交記錄：

| Commit | 日期 | 作者 | 提交訊息 | 關鍵設計決策 |
|---|---|---|---|---|
| `b362b29` | 2026-12-03 | `ryanlin19960221` | `feat: upload SmartIntersection v1.0 evaluation system` | 建立 Streamlit + YOLO11 + ByteTrack + Shapely + FAISS 規則審查代理人核心架構與單元測試。 |
| `7323abd` | 2026-12-05 | `ryanlin19960221` | `feat: add waiting-box usage analysis and session-only results` | 新增 `intersection/usage.py`（框內停等 $\ge 2\text{ s}$ 與汽公貨車穿越偵測），將 UI 改為 session-only。 |
| `c49883a` | 2026-12-09 | `tim` | `第一版` | 整合臺南公開路況長短片與自動 ROI 偵測模組。 |
| `372f044` | 2026-12-09 | `ryanlin19960221` | `Merge pull request #1 from ryanlin19960221/feat/my-feature` | 合併第一版功能分支至主線。 |
| `09c251d` | 2026-12-16 | `ryanlin19960221` | `Add Render deployment configuration for Streamlit and YOLO` | 新增 `Dockerfile` 與 `render.yaml` 保留雲端容器部署設定（期末未實際部署 Render）。 |
| `f65afcd` | 2026-12-19 | `DDS85` | `feat: update Group 1 final deliverables (IEEE PDF, final PPTX, Demo MP4)` | 新增 `WaitingBox_IEEE_v2.pdf`、期末簡報與初版影片。 |
| `5cae062` | 2026-12-20 | `DDS85` | `feat: add 10-minute final project demo video` | 新增 161.57 MB 本機 10 分鐘 Demo 影片（逾 GitHub 100 MB 限制，已改以上傳 YouTube 公開連結替代）。 |
| `a31bbb8` | 2026-12-20 | `DDS85` | `docs: add 智慧路口 AI 評估專案總覽與缺口檢核.png` | 歸檔原始 NotebookLM 缺口檢核圖作為本次修補基準。 |
