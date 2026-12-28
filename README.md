# Fieldglass

A local camera calibration workbench for checkerboard photos and synthetic images. Open a working example, inspect every fitted view, then use the same solver on a printed target. Requires a CPU and a browser. No accounts, hosted services, model weights or datasets.

## Launch

From the extracted folder use Python 3.12 and a fresh virtual environment.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m fieldglass serve
```

Open [127.0.0.1:5050](http://127.0.0.1:5050/). Stop with Ctrl+C. Pass `--port 5051` if needed. The application binds to loopback. Keep the development server local and use trusted, non-sensitive checkerboard images only. Keep people, identifying details, surveillance imagery and private material out of the frame.

## Try a calibration

1. The first visit renders 16 noisy views from seed 42. Select a bar or thumbnail to inspect the matching image. Arrow keys step through views. Orange indicates a held-out view.
2. **Corners** shows the detected grid. **Residuals** draws vectors from projected points (white) toward observations (orange), multiplied by 100. **Undistort** compares images at the same focal length. Drag the divider. Some lenses leave black borders.
3. **Ground truth** shows fitted minus known values. For another noise realization use **New calibration → Synthetic**. The 16 poses and camera are fixed across seeds.
4. **Save run** stores a report without images in this browser's local storage. **Saved runs** lets you download or remove up to ten stored reports. **Export JSON** downloads the current report directly. Refreshing returns to the example.
5. To exercise the photo workflow with labeled files, run `python -m fieldglass generate output/example --seed 42` with a new destination. Select all 16 PNGs under **New calibration → Board photos**. The solver receives only pixels, the grid dimensions and square size. Compare the exported K and D with the separate `truth.json`.

### Print and photograph

Open **Guide → Open printable target**. Print on A4 landscape, actual size, no scaling, margins or headers. The vector target is 10 × 7 squares, with **9 × 6 inner corners** and nominally 20 mm pitch. Measure several squares and average. Check the two axes agree. Keep the white border and mount on a flat surface.

Lock focus and zoom. Keep one lens, resolution and orientation. Take 12–20 sharp photos with different distances, tilts about both axes and positions near each edge. Keep the whole board visible and avoid glare. Use the settings for the camera output you actually want to correct. Auto-cropping and computational lens correction can change its effective intrinsics.

Upload 9–24 JPEG or PNG stills with equal stored dimensions, 160–6000 pixels per side, at most 16 MP each and under 64 MiB including multipart overhead. EXIF orientation is ignored. For custom targets enter 3–16 inner corners on each axis and a measured square size of 0.1–500 mm. File order determines the validation split. Repeated poses and incomplete patterns are listed by their one-based input numbers. At least nine distinct detections must remain.

### Reuse a calibration

For a same-resolution board image, use the downloaded report and choose a new output path.

```sh
python -m fieldglass undistort fieldglass-seed-42-960x640.json output/example/view-04.png output/corrected.png
```

This writes a native-resolution 8-bit RGB PNG, preserving K and discarding metadata. The example filename is the synthetic demo export. Use the corresponding photo export for a real camera. The CLI rejects mismatched resolutions, unsupported models and existing output paths. A matching resolution alone cannot establish that the optics and focus match.

## Method and interpretation

- The solver detects inner corners with OpenCV's classic detector, falling back to the sector-based detector. It searches at up to 1200 pixels on the long side and refines subpixel observations on the original raster. Mean corner displacement below one pixel, allowing a 180° reversal, is treated as a duplicate.
- Every fourth accepted view is withheld. Only the remaining views enter `calibrateCamera`. The camera is a zero-skew pinhole with free focal lengths, principal point, two radial and two tangential coefficients. The third radial term stays zero. This is a conventional lens model. Fisheye images, warped boards, changing focus and extreme wide angles may fit poorly.
- Each view gets a pose from `solvePnP` with fixed camera parameters. Residuals are detected minus reprojected pixel coordinates. Each bar is the square root of the mean squared Euclidean corner error. Fit RMS pools all training corners. Held-out mean and sample standard deviation use per-view RMS, with denominator n−1 for variance. These characterize variation across poses. The small held-out set and its pose fitting on the scored corners limit interpretation. This statistic cannot establish a parameter confidence interval or out-of-camera accuracy.
- The app rejects obviously implausible matrices, little tilt spread, excessive coefficients, a non-monotonic radial mapping sampled out to the output corner, or fit RMS above 3 px. It flags fit or held-out mean above 1 px. These are heuristics. Inspect the largest errors and test straight lines near the edges before using any model. Image previews are JPEGs downscaled to at most 960 pixels on the long side. Their correction uses correspondingly scaled intrinsics.

## HTTP interface

Send `X-Fieldglass: 1` with POST requests to the local server. No cross-site client support is enabled. Only one solve runs at a time. The most recent synthetic response is cached in memory. Uploaded images are processed per request, potentially spooled to temporary files by the HTTP framework. There is no upload archive or database.

| Request | Input |
| --- | --- |
| `POST /api/demo?seed=42` | Required integer noise seed from 0 to 999999 |
| `POST /api/fit` | Multipart fields `columns`, `rows`, `square_mm`, repeated `images` in desired order |

```sh
curl -fsS -X POST -H 'X-Fieldglass: 1' 'http://127.0.0.1:5050/api/demo?seed=42' |
  python -c 'import json,sys; print(json.load(sys.stdin)["report"]["K"])'
