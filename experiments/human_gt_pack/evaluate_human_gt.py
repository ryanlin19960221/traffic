"""Evaluate completed Human Ground Truth against blind system predictions.

Computes frame/event-level Precision, Recall, F1 (in-box occupancy presence)
and in-box motorcycle count MAE. Does NOT fabricate mAP or MOTA without
bounding-box / track-ID ground truth.
"""

from pathlib import Path
import json
import numpy as np
import pandas as pd

DIR = Path(__file__).resolve().parent
GT_FILE = DIR / "human_gt_completed.csv"
PRED_FILE = DIR.parent / "raw_results" / "exp05_gt_pack_system_predictions_blind.csv"


def main():
    if not GT_FILE.is_file():
        print(f"[BLOCKED] Missing completed human annotations: {GT_FILE}")
        print("Please annotate human_gt_template.csv and save as human_gt_completed.csv.")
        return
    gt = pd.read_csv(GT_FILE)
    pred = pd.read_csv(PRED_FILE)
    merged = gt.merge(pred, on=["sample_id", "video_file", "frame_index", "time_s"], how="inner")
    valid = merged.dropna(subset=["gt_in_box_motorcycles"])
    if valid.empty:
        print("[BLOCKED] No filled gt_in_box_motorcycles rows found.")
        return

    y_true_cnt = valid["gt_in_box_motorcycles"].astype(float).to_numpy()
    y_pred_cnt = valid["sys_pred_in_box_motos_ref"].astype(float).to_numpy()
    mae = float(np.mean(np.abs(y_true_cnt - y_pred_cnt)))

    y_true_occ = y_true_cnt > 0
    y_pred_occ = y_pred_cnt > 0
    tp = int(np.sum(y_true_occ & y_pred_occ))
    fp = int(np.sum((~y_true_occ) & y_pred_occ))
    fn = int(np.sum(y_true_occ & (~y_pred_occ)))
    tn = int(np.sum((~y_true_occ) & (~y_pred_occ)))
    p = tp / (tp + fp) if (tp + fp) else 0.0
    r = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * p * r / (p + r) if (p + r) else 0.0

    report = dict(
        evaluated_frames=int(len(valid)),
        in_box_count_mae=round(mae, 4),
        in_box_presence_tp=tp, in_box_presence_fp=fp, in_box_presence_fn=fn, in_box_presence_tn=tn,
        in_box_presence_precision=round(p, 4),
        in_box_presence_recall=round(r, 4),
        in_box_presence_f1=round(f1, 4),
        note="Frame-level occupancy & count evaluation only (no bbox/track-ID GT -> mAP/MOTA not reported).",
    )
    (DIR / "human_gt_evaluation_result.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
