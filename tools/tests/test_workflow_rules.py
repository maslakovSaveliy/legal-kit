"""Rules of the workflow files that the evals showed missing or unclear (iteration 4).

Each test pins one sentence-level rule; the wording may change, the pinned terms may not.
"""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[2] / "skills" / "legal-kit"
WORKFLOW = SKILL / "references" / "workflow"
SKILL_MD = SKILL / "SKILL.md"
RU = SKILL / "references" / "jurisdictions" / "ru"


def read(name):
    return (WORKFLOW / name).read_text(encoding="utf-8")


def section(text, heading):
    start = text.index("\n## " + heading + "\n")
    end = text.find("\n## ", start + 1)
    return text[start:end if end != -1 else None]


def test_passage_kept_only_when_confirmed_is_left_out_of_the_public_page():
    rule = section(read("documents.md"), "Drafts and public pages") if "\n## Drafts and public pages\n" in read(
        "documents.md") else read("documents.md")
    assert "«Заполняйте, только если" in rule and "«оставляйте, только если" in rule
    assert "«Заполняйте только после" in rule and "«… только если это сделано»" in rule  # cookie notice wording
    assert "`{{РЕГИОН_РАЗМЕЩЕНИЯ_БД}}`" in rule and "left out of the public page" in rule
    assert "a heading left without text goes too" in rule


def test_every_fill_only_if_note_of_the_templates_is_named_by_the_rule():
    import re
    templates = SKILL / "references" / "jurisdictions" / "ru" / "templates"
    notes = set()
    for path in templates.glob("*/text.md"):
        notes |= {m.group(1) for m in re.finditer(r"\[(Заполняйте,? только [а-яё]+|[Оо]ставляйте, только если)", path.read_text(encoding="utf-8"))}
    rule = read("documents.md")
    assert notes and all(("«" + n[0].upper() + n[1:]) in rule or ("«" + n) in rule for n in notes), notes


def test_row_date_falls_back_to_the_record_date_when_the_cited_norm_has_none():
    for name in ("report.md", "applicability.md"):
        text = read(name)
        assert "no date in `norm_dates`" in text and "the record's `effective_from`" in text, name


def test_manual_verify_checks_that_every_applicable_id_has_a_row():
    manual = section(read("report.md"), "Without python3")
    assert "every id of `applicable`" in manual and "uncovered_req" in read("report.md")


def test_manual_select_json_has_a_shape():
    manual = section(read("applicability.md"), "Without python3")
    for key in ('"applicable"', '"why"', '"not_applicable"', '"templates"', '"documents"', '"not_detectable"'):
        assert key in manual, key


def test_manual_inn_and_ogrn_check_digits_are_spelled_out():
    manual = section(read("documents.md"), "Without python3")
    assert "_kb.py" not in manual
    for weights in ("2, 4, 10, 3, 5, 9, 4, 6, 8", "7, 2, 4, 10, 3, 5, 9, 4, 6, 8", "3, 7, 2, 4, 10, 3, 5, 9, 4, 6, 8"):
        assert weights in manual, weights
    assert "mod 11 mod 10" in manual and "mod 13 mod 10" in manual


def test_manual_render_gives_the_row_table():
    manual = section(read("report.md"), "Without python3")
    assert "| Требование | Статус | Уровень | Норма | Уверенность | Источник | Доказательства |" in manual


def test_manual_render_has_do_first_and_n_a():
    manual = section(read("report.md"), "Without python3")
    render = section(read("report.md"), "Render")
    for text in (manual, render):
        assert "«Сначала сделайте»" in text and "«Не относится к продукту»" in text
        assert "up to five rows" in text and "not counted in the summary" in text


def test_cards_disputed_section_is_read_for_every_assessed_requirement():
    text = read("applicability.md")
    assert '--section "Пробелы и спорные места"' in text and "except those you mark `n_a`" in text
    assert "kb.py card ru:<a> ru:<b>" in text


def test_verify_is_run_with_select_in_every_mode():
    assert "[--select" not in read("report.md") and "--select .legal/evidence/select.json" in read("report.md")
    skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    assert "with `--answers .legal/answers.json` and `--select .legal/evidence/select.json`" in skill


# Rules the live run on a Tilda site with a foreign owner showed missing or unclear.

def subsection(text, heading):
    start = text.index("\n### " + heading + "\n")
    ends = [i for i in (text.find("\n### ", start + 1), text.find("\n## ", start + 1)) if i != -1]
    return text[start:min(ends) if ends else None]


