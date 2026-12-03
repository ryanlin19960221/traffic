"""Infer straight vehicle corridors and encode the exact detections from an analysis."""
from collections import defaultdict
from fractions import Fraction
from pathlib import Path

import cv2
import numpy as np


def shared_corridor(trajectories, shape):
    """For sparse CCTV, require aligned movement from independent short tracks."""
    height,width = shape[:2]
    diagonal = np.hypot(width,height)
    segments = []
    for tid,samples in trajectories.items():
        values = np.asarray(samples)
        for group in np.split(values,np.flatnonzero(np.diff(values[:,0])>2)+1):
            if len(group)<3:
                continue
            points = group[:,1:3]
            delta = points[-1]-points[0]
            length = np.linalg.norm(delta)
            if length < .022*diagonal:
                continue
            axis = delta/length
            normal = np.array([-axis[1],axis[0]])
            if np.ptp(points @ normal)>.18*length or np.min(np.diff(points @ axis)) < -max(9,.15*length):
                continue
            segments.append((tid,points,axis,np.median(group[:,3])))
    best = None
    best_score = 0
    for tid,points,axis,size in segments:
        normal = np.array([-axis[1],axis[0]])
        aligned = [s for s in segments if s[2] @ axis>.94 and
                   np.max(abs((s[1]-points[0]) @ normal))<.028*diagonal]
        ids = sorted({s[0] for s in aligned})
        if len(ids)<2:
            continue
        samples = np.vstack([s[1] for s in aligned])
        center = samples.mean(axis=0)
        _,_,vectors = np.linalg.svd(samples-center,full_matrices=False)
        direction = vectors[0]
        if direction @ axis<0:
            direction = -direction
        projected = (samples-center) @ direction
        span = np.ptp(projected)
        if span<.055*diagonal or max(np.diff(np.sort(projected)))>.60*span:
            continue
        score = len(ids)*span
        if score<=best_score:
            continue
        start = center+direction*projected.min()
        end = center+direction*projected.max()
        radius = np.clip(np.median([s[3] for s in aligned])*.45,5,.035*diagonal)
        offset = radius*np.array([-direction[1],direction[0]])
        polygon = np.clip([start-offset,end-offset,end+offset,start+offset],[0,0],[width-1,height-1])
        best = dict(polygon=polygon.round().astype(int).tolist(),basis="multiple_short_tracks",
                    direction=np.rint([start,end]).astype(int).tolist(),ids=ids)
        best_score = score
    return [best] if best else []


