"""scripts/starter.py: choosing React or plain pages for a new app, in a copy of this repo."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def copy(tmp_path):
    if not (ROOT / "starters" / "react").is_dir():
        pytest.skip("this app has already chosen its starter")
    dest = tmp_path / "app"
    shutil.copytree(ROOT, dest, ignore=shutil.ignore_patterns(".git", "node_modules", "__pycache__", ".pytest_cache"))
    return dest


def run(copy, *args):
    return subprocess.run([sys.executable, str(copy / "scripts" / "starter.py"), *args], cwd=copy,
                          capture_output=True, text=True)


def test_react_puts_the_front_end_in_place(copy):
    r = run(copy, "react")
    assert r.returncode == 0, r.stdout + r.stderr
    assert (copy / "web" / "package-lock.json").exists() and (copy / "app" / "api.py").exists()
    assert not (copy / "app" / "templates" / "home.html").exists() and not (copy / "starters").exists()
    assert "json_api" in (copy / "app" / "api.py").read_text()
    updates = (copy / ".github" / "dependabot.yml").read_text()
    assert "directory: /web" in updates and "/starters/" not in updates
    assert run(copy, "react").returncode == 1  # only once


def test_react_wont_overwrite_a_changed_app(copy):
    views = copy / "app" / "views.py"
    views.write_text(views.read_text().replace("announcements board", "homework tracker"))
    r = run(copy, "react")
    assert r.returncode == 1 and "--force" in r.stdout and not (copy / "web").exists()


def test_plain_keeps_the_html_pages(copy):
    assert run(copy, "plain").returncode == 0
    assert (copy / "app" / "templates" / "home.html").exists() and not (copy / "starters").exists()
    assert "npm" not in (copy / ".github" / "dependabot.yml").read_text()
