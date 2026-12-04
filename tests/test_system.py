from intersection.roi_detection import reference_video
import json

import cv2
import numpy as np
import pytest

from intersection.analysis import Analysis, Vehicle, phase_at, ttc
from intersection.geometry import Site, project
from intersection.legal import make_assessment, retrieve
from intersection.simulation import CONFIG, SCENARIOS, run_simulation
from intersection.storage import Runs, csv_bytes, dump, report_markdown
from intersection.video import preview, waiting_windows


def test_homography_and_capacity():
    pixel = [[200, 300], [500, 300], [500, 540], [200, 540]]
    convert = lambda points: [[200 + 100*x, 300 + 100*y] for x, y in points]
    site = Site(dict({k: convert(v) for k, v in CONFIG.items() if k != "bike_area"},
                     image_points=pixel, ground_points=CONFIG["box"]), calibrated=True)
    assert project(site.matrix, [350, 420]) == pytest.approx((1.5, 1.2))
    assert site.capacity == 6
    assert site.rmse_m < 1e-6
    assert site.contains("box", project(site.matrix, pixel[0]))


def test_lane_capacity_requires_timing():
    assert Site(CONFIG).lane_capacity is None
    site = Site(dict(CONFIG, lane_timing=dict(saturation_flow_veh_h=1800, effective_green_s=30, cycle_s=90)))
    assert site.lane_capacity == pytest.approx(600)


@pytest.mark.parametrize("changes", [
    {"box": [[0, 0], [3, 2.4], [3, 0], [0, 2.4]]},
    {"buffer": CONFIG["box"]},
    {"bike_area": 0},
    {"centerline": [[0, 0], [0, 0]]},
])
def test_invalid_geometry(changes):
    with pytest.raises(ValueError):
        Site(dict(CONFIG, **changes))


def test_time_to_collision():
    assert ttc((0, 0), (3, 0), (4.3, 0), (0, 0)) == pytest.approx(1)
    assert ttc((0, 0), (-3, 0), (4.3, 0), (0, 0)) is None
    assert ttc((0, 0), (3, 0), (4.3, 3), (0, 0)) is None
    assert ttc((0, 0), (0, 0), (0.5, 0), (0, 0)) == 0


def test_pet_observed_departure():
    engine = Analysis(Site(CONFIG))
    engine.step(0.0, [Vehicle(1, "motorcycle", 5.5, 0.5), Vehicle(2, "car", 5.5, -1.5)], False)
    engine.step(0.3, [Vehicle(1, "motorcycle", 5.5, 1.5), Vehicle(2, "car", 5.5, -0.5)], False)
    engine.step(0.6, [Vehicle(2, "car", 5.5, 0.5)], False)
    events = engine.result("video_unvalidated", "test", "test")["events"]
    assert len(events) == 1
    assert events[0]["metric"] == "PET"
    assert events[0]["seconds"] == pytest.approx(0.3)


def test_pet_detection_loss_is_not_departure():
    engine = Analysis(Site(CONFIG))
    engine.step(0.0, [Vehicle(1, "motorcycle", 5.5, 0.5), Vehicle(2, "car", 5.5, -1.5)], False)
    engine.step(0.3, [Vehicle(2, "car", 5.5, -0.5)], False)
    engine.step(0.6, [Vehicle(2, "car", 5.5, 0.5)], False)
    assert not engine.events


def test_dwell_and_unknown_phase():
    engine = Analysis(Site(CONFIG))
    bike = Vehicle(1, "motorcycle", 4, 1)
    for t in (0.0, 0.2, 0.4, 0.6):
        engine.step(t, [bike], True)
    assert engine.frames[-1]["buffer_bikes"] == 0
    engine.step(0.8, [bike], True)
    assert engine.frames[-1]["buffer_bikes"] == 1
    assert not engine.frames[-1]["overflow"]
    assert engine.frames[-1]["oi_sample"]
    engine.step(1.0, [bike], False)
    assert engine.frames[-1]["buffer_bikes"] is None
    engine.step(2.0, [bike], True)
    assert engine.frames[-1]["buffer_bikes"] == 0
    unknown = Analysis(Site(CONFIG))
    unknown.step(0.0, [bike], False)
    assert unknown.result("video_unvalidated", "test", "unknown")["summary"]["oi_pct"] is None


