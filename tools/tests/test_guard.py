"""Tests for scripts/guard.py: the check a user's CI runs from .legal/guard.py, alone and without the skill."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import unicodedata

import pytest

from test_scripts import SCRIPTS

GUARD = SCRIPTS / "guard.py"
PAGE, BANNER = "app/legal/privacy/page.tsx", "components/Banner.tsx"
FILES = {PAGE: b"<h1>Privacy</h1>\n<p>text</p>\n", BANNER: b"export const Banner = 1;\n"}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def entries():
    return [{"path": PAGE, "sha256": sha(FILES[PAGE]), "kind": "page", "route": "/legal/privacy"},
            {"path": BANNER, "sha256": sha(FILES[BANNER]), "kind": "banner"}]


def project(tmp_path, managed=None, state=None):
    """A project with the managed files, .legal/state.json and a copy of guard.py, and nothing of the skill."""
    root = tmp_path / "project"
    for name, data in FILES.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(data)
    (root / ".legal").mkdir()
    shutil.copy(str(GUARD), str(root / ".legal" / "guard.py"))
    text = json.dumps({"managed": entries() if managed is None else managed}) if state is None else state
    (root / ".legal" / "state.json").write_text(text, encoding="utf-8")
    return root


def run(root, *args, cwd=None):
    env = {key: value for key, value in os.environ.items() if not key.startswith("PYTHON")}
    result = subprocess.run([sys.executable, "-I", str(root / ".legal" / "guard.py"), *map(str, args)],
                            cwd=str(cwd or root), env=env, capture_output=True, text=True, timeout=60)
    assert "Traceback" not in result.stderr, result.stderr
    return result


def test_guard_ok(tmp_path):
    result = run(project(tmp_path))
    assert result.returncode == 0 and result.stderr == ""
    assert "1 legal page" in result.stdout and "/legal/privacy" in result.stdout


def test_guard_missing_page_exit_1(tmp_path):
    root = project(tmp_path)
    (root / PAGE).unlink()
    result = run(root)
    assert result.returncode == 1
    line = next(l for l in result.stderr.splitlines() if "missing legal page" in l)
    assert "missing legal page: /legal/privacy (%s)" % PAGE in line
    assert "restore" in line.lower() and "legal-kit" in line  # what to do next is in the same line
    assert "in place" not in result.stdout


def test_guard_hash_drift_warns_exit_0(tmp_path):
    root = project(tmp_path)
    (root / PAGE).write_bytes(b"<h1>Other</h1>\n")
    result = run(root)
    assert result.returncode == 0
    (line,) = result.stderr.splitlines()
    assert line.startswith("warning: ") and PAGE in line and "/legal/privacy" in line and "changed" in line


@pytest.mark.parametrize("recorded,on_disk", [(b"a\nb\n", b"a\r\nb\r\n"), (b"a\r\nb\r\n", b"a\nb\n")],
                         ids=["recorded-lf", "recorded-crlf"])
def test_guard_line_endings_are_not_drift(tmp_path, recorded, on_disk):
    root = project(tmp_path, [dict(entries()[0], sha256=sha(recorded))])
    (root / PAGE).write_bytes(on_disk)
    result = run(root)
    assert result.returncode == 0 and result.stderr == ""


def test_guard_missing_file_without_route_warns(tmp_path):
    root = project(tmp_path)
    (root / BANNER).unlink()
    result = run(root)
    assert result.returncode == 0
    (line,) = result.stderr.splitlines()
    assert line.startswith("warning: ") and BANNER in line and "missing" in line


def test_guard_old_state_without_routes_says_so(tmp_path):
    managed = [{key: value for key, value in item.items() if key != "route"} for item in entries()]
    root = project(tmp_path, managed)
    (root / PAGE).unlink()
    result = run(root)
    assert result.returncode == 0
    assert any("not checked" in l and "route" in l and "legal-kit" in l for l in result.stderr.splitlines())
    assert "in place" not in result.stdout


@pytest.mark.parametrize("state,hint", [(None, "Commit"), ("{", "JSON"), ('{"managed": {}}', "managed"), ("[]", "managed")],
                         ids=["absent", "broken", "wrong-managed", "wrong-top"])
def test_guard_no_state_or_broken_state_exits_2(tmp_path, state, hint):
    root = project(tmp_path, state=state or "")
    if state is None:
        (root / ".legal" / "state.json").unlink()
    result = run(root)
    assert result.returncode == 2 and ".legal/state.json" in result.stderr and hint in result.stderr
    assert "in place" not in result.stdout


def test_guard_skips_rules_links_and_legal_folder(tmp_path):
    managed = entries() + [{"path": ".legal/RULES.md", "sha256": "0", "kind": "rules"},
                           {"path": "CLAUDE.md", "sha256": "0", "kind": "agent-link"},
                           {"path": ".legal/guard.py", "sha256": "0", "kind": "guard"},
                           {"path": "./.legal/paste/html/a.html", "sha256": "0", "kind": "page", "route": "/a"}]
    result = run(project(tmp_path, managed))
    assert result.returncode == 0 and result.stderr == "" and "1 legal page" in result.stdout


@pytest.mark.parametrize("bad", [
    {"path": "/etc/hosts"}, {"path": "../outside.html"}, {"path": "app/../../outside.html"}, {"path": "C:\\x.html"},
    {"path": "..\\outside.html"}, {"path": 5}, {"path": ""}, {}, 5, None, {"path": PAGE, "route": 5}], ids=repr)
def test_guard_rejects_paths_outside_the_project(tmp_path, bad):
    (tmp_path / "outside.html").write_text("x", encoding="utf-8")
    if isinstance(bad, dict):
        bad = dict({"sha256": "0", "kind": "page", "route": "/x"}, **bad)
    result = run(project(tmp_path, [bad] + entries()))
    assert result.returncode == 0
    (line,) = result.stderr.splitlines()
    assert line.startswith("warning: ") and "skipped" in line and ".legal/state.json" in line
    # with nothing else to check the pages do not look checked
    (tmp_path / "second").mkdir()
    result = run(project(tmp_path / "second", [bad]))
    assert "not checked" in result.stderr and "in place" not in result.stdout


def test_guard_entry_without_a_hash_still_needs_its_file(tmp_path):
    root = project(tmp_path, [dict(entries()[0], sha256=None)])
    result = run(root)
    assert result.returncode == 0 and "sha256" in result.stderr
    (root / PAGE).unlink()
    assert run(root).returncode == 1


def test_guard_reads_windows_separators(tmp_path):
    root = project(tmp_path, [dict(entries()[0], path=PAGE.replace("/", "\\"))])
    result = run(root)
    assert result.returncode == 0 and result.stderr == ""


def test_guard_finds_the_root_from_its_own_folder(tmp_path):
    root = project(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    assert run(root, cwd=elsewhere).returncode == 0
    (root / PAGE).unlink()
    assert run(root, cwd=elsewhere).returncode == 1
    result = run(root, "--root", elsewhere)
    assert result.returncode == 2 and "state.json" in result.stderr
    # outside a .legal folder the current directory is the project
    result = subprocess.run([sys.executable, str(GUARD)], cwd=str(root), capture_output=True, text=True)
    assert result.returncode == 1 and "/legal/privacy" in result.stderr


def test_guard_is_self_contained(tmp_path):
    root = project(tmp_path)
    assert sorted(p.name for p in (root / ".legal").iterdir()) == ["guard.py", "state.json"]
    assert run(root).returncode == 0  # python -I: neither the skill's folder nor PYTHONPATH is importable
    assert sorted(p.name for p in (root / ".legal").iterdir()) == ["guard.py", "state.json"]  # writes nothing
    assert "_kb" not in GUARD.read_text(encoding="utf-8")


def test_guard_names_survive_a_console_without_unicode(tmp_path):
    name = "страницы/политика.html"
    managed = [{"path": name, "sha256": "0", "kind": "page", "route": "/политика"}]
    root = project(tmp_path, managed)
    env = dict(os.environ, PYTHONIOENCODING="ascii:strict", PYTHONUTF8="0")
    command = [sys.executable, str(root / ".legal" / "guard.py")]
    result = subprocess.run(command, env=env, capture_output=True)
    assert result.returncode == 1 and b"Traceback" not in result.stderr
    (root / "страницы").mkdir()
    (root / name).write_bytes(b"x")
    result = subprocess.run(command, env=env, capture_output=True)
    assert result.returncode == 0 and b"Traceback" not in result.stderr


def test_guard_nested_state_exits_2(tmp_path):
    result = run(project(tmp_path, state="[" * 200000))
    assert result.returncode == 2 and ".legal/state.json" in result.stderr  # not 1: no page is known to be missing


def test_guard_path_with_half_a_surrogate_pair(tmp_path):
    text = json.dumps({"managed": entries()}).replace(PAGE, "\\ud800.html")
    result = run(project(tmp_path, state=text))
    assert result.returncode == 1 and "/legal/privacy" in result.stderr


def test_guard_reads_a_state_with_a_bom_and_upper_case_hashes(tmp_path):
    managed = [dict(item, sha256=item["sha256"].upper()) for item in entries()]
    result = run(project(tmp_path, state="\ufeff" + json.dumps({"managed": managed})))
    assert result.returncode == 0 and result.stderr == ""


@pytest.mark.parametrize("recorded, on_disk", [("NFC", "NFD"), ("NFD", "NFC")])
def test_guard_finds_a_name_in_the_other_unicode_form(tmp_path, recorded, on_disk):
    name = "страница й.html"
    data = b"text"
    managed = [{"path": unicodedata.normalize(recorded, name), "sha256": sha(data), "kind": "page", "route": "/p"}]
    root = project(tmp_path, managed)
    (root / unicodedata.normalize(on_disk, name)).write_bytes(data)
    result = run(root)
    assert result.returncode == 0 and result.stderr == ""
