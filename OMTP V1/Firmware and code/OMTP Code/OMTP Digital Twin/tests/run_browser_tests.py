"""Automated browser checks of the web twin (OMTP-WEBTWIN-REQ §12), with Playwright and the
installed Chrome (or Edge / Firefox):

    py -3.14 tests/run_browser_tests.py                    # tests.html + the built page, headless Chrome
    py -3.14 tests/run_browser_tests.py --browser msedge   # Edge (also: firefox, if installed for Playwright)
    py -3.14 tests/run_browser_tests.py --fps-seconds 60 --headed   # W-T8 on the real display
    py -3.14 tests/run_browser_tests.py --screenshots      # W-T10: every tab, light and dark -> tests/screenshots/

Checks: W-T1..T6 (tests.html, golden vectors), W-T7 (OMTP_Digital_Twin.html from file:// with the
network disabled: no console errors, no network requests, under 10 MB), W-T8 (frame rate while the
simulation runs live), and a scripted pass through tabs, scenarios, tour, CSV import, exports and
the theme toggle. Exit code 0 = all passed.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PAGE = ROOT / "OMTP_Digital_Twin.html"
RUNS = ROOT.parent / "data" / "runs"


def launch(p, browser: str, headed: bool):
    if browser == "firefox":
        return p.firefox.launch(headless=not headed)
    return p.chromium.launch(channel=browser, headless=not headed)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--browser", default="chrome", help="chrome | msedge | firefox")
    ap.add_argument("--headed", action="store_true", help="show the browser window (for a true frame-rate test)")
    ap.add_argument("--fps-seconds", type=float, default=10.0, help="seconds of live simulation for the frame-rate test (W-T8: 60)")
    ap.add_argument("--screenshots", action="store_true", help="save every tab in light and dark to tests/screenshots/")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    fails: list[str] = []

    def check(ok: bool, what: str):
        print(("PASS " if ok else "FAIL ") + what, flush=True)
        if not ok:
            fails.append(what)

    size = PAGE.stat().st_size
    check(size < 10 * 1024 * 1024, f"W-T7 size {size / 1e6:.2f} MB < 10 MB")
    with sync_playwright() as p:
        b = launch(p, a.browser, a.headed)
        # ---- W-T1..T6: tests.html
        pg = b.new_page()
        errs: list[str] = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto((HERE / "tests.html").as_uri())
        pg.wait_for_function("window.OMTP_TESTS_DONE === true", timeout=120000)
        res = pg.evaluate("window.OMTP_TEST_RESULTS")
        for r in res:
            check(bool(r["pass"]), f"{r['id']} {r['name']}: {r.get('detail', '')}")
        check(not errs, "tests.html without page errors" + (": " + "; ".join(errs) if errs else ""))
        pg.close()

        # ---- W-T7: the built page from file:// with the network disabled
        ctx = b.new_context(viewport={"width": 1920, "height": 1080}, accept_downloads=True)
        try:
            ctx.set_offline(True)
        except Exception:  # noqa: BLE001 - not every browser supports it
            pass
        requests: list[str] = []
        ctx.on("request", lambda r: requests.append(r.url) if r.url.startswith(("http:", "https:", "ws:", "wss:", "ftp:")) else None)  # browser-internal pages (edge://) are not the page's
        pg = ctx.new_page()
        cons: list[str] = []
        pg.on("console", lambda m: cons.append(f"{m.type}: {m.text}") if m.type in ("error", "warning") else None)
        pg.on("pageerror", lambda e: cons.append(f"pageerror: {e}"))
        t0 = time.time()
        pg.goto(PAGE.as_uri())
        pg.wait_for_function("window.OMTP && OMTP.ui && OMTP.ui.app && OMTP.ui.app.ready === true", timeout=30000)
        check(time.time() - t0 < 2.0 or a.browser == "firefox", f"W-G9 interactive in {time.time() - t0:.2f} s (< 2 s)")
        # every tab
        for i in range(1, 7):
            pg.keyboard.press(str(i))
            pg.wait_for_timeout(400)
        # scenarios
        names = pg.evaluate("Object.keys(OMTP.ui.app.SCEN)")
        for n in names:
            pg.select_option("#scenario", n)
            pg.wait_for_timeout(350)
        check(len(names) >= 5, f"W-U7 {len(names)} built-in scenarios applied")
        # tour
        pg.click("#btn-tour")
        steps = pg.evaluate("OMTP.ui.tour.STEPS.length")
        for _ in range(steps):
            pg.wait_for_timeout(450)
            pg.click("#tour-next")
        check(pg.evaluate("document.querySelector('.tour') === null"), f"W-U6 tour ran through {steps} steps and closed")
        # CSV import (W-D2)
        pg.keyboard.press("5")
        pg.wait_for_timeout(300)
        sample = (sorted(RUNS.glob("omtp_step_*.csv")) or sorted((ROOT.parent / "data" / "reference").glob("*/runs/omtp_step_*.csv")))[-1]
        pg.set_input_files("#import-csv", str(sample))
        pg.wait_for_timeout(1200)
        imported = pg.evaluate("OMTP.ui.app.imported.length")
        check(imported == 1 and pg.evaluate("OMTP.ui.app.S.input.runId").startswith("import:"), f"W-D2 imported {sample.name}")
        # export (W-R3): downloads
        with pg.expect_download(timeout=10000) as dl:
            pg.click("#btn-export")
        check(dl.value.suggested_filename.endswith((".png", ".csv")), f"W-R3 export download {dl.value.suggested_filename}")
        pg.wait_for_timeout(2500)
        # theme toggle, keyboard
        pg.click("#btn-theme"); pg.wait_for_timeout(200); pg.click("#btn-theme"); pg.wait_for_timeout(200)
        pg.keyboard.press("1"); pg.keyboard.press(" "); pg.wait_for_timeout(200)
        paused = pg.evaluate("!OMTP.ui.app.live.playing")
        t1 = pg.evaluate("OMTP.ui.app.live.t"); pg.keyboard.press("ArrowRight"); t2 = pg.evaluate("OMTP.ui.app.live.t")
        check(paused and abs(t2 - t1 - 0.01) < 1e-6, "W-U8 Space pauses, → scrubs 10 ms")
        pg.keyboard.press("r"); pg.keyboard.press(" ")
        # W-T8: frame rate while the simulation runs live
        pg.select_option("#scenario", "rig")
        pg.wait_for_timeout(500)
        pg.evaluate("OMTP.ui.app.live.stats.samples = []")
        pg.wait_for_timeout(int(a.fps_seconds * 1000))
        fps = pg.evaluate("OMTP.ui.app.live.stats.samples")
        lo = min(fps) if fps else 0
        check(bool(fps) and lo >= 50, f"W-T8 frame rate over {a.fps_seconds:.0f} s: min {lo:.0f}, mean {sum(fps) / max(1, len(fps)):.0f} fps "
              f"({'headed' if a.headed else 'headless: not vsync-limited'})")
        check(not cons, "W-T7 no console errors or warnings" + (": " + " | ".join(cons[:5]) if cons else ""))
        check(not requests, "W-T7 no network requests" + (": " + ", ".join(requests[:5]) if requests else ""))
        # ---- W-T10 screenshots
        if a.screenshots:
            out = HERE / "screenshots"
            out.mkdir(exist_ok=True)
            for theme in ("light", "dark"):
                for i in range(1, 7):
                    sp = ctx.new_page()
                    sp.goto(PAGE.as_uri() + f"#tab={i}&theme={theme}&paused=1&t=1.2")
                    sp.wait_for_function("window.OMTP && OMTP.ui.app && OMTP.ui.app.ready === true")
                    sp.wait_for_timeout(700)
                    key = sp.evaluate(f"OMTP.ui.app.tabs[{i - 1}].key")
                    sp.screenshot(path=str(out / f"tab{i}_{key}_{theme}.png"), full_page=False)
                    full = sp.evaluate("document.querySelector('.panes').scrollHeight")
                    sp.set_viewport_size({"width": 1920, "height": min(6000, full + 420)})
                    sp.wait_for_timeout(400)
                    sp.screenshot(path=str(out / f"tab{i}_{key}_{theme}_full.png"), full_page=False)
                    sp.close()
            print(f"screenshots in {out}")
        b.close()
    print(f"\n{'ALL PASSED' if not fails else str(len(fails)) + ' FAILED'}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
