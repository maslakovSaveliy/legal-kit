"""Tests for scripts/scan_diff.py on real temporary git repositories (git itself is never mocked)."""

import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import unicodedata

import pytest

from test_scripts import REAL_CATALOG, ROOT, SCRIPTS, load

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="needs git")

INN = "0012345017"  # fictitious, valid check digit (see test_scripts.py)
OGRN = "1020000000008"
CONSENT = '<label><input type="checkbox" name="consent"> Согласен на обработку персональных данных</label>'
PLAIN_FORM = '<form id="lead-form" method="post"><input name="name"><input name="phone"><button>OK</button></form>'
CONSENT_FORM = PLAIN_FORM.replace("<button>", CONSENT + "<button>")
METRIKA = '<script>ym(98765432, "init", {});</script><script src="https://mc.yandex.ru/metrika/tag.js"></script>'
GIT_ENV = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")


def page(*parts, title="Ромашка"):
    return "<!doctype html>\n<html><head><title>%s</title></head><body>\n%s\n</body></html>\n" % (title, "\n".join(parts))


def footer(text):
    return "<footer><p>%s</p></footer>" % text


class Repo:
    """A temporary repository with one commit on `main`, and runs of scan_diff.py on it."""

    def __init__(self, tmp_path, files):
        self.root = tmp_path / "repo"
        self.root.mkdir()
        self.temp = tmp_path / "temp"
        self.temp.mkdir()
        self.git("init", "-q")
        self.git("symbolic-ref", "HEAD", "refs/heads/main")
        self.write(files)
        if files:
            self.commit("base")

    def git(self, *args):
        result = subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.test", "-c",
                                 "commit.gpgsign=false", *args], cwd=self.root, env=GIT_ENV, capture_output=True)
        assert result.returncode == 0, result.stderr.decode("utf-8", "replace")
        return result.stdout.decode("utf-8", "replace").strip()

    def write(self, files):
        for name, content in files.items():
            target = self.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)
        return self.git("rev-parse", "HEAD")

    def run(self, *args, root=None, extra_env=None):
        env = dict(GIT_ENV, TMPDIR=str(self.temp), TEMP=str(self.temp), TMP=str(self.temp), **(extra_env or {}))
        result = subprocess.run([sys.executable, str(SCRIPTS / "scan_diff.py"), str(root or self.root), *args],
                                capture_output=True, env=env, cwd=self.root, timeout=120)
        assert list(self.temp.iterdir()) == [], "the temporary folder is left behind"
        return result

    def diff(self, *args, root=None, extra_env=None):
        result = self.run(*args, root=root, extra_env=extra_env)
        assert result.returncode == 0, result.stderr.decode("utf-8", "replace")
        return json.loads(result.stdout.decode("utf-8"))


def ids(items):
    return [item["id"] for item in items]


KEYS = {"base", "head", "files", "features_added", "features_removed", "features_to_check", "only_in_legal_pages",
        "forms_added", "forms_changed", "forms_removed", "legal_pages_added", "legal_pages_removed",
        "managed_changed", "requisites_removed", "warnings"}


def test_diff_new_form_and_counter(tmp_path):
    repo = Repo(tmp_path, {"index.html": page("<h1>Ремонт</h1>")})
    commit = repo.git("rev-parse", "HEAD")
    repo.git("checkout", "-q", "-b", "feature")
    repo.write({"index.html": page("<h1>Ремонт</h1>", PLAIN_FORM, METRIKA)})
    repo.commit("form and counter")
    out = repo.diff()
    assert set(out) == KEYS
    assert out["base"] == {"ref": "main", "commit": commit} and out["head"] == {"ref": None, "commit": None}
    assert out["files"] == {"added": [], "modified": ["index.html"], "deleted": []}
    assert {"forms.contact", "analytics.web_counter"} <= set(ids(out["features_added"]))
    assert {"forms.contact", "analytics.web_counter"} <= set(out["features_to_check"])
    counter = next(f for f in out["features_added"] if f["id"] == "analytics.web_counter")
    assert counter["evidence"] and all(set(e) == {"file", "line", "match"} for e in counter["evidence"])
    assert [(f["file"], f["has_consent_checkbox"]) for f in out["forms_added"]] == [("index.html", False)]
    assert out["features_removed"] == [] and out["forms_removed"] == [] and out["warnings"] == []


def test_diff_removed_counter_is_reported(tmp_path):
    repo = Repo(tmp_path, {"index.html": page(METRIKA), "a.html": page(METRIKA)})
    repo.write({"index.html": page()})
    assert repo.diff()["features_removed"] == []  # an unchanged file still has it
    repo.write({"a.html": page()})
    assert "analytics.web_counter" in repo.diff()["features_removed"]