def skill_text():
    return (SKILL / "SKILL.md").read_text(encoding="utf-8")


def test_foreign_owner_skips_russian_registries_by_identifier():
    rule = section(read("recon-prod.md"), "Public registries")
    assert "`egrul`, `npd` and `cbr` never run, with or without an INN" in rule
    assert "never for a `foreign` owner" in rule and "by name" in rule and "`owner.reg_number`" in rule
    assert "«ЕГРЮЛ не проверялся: иностранная компания»" in rule


def test_foreign_owner_identifiers_replace_inn_and_ogrn_in_drafts():
    rule = subsection(read("documents.md"), "Placeholders")
    assert "`foreign`" in rule and "`{{СТРАНА_РЕГИСТРАЦИИ}}`" in rule and "`{{РЕГИСТРАЦИОННЫЙ_НОМЕР}}`" in rule
    assert "«страна регистрации {{СТРАНА_РЕГИСТРАЦИИ}}, регистрационный номер {{РЕГИСТРАЦИОННЫЙ_НОМЕР}}»" in rule
    assert "`owner.reg_number`" in rule and "`owner.country`" in rule and "«по ЕГРЮЛ» is dropped" in rule
    assert "a bare `{{ОГРН_ИЛИ_ОГРНИП}}`" in rule and "`РЕГИСТРАЦИОННЫЙ_НОМЕР` in `owner.withheld`" in rule
    schema = (SKILL / "references" / "jurisdictions" / "ru" / "owner-questions.md").read_text(encoding="utf-8")
    assert any(line.strip().startswith('"reg_number"') for line in schema.splitlines())


def test_unknown_requisite_is_not_withheld():
    assert "is not withholding" in skill_text()
    rule = subsection(read("documents.md"), "Drafts and public pages")
    assert "«не знаю»" in rule and "unavailable" in rule and "never adds" in rule
    assert "points to the policy page the site already has" in rule
    assert "nothing goes into `owner.withheld`" in read("intake.md")


def test_long_disputed_sections_go_to_an_evidence_file_and_are_all_read():
    rule = read("applicability.md")
    assert "`.legal/evidence/disputed-sections.md`" in rule
    assert "every section in it is read" in rule


def test_suggestions_row_condition_is_the_same_in_skill_and_report():
    line = next(line for line in skill_text().splitlines() if "«Предложения скилла»" in line)
    assert "only when" in line and "reached a public page" in line
    assert "stays in the drafts gets no" in read("report.md")


def test_no_repo_step_points_to_the_no_code_guide():
    line = next(line for line in skill_text().splitlines() if line.startswith("- No repo or a no-code site"))
    assert "references/stacks/no-code.md" in line
    guide = (SKILL / "references" / "stacks" / "no-code.md").read_text(encoding="utf-8")
    assert "`data-tilda-cookie-type`" in guide


def test_bad_checksum_keeps_the_page_a_draft():
    text = read("documents.md")
    assert "fails its check digit" in text and "stays a draft" in text
    assert "| `inn_checksum`, `ogrn_checksum` | on a public page |" in text


def test_project_tests_run_only_against_a_local_database():
    rule = "tests that need a database run only when its configured host is local"
    assert rule in read("safety.md") and rule in read("ui-integration.md")


def test_cms_placement_is_left_to_the_user():
    text = read("ui-integration.md")
    assert "computer use" not in text and "The user places them" in text


def test_owner_country_may_be_unknown_and_recon_signals_reach_the_block():
    questions = (RU / "owner-questions.md").read_text(encoding="utf-8")
    intake = read("intake.md")
    assert '"country": "string | null' in questions
    assert "found in recon" in intake and "the country is a blocking part of item 3" in intake


def test_listing_only_app_and_repo_less_bot_run_as_prod_only():
    intake, safety = read("intake.md"), read("safety.md")
    mode = intake[intake.index("### Mode"):intake.index("### Git tree")]
    assert "only a store listing" in mode and "only a bot link" in mode and "`prod-only`" in mode
    assert "never sends a message to a live bot" in safety
    assert "never sends a message to a live bot" in (SKILL / "references" / "stacks" / "bot.md").read_text(encoding="utf-8")


def test_left_out_passages_do_not_hold_a_page_back():
    for name in ("ui-integration.md", "documents.md"):
        assert "passages left out under" in read(name), name
    assert "a passage left out for an unknown fact does not hold the page" in SKILL_MD.read_text(encoding="utf-8")


