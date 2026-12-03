from math import exp

from .analysis import Analysis, Vehicle
from .geometry import Site

CONFIG = dict(box=[[0, 0], [3, 0], [3, 2.4], [0, 2.4]],
              buffer=[[3, 0], [7, 0], [7, 2.4], [3, 2.4]],
              lane=[[4.5, -9], [8, -9], [8, 12], [4.5, 12]],
              centerline=[[6.2, -9], [6.2, 12]], bike_area=1.2)
SCENARIOS = {"正常": (4, 0), "尖峰": (6, 2), "嚴重溢流": (7, 5)}


def run_simulation(scenario):
    inside, outside = SCENARIOS[scenario]
    engine = Analysis(Site(CONFIG))
    box = [(x, y) for y in (0.55, 1.75) for x in (0.5, 1.5, 2.5)] + [(1.5, 1.15)]
    buffer = [(3.6, 0.65), (4.5, 1.65), (5.4, 0.65), (6.2, 1.65), (6.7, 0.65)]
    parking = box[:inside] + buffer[:outside]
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
    return engine.result("simulation", scenario, "合成固定週期",
                         dict(duration_limit_s=45, sample_hz=10, waiting_windows_s=[[0, 10], [15, 25], [30, 40]]))