@pytest.mark.parametrize("name", ["index.html", "order.html"])
def test_diff_second_form_of_a_known_feature(tmp_path, name):
    repo = Repo(tmp_path, {"index.html": page(CONSENT_FORM)})
    second = PLAIN_FORM.replace("lead-form", "callback-form")
    repo.write({name: page(CONSENT_FORM, second) if name == "index.html" else page(second)})
    out = repo.diff()
    assert out["features_added"] == [] and "forms.contact" in out["features_to_check"]
    assert [f["file"] for f in out["forms_added"]] == [name] and out["forms_changed"] == []


def test_diff_consent_removed_from_a_form(tmp_path):
    repo = Repo(tmp_path, {"index.html": page(CONSENT_FORM)})
    repo.write({"index.html": page(PLAIN_FORM)})
    out = repo.diff()
    assert len(out["forms_changed"]) == 1
    change = out["forms_changed"][0]
    assert change["before"]["has_consent_checkbox"] is True and change["after"]["has_consent_checkbox"] is False
    assert out["forms_added"] == [] and out["forms_removed"] == []


def test_diff_lost_consent_names_the_form_feature(tmp_path):
    repo = Repo(tmp_path, {"index.html": page(CONSENT_FORM, METRIKA)})
    repo.write({"index.html": page(PLAIN_FORM, METRIKA)})
    out = repo.diff()
    assert len(out["forms_changed"]) == 1 and out["features_added"] == []
    assert out["features_to_check"] == ["forms.contact"]  # the counter of the same file did not change


def test_diff_unknown_form_falls_back_to_generic(tmp_path):
    form = '<form action="/x"><input name="city"></form>'
    repo = Repo(tmp_path, {"index.html": page(PLAIN_FORM)})
    repo.write({"city.html": page(form)})
    out = repo.diff()
    assert [f["fields"] for f in out["forms_added"]] == [["city"]]
    assert out["features_to_check"] == ["forms.generic"] and out["features_added"] == []
    repo.write({"city.html": page('<form action="/x"><button>OK</button></form>')})
    out = repo.diff()
    assert len(out["forms_added"]) == 1 and out["features_to_check"] == []  # it asks for nothing


def test_diff_form_inside_a_policy_page_is_checked(tmp_path):
    repo = Repo(tmp_path, {"index.html": page()})
    repo.write({"privacy.html": page(PLAIN_FORM, title="Политика обработки персональных данных")})
    out = repo.diff()
    assert "forms.contact" in out["features_to_check"] and "forms.contact" not in out["only_in_legal_pages"]


def form(*fields, consent=False):
    return "<form>%s%s</form>" % ("".join('<input name="%s">' % f for f in fields), CONSENT if consent else "")


def test_diff_pairs_forms_by_their_fields(tmp_path):
    repo = Repo(tmp_path, {"index.html": page(form("email", consent=True))})
    repo.write({"index.html": page(form("phone"), form("email", "city", consent=True))})
    out = repo.diff()
    (change,) = out["forms_changed"]
    assert (change["before"]["fields"], change["after"]["fields"]) == (["email"], ["email", "city"])
    assert change["after"]["has_consent_checkbox"] is True
    assert [f["fields"] for f in out["forms_added"]] == [["phone"]] and out["forms_removed"] == []


def test_diff_forms_without_a_common_field(tmp_path):
    repo = Repo(tmp_path, {"index.html": page(form("email", consent=True))})
    repo.write({"index.html": page(form("phone"))})
    assert len(repo.diff()["forms_changed"]) == 1  # one form before, one after: the same place on the page
    repo.write({"index.html": page(form("phone"), form("city"))})
    out = repo.diff()
    assert out["forms_changed"] == [] and len(out["forms_added"]) == 2 and len(out["forms_removed"]) == 1


def test_diff_moved_file_is_not_new(tmp_path):
    repo = Repo(tmp_path, {"index.html": page(PLAIN_FORM, METRIKA)})
    (repo.root / "pages").mkdir()
    (repo.root / "index.html").rename(repo.root / "pages" / "start.html")
    out = repo.diff()
    assert out["files"] == {"added": ["pages/start.html"], "modified": [], "deleted": ["index.html"]}
    assert out["forms_added"] == [] and out["features_added"] == [] and out["features_to_check"] == []
    assert out["forms_removed"] == [] and out["features_removed"] == []


def test_diff_ignores_gitignored_files(tmp_path):
    repo = Repo(tmp_path, {"index.html": page(), ".gitignore": "local/\n"})
    repo.write({"local/index.html": page(PLAIN_FORM, METRIKA)})
    out = repo.diff()
    assert out["files"] == {"added": [], "modified": [], "deleted": []}
    assert out["features_added"] == [] and out["forms_added"] == []
    # nor do they hide what a change removes or adds
    repo.write({"index.html": page(METRIKA)})
    assert "analytics.web_counter" in ids(repo.diff()["features_added"])


def test_diff_sees_untracked_files(tmp_path):
    repo = Repo(tmp_path, {"index.html": page()})
    repo.write({"order.html": page(PLAIN_FORM)})
    out = repo.diff()
    assert out["files"]["added"] == ["order.html"] and [f["file"] for f in out["forms_added"]] == ["order.html"]


