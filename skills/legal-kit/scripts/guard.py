#!/usr/bin/env python3
"""Check that the legal pages legal-kit made are still in the project. Python 3.9+, standard library only.

    python3 .legal/guard.py [--root DIR]

The legal-kit skill copies this file into .legal/ of a project so that CI can run it. It needs nothing else: only
Python and .legal/state.json, both committed. It reads the files listed there, writes nothing and opens no network.

A listed file with a "route" is one without which a public legal page does not open. The other files (forms, the
consent banner, the footer) and changed texts only give warnings: whether a change is right is for a person to say.
A file that differs only in line endings (CRLF or LF) counts as unchanged. The project is the folder that holds
.legal/, or --root.

Exit codes: 0 the pages are in place (warnings may follow), 1 a file of a legal page is missing,
2 .legal/state.json is absent or damaged, nothing was checked.
"""

import argparse
import hashlib
import json
import os
import posixpath
import re
import sys
import unicodedata

STATE = ".legal/state.json"
SKIPPED_KINDS = ("rules", "agent-link", "guard")
WHAT = {"page": "part of a legal page", "checkbox": "form with the consent checkbox",
        "banner": "cookie banner or counter loader", "footer": "footer with the owner's details",
        "consent-log": "consent log"}


class StateError(Exception):
    """.legal/state.json cannot be used: nothing was checked."""


def warn(message):
    sys.stderr.write("warning: %s\n" % message)


def default_root():
    folder = os.path.dirname(os.path.abspath(__file__))
    return os.path.dirname(folder) if os.path.basename(folder) == ".legal" else "."


def load_managed(root):
    source = os.path.join(root, *STATE.split("/"))
    if not os.path.isfile(source):
        raise StateError("%s is not in %s. Commit it together with .legal/guard.py and check that .gitignore does not "
                         "exclude it; if it was never made, run the legal-kit skill" % (STATE, os.path.abspath(root)))
    repair = "Restore it from git or run the legal-kit skill again"
    try:
        with open(source, "rb") as handle:
            data = json.loads(handle.read().decode("utf-8-sig"))
    except OSError as exc:
        raise StateError("%s cannot be read (%s). %s" % (STATE, exc.strerror or exc, repair))
    except (ValueError, RecursionError) as exc:  # RecursionError: brackets nested too deep
        raise StateError("%s is not valid JSON (%s), perhaps after a merge conflict. %s" % (STATE, exc, repair))
    managed = data.get("managed") if isinstance(data, dict) else None
    if not isinstance(managed, list):
        raise StateError('%s has no "managed" list of files. %s' % (STATE, repair))
    return managed


def inside(name):
    """True for a relative path that stays in the project, whichever separator it was written with."""
    plain = name.replace("\\", "/")
    return bool(name) and not (plain.startswith("/") or re.match(r"[A-Za-z]:", plain) or ".." in plain.split("/"))


def locate(root, name):
    """The file on disk, or None. The path may have been recorded on another system."""
    for spelling in (name, name.replace("\\", "/")):
        for form in (spelling, unicodedata.normalize("NFC", spelling), unicodedata.normalize("NFD", spelling)):
            full = os.path.join(root, *form.split("/"))
            if os.path.isfile(full):
                return full
    return None


def unchanged(data, digest):
    """True when the bytes, or the same text with the other line endings, have the recorded sha256."""
    unix = data.replace(b"\r\n", b"\n")
    return digest.lower() in {hashlib.sha256(form).hexdigest() for form in (data, unix, unix.replace(b"\n", b"\r\n"))}


def check_file(root, name, kind, route, digest):
    """False when a file of a legal page is missing; everything else is only a warning."""
    label = "%s (%s)" % (name, "legal page %s" % route if route else WHAT.get(kind, "file made by legal-kit"))
    full = locate(root, name)
    if full is None:
        if route:
            sys.stderr.write("missing legal page: %s (%s). Visitors cannot open it. Restore the file; if the page was "
                             "moved or removed on purpose, run the legal-kit skill again so that it updates %s\n"
                             % (route, name, STATE))
            return False
        warn("%s is missing. Restore the file; if it was removed on purpose, run the legal-kit skill again so that it "
             "updates %s" % (label, STATE))
        return True
    if not isinstance(digest, str):
        warn("%s has no sha256 in %s, so changes to it cannot be seen. Run the legal-kit skill again" % (label, STATE))
        return True
    try:
        with open(full, "rb") as handle:
            data = handle.read()
    except OSError as exc:
        warn("%s cannot be read (%s). Check the permissions of the file" % (label, exc.strerror or exc))
        return True
    if not unchanged(data, digest):
        warn("%s was changed after legal-kit wrote it. Make sure the change is intended and the legal text or the "
             "consent is still right; the legal-kit skill can check it" % label)
    return True


def check(root):
    """Exit code after checking every file of .legal/state.json."""
    routes, missing = [], False
    for number, item in enumerate(load_managed(root), 1):
        name, route = (item.get("path"), item.get("route")) if isinstance(item, dict) else (None, None)
        if not isinstance(name, str) or not inside(name) or not (route is None or isinstance(route, str)):
            warn("entry %d of %s was skipped: it needs a path inside the project and, for a page, its address as "
                 "text (found %s). Run the legal-kit skill again" % (number, STATE, json.dumps(item, ensure_ascii=False)[:200]))
            continue
        kind = item.get("kind") if isinstance(item.get("kind"), str) else None
        if kind in SKIPPED_KINDS or posixpath.normpath(name.replace("\\", "/")).startswith(".legal/"):
            continue
        if route and route not in routes:
            routes.append(route)
        if not check_file(root, name, kind, route, item.get("sha256")):
            missing = True
    if missing:
        return 1
    if routes:
        print("legal-kit guard: %d legal page%s in place: %s"
              % (len(routes), "" if len(routes) == 1 else "s", ", ".join(routes)))
    else:
        warn("the legal pages were not checked: no file in %s has a route (the address of its page). Run the "
             "legal-kit skill again, it adds the routes" % STATE)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="guard.py", description="Check that the legal pages listed in .legal/state.json are still in the project.")
    parser.add_argument("--root", help="project folder (default: the folder that holds .legal/)")
    args = parser.parse_args(argv)
    try:
        return check(default_root() if args.root is None else args.root)
    except StateError as exc:
        sys.stderr.write("cannot check the legal pages: %s\n" % exc)
        return 2


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):  # a CI console may not know the letters of a file name
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    sys.exit(main())
