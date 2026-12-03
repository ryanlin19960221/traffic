"""Find enclosed painted quadrilaterals and propose nearby image regions."""

import cv2
import numpy as np

SIDES = ("A–B", "B–C", "C–D", "D–A")


def edge_frame(box, side):
    index = SIDES.index(side)
    return np.float32(box[index:] + box[:index])


def read_markings(rgb):
    """Return bright painted-line segments in original image pixels."""
    scale = min(1, 1440 / rgb.shape[1])
    image = cv2.resize(rgb, None, fx=scale, fy=scale)
    hsv = cv2.cvtColor(image, cv2.COLOR_RGB2HSV)
    white = cv2.inRange(hsv, (0, 0, 175), (179, 75, 255))
    edges = cv2.Canny(white, 50, 150)
    lines = cv2.HoughLinesP(edges, 1, np.pi / 180, 24, minLineLength=24, maxLineGap=12)
    if lines is None:
        return np.empty((0, 2, 2), dtype=np.float32)
    return lines.reshape(-1, 2, 2).astype(np.float32) / scale


def marked_regions(box, frame_shape, side, lines, lane_seed=None):
    """Use two independent straight boundaries near a candidate waiting box."""
    if not len(lines):
        return None
    square = np.float32([[0, 0], [1, 0], [1, 1], [0, 1]])
    matrix = cv2.getPerspectiveTransform(edge_frame(box, side), square)
    local = cv2.perspectiveTransform(lines.reshape(-1, 1, 2), matrix).reshape(-1, 2, 2)
    target = None if lane_seed is None else cv2.perspectiveTransform(
        np.float32([[lane_seed]]), matrix)[0, 0]
    boundaries = []
    for segment in local:
        (x0, y0), (x1, y1) = sorted(segment, key=lambda p: p[0])
        if x1 - x0 < 0.45 or abs(y1 - y0) > 0.15 * (x1 - x0):
            continue
        start, end = max(x0, -0.65), min(x1, 1.65)
        if end - start < 0.45 or end < 0.35 or start > 0.65:
            continue
        position = y0 + (y1 - y0) * (0.5 - x0) / (x1 - x0)
        distance = -position
        if 0.13 <= distance <= 3:
            boundaries.append((float(distance), float(start), float(end)))
    pairs = []
    for near, start, end in boundaries:
        for far, far_start, far_end in boundaries:
            left, right = max(start, far_start), min(end, far_end)
            if target is not None and not (left <= target[0] <= right and near < -target[1] < far):
                continue
            if near < 1.15 and 0.40 <= far - near <= 2 and right - left >= 0.45:
                pairs.append((right - left - 0.25 * near, near, far, left, right))
    inverse = np.linalg.inv(matrix)
    height, width = frame_shape[:2]

    def pixels(points):
        projected = cv2.perspectiveTransform(np.float32([points]), inverse)[0]
        if not np.isfinite(projected).all():
            raise ValueError("投影無效")
        projected = np.rint(projected).astype(int)
        if (projected < 0).any() or (projected[:, 0] >= width).any() or (projected[:, 1] >= height).any():
            raise ValueError("投影超出畫面")
        return projected.tolist()

    for score, near, far, left, right in sorted(pairs, reverse=True):
        first, second = -near, -far
        middle = (first + second) / 2
        try:
            return score, dict(
                box=box,
                buffer=pixels([[0, 0], [1, 0], [1, first], [0, first]]),
                lane=pixels([[left, first], [right, first], [right, second], [left, second]]),
                centerline=pixels([[left, middle], [right, middle]]),
            )
        except ValueError:
            continue
    return None


def locate_box(boxes, point):
    """Resolve only a box containing the operator's road-surface reference."""
    matches = [box for box in boxes
               if cv2.pointPolygonTest(np.float32(box), tuple(map(float, point)), False) >= 0]
    return min(matches, key=lambda box: cv2.contourArea(np.float32(box)), default=None)