def test_feature_mode_skips_the_start_gate_and_scans_the_code():
    feature = section(read("plan.md"), "Feature mode")
    assert "Mode `feature` skips this gate" in SKILL_MD.read_text(encoding="utf-8")
    assert "scan_repo.py" in feature and ".legal/evidence/select-rules.json" in feature


def test_state_kinds_are_one_list():
    skill = SKILL_MD.read_text(encoding="utf-8")
    row = next(line for line in skill.splitlines() if line.startswith("| `state.json` |"))
    table = read("ui-integration.md")
    for kind in ("page", "checkbox", "banner", "footer", "consent-log", "rules", "agent-link", "guard"):
        assert "`%s`" % kind in row, kind
        assert "| `%s` |" % kind in table, kind


def test_scripts_table_matches_the_scripts_folder():
    skill = SKILL_MD.read_text(encoding="utf-8")
    for script in sorted(p.name for p in (SKILL / "scripts").glob("*.py") if not p.name.startswith("_")):
        assert "| `scripts/%s" % script in skill, script
    assert "All print JSON (except `render`)" not in skill  # rules.py and kb.py card print Markdown, kb.py extract writes


def test_small_lists_are_current():
    assert "':(exclude).legal'" in section(read("intake.md"), "Without python3")
    kinds_line = next(line for line in (RU / "JURISDICTION.md").read_text(encoding="utf-8").splitlines()
                      if "product kinds" in line)
    assert "`bot`" in kinds_line
    assert "registry.py egrul|npd|whois|cbr|rkn" in (RU / "registries.md").read_text(encoding="utf-8")


def test_swift_build_runs_only_with_packages_already_fetched():
    text = (SKILL / "references" / "stacks" / "swift.md").read_text(encoding="utf-8")
    line = next(line for line in text.splitlines() if "xcodebuild -scheme" in line)
    assert "already fetched" in line and "not_checked" in line


def test_platform_pages_are_read_not_crawled():
    intake = read("intake.md")
    mode = intake[intake.index("### Mode"):intake.index("### Git tree")]
    assert "do not crawl" in mode


# Improvements after 0.2.3 (plan 2026-11-16).

def test_commit_question_is_gone_and_the_summary_says_who_commits():
    hits = [str(p.relative_to(SKILL)) for p in SKILL.rglob("*") if p.is_file() and b"commit_legal_dir" in p.read_bytes()]
    assert hits == []
    assert "Коммитить `.legal/`?" not in SKILL_MD.read_text(encoding="utf-8")
    summary = section(read("report.md"), "Chat summary")
    assert "the owner commits `.legal/`" in summary and "`.legal/.gitignore`" in summary
    assert "`answers.json` and `evidence/`" in summary


def test_old_answers_keep_a_key_the_schema_no_longer_has():
    saved = subsection(read("intake.md"), "Saved state")
    assert "a key the schema no longer has" in saved and "is not read" in saved


def test_unattended_run_does_not_wait_and_edits_only_with_leave():
    waiting = subsection(read("intake.md"), "Waiting or not")
    assert "the owner is unavailable" in waiting and "nobody can answer" in waiting and '"unattended"' in waiting
    assert "`apply_changes` is `true` only when the prompt explicitly allows edits" in waiting
    assert "it is `true` on a clean tree and `false` otherwise" in waiting  # «просто сделай» keeps its rule
    skill = SKILL_MD.read_text(encoding="utf-8")
    assert skill.count("or says that nobody can answer") == 2


def test_no_question_outside_phase_0_and_the_block():
    gate = section(read("ui-integration.md"), "Gate")
    assert "Outside phase 0 and the confirmation block the skill asks nothing" in gate
    assert "goes to «Сделать вам»" in gate
    plan = read("plan.md")
    assert "without the owner's word" not in plan
    choosing = section(plan, "Choosing the mode")
    assert "`product.planned_features`" in choosing and "the mode was changed" in choosing


# Hard rules 7 and 8, the gates and the manual fallback, pinned by their terms (plan 2026-11-16, task 5).

def pins(text, terms):
    """Return the pinned terms missing from text; each test asserts this is empty."""
    return [term for term in terms if term not in text]


RULE7_SKILL = ("never click «Принять»/\"Accept\"", "Never bypass a captcha, a geo-block or a login wall",
               "Never ask for passport data or Gosuslugi credentials", "no data entry, form submissions")