def test_diff_cyrillic_and_space_in_names(tmp_path):
    name = "страница й.html"
    repo = Repo(tmp_path, {unicodedata.normalize("NFD", name): page()})
    repo.write({unicodedata.normalize("NFD", name): page(PLAIN_FORM)})
    out = repo.diff()
    assert out["files"]["modified"] == [name] and out["files"]["added"] == []
    assert [f["file"] for f in out["forms_added"]] == [name]


def test_diff_requisite_removed_and_moved(tmp_path):
    repo = Repo(tmp_path, {"index.html": page(footer("ИНН %s" % INN)), "about.html": page(),
                           "config.js": "export const owner = { inn: '%s' };\n" % INN})
    repo.write({"index.html": page(footer("Ромашка"))})
    assert repo.diff()["requisites_removed"] == [{"file": "index.html", "kind": "inn", "value": INN}]
    repo.write({"about.html": page(footer("ИНН: %s" % INN))})
    assert repo.diff()["requisites_removed"] == []
    repo.write({"about.html": page(), "index.html": page(footer("ИНН %s" % INN)),
                "config.js": "export const owner = {};\n"})
    # an unchanged file does not count: a number may stay in the policy and still be gone from the footer
    assert repo.diff()["requisites_removed"] == [{"file": "config.js", "kind": "inn", "value": INN}]


def test_diff_requisite_key_in_code(tmp_path):
    repo = Repo(tmp_path, {"config.js": "export const o = { inn: '%s', \"ogrn\": \"%s\", inn2: '0012345018' };\n"
                                        % (INN, OGRN)})
    repo.write({"config.js": "export const o = {};\n"})
    assert repo.diff()["requisites_removed"] == [{"file": "config.js", "kind": "inn", "value": INN},
                                                 {"file": "config.js", "kind": "ogrn", "value": OGRN}]
    repo.write({"config.js": "export const o = { taxId: '%s', reg: '%s' };\n" % (INN, OGRN)})
    assert repo.diff()["requisites_removed"] == []  # the number is still there under another key


def state(**files):
    managed = [{"path": name, "sha256": digest, "kind": "page"} for name, digest in files.items()]
    return json.dumps({"managed": managed})


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def test_diff_deleted_managed_page(tmp_path):
    policy = page("Политика", title="Политика обработки персональных данных")
    repo = Repo(tmp_path, {"index.html": page(), "privacy.html": policy,
                           ".legal/state.json": state(**{"privacy.html": sha(policy), "index.html": sha(page())})})
    (repo.root / "privacy.html").unlink()
    out = repo.diff()
    assert out["managed_changed"] == [{"path": "privacy.html", "kind": "page", "change": "deleted", "by_skill": False}]
    assert out["legal_pages_removed"] == [{"file": "privacy.html", "kind": "privacy"}]
    assert out["legal_pages_added"] == []


def test_diff_managed_file_updated_by_the_skill(tmp_path):
    before, after = page("Политика 1"), page("Политика 2")
    repo = Repo(tmp_path, {"privacy.html": before, ".legal/state.json": state(**{"privacy.html": sha(before)})})
    repo.write({"privacy.html": after})
    changed = {"path": "privacy.html", "kind": "page", "change": "modified"}
    assert repo.diff()["managed_changed"] == [dict(changed, by_skill=False)]
    repo.write({".legal/state.json": state(**{"privacy.html": sha(after)})})
    assert repo.diff()["managed_changed"] == [dict(changed, by_skill=True)]
    repo.git("checkout", "-q", "-b", "feature")
    repo.commit("the skill's edit")
    assert repo.diff("--head", "feature")["managed_changed"] == [dict(changed, by_skill=True)]


@pytest.mark.parametrize("content", ["{", "[]", '{"managed": 5}', '{"managed": [5, {"path": 7}, {"path": "../x"}]}'])
def test_diff_broken_state_is_a_warning(tmp_path, content):
    repo = Repo(tmp_path, {"index.html": page(), ".legal/state.json": content})
    repo.write({"index.html": page(PLAIN_FORM)})
    out = repo.diff()
    assert out["managed_changed"] == [] and len(out["forms_added"]) == 1
    assert any("state.json" in w for w in out["warnings"])


@pytest.mark.parametrize("content", ["[" * 200000, '{"managed": [{"path": "\\ud800x.html", "kind": "page", "sha256": "0"}]}'],
                         ids=["nested", "surrogate"])
def test_diff_state_that_python_cannot_digest_is_a_warning(tmp_path, content):
    repo = Repo(tmp_path, {"index.html": page(), ".legal/state.json": '{"managed": []}'})
    repo.write({"index.html": page(PLAIN_FORM), ".legal/state.json": content})
    out = repo.diff()
    assert out["managed_changed"] == [] and any("state.json" in w for w in out["warnings"])


