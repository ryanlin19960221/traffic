# 智慧路口評估系統 v1.0（兩段式左轉待轉區的 AI 規則審查代理人）

Smart Intersection Evaluation AI · 國立中興大學資訊工程學系碩士班期末專題（第一組：林丞斌、吳奕霆）

以固定鏡頭或合成軌跡分析機車待轉區容量、空間溢流與外側車道衝突，並結合台灣現行交通法規知識庫（FAISS 檢索＋確定性規則推理）提供可追溯的工程初評證據。

## 正式 Demo Site 與專題展示影片

- **正式公開 Demo Site（Render 雲端部署）**：https://smart-intersection-traffic.onrender.com/
  - 驗證狀態：已驗證公開可存取（根路徑 `HTTP 200`、Streamlit `/_stcore/health` 回傳 `200 ok`，與 `origin/main` 14 個核心程式 SHA-256 100% 一致、通過 32/32 `pytest`），且**已由使用者於瀏覽器人工操作確認首頁、分析流程與結果呈現正常**（Render 免費方案閒置後首次開啟可能需約 30–60 秒冷啟動）。
- **10 分鐘專題報告與系統展示影片（YouTube）**：https://youtu.be/duuM3CSzVmc
  - 實測驗證（`yt-dlp`）：標題 `智慧路口評估 期末報告DEMO 10min`、片長 **`10:17`（617 秒，符合 >10 分鐘規範）**、狀態 `public`、上傳日期 `2026-12-20`。

## 專題核心文件導覽

- **技術設計與八模組架構 / Implementation Mapping / 公式勘誤**：[DESIGN.md](DESIGN.md)
- **IEEE Conference Paper（最新修訂版 v3）**：[paper/WaitingBox_IEEE_v3.pdf](paper/WaitingBox_IEEE_v3.pdf)（LaTeX 原始碼：[paper/WaitingBox_IEEE_v3.tex](paper/WaitingBox_IEEE_v3.tex)）
- **實驗驗證報告（EXP01–EXP05 & 32/32 自動化測試）**：[docs/EXPERIMENT_VALIDATION.md](docs/EXPERIMENT_VALIDATION.md)
- **Related Work 與 4×5 SWOT 文獻比較**：[docs/RELATED_WORK_AND_SWOT.md](docs/RELATED_WORK_AND_SWOT.md)
- **Deep Research（5 核心思維 / 3 專業爭論 / 10 深度問題）**：[docs/DEEP_RESEARCH.md](docs/DEEP_RESEARCH.md)
- **開發紀錄與 AI 協作日誌**：[docs/DEVELOPMENT_LOG.md](docs/DEVELOPMENT_LOG.md)
- **NotebookLM 重新分析來源索引**：[notebooklm_sources/NOTEBOOKLM_SOURCE_INDEX.md](notebooklm_sources/NOTEBOOKLM_SOURCE_INDEX.md)
- **最終缺口修補與總驗收報告**：[FINAL_ACCEPTANCE.md](FINAL_ACCEPTANCE.md)

## Windows 啟動與安裝

1. 解壓縮或複製本倉庫到可寫入的本機資料夾。安裝 64 位元 Python 3.11 與 Python Launcher。
2. 雙擊 `start.bat`。初次啟動會建立虛擬環境並安裝套件，需要網路。若瀏覽器未開啟，前往 `http://127.0.0.1:8501`。
3. 上傳路口 MP4 或選取內建臺南實景並設定分析範圍。完成分析後於「分析結果」頁籤檢視本次回放與報表（採 session-only，重新整理前請先下載檔案）。關閉命令視窗或按 Ctrl+C 可停止。
4. 啟用影片模式前先雙擊 `setup-video.bat`。首次載入 YOLO11n 會下載官方權重，或將已取得的官方 `yolo11n.pt` 放在專案根目錄。CPU 可執行，處理速度依電腦與片源而異。

如需手動啟動，請在專案目錄開啟 PowerShell：

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1
```

影片套件手動安裝使用 `-r requirements-video.txt`。若希望改用其他連接埠，加上 `--server.port 8502`。

## MP4 操作

1. 從選單直接選取約 90 秒的臺南實景，或上傳十字路口 MP4。系統比對固定鏡位的參考標註，陌生鏡位則以多影格背景的白色標線、框內筆畫與附近移動跡象提出多個待轉區候選。可直接分析，或在畫布補畫、移除個別待轉框。
2. 已驗證的影片會依內容比對並載入全段 YOLO 紀錄。其他影片上傳後自動追蹤前 10 秒，將車流支持的直行車道、編號與方向畫在原始首幀。按「開始影片分析」產生完整紀錄與回放。正式分析預設最多 120 秒，可自行調整。專案同時使用 YOLO11n 和 YOLO11s 合併偵測框，由 ByteTrack 指派 ID；缺少 YOLO11s 權重時使用 YOLO11n。影像斷續可能造成漏追或同車更換 ID。
3. 在「分析結果」回放或下載含辨識紀錄的 H.264 MP4。W 為待轉區編號，L 為推估直行車道編號，箭頭標示行進方向。追蹤 CSV 也標出每個影格的車輛所在區域。介面採 session-only 呈現本次分析結果，不自動寫入歷史列表。
4. 每個待轉格以較短的一組對邊平均像素長度代表 1 公尺，自動計算該格長度、面積與比例。軌跡使用選定基準格的比例；各車道尺寸使用最近待轉格的比例。斜視鏡頭的透視會影響換算值，故實景距離與速度屬估計量。有完整工程區域時自動啟用工程分析，停等時段選填。

## 法規檢索與下載

「法規檢索」可離線搜尋待轉區（第 191 條）、車種專用道（第 174 條）及行穿線（第 185 條）等。工程評估使用內建官方來源與確定性規則，毋須 API 金鑰。裝有 Ollama 且本機模型正在服務時，可選擇產生待複核的補充草稿。

下載完整 JSON、UTF-8 CSV（影格、事件、軌跡）與 Markdown 工程評估報告。報告與 JSON 會附資料來源、建議與引用，CSV 每列附資料模式。

## 讀取結果

| 標示 | 意義 |
|---|---|
| 模擬｜合成軌跡 | 固定生成的示範情境。可用於功能展示與回歸驗證。 |
| 影片分析｜未驗證 | 實際執行影片推論後的估計，尚缺獨立的校準、時間同步與人工真值。 |
| 真實路口實測 | 已完成 20 幀盲測人工真值評估（`experiments/human_gt_pack/`）：單模型 `yolo11n.pt` 在 640×360 夜間實景之框內計數 MAE=0.40、Presence Precision/Recall/F1=0.00（TP=0, FP=0, FN=8, TN=12），僅反映單幀框內佔用檢出下界，不代表跨影格追蹤或 TTC/PET 準確率。 |

## 測試與可重現實驗

```powershell
# 1. 安裝開發與測試套件並執行全部 32 項自動化測試
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt matplotlib
.\.venv\Scripts\python.exe -m pytest -v -p no:cacheprovider

# 2. 重新執行 EXP01–EXP05 並產出圖表與 20 幀盲測人工標註包
.\.venv\Scripts\python.exe experiments\run_all_experiments.py
```
