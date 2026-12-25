#!/usr/bin/env python3
"""Compare the legal side of two git states of a project. Python 3.9+, standard library only (runs git, read-only).

    scan_diff.py ROOT [--base REF] [--head REF] [--catalog C]

The base is the merge base of --base (default: the first that exists of origin/HEAD, origin/main, origin/master,
main, master) and the head. The head is the working tree with its untracked files, or the commit of --head, which
is read without a checkout. ROOT may be a folder of a larger repository: only that folder is compared. Files under
.gitignore are not seen in either state. Only changed files are scanned in both states with scan_repo.py;
unchanged files are read at most once, to tell a new feature from one the project already has.

Prints JSON; paths are relative to ROOT:

  base, head            {"ref", "commit"}; base.commit is the merge base, head is null/null for the working tree
  files                 added, modified and deleted files; a moved file is one deleted and one added
  features_added        in the changed files now, nowhere in the base; with evidence
  features_removed      in the changed files of the base, nowhere now
  features_to_check     features_added and features with more matches than before, wherever the matches moved to;
                        also, for each form of forms_added and forms_changed (after), the forms.*, auth.* and
                        commerce.* features of its file, or forms.generic when there are none and the form has a
                        field
  only_in_legal_pages   features whose new matches are all words of a legal text (a policy names the counter) and
                        that no new or changed form needs: left out of features_to_check, not out of
                        features_added. Only markup and plain text count, and there only what stands outside
                        scripts, forms, template code and every tag but a link; in doubt it is a feature to check
  forms_added, forms_changed, forms_removed
                        forms as scan_repo.py describes them, compared by fields, consent checkbox and its
                        pre-checked state; a form that only moved is in none of the lists. The rest of one file is
                        paired as changed by the fields the forms share; two forms without a common field only
                        when the file has no other candidate, so a pair can still be two different forms
  legal_pages_added, legal_pages_removed
                        [{"file", "kind"}]; a page that moved is in both
  managed_changed       files of .legal/state.json, as the head and the base have it, that were modified or
                        deleted; by_skill: the file is what the skill last wrote (the sha256 matches, whatever the
                        line endings)
  requisites_removed    INN and OGRN/OGRNIP with a correct check digit that were in the file and are now neither in
                        it nor in another changed file
  warnings              changed files that were not compared, one line per reason, and what else went wrong

Limits: scan_repo.py keeps at most 5 matches per file and 30 per feature. Runs only git commands that read
(rev-parse, merge-base, diff, ls-files, ls-tree, cat-file), never fetches and does not touch the index.

Exit codes: 0 ok, 2 bad input.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import _kb  # noqa: E402  (must come first: it protects the stdlib `select` module)

import argparse  # noqa: E402
import contextlib  # noqa: E402
import posixpath  # noqa: E402
import re  # noqa: E402
import shutil  # noqa: E402
import signal  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
import unicodedata  # noqa: E402
from collections import Counter  # noqa: E402

import check_docs  # noqa: E402
import guard  # noqa: E402
import scan_repo  # noqa: E402

BASE_REFS = ("origin/HEAD", "origin/main", "origin/master", "main", "master")
STATE = ".legal/state.json"
FILE_MODES = {"100644", "100755", "100664"}  # not a symlink (120000), not a submodule (160000)
# `inn: '…'`, "ogrn": "…", company_inn = …: labels of check_docs.py are upper-case or Cyrillic
KEY_RE = re.compile(r"""(?<![A-Za-z0-9])(inn|ogrnip|ogrn)["']?\s*[:=]\s*["'`]?(\d{10,15})(?!\d)""")
# Kinds of legal pages that are not legal texts: a form or a counter there is a real one
LIVE_KINDS = {"contacts"}
# Files that can be a legal text at all: a component or a route named after a legal page is code
TEXT_EXTS = {".html", ".htm", ".md", ".mdx", ".txt", ".php", ".twig", ".njk", ".liquid", ".hbs", ".ejs", ".erb",
             ".jinja", ".j2"}
# What a legal text cannot be: scripts and forms with their content, template code, JSX and imports of .mdx, and
# every tag but a link and a meta tag (a tag with an event handler is code whatever its name)
LIVE_RE = re.compile(
    r"<script\b.*?(?:</script\s*>|\Z)|<form\b.*?(?:</form\s*>|\Z)|<\?.*?(?:\?>|\Z)|<%.*?(?:%>|\Z)|\{%.*?(?:%\}|\Z)"
    r"|\{\{.*?(?:\}\}|\Z)|^(?:import|export)\b[^\n]*|<(?!/|!|https?:|(?:a|meta)[\s>])[a-z][^>]*(?:>|\Z)"
    r"|<(?:a|meta)\s[^<>]*?\son[a-z]+\s*=[^>]*(?:>|\Z)", re.I | re.S | re.M)
MAX_LISTED = 10
SKIPPED_DIR, TOO_LARGE, SUBMODULE, SYMLINK, NO_CONTENT, NOT_WRITTEN, SAME_NAME, NOT_FOUND = (
    "they lie in folders the scanner skips", "larger than 1 MB", "a submodule or another repository",
    "a symbolic link", "their content is not in this clone", "the temporary folder cannot hold such a name",
    "their names differ only in case", "not found on disk under this name")
FORM_FEATURES = ("forms.", "auth.", "commerce.")  # what a form can stand for in the catalog


# --------------------------------------------------------------------------
# git, read-only
# --------------------------------------------------------------------------

# Set while git runs a hook (`git rev-parse --local-env-vars`): they would point git at another repository
REPOSITORY_ENV = {
    "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_CONFIG", "GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT", "GIT_GRAFT_FILE",
    "GIT_SHALLOW_FILE", "GIT_REPLACE_REF_BASE", "GIT_NO_REPLACE_OBJECTS", "GIT_IMPLICIT_WORK_TREE",
    "GIT_INTERNAL_SUPER_PREFIX",
}


def git_command(args):
    # core.fsmonitor=false: a scan must not start the project's file-watching daemon or hook
    return ["git", "-c", "core.fsmonitor=false", *args]


def git_env():
    env = {key: value for key, value in os.environ.items() if key not in REPOSITORY_ENV}  # ROOT names the repository
    # git before 2.45 does not know GIT_NO_LAZY_FETCH; without an allowed protocol it cannot fetch a missing blob either
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="none", GIT_TERMINAL_PROMPT="0",
               LC_ALL="C")
    return env