def test_phase_windows():
    windows = waiting_windows({"waiting_windows": [[1, 4], [5, 8]]})
    assert phase_at(1, windows)
    assert not phase_at(4, windows)
    with pytest.raises(ValueError):
        waiting_windows({"waiting_windows": [[1, 4], [3, 8]]})


def test_simulation_order_and_conflicts():
    results = [run_simulation(name) for name in SCENARIOS]
    summary = [r["summary"] for r in results]
    assert 0 == summary[0]["oi_pct"] < summary[1]["oi_pct"] < summary[2]["oi_pct"]
    assert summary[2]["p85_phase_oi_pct"] == pytest.approx(summary[2]["oi_pct"])
    assert summary[2]["pet_events"] > 0 and summary[2]["ttc_events"] > 0
    assert all(r["mode"] == "simulation" and r["summary"]["frames"] == 450 for r in results)


def test_database_exports_and_retrieval(tmp_path):
    result = run_simulation("嚴重溢流")
    db = Runs(tmp_path / "runs.sqlite")
    run_id = db.save(result)
    assert db.list()[0][0] == run_id
    assert db.load(run_id) == json.loads(dump(result))
    assert db.load(run_id + 1) is None
    assert csv_bytes(result, "events").decode("utf-8-sig").startswith("mode,metric")
    assert "simulation,TTC" in csv_bytes(result, "events").decode("utf-8-sig")
    assert retrieve("機慢車左轉待轉區線")[0]["id"] == "R191"
    assert not retrieve("zyxw987")
    assessment = make_assessment(result)
    assert all(rid in {source["id"] for source in assessment["sources"]}
               for item in assessment["recommendations"] for rid in item["sources"])
    assert "模擬" in report_markdown(result, assessment)


def test_mp4_preview_and_invalid_input(tmp_path):
    path = tmp_path / "valid.mp4"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 10, (128, 96))
    assert writer.isOpened()
    writer.write(np.zeros((96, 128, 3), dtype=np.uint8))
    writer.release()
    assert preview(path, False).shape == (96, 128, 3)
    with pytest.raises(ValueError):
        preview(tmp_path / "missing.mp4", False)
    with pytest.raises(ValueError):
        preview("http://example.com", True)


def test_streamlit_mp4_only(tmp_path, monkeypatch):
    from pathlib import Path
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("INTERSECTION_DB", str(tmp_path / "ui.sqlite3"))
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=40).run()
    assert not app.exception
    assert not app.radio
    assert not app.text_area
    assert len(app.get("file_uploader")) == 1
    next(widget for widget in app.text_input if widget.label == "搜尋條文或設計指引").set_value("待轉區線").run()
    assert not app.exception
    assert any("第 191 條" in x.value for x in app.markdown)


def test_roi_requires_markings_around_selected_lane():
    from intersection.roi_detection import locate_box, locate_lane, read_markings

    frame = np.zeros((400, 640, 3), np.uint8)
    cv2.line(frame, (145, 140), (425, 140), (255, 255, 255), 3)
    cv2.line(frame, (145, 175), (425, 175), (255, 255, 255), 3)
    box = [[200, 190], [360, 190], [360, 230], [200, 230]]
    assert locate_box([box], [240, 203]) == box
    assert locate_box([box], [500, 300]) is None
    result = locate_lane(box, frame.shape, read_markings(frame), [280, 157])
    assert result is not None
    assert cv2.pointPolygonTest(np.float32(result["lane"]), (280, 157), False) >= 0
    assert locate_lane(box, frame.shape, read_markings(frame), [500, 300]) is None



