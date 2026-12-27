"""The quality check: a real browser opens every page of the app, on a desktop
and a phone-sized screen, in light and dark, and fails if anything is wrong a
person would notice:

- the page doesn't load, or shows an error;
- the browser reports an error, including anything the app's security
  headers blocked (an inline style or script, an outside font);
- something is wider than the screen, so the page scrolls sideways;
- the axe checker finds an accessibility problem (contrast, missing labels,
  headings out of order, and so on).

It saves a screenshot of each one in quality/screenshots/ (CI keeps them with
the run), so a person can look at what changed.

Run it:   python -m pytest -q quality
Once:     python -m playwright install chromium   (the browser it uses)
Settings: quality/pages.yaml
"""

from __future__ import annotations

import os
import re
import threading
from importlib import resources
from pathlib import Path

import pytest
import yaml
from werkzeug.serving import make_server

ROOT = Path(__file__).resolve().parent.parent
SETTINGS = yaml.safe_load((ROOT / "quality" / "pages.yaml").read_text()) or {}
SHOTS = ROOT / "quality" / "screenshots"
SCREENS = {
    "desktop": {"viewport": {"width": 1280, "height": 800}},
    "phone": {"viewport": {"width": 390, "height": 844}, "is_mobile": True, "has_touch": True, "device_scale_factor": 2},
}
SCHEMES = ("light", "dark")
# Rules from the WCAG 2.2 A and AA levels, plus axe's best practices.
AXE_RULES = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"]


def environ() -> dict:
    groups = ",".join(SETTINGS.get("groups") or [])
    return {"SIGN_IN": "dev", "DEV_USER": SETTINGS.get("sign_in_as") or "owner@school.org", "DEV_GROUPS": groups,
            "STORE": "memory", "DEMO": "1", "GROUPS": "none", "APP_ENV": "quality",
            "ROLES_FILE": str(ROOT / (SETTINGS.get("roles_file") or "tests/roles.test.yaml"))}


def make_app():
    from app import create_app
    return create_app(environ=environ())


def pages() -> list[str]:
    """Every page with a plain address, plus those listed in pages.yaml, less those skipped."""
    app = make_app()
    found = sorted({r.rule for r in app.url_map.iter_rules()
                    if "GET" in r.methods and not r.arguments and r.endpoint != "static"
                    and not r.rule.startswith("/api/")
                    and not r.endpoint.startswith("google.")})  # trips to Google's sign-in, not pages
    skipped = {s["path"] if isinstance(s, dict) else s for s in SETTINGS.get("skip") or []}
    listed = [p for p in SETTINGS.get("pages") or [] if p not in found]
    return [p for p in found + listed if p not in skipped]


@pytest.fixture(scope="session")
def base_url():
    server = make_server("127.0.0.1", 0, make_app(), threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    # The sign-in library refuses changes from other sites, so the browser must
    # reach the app at the address it thinks it's on.
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.fixture(scope="session")
def browser():
    sync_api = pytest.importorskip("playwright.sync_api", reason="pip install -r requirements-dev.txt")
    with sync_api.sync_playwright() as p:
        b = p.chromium.launch(executable_path=os.environ.get("QUALITY_BROWSER") or None)
        yield b
        b.close()


@pytest.fixture(scope="session")
def axe_source() -> str:
    return (resources.files("axe_playwright_python") / "axe.min.js").read_text()


def shot_name(path: str, screen: str, scheme: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", path.lower()).strip("-") or "home"
    return f"{slug}-{screen}-{scheme}.png"


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("screen", list(SCREENS))
@pytest.mark.parametrize("path", pages())
def test_page(browser, base_url, axe_source, path, screen, scheme):
    context = browser.new_context(**SCREENS[screen], color_scheme=scheme)
    page = context.new_page()
    problems: list[str] = []
    page.on("console", lambda m: m.type == "error" and problems.append(
        f"browser error: {m.text}" + (f" ({m.location.get('url')})" if m.location.get("url") else "")))
    page.on("pageerror", lambda e: problems.append(f"script error: {e}"))
    try:
        response = page.goto(base_url + path, wait_until="networkidle")
        if response is None or response.status >= 400:
            problems.append(f"the page answered {response.status if response else 'nothing'}")
        page.wait_for_timeout(150)  # let anything that animates in settle
        wide = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        if wide > 1:
            culprit = page.evaluate("""() => {
                const w = window.innerWidth;
                const el = [...document.querySelectorAll('body *')].find(e => e.getBoundingClientRect().right > w + 1);
                return el ? el.outerHTML.slice(0, 120) : '';
            }""")
            problems.append(f"the page is {wide}px wider than the screen, so it scrolls sideways (first wide part: {culprit})")
        # The checker runs through the browser's developer tools, so the app's security
        # headers stay on and still catch anything that breaks them.
        result = page.evaluate(
            "async ([src, tags]) => { (0, eval)(src); const r = await axe.run(document, {runOnly: {type: 'tag', values: tags}}); "
            "return r.violations.map(v => ({id: v.id, impact: v.impact, help: v.help, "
            "where: v.nodes.slice(0, 3).map(n => n.target.join(' '))})); }",
            [axe_source, AXE_RULES])
        for v in result:
            problems.append(f"accessibility ({v['impact']}): {v['help']} [{v['id']}] at {', '.join(v['where'])}")
        SHOTS.mkdir(exist_ok=True)
        page.screenshot(path=str(SHOTS / shot_name(path, screen, scheme)), full_page=True)
    finally:
        context.close()
    assert not problems, f"{path} on a {screen} in {scheme} mode:\n  " + "\n  ".join(problems)
