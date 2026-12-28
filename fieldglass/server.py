"""Loopback HTTP interface. Input bytes and results live only for one request."""

from functools import lru_cache
from threading import BoundedSemaphore

import cv2 as cv
import numpy as np
from flask import Flask, jsonify, request
from PIL import Image
from werkzeug.exceptions import HTTPException

from .calibrate import Invalid, demo, fit

app = Flask(__name__)
app.config.update(
    MAX_CONTENT_LENGTH=64 * 1024**2,
    MAX_FORM_PARTS=30,
    TRUSTED_HOSTS=["127.0.0.1", "localhost", "[::1]"],
)
slot = BoundedSemaphore(1)


@app.after_request
def headers(response):
    response.headers.update(
        {
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Cross-Origin-Resource-Policy": "same-origin",
            "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'",
        }
    )
    return response


@app.errorhandler(Invalid)
def invalid(error):
    return jsonify(error=str(error)), 422


@app.errorhandler(cv.error)
def failed(_):
    return jsonify(
        error="OpenCV could not solve these images. Check the board size, tilt and focus."
    ), 422


@app.errorhandler(HTTPException)
def http_error(error):
    return jsonify(
        error="Upload exceeds 64 MiB or contains too many parts."
        if error.code == 413
        else error.name
    ), error.code


@app.get("/")
def index():
    return app.send_static_file("index.html")


def number(fields, key, low, high, cast=int):
    try:
        value = cast(fields.get(key, ""))
        if low <= value <= high:
            return value
    except (TypeError, ValueError, OverflowError):
        pass
    raise Invalid(f"{key} must be between {low} and {high}.")


def decode(files):
    for i, f in enumerate(files, 1):
        try:
            with Image.open(f.stream, formats=["PNG", "JPEG"]) as img:
                if (
                    min(img.size) < 160
                    or max(img.size) > 6000
                    or img.width * img.height > 16_000_000
                    or getattr(img, "n_frames", 1) != 1
                ):
                    raise Invalid(
                        f"View {i} must be a single frame, 160–6000 px per side and at most 16 MP."
                    )
                # Ignore EXIF orientation. Calibration follows the stored sensor raster.
                bgr = cv.cvtColor(np.asarray(img.convert("RGB")), cv.COLOR_RGB2BGR)
        except Invalid:
            raise
        except (
            Image.DecompressionBombError,
            OSError,
            ValueError,
            SyntaxError,
            OverflowError,
        ) as exc:
            raise Invalid(f"View {i} is not a readable PNG or JPEG.") from exc
        yield bgr


@lru_cache(maxsize=1)
def cached_demo(seed):
    return demo(seed)


@app.post("/api/<kind>")
def solve(kind):
    if (
        request.headers.get("X-Fieldglass") != "1"
        or request.headers.get("Sec-Fetch-Site") == "cross-site"
    ):
        return jsonify(error="Use the local app or provide X-Fieldglass: 1."), 403
    if not slot.acquire(blocking=False):
        return jsonify(
            error="Another calibration is running. Please retry shortly."
        ), 429
    try:
        if kind == "demo":
            return jsonify(cached_demo(number(request.args, "seed", 0, 999999)))
        if kind != "fit":
            return jsonify(error="Unknown operation."), 404
        files = request.files.getlist("images")
        if not 9 <= len(files) <= 24:
            raise Invalid("Select 9–24 JPEG or PNG board images.")
        shape = tuple(number(request.form, k, 3, 16) for k in ("columns", "rows"))
        pitch = number(request.form, "square_mm", 0.1, 500, float)
        result = fit(decode(files), shape, pitch)
        result["report"]["source"] = "upload"
        return jsonify(result)
    finally:
        slot.release()
