import base64
import os
from uuid import uuid4
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import URLError

import cv2
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from intersection.geometry import Site, box_scale
from intersection.legal import local_llm, make_assessment, retrieve
from intersection.roi_detection import automatic_regions, find_boxes, locate_box, locate_lane, read_markings, registered_scene, turn_markings, waiting_boxes, sample_road, regions_from_lane, dashed_boundaries, adjacent_dashed_lane
from intersection.storage import FIELD_LABELS, LABELS, Runs, csv_bytes, dump, readable, report_markdown
from intersection.replay import straight_lanes
from intersection.video import analyze_video, preview, waiting_windows

ROOT = Path(__file__).parent
st.set_page_config(page_title="智慧路口評估", page_icon="🚦", layout="wide")

COLORS = {"box": "#33c58a", "buffer": "#f2ad45", "lane": "#53a7e8"}
KINDS = {"motorcycle": "機車", "car": "小客車", "bus": "公車", "truck": "貨車"}


ROI_EDITOR = st.components.v2.component(
    "intersection_roi_editor",
    html=(ROOT / "data" / "roi-editor.html").read_text(encoding="utf-8"),
    js=(ROOT / "data" / "roi-editor.js").read_text(encoding="utf-8"),
    css="""
        .roi-tools {color:var(--st-text-color);font-size:14px}
        #frame {display:block;width:auto;height:auto;max-width:100%;max-height:max(220px,calc(100dvh - 275px));margin:auto;cursor:crosshair}
        .stage {background:#101e29;border-radius:14px;overflow:hidden}
        .tools {display:flex;align-items:center;gap:7px;flex-wrap:wrap;margin-top:9px}
        label {display:flex;align-items:center;gap:7px;min-width:0}
        select,button {color:inherit;font:inherit;padding:6px 9px;border:1px solid #8495a566;
          border-radius:8px;background:var(--st-background-color);max-width:100%}
        button:disabled {opacity:.45}
        #hint {margin:0;font-size:13px}
        @media(max-width:680px){#frame{max-height:32dvh}label{width:100%}select{flex:1;min-width:0}}
    """,
)


def edit_regions(work, event):
    tool = event["tool"]
    points = event["points"]
    regions = work["regions"]
    if tool == "remove_waiting":
        selected = locate_box(work["waiting"], points[0])
        if selected is None:
            return "請點在要移除的待轉區內。"
        work["waiting"].remove(selected)
        if regions.get("box") == selected:
            work["regions"] = {"box": work["waiting"][0]} if work["waiting"] else {}
        return None
    if tool == "box_seed":
        box = locate_box(work["boxes"], points[0])
        if box is None:
            return "這個位置沒有封閉白線框。請改點框內，或選「手動畫待轉框」。"
        match = automatic_regions(work["frame"], box, work["lines"], work["paths"])
        if box not in work["waiting"]:
            work["waiting"].append(box)
        work.update(regions=match or {"box": box}, tool="lane_seed", source="anchored_markings" if match else "marked_box")
        return None
    if tool == "lane_seed":
        if "box" not in regions:
            return "請先設定待轉框。"
        match = locate_lane(regions["box"], work["shape"], work["lines"], points[0])
        if match is None:
            return "所點車道沒有可配對的兩條標線。請改點車道中央，或手動畫四角。"
        try:
            Site(dict(match, bike_area=1.2))
        except ValueError:
            return "標線產生的區域無效，請改點車道中央，或手動畫四角。"
        work.update(regions=match, tool="lane_seed", source="anchored_markings")
        return None

    polygon = np.asarray(points, dtype=np.int32)
    if polygon.shape != (4, 2) or len(np.unique(polygon, axis=0)) != 4 or not cv2.isContourConvex(polygon):
        return "請沿區域外緣依序點四個不同的角，避免交叉。"
    if tool == "box":
        if points not in work["waiting"]:
            work["waiting"].append(points)
        work.update(regions={"box": points}, tool="lane_seed", source="manual")
        return None
    if "box" not in regions:
        return "請先設定待轉框。"
    if tool == "lane":
        regions["lane"] = points
        regions["centerline"] = np.rint(
            [(polygon[0] + polygon[1]) / 2, (polygon[2] + polygon[3]) / 2]).astype(int).tolist()
        work["tool"] = "buffer"
    elif tool == "buffer":
        regions["buffer"] = points
        work["tool"] = "buffer"
    work["source"] = "manual"
    return None


