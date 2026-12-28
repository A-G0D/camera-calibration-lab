"""A small inverse-mapped camera simulator. Labels never enter the solver."""

from functools import lru_cache

import cv2 as cv
import numpy as np

SIZE = (960, 640)
PATTERN = (9, 6)
PITCH = 20.0
K = np.array([[750.0, 0, 474.0], [0, 765.0, 325.0], [0, 0, 1.0]])
D = np.array([-0.32, 0.095, 0.0015, -0.002, 0.0])
# Rodrigues vector in degrees, desired center in pixels before distortion, depth (mm)
POSES = [
    (-19, 21, -12, 483, 317, 263),
    (14, -26, 14, 309, 280, 345),
    (28, 10, -7, 656, 359, 324),
    (1, -17, 7, 521, 231, 327),
    (-25, -12, -16, 325, 389, 360),
    (2, 30, 8, 645, 258, 316),
    (18, 13, 18, 438, 312, 287),
    (-13, 10, -9, 292, 294, 352),
    (-8, -26, -5, 543, 361, 270),
    (29, -12, -9, 350, 245, 337),
    (-24, 14, 6, 605, 412, 328),
    (20, -18, -16, 603, 305, 321),
    (-4, -4, 0, 453, 325, 235),
    (-24, -22, 5, 290, 255, 353),
    (18, 19, -8, 680, 275, 364),
    (8, 24, 11, 430, 385, 320),
]


def labels():
    return {
        "K": K.tolist(),
        "D": D.tolist(),
        "poses": [
            {
                "rvec": np.deg2rad(row[:3]).tolist(),
                "center_mm": (np.linalg.inv(K) @ [*row[3:5], 1] * row[5]).tolist(),
            }
            for row in POSES
        ],
    }


@lru_cache(maxsize=1)
def rays():
    # Subsamples straddle integer pixel centers.
    w, h = SIZE
    y, x = np.indices((2 * h, 2 * w), np.float32)
    uv = np.dstack((x, y)) * 0.5 - 0.25
    return cv.undistortPointsIter(
        uv.reshape(-1, 1, 2), K, D, None, None, (cv.TERM_CRITERIA_COUNT, 12, 0)
    ).reshape(2 * h, 2 * w, 2)


def generate(seed):
    """Yield BGR frames, with repeatable sensor noise and a soft cast shadow."""
    rng = np.random.default_rng(seed)
    w, h = SIZE
    y, x = np.indices((h, w), np.float32)
    light = (
        1.04
        - 0.14 * (x / w)
        - 0.09 * (y / h)
        - 0.18 * ((x / w - 0.5) ** 2 + (y / h - 0.5) ** 2)
    )
    yb, xb = np.indices((9, 12))
    texture = np.full((9, 12), 246, np.uint8)
    texture[1:-1, 1:-1] = np.where((yb + xb)[1:-1, 1:-1] % 2, 246, 25)
    for pose in labels()["poses"]:
        rotation = cv.Rodrigues(np.array(pose["rvec"]))[0]
        plane = np.column_stack((rotation[:, :2] * PITCH, pose["center_mm"]))
        to_tile = np.array([[1, 0, 5.5], [0, 1, 4], [0, 0, 1]]) @ np.linalg.inv(plane)
        src = cv.perspectiveTransform(rays(), to_tile)
        value = cv.remap(texture, src, None, cv.INTER_NEAREST, borderValue=0)
        mask = cv.resize(
            (value > 0).astype(np.uint8) * 255, SIZE, interpolation=cv.INTER_AREA
        ) / np.float32(255)
        shadow = cv.GaussianBlur(
            cv.warpAffine(mask, np.float32([[1, 0, 7], [0, 1, 13]]), SIZE), (45, 45), 10
        )
        back = (1 - mask) * (1 - 0.54 * shadow)
        board = cv.resize(value, SIZE, interpolation=cv.INTER_AREA).astype(np.float32)
        pixels = back[:, :, None] * np.float32([100, 91, 78]) + board[
            :, :, None
        ] * np.float32([0.97, 1.0, 1.01])
        blurred = cv.GaussianBlur(pixels * light[:, :, None], (5, 5), 0.85)
        noise = rng.standard_normal((h, w, 1), dtype=np.float32) * 2.4
        yield (blurred + noise).clip(0, 255).astype(np.uint8)