def git(root, *args, stdin=None, codes=(0,), index=None):
    """(exit code, stdout bytes) of a git command run in root; any other exit code raises KbError."""
    env = git_env()
    if index is not None:
        env["GIT_INDEX_FILE"] = index
    try:
        result = subprocess.run(git_command(args), cwd=root, env=env, input=stdin, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, stdin=None if stdin is not None else subprocess.DEVNULL)
    except OSError as exc:
        raise _kb.KbError("cannot run git: %s" % (exc.strerror or exc))
    if result.returncode not in codes:
        reason = result.stderr.decode("utf-8", "replace").strip().splitlines()
        raise _kb.KbError("git %s failed: %s" % (args[0], reason[0] if reason else "exit %d" % result.returncode))
    return result.returncode, result.stdout


def nfc(name):
    """A path in one spelling: macOS keeps decomposed letters on disk, git reports composed ones."""
    return unicodedata.normalize("NFC", os.fsencode(name).decode("utf-8", "replace"))


def z_list(data):
    return [os.fsdecode(item) for item in data.split(b"\0") if item]


def commit_of(root, ref):
    """The commit a ref names, or None."""
    code, out = git(root, "rev-parse", "--quiet", "--verify", "--end-of-options", ref + "^{commit}",
                    codes=(0, 1, 128))
    lines = out.decode("ascii", "replace").split()
    return lines[-1] if code == 0 and lines else None


