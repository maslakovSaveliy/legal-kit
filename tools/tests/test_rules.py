"""Checks for the best-practice rules library (skills/legal-kit/references/rules) and scripts/rules.py.

Stdlib only. Every rule names requirement ids of the knowledge pack, so a rule can never claim a
norm the pack does not hold; the label a rule carries is checked against the requirement records.
"""

import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / "skills" / "legal-kit"
RULES_DIR = SKILL / "references" / "rules"
STACKS_DIR = SKILL / "references" / "stacks"
KB_DIR = SKILL / "references" / "jurisdictions" / "ru"
CATALOG = SKILL / "references" / "features" / "catalog.json"
SCRIPTS = SKILL / "scripts"

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_stacks import CITATION_RE, DATE_AMOUNT_RE  # noqa: E402

KEYS = {"id", "title_ru", "title_en", "reqs", "basis", "features", "always", "products", "stacks"}
BASES = {"norm", "practice", "interpretation", "platform"}
SECTIONS = ("## Why", "## Incorrect", "## Correct", "## In your stack")
PRIVATE = ("raw/articles", "raw/notes", "[[", "../topics/", "/Us" + "ers/", "llm" + "-wiki", "wiki/concepts",
           "wiki/references")


def load_kb():
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    spec = importlib.util.spec_from_file_location("_kb", SCRIPTS / "_kb.py")
    if "_kb" in sys.modules:
        return sys.modules["_kb"]
    module = importlib.util.module_from_spec(spec)
    sys.modules["_kb"] = module
    spec.loader.exec_module(module)
    return module


def rule_files():
    return sorted(p for p in RULES_DIR.glob("*.md") if p.name != "README.md")


def rules():
    return load_kb().load_rules(str(RULES_DIR))


def requirements():
    return load_kb().load_requirements(str(KB_DIR))


def catalog_ids():
    return {f["id"] for f in json.loads(CATALOG.read_text(encoding="utf-8"))}


def body(path):
    return path.read_text(encoding="utf-8").split("\n---\n", 1)[1]


def test_library_has_between_25_and_40_rules():
    assert 25 <= len(rule_files()) <= 40, len(rule_files())


def test_rules_index_lists_every_rule_file():
    index = (RULES_DIR / "README.md").read_text(encoding="utf-8")
    linked = set(re.findall(r"\]\(([a-z0-9-]+)\.md\)", index))
    assert linked == {p.stem for p in rule_files()}


def test_rule_frontmatter_shape():
    loaded = rules()
    assert set(loaded) == {p.stem for p in rule_files()}
    for rule_id, rule in loaded.items():
        assert set(rule) - {"path"} == KEYS, rule_id
        assert rule["id"] == rule_id
        assert rule["title_ru"] and rule["title_en"], rule_id
        assert rule["reqs"] and all(r.startswith("ru:") for r in rule["reqs"]), rule_id
        assert rule["basis"] in BASES, rule_id
        assert isinstance(rule["always"], bool), rule_id
        assert rule["always"] or rule["features"], f"{rule_id}: needs features or always: true"


def test_rule_reqs_exist():
    known = requirements()
    for rule_id, rule in rules().items():
        missing = [r for r in rule["reqs"] if r not in known]
        assert not missing, f"{rule_id}: unknown requirements {missing}"


def test_rule_norm_basis_needs_law_with_confidence():
    known = requirements()
    for rule_id, rule in rules().items():
        if rule["basis"] == "norm":
            for req in rule["reqs"]:
                record = known[req]
                assert record["source_kind"] in ("law", "bylaw"), f"{rule_id}: {req} is {record['source_kind']}"
                assert record["legal_confidence"] != "low", f"{rule_id}: {req} has low confidence"


def test_rule_platform_basis_only_for_store_policy():
    known = requirements()
    for rule_id, rule in rules().items():
        kinds = {known[r]["source_kind"] for r in rule["reqs"]}
        if "store-policy" in kinds:
            assert rule["basis"] == "platform", rule_id
        if rule["basis"] == "platform":
            assert kinds == {"store-policy"}, rule_id
        if kinds == {"engineering"}:
            assert rule["basis"] == "practice", rule_id