def test_diff_head_reads_the_state_of_that_commit(tmp_path):
    before, after = page("Политика 1"), page("Политика 2")
    repo = Repo(tmp_path, {"privacy.html": before, ".legal/state.json": state(**{"privacy.html": sha(before)})})
    repo.git("checkout", "-q", "-b", "feature")
    repo.write({"privacy.html": after, ".legal/state.json": state(**{"privacy.html": sha(after)})})
    repo.commit("the skill's edit with its record")
    repo.git("checkout", "-q", "main")
    changed = {"path": "privacy.html", "kind": "page", "change": "modified"}
    assert repo.diff("--head", "feature")["managed_changed"] == [dict(changed, by_skill=True)]
    # and a record that only the working tree has says nothing about the commit
    repo.git("checkout", "-q", "feature")
    repo.write({".legal/state.json": state(**{"privacy.html": sha(before)})})
    repo.commit("a record that does not match")
    repo.git("checkout", "-q", "main")
    repo.write({".legal/state.json": state(**{"privacy.html": sha(after)})})
    assert repo.diff("--head", "feature")["managed_changed"] == [dict(changed, by_skill=False)]


@pytest.mark.parametrize("head", [False, True], ids=["working-tree", "head"])
def test_diff_page_deleted_with_its_state_entry_is_listed(tmp_path, head):
    policy = page("Политика")
    repo = Repo(tmp_path, {"index.html": page(), "privacy.html": policy,
                           ".legal/state.json": state(**{"privacy.html": sha(policy)})})
    repo.git("checkout", "-q", "-b", "feature")
    (repo.root / "privacy.html").unlink()
    (repo.root / ".legal" / "state.json").unlink()
    if head:
        repo.commit("no policy, no record")
        repo.git("checkout", "-q", "main")
    out = repo.diff(*(["--head", "feature"] if head else []))
    assert out["managed_changed"] == [{"path": "privacy.html", "kind": "page", "change": "deleted", "by_skill": False}]
    assert out["warnings"] == []  # a state file missing in one of the two is no problem


def test_diff_by_skill_ignores_line_endings(tmp_path):
    before, after = page("Политика 1"), page("Политика 2")
    repo = Repo(tmp_path, {"privacy.html": before, ".legal/state.json": state(**{"privacy.html": sha(before)})})
    repo.write({"privacy.html": after.replace("\n", "\r\n"), ".legal/state.json": state(**{"privacy.html": sha(after)})})
    assert [m["by_skill"] for m in repo.diff()["managed_changed"]] == [True]


def test_diff_feature_named_only_in_a_policy(tmp_path):
    repo = Repo(tmp_path, {"index.html": page()})
    repo.write({"privacy.html": page("<p>Мы используем Яндекс Метрику (mc.yandex.ru).</p>",
                                     title="Политика обработки персональных данных")})
    out = repo.diff()
    assert "analytics.web_counter" in out["only_in_legal_pages"]
    assert "analytics.web_counter" not in out["features_to_check"]
    assert out["legal_pages_added"] == [{"file": "privacy.html", "kind": "privacy"}]
    repo.write({"index.html": page(METRIKA)})
    out = repo.diff()
    assert "analytics.web_counter" in out["features_to_check"] and out["only_in_legal_pages"] == []


POLICY = "Политика обработки персональных данных"


@pytest.mark.parametrize("name, content, feature", [
    ("src/components/CookieBanner.tsx", 'export const start = () => ym(98765432, "init", {});\n', "analytics.web_counter"),
    ("privacy.html", page("<p>Текст</p>", title=POLICY).replace("</head>", METRIKA + "</head>"), "analytics.web_counter"),
    ("app/offer/page.tsx", 'await fetch("https://api.yookassa.ru/v3/payments");\n', "payments.yookassa"),
    ("legal/offer.php", '<h1>Оферта</h1>\n<?php curl_init("https://api.yookassa.ru/v3/payments");\n', "payments.yookassa"),
    ("privacy.html", page('<img src="https://mc.yandex.ru/watch/98765432">', title=POLICY), "analytics.web_counter"),
    ("privacy.html", page('<button onclick="ym(98765432, \'reachGoal\', \'x\')">OK</button>', title=POLICY),
     "analytics.web_counter"),
    ("privacy.html", page("<p>Яндекс Метрика (mc.yandex.ru)</p>" * 8, METRIKA, title=POLICY), "analytics.web_counter"),
], ids=["component", "script-in-head", "route", "php", "img", "handler", "after-many-mentions"])
def test_diff_live_code_in_a_legal_page_is_checked(tmp_path, name, content, feature):
    repo = Repo(tmp_path, {"index.html": page()})
    repo.write({name: content})
    out = repo.diff()
    assert feature in ids(out["features_added"])
    assert feature in out["features_to_check"] and feature not in out["only_in_legal_pages"]