def resolve_base(root, ref, head, warnings):
    """(ref, commit the head is compared with): the merge base, or the ref's own commit without one."""
    if ref is None:
        ref = next((name for name in BASE_REFS if commit_of(root, name)), None)
        if ref is None:
            raise _kb.KbError("no base branch found (%s); name one with --base" % ", ".join(BASE_REFS))
    commit = commit_of(root, ref)
    if commit is None:
        raise _kb.KbError("--base: no commit %r in this repository" % ref)
    code, out = git(root, "merge-base", commit, head, codes=(0, 1))
    if code == 0:
        return ref, out.decode("ascii", "replace").split()[0]
    warnings.append("no common ancestor with %s (a shallow clone or unrelated histories): compared with its last "
                    "commit" % ref)
    return ref, commit


@contextlib.contextmanager
def index_copy(root):
    """A copy of the index for `git diff`, which refreshes the index it reads even with GIT_OPTIONAL_LOCKS=0.

    Turning the refresh off (diff.autoRefreshIndex) would list files with only a new timestamp as modified. The
    lock file beside the copy makes git give up writing, so a split index does not touch its shared part either."""
    source = os.path.join(root, os.fsdecode(git(root, "rev-parse", "--git-path", "index")[1]).rstrip("\r\n"))
    with tempfile.TemporaryDirectory(prefix="legal-kit-") as temp:
        copy = os.path.join(temp, "index")
        try:
            if os.path.isfile(source):
                shutil.copy2(source, copy)  # with its timestamp: git compares it with those of the files
            open(copy + ".lock", "wb").close()
        except OSError as exc:
            raise _kb.KbError("cannot copy the git index: %s" % (exc.strerror or exc))
        yield copy


def changed_files(root, base, head):
    """{path: "added"|"modified"|"deleted"} between the base commit and the head commit (None: the working tree)."""
    options = ("diff", "--name-status", "--no-ext-diff", "--no-textconv", "--no-renames", "--relative",
               "--ignore-submodules=dirty", "-z", base)
    if head is None:
        with index_copy(root) as index:
            _, out = git(root, *options, "--", index=index)
    else:
        _, out = git(root, *options, head, "--")
    tokens = z_list(out)
    names = {"A": "added", "D": "deleted"}
    changed = {nfc(path): names.get(status[0], "modified") for status, path in zip(tokens[::2], tokens[1::2])}
    if head is None:
        for name in untracked(root):
            changed[name] = "modified" if changed.get(name) == "deleted" else "added"
    return changed


def untracked(root):
    _, out = git(root, "ls-files", "--others", "--exclude-standard", "-z")
    return [nfc(name) for name in z_list(out) if not name.endswith("/")]  # "x/" is a repository inside this one


def tree_entries(root, commit):
    """{path: (mode, object id)} of the commit's files under root."""
    _, out = git(root, "ls-tree", "-r", "-z", commit)
    entries = {}
    for item in out.split(b"\0"):
        head, tab, name = item.partition(b"\t")
        if tab:
            mode, _, oid = head.decode("ascii").split()
            entries[nfc(os.fsdecode(name))] = (mode, oid)
    return entries


def blob_sizes(root, oids):
    """{object id: size} of the blobs present in the repository."""
    oids = sorted(set(oids))
    if not oids:
        return {}
    _, out = git(root, "cat-file", "--batch-check=%(objectname) %(objecttype) %(objectsize)",
                 stdin="".join(oid + "\n" for oid in oids).encode("ascii"))
    rows = [line.split() for line in out.decode("ascii", "replace").splitlines()]
    return {row[0]: int(row[2]) for row in rows if len(row) == 3 and row[1] == "blob"}


