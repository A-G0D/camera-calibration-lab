"""Geometric regressions and local input boundaries. All images are generated."""

import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cv2 as cv
import numpy as np

from fieldglass import synthetic as sim
from fieldglass.calibrate import Invalid, check_camera, collect, detect, fit
from fieldglass.imaging import correct
from fieldglass.server import app, slot


class Calibration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.images = list(sim.generate(42))
        cls.data = fit(cls.images, sim.PATTERN, sim.PITCH)
        cls.report = cls.data["report"]

    def test_labeled_pixels(self):
        np.testing.assert_array_equal(self.images[0], next(sim.generate(42)))
        self.assertFalse(np.array_equal(self.images[0], next(sim.generate(43))))
        obj = np.zeros((54, 3), np.float32)
        obj[:, :2] = (np.mgrid[:9, :6].T.reshape(-1, 2) - [4, 2.5]) * 20
        for frame, pose in zip(self.data["frames"], sim.labels()["poses"], strict=True):
            p = cv.projectPoints(
                obj, np.array(pose["rvec"]), np.array(pose["center_mm"]), sim.K, sim.D
            )[0].reshape(-1, 2)
            corners = np.array(frame["points"])
            # The target is symmetric under 180-degree rotation.
            rms = min(
                np.sqrt(((p[::k] - corners) ** 2).sum(axis=1).mean()) for k in (1, -1)
            )
            self.assertLess(rms, 0.3)

    def test_camera_and_statistics(self):
        r = self.report
        self.assertEqual(r["skipped"], [])
        np.testing.assert_allclose(r["K"], sim.K, atol=1)
        np.testing.assert_allclose(r["D"], sim.D, atol=0.005)
        self.assertEqual(r["D"][-1], 0)
        held, training = [], []
        for frame, v in zip(self.data["frames"], r["views"], strict=True):
            self.assertEqual(v["split"], "fit" if v["id"] % 4 else "held")
            error = np.sqrt(np.square(frame["residuals"]).sum(axis=1).mean())
            self.assertAlmostEqual(error, v["rms"], places=6)
            (held if v["split"] == "held" else training).append(error)
        self.assertEqual(len(held), 4)
        self.assertAlmostEqual(r["held_mean"], np.mean(held), places=6)
        self.assertAlmostEqual(r["held_sd"], np.std(held, ddof=1), places=6)
        self.assertAlmostEqual(
            r["fit_rms"], np.sqrt(np.mean(np.square(training))), places=5
        )

    def test_held_corners_never_refit_camera(self):
        # Alter only validation observations and confirm that K and D are unchanged.
        observations, skipped, size = collect(self.images, sim.PATTERN, False)
        for v in observations[3::4]:
            v.points[::2, 0] += 2
        with patch(
            "fieldglass.calibrate.collect", return_value=(observations, skipped, size)
        ):
            r = fit([], sim.PATTERN, sim.PITCH, False)["report"]
        self.assertEqual(r["K"], self.report["K"])
        self.assertEqual(r["D"], self.report["D"])
        self.assertGreater(r["held_mean"], 0.8)

    def test_rescale_detector_and_preserve_metric_units(self):
        large = [
            cv.resize(a, (1920, 1280), interpolation=cv.INTER_CUBIC)
            for a in self.images
        ]
        result = fit(large, sim.PATTERN, sim.PITCH * 2)
        self.assertEqual(result["report"]["image_size"], [1920, 1280])
        self.assertAlmostEqual(result["report"]["K"][0][0], 1500, delta=4)
        a = self.report["views"][0]["tvec_mm"][2]
        b = result["report"]["views"][0]["tvec_mm"][2]
        self.assertAlmostEqual(b / a, 2, delta=0.02)

    def test_repeated_frames_excluded(self):
        images = [self.images[0], *self.images]
        r = fit(images, sim.PATTERN, sim.PITCH, False)["report"]
        self.assertEqual(r["skipped"], [{"id": 2, "reason": "Repeated pose"}])
        self.assertEqual(r["K"], self.report["K"])
        self.assertEqual(r["views"][3]["split"], "held")

    def test_bad_views(self):
        self.assertIsNone(detect(np.zeros((300, 400, 3), np.uint8), sim.PATTERN))
        with self.assertRaisesRegex(Invalid, "different resolution"):
            collect([self.images[0], self.images[1][:500]], sim.PATTERN, False)
        with self.assertRaisesRegex(Invalid, "distinct"):
            collect([self.images[0]] * 10, sim.PATTERN, False)

    def test_degenerate_model(self):
        with self.assertRaisesRegex(Invalid, "distortion"):
            check_camera(sim.K, np.array([-1.0, 0, 0, 0, 0]), sim.SIZE)
        with self.assertRaisesRegex(Invalid, "matrix"):
            check_camera(sim.K * np.nan, sim.D, sim.SIZE)
        with (
            patch(
                "fieldglass.calibrate.cv.calibrateCamera",
                return_value=(0.1, sim.K, sim.D, [np.zeros(3)] * 12, None),
            ),
            self.assertRaisesRegex(Invalid, "tilt"),
        ):
            fit(self.images, sim.PATTERN, sim.PITCH, False)

    def test_correction_rejects_bad_input_without_writing(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            photo, report, out = (
                root / "photo.jpg",
                root / "report.json",
                root / "out.png",
            )
            cv.imwrite(str(photo), self.images[0])
            for edit in [
                {"K": [0]},
                {"D": [0, 0, 0, 0, 0.1]},
                {"image_size": [640, 480]},
                {"model": "unknown"},
            ]:
                report.write_text(json.dumps(self.report | edit))
                with self.assertRaises(Invalid):
                    correct(report, photo, out)
                self.assertFalse(out.exists())
            report.write_text(json.dumps(self.report))
            out.write_bytes(b"existing")
            with self.assertRaises(Invalid):
                correct(report, photo, out)
            self.assertEqual(out.read_bytes(), b"existing")


class Api(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self.headers = {"X-Fieldglass": "1"}

    def upload(self, b=b"bad data", **overrides):
        data = {
            "images": [(io.BytesIO(b), "board.jpg") for _ in range(9)],
            "rows": "6",
            "columns": "9",
            "square_mm": "20",
        }
        return self.client.post("/api/fit", data=data | overrides, headers=self.headers)

    def test_malformed_image_and_dimensions(self):
        for result in (
            self.upload(),
            self.upload(columns="0"),
            self.upload(square_mm="NaN"),
            self.upload(images=[]),
            self.upload(
                cv.imencode(".jpg", np.zeros((120, 200), np.uint8))[1].tobytes()
            ),
        ):
            self.assertEqual(result.status_code, 422)
            self.assertIn("error", result.json)
            self.assertNotIn("frames", result.json)
        self.assertEqual(
            self.client.post("/api/demo?seed=inf", headers=self.headers).status_code,
            422,
        )

    def test_request_guards(self):
        self.assertEqual(self.client.post("/api/fit").status_code, 403)
        self.assertEqual(
            self.client.get("/", headers={"Host": "example.org"}).status_code, 400
        )
        self.assertEqual(
            self.client.post(
                "/api/fit", headers=self.headers | {"Sec-Fetch-Site": "cross-site"}
            ).status_code,
            403,
        )
        with slot:
            self.assertEqual(
                self.client.post("/api/fit", headers=self.headers).status_code, 429
            )
        with patch.dict(app.config, MAX_CONTENT_LENGTH=16):
            self.assertEqual(self.upload().status_code, 413)
        with self.client.get("/") as response:
            self.assertEqual(response.headers["Cache-Control"], "no-store")
