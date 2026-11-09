"""Data-driven SVG scenes. Labels come only from the caller's supplied text."""
import math
import re

from ..kit import MG, R, T, L, INK, SKY, HAIR, PLUM, WHITE, tr


def validate(prefix, items, reveal):
    if not re.fullmatch(r"[A-Za-z][\w-]*", prefix):
        raise ValueError("template prefix must be an SVG identifier")
    if not items or len(items) != len(reveal) or len(items) > 8:
        raise ValueError("template needs 1..8 items and one reveal per item")
    for item in items:
        for field in ("label", "text"):
            if not isinstance(item.get(field), str):
                raise ValueError("template labels and text must be supplied strings")


def span(cue, reveal):
    start = cue.w(reveal["sentence"], reveal["word"])
    end = cue.e(reveal["sentence"])
    if end <= start:
        raise ValueError("template reveal must span its spoken line")
    return start, end


def parts(svg, motion, data):
    return {"svg": lambda: svg, "motion": motion, "canvas": (1280, 720), "facts": data.get("facts", [])}


def bars(prefix, data, reveal):
    """Single, range, stacked or ranked bars on one caller-specified scale."""
    items = data["items"]
    validate(prefix, items, reveal)
    variant = data.get("variant", "single")
    if variant not in {"single", "range", "stacked", "ranked"}:
        raise ValueError("unknown bar variant")
    maximum = float(data["max"])
    if not math.isfinite(maximum) or maximum <= 0:
        raise ValueError("bar maximum must be finite and positive")
    rows = list(zip(items, reveal))
    if variant == "ranked":
        rows.sort(key=lambda row: float(row[0]["value"]), reverse=True)
    svg, ids, total = [], [], 0.0
    for index, (item, cue) in enumerate(rows):
        value = float(item["value"])
        low, high = (float(item["low"]), float(item["high"])) if variant == "range" else (0, value)
        if not 0 <= low <= high <= maximum or not math.isfinite(high):
            raise ValueError("bar values must lie inside the supplied scale")
        x, y = 80, 220 + index * 64
        if variant == "range":
            x += 1100 * low / maximum
        if variant == "stacked":
            x += 1100 * total / maximum
            y = 330
            total += value
            if total > maximum:
                raise ValueError("stacked total exceeds the supplied scale")
        eid = f"{prefix}-bar{index}"
        width = round(1100 * (high - low) / maximum, 4)
        color = item.get("color", SKY)
        svg.append(MG(eid, R(round(x, 4), y, width, 34, color, r=2), origin="0% 50%"))
        label_y = 150 + index * 40 if variant == "stacked" else y - 10
        svg += [T(80, label_y, item["label"], 24, INK, 600),
                T(1180, label_y, item["text"], 24, INK, 700, "end")]
        ids.append((eid, cue))
    def motion(c):
        tracks = []
        for eid, cue in ids:
            start, end = span(c, cue)
            tracks += [tr(eid, "sx", (start, 0), (end, 1, "l"))]
        return tracks, [], (0, 0, 1280, 720)
    return parts("".join(svg), motion, data)


def unit_grid(prefix, data, reveal):
    """Unit grid or percent waffle, including the fractional final unit."""
    validate(prefix, [data], reveal)
    total, active = data["total"], float(data["active"])
    if not isinstance(total, int) or not 1 <= total <= 400 or not 0 <= active <= total:
        raise ValueError("grid total must be 1..400; active must lie inside it")
    columns = data.get("columns", math.ceil(math.sqrt(total)))
    if not isinstance(columns, int) or not 1 <= columns <= total:
        raise ValueError("invalid grid columns")
    rows = math.ceil(total / columns)
    cell = min(46, 1000 / columns, 460 / rows)
    svg = [T(80, 110, data["label"], 28, INK, 700), T(1180, 110, data["text"], 28, INK, 700, "end")]
    ids = []
    for index in range(total):
        x, y = 80 + (index % columns) * cell, 180 + (index // columns) * cell
        tile = R(round(x, 4), round(y, 4), round(cell * 0.85, 4), round(cell * 0.85, 4), HAIR, r=2)
        svg.append(tile.replace("<rect ", f'<rect data-unit="{index}" ', 1))
        fraction = min(1, max(0, active - index))
        if fraction:
            eid = f"{prefix}-unit{index}"
            tile = R(round(x, 4), round(y, 4), round(cell * 0.85 * fraction, 4), round(cell * 0.85, 4), data.get("color", SKY), r=2)
            svg.append(MG(eid, tile.replace("<rect ", '<rect data-active="true" ', 1), origin="50% 100%"))
            ids.append((eid, fraction))
    def motion(c):
        start, end = span(c, reveal[0])
        tracks = []
        for index, (eid, fraction) in enumerate(ids):
            left = start + (end - start) * index / active
            right = start + (end - start) * (index + fraction) / active
            tracks.append(tr(eid, "sy", (left, 0), (right, 1, "l")))
        return tracks, [], (0, 0, 1280, 720)
    return parts("".join(svg), motion, data)


def time_axis(prefix, data, reveal):
    """Timeline intervals or Gantt rows, positioned on one time scale."""
    items = data["items"]
    validate(prefix, items, reveal)
    low, high = float(data["start"]), float(data["end"])
    if not math.isfinite(low) or not math.isfinite(high) or high <= low:
        raise ValueError("time axis needs a finite increasing range")
    variant = data.get("variant", "timeline")
    if variant not in {"timeline", "gantt"}:
        raise ValueError("unknown time-axis variant")
    svg, ids = [L(80, 620, 1180, 620, INK, 2, draw=False)], []
    for index, (item, cue) in enumerate(zip(items, reveal)):
        begin, end = float(item["start"]), float(item["end"])
        if not low <= begin <= end <= high:
            raise ValueError("interval lies outside time axis")
        x, width = 80 + 1100 * (begin - low) / (high - low), 1100 * (end - begin) / (high - low)
        y = 230 + index * 64
        eid = f"{prefix}-interval{index}"
        svg += [T(80, y - 10, item["label"], 24, INK, 600), T(1180, y - 10, item["text"], 24, INK, 700, "end"),
                MG(eid, R(round(x, 4), y, round(width, 4), 30, item.get("color", SKY), r=2), origin="0% 50%")]
        ids.append((eid, cue))
    def motion(c):
        tracks = []
        for eid, cue in ids:
            start, end = span(c, cue)
            tracks.append(tr(eid, "sx", (start, 0), (end, 1, "l")))
        return tracks, [], (0, 0, 1280, 720)
    return parts("".join(svg), motion, data)


def inference(prefix, text):
    """Plum overlay; caller supplies its exact wording."""
    return MG(prefix + "-inference", R(80, 640, 1120, 48, PLUM, r=8), T(104, 673, text, 24, WHITE, 700, on=PLUM))


def stamp(prefix, text, color=SKY):
    """Evidence stamp with caller-supplied wording."""
    return MG(prefix + "-stamp", R(80, 640, 1120, 48, WHITE, color, 2, r=8), T(104, 673, text, 24, color, 700, on=WHITE))