def read_blobs(root, wanted):
    """Yield (path, bytes) for ``wanted`` [(path, object id)], one blob in memory at a time."""
    if not wanted:
        return
    process = subprocess.Popen(git_command(["cat-file", "--batch"]), cwd=root, env=git_env(),
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        for name, oid in wanted:
            process.stdin.write(oid.encode("ascii") + b"\n")
            process.stdin.flush()
            header = process.stdout.readline().split()
            if len(header) != 3:
                raise _kb.KbError("git cat-file failed on %s" % name)
            data = process.stdout.read(int(header[2]))
            process.stdout.read(1)
            yield name, data
    except OSError as exc:
        raise _kb.KbError("git cat-file failed: %s" % (exc.strerror or exc))
    finally:
        process.stdout.close()
        try:
            process.stdin.close()
        except OSError:
            pass
        process.wait()


# --------------------------------------------------------------------------
# The two states
# --------------------------------------------------------------------------

class Missed:
    """Changed files that were not compared, by reason. Nothing is noted for .legal/ and for files whose content is
    never read (secrets, lock files, binary and generated files)."""

    def __init__(self, changed):
        self.changed = changed
        self.names = {}

    def note(self, reason, name):
        if name in self.changed and not name.startswith(".legal/") and not unread(name):
            self.names.setdefault(reason, set()).add(name)

    def warnings(self):
        lines = []
        for reason, names in sorted(self.names.items()):
            names = sorted(names)
            more = " and %d more" % (len(names) - MAX_LISTED) if len(names) > MAX_LISTED else ""
            lines.append("not compared, %s: %s%s" % (reason, ", ".join(names[:MAX_LISTED]), more))
        return lines


def in_skipped_dir(name):
    return bool(scan_repo.SKIP_DIRS & set(name.split("/")[:-1]))


def writable(name):
    """False for a path the scanner would not read or that would leave the temporary folder."""
    parts = name.split("/")
    if {"", ".", ".."} & set(parts) or scan_repo.SKIP_DIRS & set(parts[:-1]):
        return False
    return os.name != "nt" or not re.search(r"[\\:]", name)


def unread(name):
    """True for a file whose content is never read: a secret, a lock file, a binary or generated file."""
    base = name.rsplit("/", 1)[-1]
    return bool(base in scan_repo.LOCKFILES or os.path.splitext(base)[1].lower() in scan_repo.BINARY_EXTS
                or scan_repo.SKIP_NAME_RE.search(base))


def write_blobs(root, entries, names, target, missed):
    """Write the files ``names`` of a commit into the folder ``target`` for the scanner.

    Symlinks, submodules, skipped folders and paths that leave the folder are left out; a secret, a binary file and
    a file over 1 MB become empty files, so that only their name is seen."""
    chosen = []
    for name in names:
        if name not in entries:
            continue
        mode, oid = entries[name]
        if in_skipped_dir(name):
            missed.note(SKIPPED_DIR, name)
        elif mode not in FILE_MODES:
            missed.note(SYMLINK if mode == "120000" else SUBMODULE, name)
        elif writable(name):
            chosen.append((name, oid))
        else:
            missed.note(NOT_WRITTEN, name)
    sizes = blob_sizes(root, [oid for name, oid in chosen if not unread(name)])

    def write(name, data):
        full = os.path.join(target, *name.split("/"))
        try:
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "xb") as handle:
                handle.write(data)
        except FileExistsError:  # this disk takes both names for one file
            missed.note(SAME_NAME, name)
        except OSError:
            missed.note(NOT_WRITTEN, name)

    full_blobs = []
    for name, oid in chosen:
        if unread(name):
            write(name, b"")
        elif oid not in sizes:
            missed.note(NO_CONTENT, name)
        elif sizes[oid] > scan_repo.MAX_FILE_BYTES:
            missed.note(TOO_LARGE, name)
            write(name, b"")
        else:
            full_blobs.append((name, oid))
    for name, data in read_blobs(root, full_blobs):
        write(name, data)