def test_rule_features_products_and_stacks_exist():
    features = catalog_ids()
    stacks = {p.stem for p in STACKS_DIR.glob("*.md")}
    products = set(load_kb().PRODUCTS)
    for rule_id, rule in rules().items():
        assert set(rule["features"]) <= features, f"{rule_id}: {sorted(set(rule['features']) - features)}"
        assert set(rule["stacks"]) <= stacks, f"{rule_id}: {sorted(set(rule['stacks']) - stacks)}"
        assert set(rule["products"]) <= products, rule_id


@pytest.mark.parametrize("path", rule_files(), ids=lambda p: p.stem)
def test_rule_bodies_have_no_citations_dates_amounts(path):
    text = body(path)
    assert not CITATION_RE.search(text), f"{path.name}: {CITATION_RE.search(text).group(0)!r}"
    assert not DATE_AMOUNT_RE.search(text), f"{path.name}: {DATE_AMOUNT_RE.search(text).group(0)!r}"


@pytest.mark.parametrize("path", sorted(RULES_DIR.glob("*.md")), ids=lambda p: p.stem)
def test_rules_have_no_private_patterns(path):
    text = path.read_text(encoding="utf-8")
    for bad in PRIVATE:
        assert bad not in text, f"{path.name} leaks {bad!r}"


@pytest.mark.parametrize("path", rule_files(), ids=lambda p: p.stem)
def test_rule_sections_present(path):
    text = body(path)
    positions = [text.find(s) for s in SECTIONS]
    assert all(p >= 0 for p in positions), f"{path.name}: missing {[s for s, p in zip(SECTIONS, positions) if p < 0]}"
    assert positions == sorted(positions), f"{path.name}: sections out of order"


def test_load_rules_rejects_bad_frontmatter(tmp_path):
    kb = load_kb()
    (tmp_path / "broken.md").write_text("---\nid: broken\nreqs: ru:x\n---\n## Why\n", encoding="utf-8")
    with pytest.raises(kb.KbError):
        kb.load_rules(str(tmp_path))


def test_load_rules_rejects_id_that_differs_from_file_name(tmp_path):
    kb = load_kb()
    text = ("---\nid: other\ntitle_ru: Т\ntitle_en: T\nreqs: [ru:x]\nbasis: norm\nfeatures: [forms.contact]\n"
            "always: false\nproducts: []\nstacks: []\n---\n## Why\n")
    (tmp_path / "one.md").write_text(text, encoding="utf-8")
    with pytest.raises(kb.KbError):
        kb.load_rules(str(tmp_path))


# --------------------------------------------------------------------------
# scripts/rules.py
# --------------------------------------------------------------------------

FIX_RULES = Path(__file__).resolve().parent / "fixtures" / "rules"
FIX_KB = Path(__file__).resolve().parent / "fixtures" / "scripts" / "kb"


def select_out(applicable, features=(), planned=(), products=("site",)):
    return {"inputs": {"features": list(features), "planned": list(planned), "products": list(products)},
            "applicable": [{"id": i, "why": ["always"]} for i in applicable]}


def run_rules(tmp_path, select_data, *extra):
    import subprocess
    path = tmp_path / "select.json"
    path.write_text(json.dumps(select_data), encoding="utf-8")
    return subprocess.run([sys.executable, str(SCRIPTS / "rules.py"), "--select", str(path), "--kb", str(FIX_KB),
                           "--rules", str(FIX_RULES), "--today", "2026-10-24", "--version", "0.2.0", *map(str, extra)],
                          capture_output=True, text=True)


def rule_lines(out):
    return [line for line in out.splitlines() if line.startswith("- ")]


def test_rules_cli_help_exits_0():
    import subprocess
    result = subprocess.run([sys.executable, str(SCRIPTS / "rules.py"), "--help"], capture_output=True, text=True)
    assert result.returncode == 0 and "--select" in result.stdout


def test_rules_picks_only_rules_with_applicable_requirements(tmp_path):
    # Review focus 4: a self-employed owner — select did not return ru:t-npd-only, so its rule is absent
    result = run_rules(tmp_path, select_out(["ru:t-always"], planned=["payments.yookassa"]))
    assert result.returncode == 0, result.stderr
    out = result.stdout
    assert "Policy is published" not in out  # default lang ru
    assert "Политика опубликована" in out and "Чек самозанятого" not in out


