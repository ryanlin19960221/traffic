import math

import cv2
import numpy as np
from shapely.geometry import LineString, Point, Polygon


def coordinates(values, minimum):
    points = np.asarray(values, dtype=float)
    if points.ndim != 2 or points.shape[1] != 2 or len(points) < minimum or not np.isfinite(points).all():
        raise ValueError(f"至少需要 {minimum} 個有效的二維座標")
    return points


def project(matrix, point):
    x, y, w = matrix @ [*point, 1]
    if abs(w) < 1e-9:
        raise ValueError("座標落在投影地平線")
    return float(x / w), float(y / w)


def box_scale(box):
    """Use the shorter opposite-edge pair as the one-metre image reference."""
    points = coordinates(box, 4)
    if len(points) != 4 or not cv2.isContourConvex(np.float32(points)):
        raise ValueError("比例基準需有四個依序排列的待轉格角點")
    edges = np.linalg.norm(np.roll(points,-1,axis=0)-points,axis=1)
    sides = sorted([(edges[0]+edges[2])/2, (edges[1]+edges[3])/2])
    if sides[0] <= 0:
        raise ValueError("待轉格寬度不足以建立比例")
    ratio = 1.0 / float(sides[0])
    return dict(width_m=1.0, length_m=float(sides[1]*ratio), m_per_px=ratio,
                area_m2=float(cv2.contourArea(np.float32(points))*ratio**2),
                origin_px=points[0].tolist())


class Site:
    def __init__(self, config, calibrated=False):
        self.config = config
        self.matrix = np.eye(3)
        if calibrated:
            image = coordinates(config["image_points"], 4)
            ground = coordinates(config["ground_points"], 4)
            if len(image) != len(ground):
                raise ValueError("像素與公尺校準點數須一致")
            self.matrix, _ = cv2.findHomography(image, ground)
            if self.matrix is None or not np.isfinite(self.matrix).all() or np.linalg.matrix_rank(self.matrix) < 3:
                raise ValueError("校準點退化，請使用分散且不共線的地面點")
            self.rmse_m = float(np.sqrt(np.mean(np.sum(
                (np.array([project(self.matrix, p) for p in image]) - ground) ** 2, axis=1))))
        self.zones = {}
        for name in ("box", "buffer", "lane"):
            zone = Polygon([project(self.matrix, p) for p in coordinates(config[name], 3)])
            if not zone.is_valid or zone.area <= 0:
                raise ValueError(f"{name} 區域必須為有效的簡單多邊形")
            self.zones[name] = zone
        if self.zones["box"].intersection(self.zones["buffer"]).area > 1e-6:
            raise ValueError("待轉區與緩衝區的內部不可重疊")
        self.centerline = LineString([project(self.matrix, p) for p in coordinates(config["centerline"], 2)])
        if self.centerline.length <= 0:
            raise ValueError("車道中心線需要不同的端點")
        area = float(config.get("bike_area", 1.2))
        if not math.isfinite(area) or area <= 0:
            raise ValueError("機車基準面積須大於零")
        self.capacity = math.floor(self.zones["box"].area / area + 1e-10)
        self.lane_capacity = None
        if (lane_timing := config.get("lane_timing")) is not None:
            saturation, green, cycle = (float(lane_timing[key]) for key in
                                        ("saturation_flow_veh_h", "effective_green_s", "cycle_s"))
            if not all(map(math.isfinite, (saturation, green, cycle))) or not (
                    saturation > 0 and cycle > 0 and 0 <= green <= cycle):
                raise ValueError("請提供有效的飽和流率、有效綠燈與週期")
            self.lane_capacity = saturation * (green / cycle)

    def contains(self, zone, point):
        return self.zones[zone].covers(Point(point))

    def offset(self, point):
        return self.centerline.distance(Point(point))