class State:
    """Some files of one state, readable in a folder: the project itself or blobs written out."""

    def __init__(self, folder, names=None):
        """``names``: the paths git gives for the files to read; None means every file of the folder."""
        self.folder = folder
        self.names = names
        if names is not None:
            self.names = self.on_disk(set(names))

    def on_disk(self, names):
        """{path on disk: path in git}. On a case-insensitive disk a file can carry a name git does not know yet."""
        walked = {nfc(rel): full for rel, full, _ in scan_repo.walk(self.folder)}
        found = {name: name for name in names & set(walked)}
        folded = {}
        for name in set(walked) - names:
            folded.setdefault(name.lower(), []).append(name)
        for name in sorted(names - set(walked)):
            for other in folded.get(name.lower(), ()):
                try:
                    if os.path.samefile(os.path.join(self.folder, *name.split("/")), walked[other]):
                        found[other] = name
                except OSError:
                    pass
        return found

    def has(self, rel):
        return self.names is None or nfc(rel) in self.names

    def name(self, rel):
        return nfc(rel) if self.names is None else self.names[nfc(rel)]

    def scan(self, catalog):
        result = scan_repo.scan(self.folder, catalog, only=self.has)
        for item in result["forms"] + result["legal_pages"] + [e for f in result["features"] for e in f["evidence"]]:
            item["file"] = self.name(item["file"])
        return result

    def texts(self, missed):
        """{path: text} of the files that may be read."""
        found = {}
        for rel, full, size in scan_repo.walk(self.folder):
            if not self.has(rel) or unread(rel):
                continue
            if size > scan_repo.MAX_FILE_BYTES:
                missed.note(TOO_LARGE, self.name(rel))
                continue
            text = scan_repo.read_text(full)
            if text is not None:
                found[self.name(rel)] = text
        return found


def working_tree(root, names, missed):
    """The State of the changed files on disk; what the scanner cannot see there is noted."""
    state = State(root, names)
    for name in set(names) - set(state.names.values()):
        full = os.path.join(root, *name.split("/"))
        missed.note(SKIPPED_DIR if in_skipped_dir(name) else SYMLINK if os.path.islink(full)
                    else SUBMODULE if os.path.isdir(full) else NOT_FOUND, name)
    return state


# --------------------------------------------------------------------------
# Comparing
# --------------------------------------------------------------------------

def match_counts(evidence, *keys):
    return Counter(tuple(item[key] for key in keys) for item in evidence)


def new_matches(before, after):
    """The evidence of ``after`` that is new: its text occurs more often than before, and more often in its file."""
    grown = match_counts(after, "match") - match_counts(before, "match")
    in_file = match_counts(after, "file", "match") - match_counts(before, "file", "match")
    return [item for item in after if (item["match"],) in grown and (item["file"], item["match"]) in in_file]


def live_matches(name, text, catalog):
    """{feature id: matches} of the parts of a markup file that are not words of a text: scripts, forms, tags."""
    parts = LIVE_RE.finditer(text)
    masked, end = [], 0
    for part in parts:
        masked += [re.sub(r"[^\n]", " ", text[end:part.start()]), part.group(0)]
        end = part.end()
    masked = "".join(masked)
    evidence = {}
    flags = scan_repo.feature_flags(name, os.path.splitext(name)[1].lower(), text, False)
    scan_repo.scan_features(catalog, name, masked, flags, scan_repo.LineIndex(masked), evidence)
    return {feature_id: match_counts(items, "match") for feature_id, items in evidence.items()}


def words_only(catalog_path, old_texts, new_texts):
    """words_only(...)(feature_id, name): the file names the feature only in its text, and no more in its code than
    before."""
    cache = {}

    def live(name, texts, side):
        if (name, side) not in cache:
            if "catalog" not in cache:
                cache["catalog"] = _kb.load_catalog(catalog_path)
            cache[name, side] = live_matches(name, texts.get(name, ""), cache["catalog"])
        return cache[name, side]

    def check(feature_id, name):
        if os.path.splitext(name)[1].lower() not in TEXT_EXTS or name not in new_texts:
            return False
        now = live(name, new_texts, "new").get(feature_id, Counter())
        return not now - live(name, old_texts, "old").get(feature_id, Counter())

    return check