def test_rules_needs_a_feature_or_always(tmp_path):
    out = run_rules(tmp_path, select_out(["ru:t-always", "ru:t-analytics"])).stdout
    assert "Счётчики после согласия" not in out  # requirement applicable, feature absent
    out = run_rules(tmp_path, select_out(["ru:t-always", "ru:t-analytics"], planned=["analytics.web_counter"])).stdout
    assert "Счётчики после согласия" in out


def test_rules_respect_products(tmp_path):
    assert "Два действия в боте" not in run_rules(tmp_path, select_out(["ru:t-always"])).stdout
    assert "Два действия в боте" in run_rules(tmp_path, select_out(["ru:t-always"], products=["bot"])).stdout


def test_rules_output_is_byte_identical_for_same_inputs(tmp_path):
    # Review focus 3: state.json compares sha256, so a rerun with the same inputs must not differ
    data = select_out(["ru:t-always", "ru:t-analytics", "ru:t-lowconf"], features=["analytics.web_counter"])
    first, second = run_rules(tmp_path, data).stdout, run_rules(tmp_path, data).stdout
    assert first == second and first


def test_rules_never_exceeds_max_lines(tmp_path):
    data = select_out(["ru:t-always", "ru:t-analytics", "ru:t-lowconf", "ru:t-ios"], features=["analytics.web_counter"])
    out = run_rules(tmp_path, data, "--max-lines", "5").stdout
    lines = out.rstrip("\n").splitlines()
    assert len(lines) <= 5
    assert "ещё" in lines[-1] and "references/rules/" in lines[-1]


def test_rules_output_names_no_file_that_may_be_missing(tmp_path):
    # an audit writes no plan.md and feature mode writes no report: neither is named
    out = run_rules(tmp_path, select_out(["ru:t-always"], planned=["payments.yookassa"])).stdout
    assert "Политика опубликована" in out and "plan.md" not in out and "report-" not in out
    out = run_rules(tmp_path, select_out(["ru:t-always"], planned=["payments.yookassa"]), "--lang", "en").stdout
    assert "Policy is published" in out and "plan.md" not in out and "report-" not in out


def test_rules_drop_requirements_the_report_marks_n_a(tmp_path):
    report = tmp_path / "report.json"
    report.write_text(json.dumps({"rows": [{"req": "ru:t-always", "status": "n_a", "level": "interpretation",
                                              "basis": "interpretation"}]}), encoding="utf-8")
    result = run_rules(tmp_path, select_out(["ru:t-always"], planned=["payments.yookassa"]), "--report", report)
    assert result.returncode == 0 and "Политика опубликована" not in result.stdout


def test_rules_keep_a_requirement_with_one_open_row(tmp_path):
    report = tmp_path / "report.json"
    rows = [{"req": "ru:t-always", "status": "n_a", "level": "interpretation", "basis": "interpretation"},
            {"req": "ru:t-always", "status": "missing", "level": "mandatory", "basis": "norm"}]
    report.write_text(json.dumps({"rows": rows}), encoding="utf-8")
    result = run_rules(tmp_path, select_out(["ru:t-always"], planned=["payments.yookassa"]), "--report", report)
    assert result.returncode == 0 and "Политика опубликована" in result.stdout


def test_rules_default_limit_is_60_lines(tmp_path):
    out = run_rules(tmp_path, select_out(["ru:t-always"])).stdout
    assert len(out.rstrip("\n").splitlines()) <= 60


def test_rules_label_downgrades_norm_for_low_confidence_requirement(tmp_path):
    out = run_rules(tmp_path, select_out(["ru:t-lowconf", "ru:t-always"])).stdout
    weak = [l for l in rule_lines(out) if "Слабая норма" in l][0]
    strong = [l for l in rule_lines(out) if "Политика опубликована" in l][0]
    assert "трактовка" in weak and "норма" not in weak.split("—", 1)[1].replace("Слабая норма", "")
    assert ", норма" in strong


def test_rules_platform_label_for_store_policy(tmp_path):
    out = run_rules(tmp_path, select_out(["ru:t-ios"], products=["ios"])).stdout
    line = [l for l in rule_lines(out) if "Удаление аккаунта" in l][0]
    assert "правило платформы" in line