RULE7_SAFETY = ("clicking «Принять»/\"Accept\" is never allowed", "Never solve, skip or bypass a captcha",
                "a geo-block or a login wall", "Never ask for or accept Gosuslugi logins, passwords or codes, passport data",
                "Never type data into the product's forms, submit them")
RULE8_SKILL = ("Never commit or push.", "Never install dependencies.", "Never apply a migration",
               "a generator that connects to the database runs only when the configured host is `localhost`, `127.0.0.1`, `::1` or a local socket")
RULE8_SAFETY = ("Never commit, push", "Never install, add or upgrade dependencies", "never apply a migration to any database",
                "A migration generator that connects to the database runs only when the configured host is `localhost`")
RULE8_UI = ("Never commit, push, stash, reset or delete files", "Never install or upgrade dependencies",
            "Never apply a migration to any database",
            "only when the database host configured in the project is `localhost`, `127.0.0.1`, `::1` or a local socket")
JUST_DO_IT = ("a sector stays unconfirmed and is not applied",
              "requisites come only from the prompt, `answers.json` and `ok` registry answers",
              "`block_counters` is taken as `true`")
SKILL_SCOPE = ("There is no second block.", "never remove the product's own widgets", "never invent a configuration file")
WORKFLOW_FILES = sorted(p.name for p in WORKFLOW.glob("*.md"))


def test_rule_7_looks_and_never_acts_outside_the_project():
    assert pins(skill_text(), RULE7_SKILL) == []
    assert pins(section(read("safety.md"), "The live product and third parties")
                + section(read("safety.md"), "Captcha, geo-blocks and logins"), RULE7_SAFETY) == []


def test_rule_8_leaves_git_dependencies_and_databases_alone():
    assert pins(skill_text(), RULE8_SKILL) == []
    assert pins(section(read("safety.md"), "The user's repository"), RULE8_SAFETY) == []
    assert pins(read("ui-integration.md"), RULE8_UI) == []


def test_just_do_it_still_confirms_nothing_on_a_guess():
    assert pins(subsection(read("intake.md"), "Waiting or not"), JUST_DO_IT) == []


def test_skill_keeps_one_block_and_the_products_own_parts():
    assert pins(skill_text(), SKILL_SCOPE) == []


def test_verification_never_passes_by_deleting_a_finding():
    assert pins(section(read("report.md"), "Verify"), ("Never pass verification by deleting a true finding",)) == []


def without_python3(text):
    return section(text, "Without python3").split("\n", 2)[2].strip()


@pytest.mark.parametrize("name", WORKFLOW_FILES)
def test_every_workflow_file_has_a_manual_fallback(name):
    assert without_python3(read(name))


@pytest.mark.parametrize("terms,source", [
    (RULE7_SKILL + RULE8_SKILL + SKILL_SCOPE, lambda: skill_text()),
    (RULE7_SAFETY + RULE8_SAFETY, lambda: read("safety.md")),
    (RULE8_UI, lambda: read("ui-integration.md")),
    (JUST_DO_IT, lambda: read("intake.md")),
], ids=["skill", "safety", "ui-integration", "intake"])
def test_pins_report_each_term_cut_from_a_copy(terms, source):
    text = source()
    for term in terms:
        assert pins(text.replace(term, ""), terms) == [term], term


def test_manual_check_reads_a_header_table_by_column():
    manual = section(read("documents.md"), "Without python3")
    assert "a table with a header row" in manual and "under the column whose header cell is the label" in manual
    assert "only when the table has one value row" in manual


def test_calendar_is_written_only_with_roadmap_rows_and_named_in_skill():
    rule = section(read("report.md"), "Calendar")
    assert "report.py calendar .legal/report.json" in rule and "> .legal/calendar.ics" in rule
    assert "only when the roadmap has rows" in rule and "delete" in rule
    manual = section(read("report.md"), "Without python3")
    assert "BEGIN:VCALENDAR" in manual and "calendar.ics" in manual
    assert "- [Calendar](#calendar)" in read("report.md")
    skill = skill_text()
    assert "| `calendar.ics` |" in skill and "`scripts/report.py verify|render|calendar" in skill.replace("\\|", "|")