def test_ambiguous_camera_does_not_get_a_guessed_lane():
    from pathlib import Path
    from intersection.roi_detection import automatic_regions, registered_box, sample_road, read_markings
    root = Path(__file__).resolve().parents[1]
    path = reference_video(root,"Tainan_ROI_01.mp4")
    rgb, motion, fixed = sample_road(path)
    assert fixed
    assert registered_box(preview(path, False), root) is None
    assert automatic_regions(rgb, None, read_markings(rgb), motion) is None


def test_reference_box_uses_picture_and_requires_motion_for_lane():
    from pathlib import Path
    from intersection.roi_detection import automatic_regions, registered_box, read_markings
    root = Path(__file__).resolve().parents[1]
    rgb = preview(reference_video(root,"Tainan_ROI_06.mp4"), False)
    reduced = cv2.resize(rgb, None, fx=0.8, fy=0.8)
    box = registered_box(reduced, root)
    assert box is not None
    assert cv2.pointPolygonTest(np.float32(box), (294,277), False) >= 0
    assert automatic_regions(reduced, box, read_markings(reduced), []) is None


def test_two_registered_waiting_boxes_in_same_frame():
    from pathlib import Path
    from intersection.roi_detection import registered_boxes
    root = Path(__file__).resolve().parents[1]
    boxes = registered_boxes(preview(reference_video(root,"Tainan_ROI_01.mp4"), False), root)
    assert len(boxes) == 2
    for point in [(130,192),(499,224)]:
        assert sum(cv2.pointPolygonTest(np.float32(box), point,False)>=0 for box in boxes)==1


def test_straight_and_turning_tracks_are_distinguished():
    from intersection.replay import straight_lanes
    records = []
    for i in range(30):
        positions = [(40+i*8,160), (70+min(i,15)*7,240+max(0,i-15)*7)]
        detections = [(j,"car",.86,[x-9,y-15,x+9,y]) for j,(x,y) in enumerate(positions)]
        records.append((i/10,detections))
    lanes = straight_lanes(records,(400,640,3))
    assert len(lanes)==1 and lanes[0]["ids"]==[0]


def test_replay_preserves_detection_frames_and_timestamps(tmp_path):
    import av
    from intersection.replay import write_replay
    source = tmp_path/"source.mp4"
    writer = cv2.VideoWriter(str(source),cv2.VideoWriter_fourcc(*"mp4v"),10,(128,96))
    for i in range(4):
        writer.write(np.zeros((96,128,3),np.uint8))
    writer.release()
    destination = tmp_path/"replay.mp4"
    records = [(t,[(4,"car",.82,[30,30,55,60])]) for t in [0,.1,.24,.4]]
    write_replay(source,destination,records,[],[],10)
    with av.open(str(destination)) as video:
        assert video.streams.video[0].codec_context.name=="h264"
        frames = list(video.decode(video=0))
        assert [f.time for f in frames]==pytest.approx([0,.1,.24,.4],abs=.001)
        assert frames[0].to_ndarray(format="rgb24")[30:32,34:48].mean()>60


def test_one_metre_width_is_independent_of_order_and_image_size():
    from intersection.geometry import box_scale
    corners = np.array([[10,20],[130,20],[130,60],[10,60]])
    for polygon in (corners,np.roll(corners,1,axis=0),corners[::-1],2*corners):
        result = box_scale(polygon)
        assert result["width_m"] == 1
        assert result["length_m"] == pytest.approx(3)
        assert result["area_m2"] == pytest.approx(3)