@pytest.mark.parametrize("name, content", [
    ("privacy.html", page('<p>Сервис <a href="https://mc.yandex.ru/">Метрика</a></p>', title=POLICY)),
    ("legal/privacy.md", "# %s\n\nМы используем Метрику (mc.yandex.ru).\n" % POLICY),
    ("privacy.html", page("<p>Метрика (mc.yandex.ru)</p>", "<script>initMenu()</script>", title=POLICY)),
    ("legal/privacy.md", "# %s\n\nМетрика: <https://mc.yandex.ru/>.\n" % POLICY),
], ids=["link", "markdown", "unrelated-script", "markdown-autolink"])
def test_diff_text_in_a_legal_page_stays_text(tmp_path, name, content):
    repo = Repo(tmp_path, {"index.html": page()})
    repo.write({name: content})
    out = repo.diff()
    assert "analytics.web_counter" in out["only_in_legal_pages"]
    assert "analytics.web_counter" not in out["features_to_check"]


def test_diff_counter_on_a_contacts_page_is_checked(tmp_path):
    repo = Repo(tmp_path, {"index.html": page()})
    repo.write({"contacts.html": page("<p>Счётчик: mc.yandex.ru</p>", title="Контакты")})
    out = repo.diff()
    assert "analytics.web_counter" in out["features_to_check"] and out["only_in_legal_pages"] == []


def test_diff_form_on_a_contacts_page_is_checked(tmp_path):
    # a contacts page is a legal page of the scanner, but its forms are real
    repo = Repo(tmp_path, {"index.html": page()})
    repo.write({"contacts.html": page(PLAIN_FORM, title="Контакты")})
    out = repo.diff()
    assert out["legal_pages_added"] == [{"file": "contacts.html", "kind": "contacts"}]
    assert "forms.contact" in out["features_to_check"] and "forms.contact" not in out["only_in_legal_pages"]


def index_state(repo):
    return ((repo.root / ".git" / "HEAD").read_bytes(), (repo.root / ".git" / "index").read_bytes())


def test_diff_head_ref_leaves_the_checkout_alone(tmp_path):
    repo = Repo(tmp_path, {"index.html": page(METRIKA)})
    repo.git("checkout", "-q", "-b", "feature")
    repo.write({"index.html": page(METRIKA, PLAIN_FORM), "order.html": page()})
    commit = repo.commit("form")
    repo.git("checkout", "-q", "main")
    repo.write({"draft.html": page(CONSENT_FORM)})  # a local file is not part of the other branch
    status, before = repo.git("status", "--porcelain"), index_state(repo)
    out = repo.diff("--head", "feature")
    assert index_state(repo) == before and repo.git("status", "--porcelain") == status
    assert out["head"] == {"ref": "feature", "commit": commit}
    assert out["files"] == {"added": ["order.html"], "modified": ["index.html"], "deleted": []}
    assert [f["file"] for f in out["forms_added"]] == ["index.html"]
    assert "analytics.web_counter" not in ids(out["features_added"]) + out["features_removed"]


def test_diff_does_not_refresh_the_index(tmp_path):
    repo = Repo(tmp_path, {"index.html": page(), "a.html": page()})
    os.utime(repo.root / "a.html", (1, 1))  # same bytes, stale stat data: a plain `git diff` rewrites the index
    before = index_state(repo)
    out = repo.diff()
    assert index_state(repo) == before and out["files"] == {"added": [], "modified": [], "deleted": []}


def test_diff_sees_an_edit_right_after_the_commit(tmp_path):
    # same size, same timestamp: git rereads such a file only while the index is not younger than the file
    repo = Repo(tmp_path, {"index.html": page("a")})
    repo.git("config", "core.trustctime", "false")
    old = (1700000000, 1700000000)
    os.utime(repo.root / "index.html", old)
    repo.git("update-index", "--refresh")
    repo.write({"index.html": page("b")})
    os.utime(repo.root / "index.html", old)
    os.utime(repo.root / ".git" / "index", old)
    assert repo.diff()["files"]["modified"] == ["index.html"]


def test_diff_subdirectory_as_root(tmp_path):
    repo = Repo(tmp_path, {"web/index.html": page(footer("ИНН %s" % INN)), "api/readme.html": page()})
    repo.write({"web/index.html": page(PLAIN_FORM), "api/readme.html": page(METRIKA), "web/new.html": page()})
    out = repo.diff(root=repo.root / "web")
    assert out["files"] == {"added": ["new.html"], "modified": ["index.html"], "deleted": []}
    assert [f["file"] for f in out["forms_added"]] == ["index.html"]
    assert out["requisites_removed"] == [{"file": "index.html", "kind": "inn", "value": INN}]
    assert "analytics.web_counter" not in ids(out["features_added"])


def test_diff_on_main_compares_uncommitted_changes(tmp_path):
    repo = Repo(tmp_path, {"index.html": page()})
    repo.write({"about.html": page()})
    repo.commit("second")
    repo.write({"index.html": page(PLAIN_FORM)})
    out = repo.diff()
    assert out["base"] == {"ref": "main", "commit": repo.git("rev-parse", "HEAD")}
    assert out["files"] == {"added": [], "modified": ["index.html"], "deleted": []}