def test_rules_lines_cite_requirements_and_order_norm_first(tmp_path):
    data = select_out(["ru:t-always", "ru:t-analytics", "ru:t-lowconf"], features=["analytics.web_counter"])
    lines = rule_lines(run_rules(tmp_path, data).stdout)
    assert all("ru:t-" in l for l in lines)
    assert "Политика опубликована" in lines[0]


def test_rules_output_has_no_absolute_paths(tmp_path):
    data = select_out(["ru:t-always", "ru:t-analytics"], features=["analytics.web_counter"])
    out = run_rules(tmp_path, data, "--stacks", "nextjs").stdout
    assert "/Us" + "ers/" not in out and "~" not in out and " /" not in out
    assert "legal-kit references/stacks/nextjs.md" in out


def test_rules_english_titles_with_lang_en(tmp_path):
    out = run_rules(tmp_path, select_out(["ru:t-always"]), "--lang", "en").stdout
    assert "Policy is published" in out and "norm" in out and "Generated by legal-kit 0.2.0" in out


def test_rules_bad_select_exits_2(tmp_path):
    import subprocess
    bad = tmp_path / "select.json"
    bad.write_text("[]", encoding="utf-8")
    result = subprocess.run([sys.executable, str(SCRIPTS / "rules.py"), "--select", str(bad), "--kb", str(FIX_KB),
                             "--rules", str(FIX_RULES)], capture_output=True, text=True)
    assert result.returncode == 2


def test_rules_label_follows_the_report_row_level(tmp_path):
    # eval 13: the run rated the consent row interpretation (contract basis); RULES.md must not say «норма»
    report = tmp_path / "report.json"
    report.write_text(json.dumps({"rows": [
        {"req": "ru:t-always", "level": "interpretation", "basis": "interpretation"},
        {"req": "ru:t-analytics", "level": "conditional", "basis": "norm"}]}), encoding="utf-8")
    data = select_out(["ru:t-always", "ru:t-analytics"], features=["analytics.web_counter"])
    out = run_rules(tmp_path, data, "--report", report).stdout
    line = [l for l in rule_lines(out) if "Политика опубликована" in l][0]
    assert "трактовка" in line and ", норма" not in line


def test_rules_report_row_with_practice_basis_gives_practice(tmp_path):
    report = tmp_path / "report.json"
    report.write_text(json.dumps({"rows": [
        {"req": "ru:t-always", "level": "recommended", "basis": "practice"}]}), encoding="utf-8")
    line = [l for l in rule_lines(run_rules(tmp_path, select_out(["ru:t-always"]), "--report", report).stdout)
            if "Политика опубликована" in l][0]
    assert "практика" in line


def test_rules_bad_report_exits_2(tmp_path):
    report = tmp_path / "report.json"
    report.write_text("{}", encoding="utf-8")
    assert run_rules(tmp_path, select_out(["ru:t-always"]), "--report", report).returncode == 2


def test_rules_keep_product_scoped_rules_when_products_are_unknown(tmp_path):
    # final review I3: select.py does not filter on unknown products, rules.py must not either
    out = run_rules(tmp_path, select_out(["ru:t-always"], products=())).stdout
    assert "Два действия в боте" in out


def test_rules_how_link_does_not_depend_on_stacks_order(tmp_path):
    data = select_out(["ru:t-always", "ru:t-analytics"], features=["analytics.web_counter"])
    a = run_rules(tmp_path, data, "--stacks", "nextjs,bot").stdout
    b = run_rules(tmp_path, data, "--stacks", "bot,nextjs").stdout
    assert a == b


@pytest.mark.parametrize("path", rule_files(), ids=lambda p: p.stem)
def test_rule_lists_have_no_duplicates(path):
    head = path.read_text(encoding="utf-8").split("---")[1]
    for key in ("reqs", "features", "products", "stacks"):
        match = re.search(r"^%s: \[(.*)\]$" % key, head, re.M)
        items = [item.strip() for item in match.group(1).split(",") if item.strip()] if match else []
        assert len(items) == len(set(items)), (key, items)


# --------------------------------------------------------------------------
# AI features and dated future norms (0.4.0)
# --------------------------------------------------------------------------

AI_SERVICE = "ru:obyazannosti-servisa-generativnogo-ii-243-fz"
AI_STORE = "ru:pravila-storov-generativnyy-ii"


