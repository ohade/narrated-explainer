#!/usr/bin/env python3
"""CRAFT text gate and deterministic OpenCV outline/skeleton path ordering.

Run with the project's illustration venv. No model is downloaded at runtime.
CRAFT preprocessing and ordering design: vendor/whiteboard-animator/NOTICE.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

MODEL = Path(__file__).resolve().parent / "models/craft.onnx"
MODEL_SHA = "57bd181360c9fb156ae6ca34160c3bd11fe437c3d140642174024c6604b86a0b"


def model_session(model=MODEL):
    """Load the reviewed dynamic graph with its upstream CPU inference runtime."""
    import onnxruntime as ort
    data = Path(model).read_bytes()
    if hashlib.sha256(data).hexdigest() != MODEL_SHA:
        raise ValueError("CRAFT text detector hash does not match the reviewed model")
    ort.disable_telemetry_events()
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    try:
        session = ort.InferenceSession(data, sess_options=options, providers=["CPUExecutionProvider"])
    except Exception as error:
        raise ValueError("CRAFT model could not load: " + str(error)[:250]) from error
    if len(session.get_inputs()) != 1:
        raise ValueError("CRAFT model must have exactly one image input")
    return session


def detect_text(image, model):
    import cv2
    import numpy as np
    session = model_session(model)
    height, width = image.shape[:2]
    scale = 640 / max(height, width)
    rows, cols = max(32, int(height * scale) // 32 * 32), max(32, int(width * scale) // 32 * 32)
    rgb = cv2.cvtColor(cv2.resize(image, (cols, rows)), cv2.COLOR_BGR2RGB).astype(np.float32) / 255
    rgb = (rgb - np.array([0.485, 0.456, 0.406], np.float32)) / np.array([0.229, 0.224, 0.225], np.float32)
    blob = np.ascontiguousarray(rgb.transpose(2, 0, 1)[None])
    try:
        outputs = session.run(None, {session.get_inputs()[0].name: blob})
    except Exception as error:
        raise ValueError("CRAFT inference failed: " + str(error)[:250]) from error
    score = None
    for output in outputs:
        tensor = output.squeeze()
        if tensor.ndim == 3 and tensor.shape[-1] == 2:
            score = tensor[:, :, 0]
            break
        if tensor.ndim == 3 and tensor.shape[0] == 2:
            score = tensor[0]
            break
    if score is None or not np.isfinite(score).all():
        raise ValueError("CRAFT detector returned an unsupported score map")
    binary = (score >= 0.25).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(binary, 8)
    regions = []
    for index in range(1, count):
        if stats[index, cv2.CC_STAT_AREA] >= 5 and score[labels == index].max() >= 0.40:
            regions.append({"left": int(stats[index, cv2.CC_STAT_LEFT]), "top": int(stats[index, cv2.CC_STAT_TOP]),
                            "width": int(stats[index, cv2.CC_STAT_WIDTH]), "height": int(stats[index, cv2.CC_STAT_HEIGHT])})
    return regions


def skeleton(binary):
    import cv2
    import numpy as np
    current = binary.copy()
    result = np.zeros_like(binary)
    kernel = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
    while cv2.countNonZero(current):
        eroded = cv2.erode(current, kernel)
        opened = cv2.dilate(eroded, kernel)
        result = cv2.bitwise_or(result, cv2.subtract(current, opened))
        current = eroded
    return result


def skeleton_trails(mask):
    """Trace graph edges from endpoints first, then closed cycles, in stable order."""
    import numpy as np
    pixels = {tuple(map(int, point)) for point in np.argwhere(mask)}
    adjacent = {point: sorted(other for dy in (-1, 0, 1) for dx in (-1, 0, 1)
                              if (dy or dx) and (other := (point[0] + dy, point[1] + dx)) in pixels)
                for point in pixels}
    used, paths = set(), []
    edge = lambda a, b: tuple(sorted((a, b)))
    order = sorted(pixels, key=lambda point: (len(adjacent[point]) != 1, point))
    for start in order:
        for neighbor in adjacent[start]:
            if edge(start, neighbor) in used:
                continue
            path, previous, current = [start], start, neighbor
            used.add(edge(start, neighbor))
            while True:
                path.append(current)
                choices = [other for other in adjacent[current] if edge(current, other) not in used]
                if not choices:
                    break
                # Favor a straight continuation at junctions; coordinate order breaks ties.
                dy, dx = current[0] - previous[0], current[1] - previous[1]
                next_point = min(choices, key=lambda other: (-(dy * (other[0] - current[0]) + dx * (other[1] - current[1])), other))
                used.add(edge(current, next_point))
                previous, current = current, next_point
            if len(path) > 2:
                paths.append(path)
    return paths


def extract(image_path, model=MODEL, proof="FIXTURE"):
    import cv2
    import numpy as np
    path = Path(image_path)
    image = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("illustration is not a readable raster image")
    regions = detect_text(image, model)
    if regions:
        raise ValueError("illustration contains text or digits")
    height, width = image.shape[:2]
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    binary = (gray < 240).astype(np.uint8) * 255
    count, labels, stats, _ = cv2.connectedComponentsWithStats(binary, 8)
    components = sorted(range(1, count), key=lambda index: (-int(stats[index, cv2.CC_STAT_AREA]),
                                                            int(stats[index, cv2.CC_STAT_TOP]), int(stats[index, cv2.CC_STAT_LEFT])))
    paths = []
    def svg_path(points):
        return "M" + " L".join(f"{int(x)},{int(y)}" for y, x in points)
    for index in components:
        if stats[index, cv2.CC_STAT_AREA] < 8:
            continue
        component = (labels == index).astype(np.uint8) * 255
        outlines, _ = cv2.findContours(component, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for outline in sorted(outlines, key=lambda contour: (-cv2.contourArea(contour), cv2.boundingRect(contour))):
            coords = outline.reshape(-1, 2)
            if len(coords) >= 3:
                first = min(range(len(coords)), key=lambda n: (int(coords[n, 1]), int(coords[n, 0])))
                coords = np.roll(coords, -first, axis=0)
                paths.append(svg_path([(y, x) for x, y in coords]) + " Z")
        for trail in skeleton_trails(skeleton(component)):
            paths.append(svg_path(trail))
    if not paths:
        raise ValueError("illustration has no visible stroke components")
    return {"width": width, "height": height, "paths": paths, "stroke_width": max(3, max(width, height) / 80),
            "proof": proof, "text_gate": {"pass": True, "model_sha": MODEL_SHA,
                                            "image_sha": hashlib.sha256(path.read_bytes()).hexdigest()}}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path, nargs="?")
    parser.add_argument("output", type=Path, nargs="?")
    parser.add_argument("--check-model", action="store_true")
    parser.add_argument("--model", type=Path, default=MODEL)
    parser.add_argument("--proof", choices=["FIXTURE", "REPLAYED", "LIVE"], default="FIXTURE")
    args = parser.parse_args(argv)
    if args.check_model:
        try:
            import cv2
            import numpy
            model_session(args.model)
        except (ImportError, ValueError, OSError) as error:
            print(str(error), file=sys.stderr)
            return 1
        return 0
    if args.image is None or args.output is None:
        parser.error("image and output are required unless --check-model is used")
    try:
        result = extract(args.image, model=args.model, proof=args.proof)
    except (ImportError, ValueError, OSError) as error:
        args.output.write_text(json.dumps({"text_gate": {"pass": False}, "error": str(error)}, indent=2) + "\n")
        print(str(error), file=sys.stderr)
        return 1
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
