"""The start page's server routes, mounted by server.py (every oot/routes_*.py's ROUTES).

    GET /api/changelog?n=40&skip=0  ->  {"entries": [{"hash", "date", "subject", "body"}], "source": "git" | "file" | "none"}
        What changed lately, for the start page the editor shows before a map is loaded (web/js/home.js; a design decision,
        2026-11-17: the space where the editor will be shows what is new, from the commits and
        the changelog). The repository's own commits (git log), newest first; without git (a copy with no .git folder)
        CHANGELOG.json beside server.py if there is one, in the same shape; else no entries. Read only: nothing is written.
        skip: the page after the first `skip` entries (the start page loads the next as it is scrolled to: a design decision, 2026-11-18, an endless
        list that loads as it goes). Each page is kept until the next commit (a few, the newest asked kept).

CHANGELOG.json IS WRITTEN FOR A RELEASE (a copy downloaded as a zip has no .git, and its What's New would be empty):
    python -X utf8 -m oot.routes_ui          (from the editor's folder; prints how many entries it wrote)
WHICH ONE IS SHOWN: the file, when its newest entry is not a commit of this copy's own git history. That is the PUBLIC copy: it has one commit
a release (release.py), so its git log says nothing of what changed, and the file says all of it. The working copy the file was written from has
that commit, so there the git history is shown (it is newer than the file).
It holds the commits the start page shows: the ones web/whatsnew.json hides, and the ones whose own message says "What's New: hide", are left out
(the page would drop them anyway, and they are most of the history). Of a commit's message it keeps the heading and its "What's New ...:" line, which
is all the page reads (web/js/home.js noteInBody): the file is a sixth of the size. The heading of an entry that has a note is its note's
title, not the commit's own heading (those are written for this private history; release.py check reads the file as it reads any public file). A git clone never reads the file: its own history is newer.

WHERE IT STARTS (a design decision, 2026-12-01): at the first public version. SINCE is that moment; a commit made before it is never shown, from
git or in the file that is written, so the page begins with the note that says the editor is public and grows with each update after it. The
older notes (the tool being made) are in this repository's history: web/whatsnew.json before the commit that set SINCE.
"""
import json
import os
import re
import shutil
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEP, END = "\x1f", "\x1e"
SINCE = "2026-12-01T13:30:00+00:00"      # What's New starts here (see the module's text); None: the whole history
_cache = {"head": None, "pages": {}}      # (HEAD, and (n, skip, since) -> its entries, while HEAD is the same)


def _git():
    exe = shutil.which("git")
    if exe: return exe
    for p in (r"C:\Program Files\Git\cmd\git.exe", r"C:\Program Files (x86)\Git\cmd\git.exe"):
        if os.path.isfile(p): return p
    return None


