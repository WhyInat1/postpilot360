"""Render an HTML file to PNG with headless Chromium.

Used for the README banner, the social preview, the logo PNG and site checks.
Needs the design extra: pip install "postpilot360[design]" && playwright install chromium

    python scripts/render.py <url> <out.png> <width> <height> [transparent] [--full]

<url> is a file:// or http(s) URL. Pass "transparent" to keep the page background
see-through (for the logo mark), and --full to capture the whole page height.
"""

from __future__ import annotations

import asyncio
import sys

from playwright.async_api import async_playwright


async def shot(url: str, out: str, width: int, height: int, transparent: bool, full: bool) -> None:
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await browser.new_page(viewport={"width": width, "height": height})
        await page.goto(url)
        await page.evaluate("document.fonts.ready")
        await page.wait_for_timeout(300)
        await page.screenshot(path=out, omit_background=transparent, full_page=full)
        await browser.close()


def main(argv: list[str]) -> int:
    flags = {a for a in argv if a in ("transparent", "--full")}
    args = [a for a in argv if a not in flags]
    if len(args) != 4:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    url, out, width, height = args
    asyncio.run(shot(url, out, int(width), int(height), "transparent" in flags, "--full" in flags))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