def test_diff_no_changes_is_empty(tmp_path):
    repo = Repo(tmp_path, {"index.html": page(CONSENT_FORM, METRIKA, footer("ИНН %s" % INN))})
    out = repo.diff()
    assert out.pop("base")["ref"] == "main" and out.pop("head") == {"ref": None, "commit": None}
    assert out.pop("files") == {"added": [], "modified": [], "deleted": []}
    (warning,) = out.pop("warnings")  # base and head are one commit: say so instead of silent empty lists
    assert "main" in warning and "--base" in warning
    assert all(value == [] for value in out.values()), out
    repo.write({"index.html": page(PLAIN_FORM)})
    assert repo.diff()["warnings"] == []


def test_diff_base_is_the_merge_base(tmp_path):
    repo = Repo(tmp_path, {"index.html": page(), "a.html": page()})
    fork = repo.git("rev-parse", "HEAD")
    repo.git("checkout", "-q", "-b", "feature")
    repo.git("checkout", "-q", "main")
    repo.write({"a.html": page(PLAIN_FORM)})
    repo.commit("main moved on")
    repo.git("checkout", "-q", "feature")
    out = repo.diff("--base", "main")
    assert out["base"] == {"ref": "main", "commit": fork} and out["files"]["modified"] == []


def test_diff_without_a_common_ancestor_warns(tmp_path):
    repo = Repo(tmp_path, {"index.html": page()})
    tip = repo.git("rev-parse", "HEAD")
    repo.git("checkout", "-q", "--orphan", "other")
    repo.commit("unrelated")
    out = repo.diff()
    assert out["base"] == {"ref": "main", "commit": tip} and any("ancestor" in w for w in out["warnings"])


def test_diff_bad_input_exits_2(tmp_path):
    repo = Repo(tmp_path, {"index.html": page()})
    plain = tmp_path / "plain"
    plain.mkdir()
    (tmp_path / "second").mkdir()
    empty = Repo(tmp_path / "second", {})
    for source, root, args in ((repo, plain, ()), (repo, tmp_path / "absent", ()), (empty, None, ()),
                               (repo, None, ("--base", "no-such-ref")), (repo, None, ("--head", "no-such-ref")),
                               (repo, None, ("--base=--output=x",)), (repo, None, ("--head=--output=x",))):
        result = source.run(*args, root=root)
        assert result.returncode == 2, (root, args)
        assert result.stderr.strip() and b"Traceback" not in result.stderr, (root, args)
        assert json.loads(result.stdout.decode("utf-8"))["error"]
    assert not list(tmp_path.rglob("x"))


def test_diff_without_a_known_base_asks_for_one(tmp_path):
    repo = Repo(tmp_path, {"index.html": page()})
    repo.git("branch", "-m", "trunk")
    result = repo.run()
    assert result.returncode == 2 and b"--base" in result.stderr
    assert repo.diff("--base", "trunk")["base"]["ref"] == "trunk"


def test_diff_blobs_that_are_not_written_out(tmp_path):
    repo = Repo(tmp_path, {"index.html": page(), ".env": "SECRET=1\n", "key.pem": "SECRET", "logo.png": b"\x89PNG",
                           "big.html": "x" * (1024 * 1024 + 1), "node_modules/a.html": page(METRIKA)})
    if os.name != "nt":
        os.symlink("index.html", str(repo.root / "link.html"))
        repo.commit("link")
    module = load("scan_diff")
    entries = module.tree_entries(str(repo.root), repo.git("rev-parse", "HEAD"))
    entries["../evil.html"] = entries["index.html"]
    target = tmp_path / "blobs"
    target.mkdir()
    missed = module.Missed(entries)
    module.write_blobs(str(repo.root), entries, sorted(entries), str(target), missed)
    written = {p.relative_to(target).as_posix(): p.stat().st_size for p in target.rglob("*") if p.is_file()}
    assert written.pop("index.html") > 0
    assert written == {".env": 0, "key.pem": 0, "logo.png": 0, "big.html": 0}
    assert not (tmp_path / "evil.html").exists()
    expected = {module.TOO_LARGE: {"big.html"}, module.SKIPPED_DIR: {"node_modules/a.html"},
                module.NOT_WRITTEN: {"../evil.html"}}
    if os.name != "nt":
        expected[module.SYMLINK] = {"link.html"}
    assert missed.names == expected


def test_diff_on_the_review_fixture(tmp_path):
    source = ROOT / "evals" / "fixtures" / "review-diff"

    def files(side):
        return {p.relative_to(source / side).as_posix(): p.read_bytes()
                for p in (source / side).rglob("*") if p.is_file()}

    repo = Repo(tmp_path, files("before"))
    repo.write(files("after"))
    (repo.root / "privacy.html").unlink()
    out = repo.diff()
    assert out["files"] == {"added": [], "modified": ["css/style.css", "index.html"], "deleted": ["privacy.html"]}
    assert len(out["forms_added"]) == 1 and out["forms_added"][0]["has_consent_checkbox"] is False
    assert out["forms_changed"] == [] and out["forms_removed"] == []
    assert "analytics.web_counter" in ids(out["features_added"])
    assert {"analytics.web_counter", "forms.contact"} <= set(out["features_to_check"])
    assert out["requisites_removed"] == [{"file": "index.html", "kind": "inn", "value": INN}]
    assert {(m["path"], m["change"], m["by_skill"]) for m in out["managed_changed"]} == {
        ("index.html", "modified", False), ("privacy.html", "deleted", False)}