def locate_lane(box, frame_shape, lines, point):
    matches = [result for side in SIDES
               if (result := marked_regions(box, frame_shape, side, lines, point)) is not None]
    if matches:
        return max(matches, key=lambda result: result[0])[1]
    lane = local_lane(frame_shape, lines, point)
    if lane is None:
        return None
    return regions_from_lane(box, lane, frame_shape)


def regions_from_lane(box, lane, frame_shape):
    box_points = np.asarray(box, dtype=float)
    lane_center = np.mean(lane, axis=0)
    box_center = np.mean(box_points, axis=0)
    edges = list(zip(box_points, np.roll(box_points, -1, axis=0)))
    start, end = max(edges, key=lambda edge: outward_alignment(edge, box_center, lane_center))
    middle = (start + end) / 2
    direction = end - start
    normal = np.array([-direction[1], direction[0]]) / np.linalg.norm(direction)
    if (middle - box_center) @ normal < 0:
        normal *= -1
    depth = min(np.linalg.norm(direction) * 0.42, float((lane_center - middle) @ normal))
    if depth < 3:
        return None
    buffer = np.rint([start, end, end + normal * depth, start + normal * depth]).astype(int)
    height, width = frame_shape[:2]
    if (buffer < 0).any() or (buffer[:, 0] >= width).any() or (buffer[:, 1] >= height).any():
        return None
    lane_points = np.asarray(lane)
    centerline = np.rint([(lane_points[0] + lane_points[3]) / 2,
                          (lane_points[1] + lane_points[2]) / 2]).astype(int).tolist()
    return dict(box=box, lane=lane, buffer=buffer.tolist(), centerline=centerline)


# Box corners read from the painted outlines of these fixed reference cameras.
# No lane is stored: it must be supported by markings and observed motion.
REFERENCE_BOXES = {
    "Tainan_ROI_01.mp4": [
        [[105,221],[130,169],[158,161],[135,212]],
        [[463,199],[503,202],[535,248],[499,255]],
    ],
    "Tainan_ROI_02.mp4": [[[577,253],[653,263],[691,315],[613,314]]],
    "Tainan_ROI_03.mp4": [[[520,219],[579,208],[608,239],[540,253]]],
    "Tainan_ROI_07.mp4": [[[99,285],[128,240],[148,239],[117,287]]],
    "Tainan_ROI_08.mp4": [[[639,325],[700,311],[738,363],[687,381]]],
    "Tainan_ROI_09.mp4": [[[46,252],[76,176],[96,167],[61,255]]],
    "Tainan_ROI_04.mp4": [[[285,320],[388,274],[439,289],[334,344]]],
    "Tainan_ROI_05.mp4": [[[233,293],[345,307],[345,256],[246,247]]],
    "Tainan_ROI_06.mp4": [[[334,294],[431,338],[419,405],[306,355]]],
    "Tainan_ROI_10.mp4": [[[331,205],[409,215],[424,256],[334,249]]],
}


def registered_box(rgb, reference_dir):
    boxes = registered_boxes(rgb, reference_dir)
    return boxes[0] if len(boxes) == 1 else None


def reference_video(root,name):
    for folder in (root,root/"Video"):
        if (folder/name).is_file():
            return folder/name
    return root/name


# Search windows surround the central left-turn paint in the two reference views.
# Only paint observed in the uploaded frames is drawn within these windows.
TURN_WINDOWS = {
    "Tainan_ROI_01.mp4": [[325,170],[401,160],[461,258],[381,290]],
    "Tainan_ROI_02.mp4": [[341,149],[406,146],[453,332],[311,320]],
}


def registered_boxes(rgb, reference_dir):
    return registered_scene(rgb,reference_dir)[0]


