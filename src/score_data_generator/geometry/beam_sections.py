"""Count distinct painted bands cut by a line in a common 2D coordinate frame."""

def beam_levels_at(polygons, x: float) -> int:
    intervals = []
    for points in polygons:
        ys = []
        for first, second in zip(points, points[1:] + points[:1]):
            left, right = sorted((first[0], second[0]))
            if not left - 1e-7 <= x <= right + 1e-7:
                continue
            if abs(second[0] - first[0]) <= 1e-9:
                if abs(x - first[0]) <= 1e-7:
                    ys.extend((first[1], second[1]))
            else:
                amount = (x - first[0]) / (second[0] - first[0])
                ys.append(first[1] + amount * (second[1] - first[1]))
        if ys:
            intervals.append((min(ys), max(ys)))
    merged = []
    for low, high in sorted(intervals):
        if merged and low <= merged[-1][1] + 1e-6:
            merged[-1] = merged[-1][0], max(high, merged[-1][1])
        else:
            merged.append((low, high))
    return len(merged)
