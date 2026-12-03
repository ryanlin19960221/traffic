from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from math import floor, sqrt

import numpy as np


@dataclass(frozen=True)
class Vehicle:
    id: int
    kind: str
    x: float
    y: float

    @property
    def point(self):
        return self.x, self.y


def ttc(a, va, b, vb, radius=1.3):
    """First contact of circular footprints under constant velocity."""
    delta = np.asarray(a) - b
    velocity = np.asarray(va) - vb
    c = delta @ delta - radius ** 2
    if c <= 0:
        return 0.0
    speed_sq = velocity @ velocity
    approach = delta @ velocity
    discriminant = approach ** 2 - speed_sq * c
    if approach >= 0 or speed_sq == 0 or discriminant < 0:
        return None
    return float((-approach - sqrt(discriminant)) / speed_sq)


def phase_at(t, windows):
    return any(start <= t < end for start, end in windows)


class Analysis:
    def __init__(self, site, dwell=0.5, max_gap=0.6):
        self.site, self.dwell, self.max_gap = site, dwell, max_gap
        self.frames, self.points = [], []
        self.history = {}
        self.stopped = {}
        self.visits = {}
        self.departures = defaultdict(dict)
        self.events = {}
        self.active_ttc = {}
        self.pet_recent = {}
        self.seen = {}

    def velocity(self, vehicle, t):
        history = self.history.setdefault(vehicle.id, deque())
        history.append((t, vehicle.point))
        while t - history[0][0] > 0.65 and len(history) > 2:
            history.popleft()
        start, position = history[0]
        dt = t - start
        return (np.asarray(vehicle.point) - position) / dt if dt >= 0.15 else None

    def step(self, t, vehicles, waiting):
        if self.frames and t <= self.frames[-1]["time_s"]:
            raise ValueError("時間戳須遞增")
        gap = bool(self.frames and t - self.frames[-1]["time_s"] > self.max_gap)
        if gap:
            self.departures.clear()
            self.active_ttc.clear()
        current = {v.id: v for v in vehicles}
        for track in self.history.keys() - current.keys():
            self.history.pop(track)
            self.stopped.pop(track, None)
        if gap:
            self.history.clear()
            self.stopped.clear()
        speeds = {v.id: self.velocity(v, t) for v in vehicles}
        bikes = [v for v in vehicles if v.kind == "motorcycle" and self.site.contains("box", v.point)]
        candidates = []
        for v in vehicles:
            self.seen[v.id] = v.kind
            speed = speeds[v.id]
            self.points.append(dict(time_s=t, id=v.id, kind=v.kind, x_m=v.x, y_m=v.y))
            if (waiting and v.kind == "motorcycle" and v not in bikes
                    and self.site.contains("buffer", v.point)
                    and speed is not None and np.linalg.norm(speed) < 2 / 3.6):
                if t - self.stopped.setdefault(v.id, t) >= self.dwell - 1e-9:
                    candidates.append(v)
            else:
                self.stopped.pop(v.id, None)
        capacity = self.site.capacity
        proxy = len(bikes) > capacity or bool(candidates)
        overflow = bool(waiting and len(bikes) >= capacity and candidates)
        lanes = [v for v in vehicles if v.kind in ("car", "bus", "truck") and self.site.contains("lane", v.point)]
        offsets = [self.site.offset(v.point) for v in lanes]
        active = {}
        for car in lanes if overflow else []:
            for bike in candidates:
                a, b = speeds[car.id], speeds[bike.id]
                if a is None or b is None:
                    continue
                value = ttc(car.point, a, bike.point, b, radius=1.7 if car.kind in ("bus","truck") else 1.3)
                if value is None or value >= 1.5:
                    continue
                pair = car.id, bike.id
                key = self.active_ttc.get(pair, ("TTC", pair, t))
                active[pair] = key
                if key not in self.events or value < self.events[key]["seconds"]:
                    self.events[key] = dict(metric="TTC", time_s=t, seconds=value,
                                            track_a=car.id, track_b=bike.id, x_m=bike.x, y_m=bike.y)
        self.active_ttc = active
        self.update_pet(t, current, gap)
        self.frames.append(dict(time_s=t, waiting=waiting, box_bikes=len(bikes),
                                buffer_bikes=len(candidates) if waiting else None,
                                saturation_pct=100 * len(bikes) / capacity if capacity else None,
                                oi_sample=proxy if waiting else None, overflow=overflow if waiting else None,
                                lane_vehicles=len(lanes), mean_offset_m=float(np.mean(offsets)) if offsets else None))

    def update_pet(self, t, current, gap):
        # Observe departures only when the same track is visible in a different cell.
        cells = {tid: (floor(v.x), floor(v.y)) for tid, v in current.items()
                 if self.site.contains("buffer", v.point) or self.site.contains("lane", v.point)}
        if not gap:
            for tid, cell in self.visits.items():
                if tid in current and cells.get(tid) != cell:
                    self.departures[cell][tid] = (t, current[tid].kind)
            for tid, cell in cells.items():
                if self.visits.get(tid) == cell or tid not in self.previous_ids:
                    continue
                for other, (exit_time, kind) in self.departures.get(cell, {}).items():
                    if other == tid or kind == current[tid].kind or ((kind == "motorcycle") ==
                            (current[tid].kind == "motorcycle")):
                        continue
                    if any(peer != tid and other_cell == cell for peer, other_cell in cells.items()):
                        continue
                    value = t - exit_time
                    if not 0 < value < 1.5:
                        continue
                    pair = tuple(sorted((other, tid)))
                    last, key = self.pet_recent.get(pair, (-10, None))
                    if t - last > 1.5:
                        key = ("PET", pair, t)
                    self.pet_recent[pair] = t, key
                    if key not in self.events or value < self.events[key]["seconds"]:
                        self.events[key] = dict(metric="PET", time_s=t, seconds=value,
                                                track_a=other, track_b=tid,
                                                x_m=cell[0] + 0.5, y_m=cell[1] + 0.5)
        self.departures = defaultdict(dict, {cell: recent for cell, times in self.departures.items()
                                             if (recent := {i: v for i, v in times.items() if t-v[0] < 1.5})})
        self.visits = cells
        self.previous_ids = current.keys()

    previous_ids = ()

    def result(self, mode, source, phase_source, metadata=None):
        if not self.frames:
            raise ValueError("來源沒有可分析的影格")
        eligible = [f for f in self.frames if f["waiting"]]
        offsets = [f["mean_offset_m"] for f in self.frames if f["mean_offset_m"] is not None]
        events = sorted(self.events.values(), key=lambda event: event["time_s"])
        duration = sum(b["time_s"] - a["time_s"] for a, b in zip(self.frames, self.frames[1:])
                       if b["time_s"] - a["time_s"] <= self.max_gap)
        totals = [f["box_bikes"] + f["buffer_bikes"] for f in eligible]
        ratios = [100 * f["buffer_bikes"] / n if n else 0 for f, n in zip(eligible, totals)]
        windows = self.site.config.get("waiting_windows", (metadata or {}).get("waiting_windows_s", []))
        phase_samples = [[] for _ in windows]
        phase = 0
        for frame in eligible:
            while phase < len(windows) and frame["time_s"] >= windows[phase][1]:
                phase += 1
            if phase < len(windows) and frame["time_s"] >= windows[phase][0]:
                phase_samples[phase].append(frame["oi_sample"])
        phase_oi = [100 * sum(samples) / len(samples) for samples in phase_samples if samples]
        counts = Counter(e["metric"] for e in events)
        return dict(schema_version=1, mode=mode, source=source, phase_source=phase_source,
                    metadata=metadata or {}, config=self.site.config,
                    summary=dict(area_m2=self.site.zones["box"].area, capacity=self.site.capacity,
                                 oi_pct=100 * sum(f["oi_sample"] for f in eligible) / len(eligible) if eligible else None,
                                 confirmed_overflow_frames=sum(f["overflow"] for f in eligible) if eligible else None,
                                 eligible_frames=len(eligible), frames=len(self.frames),
                                 p85_phase_oi_pct=float(np.percentile(phase_oi, 85)) if phase_oi else None,
                                 p85_buffer_share_pct=float(np.percentile(ratios, 85)) if ratios else None,
                                 peak_waiting_bikes=max(totals) if totals else None,
                                 observed_s=duration, ttc_events=counts["TTC"] if eligible else None,
                                 pet_events=counts["PET"],
                                 ttc_per_hour=3600 * counts["TTC"] / duration if duration and eligible else None,
                                 lane_capacity_veh_h=self.site.lane_capacity,
                                 offset_m=float(np.mean(offsets)) if offsets else None,
                                 unique_tracks=dict(Counter(self.seen.values()))),
                    frames=self.frames, events=events, tracks=self.points)

