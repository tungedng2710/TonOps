"""CPU inference for the CSGHub YOLO object detection Space."""
import ast
import io
import math
import os
from pathlib import Path
from threading import Lock
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import numpy as np
import onnxruntime as ort
from flask import Flask, jsonify, request, send_file, send_from_directory
from PIL import Image, ImageOps, UnidentifiedImageError

ROOT = Path(__file__).resolve().parent
ACCESS_URL = os.environ.get("CSGHUB_SPACE_ACCESS_URL")
MAX_PIXELS = 20_000_000
SIZE = 640
MODEL_FILE = ROOT / "yolo12n.onnx"
app = Flask(__name__, static_url_path="/static")
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024
options = ort.SessionOptions()
options.intra_op_num_threads = 2
options.inter_op_num_threads = 1
session = ort.InferenceSession(str(MODEL_FILE), options, providers=["CPUExecutionProvider"])
CLASSES = ast.literal_eval(session.get_modelmeta().custom_metadata_map["names"])
inference_lock = Lock()


@app.before_request
def authorize():
    if not ACCESS_URL or request.endpoint == "health":
        return None
    token = request.cookies.get("user_token", "")
    if len(token) > 4096 or not token.isascii() or not all(char.isalnum() or char in ".-_" for char in token):
        token = ""
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        with urlopen(Request(ACCESS_URL, headers=headers), timeout=2):
            return None
    except HTTPError as error:
        if not token and error.code in (401, 403, 404, 500):
            return "Sign in to CSGHub to use this Space.", 401
        if error.code in (401, 403, 404):
            return "You need access to this CSGHub Space.", 403
    except (URLError, TimeoutError):
        pass
    return "CSGHub is temporarily unavailable.", 503


@app.after_request
def response_headers(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' blob:; frame-ancestors 'self'; "
        "style-src 'self'; object-src 'none'; base-uri 'none'"
    )
    return response


@app.get("/health")
def health():
    return {"ready": True}


@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.get("/model/yolo12n.onnx")
def model_download():
    return send_file(MODEL_FILE, mimetype="application/octet-stream", as_attachment=True)


def read_image(stream):
    with Image.open(stream, formats=("JPEG", "PNG", "WEBP")) as source:
        if source.width * source.height > MAX_PIXELS:
            raise ValueError("Choose an image with at most 20 megapixels.")
        return ImageOps.exif_transpose(source).convert("RGB")


def detect(image, confidence):
    width, height = image.size
    ratio = SIZE / max(width, height)
    scaled_width, scaled_height = max(1, round(width * ratio)), max(1, round(height * ratio))
    left, top = (SIZE - scaled_width) // 2, (SIZE - scaled_height) // 2
    canvas = Image.new("RGB", (SIZE, SIZE), (114, 114, 114))
    canvas.paste(image.resize((scaled_width, scaled_height), Image.Resampling.BILINEAR), (left, top))
    tensor = np.ascontiguousarray(np.asarray(canvas, dtype=np.float32).transpose(2, 0, 1)[None] / 255)
    with inference_lock:
        predictions = session.run(None, {session.get_inputs()[0].name: tensor})[0][0]
    detections = []
    for x1, y1, x2, y2, score, class_id in predictions:
        if score < confidence:
            continue
        coordinates = [
            max(0., min(width, (float(x1) - left) * width / scaled_width)),
            max(0., min(height, (float(y1) - top) * height / scaled_height)),
            max(0., min(width, (float(x2) - left) * width / scaled_width)),
            max(0., min(height, (float(y2) - top) * height / scaled_height)),
        ]
        detections.append({
            "label": CLASSES[int(class_id)], "confidence": round(float(score), 4),
            "bbox_xyxy": [round(coordinate, 2) for coordinate in coordinates],
        })
    return sorted(detections, key=lambda row: row["confidence"], reverse=True)


@app.post("/detect")
def predict():
    if request.headers.get("X-Space-Request") != "detect":
        return jsonify(error="Use the Space to submit images."), 403
    try:
        confidence = float(request.form.get("confidence", "0.35"))
        if not math.isfinite(confidence) or not 0.05 <= confidence <= 0.95:
            raise ValueError("Confidence must be between 5% and 95%.")
        upload = request.files.get("image")
        if upload:
            image = read_image(upload.stream)
        elif request.form.get("sample") == "bus":
            image = read_image(io.BytesIO((ROOT / "static" / "bus.jpg").read_bytes()))
        else:
            raise ValueError("Choose an image or load the sample.")
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError):
        return jsonify(error="Choose a valid JPEG, PNG, or WebP image under 20 megapixels."), 400
    except ValueError as error:
        return jsonify(error=str(error)), 400
    return jsonify(width=image.width, height=image.height, detections=detect(image, confidence))


@app.errorhandler(413)
def too_large(_error):
    return jsonify(error="The upload is too large. Choose an image under 10 MB."), 413