def straight_lanes(records, shape, markings=None):
    height, width = shape[:2]
    diagonal = np.hypot(height, width)
    trajectories = defaultdict(list)
    for t, detections in records:
        for track_id, _, _, (left, top, right, bottom) in detections:
            if track_id is not None:
                trajectories[track_id].append((t, (left+right)/2, bottom, right-left))
    lanes = []
    for track_id, samples in trajectories.items():
        if len(samples) < 6:
            continue
        times, xs, ys, widths = np.asarray(samples).T
        # Never bridge a lost track when estimating an uninterrupted crossing.
        for group in np.split(np.arange(len(times)), np.flatnonzero(np.diff(times)>max(.65,2.5*np.median(np.diff(times))))+1):
            if len(group)<6:
                continue
            points = np.column_stack((xs[group],ys[group]))
            smooth = np.asarray([np.median(points[max(0,i-1):i+2],axis=0) for i in range(len(points))])
            # A two-point median shortens both ends of a short, otherwise straight crossing.
            smooth[0], smooth[-1] = points[0], points[-1]
            travel = smooth[-1]-smooth[0]
            length = np.linalg.norm(travel)
            if length < max(.10*diagonal, 1.2*np.median(widths[group])):
                continue
            axis = travel/length
            normal = np.array([-axis[1],axis[0]])
            residual = (smooth-smooth[0]) @ normal
            if (np.max(abs(residual)) > max(4,.052*length) or
                    length < .91*np.linalg.norm(np.diff(smooth,axis=0),axis=1).sum()):
                continue
            # Both halves must preserve direction; reject arcs and corner turns.
            halves = np.diff(smooth[[0,len(smooth)//2,-1]],axis=0)
            if np.any(halves @ axis < .94*np.linalg.norm(halves,axis=1)):
                continue
            radius = float(np.clip(np.median(widths[group])*.55, 5, .043*diagonal))
            candidate = [smooth[0],smooth[-1]]
            for lane in lanes:
                old_axis = lane["axis"]
                transverse = np.array([-old_axis[1],old_axis[0]])
                old_start,old_end = lane["ends"]
                limits = (np.array(candidate)-old_start) @ old_axis
                if (axis @ old_axis > .975 and max(abs((np.array(candidate)-old_start) @ transverse)) < radius and
                        min(limits) < np.linalg.norm(old_end-old_start)+1.5*radius and max(limits)>-1.5*radius):
                    all_points = np.vstack([lane["ends"],candidate])
                    offsets = (all_points-old_start) @ old_axis
                    lane["ends"] = [old_start+old_axis*offsets.min(),old_start+old_axis*offsets.max()]
                    lane["ids"].add(track_id)
                    break
            else:
                lanes.append(dict(axis=axis,ends=candidate,radius=radius,ids={track_id}))
    output = []
    for lane in lanes:
        start,end = lane["ends"]
        axis = lane["axis"]
        offset = lane["radius"]*np.array([-axis[1],axis[0]])
        corners = np.clip([start-offset,end-offset,end+offset,start+offset],[0,0],[width-1,height-1])
        basis = "vehicle_track"
        if markings is not None:
            from .roi_detection import local_lane
            painted = local_lane(shape, markings, (start+end)/2)
            if painted:
                outline = np.float32(painted)
                along = (outline-start) @ axis
                across = (outline-start) @ np.array([-axis[1],axis[0]])
                # Require measured paint to enclose most of the observed movement.
                near_inside = all(cv2.pointPolygonTest(outline,tuple(map(float,start+(end-start)*f)),False)>=0
                                  for f in (.2,.5,.8))
                edge = outline[1]-outline[0]
                if (near_inside and abs(edge @ axis)>.97*np.linalg.norm(edge) and
                        np.ptp(along)>np.ptp(across) and np.ptp(across)<5*lane["radius"]):
                    corners = outline
                    basis = "paint_and_track"
        output.append(dict(polygon=corners.round().astype(int).tolist(), basis=basis,
                           direction=np.rint([start,end]).astype(int).tolist(), ids=sorted(lane["ids"])))
    return output or shared_corridor(trajectories,shape)


def write_replay(source, destination, records, boxes, lanes, fps, turn_paint=()):
    import av

    capture = cv2.VideoCapture(str(source))
    try:
        with av.open(str(destination), "w", options={"movflags":"+faststart"}) as movie:
            stream = movie.add_stream("libx264", rate=Fraction(str(fps if 0 < fps <= 240 else 25)).limit_denominator(1001))
            stream.width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))//2*2
            stream.height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))//2*2
            stream.pix_fmt = "yuv420p"
            stream.options = {"preset":"veryfast","crf":"22"}
            clock = Fraction(1,90000)
            stream.time_base = stream.codec_context.time_base = clock
            previous = -1
            for t, detections in records:
                ok, frame = capture.read()
                if not ok:
                    raise ValueError("回放影格解碼中斷")
                for contour in turn_paint:
                    cv2.polylines(frame,[np.int32(contour)],True,(255,131,223),1,cv2.LINE_AA)
                for i, box in enumerate(boxes,1):
                    polygon = np.int32(box)
                    cv2.polylines(frame,[polygon],True,(90,230,110),2)
                    cv2.putText(frame,f"W{i}",tuple(polygon[0]),0,.5,(90,230,110),2)
                for i,lane in enumerate(lanes,1):
                    p,q = lane["direction"]
                    cv2.polylines(frame,[np.int32(lane["polygon"])],True,(255,175,70),1)
                    if lane.get("directed",True):
                        cv2.arrowedLine(frame,tuple(p),tuple(q),(255,175,70),2,tipLength=.06)
                    else:
                        cv2.line(frame,tuple(p),tuple(q),(255,175,70),2)
                    cv2.putText(frame,f"L{i}",tuple(p),0,.5,(255,175,70),2)
                for tid,kind,confidence,coords in detections:
                    x1,y1,x2,y2 = map(round,coords)
                    cv2.rectangle(frame,(x1,y1),(x2,y2),(20,220,250),2)
                    label = f"{kind} {confidence:.2f}" + (f" #{tid}" if tid is not None else "")
                    cv2.putText(frame,label,(max(0,x1),max(15,y1-3)),0,.48,(20,220,250),2)
                image = av.VideoFrame.from_ndarray(frame[:stream.height,:stream.width],format="bgr24")
                image.pts = max(previous+1,round((t-records[0][0])*90000))
                previous = image.pts
                image.time_base = clock
                for packet in stream.encode(image):
                    movie.mux(packet)
            for packet in stream.encode():
                movie.mux(packet)
    except Exception:
        Path(destination).unlink(missing_ok=True)
        raise
    finally:
        capture.release()

