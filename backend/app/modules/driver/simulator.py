"""C05 位置模拟器基础：沿路线折线按固定周期生成可信模拟采样（source=SIMULATED）。

仅供开发/测试演示；生产环境拒绝模拟位置上传，真实导航由司机端上报。
"""

import itertools
from datetime import UTC, datetime, timedelta
from math import hypot

LOCATION_PERIOD_S = 5
COORD_SYSTEM = "GCJ02"


def interpolate(polyline: list[tuple[float, float]], count: int) -> list[tuple[float, float]]:
    """在折线上按路径长度等距取 count 个点（含首尾）。"""
    if count <= 0:
        return []
    first = tuple(polyline[0])
    if count == 1 or len(polyline) < 2:
        return [first] * count
    steps = []
    total = 0.0
    for start, end in itertools.pairwise(polyline):
        length = hypot(end[0] - start[0], end[1] - start[1])
        steps.append((start, end, length))
        total += length
    if total == 0:
        return [first] * count
    points = []
    index = 0
    walked = 0.0
    for i in range(count):
        target = total * i / (count - 1)
        while index < len(steps) - 1 and walked + steps[index][2] < target:
            walked += steps[index][2]
            index += 1
        start, end, length = steps[index]
        ratio = 0.0 if length == 0 else (target - walked) / length
        ratio = min(1.0, max(0.0, ratio))
        points.append(
            (
                round(start[0] + (end[0] - start[0]) * ratio, 7),
                round(start[1] + (end[1] - start[1]) * ratio, 7),
            )
        )
    return points


def simulated_samples(
    polyline: list[tuple[float, float]],
    count: int,
    *,
    start_at: datetime,
    period_s: int = LOCATION_PERIOD_S,
) -> list[dict]:
    """生成 count 条模拟位置：每 period_s 秒一条，source=SIMULATED，GCJ02。"""
    base = start_at.astimezone(UTC) if start_at.tzinfo else start_at.replace(tzinfo=UTC)
    return [
        {
            "longitude": lon,
            "latitude": lat,
            "coord_system": COORD_SYSTEM,
            "collected_at": (base + timedelta(seconds=i * period_s)).isoformat(),
            "source": "SIMULATED",
        }
        for i, (lon, lat) in enumerate(interpolate(polyline, count))
    ]
