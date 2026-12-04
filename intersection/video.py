import time
from pathlib import Path
from urllib.parse import urlsplit

import cv2
import numpy as np

from .analysis import Analysis, Vehicle, phase_at
from .geometry import Site

CLASSES = {2: "car", 3: "motorcycle", 5: "bus", 7: "truck"}


def open_capture(source, live):
    if live:
        url = urlsplit(source)
        if url.scheme not in ("rtsp", "rtsps") or not url.hostname:
            raise ValueError("請輸入有效的 RTSP URL")
        capture = cv2.VideoCapture(source, cv2.CAP_FFMPEG, [
            cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 5000, cv2.CAP_PROP_READ_TIMEOUT_MSEC, 5000])
    else:
        capture = cv2.VideoCapture(str(source))
    if not capture.isOpened():
        capture.release()
        raise ValueError("無法開啟影片或串流，請檢查編碼、位址或連線")
    return capture


def preview(source, live, config=None):
    capture = open_capture(source, live)
    try:
        ok, frame = capture.read()
        if not ok:
            raise ValueError("無法解碼第一個影格")
        if config:
            for name, color in (("box", (63, 211, 104)), ("buffer", (20, 188, 255)), ("lane", (255, 151, 74))):
                points = np.array(config[name], np.int32)
                cv2.polylines(frame, [points], True, color, 2)
                cv2.putText(frame, name, tuple(points[0]), cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2)
            for index, point in enumerate(config["image_points"]):
                cv2.circle(frame, tuple(map(int, point)), 6, (255, 255, 255), -1)
                cv2.putText(frame, str(index + 1), tuple(map(int, point)), cv2.FONT_HERSHEY_SIMPLEX, 0.65,
                            (0, 0, 0), 2)
        return cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    finally:
        capture.release()


def waiting_windows(config):
    windows = config.get("waiting_windows", [])
    previous = 0
    for start, end in windows:
        if not np.isfinite([start, end]).all() or not previous <= start < end:
            raise ValueError("時相起迄秒數須非負、遞增，且區間不得重疊")
        previous = end
    return windows


class VehicleTracker:
    """Merge complementary detections before assigning a single set of ByteTrack IDs."""
    def __init__(self, weights):
        from ultralytics import YOLO
        from ultralytics.trackers.byte_tracker import BYTETracker
        from ultralytics.utils import IterableSimpleNamespace, YAML, ROOT

        self.models = [YOLO(weights)]
        extra = Path(weights).with_name("yolo11s.pt")
        if Path(weights).name == "yolo11n.pt" and extra.is_file():
            self.models.append(YOLO(str(extra)))
        options = YAML.load(ROOT / "cfg/trackers/bytetrack.yaml")
        options.update(track_high_thresh=.22, new_track_thresh=.25, fuse_score=False)
        self.tracker = BYTETracker(args=IterableSimpleNamespace(**options))

    def detect(self, frame):
        from ultralytics.engine.results import Boxes

        predictions = [model.predict(frame, classes=list(CLASSES), conf=.10, verbose=False,
                                     imgsz=640)[0].boxes.data.cpu().numpy() for model in self.models]
        boxes = np.concatenate(predictions,axis=0)
        rectangles = boxes[:,:4].copy()
        rectangles[:,2:] -= rectangles[:,:2]
        keep = cv2.dnn.NMSBoxes(rectangles.tolist(),boxes[:,4].tolist(),.099,.55)
        selected = boxes[np.asarray(keep,dtype=int).reshape(-1)]
        tracks = self.tracker.update(Boxes(selected,frame.shape[:2]),frame)
        assigned = {int(track[-1]):int(track[4]) for track in tracks}
        return [(assigned.get(i),CLASSES[int(row[5])],float(row[4]),row[:4].tolist())
                for i,row in enumerate(selected) if i in assigned or row[4]>=.25]


