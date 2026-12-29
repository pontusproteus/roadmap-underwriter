"""Retake the README screenshots from the demo.

Needs Playwright and a Chrome or Chromium browser:
    pip install playwright && playwright install chromium
Start the app first (roadmap-underwriter serve), then run:
    python scripts/screenshots.py [http://127.0.0.1:8000] [path-to-browser]
"""

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
OUT = Path(__file__).parents[1] / "docs" / "img"
BROWSER = sys.argv[2] if len(sys.argv) > 2 else None  # optional path to a browser


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=BROWSER) if BROWSER else p.chromium.launch()
        page = browser.new_page(viewport={"width": 1300, "height": 900}, device_scale_factor=1)
        page.route("**/fonts.googleapis.com/**", lambda r: r.abort())
        page.goto(URL)
        page.wait_for_timeout(1200)
        page.select_option("#books", "demo")
        page.wait_for_timeout(800)

        def shot(name: str, full: bool = False) -> None:
            page.wait_for_timeout(400)
            page.screenshot(path=str(OUT / name), full_page=full)
            print("saved", name)

        page.click("[data-view=steps]"); shot("steps.png")
        page.click(".bet-row[data-bet]"); shot("bet-file.png")
        page.click("[data-view=portfolio]"); shot("portfolio.png")
        page.click("[data-view=competitors]"); shot("competitors.png")
        page.click("[data-view=summary]"); shot("summary.png")
        page.click("[data-view=context]"); shot("context.png")
        page.click(".bet-row[data-bet]")
        page.evaluate("document.getElementById('fold-assumptions').open = true")  # folded away by default
        for head in page.query_selector_all(".a-head"):  # open the first assumption with a source to show
            head.click()
            if page.query_selector(".assumption [aria-expanded=true] ~ .evidence [data-source]") or page.is_visible(".evidence [data-source]"):
                break
        page.locator(".evidence [data-source]:visible").first.click(); shot("source.png")
        page.keyboard.press("Escape")
        page.click(".bet-row[data-bet]")
        page.click("[data-card]")
        page.wait_for_timeout(500)
        if page.query_selector(".card"):
            page.query_selector(".card").screenshot(path=str(OUT / "card.png")); print("saved card.png")
            page.keyboard.press("Escape")
        page.click("header button:has-text('Settings')"); shot("settings.png")
        browser.close()


if __name__ == "__main__":
    main()
