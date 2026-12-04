"""Screen fixed-camera tracks for waiting-box use. Thresholds are heuristics."""
import cv2
import numpy as np


def box_usage(records, boxes):
    results = []
    for i, polygon in enumerate(boxes, 1):
        poly = np.asarray(polygon, np.float32)
        if poly.shape != (4, 2) or not cv2.isContourConvex(poly):
            continue
        matrix = cv2.getPerspectiveTransform(poly, np.float32([[0,0],[1,0],[1,1],[0,1]]))
        active, stopped, crossings = {}, set(), set()
        seen = set()
        peak = 0
        for t, detections in records:
            current = {}
            waiting = set()
            for tid, kind, _, (left, _, right, bottom) in detections:
                if tid is None or kind not in ("motorcycle","car","bus","truck"):
                    continue
                point = (float(left+right)/2, float(bottom))
                if cv2.pointPolygonTest(poly, point, False) < 0:
                    continue
                x,y,w = matrix @ (*point,1)
                if abs(w) < 1e-8:
                    continue
                x,y = x/w,y/w
                key = (kind,tid)
                start,last,u,v = active.get(key,(t,t,x,y))
                if not 0 < t-last <= 1:
                    start,u,v = t,x,y
                distance = max(abs(x-u),abs(y-v))
                if kind == "motorcycle":
                    seen.add(tid)
                    # Require continuous, nearly stationary observations in box coordinates.
                    if distance > .15:
                        start,u,v = t,x,y
                    if t-start >= 2:
                        stopped.add(tid)
                        waiting.add(tid)
                elif distance >= .5:
                    crossings.add(tid)
                current[key] = start,t,u,v
            active = current
            peak = max(peak,len(waiting))
        results.append(dict(box=f"W{i}", entered=len(seen), stopped=len(stopped),
                            peak=peak, motor_crossings=len(crossings)))
    return results