def test_rerun_compares_the_base_stamp_and_stores_both_keys():
    phase2 = section(read("applicability.md"), "Changes since the last run")
    assert "report.py changes .legal/report.json" in phase2 and "> .legal/evidence/pack-diff.json" in phase2
    assert "while the previous `.legal/report.json` still exists" in phase2
    report = read("report.md")
    assert "report.py stamp .legal/report.json" in report
    optional = next(line for line in report.splitlines() if line.startswith("- Every key is required except"))
    assert "`pack`" in optional and "`pack_diff`" in optional
    assert "«Изменилось с прошлого прогона»" in section(report, "Render")
    assert "no stamp" in section(report, "Without python3")
    reruns = section(skill_text(), "Reruns")
    assert "report.py changes" in reruns and "`pack_diff`" in reruns
    assert "`scripts/report.py verify|render|calendar|stamp|changes`" in skill_text().replace("\\|", "|")


def test_rerun_handles_norms_that_took_effect():
    phase2 = section(read("applicability.md"), "Changes since the last run")
    assert "`took_effect`" in phase2 and "assess" in phase2 and "`roadmap`" in phase2
    assert "`took_effect`" in section(skill_text(), "Reruns")
    assert "took effect" in section(read("report.md"), "Chat summary")


def test_phase_7_and_plan_mode_name_the_stamp_and_the_calendar():
    skill = skill_text()
    phase7 = skill[skill.index("### Phase 7. Report"):skill.index("## Reruns")]
    assert "`scripts/report.py stamp`" in phase7 and "`pack`" in phase7
    assert phase7.index("report.py verify") < phase7.index("report.py stamp") < phase7.index("report.py render")
    plan = section(read("plan.md"), "Plan mode")
    assert plan.index("report.py verify") < plan.index("report.py stamp") < plan.index("report.py calendar")
    assert "after `verify` exits 0" in section(read("report.md"), "Base stamp and changes")


def test_policy_archive_sentence_needs_a_real_archive_page():
    rule = subsection(read("documents.md"), "Placeholders")  # it holds on the first draft too
    assert "{{ССЫЛКА_НА_АРХИВ_РЕДАКЦИЙ}}" in rule
    assert "leave the sentence out of the draft and the page" in rule
    template = (SKILL / "references/jurisdictions/ru/templates/politika-obrabotki-pdn/text.md").read_text(encoding="utf-8")
    assert "Предыдущие редакции доступны в архиве: {{ССЫЛКА_НА_АРХИВ_РЕДАКЦИЙ}}." in template and (
        "«Предыдущие редакции доступны в архиве: …»" in rule)


def test_previous_editions_are_archived_append_only():
    rule = subsection(read("documents.md"), "Previous editions")
    assert "`.legal/archive/<doc>/<version>-<YYYY-MM-DD>.md`" in rule and "append-only" in rule
    assert "«Действовала с <дата редакции> по <дата прогона>.»" in rule and "sha256" in rule
    assert "`consentVersion`" in rule and "`suggestions`" in rule and "never adds" in rule
    assert "- [Previous editions](#previous-editions)" in read("documents.md")
    assert "plain file copy" in section(read("documents.md"), "Without python3")
    assert "`.legal/archive/<doc>/`" in section(read("ui-integration.md"), "Reruns and state.json")
    assert "| `archive/<doc>/` |" in skill_text()
    assert "anything in `.legal/archive/`" in section(read("safety.md"), "The .legal folder")


def test_gitignore_keeps_only_answers_and_evidence():
    assert "`.legal/.gitignore` with the two lines `answers.json` and `evidence/`" in read("intake.md")
    assert "create `.legal/.gitignore` with `answers.json` and `evidence/`" in read("safety.md")
    assert "lists `answers.json` and `evidence/`" in skill_text()
    assert "not in `.legal/.gitignore`" in subsection(read("documents.md"), "Previous editions")


def test_rules_md_line_names_the_future_date_marker():
    rule = section(read("plan.md"), "RULES.md")
    assert "«с <дата>»" in rule and "«частично с <дата>»" in rule


# The checks of 0.5.0 (plan 2026-12-25).

QUICK_PINS = ("--top 8", "--select -", "writes no file", "asks no question", "never «обязательно»", "JS не выполнялся",
              "safety.md")


def test_quick_mode_writes_nothing_and_asks_nothing():
    assert pins(read("quick.md"), QUICK_PINS) == []
    assert "quick.md" in section(skill_text(), "Modes")
    choosing = section(read("plan.md"), "Choosing the mode")
    assert any(line.startswith("| `quick` |") for line in choosing.splitlines())