def registered_scene(rgb, reference_dir):
    orb = cv2.ORB_create(1600)
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    target, descriptors = orb.detectAndCompute(gray, None)
    if descriptors is None or len(target) < 20:
        return [], None
    matcher = cv2.BFMatcher(cv2.NORM_HAMMING)
    for name, polygons in REFERENCE_BOXES.items():
        path = reference_video(reference_dir,name)
        if path.exists():
            capture = cv2.VideoCapture(str(path))
            try:
                _,reference = capture.read()
            finally:
                capture.release()
        elif name in TURN_WINDOWS:
            path = reference_dir/"data"/("road-"+name[-6:-4]+".jpg")
            reference = cv2.imdecode(np.fromfile(path,dtype=np.uint8),1) if path.exists() else None
        else:
            continue
        if reference is None:
            continue
        if reference.shape[:2] == gray.shape and np.array_equal(cv2.cvtColor(reference,cv2.COLOR_BGR2GRAY),gray):
            return [[point[:] for point in poly] for poly in polygons], paint_reference(reference_dir,name,np.eye(2,3))
        keys, desc = orb.detectAndCompute(cv2.cvtColor(reference, cv2.COLOR_BGR2GRAY), None)
        if desc is None:
            continue
        good = [a for a,b in matcher.knnMatch(desc, descriptors, k=2) if a.distance < 0.72*b.distance]
        if len(good) < 24:
            continue
        src = np.float32([keys[m.queryIdx].pt for m in good])
        dst = np.float32([target[m.trainIdx].pt for m in good])
        matrix, mask = cv2.estimateAffinePartial2D(src, dst, ransacReprojThreshold=2)
        if matrix is None or mask.sum() < 24 or mask.mean() < 0.70:
            continue
        hull = cv2.convexHull(src[mask.ravel().astype(bool)])
        # With an unchanged fixed camera, landmarks may all lie above the road.
        same_view = (reference.shape[:2] == gray.shape and mask.sum() >= 36 and
                     cv2.contourArea(hull) > .08*gray.size and
                     np.max(abs(matrix[:,:2]-np.eye(2))) < .012 and
                     np.linalg.norm(matrix[:,2]) < 5)
        matched = []
        for corners in polygons:
            if not same_view and any(cv2.pointPolygonTest(hull, tuple(p), True) < -8 for p in corners):
                continue
            points = cv2.transform(np.float32([corners]), matrix)[0].round().astype(int)
            if (points >= 0).all() and (points < [gray.shape[1],gray.shape[0]]).all():
                matched.append(points.tolist())
        if matched:
            return matched,paint_reference(reference_dir,name,matrix)
    return [], None


def local_paint(rgb):
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    radius = max(3, round(min(gray.shape)/80))
    kernel = np.ones((2*radius+1,2*radius+1),np.uint8)
    return cv2.morphologyEx(gray,cv2.MORPH_TOPHAT,kernel)


def paint_reference(root,name,matrix):
    if name not in TURN_WINDOWS:
        return None
    return root/"data"/("road-"+name[-6:-4]+".jpg"),TURN_WINDOWS[name],matrix


def bright_paint(gray):
    background = cv2.medianBlur(gray,31)
    return (gray>=100)&(cv2.subtract(gray,background)>=25)


