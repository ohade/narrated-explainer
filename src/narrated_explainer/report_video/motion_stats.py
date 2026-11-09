#!/usr/bin/env python3
"""Per-scene motion share of a build_motion.py page, from its timeline.

For each scene: seconds when at least one track or the camera is changing, as a share of the
scene's time, and the longest stretch with nothing changing. Usage: motion_stats.py PAGE.html
"""
import json
import re
import sys

s = open(sys.argv[1]).read()
tl = json.loads(re.search(r'<script[^>]*id="tl"[^>]*>(.*?)</script>', s, re.S).group(1))
D = tl["duration"]
starts = [tl["t"][sc["first"]][0] for sc in tl["scenes"]]
bounds = list(zip(starts, starts[1:] + [D]))
iv = []
for tr in tl["motion"]["tracks"]:
    for a, b in zip(tr["k"], tr["k"][1:]):
        if a[1] != b[1] and b[0] > a[0]:
            iv.append((a[0], b[0]))
for sc in tl["motion"]["scenes"]:
    for a, b in zip(sc["cam"], sc["cam"][1:]):
        if a[1] != b[1] and b[0] > a[0]:
            iv.append((a[0], b[0]))
worst = 0
for i, (a0, b0) in enumerate(bounds):
    cut = sorted((max(a0, a), min(b0, b)) for a, b in iv if b > a0 and a < b0)
    moving, gap, cur_end = 0.0, 0.0, a0
    merged = []
    for a, b in cut:
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    for a, b in merged:
        gap = max(gap, a - cur_end)
        moving += b - a
        cur_end = b
    gap = max(gap, b0 - cur_end)
    worst = max(worst, gap)
    print(f"scene {i + 1:2d} {tl['scenes'][i]['title'][:44]:44s} {b0 - a0:6.1f}s  moving {moving / (b0 - a0) * 100:4.0f}%  "
          f"longest still {gap:4.1f}s")
print(f"total {D:.1f}s; longest still stretch {worst:.1f}s")