def warning_about(out, name):
    return [w for w in out["warnings"] if name in w]


def test_diff_names_changed_files_it_did_not_compare(tmp_path):
    repo = Repo(tmp_path, {"index.html": page(), "dist/index.html": page(), "big.html": page()})
    (tmp_path / "other").mkdir()
    sub = Repo(tmp_path / "other", {"a.html": page()})
    repo.git("-c", "protocol.file.allow=always", "submodule", "--quiet", "add", str(sub.root), "widget")
    repo.commit("submodule")
    sub.write({"a.html": page(METRIKA)})
    sub.commit("counter")
    subprocess.run(["git", "-C", str(repo.root / "widget"), "-c", "protocol.file.allow=always", "pull", "-q"],
                   env=GIT_ENV, check=True, capture_output=True)
    repo.write({"dist/index.html": page(METRIKA), "big.html": "x" * (1024 * 1024 + 1), ".legal/notes.html": page(),
                "logo.png": b"\x89PNG", "package-lock.json": "{}", ".env": "A=1"})
    out = repo.diff()
    for name in ("dist/index.html", "big.html", "widget"):
        assert len(warning_about(out, name)) == 1, (name, out["warnings"])
    assert len(out["warnings"]) == 3  # one per reason; .legal, images, lock files and secrets need none
    assert out["features_to_check"] == []


def test_diff_caps_the_list_of_files_in_a_warning(tmp_path):
    repo = Repo(tmp_path, {"index.html": page()})
    repo.write({"dist/p%02d.html" % i: page() for i in range(25)})
    (warning,) = repo.diff()["warnings"]
    assert "dist/p00.html" in warning and "dist/p24.html" not in warning and "15 more" in warning


def case_insensitive(folder):
    (folder / "CaseProbe").write_text("x", encoding="utf-8")
    return (folder / "caseprobe").exists()


def test_diff_names_that_differ_only_in_case(tmp_path):
    repo = Repo(tmp_path, {"index.html": page()})
    blob = subprocess.run(["git", "hash-object", "-w", "--stdin"], cwd=repo.root, env=GIT_ENV, capture_output=True,
                          input=page(PLAIN_FORM).encode("utf-8")).stdout.decode("ascii").strip()
    repo.git("checkout", "-q", "-b", "feature")
    for name in ("Order.html", "order.html"):
        repo.git("-c", "core.ignorecase=false", "update-index", "--add", "--cacheinfo", "100644,%s,%s" % (blob, name))
    repo.git("commit", "-q", "-m", "twins")
    out = repo.diff("--base", "main", "--head", "feature")
    assert out["files"]["added"] == ["Order.html", "order.html"]
    if case_insensitive(tmp_path):
        assert len(out["forms_added"]) == 1 and len(warning_about(out, "order.html")) == 1
    else:
        assert len(out["forms_added"]) == 2 and out["warnings"] == []


def test_diff_file_renamed_in_case_only_is_still_read(tmp_path):
    if not case_insensitive(tmp_path):
        pytest.skip("needs a case-insensitive disk")
    repo = Repo(tmp_path, {"Index.html": page()})
    repo.git("config", "core.ignorecase", "true")
    (repo.root / "Index.html").rename(repo.root / "index.html")
    repo.write({"index.html": page(PLAIN_FORM)})
    out = repo.diff()
    assert out["files"]["modified"] == ["Index.html"] and [f["file"] for f in out["forms_added"]] == ["Index.html"]


def test_diff_index_removed_but_file_kept(tmp_path):
    repo = Repo(tmp_path, {"index.html": page(), "a.html": page()})
    repo.git("rm", "-q", "--cached", "index.html")
    repo.write({"index.html": page(PLAIN_FORM)})
    out = repo.diff()
    assert out["files"] == {"added": [], "modified": ["index.html"], "deleted": []}
    assert [f["file"] for f in out["forms_added"]] == ["index.html"]


def test_diff_root_that_only_the_head_has(tmp_path):
    repo = Repo(tmp_path, {"index.html": page()})
    result = repo.run("--head", "main", root=repo.root / "web")
    assert result.returncode == 2 and b"working tree" in result.stderr and b"--head" in result.stderr


@pytest.mark.skipif(os.name == "nt", reason="POSIX signals")
def test_diff_stopped_by_a_signal_leaves_no_folder(tmp_path):
    repo = Repo(tmp_path, {"p%03d.html" % i: page() for i in range(400)})
    repo.write({"p%03d.html" % i: page(CONSENT_FORM * 20, METRIKA) for i in range(400)})
    process = subprocess.Popen([sys.executable, str(SCRIPTS / "scan_diff.py"), str(repo.root)], stdout=subprocess.DEVNULL,
                               stderr=subprocess.PIPE, env=dict(GIT_ENV, TMPDIR=str(repo.temp)))
    limit = time.monotonic() + 60
    while not any(repo.temp.glob("legal-kit-*/base/*")) and process.poll() is None and time.monotonic() < limit:
        time.sleep(0.005)
    process.send_signal(signal.SIGTERM)
    _, stderr = process.communicate(timeout=60)
    assert process.returncode == 128 + signal.SIGTERM and b"Traceback" not in stderr
    assert list(repo.temp.iterdir()) == []