def counts(boxes,lanes):
    st.html(f'<div class="counts"><div>待轉區<strong>{boxes}<small> 格</small></strong></div>'
            f'<div>車道候選<strong>{lanes}<small> 條</small></strong></div></div>')


def legend():
    st.html('<div class="legend"><span>待轉區</span><span>車道</span><span>緩衝區</span><span>左轉標線</span></div>')


def paged_table(table,key):
    size = 7
    pages = max(1,(len(table)+size-1)//size)
    page = st.number_input(f"頁碼（共 {pages} 頁）",1,pages,key=key) if pages>1 else 1
    st.dataframe(table.iloc[(page-1)*size:page*size],hide_index=True,width="stretch")


def video_panel(store):
    with st.container(horizontal=True,vertical_alignment="center",key="source_bar"):
        picker = st.container(width="stretch")
        with st.popover("上傳 MP4",icon=":material/upload:",key="upload_menu"):
            uploaded = st.file_uploader("選擇本機 MP4",type=["mp4"],key="intersection_mp4")
            if uploaded is not None:
                st.caption("移除上傳檔案即可切換回內建影片。")
        sample_notes = {"Tainan_Long_03.mp4":"中山路與民族路 · 機車追蹤",
                        "Tainan_Long_06.mp4":"北門路與民族路 · 機車追蹤",
                        "Tainan_Long_10.mp4":"補充片 · 僅追蹤，車道待確認"}
        samples = sorted(ROOT.glob("Tainan_Long_*.mp4"),
                         key=lambda p:(p.name not in ("Tainan_Long_03.mp4","Tainan_Long_06.mp4"),p.name))
        sample = None
        if uploaded is None and samples:
            sample = picker.selectbox("臺南路口實景",samples,index=None,label_visibility="collapsed",
                                  placeholder="選擇內建路口影片…",format_func=lambda p:f"{p.name}　{sample_notes.get(p.name, '')}".strip())
        elif uploaded is not None:
            picker.write(uploaded.name)
    if uploaded is None and sample is None:
        st.session_state.pop("mp4_workspace", None)
        st.html('<section class="welcome"><div><h2>查看路口車流</h2><p>選擇路口實景或上傳 MP4，查看待轉區、行進方向與車輛軌跡。</p></div></section>')
        return
    name = uploaded.name if uploaded is not None else sample.name
    source = uploaded.file_id if uploaded is not None else f"{name}_{sample.stat().st_mtime_ns}"
    video = uploaded.getbuffer() if uploaded is not None else sample.read_bytes()
    work = st.session_state.get("mp4_workspace")
    if work is not None and work["file_id"] != source:
        st.session_state.pop("mp4_workspace")
        work = None
    try:
        if work is None or "turn_paint" not in work:
            with TemporaryDirectory() as folder:
                path = Path(folder) / "input.mp4"
                path.write_bytes(video)
                frame, paths, fixed = sample_road(path)
                first_frame = preview(path, False)
                references,window = registered_scene(first_frame, ROOT) if fixed else ([],None)
                paint = turn_markings(path,window)
                verified = store.detections(video) if fixed else None
                preview_lanes, cached_records = [], []
                if verified:
                    cached_records = verified
                    preview_lanes = straight_lanes(verified,first_frame.shape,read_markings(first_frame))
                elif fixed:
                    with st.spinner("正在追蹤前 10 秒的車流，準備首幀車道疊圖…"):
                        scan = analyze_video(path,False,{"tracking_only":True},10,
                                             weights=str(ROOT/"yolo11n.pt"), capture_records=cached_records)
                        preview_lanes = scan["straight_lanes"]
            ok, encoded = cv2.imencode(".jpg", cv2.cvtColor(first_frame, cv2.COLOR_RGB2BGR))
            if not ok:
                raise ValueError("無法顯示首幀")
            work = dict(file_id=source, frame=frame, shape=frame.shape, regions={},
                        image="data:image/jpeg;base64," + base64.b64encode(encoded).decode(),
                        tool="box_seed", version=0)
            work.update(boxes=find_boxes(frame), lines=read_markings(frame), paths=paths, source="none")
            work["waiting"] = waiting_boxes(frame,work["boxes"],references,paths) if fixed else []
            work["boxes"] = work["waiting"] + work["boxes"]
            if work["waiting"]:
                box = work["waiting"][0]
                match = automatic_regions(frame, box, work["lines"], paths)
                work.update(regions=match or {"box":box}, tool="lane_seed", source="reference" if references else "markings")
            if not fixed:
                work["error"] = "鏡頭移動會改變區域位置。這段影片僅提供全畫面追蹤。"
            if not preview_lanes and "lane" in work["regions"]:
                preview_lanes = [dict(polygon=work["regions"]["lane"],direction=work["regions"]["centerline"],
                                      basis="paired_markings",ids=[],directed=False)]
            work["marking_fallback"] = False
            if not preview_lanes and work["waiting"]:
                boundaries = dashed_boundaries(frame)
                for candidate in work["waiting"]:
                    lane = adjacent_dashed_lane(candidate,boundaries,frame.shape)
                    if lane and lane not in preview_lanes:
                        preview_lanes.append(lane)
                        work["marking_fallback"] = True
            if preview_lanes and work["waiting"] and "lane" not in work["regions"]:
                box = work["waiting"][0]
                for lane in sorted(preview_lanes,key=lambda item: np.linalg.norm(
                        np.mean(item["polygon"],axis=0)-np.mean(box,axis=0))):
                    match = regions_from_lane(box,lane["polygon"],frame.shape)
                    if match and cv2.intersectConvexConvex(np.float32(box),np.float32(lane["polygon"]))[0]<1:
                        try:
                            Site(match)
                        except ValueError:
                            continue
                        work["regions"] = dict(match,centerline=lane["direction"])
                        break
            work.update(turn_paint=paint, full_records=bool(verified), enhanced_tracking=True, fixed=fixed, preview_lanes=preview_lanes, cached_records=cached_records)
            st.session_state.mp4_workspace = work
        canvas, controls = st.columns([2.5,1],gap="medium")
        with canvas:
            stage = st.empty()
            if work["fixed"]:
                if error := work.get("error"):
                    st.warning(error)
                with stage.container():
                    result = ROI_EDITOR(
                        data={key:work[key] for key in ("image", "regions", "tool")} | {"source":source,"waiting":work["waiting"],"lanes":work["preview_lanes"],"turn_paint":work["turn_paint"]},
                        key=f"roi_{source}_{work['version']}", on_edit_change=lambda: None)
                if result.edit and result.edit["source"] == source:
                    work["error"] = edit_regions(work, result.edit)
                    work["version"] += 1
                    st.rerun()
            else:
                stage.image(work["frame"])
                st.warning(work["error"])
        with controls, st.container(border=True,key="analysis_card"):
            st.html('<div class="panel-title">路口概況</div>')
            regions = work["regions"]
            counts(len(work["waiting"]),len(work["preview_lanes"]))
            scale = box_scale(regions["box"]) if "box" in regions and work["fixed"] else None
            if scale:
                st.caption(f"比例已校準　格寬 1 m · 格長約 {scale['length_m']:.2f} m")
            else:
                st.caption("補畫待轉格可校準比例，亦可直接追蹤。")
            metric = bool(scale and all(k in regions for k in ("lane","buffer","centerline")))
            run = st.button("開始影片分析",icon=":material/play_arrow:",type="primary",width="stretch")
            status = st.empty()
            with st.popover("分析設定",icon=":material/tune:",width="stretch"):
                seconds = st.number_input("分析秒數上限",min_value=1,max_value=300,value=120)
                if metric:
                    st.caption("號誌停等時段（選填）")
                    rows = st.data_editor(pd.DataFrame({"起始秒":pd.Series(dtype=float),
                                                        "結束秒":pd.Series(dtype=float)}),
                                          num_rows="dynamic",hide_index=True,key=f"phase_{source}",height=170)
            legend()
            with st.popover("辨識詳情",icon=":material/info:",width="stretch"):
                if work["full_records"]:
                    times = [t for t,_ in work["cached_records"]]
                    st.write(f"全段 {times[-1]:.1f} 秒，共 {len(times)} 個影格。最長更新間隔 {max(np.diff(times),default=0):.1f} 秒。")
                if scale:
                    st.write(f"基準格每像素約 {scale['m_per_px']:.4f} 公尺。")
                st.caption("綠框可透過固定鏡位比對取得。藍框是行進路徑候選，無箭頭時方向待確認。紫色左轉標線不計入機車待轉格。")
                if not work["preview_lanes"]:
                    st.info("未找到可靠車道，可在圖上補畫。")
        if run:
            zones = list(work["waiting"])
            if "box" in regions and regions["box"] not in zones:
                zones.append(regions["box"])
            config = dict(regions, roi_source=work["source"], tracking_only=not metric,
                          turn_paint=work["turn_paint"], fixed_camera=work["fixed"], waiting_boxes=zones, preview_lanes=work["preview_lanes"])
            if scale:
                config.update(scale=scale,box_scales=[box_scale(z) for z in zones])
            if metric:
                if rows.isna().any(axis=None):
                    raise ValueError("請補齊停等時段的起始秒與結束秒。")
                config.update(image_points=regions["box"], ground_points=((np.float64(regions["box"])-scale["origin_px"])*scale["m_per_px"]).tolist(),
                              waiting_windows=sorted(rows.to_numpy(dtype=float).tolist()), bike_area=1.2)
                waiting_windows(config)
                Site(config, calibrated=True)
            with TemporaryDirectory() as folder:
                path = Path(folder) / "input.mp4"
                path.write_bytes(video)
                output = stage
                progress = status.progress(0, text="正在載入辨識模型")

                def update(t, frame):
                    progress.progress(min(t / seconds, 1.0), text=f"已分析至 {t:.1f} 秒")
                    output.image(frame, caption="YOLO11 · ByteTrack 即時預覽")

                replay = ROOT / "runtime" / f"replay_{uuid4().hex}.mp4"
                result = analyze_video(path, False, config, seconds, update, weights=str(ROOT / "yolo11n.pt"), replay_path=replay,
                                       cached_records=work["cached_records"] if work["fixed"] and (seconds<=10 or work["full_records"]) else None)
            result["filename"] = name
            progress.progress(1.0, text=result["metadata"]["termination"])
            try:
                st.session_state.run_id = store.save(result)
            except Exception:
                replay.unlink(missing_ok=True)
                raise
            st.session_state.llm = {}
            st.session_state.show_latest = True
            st.rerun()
    except (KeyError, TypeError, ValueError, cv2.error, OSError, ImportError, RuntimeError) as error:
        st.error(f"無法完成影片作業。{error}")


def bev_chart(result, frame, tracks, events_tab):
    site = Site(result["config"], calibrated=result["mode"] != "simulation")
    figure = go.Figure()
    if not tracks.empty:
        figure.add_trace(go.Histogram2d(x=tracks["x_m"], y=tracks["y_m"], nbinsx=30, nbinsy=30,
                                        colorscale="Blues", opacity=0.55, showscale=True,
                                        colorbar=dict(title="軌跡樣本"), name="密度"))
    for key, zone in site.zones.items():
        x, y = zone.exterior.xy
        figure.add_trace(go.Scatter(x=list(x), y=list(y), mode="lines", line_color=COLORS[key],
                                    name={"box": "待轉區", "buffer": "緩衝區", "lane": "直行車道"}[key]))
    x, y = site.centerline.xy
    figure.add_trace(go.Scatter(x=list(x), y=list(y), name="車道中心線", line=dict(dash="dot", color="#888888")))
    if not tracks.empty:
        trail = tracks[tracks["time_s"].between(frame - 1.5, frame)]
        now = trail[trail["time_s"] == frame]
        for _, group in trail.groupby("id"):
            figure.add_trace(go.Scatter(x=group["x_m"], y=group["y_m"], mode="lines", opacity=0.5,
                                        line_color="#7d8390", showlegend=False, hoverinfo="skip"))
        for kind, group in now.groupby("kind"):
            figure.add_trace(go.Scatter(x=group["x_m"], y=group["y_m"], mode="markers",
                                        name=KINDS[kind], text=group["id"], marker_size=9,
                                        hovertemplate="ID %{text}<extra></extra>"))
    if not events_tab.empty:
        figure.add_trace(go.Scatter(x=events_tab["x_m"], y=events_tab["y_m"], mode="markers",
                                    marker=dict(color="#e84d64", symbol="x", size=9),
                                    text=events_tab["metric"], name="TTC／PET 事件"))
    figure.update_layout(height=320, xaxis_title="地面 X（m）", yaxis_title="地面 Y（m）",
                         yaxis_scaleanchor="x", legend=dict(orientation="h",y=1.03,yanchor="bottom",font=dict(size=11)),
                         margin=dict(l=25,r=20,t=20,b=45))
    return figure


def results_panel(result, run_id):
    mode = LABELS[result["mode"]]
    tracking = result["mode"] in ("pixel_tracking","scaled_tracking")
    scale = result.get("scale")
    views = ["回放"] if result.get("replay") else []
    views += ["追蹤明細"] if tracking else ["時序","鳥瞰","指標","事件","報告"]
    view = st.segmented_control("結果內容",views,default=views[0],key=f"view_{run_id}",
                                label_visibility="collapsed") or views[0]
    if note := result.get("review_note"):
        st.warning(note)
    if view=="回放":
        screen,details = st.columns([2.5,1],gap="medium")
        replay = ROOT/"runtime"/Path(result["replay"]).name
        with screen:
            if replay.is_file():
                st.video(str(replay))
            else:
                st.warning("找不到這筆紀錄的回放檔。")
        with details,st.container(border=True,key="replay_card"):
            st.html('<div class="panel-title">辨識回放</div>')
            counts(len(result.get("waiting_boxes",[])),len(result.get("straight_lanes",[])))
            st.caption(mode)
            if replay.is_file():
                st.download_button("下載回放 MP4",replay.read_bytes(),"路口辨識回放.mp4","video/mp4",
                                   icon=":material/download:",width="stretch",type="primary")
            legend()
            with st.popover("標記與尺寸",width="stretch"):
                st.caption("黃框顯示車種與信心值，編號為追蹤 ID。藍色箭頭表示行進方向，無箭頭時方向待確認。")
                if scale:
                    st.write(f"待轉格寬 1 m，每像素約 {scale['m_per_px']:.4f} m。")
                    st.dataframe(pd.DataFrame([{"格":f"W{i}","長 m":v["length_m"],"面積 m²":v["area_m2"]}
                                              for i,v in enumerate(result["box_scales"],1)]),hide_index=True)
                    if result["straight_lanes"]:
                        st.dataframe(pd.DataFrame([{"車道":f"L{i}","基準":v.get("scale_ref"),
                                                   "寬 m":v.get("width_m"),"長 m":v.get("length_m")}
                                                  for i,v in enumerate(result["straight_lanes"],1)]),hide_index=True)
        return
    if tracking:
        table = pd.DataFrame(result["tracks"], columns=["time_s","id","kind","x_px","y_px","zones"]+(["x_m","y_m"] if scale else []))
        st.write(f"已分析 {result['frames']} 個影格，觀測到 {table['id'].nunique()} 個追蹤 ID。")
        st.caption("公尺座標以基準待轉格第一角為原點，依影像比例換算。" if scale else "本筆追蹤紀錄使用影像像素座標。")
        table = table.rename(columns=dict(x_m="水平距離（m）",y_m="垂直距離（m）",time_s="秒數", id="追蹤 ID",kind="車種",x_px="水平像素",y_px="垂直像素",zones="所在區域"))
        table["車種"] = table["車種"].map(KINDS)
        table["所在區域"] = table["所在區域"].astype("string").str.replace("box","待轉區").str.replace("lane","車道").str.replace("buffer","緩衝區")
        paged_table(table,f"track_page_{run_id}")
        st.download_button("下載追蹤 CSV", table.to_csv(index=False).encode("utf-8-sig"), "tracking.csv", "text/csv")
        return
    summary = result["summary"]
    frames = pd.DataFrame(result["frames"])
    events = pd.DataFrame(result["events"])
    if view=="指標":
        st.caption(f"{mode} · {result['phase_source']}")
        if summary["oi_pct"] is None:
            st.caption("缺少有效停等時相，OI、確認溢流與溢流相關 TTC 無法判定。")
        paged_table(pd.DataFrame([{"指標":FIELD_LABELS[k],"結果":readable(v)} for k,v in summary.items()]),
                    f"summary_page_{run_id}")
        st.caption("遮擋或追蹤中斷可能使同一車輛取得多個 ID。")
    elif view=="事件":
        if events.empty:
            st.info("這段影片沒有可列出的衝突事件。")
        else:
            paged_table(events,f"event_page_{run_id}")
    elif view=="時序":
        frames["buffer_bikes"] = pd.to_numeric(frames["buffer_bikes"])
        figure = px.line(frames, x="time_s", y=["box_bikes", "buffer_bikes", "lane_vehicles"],
                         labels={"time_s": "觀測秒數", "value": "當下在區車輛數", "variable": "區域"})
        names = {"box_bikes": "待轉區", "buffer_bikes": "緩衝停等", "lane_vehicles": "直行車道"}
        for trace in figure.data:
            trace.name = names[trace.name]
        figure.add_hline(y=summary["capacity"], line_dash="dot", annotation_text="待轉區估計容量")
        figure.update_layout(height=320,margin=dict(t=20,b=45,l=20,r=20),
                             legend=dict(orientation="h",y=1.03,yanchor="bottom"))
        st.plotly_chart(figure,width="stretch")
    elif view=="鳥瞰":
        tracks = pd.DataFrame(result["tracks"])
        index = st.slider("觀測影格", 0, len(frames)-1, 0) if len(frames) > 1 else 0
        t = frames.iloc[index]["time_s"]
        st.caption(f"觀測時間 {t:.2f} 秒 · 顯示最近 1.5 秒軌跡與全段軌跡密度")
        st.plotly_chart(bev_chart(result, t, tracks, events), width="stretch")
    elif view=="報告":
        assessment = make_assessment(result)
        report_text = report_markdown(result, assessment)
        with st.container(horizontal=True):
            with st.popover("下載檔案",icon=":material/download:"):
                st.download_button("完整工程報告",report_text,"assessment.md","text/markdown")
                for label,table in [("影格 CSV","frames"),("事件 CSV","events"),("軌跡 CSV","tracks")]:
                    st.download_button(label,csv_bytes(result,table),f"{table}.csv","text/csv")
                st.download_button("分析 JSON",dump(dict(result,assessment=assessment)),"analysis.json","application/json")
            pages = {}
            for index,section in enumerate(report_text.split("\n## ")):
                heading,_,body = section.partition("\n")
                title = heading if index else "評估摘要"
                lines = [line for line in body.splitlines() if line.strip()]
                for start in range(0,len(lines),5):
                    label = title if len(lines)<=5 else f"{title} · {start//5+1}"
                    pages[label] = "\n".join(lines[start:start+5])
            section = st.selectbox("報告章節",list(pages),key=f"section_{run_id}",label_visibility="collapsed")
        with st.container(border=True):
            st.markdown(pages[section])
        with st.popover("本機 Ollama 補充草稿"):
            model = st.text_input("已安裝的模型名稱")
            if st.button("產生補充草稿"):
                try:
                    with st.spinner("正在整理草稿"):
                        st.session_state.setdefault("llm", {})[run_id] = local_llm(model, result, assessment)
                except (URLError, TimeoutError, KeyError, ValueError) as error:
                    st.error(f"Ollama 生成失敗。{error}")
            draft = st.session_state.get("llm", {}).get(run_id)
            if draft:
                st.caption("模型草稿｜待專業核對")
                st.text(draft)
                st.download_button("下載補充草稿", f"{mode}｜模型草稿，待核對\n\n{draft}", "draft.txt")


def main():
    store = Runs(os.environ.get("INTERSECTION_DB", str(ROOT / "runtime" / "runs.sqlite3")))
    cover = base64.b64encode((ROOT/"data"/"intersection-cover.jpg").read_bytes()).decode()
    st.html((ROOT/"data"/"dashboard.html").read_text(encoding="utf8").replace("COVER_IMAGE",cover))
    if st.session_state.pop("show_latest",False):
        st.session_state.workspace_tab = "分析結果"
    source, results, laws = st.tabs(["影片分析","分析結果","法規檢索"],key="workspace_tab",on_change="rerun")
    with source:
        video_panel(store)
    with results:
        rows = [row for row in store.list() if row[2] in ("video_unvalidated","pixel_tracking","scaled_tracking","scaled_engineering") and row[3] == "MP4"]
        if rows:
            filenames = store.filenames()
            labels = {i: f"#{i} · {filenames.get(i) or s} · {LABELS[m]} · {s} · {stamp[:10]} UTC" for i, stamp, m, s in rows}
            options = list(labels)
            selected = st.session_state.get("run_id", options[0])
            run_id = st.selectbox("分析紀錄", options, index=options.index(selected) if selected in options else 0,
                                  format_func=labels.get,label_visibility="collapsed", key=f"result_picker_{options[0]}")
            results_panel(store.load(run_id), run_id)
        else:
            st.info("完成 MP4 分析後，即可查看結果。")
    with laws:
        query = st.text_input("搜尋條文或設計指引", placeholder="例如：待轉區、行人穿越、機車專用道")
        if query.strip():
            hits = retrieve(query)
            if not hits:
                st.info("沒有找到相關來源，請嘗試其他關鍵字。")
            if hits:
                index = st.selectbox("相關條文",range(len(hits)),format_func=lambda i:hits[i]["title"])
                rule = hits[index]
                st.markdown(f"**{rule['title']}**　·　{rule['type']}")
                st.write(rule["summary"])
                st.link_button("查看官方原文", rule["url"])


main()

