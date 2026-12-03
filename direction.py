# --- direction.py ---
# Working out which way an access point lies from one slow turn on the spot,
# with the device held against your chest: your body soaks up signal from
# behind, so readings are stronger when you face the target. Pure maths.
#
# Readings are (angle, rssi), angle in degrees clockwise (turning right)
# from where the turn started. Rather than trusting the single strongest
# reading, which reflections and noise make jumpy, the whole circle is
# fitted with one smooth hump:  rssi = a + b*cos(angle) + c*sin(angle)

import math
import statistics

BIN = 15                 # degrees; readings are combined per bin so uneven rates don't skew the fit
MIN_BINS = 12            # at least half the circle must have been heard
MIN_READINGS = 25
GOOD = (8.0, 0.6)        # (swing in dB, share of the variation the hump explains)
FAIR = (4.0, 0.35)

def bins(readings):
    """[(bin centre angle, median rssi)] for the bins that have readings."""
    groups = {}
    for angle, rssi in readings:
        groups.setdefault(int(angle % 360 // BIN), []).append(rssi)
    return [(i * BIN + BIN / 2, statistics.median(v)) for i, v in sorted(groups.items())]

def _solve3(m, v):
    rows = [m[i] + [v[i]] for i in range(3)]
    for col in range(3):
        pivot = max(range(col, 3), key=lambda r: abs(rows[r][col]))
        if abs(rows[pivot][col]) < 1e-9:
            return None
        rows[col], rows[pivot] = rows[pivot], rows[col]
        for r in range(3):
            if r != col:
                k = rows[r][col] / rows[col][col]
                rows[r] = [a - k * b for a, b in zip(rows[r], rows[col])]
    return [rows[i][3] / rows[i][i] for i in range(3)]

def estimate(readings):
    """-> dict(quality "good"/"fair"/None, bearing, swing, fit, readings,
    reason, bins). bearing is only meaningful when quality isn't None."""
    points = bins(readings)
    out = {"quality": None, "bearing": None, "swing": 0.0, "fit": 0.0, "readings": len(readings),
           "bins": points, "reason": ""}
    if len(readings) < MIN_READINGS or len(points) < MIN_BINS:
        out["reason"] = "Not enough readings. Stay closer or turn more slowly."
        return out
    basis = [(1.0, math.cos(math.radians(a)), math.sin(math.radians(a))) for a, _ in points]
    values = [v for _, v in points]
    matrix = [[sum(b[i] * b[j] for b in basis) for j in range(3)] for i in range(3)]
    solved = _solve3(matrix, [sum(b[i] * v for b, v in zip(basis, values)) for i in range(3)])
    if solved is None:
        out["reason"] = "Readings only covered a narrow part of the turn."
        return out
    a, b, c = solved
    mean = sum(values) / len(values)
    total = sum((v - mean) ** 2 for v in values)
    left = sum((v - (a + b * p[1] + c * p[2])) ** 2 for v, p in zip(values, basis))
    out["swing"] = 2 * math.hypot(b, c)                      # strongest side minus weakest, in dB
    out["fit"] = max(0.0, 1 - left / total) if total > 0 else 0.0
    out["bearing"] = math.degrees(math.atan2(c, b)) % 360
    for name, (swing, fit) in (("good", GOOD), ("fair", FAIR)):
        if out["swing"] >= swing and out["fit"] >= fit:
            out["quality"] = name
            return out
    out["reason"] = ("The signal barely changed as you turned." if out["swing"] < FAIR[0]
                     else "The signal jumped around too much, probably reflections.")
    return out

def describe(bearing):
    """What to tell someone who is facing where they started."""
    b = bearing % 360
    if b <= 22 or b >= 338:
        return "Straight ahead"
    if 158 <= b <= 202:
        return "Behind you"
    side, amount = ("right", b) if b < 180 else ("left", 360 - b)
    return f"Turn {side} about {int(5 * round(amount / 5))}°"