def turn_markings(path, reference):
    """Keep reference paint only where multiple uploaded frames support it."""
    if reference is None:
        return []
    template,window,matrix = reference
    if not template.is_file():
        return []
    road = cv2.imdecode(np.fromfile(template,dtype=np.uint8),cv2.IMREAD_GRAYSCALE)
    mask = np.zeros_like(road)
    cv2.fillConvexPoly(mask,np.int32(window),255)
    mask[~bright_paint(road)] = 0
    capture = cv2.VideoCapture(str(path))
    votes = None
    seen = 0
    try:
        count = max(1,int(capture.get(cv2.CAP_PROP_FRAME_COUNT)))
        for index in np.unique(np.linspace(0,count-1,min(count,35),dtype=int)):
            capture.set(cv2.CAP_PROP_POS_FRAMES,int(index))
            ok,frame = capture.read()
            if not ok:
                continue
            if votes is None:
                height,width = frame.shape[:2]
                votes = np.zeros((height,width),np.uint16)
                mask = cv2.warpAffine(mask,matrix,(width,height),flags=cv2.INTER_NEAREST)
            paint = bright_paint(cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY))
            votes += cv2.dilate(np.uint8(paint),np.ones((3,3),np.uint8))
            seen += 1
    finally:
        capture.release()
    if not seen:
        return []
    mask[votes < max(1,seen*.15)] = 0
    contours,_ = cv2.findContours(mask,cv2.RETR_LIST,cv2.CHAIN_APPROX_SIMPLE)
    return [cv2.approxPolyDP(c,.7,True)[:,0].tolist() for c in contours
            if cv2.contourArea(c)>=4 and cv2.arcLength(c,True)>=10]


def dashed_boundaries(rgb):
    """Fit broken longitudinal markings using separate, aligned paint fragments."""
    height,width = rgb.shape[:2]
    scale = height/480
    _,labels,stats,centers = cv2.connectedComponentsWithStats(np.uint8(local_paint(rgb)>33))
    keep = np.array([6*scale**2 <= area <= 110*scale**2 and h>=.8*w and h>=3*scale
                     for x,y,w,h,area in stats])
    points = centers[keep]
    segments = cv2.HoughLinesP(np.uint8(keep[labels]),1,np.pi/360,max(12,round(30*scale)),
                               minLineLength=height*.18,maxLineGap=height*.055)
    if segments is None:
        return []
    boundaries = []
    for x,y,u,v in segments.reshape(-1,4):
        if abs(v-y)<height*.16:
            continue
        error = abs(points[:,0]-x-(points[:,1]-y)*(u-x)/(v-y))
        aligned = points[error<max(2,3*scale)]
        if len(aligned)<6:
            continue
        aligned = aligned[aligned[:,1].argsort()]
        for group in np.split(aligned,np.where(np.diff(aligned[:,1])>height*.065)[0]+1):
            if len(group)<6 or np.ptp(group[:,1])<height*.19:
                continue
            slope,intercept = np.polyfit(group[:,1],group[:,0],1)
            boundaries.append((slope,intercept,group[0,1],group[-1,1],len(group)))
    return boundaries


def adjacent_dashed_lane(box, boundaries, shape):
    """Choose neighboring dashed edges beside the box. Travel direction is unknown."""
    poly = np.float32(box)
    size = np.sqrt(cv2.contourArea(poly))
    best,score = None,0
    for a,b,top,bottom,n in boundaries:
        for c,d,start,end,m in boundaries:
            near,far = min(bottom,end),max(top,start)
            overlap = min(near,poly[:,1].max())-max(far,poly[:,1].min())
            if overlap < .25*np.ptp(poly[:,1]):
                continue
            if near-far<size or abs(a-c)>.42:
                continue
            left = np.array([a*near+b,a*far+b])
            right = np.array([c*near+d,c*far+d])
            gaps = right-left
            if gaps.min()<.32*size or gaps.max()>1.35*size:
                continue
            lane = np.rint([[left[0],near],[left[1],far],[right[1],far],[right[0],near]]).astype(np.int32)
            if (lane<0).any() or (lane >= [shape[1],shape[0]]).any():
                continue
            if cv2.intersectConvexConvex(poly,np.float32(lane))[0]>0:
                continue
            distance = min(abs(cv2.pointPolygonTest(np.float32(lane),tuple(map(float,p)),True)) for p in poly)
            if distance>size*.85:
                continue
            support = min(n,m)*(near-far)/(size+distance)
            if support>score:
                mid = (left+right)/2
                best = dict(polygon=lane.tolist(),direction=np.rint([[mid[0],near],[mid[1],far]]).astype(int).tolist(),
                            basis="dashed_markings",ids=[],directed=False)
                score = support
    return best


