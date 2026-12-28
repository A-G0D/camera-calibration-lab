"""Bounded still-image loading and native-pixel correction from a saved report."""

import json

import cv2 as cv
import numpy as np
from PIL import Image

from .calibrate import Invalid, check_camera


def decode(stream, i=1):
    try:
        with Image.open(stream, formats=["PNG", "JPEG"]) as img:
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
    return bgr


def correct(report_path, image_path, output):
    if output.suffix.lower() != ".png" or output.exists():
        raise Invalid("Choose a new PNG output path.")
    if report_path.stat().st_size > 1024**2 or image_path.stat().st_size > 64 * 1024**2:
        raise Invalid(
            "File too large. Use a Fieldglass report and an image up to 64 MiB."
        )
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
        K = np.asarray(report["K"], dtype=float)
        D = np.asarray(report["D"], dtype=float)
        if (
            report["version"] != 1
            or report["model"] != "opencv-pinhole-k3-fixed"
            or report["D_order"] != ["k1", "k2", "p1", "p2", "k3"]
            or K.shape != (3, 3)
            or D.shape != (5,)
            or "image_size" not in report
        ):
            raise ValueError
    except (TypeError, ValueError, KeyError, RecursionError, OverflowError) as exc:
        raise Invalid("Use an exported Fieldglass v1 calibration report.") from exc
    with image_path.open("rb") as stream:
        image = decode(stream)
    size = image.shape[1::-1]
    if report["image_size"] != list(size):
        raise Invalid(
            "Image size differs from the fitted camera. Use the original resolution."
        )
    check_camera(K, D, size)
    ok, png = cv.imencode(".png", cv.undistort(image, K, D))
    if not ok:
        raise Invalid("Failed to encode the corrected image.")
    with output.open("xb") as f:
        f.write(png)