def compare_features(before, after, unchanged, is_text):
    """The four feature lists; ``unchanged()`` gives the feature ids of the files that did not change,
    ``is_text(feature id, file)`` tells a mention in a legal text from code."""
    old = {f["id"]: f["evidence"] for f in before["features"]}
    new = {f["id"]: f["evidence"] for f in after["features"]}
    elsewhere = unchanged() if set(old) != set(new) else set()
    legal_texts = {page["file"] for page in after["legal_pages"] if page["kind"] not in LIVE_KINDS}
    to_check, legal_only = [], []
    for feature_id in sorted(new):
        grown = new_matches(old.get(feature_id, []), new[feature_id])
        if grown:
            files = {item["file"] for item in grown}
            (legal_only if files <= legal_texts and all(is_text(feature_id, name) for name in files)
             else to_check).append(feature_id)
    return {
        "features_added": [{"id": i, "evidence": new[i]} for i in sorted(set(new) - set(old) - elsewhere)],
        "features_removed": sorted(set(old) - set(new) - elsewhere),
        "features_to_check": to_check,
        "only_in_legal_pages": legal_only,
    }


def form_key(form):
    return tuple(sorted(form["fields"])), form["has_consent_checkbox"], form["prechecked"]


def match_forms(before, after):
    """(added, changed, removed): equal forms are paired in the same file, then in any file. What is left of one file
    is paired as changed, the largest number of common fields first and then in order; forms without a common field
    only when the file has one of them on each side."""
    before, after = list(before), list(after)

    def pair_equal(same_file):
        for form in list(after):
            twin = next((other for other in before if form_key(other) == form_key(form)
                         and (not same_file or other["file"] == form["file"])), None)
            if twin is not None:
                before.remove(twin)
                after.remove(form)

    pair_equal(True)
    pair_equal(False)
    changed = []
    for name in sorted({form["file"] for form in before} & {form["file"] for form in after}):
        old, new = ([form for form in side if form["file"] == name] for side in (before, after))
        only_one = len(old) == len(new) == 1
        pairs = sorted((-len(set(a["fields"]) & set(b["fields"])), i, j)
                       for i, a in enumerate(old) for j, b in enumerate(new))
        used_old, used_new = set(), set()
        for shared, i, j in pairs:
            if i not in used_old and j not in used_new and (shared or only_one):
                used_old.add(i)
                used_new.add(j)
                before.remove(old[i])
                after.remove(new[j])
                changed.append({"before": old[i], "after": new[j]})
    changed.sort(key=lambda pair: (pair["after"]["file"], pair["after"]["line"]))
    return after, changed, before


def form_features(features, forms):
    """Ids of the features the forms stand for; a form the catalog does not know, but with a field, is generic."""
    found = set()
    for form in forms:
        here = {f["id"] for f in features if f["id"].startswith(FORM_FEATURES)
                and any(item["file"] == form["file"] for item in f["evidence"])}
        found |= here or ({"forms.generic"} if form["fields"] else set())
    return found


def requisites(text):
    """{(kind, number)} of the INN and OGRN/OGRNIP with a correct check digit in a text."""
    inns, ogrns, _ = check_docs.find_numbers(text)
    found = [("inn", value) for _, value in inns] + [("ogrn", value) for _, value in ogrns]
    found += [("inn" if key == "inn" else "ogrn", value) for key, value in KEY_RE.findall(text)]
    valid = {"inn": _kb.inn_valid, "ogrn": _kb.ogrn_valid}
    return {(kind, value) for kind, value in found if valid[kind](value)}


def requisites_removed(before, after):
    """Numbers a file had and neither it nor another changed file has now, whatever label they carry there."""
    known = set().union(*(requisites(text) for text in after.values()))
    gone = []
    for name in sorted(before):
        for kind, value in sorted(requisites(before[name]) - known):
            if not any(re.search(r"(?<!\d)%s(?!\d)" % value, text) for text in after.values()):
                gone.append({"file": name, "kind": kind, "value": value})
    return gone