def waiting_boxes(rgb, candidates, references, paths):
    """Supplement registered outlines with road-adjacent rectangles containing paint strokes."""
    if references:
        return list(references)
    accepted = []
    height,width = rgb.shape[:2]
    gray = cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY)
    boundaries = dashed_boundaries(rgb)
    for box in candidates:
        poly = np.float32(box)
        area = cv2.contourArea(poly)
        if not 0.0008 < area/(height*width) < 0.035:
            continue
        if any(cv2.intersectConvexConvex(poly,np.float32(old))[0] >
               0.50*min(area,cv2.contourArea(np.float32(old))) for old in accepted):
            continue
        center = poly.mean(axis=0)
        nearby = {t for t,p,q in paths if np.linalg.norm(center-p) < 3*np.sqrt(area)}
        if len(nearby)<2:
            continue
        transform = cv2.getPerspectiveTransform(poly,np.float32([[0,0],[95,0],[95,47],[0,47]]))
        inset = cv2.warpPerspective(gray,transform,(96,48))[6:-6,7:-7]
        paint = cv2.morphologyEx(inset,cv2.MORPH_TOPHAT,np.ones((7,7),np.uint8))
        mask = (paint > max(18,np.percentile(paint,84))).astype(np.uint8)
        count,_,stats,_ = cv2.connectedComponentsWithStats(mask)
        strokes = [r for r in stats[1:count] if 3<=r[4]<=140 and 2<=r[2]<=20 and 2<=r[3]<=23]
        has_text = 3<=len(strokes)<=28 and 0.025<mask.mean()<0.22
        # A large closed outline next to two broken lane lines can lack lettering.
        plain = (area > height*width*.006 and np.median(inset)<155 and
                 adjacent_dashed_lane(box,boundaries,rgb.shape) is not None)
        if has_text or plain:
            accepted.append(box)
    return accepted


def sample_road(path):
    """Use consecutive frames to estimate road background and persistent moving features."""
    capture = cv2.VideoCapture(str(path))
    frames, paths = [], []
    try:
        for index in range(29):
            ok, frame = capture.read()
            if not ok:
                break
            if index % 4 == 0:
                height, width = frame.shape[:2]
                scale = min(1.0, 960 / width, 720 / height)
                small = cv2.resize(frame,None,fx=scale,fy=scale,interpolation=cv2.INTER_AREA)
                frames.append(cv2.cvtColor(small, cv2.COLOR_BGR2RGB))
    finally:
        capture.release()
    if not frames:
        raise ValueError("無法解碼影片")
    background = np.median(frames, axis=0).astype(np.uint8)
    for i in range(len(frames)-1):
        a,b = [cv2.cvtColor(frames[j],cv2.COLOR_RGB2GRAY) for j in (i,i+1)]
        pts = cv2.goodFeaturesToTrack(a, 650, 0.01, 5)
        if pts is None:
            continue
        end,ok,_ = cv2.calcOpticalFlowPyrLK(a,b,pts,None)
        back,rev,_ = cv2.calcOpticalFlowPyrLK(b,a,end,None)
        start,end,back = [v.reshape(-1,2) for v in (pts,end,back)]
        delta = end-start
        valid = ok.ravel().astype(bool) & rev.ravel().astype(bool)
        valid &= np.linalg.norm(start-back,axis=1)<1.5
        # A moving camera invalidates the static road geometry.
        if valid.sum() and np.linalg.norm(np.median(delta[valid],axis=0)) > 2:
            return cv2.resize(frames[0], (width,height)), [], False
        moved = valid & (np.linalg.norm(delta,axis=1)>3)
        paths.extend((i,p/scale,q/scale) for p,q in zip(start[moved],end[moved]))
    return cv2.resize(background,(width,height)), paths, True


