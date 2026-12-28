# Synthetic recovery check

Run from the repository root with the dependencies in requirements.txt installed.

```sh
OPENBLAS_NUM_THREADS=1 python -m fieldglass evaluate --seeds 42 73 101
```

One measured run on a shared Linux x86-64 cloud CPU, Intel Xeon Platinum 8573C, Python 3.12.14, OpenCV 4.13.0 and NumPy 2.3.5. OpenCV uses one worker thread. Seconds are elapsed time per seed for rendering, detection, fitting, per-view pose estimation and scoring. They exclude process startup, imports, disk I/O, previews, HTTP and browser work. Seed 42 includes building the ray map. Subsequent seeds reuse only that map. Timing varies with CPU load and platform.

| Seed | Detected | Fit RMS px | Held-out RMS mean ± SD px | Max focal error px | Max center error px | Max radial error | Max tangential error | Seconds |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 42 | 16/16 | 0.07696 | 0.05541 ± 0.01922 | 0.1772 | 0.5537 | 0.000715 | 0.0000215 | 1.773 |
| 73 | 16/16 | 0.07706 | 0.05774 ± 0.02010 | 0.0565 | 0.4791 | 0.001575 | 0.0000416 | 1.133 |
| 101 | 16/16 | 0.07642 | 0.05765 ± 0.02151 | 0.0913 | 0.5049 | 0.001516 | 0.0000382 | 1.938 |

The evaluator exits unsuccessfully on any missed view, absolute error above 2 px on any focal length or principal coordinate, above 0.02 on either radial term, above 0.001 on either tangential term, or held-out mean above 0.25 px. These regression thresholds are specific to this simulated camera. The CLI prints unrounded JSON values.

The scene has a 960 × 640 camera with fx 750, fy 765, cx 474, cy 325 and D = [−0.32, 0.095, 0.0015, −0.002, 0]. A 10 × 7 board of 20 mm squares is sampled using inverse distortion and a ray-to-plane mapping at twice the resolution along each axis. The renderer area-averages, shades, blurs and adds seeded Gaussian noise. The solver estimates values from pixels and known board spacing without camera labels. The test suite independently checks rendered corner locations against projected geometry and perturbs validation observations to check that training cannot see them.

Each run uses 12 fit and four held-out views, numbers 4, 8, 12 and 16. Samples differ only in noise. All runs use the same camera, poses and distortion family, with OpenCV in both rendering and fitting. One near-frontal training view has a relatively high reprojection residual. Held-out means can therefore be lower than the fit RMS. This is a controlled recovery test. It cannot predict error on physical prints or novel lenses.

## End-to-end check

Chromium 156.0.8078.79 with Playwright 1.62.0 loaded the CLI server, exercised view selection and overlays, saved and downloaded a report after refresh, ran a second seed, rejected a short upload, fitted the 16 generated seed-42 PNGs and downloaded the resulting calibration. A 390-pixel viewport check covered navigation and horizontal overflow.

The test passed that downloaded photo report to the CLI for held-out view 04. RMS perpendicular distance to independently fitted lines through the six detected rows dropped from 0.7970 px to 0.0257 px after correction. The pass threshold is below 20% of the uncorrected value. This is a separate straightness check on one synthetic view.

Chromium's printable target produced one landscape A4 page. A rasterized copy yielded the expected 9 × 6 corner grid. Physical printer scaling, real camera capture and other browsers were not tested.
