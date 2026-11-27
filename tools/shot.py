#!/usr/bin/env python3
"""Dev only: screenshot a running command center at 1440 and 2560 wide.

    python3 tools/shot.py "<url with ?t=token>" out/
"""
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from playwright.sync_api import sync_playwright

SIZES = {1440: 900, 2560: 1440}
VIEWS = ("passbook", "insights", "settings")


def main(url, outdir):
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    base = urlunsplit(urlsplit(url)._replace(fragment=""))
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for width, height in SIZES.items():
            page = browser.new_page(viewport={"width": width, "height": height})
            page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
            page.on("pageerror", lambda e: errors.append(str(e)))
            for view in VIEWS:
                page.goto(base + "#" + view)
                page.wait_for_load_state("networkidle")
                page.evaluate("document.fonts.ready")
                page.wait_for_timeout(600)
                page.screenshot(path=str(out / ("v-%s-%d.png" % (view, width))))
                page.screenshot(path=str(out / ("full-%s-%d.png" % (view, width))), full_page=True)
            page.close()
        browser.close()
    print("console errors: %d" % len(errors))
    for line in errors:
        print("  " + line)
    return 1 if errors else 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1], sys.argv[2]))
