"""Shared drawing and motion helpers for continuous explainer scenes.

Lead-owned. Scene modules do `from kit import *`, which brings in the narrated_core SVG helpers
(T, R, C, L, P, pill, card, waffle, check, cross, head, esc, tw), the colours (INK, SKY, SUN, CORAL,
TEAL, PLUM, ... and their _SOFT / _FG / _BG variants), build_motion's MG, guide and stroke_path,
and the track helpers below. Element ids must be unique across the whole page: prefix every id
with the scene's own prefix (s01-, s02-, ...).
"""
import math  # noqa: F401
import re
from .narrated_core import *  # noqa: F401,F403
from .build_motion import MG, guide, stroke_path  # noqa: F401


# ---------------------------------------------------------------------------
# Track helpers (times are seconds; ease names the segment that ends at a key)

def tr(el, p, *keys, fmt=None):
    d = dict(el=el, p=p, k=[list(k) for k in keys])
    if fmt:
        d["fmt"] = list(fmt)
    return d


def pop(el, t, s0=0.9, d=0.45):
    return [tr(el, "o", (t - 0.001, 0), (t + 0.16, 1, "o")), tr(el, "s", (t - 0.001, s0), (t + d, 1, "b"))]


def fade(el, t, d=0.45):
    return [tr(el, "o", (t - 0.001, 0), (t + d, 1, "o"))]


def rise(el, t, dy=28, d=0.55):
    return fade(el, t, d) + [tr(el, "ty", (t - 0.001, dy), (t + d, 0, "o"))]


def bez3(p0, p1, p2, p3, u):
    a = (1 - u) ** 3
    b = 3 * (1 - u) ** 2 * u
    c = 3 * (1 - u) * u ** 2
    e = u ** 3
    return (a * p0[0] + b * p1[0] + c * p2[0] + e * p3[0], a * p0[1] + b * p1[1] + c * p2[1] + e * p3[1])


def along(el, pts, t0, t1, n=14, ease_in_out=True):
    """tx/ty keys that follow a cubic Bezier given as four points, eased in and out."""
    xs, ys = [], []
    for j in range(n + 1):
        x = j / n
        u = x * x * (3 - 2 * x) if ease_in_out else x
        px, py = bez3(*pts, u)
        t = t0 + (t1 - t0) * x
        xs.append((round(t, 3), round(px, 1), "l"))
        ys.append((round(t, 3), round(py, 1), "l"))
    return xs, ys


def header(tag, title, fill, ink=WHITE):
    x = 40 + tw(tag, 24, False, 700) + 32 + 22
    return (R(0, 0, 1280, 96, WHITE, r=0, op=0.94) + pill(40, 28, tag, fill, ink, size=24, w=700)
            + T(round(x), 63, title, 40, INK, 700, on=WHITE))


def with_id(svg, eid):
    """Give the first element of an SVG snippet an id."""
    return re.sub(r"^<(\w+) ", lambda m: f'<{m.group(1)} id="{eid}" ', svg, count=1)