def run_real(tmp_path, select_data, *extra):
    import subprocess
    path = tmp_path / "select.json"
    path.write_text(json.dumps(select_data), encoding="utf-8")
    return subprocess.run([sys.executable, str(SCRIPTS / "rules.py"), "--select", str(path), "--version", "0.4.0",
                           *map(str, extra)], capture_output=True, text=True)


def picked_ids(select_data, today=None):
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    spec = importlib.util.spec_from_file_location("legalkit_rules_04", SCRIPTS / "rules.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return [r["id"] for r in module.pick(rules(), select_data, requirements())]


def test_rules_pick_generative_ai_foreign():
    data = select_out(["ru:transgranichnaya-peredacha-pdn"], features=["tech.generative_ai_foreign"])
    assert "foreign-processor-needs-notice" in picked_ids(data)


def test_rules_pick_generative_ai_rules():
    ids = picked_ids(select_out([AI_SERVICE, AI_STORE], features=["tech.generative_ai"], products=["ios"]))
    assert "generative-ai-service-duties" in ids and "store-generative-ai" in ids
    ids = picked_ids(select_out([AI_SERVICE, AI_STORE], features=["tech.generative_ai"], products=["site"]))
    assert "generative-ai-service-duties" in ids and "store-generative-ai" not in ids


def test_generative_ai_rule_labels():
    loaded = rules()
    assert loaded["generative-ai-service-duties"]["reqs"] == [AI_SERVICE]
    assert loaded["generative-ai-service-duties"]["basis"] == "interpretation"  # API wrapper as provider: a reading
    assert loaded["store-generative-ai"]["basis"] == "platform"
    assert loaded["store-generative-ai"]["products"] == ["ios", "android"]


def test_rules_future_requirement_marked_with_date(tmp_path):
    data = select_out(["ru:t-future"])
    ru = [l for l in rule_lines(run_rules(tmp_path, data).stdout) if "Будущая норма" in l][0]
    assert ru.startswith("- Будущая норма — ru:t-future, норма с 2027-03-01; как: ")
    en = [l for l in rule_lines(run_rules(tmp_path, data, "--lang", "en").stdout) if "Future norm" in l][0]
    assert "ru:t-future, norm from 2027-03-01; how: " in en


def test_rules_partly_future_marked_partly(tmp_path):
    out = run_real(tmp_path, select_out([AI_SERVICE], features=["tech.generative_ai"]), "--today", "2026-12-06")
    assert out.returncode == 0, out.stderr
    line = [l for l in rule_lines(out.stdout) if AI_SERVICE in l][0]
    assert "трактовка частично с 2027-03-01;" in line
    out = run_real(tmp_path, select_out([AI_SERVICE], features=["tech.generative_ai"]), "--today", "2026-08-01")
    line = [l for l in rule_lines(out.stdout) if AI_SERVICE in l][0]
    assert "трактовка с 2026-09-01;" in line  # every dated norm still ahead: the earliest date


def test_rules_partly_future_on_the_fixture_pack(tmp_path):
    # ru:t-mixed: one norm from 2025-09-01, one from 2027-09-01; run date 2026-10-24
    rows = rule_lines(run_rules(tmp_path, select_out(["ru:t-always", "ru:t-mixed"])).stdout)
    assert not any("ru:t-mixed" in l for l in rows)  # no fixture rule names it; the marker is per rule
    kb = load_kb()
    spec = importlib.util.spec_from_file_location("legalkit_rules_04b", SCRIPTS / "rules.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    from datetime import date
    reqs = kb.load_requirements(str(FIX_KB))
    assert module.date_marker(["ru:t-mixed"], reqs, date(2026, 10, 24)) == ("partly", "2027-09-01")
    assert module.date_marker(["ru:t-future"], reqs, date(2026, 10, 24)) == ("from", "2027-03-01")
    assert module.date_marker(["ru:t-always"], reqs, date(2026, 10, 24)) is None
    assert module.date_marker(["ru:t-always", "ru:t-future"], reqs, date(2026, 10, 24)) == ("partly", "2027-03-01")
    assert module.date_marker(["ru:t-future"], reqs, None) is None


def test_rules_no_marker_when_in_force(tmp_path):
    lines = rule_lines(run_rules(tmp_path, select_out(["ru:t-always"])).stdout)
    line = [l for l in lines if "Политика опубликована" in l][0]
    assert ", норма; как: " in line and " с 20" not in line
    out = run_real(tmp_path, select_out([AI_SERVICE], features=["tech.generative_ai"]), "--today", "2027-03-01")
    line = [l for l in rule_lines(out.stdout) if AI_SERVICE in l][0]
    assert "трактовка; как: " in line


# --------------------------------------------------------------------------
# JSON, the top list of the quick check and the filter by feature (0.5.0)
# --------------------------------------------------------------------------

def rules_module():
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    spec = importlib.util.spec_from_file_location("legalkit_rules_05", SCRIPTS / "rules.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def every_rule_requirement():
    return sorted({req for rule in rules().values() for req in rule["reqs"]})


def json_rules(result):
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert set(data) == {"rules"}
    return data["rules"]


LANDING = ("forms.contact", "analytics.web_counter")


def test_quick_rules_exist_in_the_library():
    quick_rules = rules_module().QUICK_RULES
    assert set(quick_rules) <= set(rules())
    assert len(quick_rules) == len(set(quick_rules))


def test_rules_top_for_a_landing(tmp_path):
    data = select_out(every_rule_requirement(), features=LANDING)
    found = json_rules(run_real(tmp_path, data, "--top", "5", "--json"))
    assert [r["id"] for r in found] == ["owner-details-in-footer", "form-policy-link-or-notice",
                                        "analytics-after-consent", "consent-separate-checkbox",
                                        "banner-reject-equal-to-accept"]
    assert next(r for r in found if r["id"] == "analytics-after-consent")["label"] != "norm"


def test_rules_top_names_a_foreign_sign_in_early(tmp_path):
    data = select_out(every_rule_requirement(), features=LANDING + ("auth.telegram",))
    found = json_rules(run_real(tmp_path, data, "--top", "8", "--json"))
    assert [r["id"] for r in found][:4] == ["owner-details-in-footer", "form-policy-link-or-notice",
                                            "login-methods-allowed", "analytics-after-consent"]


def rule_body(rule_id):
    return (RULES_DIR / (rule_id + ".md")).read_text(encoding="utf-8")


# (rule, element that says exactly this): a rule is a norm only when that element is one
SAID_BY = (
    ("form-policy-link-or-notice", "soglasie-na-obrabotku-pdn", "А4"),
    ("subscription-autorenew-consent", "oferta-uslugi-i-podpiska", "В7"),
    ("offer-accepted-by-explicit-action", "oferta-uslugi-i-podpiska", "А4"),
    ("subscription-cancel-easy", "oferta-uslugi-i-podpiska", "Г5"),
    ("paid-addon-not-prechecked", "oferta-uslugi-i-podpiska", "В9"),
    ("consent-not-bundled-with-offer", "soglasie-na-obrabotku-pdn", "Б2"),
    ("receipt-contact-before-payment", "publichnaya-oferta-tovary", "В6"),
    ("price-in-rubles-full-amount", "publichnaya-oferta-tovary", "В1"),
)


@pytest.mark.parametrize("rule_id, template, element", SAID_BY, ids=[r[0] for r in SAID_BY])
def test_rule_basis_is_that_of_the_element_that_says_it(rule_id, template, element):
    data = json.loads((KB_DIR / "elements.json").read_text(encoding="utf-8"))
    method = next(e["method"] for e in data if e["template"] == template and e["id"] == element)
    assert rules()[rule_id]["basis"] == method


def test_rules_index_shows_the_basis_of_every_rule():
    index = (RULES_DIR / "README.md").read_text(encoding="utf-8")
    shown = dict(re.findall(r"\]\(([a-z0-9-]+)\.md\) \| ([a-z ]+) \|", index))
    assert shown == {i: {"platform": "platform rule"}.get(r["basis"], r["basis"]) for i, r in rules().items()}


def test_form_rule_shows_a_notice_and_not_an_agreement_to_a_policy():
    text = rule_body("form-policy-link-or-notice")
    assert "соглашаетесь" not in text and "/legal/privacy" in text


def test_rules_top_skips_what_a_page_cannot_show(tmp_path):
    data = select_out(every_rule_requirement(), features=LANDING)
    everything = {r["id"] for r in json_rules(run_real(tmp_path, data, "--json"))}
    top = {r["id"] for r in json_rules(run_real(tmp_path, data, "--top", "50", "--json"))}
    hidden = {"data-stored-in-russia", "consent-log-append-only"}
    assert hidden <= everything and not hidden & top


def test_rules_top_skips_wholly_future_rules():
    module = rules_module()
    ahead, partly = module.QUICK_RULES[:2]
    picked = [{"id": ahead, "marker": ("from", "2027-03-01")}, {"id": partly, "marker": ("partly", "2027-03-01")}]
    assert [r["id"] for r in module.quick(picked, 5)] == [partly]


def test_rules_only_features(tmp_path):
    data = select_out(every_rule_requirement(), features=LANDING)
    ids = {r["id"] for r in json_rules(run_real(tmp_path, data, "--only-features", "analytics.web_counter", "--json"))}
    assert "analytics-after-consent" in ids
    assert not ids & {"consent-separate-checkbox", "owner-details-in-footer"}


def test_rules_json_shape_and_label_text(tmp_path):
    data = select_out(["ru:t-always", "ru:t-future"])
    found = json_rules(run_rules(tmp_path, data, "--json", "--max-lines", "5"))
    assert all(set(r) == {"id", "title", "label", "label_text", "reqs", "how"} for r in found)
    future = next(r for r in found if r["reqs"] == ["ru:t-future"])
    assert future["title"] == "Будущая норма" and future["label"] == "norm"
    assert future["label_text"] == "норма с 2027-03-01"
    markdown = rule_lines(run_rules(tmp_path, data).stdout)
    assert ["- %s — %s, %s; как: %s" % (r["title"], ", ".join(r["reqs"]), r["label_text"], r["how"])
            for r in found] == markdown
    english = json_rules(run_rules(tmp_path, data, "--json", "--lang", "en"))
    assert next(r for r in english if r["reqs"] == ["ru:t-future"])["label_text"] == "norm from 2027-03-01"


def run_stdin(text):
    import subprocess
    return subprocess.run([sys.executable, str(SCRIPTS / "rules.py"), "--select", "-", "--kb", str(FIX_KB), "--rules",
                           str(FIX_RULES), "--today", "2026-10-24", "--version", "0.2.0"],
                          input=text.encode("utf-8"), capture_output=True)


def test_rules_select_from_stdin(tmp_path):
    data = select_out(["ru:t-always", "ru:t-analytics"], features=["analytics.web_counter"])
    piped = run_stdin(json.dumps(data))
    assert piped.returncode == 0, piped.stderr
    assert piped.stdout.decode("utf-8") == run_rules(tmp_path, data).stdout
    for broken in ("{", "", "[]"):
        bad = run_stdin(broken)
        assert bad.returncode == 2 and bad.stderr.strip() and b"Traceback" not in bad.stderr, broken


def test_rules_top_zero_exits_2(tmp_path):
    result = run_rules(tmp_path, select_out(["ru:t-always"]), "--top", "0")
    assert result.returncode == 2 and "--top" in result.stderr and "unrecognized" not in result.stderr


@pytest.mark.parametrize("data", [
    {"applicable": [], "inputs": "x"}, {"applicable": [], "inputs": {"features": "forms.contact"}},
    {"applicable": [], "inputs": {"planned": [5]}}, {"applicable": [], "inputs": {"products": [["site"]]}},
    {"applicable": [{"id": []}]}, {"applicable": [{}]}, {"applicable": ["ru:t-always"]}], ids=repr)
def test_rules_select_with_wrong_inner_types_exits_2(tmp_path, data):
    result = run_rules(tmp_path, data)
    assert result.returncode == 2 and "select.py" in result.stderr and "Traceback" not in result.stderr


def test_rules_select_nested_too_deep_exits_2(tmp_path):
    result = run_stdin("[" * 200000)
    assert result.returncode == 2 and b"Traceback" not in result.stderr


def test_rules_select_without_inputs_still_works(tmp_path):
    result = run_rules(tmp_path, {"applicable": [{"id": "ru:t-always"}], "inputs": None})
    assert result.returncode == 0 and "Политика опубликована" in result.stdout
