"""One generic illustration request, with a content-bound local receipt.

Provider contracts: ai.google.dev/api/interactions-api and
developers.openai.com/api/reference/resources/images (checked 2026-10-08).
"""
import base64
import hashlib
import json
import os
from pathlib import Path
import time
import urllib.error
import urllib.request
import uuid

from .facts import validate_prompt

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
OPENAI_URL = "https://api.openai.com/v1/images/generations"
INSTRUCTION = "Paint one watercolor metaphor on white paper. No text, letters, numbers, logos or labels. "


def provider(env=None):
    env = os.environ if env is None else env
    if env.get("GEMINI_API_KEY") or env.get("GOOGLE_API_KEY"):
        return "gemini", env.get("GEMINI_API_KEY") or env["GOOGLE_API_KEY"]
    if env.get("OPENAI_API_KEY"):
        return "openai", env["OPENAI_API_KEY"]
    raise ValueError("no image API is configured: Gemini first, then OpenAI")


def _post(url, headers, body):
    request = urllib.request.Request(url, json.dumps(body).encode(), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=240) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        # Response bodies can contain echoed credentials or prompt details.
        raise ValueError(f"image API HTTP {error.code}; no retry or provider fallback was made") from None
    except urllib.error.URLError:
        raise ValueError("image API could not be reached; no retry or provider fallback was made") from None


def mime_type(image):
    if image.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if image.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    raise ValueError("image API did not return a PNG or JPEG")


def generate(prompt, path, names, *, env=None, model=None, proof="LIVE"):
    problems = validate_prompt(prompt, names)
    if problems:
        raise ValueError("; ".join(problems))
    if proof not in {"LIVE", "FIXTURE", "REPLAYED"}:
        raise ValueError("unknown image proof class")
    service, key = provider(env)
    model = model or ("gemini-nano-banana-2.1" if service == "gemini" else "gpt-image-1")
    full_prompt = INSTRUCTION + prompt.strip()
    request_sha = hashlib.sha256(json.dumps([service, model, full_prompt]).encode()).hexdigest()
    path = Path(path)
    receipt_path = path.with_suffix(".image.json")
    if path.exists() or receipt_path.exists():
        if not path.exists() or not receipt_path.exists():
            raise ValueError("incomplete illustration cache; keep it for inspection")
        receipt = json.loads(receipt_path.read_text())
        if receipt.get("image_sha") != hashlib.sha256(path.read_bytes()).hexdigest():
            raise ValueError("cached illustration image changed")
        if receipt.get("request_sha") != request_sha or receipt.get("proof") != proof:
            raise ValueError("cached illustration request changed; choose a new image path")
        return receipt
    started = time.time()
    if service == "gemini":
        response = _post(GEMINI_URL, {"Content-Type": "application/json", "x-goog-api-key": key},
                         {"model": model, "input": full_prompt, "store": False,
                          "response_format": {"type": "image", "aspect_ratio": "16:9"}})
        if response.get("status") != "completed":
            raise ValueError("image interaction did not complete")
        images = [item for step in response.get("steps", []) if step.get("type") == "model_output"
                  for item in step.get("content", []) if item.get("type") == "image" and item.get("data")]
        if len(images) != 1:
            raise ValueError("image interaction must return exactly one inline image")
        encoded = images[0]["data"]
        remote_receipt = {"id": response.get("id"), "created": response.get("created")}
    else:
        response = _post(OPENAI_URL, {"Content-Type": "application/json", "Authorization": "Bearer " + key},
                         {"model": model, "prompt": full_prompt, "n": 1, "size": "1536x1024",
                          "output_format": "png"})
        images = response.get("data", [])
        if len(images) != 1 or not images[0].get("b64_json"):
            raise ValueError("image generation must return exactly one inline image")
        encoded = images[0]["b64_json"]
        remote_receipt = {"created": response.get("created")}
    image = base64.b64decode(encoded, validate=True)
    mime = mime_type(image)
    receipt = {"proof": proof, "provider": service, "model": model, "request_sha": request_sha,
               "image_sha": hashlib.sha256(image).hexdigest(), "mime_type": mime,
               "remote": remote_receipt, "receipt_id": str(uuid.uuid4()), "elapsed_seconds": time.time() - started,
               "usage": response.get("usage"), "cost": None}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(image)
    receipt_path.write_text(json.dumps(receipt, indent=2) + "\n")
    return receipt