# Promises about git that no other test would notice breaking.

def test_diff_ignores_the_environment_of_a_git_hook(tmp_path):
    repo = Repo(tmp_path, {"index.html": page()})
    repo.write({"index.html": page(PLAIN_FORM)})
    (tmp_path / "second").mkdir()
    other = Repo(tmp_path / "second", {"other.html": page()})
    hook = {"GIT_DIR": str(other.root / ".git"), "GIT_INDEX_FILE": str(other.root / ".git" / "index"),
            "GIT_WORK_TREE": str(other.root), "GIT_PREFIX": "x/", "GIT_COMMON_DIR": str(other.root / ".git"),
            "GIT_OBJECT_DIRECTORY": str(other.root / ".git" / "objects")}
    out = repo.diff(extra_env=hook)
    assert out["files"]["modified"] == ["index.html"] and len(out["forms_added"]) == 1


def test_diff_runs_nothing_the_repository_configures(tmp_path):
    repo = Repo(tmp_path, {"index.html": page(), ".gitattributes": "*.html diff=x\n"})
    marker = tmp_path / "ran"
    command = "sh -c 'touch \"%s\"'" % marker
    for key in ("diff.external", "diff.x.command", "diff.x.textconv", "core.fsmonitor"):
        repo.git("config", key, command)
    repo.write({"index.html": page(PLAIN_FORM)})
    out = repo.diff()
    assert len(out["forms_added"]) == 1 and not marker.exists()


def git_files(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def test_diff_writes_nothing_with_a_split_index(tmp_path):
    repo = Repo(tmp_path, {"index.html": page(), "a.html": page()})
    repo.git("config", "splitIndex.maxPercentChange", "100")
    repo.git("update-index", "--split-index")
    repo.write({"new%d.html" % i: page() for i in range(4)})
    repo.git("add", "-A")
    # from here on the next write of the index, a copy included, puts a new shared part into .git
    repo.git("config", "splitIndex.maxPercentChange", "20")
    os.utime(repo.root / "a.html", (1, 1))
    before = git_files(repo.root / ".git")
    assert any(name.startswith("sharedindex.") for name in before)
    assert len(repo.diff()["files"]["added"]) == 4
    assert git_files(repo.root / ".git") == before


def test_diff_partial_clone_fetches_nothing(tmp_path):
    origin = Repo(tmp_path, {"index.html": page(CONSENT_FORM)})
    origin.git("config", "uploadpack.allowFilter", "true")
    origin.git("checkout", "-q", "-b", "feature")
    origin.write({"index.html": page(PLAIN_FORM)})
    origin.commit("feature")
    origin.git("checkout", "-q", "main")
    origin.write({"index.html": page("main moved on")})
    origin.commit("main")
    clone = tmp_path / "clone"
    # git's own background maintenance would add and remove files between the two snapshots
    quiet = ["-c", "maintenance.auto=false", "-c", "gc.auto=0"]
    run = lambda *args, **kw: subprocess.run(["git", *quiet, *args], env=GIT_ENV, capture_output=True, **kw)
    assert run("clone", "-q", "--filter=blob:none", origin.root.as_uri(), str(clone)).returncode == 0
    assert run("checkout", "-q", "feature", cwd=clone).returncode == 0
    before = git_files(clone / ".git")
    result = origin.run(root=clone)
    assert git_files(clone / ".git") == before, "something was fetched"
    out = json.loads(result.stdout.decode("utf-8"))
    version = tuple(int(n) for n in re.findall(r"\d+", run("--version").stdout.decode("ascii"))[:2])
    if version >= (2, 45):  # GIT_NO_LAZY_FETCH: the missing blob is reported and the rest is compared
        assert result.returncode == 0 and len(warning_about(out, "index.html")) == 1
    else:
        assert result.returncode in (0, 2) and (out.get("error") or out["warnings"])


def test_scan_only_filters_files(tmp_path):
    (tmp_path / "a.html").write_text(page(PLAIN_FORM), encoding="utf-8")
    (tmp_path / "b.html").write_text(page(METRIKA), encoding="utf-8")
    scan = load("scan_repo").scan
    everything = scan(str(tmp_path), str(REAL_CATALOG))
    assert everything["stats"]["files_seen"] == 2
    part = scan(str(tmp_path), str(REAL_CATALOG), only=lambda rel: rel == "b.html")
    assert part["stats"]["files_seen"] == 1 and part["forms"] == []
    assert "analytics.web_counter" in ids(part["features"]) and "forms.contact" not in ids(part["features"])
