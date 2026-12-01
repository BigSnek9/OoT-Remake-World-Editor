"""What a bug report needs that nobody should have to look up (Options > Report a Bug, web/js/report.js; a design decision, 2026-12-01: an issue
should arrive with the facts needed, without back and forth to ask for them).

    GET /api/report  ->  {"editor": {"version": "1.0" | None, "commit": "2617185" | None, "date": "2026-11-26" | None},
                          "python": "3.14.0", "os": "Windows 11",
                          "game": {"kind": "Longshot", "version": "v3.0.0"} | None,
                          "errors": [...oot/errlog.py recent()...],
                          "issues": "https://github.com/<owner>/<repo>/issues/new?template=bug_report.yml"}

Read only, and NOTHING IN IT NAMES THE USER OR A FOLDER OF THEIRS: the game is its kind and version (not where it is), the errors are cleaned by
oot/errlog.py. The page shows all of it before anything is copied or sent.

version: the VERSION file beside server.py (one line). commit / date: the repository's HEAD, when this copy is a git clone (a downloaded zip has
neither: its VERSION says what it is). issues: this copy's own GitHub repository when its origin is one (a fork reports to the fork), else the
editor's home."""
import os
import platform
import re
import subprocess

from . import errlog
from .routes_ui import _git

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOME = "https://github.com/BigSnek9/OoT-Remake-World-Editor"
FORM = "/issues/new?template=bug_report.yml"
_GITHUB = re.compile(r"github\.com[:/]+([\w.-]+)/([\w.-]+?)(?:\.git)?/?$")


def version(root=ROOT):
    try:
        with open(os.path.join(root, "VERSION"), encoding="utf-8") as f: v = f.readline().strip()
    except OSError: return None
    return v[:40] or None


def _run(*args, root=ROOT):
    exe = _git()
    if not exe or not os.path.isdir(os.path.join(root, ".git")): return None
    try:
        r = subprocess.run([exe, *args], cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError): return None
    return r.stdout.strip() if r.returncode == 0 else None


def issues_url(origin):
    """the bug form of the GitHub repository `origin` names (https or ssh form); the editor's home for anything else"""
    m = _GITHUB.search(str(origin or "").strip())
    return (f"https://github.com/{m.group(1)}/{m.group(2)}" if m else HOME) + FORM


def editor(root=ROOT):
    head = _run("log", "-1", "--format=%h %cs", root=root)
    commit, date = (head.split(" ", 1) + [None])[:2] if head else (None, None)
    return {"version": version(root), "commit": commit, "date": date}


def report(query, body):
    game = None
    try:
        from . import runner
        d = runner.current()
        if d.get("ok"): game = {"kind": d.get("kind"), "version": d.get("version")}
    except Exception: game = None      # (no game chosen, a folder that went away: the report says so)
    return 200, {"editor": editor(), "python": platform.python_version(), "os": f"{platform.system()} {platform.release()}".strip(),
                 "game": game, "errors": errlog.recent(), "issues": issues_url(_run("remote", "get-url", "origin"))}


ROUTES = {("GET", "/api/report"): report}
