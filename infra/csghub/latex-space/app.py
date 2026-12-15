"""Serve formula image recognition with RapidLaTeXOCR."""
import io
import json
import os
from pathlib import Path
from threading import Lock
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import onnxruntime as ort

from flask import Flask, jsonify, request, send_from_directory
from PIL import Image, ImageOps, ImageStat, UnidentifiedImageError
from rapid_latex_ocr import LaTeXOCR

ROOT = Path(__file__).resolve().parent
ACCESS_URL = os.environ.get("CSGHUB_SPACE_ACCESS_URL")
WEIGHTS = ROOT / "weights"
app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024
samples = {
    Path(row["image"]).stem: row
    for row in map(json.loads, (ROOT / "static/annotations.jsonl").read_text().splitlines())
}
USE_CUDA = os.environ.get("LATEX_OCR_DEVICE") == "cuda"
if USE_CUDA:
    ort.preload_dlls(directory="")

recognize = LaTeXOCR(
    config_path=WEIGHTS / "config.yaml",
    image_resizer_path=WEIGHTS / "image_resizer.onnx",
    encoder_path=WEIGHTS / "encoder.onnx",
    decoder_path=WEIGHTS / "decoder.onnx",
    tokenizer_json=WEIGHTS / "tokenizer.json",
)
if USE_CUDA:
    sessions = (
        recognize.image_resizer.session,
        recognize.encoder_decoder.encoder.session,
        recognize.encoder_decoder.decoder.session.session,
    )
    for session in sessions:
        if session.get_providers()[0] != "CUDAExecutionProvider":
            raise RuntimeError("CUDA execution is required for every LaTeX OCR graph.")
        session.disable_fallback()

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
    return {"ready": True, "device": "cuda" if USE_CUDA else "cpu"}


@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")



@app.post("/recognize")
def predict():
    if request.headers.get("X-Space-Request") != "recognize":
        return jsonify(error="Use the Space to submit images."), 403
    sample = samples.get(request.form.get("sample"))
    upload = request.files.get("image")
    if not upload and not sample:
        return jsonify(error="Choose an image or load a sample."), 400
    stream = upload.stream if upload else io.BytesIO((ROOT / "static" / sample["image"]).read_bytes())
    try:
        with Image.open(stream, formats=("JPEG", "PNG", "WEBP")) as source:
            if source.width * source.height > 8_000_000:
                raise ValueError("Choose an equation crop under 8 megapixels.")
            foreground = ImageOps.exif_transpose(source).convert("RGBA")
            image = Image.alpha_composite(Image.new("RGBA", foreground.size, "white"), foreground)
            gray = image.convert("L")
            if gray.width < 10 or gray.height < 10 or ImageStat.Stat(gray).stddev[0] < 2:
                raise ValueError("Use a crop containing a visible math formula.")
            gray.thumbnail((1344, 768), Image.Resampling.LANCZOS)
            png = io.BytesIO()
            gray.save(png, format="PNG")
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError):
        return jsonify(error="Choose a valid PNG, JPEG, or WebP image."), 400
    except ValueError as error:
        return jsonify(error=str(error)), 400
    try:
        with inference_lock:
            latex, _ = recognize(png.getvalue())
    except ValueError:
        app.logger.exception("Formula recognition failed")
        return jsonify(error="Could not recognize the image. Try a tighter crop."), 422
    if not latex.strip():
        return jsonify(error="No formula was recognized."), 422
    return jsonify(latex=latex, reference=sample["latex"] if sample and not upload else None)


@app.errorhandler(413)
def too_large(_error):
    return jsonify(error="Choose an image under 10 MB."), 413