def _from_git(n, skip=0, since=SINCE):
    exe = _git()
    if not exe or not os.path.isdir(os.path.join(ROOT, ".git")): return None
    run = lambda *a: subprocess.run([exe, *a], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                    timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    head = run("rev-parse", "HEAD")
    if head.returncode != 0: return None
    if _cache["head"] != head.stdout.strip(): _cache["head"], _cache["pages"] = head.stdout.strip(), {}
    pages = _cache["pages"]
    if (n, skip, since) in pages: return pages[(n, skip, since)]
    out = run("log", f"-n{n}", f"--skip={skip}", "--no-merges", *([f"--since={since}"] if since else []), f"--format=%h{SEP}%cI{SEP}%s{SEP}%b{END}")
    if out.returncode != 0: return None
    entries = []
    for rec in out.stdout.split(END):
        rec = rec.strip("\r\n")
        if not rec: continue
        parts = rec.split(SEP)
        if len(parts) < 4: continue
        h, date, subject, body = parts[0], parts[1], parts[2], parts[3]
        body = "\n".join(l for l in body.strip().splitlines() if not l.lower().startswith("co-authored-by:")).strip()
        entries.append({"hash": h, "date": date, "subject": subject, "body": body})
    if len(pages) >= 24: pages.pop(next(iter(pages)))      # (a few pages kept, the oldest asked let go)
    pages[(n, skip, since)] = entries
    return entries


def _from_file(n, skip=0):
    p = os.path.join(ROOT, "CHANGELOG.json")
    if not os.path.isfile(p): return None
    try:
        with open(p, encoding="utf-8") as f: data = json.load(f)
    except (OSError, ValueError): return None
    items = data.get("entries", data) if isinstance(data, dict) else data
    return [e for e in items if isinstance(e, dict) and e.get("subject")][skip:skip + n] if isinstance(items, list) else None


def changelog(query, body):
    try: n = max(1, min(200, int((query.get("n") or ["40"])[0] if isinstance(query.get("n"), list) else query.get("n") or 40)))
    except (TypeError, ValueError): n = 40
    try: skip = max(0, int((query.get("skip") or ["0"])[0] if isinstance(query.get("skip"), list) else query.get("skip") or 0))
    except (TypeError, ValueError): skip = 0
    got = None
    if not _file_first():
        try: got = _from_git(n, skip)
        except (OSError, subprocess.SubprocessError): got = None
    if got is not None: return 200, {"entries": got, "source": "git"}
    got = _from_file(n, skip)
    if got is not None: return 200, {"entries": got, "source": "file"}
    return 200, {"entries": [], "source": "none"}


_first = {}      # the file's (time, size) -> whether it comes first (asked of git once for each state of the file)


def _file_first(root=None):
    """True when CHANGELOG.json tells more than this copy's git history: its newest entry is not a commit here (see the module's text). False with
    no file (then git or nothing), or no git (then the file is read anyway)"""
    root = root or ROOT
    p = os.path.join(root, "CHANGELOG.json")
    try: key = (root, os.path.getmtime(p), os.path.getsize(p))
    except OSError: return False
    if key in _first: return _first[key]
    out = False
    exe = _git()
    if exe and os.path.isdir(os.path.join(root, ".git")):
        try:
            with open(p, encoding="utf-8") as f: data = json.load(f)
            items = data.get("entries", data) if isinstance(data, dict) else data
            newest = str(items[0].get("hash") or "") if isinstance(items, list) and items and isinstance(items[0], dict) else ""
            if re.fullmatch(r"[0-9a-f]{7,40}", newest):
                r = subprocess.run([exe, "cat-file", "-e", newest + "^{commit}"], cwd=root, capture_output=True, timeout=10,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                out = r.returncode != 0
        except (OSError, ValueError, subprocess.SubprocessError): out = False
    _first.clear()
    _first[key] = out
    return out


HIDE = re.compile(r"^What's New:\s*hide\s*$", re.I | re.M)
NOTE = re.compile(r"^What's New(?:\s*\(\w+\))?:.*$", re.I | re.M)      # (the line web/js/home.js noteInBody reads)
TITLE = re.compile(r"^What's New(?:\s*\(\w+\))?:\s*(.+?)\s*\|\s*.+$", re.I)      # (its title: "What's New (logic): Title - Section | Text")


def shown(entries, notes):
    """the entries the start page shows: not hidden by web/whatsnew.json (by the commit's first 7 letters), nor by their own "What's New: hide" line"""
    out = []
    for e in entries:
        n = notes.get(str(e.get("hash") or "")[:7])
        if isinstance(n, dict) and n.get("hide"): continue
        if HIDE.search(e.get("body") or ""): continue
        out.append(e)
    return out


def write_changelog(path=None, notes_path=None, since=SINCE):
    """CHANGELOG.json from this clone's history (see the module's text) -> how many entries; None when this copy has no git history to read"""
    got = _from_git(100000, 0, since)
    if got is None: return None
    try:
        with open(notes_path or os.path.join(ROOT, "web", "whatsnew.json"), encoding="utf-8") as f: notes = json.load(f)
    except (OSError, ValueError): notes = {}
    notes = notes if isinstance(notes, dict) else {}
    entries = []
    for e in shown(got, notes):
        m = NOTE.search(e.get("body") or "")
        line = m.group(0).strip() if m else ""
        # (THE FILE IS PUBLIC, the commit headings are written for this private history. An entry with a note, in whatsnew.json or in its own
        # message, shows the note and never its heading: so its heading in the file is the note's title. One with no note shows its heading as it is)
        n = notes.get(str(e.get("hash") or "")[:7])
        if isinstance(n, list): n = next((x for x in n if isinstance(x, dict) and x.get("title") and x.get("text")), None)      # (several notes: the first one's title)
        title = n.get("title") if isinstance(n, dict) and n.get("title") and n.get("text") else None
        if title: line = ""      # (whatsnew.json's note is the one shown: the commit's own line is not needed, and may be the wording it replaced)
        else:
            t = TITLE.match(line)
            title = t.group(1).strip() if t else None
        entries.append(dict(e, subject=title or e.get("subject") or "", body=line))
    path = path or os.path.join(ROOT, "CHANGELOG.json")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"entries": entries}, f, ensure_ascii=False, separators=(",", ":"))
        f.write("\n")
    os.replace(tmp, path)
    return len(entries)


ROUTES = {("GET", "/api/changelog"): changelog}


if __name__ == "__main__":
    n = write_changelog()
    print("no git history here: nothing written" if n is None else f"CHANGELOG.json: {n} entr{'y' if n == 1 else 'ies'}")
