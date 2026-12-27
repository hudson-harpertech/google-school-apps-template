#!/usr/bin/env python3
"""Choose how a new app's pages are made, once, right after "Use this template".

    python3 scripts/starter.py react   # a React front end (web/) and a JSON API (app/api.py)
    python3 scripts/starter.py plain   # keep the plain HTML pages (app/templates/)

Either way, the starters/ folder goes away afterwards. Commit the result on a
branch and open a pull request like any other change.

React is the better start for anything app-like (lists you filter, panels,
things that change without reloading); plain pages suit a simple form or
board. Both use the same sign-in, roles, data and checks.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STARTERS = ROOT / "starters"
PLAIN_ONLY = ["app/templates/base.html", "app/templates/home.html", "app/static/app.css"]
NPM_UPDATES = """
  - package-ecosystem: npm
    directory: /web
    schedule: { interval: weekly }
    cooldown: { default-days: 14 }
    groups:
      web: { patterns: ["*"] }
"""


def react(force: bool) -> int:
    src = STARTERS / "react"
    if not src.is_dir():
        print("There's no starters/react folder here: this app has already chosen how its pages are made.")
        return 1
    if (ROOT / "web").exists():
        print("This app already has a web/ folder.")
        return 1
    untouched = (ROOT / "app" / "templates" / "home.html").exists() and "announcements board" in (ROOT / "app" / "views.py").read_text()
    if not untouched and not force:
        print("app/ has changed from the example, and the React starter replaces app/__init__.py, app/views.py and\n"
              "tests/test_app.py. Run again with --force if that's what you want.")
        return 1
    for path in sorted(p for p in src.rglob("*") if p.is_file() and "node_modules" not in p.parts):
        rel = path.relative_to(src)
        dest = ROOT / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, dest)
        print(f"  added   {rel}")
    for rel in PLAIN_ONLY:
        if (ROOT / rel).exists():
            (ROOT / rel).unlink()
            print(f"  removed {rel}")
    updates = ROOT / ".github" / "dependabot.yml"
    if updates.exists():
        text = updates.read_text()
        text = text.replace("directory: /starters/react/web", "directory: /web")
        if "directory: /web" not in text:
            text = text.rstrip("\n") + "\n" + NPM_UPDATES
        updates.write_text(text)
        print("  updated .github/dependabot.yml (front-end package updates)")
    shutil.rmtree(STARTERS)
    print("  removed starters/")
    print("\nDone. Next, on your computer or in Codespaces:\n"
          "  cd web && npm ci --ignore-scripts && npm run build && cd ..\n"
          "  SIGN_IN=dev DEV_USER=test@example.org STORE=memory python -m pytest -q tests\n"
          "  python -m pytest -q quality\n"
          "Then commit on a branch and open a pull request. web/README.md says how the front end works.")
    return 0


def plain() -> int:
    if STARTERS.is_dir():
        shutil.rmtree(STARTERS)
        updates = ROOT / ".github" / "dependabot.yml"
        if updates.exists():
            text = updates.read_text()
            start = text.find("  - package-ecosystem: npm\n    directory: /starters/react/web")
            if start >= 0:
                end = text.find("\n  - package-ecosystem", start + 10)
                updates.write_text(text[:start] + (text[end + 1:] if end >= 0 else ""))
        print("Removed starters/. The app keeps its plain HTML pages.")
    else:
        print("Nothing to do: there's no starters/ folder.")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("kind", choices=["react", "plain"])
    p.add_argument("--force", action="store_true", help="replace app files even if they've changed")
    args = p.parse_args(argv)
    return react(args.force) if args.kind == "react" else plain()


if __name__ == "__main__":
    sys.exit(main())