```

Success returns `report` and `frames`. Save just `report` for the CLI. Frames contain base64 JPEGs `raw` and `corrected`, original-resolution `points` and `residuals` in pixels. Errors return an `error` message with HTTP 403 for origin/header rejection, 413 for request limits, 422 for unusable input or 429 when busy.

Report v1 uses `image_size = [width, height]`, 3 × 3 `K` in pixels and `D = [k1, k2, p1, p2, 0]` in OpenCV order. Pixel origin is the top-left pixel center with x right and y down. Each view contains split, RMS, Rodrigues rotation in radians and translation in mm from the first detected inner corner to camera coordinates. Grid axes follow detector order. A symmetric checkerboard can reverse direction. Synthetic truth instead places the origin at board center, and stores each board's rotation and center in camera coordinates. Direct translation comparisons need an origin and orientation conversion.

## Verify

```sh
python -m unittest discover -v
OPENBLAS_NUM_THREADS=1 python -m fieldglass evaluate --seeds 42 73 101
```

The [benchmark](BENCHMARK.md) describes thresholds, hardware, timings and limitations. The optional end-to-end test uses Playwright and an installed Chromium. Set `CHROMIUM` to its executable if it is outside PATH. No browser download is needed when Chromium is installed.

```sh
python -m pip install playwright
python -m tests.browser
```

The smoke test starts a temporary loopback server through the CLI and drives the actual page through export and full-resolution correction. Fixtures and downloads are temporary.

## Sources and licensing

The planar method follows [Zhang, A Flexible New Technique for Camera Calibration](https://www.microsoft.com/en-us/research/publication/a-flexible-new-technique-for-camera-calibration/). The model, coefficient order, pattern layout and projection operations follow the [OpenCV 4.13 calibration reference](https://docs.opencv.org/4.13.0/d9/d0c/group__calib3d.html).

Original application code, print target, icons, generator and generated fixtures are available under [MIT](LICENSE). All fixture imagery and labels are generated from numeric geometry and noise. There are no third-party datasets, photos, fonts, models, vendor bundles or binaries in the source distribution.

- [OpenCV](https://opencv.org/license/) uses Apache-2.0. Its [Python packaging scripts](https://github.com/opencv/opencv-python#licensing) use MIT. Wheels have additional notices, including FFmpeg under LGPL-2.1. Review the wheel's third-party notices before redistributing binaries.
- [NumPy](https://numpy.org/doc/stable/license.html) and [Flask](https://github.com/pallets/flask/blob/main/LICENSE.txt) use BSD-3-Clause. [Pillow](https://github.com/python-pillow/Pillow/blob/12.2.0/LICENSE) uses MIT-CMU. The tested Pallets dependencies use BSD-3-Clause, except Blinker under MIT.
- [Playwright for Python](https://github.com/microsoft/playwright-python/blob/main/LICENSE) uses Apache-2.0 and is optional for tests. Browsers and system libraries retain their own licenses.