def test_blank_waiting_outline_and_dashed_lane_with_little_traffic():
    from pathlib import Path
    from intersection.roi_detection import (sample_road, find_boxes, waiting_boxes,
                                             dashed_boundaries, adjacent_dashed_lane)
    path = reference_video(Path(__file__).resolve().parents[1],"Tainan_ROI_05.mp4")
    frame,paths,fixed = sample_road(path)
    assert fixed
    boxes = waiting_boxes(frame,find_boxes(frame),[],paths)
    assert len(boxes)==1
    assert cv2.pointPolygonTest(np.float32(boxes[0]),(285,275),False)>0
    lane = adjacent_dashed_lane(boxes[0],dashed_boundaries(frame),frame.shape)
    assert cv2.pointPolygonTest(np.float32(lane["polygon"]),(211,217),False)>0
    assert lane["directed"] is False


def test_cached_detections_require_identical_video(tmp_path):
    store = Runs(tmp_path/"cache.sqlite")
    records = [[0.0,[[7,"car",.8,[2,3,8,9]]]]]
    store.save_detections(b"original",records)
    assert store.detections(b"original")==records
    assert store.detections(b"different") is None


def test_duplicate_vehicle_boxes_and_unassigned_detections():
    from types import SimpleNamespace
    import torch
    from intersection.video import VehicleTracker

    class Model:
        def predict(self,frame,**options):
            detections = torch.tensor([[1,2,21,30,.9,2],[2,2,21,30,.6,2],[40,10,56,30,.6,3]])
            return [SimpleNamespace(boxes=SimpleNamespace(data=detections))]

    tracker = VehicleTracker.__new__(VehicleTracker)
    tracker.models = [Model()]
    tracker.tracker = SimpleNamespace(update=lambda boxes,frame: [[1,2,21,30,5,.9,2,0]])
    found = tracker.detect(np.zeros((60,80,3),np.uint8))
    assert [(tid,kind) for tid,kind,_,_ in found]==[(5,"car"),(None,"motorcycle")]


def test_crosswalk_bars_are_not_lane_boundaries():
    from intersection.roi_detection import crosses_repeated_stripes
    gray = np.zeros((120,220),np.uint8)
    gray[:,75:80] = gray[:,140:145] = 230
    assert not crosses_repeated_stripes(gray,[[110,20],[110,95]],100)
    for x in range(10,210,22):
        gray[:,x:x+10] = 230
    assert crosses_repeated_stripes(gray,[[110,20],[110,95]],100)


@pytest.mark.parametrize("number,expected",[(1,2),(2,1)])
def test_long_camera_turn_paint_and_waiting_boxes(number,expected):
    from pathlib import Path
    from intersection.roi_detection import registered_scene,turn_markings
    root = Path(__file__).resolve().parents[1]
    video = root/f"Tainan_Long_{number:02}.mp4"
    boxes,reference = registered_scene(preview(video,False),root)
    assert len(boxes)==expected
    paint = turn_markings(video,reference)
    assert len(paint)>=10
    assert all(cv2.contourArea(np.int32(c))<3000 for c in paint)

def test_results_only_in_current_session(tmp_path, monkeypatch):
    from pathlib import Path
    from streamlit.testing.v1 import AppTest
    from intersection.storage import Runs

    monkeypatch.setenv("INTERSECTION_DB", str(tmp_path / "session.sqlite3"))
    def unexpected(*args):
        raise AssertionError("The UI must not access saved analysis history")
    monkeypatch.setattr(Runs, "list", unexpected)
    monkeypatch.setattr(Runs, "save", unexpected)
    script = str(Path(__file__).resolve().parents[1] / "app.py")
    app = AppTest.from_file(script, default_timeout=40)
    result = dict(mode="pixel_tracking", tracks=[], frames=1, replay="replay.mp4")
    app.session_state["current_analysis"] = (result, "sample", b"video")
    app.run()
    assert not app.exception and app.get("video")
    assert any("維持現有動線" in el.proto.body for el in app.get("html"))
    fresh = AppTest.from_file(script, default_timeout=40).run()
    assert not fresh.exception and not fresh.get("video")

