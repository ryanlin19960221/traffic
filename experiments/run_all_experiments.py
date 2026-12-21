"""Reproducible Experiment & Human-GT Extraction Suite (EXP01-EXP05).

Does NOT modify any core repository code (app.py, intersection/*.py, tests/*.py).
Outputs raw JSON/CSV, summary CSV, publication PNG/PDF figures, and a lightweight
20-frame Human Ground-Truth annotation pack for Tainan_Long_03 & Tainan_Long_11.
"""

from __future__ import annotations

import csv
import json
import platform
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from importlib.metadata import version, PackageNotFoundError
from pathlib import Path
from urllib.request import urlopen

import cv2
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from intersection.analysis import Analysis, Vehicle, ttc
from intersection.geometry import Site, box_scale
from intersection.legal import CORPUS, make_assessment, retrieve
from intersection.roi_detection import registered_scene
from intersection.simulation import CONFIG as SIM_CONFIG, SCENARIOS, run_simulation
from intersection.video import analyze_video, preview

EXP_DIR = Path(__file__).resolve().parent
RAW_DIR = EXP_DIR / "raw_results"
FIG_DIR = EXP_DIR / "figures"
GT_DIR = EXP_DIR / "human_gt_pack"
GT_FRAMES_DIR = GT_DIR / "frames"
for d in (RAW_DIR, FIG_DIR, GT_DIR, GT_FRAMES_DIR):
    d.mkdir(parents=True, exist_ok=True)


def pkg_version(name: str) -> str:
    try:
        return version(name)
    except PackageNotFoundError:
        return "NOT_INSTALLED"


def collect_metadata() -> dict:
    git_commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    git_branch = subprocess.check_output(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=ROOT, text=True).strip()
    pkgs = [
        "streamlit", "plotly", "numpy", "pandas", "opencv-python", "shapely",
        "langchain-community", "faiss-cpu", "ultralytics", "lap", "av",
        "torch", "pytest", "matplotlib",
    ]
    return {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git_branch": git_branch,
        "git_commit": git_commit,
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "command": " ".join(sys.argv),
        "packages": {p: pkg_version(p) for p in pkgs},
    }


