"""Forensic audit of the 8 FN frames in EXP05 Human Ground Truth.

Read-only audit: does NOT modify core code or human_gt_completed.csv.
Inspects:
1. Exact alignment of sample_id, video_file, frame_index, time_s.
2. Exact W1 ROI polygon from registered_scene() used by the system.
3. Raw YOLO11n detections at conf=0.05 (all COCO classes & vehicle classes) and
   at system VehicleTracker default threshold, plus bottom-midpoint W1 containment.
"""

from pathlib import Path
import json
import cv2
import numpy as np
import pandas as pd
from shapely.geometry import Point, Polygon
from ultralytics import YOLO

import sys
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from intersection.roi_detection import registered_scene
from intersection.video import preview

PACK_DIR = Path(__file__).resolve().parent
GT_FILE = PACK_DIR / "human_gt_completed.csv"
PRED_FILE = ROOT / "experiments" / "raw_results" / "exp05_gt_pack_system_predictions_blind.csv"
OUT_JSON = PACK_DIR / "exp05_fn_failure_audit.json"


def decode_video_frames(vpath: Path) -> list[tuple[int, float, np.ndarray]]:
    cap = cv2.VideoCapture(str(vpath))
    frames = []
    idx = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        t = float(cap.get(cv2.CAP_PROP_POS_MSEC)) / 1000.0
        frames.append((idx, t, frame))
        idx += 1
    cap.release()
    return frames


def main():
    gt = pd.read_csv(GT_FILE)
    pred = pd.read_csv(PRED_FILE)

    # 1. Alignment check across all 20 rows
    alignment = {
        "gt_rows": int(len(gt)),
        "pred_rows": int(len(pred)),
        "sample_id_exact_match": bool((gt["sample_id"] == pred["sample_id"]).all()),
        "video_file_exact_match": bool((gt["video_file"] == pred["video_file"]).all()),
        "frame_index_exact_match": bool((gt["frame_index"] == pred["frame_index"]).all()),
        "time_s_max_abs_diff": float(np.max(np.abs(gt["time_s"] - pred["time_s"]))),
    }

    merged = gt.merge(pred, on=["sample_id", "video_file", "frame_index", "time_s"], how="inner")
    fn_rows = merged[(merged["gt_in_box_motorcycles"] > 0) & (merged["sys_pred_in_box_motos_ref"] == 0)]

    model = YOLO(str(ROOT / "yolo11n.pt"))
    video_cache = {}
    roi_info = {}
    fn_records = []

    for _, row in fn_rows.iterrows():
        vname = row["video_file"]
        fidx = int(row["frame_index"])
        if vname not in video_cache:
            vpath = ROOT / vname
            first_rgb = preview(vpath, False)
            ref_boxes, _ = registered_scene(first_rgb, ROOT)
            roi_info[vname] = {
                "num_ref_boxes": len(ref_boxes),
                "w1_polygon_px": [[round(float(x), 1), round(float(y), 1)] for x, y in ref_boxes[0]] if ref_boxes else [],
            }
            video_cache[vname] = (decode_video_frames(vpath), ref_boxes)

        frames_list, ref_boxes = video_cache[vname]
        w1_poly = Polygon(ref_boxes[0]) if ref_boxes else None
        # Check saved blind JPG vs decoded frame
        saved_jpg = PACK_DIR / row["image_file"]
        img_saved = cv2.imread(str(saved_jpg))
        dec_idx, dec_t, img_dec = frames_list[fidx]
        frame_pixel_mae = float(np.mean(np.abs(img_saved.astype(float) - img_dec.astype(float))))

        # Run raw YOLO11n at very low conf=0.05 to inspect ALL detections (any class)
        res_low = model.predict(img_dec, conf=0.05, verbose=False)[0]
        raw_dets = []
        any_det_in_w1 = []
        any_moto_in_w1 = []
        any_moto_frame = []

        for box in res_low.boxes:
            cls_id = int(box.cls[0])
            cls_name = model.names[cls_id]
            conf = round(float(box.conf[0]), 4)
            x1, y1, x2, y2 = [round(float(v), 1) for v in box.xyxy[0].tolist()]
            cx, by = (x1 + x2) / 2.0, y2
            in_w1_bottom = bool(w1_poly.contains(Point(cx, by))) if w1_poly else False
            # Also check bbox IoU / intersection with W1 polygon
            bpoly = Polygon([(x1, y1), (x2, y1), (x2, y2), (x1, y2)])
            inter_area = float(w1_poly.intersection(bpoly).area) if w1_poly else 0.0
            det_rec = dict(
                cls_id=cls_id, cls_name=cls_name, conf=conf,
                xyxy=[x1, y1, x2, y2], bottom_mid=[round(cx, 1), round(by, 1)],
                bottom_in_w1=in_w1_bottom, bbox_intersects_w1=(inter_area > 0),
                w1_inter_px2=round(inter_area, 1),
            )
            raw_dets.append(det_rec)
            if in_w1_bottom or inter_area > 0:
                any_det_in_w1.append(det_rec)
            if cls_name == "motorcycle":
                any_moto_frame.append(det_rec)
                if in_w1_bottom or inter_area > 0:
                    any_moto_in_w1.append(det_rec)

        # Classify failure cause conservatively
        if any_moto_in_w1:
            max_conf = max(d["conf"] for d in any_moto_in_w1)
            any_bottom_in = any(d["bottom_in_w1"] for d in any_moto_in_w1)
            if not any_bottom_in:
                cause = "ROI_EXCLUSION_OR_BOTTOM_POINT_OUTSIDE"
            elif max_conf < 0.25:
                cause = "LOW_CONFIDENCE_BELOW_THRESHOLD"
            else:
                cause = "TRACKER_OR_POSTPROCESS_EXCLUSION"
        elif any_det_in_w1:
            cause = "MISCLASSIFIED_OR_NON_MOTORCYCLE_IN_W1"
        else:
            cause = "MODEL_MISS_NO_DETECTION_IN_W1_EVEN_AT_CONF_0.05"

        fn_records.append(dict(
            sample_id=row["sample_id"],
            video_file=vname,
            frame_index=fidx,
            csv_time_s=float(row["time_s"]),
            decoded_time_s=round(dec_t, 3),
            time_diff_s=round(abs(float(row["time_s"]) - dec_t), 4),
            saved_jpg_vs_decoded_mae=round(frame_pixel_mae, 2),
            gt_in_box_motorcycles=int(row["gt_in_box_motorcycles"]),
            sys_pred_total_motos_ref=int(row["sys_pred_total_motos_ref"]),
            sys_pred_in_box_motos_ref=int(row["sys_pred_in_box_motos_ref"]),
            raw_yolo_total_dets_conf005=len(raw_dets),
            raw_yolo_motos_in_frame_conf005=any_moto_frame,
            raw_yolo_any_class_touching_w1_conf005=any_det_in_w1,
            diagnosed_cause=cause,
        ))

    out = dict(alignment=alignment, roi_info=roi_info, fn_count=len(fn_records), fn_cases=fn_records)
    OUT_JSON.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
