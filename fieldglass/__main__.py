"""Run the workbench, create labeled fixtures or evaluate a fresh fit."""

import argparse
import json
import platform
import time
from pathlib import Path

import cv2 as cv
import numpy as np

from . import synthetic
from .calibrate import demo

LIMITS = {
    "focal_px": 2.0,
    "center_px": 2.0,
    "radial": 0.02,
    "tangential": 0.001,
    "held_mean_px": 0.25,
    "missed_views": 0,
}


def evaluate(seed):
    start = time.perf_counter()
    report = demo(seed, previews=False)["report"]
    elapsed = time.perf_counter() - start
    delta = np.abs(np.array(report["K"]) - report["truth"]["K"])
    d = np.abs(np.array(report["D"]) - report["truth"]["D"])
    observed = {
        "focal_px": float(max(delta[0, 0], delta[1, 1])),
        "center_px": float(delta[:2, 2].max()),
        "radial": float(max(d[:2])),
        "tangential": float(max(d[2:4])),
        "held_mean_px": report["held_mean"],
        "missed_views": len(report["skipped"]),
    }
    return {
        "seed": seed,
        "observed": observed,
        "fit_rms_px": report["fit_rms"],
        "held_sd_px": report["held_sd"],
        "seconds": elapsed,
        "passed": all(observed[k] <= limit for k, limit in LIMITS.items()),
    }


def main():
    parser = argparse.ArgumentParser(prog="python -m fieldglass")
    commands = parser.add_subparsers(dest="command", required=True)
    server = commands.add_parser("serve")
    server.add_argument("--port", type=int, default=5050)
    bench = commands.add_parser("evaluate")
    bench.add_argument("--seeds", nargs="+", type=int, default=[42, 73, 101])
    fixture = commands.add_parser("generate")
    fixture.add_argument("directory", type=Path)
    fixture.add_argument("--seed", type=int, default=42)
    apply = commands.add_parser(
        "undistort", help="Correct a board image with an exported JSON report"
    )
    apply.add_argument("report", type=Path)
    apply.add_argument("image", type=Path)
    apply.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.command == "serve":
        from .server import app

        app.run(host="127.0.0.1", port=args.port, debug=False)
    elif args.command == "undistort":
        from .imaging import correct

        try:
            correct(args.report, args.image, args.output)
        except (ValueError, OSError, cv.error) as exc:
            parser.error(str(exc))
    elif args.command == "evaluate":
        if min(args.seeds) < 0:
            parser.error("Use nonnegative seeds.")
        rows = [evaluate(seed) for seed in args.seeds]
        print(
            json.dumps(
                {
                    "python": platform.python_version(),
                    "opencv": cv.__version__,
                    "numpy": np.__version__,
                    "limits": LIMITS,
                    "runs": rows,
                },
                indent=2,
            )
        )
        return int(not all(r["passed"] for r in rows))
    else:
        if args.seed < 0 or args.directory.exists():
            parser.error("Use a nonnegative seed and a new output directory.")
        args.directory.mkdir(parents=True)
        for i, frame in enumerate(synthetic.generate(args.seed), 1):
            if not cv.imwrite(str(args.directory / f"view-{i:02}.png"), frame):
                parser.error(f"Cannot write view {i}.")
        labels = dict(
            synthetic.labels(),
            seed=args.seed,
            square_mm=synthetic.PITCH,
            inner_corners=synthetic.PATTERN,
            image_size=synthetic.SIZE,
        )
        (args.directory / "truth.json").write_text(json.dumps(labels, indent=2) + "\n")


if __name__ == "__main__":
    raise SystemExit(main())