def run_exp01() -> dict:
    results = {}
    for name in SCENARIOS:
        res = run_simulation(name)
        s = res["summary"]
        results[name] = {
            "scenario": name,
            "capacity": s["capacity"],
            "peak_waiting_bikes": s["peak_waiting_bikes"],
            "oi_pct": round(s["oi_pct"], 2),
            "confirmed_overflow_frames": s["confirmed_overflow_frames"],
            "eligible_frames": s["eligible_frames"],
            "frames": s["frames"],
            "observed_s": round(s["observed_s"], 2),
            "ttc_events": s["ttc_events"],
            "pet_events": s["pet_events"],
            "offset_m": round(s["offset_m"], 4) if s["offset_m"] is not None else None,
        }
        pd.DataFrame(res["frames"]).to_csv(RAW_DIR / f"exp01_{name}_frames.csv", index=False, encoding="utf-8-sig")

    # Capacity sensitivity on Peak scenario (matching WaitingBox_IEEE_v2 Table II)
    sensitivity = []
    from math import exp
    inside, outside = SCENARIOS["尖峰"]
    box = [(x, y) for y in (0.55, 1.75) for x in (0.5, 1.5, 2.5)] + [(1.5, 1.15)]
    buffer = [(3.6, 0.65), (4.5, 1.65), (5.4, 0.65), (6.2, 1.65), (6.7, 0.65)]
    parking = box[:inside] + buffer[:outside]
    for bike_area in (1.0, 1.2, 1.5):
        cfg = dict(SIM_CONFIG, bike_area=bike_area)
        engine = Analysis(Site(cfg))
        for frame in range(450):
            t = frame / 10
            cycle = frame // 150
            local = (frame % 150) / 10
            vehicles = []
            for index, (x, y) in enumerate(parking):
                age = local - 0.38 * index
                if 0 <= age and local < 13:
                    moving = max(0, 1 - age) * 3 + max(0, local - 10) * 3
                    vehicles.append(Vehicle(100 * cycle + index, "motorcycle", x, y + moving))
            for index, start in enumerate((2.4, 5.7, 10.0)):
                age = local - start
                y = -8 + age * 5
                if 0 <= age <= 3.8:
                    drift = (0.48 if outside else 0.05) * exp(-((y - 1.8) / 2.5) ** 2)
                    vehicles.append(Vehicle(100 * cycle + 50 + index, "car" if index != 1 else "bus", 6.2 + drift, y))
            engine.step(t, vehicles, local < 10)
        s = engine.result("simulation", "尖峰", "合成固定週期")["summary"]
        sensitivity.append({
            "bike_area_m2": bike_area,
            "capacity": s["capacity"],
            "confirmed_overflow_frames": s["confirmed_overflow_frames"],
            "confirmed_rate_pct": round(100 * s["confirmed_overflow_frames"] / s["eligible_frames"], 2),
            "oi_pct": round(s["oi_pct"], 2),
            "eligible_frames": s["eligible_frames"],
        })

    out = {"scenarios": results, "peak_capacity_sensitivity": sensitivity}
    (RAW_DIR / "exp01_summary.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def run_exp02() -> dict:
    site = Site(SIM_CONFIG)
    box_bikes = [Vehicle(i + 1, "motorcycle", x, y)
                 for i, (x, y) in enumerate([(0.5, 0.55), (1.5, 0.55), (2.5, 0.55),
                                             (0.5, 1.75), (1.5, 1.75), (2.5, 1.75)])]
    ts = [round(i * 0.1, 2) for i in range(50)]

    def traj(fn):
        return [(t, *fn(t)) for t in ts]

    cases = [
        dict(id="P1_full_stop_5s", gt=True, dur=5.0, pts=traj(lambda t: (4.2, 1.2))),
        dict(id="P2_arrive_stop_4s", gt=True, dur=4.0, pts=traj(lambda t: (4.2, -3.8 + 5.0 * t) if t < 1.0 else (4.2, 1.2))),
        dict(id="P3_slow_creep_3.5s", gt=True, dur=3.5, pts=traj(lambda t: (4.2, 0.4 + 0.278 * (t - 0.5)) if 0.5 <= t <= 4.0 else ((4.2, -1.0 + 2.8 * t) if t < 0.5 else (4.2, 1.37 + 5.0 * (t - 4.0))))),
        dict(id="P4_brief_wait_1.5s", gt=True, dur=1.5, pts=traj(lambda t: (4.5, -2.0 + 2.13 * t) if t < 1.5 else ((4.5, 1.2) if t <= 3.0 else (4.5, 1.2 + 5.0 * (t - 3.0))))),
        dict(id="P5_short_wait_0.8s", gt=True, dur=0.8, pts=traj(lambda t: (4.8, -3.0 + 2.1 * t) if t < 2.0 else ((4.8, 1.2) if t <= 2.8 else (4.8, 1.2 + 5.0 * (t - 2.8))))),
        dict(id="P6_late_stop_0.4s", gt=True, dur=0.4, pts=traj(lambda t: (5.0, -4.0 + 1.13 * t) if t < 4.6 else (5.0, 1.2))),
        dict(id="N1_fast_pass_36kmh", gt=False, dur=0.0, pts=traj(lambda t: (4.5, -10.0 + 10.0 * t))),
        dict(id="N2_medium_pass_15kmh", gt=False, dur=0.0, pts=traj(lambda t: (4.5, -5.0 + 4.17 * t))),
        dict(id="N3_slow_roll_3kmh", gt=False, dur=0.0, pts=traj(lambda t: (4.5, -0.5 + 0.833 * t))),
        dict(id="N4_brief_yield_0.3s", gt=False, dur=0.0, pts=traj(lambda t: (4.5, -2.0 + 2.0 * t) if t < 1.6 else ((4.5, 1.2) if t <= 1.9 else (4.5, 1.2 + 5.0 * (t - 1.9))))),
        dict(id="N5_outside_buffer_stop", gt=False, dur=0.0, pts=traj(lambda t: (8.5, 1.2))),
        dict(id="N6_inside_box_only", gt=False, dur=0.0, pts=traj(lambda t: (1.5, 1.2))),
    ]

    methods = [
        ("Baseline_A_PositionOnly", "Baseline A: Position Only", None),
        ("Baseline_B_PosSpeed", "Baseline B: Position + Speed (<2 km/h)", 0.0),
        ("Proposed_PosSpeedDwell0.5s", "Proposed: Pos + Speed + Dwell (0.5 s)", 0.5),
        ("Sensitivity_Dwell3.0s", "Sensitivity: Pos + Speed + Dwell (3.0 s)", 3.0),
    ]
    summaries = []
    for mid, mlabel, dwell in methods:
        tp = fp = fn = tn = 0
        errs = []
        for c in cases:
            if dwell is None:
                det = [(not site.contains("box", (x, y))) and site.contains("buffer", (x, y)) for _, x, y in c["pts"]]
            else:
                eng = Analysis(site, dwell=dwell)
                det = []
                for t, x, y in c["pts"]:
                    eng.step(t, [*box_bikes, Vehicle(99, "motorcycle", x, y)], True)
                    det.append(bool(eng.frames[-1]["overflow"]))
            pred = any(det)
            errs.append(abs(sum(det) * 0.1 - c["dur"]))
            if c["gt"] and pred:
                tp += 1
            elif (not c["gt"]) and pred:
                fp += 1
            elif c["gt"] and (not pred):
                fn += 1
            else:
                tn += 1
        p = tp / (tp + fp) if (tp + fp) else 0.0
        r = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = 2 * p * r / (p + r) if (p + r) else 0.0
        fpr = fp / (fp + tn) if (fp + tn) else 0.0
        summaries.append(dict(method_id=mid, label=mlabel, tp=tp, fp=fp, fn=fn, tn=tn,
                              precision=round(p, 4), recall=round(r, 4), f1=round(f1, 4),
                              fpr=round(fpr, 4), duration_mae_s=round(float(np.mean(errs)), 3)))
    out = {"methods": summaries, "case_count": len(cases)}
    (RAW_DIR / "exp02_ablation.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def run_exp03() -> dict:
    site = Site(SIM_CONFIG)
    checks = []

    def add(cid, cat, desc, exp_s, act_s, ok):
        checks.append(dict(case_id=cid, category=cat, description=desc, expected=exp_s, actual=str(act_s), passed=bool(ok)))

    v1 = ttc((0, 0), (3, 0), (4.3, 0), (0, 0), radius=1.3)
    add("TTC-01", "TTC", "Car approaching (r=1.3m)", "1.0 s", round(v1, 6), abs(v1 - 1.0) < 1e-9)
    v2 = ttc((0, 0), (3, 0), (4.7, 0), (0, 0), radius=1.7)
    add("TTC-02", "TTC", "Bus/Truck approaching (r=1.7m)", "1.0 s", round(v2, 6), abs(v2 - 1.0) < 1e-9)
    add("TTC-03", "TTC", "Moving away", "None", ttc((0, 0), (-3, 0), (4.3, 0), (0, 0)), ttc((0, 0), (-3, 0), (4.3, 0), (0, 0)) is None)
    add("TTC-04", "TTC", "Lateral miss (3.0m > 1.3m)", "None", ttc((0, 0), (3, 0), (4.3, 3.0), (0, 0)), ttc((0, 0), (3, 0), (4.3, 3.0), (0, 0)) is None)
    add("TTC-05", "TTC", "Parallel equal velocity", "None", ttc((0, 0), (5, 0), (0, 2.0), (5, 0)), ttc((0, 0), (5, 0), (0, 2.0), (5, 0)) is None)
    add("TTC-06", "TTC", "Stationary separated", "None", ttc((0, 0), (0, 0), (3.0, 0), (0, 0)), ttc((0, 0), (0, 0), (3.0, 0), (0, 0)) is None)
    add("TTC-07", "TTC", "Overlapping contact", "0.0 s", ttc((0, 0), (0, 0), (0.5, 0), (0, 0)), ttc((0, 0), (0, 0), (0.5, 0), (0, 0)) == 0.0)

    e1 = Analysis(site)
    e1.step(0.0, [Vehicle(1, "motorcycle", 5.5, 0.5), Vehicle(2, "car", 5.5, -1.5)], False)
    e1.step(0.3, [Vehicle(1, "motorcycle", 5.5, 1.5), Vehicle(2, "car", 5.5, -0.5)], False)
    e1.step(0.6, [Vehicle(2, "car", 5.5, 0.5)], False)
    ev1 = e1.result("video_unvalidated", "test", "test")["events"]
    add("PET-01", "PET", "Observable departure (0.3s)", "1 event, 0.3 s", f"{len(ev1)} event, {round(ev1[0]['seconds'], 4)} s", len(ev1) == 1 and abs(ev1[0]["seconds"] - 0.3) < 1e-9)

    e2 = Analysis(site)
    e2.step(0.0, [Vehicle(1, "motorcycle", 5.5, 0.5), Vehicle(2, "car", 5.5, -1.5)], False)
    e2.step(0.3, [Vehicle(2, "car", 5.5, -0.5)], False)
    e2.step(0.6, [Vehicle(2, "car", 5.5, 0.5)], False)
    add("PET-02", "PET", "Track loss not departure", "0 events", f"{len(e2.events)} events", len(e2.events) == 0)

    e3 = Analysis(site)
    e3.step(0.0, [Vehicle(1, "motorcycle", 5.5, 0.5), Vehicle(2, "motorcycle", 5.5, -1.5)], False)
    e3.step(0.3, [Vehicle(1, "motorcycle", 5.5, 1.5), Vehicle(2, "motorcycle", 5.5, -0.5)], False)
    e3.step(0.6, [Vehicle(2, "motorcycle", 5.5, 0.5)], False)
    add("PET-03", "PET", "Same-class ignored", "0 events", f"{len(e3.events)} events", len(e3.events) == 0)

    e4 = Analysis(site, max_gap=0.6)
    e4.step(0.0, [Vehicle(1, "motorcycle", 5.5, 0.5), Vehicle(2, "car", 5.5, -1.5)], False)
    e4.step(0.3, [Vehicle(1, "motorcycle", 5.5, 1.5), Vehicle(2, "car", 5.5, -0.5)], False)
    e4.step(1.2, [Vehicle(2, "car", 5.5, 0.5)], False)
    raised = False
    try:
        e4.step(1.2, [], False)
    except ValueError:
        raised = True
    add("BND-01", "Boundary", "Gap >0.6s reset & non-monotonic ValueError", "0 events & ValueError", f"{len(e4.events)} events & raised={raised}", len(e4.events) == 0 and raised)

    out = dict(total=len(checks), passed=sum(c["passed"] for c in checks), checks=checks)
    (RAW_DIR / "exp03_conflict_validation.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def run_exp04() -> dict:
    corpus = json.loads(CORPUS.read_text(encoding="utf-8"))
    cids = {r["id"] for r in corpus}
    ollama_ok = False
    try:
        with urlopen("http://127.0.0.1:11434/api/tags", timeout=2) as resp:
            ollama_ok = len(json.loads(resp.read().decode("utf-8")).get("models", [])) > 0
    except Exception:
        ollama_ok = False

    queries = [
        ("Q1", "機慢車左轉待轉區線 溢流", "R191"),
        ("Q2", "車種專用車道標線 公車 機車", "R174"),
        ("Q3", "枕木紋行人穿越道線 行人庇護島", "R185"),
        ("Q4", "機車行駛及轉彎 兩段式左轉", "S99"),
        ("Q5", "都市人本交通規劃設計 車道瘦身 偏心左轉", "G1"),
        ("Q6_OOD", "zyxw987 量子力學料理食譜", None),
    ]
    q_res = []
    for qid, q, exp_id in queries:
        hits = retrieve(q, limit=4)
        top = hits[0]["id"] if hits else None
        q_res.append(dict(query_id=qid, query=q, expected=exp_id, actual=top,
                          returned=[h["id"] for h in hits], passed=(top == exp_id if exp_id else len(hits) == 0)))

    scenarios = [
        ("S1_overflow", dict(summary=dict(confirmed_overflow_frames=159, peak_waiting_bikes=12, capacity=6, ttc_events=9, pet_events=12),
                             box_usage=[dict(box="W1", entered=10, stopped=8, peak=6, motor_crossings=0)], metric_box="W1"),
         ["保留並調整", "降低交會衝突", "待轉框畫法"], ["檢討"]),
        ("S2_at_cap", dict(summary=dict(confirmed_overflow_frames=0, peak_waiting_bikes=6, capacity=6, ttc_events=0, pet_events=0)),
         ["保留容量", "待轉框畫法"], ["保留並調整", "檢討"]),
        ("S3_missing", dict(summary=dict(confirmed_overflow_frames=None, peak_waiting_bikes=None, capacity=6, ttc_events=None, pet_events=0)),
         ["保留現有動線"], ["保留並調整", "檢討"]),
        ("S4_multi_box", dict(summary=dict(confirmed_overflow_frames=0, peak_waiting_bikes=2, capacity=6, ttc_events=0, pet_events=0),
                              box_usage=[dict(box="W1", entered=5, stopped=3, peak=2, motor_crossings=3),
                                         dict(box="W2", entered=2, stopped=0, peak=0, motor_crossings=0),
                                         dict(box="W3", entered=0, stopped=0, peak=0, motor_crossings=0)]),
         ["移位", "保留", "檢討", "暫留", "待轉框畫法"], ["保留並調整"]),
        ("S5_conflict", dict(summary=dict(confirmed_overflow_frames=0, peak_waiting_bikes=3, capacity=6, ttc_events=0, pet_events=4)),
         ["降低交會衝突"], ["保留並調整"]),
    ]
    r_res = []
    for sid, payload, exp_st, forb_st in scenarios:
        a = make_assessment(payload)
        stages = [x["stage"] for x in a["recommendations"]]
        src_set = {s["id"] for s in a["sources"]}
        cited = [rid for x in a["recommendations"] for rid in x["sources"]]
        valid_cite = all(rid in cids and rid in src_set for rid in cited)
        r_res.append(dict(scenario_id=sid, stages=stages, cited=cited, valid_citations=valid_cite,
                          passed=all(s in stages for s in exp_st) and all(s not in stages for s in forb_st) and valid_cite))

    out = dict(corpus_count=len(corpus), ollama_available=ollama_ok,
               retrieval_passed=sum(x["passed"] for x in q_res), retrieval_total=len(q_res), retrieval=q_res,
               rules_passed=sum(x["passed"] for x in r_res), rules_total=len(r_res), rules=r_res)
    (RAW_DIR / "exp04_domain_agent.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def run_exp05_and_extract_gt() -> dict:
    specs = [
        ("Tainan_Long_03.mp4", "中山路與民族路二段／南桿"),
        ("Tainan_Long_06.mp4", "北門路一段與民族路二段口西桿(向東)-廣角"),
        ("Tainan_Long_11.mp4", "中山路與民族路二段／南桿（不同時段）"),
    ]
    weights = ROOT / "yolo11n.pt"
    videos_out = []
    gt_rows = []

    for fname, loc in specs:
        vpath = ROOT / fname
        cap = cv2.VideoCapture(str(vpath))
        w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        cap.release()
        first_rgb = preview(vpath, False)
        ref_boxes, _ = registered_scene(first_rgb, ROOT)
        scale = box_scale(ref_boxes[0]) if ref_boxes else None
        cfg = {"tracking_only": True, "fixed_camera": True, "waiting_boxes": ref_boxes, "roi_source": "reference" if ref_boxes else "none"}
        if scale:
            cfg["scale"] = scale
            cfg["box_scales"] = [box_scale(b) for b in ref_boxes]
        captured = []
        t0 = time.perf_counter()
        res = analyze_video(vpath, False, cfg, seconds=120, weights=str(weights), capture_records=captured)
        elapsed = time.perf_counter() - t0

        times = [t for t, _ in captured]
        dts = np.diff(times) if len(times) > 1 else np.array([])
        dur = float(times[-1] - times[0]) if len(times) > 1 else 0.0
        track_cls = {}
        for _, dets in captured:
            for tid, kind, _, _ in dets:
                if tid is not None:
                    track_cls.setdefault(tid, Counter())[kind] += 1
        ge2 = Counter(c.most_common(1)[0][0] for c in track_cls.values() if sum(c.values()) >= 2)

        videos_out.append(dict(
            video_file=fname, location=loc, resolution=f"{w}x{h}",
            decoded_frames=len(times), duration_s=round(dur, 2),
            effective_fps=round(len(times) / dur, 2) if dur > 0 else 0.0,
            max_interval_s=round(float(np.max(dts)), 3) if len(dts) else 0.0,
            intervals_gt_06s=int(np.sum(dts > 0.6)) if len(dts) else 0,
            intervals_gt_06s_pct=round(100 * float(np.sum(dts > 0.6)) / len(dts), 2) if len(dts) else 0.0,
            processing_time_s=round(elapsed, 2),
            processing_fps=round(len(times) / elapsed, 2) if elapsed > 0 else 0.0,
            unique_ids_ge2=sum(ge2.values()),
            class_ids_ge2=dict(ge2),
            straight_lanes=len(res.get("straight_lanes", [])),
            box_usage=res.get("box_usage", []),
        ))

        # Extract 10 evenly-spaced frames for Tainan_Long_03 and Tainan_Long_11 (total 20 frames for lightweight Human GT)
        if fname in ("Tainan_Long_03.mp4", "Tainan_Long_11.mp4") and ref_boxes:
            poly = np.int32(ref_boxes[0])
            sample_indices = np.linspace(10, len(captured) - 10, 10, dtype=int)
            cap = cv2.VideoCapture(str(vpath))
            for s_idx in sample_indices:
                cap.set(cv2.CAP_PROP_POS_FRAMES, int(s_idx))
                ok, bgr = cap.read()
                if not ok:
                    continue
                t_val, dets = captured[int(s_idx)]
                # Draw ONLY the reference waiting box W1 (NO YOLO boxes, to prevent annotator bias!)
                clean_roi = bgr.copy()
                cv2.polylines(clean_roi, [poly], True, (60, 230, 100), 2)
                cv2.putText(clean_roi, "W1", tuple(poly[0]), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (60, 230, 100), 2)
                img_name = f"{vpath.stem}_f{int(s_idx):03d}_t{t_val:.2f}s.jpg"
                cv2.imwrite(str(GT_FRAMES_DIR / img_name), clean_roi)

                # System prediction for later comparison (stored separately, NOT shown on image)
                sys_motos = [d for d in dets if d[1] == "motorcycle"]
                sys_in_box = sum(
                    1 for _, _, _, (l, _, r, b) in sys_motos
                    if cv2.pointPolygonTest(np.float32(poly), ((l + r) / 2, b), False) >= 0
                )
                gt_rows.append(dict(
                    sample_id=f"{vpath.stem}_f{int(s_idx):03d}",
                    video_file=fname,
                    frame_index=int(s_idx),
                    time_s=round(t_val, 3),
                    image_file=f"frames/{img_name}",
                    annotator_id="",
                    gt_waiting_phase="",
                    gt_in_box_motorcycles="",
                    gt_outside_waiting_motorcycles="",
                    gt_overflow_event="",
                    occlusion_or_note="",
                    sys_pred_total_motos_ref=len(sys_motos),
                    sys_pred_in_box_motos_ref=sys_in_box,
                ))
            cap.release()

    with (GT_DIR / "human_gt_template.csv").open("w", newline="", encoding="utf-8-sig") as f:
        cols = [
            "sample_id", "video_file", "frame_index", "time_s", "image_file",
            "annotator_id", "gt_waiting_phase", "gt_in_box_motorcycles",
            "gt_outside_waiting_motorcycles", "gt_overflow_event", "occlusion_or_note",
        ]
        writer = csv.DictWriter(f, fieldnames=cols)
        writer.writeheader()
        for r in gt_rows:
            writer.writerow({k: r[k] for k in cols})

    # Store system predictions separately so annotators remain blind!
    pd.DataFrame(gt_rows)[["sample_id", "video_file", "frame_index", "time_s", "sys_pred_total_motos_ref", "sys_pred_in_box_motos_ref"]].to_csv(
        RAW_DIR / "exp05_gt_pack_system_predictions_blind.csv", index=False, encoding="utf-8-sig"
    )

    out = {"videos": videos_out, "human_gt_samples_extracted": len(gt_rows)}
    (RAW_DIR / "exp05_real_videos.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def generate_paper_figures(exp01: dict, exp02: dict, exp05: dict) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams["font.sans-serif"] = ["DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False

    # Fig 1: EXP01 Scenarios + Capacity Sensitivity (English for IEEE Paper)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.2, 3.4))
    scens = ["Normal", "Peak", "Severe"]
    keys = ["正常", "尖峰", "嚴重溢流"]
    x = np.arange(3)
    oi = [exp01["scenarios"][k]["oi_pct"] for k in keys]
    h_rate = [100 * exp01["scenarios"][k]["confirmed_overflow_frames"] / 300 for k in keys]
    w = 0.34
    ax1.bar(x - w / 2, oi, width=w, color="#1f77b4", label="Broad OI (%)")
    ax1.bar(x + w / 2, h_rate, width=w, color="#d62728", label="Strict H-Rate (%)")
    ax1.set_xticks(x, scens)
    ax1.set_ylabel("Waiting Frame Share (%)")
    ax1.set_ylim(0, 88)
    ax1.set_title("(a) Broad OI vs. Strict H-Rate (C=6)")
    ax1.legend(fontsize=8)
    ax1.grid(axis="y", alpha=0.25)
    for i in range(3):
        ax1.text(x[i] - w / 2, oi[i] + 1.8, f"{oi[i]:.0f}%", ha="center", fontsize=8)
        ax1.text(x[i] + w / 2, h_rate[i] + 1.8, f"{h_rate[i]:.0f}%", ha="center", fontsize=8)

    # Panel b: EXP02 Controlled Ablation (Precision, Recall, F1, FPR)
    ml = ["Base A\n(Pos)", "Base B\n(Pos+Spd)", "Proposed\n(0.5 s)", "Sens.\n(3.0 s)"]
    xm = np.arange(4)
    f1s = [m["f1"] for m in exp02["methods"]]
    fprs = [m["fpr"] for m in exp02["methods"]]
    ax2.bar(xm - w / 2, f1s, width=w, color="#2ca02c", label="F1-Score")
    ax2.bar(xm + w / 2, fprs, width=w, color="#ff7f0e", label="False Positive Rate")
    ax2.set_xticks(xm, ml, fontsize=8.5)
    ax2.set_ylim(0, 1.12)
    ax2.set_ylabel("Ratio (0-1)")
    ax2.set_title("(b) Controlled Behavioral Ablation (12 Cases)")
    ax2.legend(fontsize=8)
    ax2.grid(axis="y", alpha=0.25)
    for i in range(4):
        ax2.text(xm[i] - w / 2, f1s[i] + 0.025, f"{f1s[i]:.2f}", ha="center", fontsize=8)
        ax2.text(xm[i] + w / 2, fprs[i] + 0.025, f"{fprs[i]:.2f}", ha="center", fontsize=8)

    fig.tight_layout()
    for dest in (FIG_DIR, ROOT / "paper" / "figures"):
        fig.savefig(dest / "fig_exp01_exp02.pdf", dpi=300, bbox_inches="tight")
        fig.savefig(dest / "fig_exp01_exp02.png", dpi=300, bbox_inches="tight")
    plt.close(fig)


def main():
    meta = collect_metadata()
    (RAW_DIR / "environment_metadata.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print("[1/5] EXP01 + Capacity Sensitivity...")
    e1 = run_exp01()
    print("[2/5] EXP02 Controlled Ablation...")
    e2 = run_exp02()
    print("[3/5] EXP03 Conflict & Boundary Validation...")
    e3 = run_exp03()
    print("[4/5] EXP04 FAISS & Rule Agent Validation...")
    e4 = run_exp04()
    print("[5/5] EXP05 Real Tainan Videos + 20-Frame Blind Human GT Pack...")
    e5 = run_exp05_and_extract_gt()
    generate_paper_figures(e1, e2, e5)
    print("ALL EXPERIMENTS AND HUMAN GT PACK COMPLETED.")


if __name__ == "__main__":
    main()
