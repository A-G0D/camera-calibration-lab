"""Exercise the public CLI, generated PNG upload, UI state and downloads in Chromium."""

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

import cv2 as cv
import numpy as np
from playwright.sync_api import expect, sync_playwright

CLI = [sys.executable, "-m", "fieldglass"]


def curvature(path):
    # After correction each row of this planar grid should be straight.
    from fieldglass.calibrate import detect

    points = detect(cv.imread(str(path)), (9, 6)).reshape(6, 9, 2)
    rows = points - points.mean(axis=1, keepdims=True)
    minor = np.linalg.svd(rows, compute_uv=False)[:, 1]
    return np.linalg.norm(minor) / np.sqrt(54)


def visit(browser, base, fixtures):
    errors = []
    page = browser.new_page(viewport={"width": 1360, "height": 940})
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(base)
    expect(page.locator("#film button")).to_have_count(16, timeout=30000)
    page.locator("#verify").click()
    expect(page.locator("#truth tbody tr")).to_have_count(8)
    page.keyboard.press("Escape")
    page.locator("#bars button").nth(3).click()
    expect(page.locator("#split")).to_have_text("Held out")
    page.get_by_text("Residuals", exact=True).click()
    expect(page.locator("#annotation")).to_have_text("Vectors ×100")
    page.get_by_text("Undistort", exact=True).click()
    page.get_by_role("slider").press("ArrowRight")
    expect(page.get_by_role("slider")).to_have_value("51")
    expect(page.locator("#fixed")).to_be_visible()
    assert page.locator("#fixed").get_attribute("src") != page.locator(
        "#raw"
    ).get_attribute("src")
    page.locator("#save").click()
    page.reload()
    expect(page.locator("#film button")).to_have_count(16)
    page.get_by_text("Saved runs", exact=True).first.click()
    with page.expect_download() as d:
        page.get_by_label("Download report").click()
    record = json.loads(d.value.path().read_text())
    assert record["seed"] == 42 and "frames" not in record
    page.keyboard.press("Escape")
    page.get_by_role("button", name="New calibration").click()
    page.locator("[data-source=demo]").click()
    page.locator("[name=seed]").fill("73")
    page.get_by_role("button", name="Run simulation").click()
    expect(page.locator("#truthNote")).to_contain_text("Seed 73", timeout=30000)
    page.get_by_role("button", name="New calibration").click()
    page.locator("[data-source=upload]").click()
    files = sorted(fixtures.glob("*.png"))
    field = page.locator("[type=file]")
    field.set_input_files(files[:5])
    page.get_by_role("button", name="Calibrate photos").click()
    expect(page.locator(".error")).to_contain_text("9 to 24")
    field.set_input_files(files)
    page.get_by_role("button", name="Calibrate photos").click()
    expect(page.locator("#title")).to_have_text("Board photos", timeout=30000)
    expect(page.locator("#verify")).to_be_hidden()
    with page.expect_download() as d:
        page.locator("#export").click()
    fit = json.loads(d.value.path().read_text())
    assert fit["source"] == "upload" and "truth" not in fit and "frames" not in fit
    assert (
        len(fit["views"]) == 16
        and abs(fit["K"][0][0] - 750) < 2
        and fit["held_mean"] < 0.25
    )
    corrected = fixtures / "corrected.png"
    subprocess.run(
        [*CLI, "undistort", str(d.value.path()), str(files[3]), str(corrected)],
        check=True,
    )
    before, after = curvature(files[3]), curvature(corrected)
    print(f"Held-out view 04 row-line RMS {before:.4f} px before, {after:.4f} px after")
    assert after < before * 0.2
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.body.scrollWidth <= innerWidth")
    page.keyboard.press("ArrowLeft")
    expect(page.locator("#number")).to_have_text("View 16")
    assert not errors, errors
    print(
        f"Chromium {browser.version}: demo, ground truth, held-out selection, residuals, comparison, history, new seed, file validation, PNG upload, JSON export and mobile navigation passed."
    )


def main():
    with tempfile.TemporaryDirectory() as directory:
        fixtures = Path(directory) / "fixtures"
        subprocess.run([*CLI, "generate", str(fixtures)], check=True)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        base = f"http://127.0.0.1:{port}/"
        server = subprocess.Popen([*CLI, "serve", "--port", str(port)])
        try:
            for _ in range(100):
                if server.poll() is not None:
                    raise RuntimeError("Server exited")
                try:
                    with urlopen(base, timeout=1):
                        break
                except OSError:
                    time.sleep(0.1)
            with sync_playwright() as p:
                browser = p.chromium.launch(
                    executable_path=os.getenv("CHROMIUM") or shutil.which("chromium")
                )
                visit(browser, base, fixtures)
                browser.close()
        finally:
            server.terminate()
            server.wait(timeout=10)


if __name__ == "__main__":
    main()