def state_text(root, entries):
    """.legal/state.json of a commit (its ``entries``) or of the working tree (None); None when there is none."""
    if entries is not None:
        mode, oid = entries.get(STATE, (None, None))
        if mode not in FILE_MODES or oid not in blob_sizes(root, [oid]):
            return None
        return next(_kb.decode_bytes(data)[0] for _, data in read_blobs(root, [(STATE, oid)]))
    source = os.path.join(root, *STATE.split("/"))
    return _kb.read_text(source) if os.path.isfile(source) else None


def managed_files(root, entries, where, warnings):
    """{path: (kind, sha256)} of the .legal/state.json of one state."""
    try:
        text = state_text(root, entries)
        if text is None:
            return {}
        data = _kb.parse_json(text, STATE)
    except _kb.KbError:
        data = None
    managed = data.get("managed") if isinstance(data, dict) else None
    if not isinstance(managed, list):
        warnings.append("%s of the %s is damaged: the files the skill manages were not compared with it"
                        % (STATE, where))
        return {}
    found = {}
    for item in managed:
        name, kind = (item.get("path"), item.get("kind")) if isinstance(item, dict) else (None, None)
        if not printable(name) or not name or not guard.inside(name):
            warnings.append("%s of the %s has an entry without a path inside the project: skipped" % (STATE, where))
            continue
        name = nfc(posixpath.normpath(name.replace("\\", "/")))
        found[name] = (kind if printable(kind) else None, item.get("sha256"))
    return found


def printable(value):
    """True for a string that can be printed: JSON can hold half of a surrogate pair."""
    try:
        return isinstance(value, str) and value.encode("utf-8") is not None
    except UnicodeEncodeError:
        return False


def file_bytes(root, name, entries):
    """A file of the working tree, or of the head commit when its ``entries`` are given; None when unreadable."""
    if entries is not None:
        blobs = [(name, entries[name][1])] if name in entries and entries[name][0] in FILE_MODES else []
        blobs = blobs if blob_sizes(root, [oid for _, oid in blobs]) else []
        return next((data for _, data in read_blobs(root, blobs)), None)
    full = os.path.join(root, *name.split("/"))
    try:
        if os.path.islink(full):
            return None
        with open(full, "rb") as handle:
            return handle.read()
    except OSError:
        return None


def managed_changed(root, changed, base_entries, head_entries, warnings):
    """The changed files that the skill manages by the record of the head or, for an entry gone with its page, of
    the base."""
    managed = managed_files(root, base_entries, "base commit", warnings)
    managed.update(managed_files(root, head_entries, "working tree" if head_entries is None else "head commit",
                                 warnings))
    found = []
    for name, (kind, digest) in sorted(managed.items()):
        change = changed.get(name)
        if change in ("modified", "deleted"):
            data = file_bytes(root, name, head_entries) if change == "modified" and isinstance(digest, str) else None
            found.append({"path": name, "kind": kind, "change": change,
                          "by_skill": data is not None and guard.unchanged(data, digest)})
    return found