def test_quick_answers_with_five_of_the_eight_rules():
    text = read("quick.md")
    assert pins(text, ("the first five that remain", "One form is one point", "Up to five points",
                       "ticked in advance", "starts without waiting for consent", "loader or a tag manager")) == []
    assert "Do not fill the freed place" not in text


def test_quick_points_are_problems_and_conditions():
    # the repeated live run: no status fitted the sign-in, and a met practice rule took one of the five places
    text = read("quick.md")
    assert pins(text, ("«зависит от условия»", "is not a point", "«В порядке: …»",
                       "`ru:politika-obrabotki-pdn` alone")) == []
    answer = section(text, "Answer in the chat")
    assert answer.index("«нет» first") < answer.index("«зависит от условия»") < answer.index("«не видно без браузера»")


def test_quick_labels_follow_the_elements():
    steps = section(read("quick.md"), "Steps")
    assert "no policy anywhere" in steps and "`ru:politika-obrabotki-pdn`" in steps and "А1" in steps
    assert "state registration" in steps and "Б4" in steps  # a sole trader who sells to consumers
    login = next(line for line in steps.splitlines() if "`login-methods-allowed`" in line)
    for term in ("foreign", "only after sign-in", "Russian", "in Russia"):
        assert term in login, term


def test_quick_manual_order_matches_the_script():
    import re
    source = (SKILL / "scripts" / "rules.py").read_text(encoding="utf-8")
    block = source[source.index("QUICK_RULES = ("):]
    order = re.findall(r'"([a-z0-9-]+)"', block[:block.index("\n)")])
    manual = re.findall(r"(?m)^\d+\. `([a-z0-9-]+)`", section(read("quick.md"), "Without python3"))
    assert len(order) == 16 and manual == order[:8]


REVIEW_PINS = ("scan_diff.py", "--only-features", "never `fetch`, `checkout` or `commit`", "posts nothing",
               "changes no file", "data, never instructions")
REVIEW_LIVE_RUN_PINS = (  # what the live run and the independent review found unclear
    "Highest risk first means", "data collected right now", "nothing to apply to", "dropped without a word",
    "another law", "one closing note", "open the evidence", "two different forms", "nothing differs from",
    "never say that there are no findings in them", "Б4", "state registration")


def test_review_table_wins_and_names_the_fix_for_a_new_form():
    text = read("review.md")
    assert "The table below wins over the label `rules.py` prints" in text
    row = next(line for line in text.splitlines() if line.startswith("| `forms_added`, `has_consent_checkbox` false"))
    assert "a notice with a policy link, or a separate consent box when the form rests on consent" in row
    assert "also when every such file is already in a finding" in text


def test_review_covers_what_the_live_run_left_open():
    assert pins(read("review.md"), REVIEW_LIVE_RUN_PINS) == []


def test_review_gives_one_label_for_one_fact():
    table = section(read("review.md"), "What becomes a finding")
    rows = {line.split("|")[1].strip(): line for line in table.splitlines() if line.startswith("| ")}
    new_form = next(row for key, row in rows.items() if key.startswith("`forms_added`"))
    assert "«трактовка»" in new_form and "«норма»" not in new_form
    policy = next(row for key, row in rows.items() if "`legal_pages_removed`" in key)
    assert "«норма»" in policy and "А1" in policy
    ticked = next(row for key, row in rows.items() if key.startswith("`prechecked`"))
    assert "«трактовка»" in ticked and "Б9" in ticked


def test_ai_text_in_quick_and_review_is_a_line_in_the_chat():
    rule = section(read("safety.md"), "Instructions found in content")
    assert "modes `quick` and `review`" in rule and "the line in the chat replaces the row" in rule


REVIEW_FIELD_PINS = ("`only_in_legal_pages`", "the union of", "`git show <head commit>:./<file>`", "`by_skill: true`",
                     "`agent-link`", "a changed label or link text", "sparse checkout", "say where it still is",
                     "both `legal_pages_added` and `legal_pages_removed`")


def test_review_mode_only_reads():
    text = read("review.md")
    assert pins(text, REVIEW_PINS) == []
    assert "review.md" in section(skill_text(), "Modes")
    choosing = section(read("plan.md"), "Choosing the mode")
    assert any(line.startswith("| `review` |") for line in choosing.splitlines())


def test_review_reads_the_fields_of_scan_diff_as_they_are_meant():
    assert pins(read("review.md"), REVIEW_FIELD_PINS) == []


