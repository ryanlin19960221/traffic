import csv
import hashlib
import io
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

LABELS = {"scaled_tracking":"車流追蹤｜比例已校準", "scaled_engineering":"工程分析｜比例已校準", "pixel_tracking": "影像追蹤｜未校準", "simulation": "模擬｜合成軌跡", "video_unvalidated": "影片分析｜未驗證"}

FIELD_LABELS = dict(area_m2="待轉區面積（m²）", capacity="估計容量（輛）", oi_pct="停等時相 OI（%）",
                    confirmed_overflow_frames="確認溢流影格", eligible_frames="停等時相影格",
                    frames="分析影格", p85_phase_oi_pct="停等時段 OI 的 P85（%）",
                    p85_buffer_share_pct="緩衝區機車占比 P85（%）",
                    peak_waiting_bikes="最大待轉累積量（輛）", observed_s="有效觀測時間（秒）",
                    ttc_events="TTC 事件", pet_events="PET 事件", ttc_per_hour="TTC 事件率（次／小時）",
                    lane_capacity_veh_h="時制模型車道容量（輛／小時）",
                    offset_m="平均車道中心線偏距（m）", unique_tracks="車種追蹤 ID 數")


def dump(result):
    return json.dumps(result, ensure_ascii=False, allow_nan=False)


class Runs:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS runs (
                id INTEGER PRIMARY KEY, created TEXT NOT NULL, mode TEXT NOT NULL,
                source TEXT NOT NULL, payload TEXT NOT NULL)""")

            db.execute("""CREATE TABLE IF NOT EXISTS verified_detections (
                digest TEXT PRIMARY KEY, records TEXT NOT NULL)""")

    def save_detections(self, video, records):
        digest = hashlib.sha256(video).hexdigest()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT OR REPLACE INTO verified_detections VALUES (?,?)", (digest,dump(records)))

    def detections(self, video):
        digest = hashlib.sha256(video).hexdigest()
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT records FROM verified_detections WHERE digest=?", (digest,)).fetchone()
        return json.loads(row[0]) if row else None

    def filenames(self):
        with closing(sqlite3.connect(self.path)) as db:
            return dict(db.execute("SELECT id,json_extract(payload,'$.filename') FROM runs ORDER BY id DESC LIMIT 100"))

    def save(self, result):
        created = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with closing(sqlite3.connect(self.path)) as db, db:
            return db.execute("INSERT INTO runs (created, mode, source, payload) VALUES (?, ?, ?, ?)",
                              (created, result["mode"], result["source"], dump(result))).lastrowid

    def list(self):
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute("SELECT id, created, mode, source FROM runs ORDER BY id DESC LIMIT 100").fetchall()

    def load(self, run_id):
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT payload FROM runs WHERE id=?", (run_id,)).fetchone()
        return json.loads(row[0]) if row else None


def csv_bytes(result, table):
    columns = {
        "frames": "time_s waiting box_bikes buffer_bikes saturation_pct oi_sample overflow lane_vehicles mean_offset_m",
        "events": "metric time_s seconds track_a track_b x_m y_m",
        "tracks": "time_s id kind x_m y_m",
    }[table].split()
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=["mode", *columns])
    writer.writeheader()
    for row in result[table]:
        writer.writerow(dict(mode=result["mode"], **row))
    return buffer.getvalue().encode("utf-8-sig")


def readable(value):
    if value is None:
        return "無法判定"
    if isinstance(value, float):
        return f"{value:.2f}"
    return str(value)


def report_markdown(result, assessment):
    lines = ["# 智慧路口工程評估", "", f"**{LABELS[result['mode']]}** · {result['source']}",
             f"\n時相資料　{result['phase_source']}",
             "\n指標均為系統估計。案場採用前應核對幾何、時制、標註與適用條文，並送工程專業審查。",
             "\n## 分析指標", ""]
    if scale := result.get("scale"):
        lines.append(f"待轉格寬度基準 1 m，影像比例 {scale['m_per_px']:.5f} m/px。")
    for field, value in result["summary"].items():
        lines.append(f"- {FIELD_LABELS[field]}　{readable(value)}")
    lines.extend(["", "TTC 與 PET 為替代安全指標。事件率為觀測時段換算，短樣本不可視為典型每小時水準。",
                  "", "## 改善建議", ""])
    for item in assessment["recommendations"]:
        lines.append(f"- {item['text']}")
    lines.extend(["", "## 來源", ""])
    for source in assessment["sources"]:
        lines.append(f"- [{source['id']}] [{source['title']}]({source['url']})　{source['type']}")
    return "\n".join(lines) + "\n"