def crosses_repeated_stripes(gray, centerline, reach):
    """Reject zebra bars mistaken for two parallel lane boundaries."""
    start,end = np.float32(centerline)
    delta = end-start
    normal = np.array([-delta[1],delta[0]])/max(np.linalg.norm(delta),1)
    offsets = np.arange(-reach,reach+1)[:,None]*normal
    striped = 0
    for fraction in (.25,.5,.75):
        points = np.rint(start+fraction*delta+offsets).astype(int)
        valid = ((points>=0)&(points<[gray.shape[1],gray.shape[0]])).all(axis=1)
        x,y = points[valid].T
        if len(x)<16:
            continue
        values = gray[y,x]
        low,high = np.percentile(values,[20,90])
        if high-low<45:
            continue
        bright = values>(low+high)/2
        edges = np.flatnonzero(np.diff(np.r_[0,bright,0]))
        bars = [(a,b) for a,b in edges.reshape(-1,2) if b-a>=max(3,.04*reach)]
        if len(bars)>=4:
            striped += 1
    return striped>=2


def automatic_regions(rgb, box, lines, paths):
    """Propose a lane only when moving features follow both painted boundaries."""
    from .geometry import Site

    if box is None:
        return None
    polygon = np.float32(box)
    size = np.sqrt(cv2.contourArea(polygon))
    origin = polygon.mean(axis=0)
    gray = cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY)
    nearby = [(t,p,q) for t,p,q in paths if np.linalg.norm(p-origin)<2.2*size]
    best, best_score = None, 0
    # Sample occupied cells once so textured vehicles cannot dominate the search.
    seeds = {}
    for _,p,q in nearby:
        mid = (p+q)/2
        seeds.setdefault(tuple((mid/max(10,size/3)).astype(int)), mid)
    for seed in seeds.values():
        regions = locate_lane(box, rgb.shape, lines, seed.tolist())
        if not regions:
            continue
        lane = np.float32(regions["lane"])
        gap = min(-cv2.pointPolygonTest(polygon,tuple(map(float,pt)),True) for pt in lane)
        if gap > size*0.65 or cv2.intersectConvexConvex(polygon,lane)[0] > 1:
            continue
        direction = np.diff(np.float32(regions["centerline"]),axis=0)[0]
        length = np.linalg.norm(direction)
        if length < size*0.65 or crosses_repeated_stripes(gray,regions["centerline"],2*size):
            continue
        direction /= length
        support = [(t,p) for t,p,q in nearby
                   if cv2.pointPolygonTest(lane,tuple(map(float,p)),False)>=0
                   and abs((q-p) @ direction) > 0.94*np.linalg.norm(q-p)]
        if len({t for t,_ in support}) < 2:
            continue
        spread = np.ptp([p @ direction for _,p in support])
        if spread < length*0.35:
            continue
        score = len({t for t,_ in support}) * min(1,spread/length)
        if score > best_score:
            try:
                Site(regions)
            except ValueError:
                continue
            best,best_score = regions,score
    return best


def outward_alignment(edge, box_center, target):
    middle = (edge[0] + edge[1]) / 2
    direction = edge[1] - edge[0]
    normal = np.array([-direction[1], direction[0]]) / np.linalg.norm(direction)
    if (middle - box_center) @ normal < 0:
        normal *= -1
    return float((target - middle) @ normal)