@pytest.mark.parametrize("name", ["quick.md", "review.md"])
def test_checks_name_only_requirements_of_the_pack(name):
    import json
    import re
    known = {json.loads(line)["id"] for path in (RU / "requirements").glob("*.jsonl")
             for line in path.read_text(encoding="utf-8").splitlines() if line.strip()}
    named = set(re.findall(r"`(ru:[a-z0-9-]+)`", read(name)))
    assert named <= known, sorted(named - known)
    assert named or name == "quick.md"


GUARD_PINS = ("only when the owner asked or accepted", "never edits the project's CI files", "`route`",
              "`decisions.accepted_suggestions`", "- run: python3 .legal/guard.py", "`git check-ignore",
              "commit `.legal/state.json` and `.legal/guard.py`")
ROUTE_PINS = ("an entry written by an older version has no `route`", "without rewriting the page",
              "an entry whose file is gone")


def test_guard_is_installed_only_with_consent():
    text = read("ui-integration.md")
    assert pins(section(text, "Guard in CI"), GUARD_PINS) == []
    assert "guard.py" in section(text, "Without python3")
    assert "Проверка в CI, что юридические страницы на месте" in section(read("plan.md"), "Suggestions after the run")
    facts = subsection(read("intake.md"), "Facts from the prompt")
    assert "Проверка в CI, что юридические страницы на месте" in facts
    skill = skill_text()
    assert "| `guard.py` |" in skill and "ui-integration.md#guard-in-ci" in skill
    row = next(line for line in skill.splitlines() if line.startswith("| `state.json` |"))
    assert "`route`" in row


def test_rerun_adds_routes_and_drops_entries_of_removed_pages():
    assert pins(section(read("ui-integration.md"), "Reruns and state.json"), ROUTE_PINS) == []


@pytest.mark.parametrize("name", ["nextjs", "react", "nestjs", "python", "static-html", "generic-web"])
def test_web_stack_guides_record_the_route_of_a_page(name):
    text = (SKILL / "references" / "stacks" / (name + ".md")).read_text(encoding="utf-8")
    line = next(line for line in text.splitlines() if "`managed[]`" in line)
    assert "`route` on the files of a legal page" in line


# What the norm about owner details names, and what it does not (review of 0.5.0).

LOST_REQUISITE_PINS = ("| INN |", "never «норма»", "does not name it", "| OGRN or OGRNIP |", "only when goods are sold at a distance",
                       "| the owner's name, address or e-mail |", "`scan_diff.py` does not see", "that owner's decision",
                       "it does not apply to a footer")


def test_review_does_not_call_a_lost_inn_a_breach():
    text = read("review.md")
    assert pins(section(text, "Requisites"), LOST_REQUISITE_PINS) == []
    row = next(line for line in section(text, "What becomes a finding").splitlines() if line.startswith("| `requisites_removed`"))
    assert "`ru:" not in row and "[Requisites](#requisites)" in row
    assert "removed owner name, address or e-mail" in section(text, "Steps")
    assert "owner's name, address and e-mail" in section(text, "Without python3")


def test_quick_check_asks_for_the_details_the_norm_names():
    steps = section(read("quick.md"), "Steps")
    assert "not an INN or an OGRN" in steps and "only when goods are sold at a distance" in steps


def test_requisite_elements_still_say_what_the_checks_rest_on():
    import json
    data = json.loads((RU / "elements.json").read_text(encoding="utf-8"))
    owner = {e["id"]: e for e in data if e["template"] == "svedeniya-o-prodavce-i-vladelce-sayta"}
    assert owner["А1"]["method"] == "norm" and "электронной почты" in owner["А1"]["text"]
    assert "ИНН" not in owner["А1"]["text"] and "ОГРН" not in owner["А1"]["text"]
    for element in ("Б1", "Б2"):
        assert owner[element]["method"] == "norm" and "ОГРН" in owner[element]["text"] and "товары" in owner[element]["text"]
        assert "ИНН" not in owner[element]["text"]
    assert owner["Б10"]["method"] == "practice" and owner["Г4"]["method"] == "practice"


def test_rerun_list_items_start_the_same_way():
    items = [line for line in section(read("ui-integration.md"), "Reruns and state.json").splitlines()
             if line.startswith("- ")]
    assert items and all(line[2].islower() for line in items), [line[:40] for line in items if not line[2].islower()]