def analyze_video(source, live, config, seconds, callback=None, weights="yolo11n.pt", replay_path=None, cached_records=None, capture_records=None):
    from .geometry import project

    pixel_only = config.get("tracking_only", False)
    site = None if pixel_only else Site(config, calibrated=True)
    observations, frame_times = [], []
    windows = waiting_windows(config)
    engine = None if pixel_only else Analysis(site)
    model = VehicleTracker(weights) if cached_records is None else None
    capture = open_capture(source, live)
    fps = capture.get(cv2.CAP_PROP_FPS)
    frame_count = capture.get(cv2.CAP_PROP_FRAME_COUNT)
    last = None
    index = 0
    start = time.monotonic()
    termination = "已達指定時長"
    timestamps = set()
    records = []
    waiting = config.get("waiting_boxes", [config["box"]] if "box" in config else [])
    waiting_polygons = [np.float32(box) for box in waiting]
    try:
        while not live or time.monotonic() - start < seconds:
            ok, frame = capture.read()
            if not ok:
                if live:
                    termination = "串流中斷或逾時"
                elif frame_count > 0 and index < frame_count - 1:
                    termination = "影片提前停止解碼"
                else:
                    termination = "影片結束"
                break
            pts = capture.get(cv2.CAP_PROP_POS_MSEC) / 1000
            if live:
                t = time.monotonic() - start
                timestamps.add("本機影格讀取時鐘")
            elif np.isfinite(pts) and pts >= 0 and (last is None or pts > last):
                t = pts
                timestamps.add("影片解碼時間戳")
            elif fps > 0 and np.isfinite(fps):
                t = index / fps if last is None else max(index / fps, last + 1 / fps)
                timestamps.add("FPS 回推")
            else:
                raise ValueError("無法取得可靠的影片時間戳")
            index += 1
            if t >= seconds:
                break
            if last is None:
                frame_for_lanes = frame.copy()
                frame_shape = frame.shape
                height, width = frame_shape[:2]
                for name in ("image_points", "box", "buffer", "lane", "centerline"):
                    if any(not (0 <= x < width and 0 <= y < height) for x, y in config.get(name, [])):
                        raise ValueError(f"{name} 有點位超出原始畫面 {width}×{height}")
            if cached_records is not None:
                if index > len(cached_records) or abs(cached_records[index-1][0]-t)>0.001:
                    raise ValueError("預覽影格與分析時間不相符，請重新上傳影片")
                detections = cached_records[index-1][1]
            else:
                detections = model.detect(frame)
            records.append((t,detections))
            vehicles = []
            for tid,kind,confidence,xyxy in detections:
                if tid is None:
                    continue
                left, _, right, bottom = xyxy
                if pixel_only:
                    x, y = (left + right) / 2, bottom
                    zones = [name for name in ("buffer","lane") if name in config and
                             cv2.pointPolygonTest(np.float32(config[name]), (x,y), False) >= 0]
                    zones.extend(f"W{i}" for i,polygon in enumerate(waiting_polygons,1)
                                 if cv2.pointPolygonTest(polygon,(x,y),False)>=0)
                    observations.append(dict(time_s=round(t,3), id=int(tid), kind=kind,
                                             x_px=round(x,1), y_px=round(y,1), zones=",".join(zones)))
                    continue
                try:
                    point = project(site.matrix, ((left + right) / 2, bottom))
                except ValueError:
                    continue
                vehicles.append(Vehicle(int(tid), kind, *point))
            if pixel_only:
                frame_times.append(t)
            else:
                engine.step(t, vehicles, phase_at(t, windows))
            last = t
            if callback and (index == 1 or index % 15 == 0):
                annotated = frame.copy()
                for tid,kind,confidence,xyxy in detections:
                    x1,y1,x2,y2 = map(round,xyxy)
                    cv2.rectangle(annotated,(x1,y1),(x2,y2),(20,220,250),2)
                    cv2.putText(annotated,f"{kind} #{tid}" if tid is not None else kind,(x1,max(14,y1-3)),0,.5,(20,220,250),1)
                for name, color in (("box", (63, 211, 104)), ("buffer", (20, 188, 255)), ("lane", (255, 151, 74))):
                    if name not in config:
                        continue
                    cv2.polylines(annotated, [np.array(config[name], np.int32)], True, color, 2)
                callback(t, cv2.cvtColor(annotated, cv2.COLOR_BGR2RGB))
        if not records:
            raise ValueError("指定區間內沒有可分析的影格")
        from .replay import straight_lanes, write_replay
        from .roi_detection import read_markings
        lanes = []
        if config.get("fixed_camera",True):
            lanes = straight_lanes(records, frame_shape, read_markings(cv2.cvtColor(frame_for_lanes,cv2.COLOR_BGR2RGB)))
        if not lanes and config.get("fixed_camera",True):
            lanes = config.get("preview_lanes",[])
        if capture_records is not None:
            capture_records.extend(records)
        if pixel_only:
            polygons = [np.float32(lane["polygon"]) for lane in lanes]
            for row in observations:
                point = (row["x_px"],row["y_px"])
                labels = [f"L{i}" for i,polygon in enumerate(polygons,1)
                          if cv2.pointPolygonTest(polygon,point,False)>=0]
                row["zones"] = ",".join(filter(None,[row["zones"],*labels]))
            output = dict(mode="pixel_tracking", source="MP4", tracks=observations, frames=len(frame_times),
                          regions={k:config[k] for k in ("box","buffer","lane") if k in config},
                          roi_source=config.get("roi_source"), metadata=dict(termination=termination))
        else:
            output = engine.result("video_unvalidated", "RTSP" if live else "MP4",
                                   "人工輸入停等時段" if windows else "未提供號誌時相",
                                   dict(duration_limit_s=seconds, calibration_fit_rmse_m=site.rmse_m,
                                        termination=termination, time_basis=sorted(timestamps),
                                        weights="YOLO11n + YOLO11s" if Path(weights).with_name("yolo11s.pt").exists() else Path(weights).stem, tracker="ByteTrack"))
        if scale := config.get("scale"):
            output["mode"] = "scaled_tracking" if pixel_only else "scaled_engineering"
            output["scale"] = scale
            output["box_scales"] = config["box_scales"]
            for lane in lanes:
                center = np.mean(lane["polygon"],axis=0)
                nearest = min(range(len(waiting)),key=lambda i: np.linalg.norm(center-np.mean(waiting[i],axis=0)))
                ratio = output["box_scales"][nearest]["m_per_px"]
                outline = np.asarray(lane["polygon"],dtype=float)
                sides = np.linalg.norm(np.roll(outline,-1,axis=0)-outline,axis=1)
                width,length = sorted(((sides[0]+sides[2])/2,(sides[1]+sides[3])/2))
                lane.update(scale_ref=f"W{nearest+1}",width_m=float(width*ratio),length_m=float(length*ratio))
            if pixel_only:
                ox,oy = scale["origin_px"]
                for row in observations:
                    row["x_m"] = round((row["x_px"]-ox)*scale["m_per_px"],4)
                    row["y_m"] = round((row["y_px"]-oy)*scale["m_per_px"],4)
        if config.get("fixed_camera", True):
            from .usage import box_usage
            output["box_usage"] = box_usage(records, waiting)
            if not pixel_only:
                output["metric_box"] = next((f"W{i}" for i, box in enumerate(waiting, 1)
                                             if np.array_equal(box, config.get("box"))), None)
        output.update(waiting_boxes=waiting,straight_lanes=lanes,turn_paint=config.get("turn_paint",[]))
        if replay_path is not None:
            write_replay(source,replay_path,records,waiting,lanes,fps,output["turn_paint"])
            output["replay"] = replay_path.name
        return output
    finally:
        capture.release()