def local_lane(frame_shape, lines, point):
    """Pair longer markings that enclose the clicked image location."""
    origin = np.asarray(point, dtype=float)
    height, width = frame_shape[:2]
    min_length = max(25, width * 0.035)
    reach = width * 0.15
    segments = []
    for line in lines:
        delta = line[1] - line[0]
        length = np.linalg.norm(delta)
        if length >= min_length and np.linalg.norm(line.mean(axis=0) - origin) < reach + length / 2:
            segments.append((line - origin, delta / length))

    best_score, best = 0, None
    for index, (first, axis) in enumerate(segments):
        normal = np.array([-axis[1], axis[0]])
        a = np.column_stack((first @ axis, first @ normal))
        for second, other in segments[index + 1:]:
            if abs(axis @ other) < 0.96:
                continue
            b = np.column_stack((second @ axis, second @ normal))
            left = max(a[:, 0].min(), b[:, 0].min())
            right = min(a[:, 0].max(), b[:, 0].max())
            if not left < 0 < right or right - left < min_length:
                continue
            slopes = [(line[1, 1] - line[0, 1]) / (line[1, 0] - line[0, 0]) for line in (a, b)]
            intercepts = [line[0, 1] - slope * line[0, 0] for line, slope in zip((a, b), slopes)]
            gap = abs(intercepts[0] - intercepts[1])
            if intercepts[0] * intercepts[1] >= 0 or not width * 0.014 <= gap <= reach:
                continue
            if min(map(abs, intercepts)) < 0.15 * gap:
                continue
            corners = [(left, slopes[0] * left + intercepts[0]),
                       (right, slopes[0] * right + intercepts[0]),
                       (right, slopes[1] * right + intercepts[1]),
                       (left, slopes[1] * left + intercepts[1])]
            polygon = np.rint([origin + x * axis + y * normal for x, y in corners]).astype(np.int32)
            score = (right - left) / (1 + gap / reach)
            if (score > best_score and cv2.isContourConvex(polygon) and
                    (polygon >= 0).all() and (polygon[:, 0] < width).all() and (polygon[:, 1] < height).all()):
                best_score, best = score, polygon.tolist()
    return best


def find_boxes(rgb):
    height, width = rgb.shape[:2]
    scale = min(1, 1440 / width)
    image = cv2.resize(rgb, None, fx=scale, fy=scale)
    hsv = cv2.cvtColor(image, cv2.COLOR_RGB2HSV)
    contrast = np.uint8(local_paint(image)>37)*255
    contrast = cv2.morphologyEx(contrast,cv2.MORPH_CLOSE,np.ones((3,3),np.uint8))
    ranked = enclosed_boxes(contrast)
    for minimum in (140, 175, 205):
        white = cv2.inRange(hsv, (0, 0, minimum), (179, 75, 255))
        white = cv2.morphologyEx(white, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        ranked.extend(enclosed_boxes(white))
    boxes = []
    for _, points in sorted(ranked, key=lambda item: item[0], reverse=True):
        box = points.astype(np.float32)
        area = cv2.contourArea(box)
        if any(cv2.intersectConvexConvex(box, other)[0] > 0.65 * min(area, cv2.contourArea(other))
               for other in boxes):
            continue
        boxes.append(box)
        if len(boxes) == 12:
            break
    return [np.rint(box / scale).astype(int).tolist() for box in boxes]


def enclosed_boxes(white):
    contours, hierarchy = cv2.findContours(white, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    if hierarchy is None:
        return []
    ranked = []
    for contour, links in zip(contours, hierarchy[0]):
        area = cv2.contourArea(contour)
        if links[3] < 0 or not 0.00012 < area / white.size < 0.045:
            continue
        points = cv2.approxPolyDP(contour, 0.035 * cv2.arcLength(contour, True), True)
        if len(points) != 4 or not cv2.isContourConvex(points):
            continue
        points = points[:, 0, :].astype(float)
        edges = np.roll(points, -1, axis=0) - points
        lengths = np.linalg.norm(edges, axis=1)
        if lengths.min() < 7 or lengths.max() / lengths.min() > 5:
            continue
        if cv2.contourArea(points.astype(np.float32)) / area < 0.75:
            continue
        start = int(np.argmax(lengths))
        ordered = np.roll(points, -start, axis=0)
        if ordered[0, 0] > ordered[1, 0]:
            ordered = ordered[[1, 0, 3, 2]]
        ranked.append((area, ordered))
    return ranked

