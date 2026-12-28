"""Fit a four-coefficient pinhole model from checkerboard pixels."""

import base64
from dataclasses import dataclass

import cv2 as cv
import numpy as np

cv.setNumThreads(1)


class Invalid(ValueError):
    """Expected, actionable input or fit failure."""


@dataclass
class Observation:
    index: int
    points: np.ndarray
    preview: np.ndarray | None


def detect(image, pattern):
    gray = cv.cvtColor(image, cv.COLOR_BGR2GRAY)
    scale = min(1.0, 1200 / max(gray.shape))
    small = (
        cv.resize(gray, None, fx=scale, fy=scale, interpolation=cv.INTER_AREA)
        if scale < 1
        else gray
    )
    ok, corners = cv.findChessboardCorners(small, pattern)
    if not ok:
        ok, corners = cv.findChessboardCornersSB(small, pattern)
    if not ok:
        return None
    ratio = np.float32(gray.shape[::-1]) / np.float32(small.shape[::-1])
    points = (corners.reshape(-1, 2) + 0.5) * ratio - 0.5
    # Keep the refinement window inside a single square.
    spacing = np.linalg.norm(np.diff(points, axis=0), axis=1).min()
    radius = min(12, max(2, int(spacing * 0.28)))
    return cv.cornerSubPix(
        gray,
        points,
        (radius, radius),
        (-1, -1),
        (cv.TERM_CRITERIA_EPS | cv.TERM_CRITERIA_COUNT, 30, 0.001),
    )


def jpeg(image):
    ok, data = cv.imencode(".jpg", image, [cv.IMWRITE_JPEG_QUALITY, 90])
    if not ok:
        raise Invalid("Preview encoding failed.")
    return base64.b64encode(data).decode()


def collect(images, pattern, previews):
    views, skipped = [], []
    size = None
    for i, image in enumerate(images, 1):
        w, h = image.shape[1::-1]
        if size and size != (w, h):
            raise Invalid(
                f"View {i} has a different resolution. Use one camera and one image size."
            )
        size = w, h
        points = detect(image, pattern)
        if points is None:
            skipped.append({"id": i, "reason": "Incomplete pattern"})
            continue
        if any(
            min(
                np.linalg.norm(points[::step] - v.points, axis=1).mean()
                for step in (1, -1)
            )
            < 1.0
            for v in views
        ):
            skipped.append({"id": i, "reason": "Repeated pose"})
            continue
        scale = min(1.0, 960 / max(w, h))
        thumb = (
            cv.resize(image, None, fx=scale, fy=scale, interpolation=cv.INTER_AREA)
            if previews
            else None
        )
        views.append(Observation(i, points, thumb))
    if len(views) < 9:
        raise Invalid(
            f"Found {len(views)} distinct usable views. Need 9 or more. Check the inner corner count, show the entire board and vary its tilt."
        )
    return views, skipped, size


def check_camera(K, D, size):
    w, h = size
    fx, fy, cx, cy = K[0, 0], K[1, 1], K[0, 2], K[1, 2]
    if (
        not np.isfinite(K).all()
        or not np.isfinite(D).all()
        or fy <= 0
        or not np.array_equal(K[2], [0, 0, 1])
        or K[0, 1] != 0
        or K[1, 0] != 0
        or D[4] != 0
        or not (
            0 < cx < w
            and 0 < cy < h
            and 0.5 < fx / fy < 2
            and 0.15 * max(size) < fx < 8 * max(size)
        )
    ):
        raise Invalid(
            "Implausible camera matrix. Check the board dimensions and add tilted views."
        )
    radius2 = (max(cx, w - cx) / fx) ** 2 + (max(cy, h - cy) / fy) ** 2
    r2 = np.linspace(0, radius2, 100)
    if (
        np.min(1 + 3 * D[0] * r2 + 5 * D[1] * r2**2) <= 0
        or max(abs(D[2:4])) > 0.1
        or max(abs(D[:2])) > 10
    ):
        raise Invalid(
            "Unstable distortion near the edges. Add views near all four corners and check focus."
        )


def fit(images, pattern, pitch, previews=True):
    views, skipped, size = collect(images, pattern, previews)
    train = [v for j, v in enumerate(views, 1) if j % 4]
    obj = np.zeros((np.prod(pattern), 3), np.float32)
    obj[:, :2] = np.mgrid[: pattern[0], : pattern[1]].T.reshape(-1, 2) * pitch
    rms, K, dist, rots, _ = cv.calibrateCamera(
        [obj] * len(train),
        [v.points for v in train],
        size,
        None,
        None,
        flags=cv.CALIB_FIX_K3,
    )
    D = dist.ravel()
    check_camera(K, D, size)
    normals = [cv.Rodrigues(r)[0][:, 2] for r in rots]
    if np.linalg.norm(np.std(normals, axis=0)) < 0.09:
        raise Invalid(
            "Too little tilt variation. Rotate the board about both horizontal and vertical axes."
        )

    if not np.isfinite(rms) or rms > 3.0:
        raise Invalid(
            "Poor fit above 3 px. Check focus, board flatness and camera settings."
        )
    frames, held, stats = [], [], []
    for j, v in enumerate(views, 1):
        ok, r, t = cv.solvePnP(obj, v.points, K, D)
        if not ok or t[2, 0] <= 0:
            raise Invalid(
                f"Cannot estimate pose for view {v.index}. Try a sharper image."
            )
        proj = cv.projectPoints(obj, r, t, K, D)[0].reshape(-1, 2)
        residual = v.points - proj
        error = float(np.sqrt(np.mean(np.sum(residual**2, axis=1))))
        if not np.isfinite(error):
            raise Invalid("Projection diverged. Try a wider range of angles.")
        if not j % 4:
            held.append(error)
        stats.append(
            {
                "id": v.index,
                "split": "fit" if j % 4 else "held",
                "rms": error,
                "rvec": r.ravel().tolist(),
                "tvec_mm": t.ravel().tolist(),
            }
        )
        if previews:
            ratios = np.array(v.preview.shape[1::-1]) / size
            newK = K.copy()
            newK[:2, :] *= ratios[:, None]
            newK[:2, 2] += (ratios - 1) * 0.5
            corrected = cv.undistort(v.preview, newK, D)
            frames.append(
                {
                    "raw": jpeg(v.preview),
                    "corrected": jpeg(corrected),
                    "points": v.points.tolist(),
                    "residuals": residual.tolist(),
                }
            )
    report = {
        "version": 1,
        "model": "opencv-pinhole-k3-fixed",
        "image_size": list(size),
        "inner_corners": list(pattern),
        "square_mm": pitch,
        "opencv": cv.__version__,
        "K": K.tolist(),
        "D": D.tolist(),
        "D_order": ["k1", "k2", "p1", "p2", "k3"],
        "fit_rms": rms,
        "held_mean": float(np.mean(held)),
        "held_sd": float(np.std(held, ddof=1)),
        "views": stats,
        "skipped": skipped,
    }
    return {"report": report, "frames": frames}


def demo(seed=42, previews=True):
    from . import synthetic

    result = fit(synthetic.generate(seed), synthetic.PATTERN, synthetic.PITCH, previews)
    report = result["report"]
    report.update(source="synthetic", seed=seed, truth=synthetic.labels())
    return result