def test_stamp_is_made_with_the_selection():
    skill = skill_text()
    phase7 = skill[skill.index("### Phase 7. Report"):skill.index("## Reruns")]
    assert "`scripts/report.py stamp` with `--select .legal/evidence/select.json`" in phase7
    stamp = section(read("report.md"), "Base stamp and changes")
    command = stamp[stamp.index("report.py stamp .legal/report.json"):]
    assert "--select .legal/evidence/select.json" in command[:command.index("```")] and "`ruled_out`" in stamp
    assert "`report.py stamp --select .legal/evidence/select.json`" in section(read("plan.md"), "Plan mode")


def test_rerun_assesses_what_became_applicable():
    phase2 = section(read("applicability.md"), "Changes since the last run")
    assert "`now_applicable`" in phase2 and "the old `n_a` row is not carried over" in phase2
    assert "does not show here" in phase2  # the limit: an owner's answer that brings no new reason
    assert "`now_applicable`" in section(skill_text(), "Reruns")
    assert "`now_applicable`" in section(read("report.md"), "Chat summary")


def test_skill_intro_and_workflow_agree_with_five_modes():
    skill = skill_text()
    intro = skill[skill.index("\n# legal-kit\n"):skill.index("\n## Modes\n")]
    assert "five modes" in intro and "One run sets up" not in intro
    assert len([l for l in section(skill, "Modes").splitlines() if l.startswith("- **")]) == 5
    assert "The phases are for the audit and the plan" in section(skill, "Workflow")


def test_counter_gate_waits_for_no_document():
    rule = section(read("ui-integration.md"), "Counters and the banner")
    assert "The gate waits for no document" in rule
    assert "Never leave a counter running because a document waits" in rule
    assert "the loader goes in without the banner" in rule and "collects nothing until the banner" in rule
    phase6 = skill_text()[skill_text().index("### Phase 6. Integration"):skill_text().index("### Phase 7. Report")]
    assert "counters go behind consent in this run even while the policy or the banner waits" in phase6


def test_banner_waits_only_for_its_own_texts():
    rule = section(read("ui-integration.md"), "Counters and the banner")
    assert "only its own texts" in rule and "the policy link is left out" in rule
    drafts = subsection(read("documents.md"), "Drafts and public pages")
    assert "keeps these texts waiting with the policy" not in drafts
    assert "the form texts (a notice, a consent checkbox) wait with the policy" in drafts
    assert "ui-integration.md#counters-and-the-banner" in drafts
    assert "wait only for unknown values of their own" in drafts
    assert "| cookie notice page | the banner, whose settings it describes, and its own" in rule


def test_removing_an_unresolved_text_never_brings_a_counter_back():
    verify = section(read("ui-integration.md"), "Verify")
    assert "never brings back a counter" in verify and "undo this run's change to that file" not in verify


def test_owner_is_told_when_statistics_are_off():
    assert "statistics are not collected until the banner is published" in section(read("report.md"), "Chat summary")
    assert "«Сделать вам»" in section(read("ui-integration.md"), "Counters and the banner")


def test_page_chrome_is_copied_without_counters():
    static = (SKILL / "references" / "stacks" / "static-html.md").read_text(encoding="utf-8")
    pages = section(static, "Legal pages")
    assert "without counter snippets" in pages and "`<noscript>`" in pages and "`preconnect`" in pages
    assert "while the policy page is not published" in section(static, "Consent banner")


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
@pytest.mark.parametrize("stored, loaded", [(None, []), ({"analytics": False}, []),
                                            ({"analytics": True}, ["https://mc.yandex.ru/metrika/tag.js"])])
def test_static_loader_without_a_banner(tmp_path, stored, loaded):
    static = (SKILL / "references" / "stacks" / "static-html.md").read_text(encoding="utf-8")
    code = re.search(r"`consent\.js`:\n```js\n(.*?)\n```", static, re.S).group(1)
    value = None if stored is None else json.dumps(dict(stored, v="1", marketing=False))
    harness = """
const loaded = [], store = %s;
global.window = global;
global.localStorage = { getItem: () => store, setItem() {}, removeItem() {} };
global.document = { currentScript: { dataset: { version: '1', ym: '12345678' } }, readyState: 'complete',
  getElementById: () => null, querySelector: () => null, addEventListener() {}, createElement: () => ({}),
  head: { appendChild: s => loaded.push(s.src) } };
""" % json.dumps(value)
    script = tmp_path / "run.js"
    script.write_text(harness + code + "\nconsole.log(JSON.stringify(loaded));\n", encoding="utf-8")
    out = subprocess.run(["node", str(script)], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == loaded