def compare(root, base_ref, head_ref, catalog):
    warnings = []
    if git(root, "rev-parse", "--is-inside-work-tree")[1].strip() != b"true":
        raise _kb.KbError("not a git working tree: %s" % root)
    head = commit_of(root, "HEAD" if head_ref is None else head_ref)
    if head is None:
        raise _kb.KbError("the repository has no commits yet" if head_ref is None
                          else "--head: no commit %r in this repository" % head_ref)
    base_ref, base = resolve_base(root, base_ref, head, warnings)
    changed = changed_files(root, base, None if head_ref is None else head)
    present = sorted(name for name, change in changed.items() if change != "deleted")
    base_entries = tree_entries(root, base)
    head_entries = None if head_ref is None else tree_entries(root, head)
    missed = Missed(changed)
    if not changed and base == head:
        warnings.append("nothing to compare: %s is the commit that is checked. Name the commit before the change with "
                        "--base" % base_ref)

    with tempfile.TemporaryDirectory(prefix="legal-kit-") as temp:
        def written(label, entries, names):
            folder = os.path.join(temp, label)
            os.mkdir(folder)
            write_blobs(root, entries, names, folder, missed)
            return State(folder)

        def unchanged():
            if head_entries is None:
                _, out = git(root, "ls-files", "--cached", "-z")
                rest = State(root, {nfc(name) for name in z_list(out)} - set(changed))
            else:
                rest = written("unchanged", head_entries, sorted(set(head_entries) - set(changed)))
            return {f["id"] for f in rest.scan(catalog)["features"]}

        old = written("base", base_entries, sorted(changed))
        new = working_tree(root, present, missed) if head_entries is None else written("head", head_entries, present)
        before, after = old.scan(catalog), new.scan(catalog)
        old_texts, new_texts = old.texts(missed), new.texts(missed)
        features = compare_features(before, after, unchanged, words_only(catalog, old_texts, new_texts))
        gone = requisites_removed(old_texts, new_texts)

    added, altered, removed = match_forms(before["forms"], after["forms"])
    old_pages, new_pages = ({page["file"]: page for page in side["legal_pages"]} for side in (before, after))
    result = {
        "base": {"ref": base_ref, "commit": base},
        "head": {"ref": head_ref, "commit": None if head_ref is None else head},
        "files": {change: sorted(name for name, value in changed.items() if value == change)
                  for change in ("added", "modified", "deleted")},
    }
    needed = form_features(after["features"], added + [pair["after"] for pair in altered])
    features["features_to_check"] = sorted(needed.union(features["features_to_check"]))
    features["only_in_legal_pages"] = [i for i in features["only_in_legal_pages"] if i not in needed]
    result.update(features)
    result.update({
        "forms_added": added, "forms_changed": altered, "forms_removed": removed,
        "legal_pages_added": [new_pages[name] for name in sorted(set(new_pages) - set(old_pages))],
        "legal_pages_removed": [old_pages[name] for name in sorted(set(old_pages) - set(new_pages))],
        "managed_changed": managed_changed(root, changed, base_entries, head_entries, warnings),
        "requisites_removed": gone,
        "warnings": sorted(set(warnings + missed.warnings() + after["warnings"])),
    })
    return result


def build_parser():
    parser = argparse.ArgumentParser(
        prog="scan_diff.py",
        description="Compare features, forms, legal pages and requisites of two git states. Prints JSON.")
    parser.add_argument("root", help="project folder inside a git repository")
    parser.add_argument("--base", metavar="REF", help="branch or commit to compare with (default: the first that "
                                                      "exists of %s)" % ", ".join(BASE_REFS))
    parser.add_argument("--head", metavar="REF", help="branch or commit to check, read without a checkout (default: "
                                                      "the working tree with untracked files)")
    parser.add_argument("--catalog", default=scan_repo.DEFAULT_CATALOG,
                        help="feature catalog JSON (default: references/features/catalog.json)")
    return parser


def main(argv=None):
    args, code = _kb.parse_args(build_parser(), sys.argv[1:] if argv is None else argv)
    if args is None:
        return code
    if not os.path.isdir(args.root):
        hint = (" in the working tree. With --head too ROOT must be a folder of the checkout: give a folder above it "
                "that exists here") if args.head else ""
        return _kb.fail("not a directory: %s%s" % (args.root, hint))
    try:
        result = compare(args.root, args.base, args.head, args.catalog)
    except _kb.KbError as exc:
        return _kb.fail(str(exc))
    _kb.emit(result)
    return 0


def stop(number, _frame):
    sys.exit(128 + number)  # an exception, so that the temporary folder is removed


if __name__ == "__main__":
    _kb.setup_stdio()
    signal.signal(signal.SIGTERM, stop)
    sys.exit(main())
