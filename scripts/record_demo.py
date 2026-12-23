"""Record the local demo as an end-to-end browser smoke test. Use a fresh local server."""

import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

out = Path("docs/demo")
out.mkdir(parents=True, exist_ok=True)

with sync_playwright() as p:
    browser = p.chromium.launch(
        channel=os.getenv("RELAY_BROWSER", "msedge"), headless=True
    )
    size = {"width": 1440, "height": 940}
    context = browser.new_context(
        viewport=size, record_video_dir=".relay/video", record_video_size=size
    )
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.set_default_timeout(42000)

    def click(name):
        page.get_by_role("button", name=name, exact=True).first.click()

    def capture(name):
        page.wait_for_timeout(600)
        page.screenshot(path=out / (name + ".png"))
        page.wait_for_timeout(1600)

    page.goto("http://127.0.0.1:8080/")
    page.wait_for_timeout(1200)
    if page.get_by_text("Restore service", exact=True).count():
        click("Restore service")
    expect(page.get_by_text("Simulate & investigate", exact=True)).to_be_visible()
    click("Local")
    capture("monitor")
    click("Simulate & investigate")
    report = page.get_by_text("View report", exact=True)
    expect(report).to_be_visible()
    capture("fault")
    report.click()
    expect(
        page.get_by_role(
            "heading", name="A lower API quota blocked scan updates", exact=True
        )
    ).to_be_visible()
    capture("diagnosis")
    click("Timeline")
    capture("timeline")
    click("Live flow")
    click("Restore service")
    click("Snapshot lab")
    page.get_by_label("Hide quota history", exact=False).check()
    gem = page.get_by_label("Use Gemini for planning and review")
    if gem.count():
        gem.uncheck()
    click("Run investigation")
    expect(page.get_by_text("Root cause still open", exact=True)).to_be_visible()
    capture("withheld")
    click("Snapshot lab")
    click("Run sales analytics demo")
    expect(
        page.get_by_text("Sales dashboard refresh delay", exact=True)
    ).to_be_visible()
    expect(
        page.get_by_role("heading", name="A required field was removed", exact=True)
    ).to_be_visible()
    capture("sales")
    click("Timeline")
    capture("lineage")
    assert not errors, errors
    video = page.video
    context.close()
    video.save_as(out / "Relay-demo.webm")
    browser.close()
    print("Live, timeline, holdout and analytics passed.")
