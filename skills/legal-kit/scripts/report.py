#!/usr/bin/env python3
"""Verify and render .legal/report.json. Python 3.9+, standard library only.

    report.py verify R --kb K [--sources S] [--answers A] [--today D]
    report.py render R [--kb K] [--lang ru|en]
    report.py calendar R [--kb K]
    report.py stamp R [--kb K] [--select S]
    report.py changes OLD [--kb K] --select S

Report shape: {"version": 1, "generated": "...", "lang": "ru|en", "product": {...},
"mode": "repo+prod|prod-only|repo-only|plan", "rows": [...], "registries": [{name, status, url, note}],
"not_checked": [...], "owner_checklist": [...] (optional)}. All keys but lang and owner_checklist are
required. A row has req, title, status, evidence, norm, level, confidence,
effective_from, source, sources, bucket, element ("<template>:<id>" or null) and basis. Evidence is a list
of {file, line} or {url}, each with an optional string "note" (for example «до правок» for a baseline line).

verify prints a JSON list of issues ({row, req, rule, message}; sources.json problems carry
"source" instead of "row", top-level problems have "row": null and a "key") and exits 1 when it is not
empty. Rules: missing_field, bad_enum, bad_type, unknown_req, unknown_element, element_req_mismatch,
mandatory_unsupported, conditional_unsupported, level_basis_mismatch, platform_level, source_required,
source_not_allowlisted, missing_evidence, future_not_roadmap, effective_from_unknown, sectoral_unconfirmed,
uncovered_req.
With --answers (.legal/answers.json) a mandatory or conditional row of a sectoral requirement (status not n_a)
needs a sector group in business.sectors whose feature-map.json entry lists that requirement; without the flag
the rule is off. With --select (.legal/evidence/select.json) every applicable id needs a row (uncovered_req)
and the {"select": …} evidence of planned rows must be one of select.py's reasons (planned_evidence).
render prints Markdown (sections by bucket, rows grouped by requirement direction).
calendar prints an iCalendar file (RFC 5545) with one all-day event per roadmap requirement and date: the row's
effective_from, or with a null one the requirement's dates after "generated"; nothing when there is no event.
stamp prints {"base_date", "hashes": {req: hash}} for the rows' requirements (stored as the report's "pack");
with --select it adds "ruled_out": {req: reasons}, the select.json reasons of every requirement whose rows are all n_a
([] when it was not selected);
changes compares the "pack" of the previous report with the pack and select.json and prints
{"base_from", "base_to", "new", "changed", "removed_from_base", "no_longer_selected", "took_effect"}, or
{"no_baseline": true} when the previous report has no stamp (stored as the new report's "pack_diff");
"took_effect" lists requirements with a date after the previous report's "generated" and not after select.json's
"inputs.today" (left out when "generated" is not a date). "now_applicable" lists requirements of "ruled_out" that are
selected now for a reason they did not have then (left out when the stamp has no "ruled_out").

Reads the jurisdiction pack (requirements/*.jsonl, elements.json, BASE.md). Exit codes: 0 ok, 1 verify
found issues, 2 bad input.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import _kb  # noqa: E402  (must come first: it protects the stdlib `select` module)

import argparse  # noqa: E402
import hashlib  # noqa: E402
import re  # noqa: E402
from datetime import date, timedelta  # noqa: E402

ENUMS = {
    "status": ("present", "missing", "partial", "not_visible", "n_a", "planned"),
    "level": ("mandatory", "conditional", "recommended", "interpretation"),
    "confidence": ("high", "medium", "low"),
    "source": ("base", "official_runtime", "market", "platform"),
    "bucket": ("done", "owner", "disputed", "roadmap", "plan"),
    "basis": ("norm", "practice", "interpretation", "inference", "platform"),
}
REQUIRED = ("req", "title", "status", "level", "confidence", "source", "bucket", "basis")
NEEDS_EVIDENCE = ("present", "missing", "partial")
MANDATORY_SOURCES = ("base", "official_runtime")
MANDATORY_KINDS = ("law", "bylaw")
SOURCE_KINDS = ("official", "market", "platform")


# --------------------------------------------------------------------------
# verify
# --------------------------------------------------------------------------

TOP_REQUIRED = ("version", "generated", "product", "mode", "rows", "registries", "not_checked")
MODES = ("repo+prod", "prod-only", "repo-only", "plan")
TOPICS = ("pages", "consent", "gating", "payments", "requisites", "other")
EFFORTS = ("small", "work")
MAX_SUGGESTIONS = 7
LANGS = ("ru", "en")
REGISTRY_STATUSES = ("ok", "not_found", "manual", "error")
OBLIGATION_LEVELS = ("mandatory", "conditional")
SOFT_LEVELS = ("recommended", "interpretation")
ELEMENT_STATUS_FOR = {"mandatory": ("обязательно",), "conditional": ("обязательно", "при условии")}


def load_report(path):
    data = _kb.load_json(path)
    if not isinstance(data, dict) or not isinstance(data.get("rows"), list):
        raise _kb.KbError("%s must be an object with a \"rows\" list" % path)
    return data


def load_select(path):
    data = _kb.load_json(path)
    if not isinstance(data, dict) or not isinstance(data.get("applicable"), list):
        raise _kb.KbError("%s: no applicable list (select.py output expected)" % path)
    return data


def valid_evidence(item, keys=("file", "url")):
    return isinstance(item, dict) and any(isinstance(item.get(key), str) and item[key] for key in keys)


def catalog_ids():
    try:
        return {f.id for f in _kb.load_catalog(_kb.DEFAULT_CATALOG).features}
    except _kb.KbError:
        return set()


def is_str_list(value):
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def verify_top(report):
    """Issues about the top-level keys (row is None)."""
    issues = []

    def issue(rule, message, key):
        issues.append({"row": None, "req": None, "rule": rule, "key": key, "message": message})

    for key in TOP_REQUIRED:
        if key not in report:
            issue("missing_field", "report has no %r" % key, key)
    if "version" in report and not (type(report["version"]) is int and report["version"] == 1):
        issue("bad_enum", "version must be the integer 1, got %r" % (report["version"],), "version")
    if "generated" in report and not isinstance(report["generated"], str):
        issue("bad_type", "generated must be a string", "generated")
    if "product" in report and not isinstance(report["product"], dict):
        issue("bad_type", "product must be an object", "product")
    if "mode" in report and report["mode"] not in MODES:
        issue("bad_enum", "mode %r is not one of %s" % (report["mode"], "|".join(MODES)), "mode")
    if "lang" in report and report["lang"] not in LANGS:
        issue("bad_enum", "lang %r is not one of %s" % (report["lang"], "|".join(LANGS)), "lang")
    if "registries" in report:
        if not isinstance(report["registries"], list):
            issue("bad_type", "registries must be a list", "registries")
        else:
            for number, entry in enumerate(report["registries"]):
                if not isinstance(entry, dict) or entry.get("status") not in REGISTRY_STATUSES:
                    issue("bad_enum", "registries[%d] needs an object with status %s" % (
                        number, "|".join(REGISTRY_STATUSES)), "registries")
    for key in ("not_checked", "owner_checklist", "not_covered"):
        if key in report and not is_str_list(report[key]):
            issue("bad_type", "%s must be a list of strings" % key, key)
    if "suggestions" in report:
        suggestions = report["suggestions"]
        if not isinstance(suggestions, list) or not all(isinstance(x, dict) for x in suggestions):
            issue("bad_type", "suggestions must be a list of objects", "suggestions")
        else:
            if len(suggestions) > MAX_SUGGESTIONS:
                issue("suggestion_level", "at most %d suggestions, got %d" % (MAX_SUGGESTIONS, len(suggestions)),
                      "suggestions")
            for number, item in enumerate(suggestions):
                if not (isinstance(item.get("text"), str) and item["text"]):
                    issue("bad_type", "suggestions[%d].text must be a non-empty string" % number, "suggestions")
                if item.get("req") is not None and not isinstance(item.get("req"), str):
                    issue("bad_type", "suggestions[%d].req must be a string or null" % number, "suggestions")
                if item.get("level") not in SOFT_LEVELS:
                    issue("suggestion_level", "suggestions[%d].level must be %s" % (number, "|".join(SOFT_LEVELS)),
                          "suggestions")
                if item.get("effort") not in EFFORTS:
                    issue("bad_enum", "suggestions[%d].effort must be %s" % (number, "|".join(EFFORTS)),
                          "suggestions")
                if not isinstance(item.get("auto"), bool):
                    issue("bad_type", "suggestions[%d].auto must be true or false" % number, "suggestions")
    known = None
    if "plan_diff" in report:
        diff = report["plan_diff"]
        lists = (diff.get("planned_not_found"), diff.get("found_not_planned")) if isinstance(diff, dict) else ()
        if len(lists) != 2 or not all(is_str_list(x) for x in lists):
            issue("bad_type", "plan_diff needs planned_not_found and found_not_planned lists", "plan_diff")
        else:
            known = catalog_ids()
            for feature in lists[0] + lists[1]:
                if feature not in known:
                    issue("unknown_feature", "plan_diff names %r, not a catalog feature" % feature, "plan_diff")
    if "planned" in report:
        planned = report["planned"]
        if not isinstance(planned, list) or not all(
                isinstance(x, dict) and isinstance(x.get("id"), str) and isinstance(x.get("quote"), str)
                for x in planned):
            issue("bad_type", "planned must be a list of {id, quote}", "planned")
        else:
            known = catalog_ids() if known is None else known
            for item in planned:
                if item["id"] not in known:
                    issue("unknown_feature", "planned names %r, not a catalog feature" % item["id"], "planned")
    return issues


def confirmed_sectoral_ids(answers_path, kb):
    """Requirement ids of the sector groups the owner confirmed (business.sectors of answers.json)."""
    _, _, business, _ = _kb.answers_sections(_kb.load_answers(answers_path), source=str(answers_path))
    sectoral = _kb.load_feature_map(kb).get("sectoral")
    sectoral = sectoral if isinstance(sectoral, dict) else {}
    ids = set()
    for group in business.get("sectors") or []:
        entry = sectoral.get(group)
        if isinstance(entry, dict):
            ids.update(i for i in entry.get("requirements") or [] if isinstance(i, str))
    return ids


def verify_row(index, row, requirements, elements, today, sectoral_ids=None, mode=None, select_why=None):
    """Issues of one row; sectoral_ids (confirmed sectoral requirement ids) switches the sector gate on.

    mode is the report's mode: status planned and bucket plan exist only in mode "plan". select_why
    (requirement id -> why list of select.json) checks that a planned row's {"select": ...} evidence is
    the reason the requirement was selected."""
    issues = []

    def issue(rule, message):
        issues.append({"row": index, "req": row.get("req") if isinstance(row.get("req"), str) else None,
                       "rule": rule, "message": message})

    for field in REQUIRED:
        if field not in row:
            issue("missing_field", "row has no %r" % field)
    typed_ok = True
    for field in ("req", "element", "norm", "effective_from"):
        if row.get(field) is not None and not isinstance(row[field], str):
            issue("bad_type", "%s must be a string or null" % field)
            typed_ok = False
    if "title" in row and not isinstance(row["title"], str):
        issue("bad_type", "title must be a string")
    if row.get("sources") is not None and not is_str_list(row["sources"]):
        issue("bad_type", "sources must be a list of URL strings")
        typed_ok = False
    if row.get("evidence") is not None and not (isinstance(row["evidence"], list)
                                                and all(isinstance(e, dict) for e in row["evidence"])):
        issue("bad_type", "evidence must be a list of objects")
        typed_ok = False
    elif any(e.get("note") is not None and not isinstance(e["note"], str) for e in row.get("evidence") or []):
        issue("bad_type", "evidence note must be a string (for example «до правок»)")
    for field, allowed in ENUMS.items():
        value = row.get(field)
        if field in row and (not isinstance(value, str) or value not in allowed):
            issue("bad_enum", "%s %r is not one of %s" % (field, value, "|".join(allowed)))
    if not typed_ok:
        return issues

    row_date = None
    if row.get("effective_from") is not None:
        row_date = _kb.parse_date(row["effective_from"])
        if row_date is None:
            issue("bad_enum", "effective_from %r must be YYYY-MM-DD or null" % (row["effective_from"],))

    requirement = None
    req_id = row.get("req")
    if req_id is not None:
        requirement = requirements.get(req_id)
        if requirement is None:
            issue("unknown_req", "%r is not a requirement of this knowledge base" % (req_id,))
    element = None
    element_id = row.get("element")
    if element_id is not None:
        element = elements.get(element_id)
        if element is None:
            issue("unknown_element", "%r is not an element of this knowledge base (<template>:<id>)" % (element_id,))
        elif req_id is not None and req_id not in (element.get("requirements") or []):
            issue("element_req_mismatch", "element %s does not belong to requirement %s" % (element_id, req_id))

    level, source, basis = row.get("level"), row.get("source"), row.get("basis")
    if level in OBLIGATION_LEVELS:
        missing = []
        if basis != "norm":
            missing.append("basis must be norm")
        if source not in MANDATORY_SOURCES:
            missing.append("source must be base or official_runtime")
        if requirement is None:
            missing.append("a known requirement is needed")
        else:
            if requirement.get("source_kind") not in MANDATORY_KINDS:
                missing.append("requirement source_kind must be law or bylaw")
            if requirement.get("legal_confidence") == "low":
                missing.append("requirement legal_confidence is low")
        if element is not None:
            if element.get("status") not in ELEMENT_STATUS_FOR[level]:
                missing.append("element status must be %s" % " or ".join(ELEMENT_STATUS_FOR[level]))
            if element.get("method") != "norm":
                missing.append("element method is not norm")
        if missing:
            issue("mandatory_unsupported" if level == "mandatory" else "conditional_unsupported",
                  "level %s is not supported: %s" % (level, "; ".join(missing)))
    if (sectoral_ids is not None and requirement is not None and requirement.get("obligation") == "sectoral"
            and level in OBLIGATION_LEVELS and row.get("status") != "n_a" and req_id not in sectoral_ids):
        issue("sectoral_unconfirmed", "%s is a sector requirement and no sector confirmed in answers.json "
                                      "(business.sectors) lists it: confirm the sector with the owner, or lower the "
                                      "row to interpretation, or set status n_a" % req_id)
    if level in ENUMS["level"] and level not in SOFT_LEVELS and (
            basis in ("interpretation", "practice", "inference") or source == "market"):
        issue("level_basis_mismatch", "basis %s / source %s may only carry level recommended or interpretation"
              % (basis, source))

    if (source == "platform" or basis == "platform") and level not in SOFT_LEVELS:
        issue("platform_level", "store and platform rules are never mandatory or conditional-as-law: "
                                "use level recommended or interpretation")

    urls = row.get("sources") or []
    if source in ("official_runtime", "platform"):
        check, where = (_kb.is_allowlisted, "the official-source allowlist") if source == "official_runtime" else (
            _kb.is_platform_url, "the platform domains")
        if not urls:
            issue("source_required", "source %s needs at least one URL in sources" % source)
        for url in urls:
            if not check(url):
                issue("source_not_allowlisted", "%s is not on %s" % (url, where))

    if row.get("status") == "planned" or row.get("bucket") == "plan":
        if mode != "plan":
            issue("planned_outside_plan", "status planned and bucket plan belong to mode plan only")
    if row.get("status") == "planned" and mode == "plan":
        evidence = row.get("evidence")
        items = evidence if isinstance(evidence, list) else []
        if not items or not all(valid_evidence(e, ("file", "url", "owner", "select")) for e in items):
            issue("planned_evidence", "a planned row needs evidence: {owner: quote}, {select: reason}, {file} or {url}")
        elif select_why is not None and isinstance(row.get("req"), str):
            reasons = select_why.get(row["req"], [])
            for item in items:
                if isinstance(item.get("select"), str) and item["select"] not in reasons:
                    issue("planned_evidence", "select.json does not list %r among the reasons for %s"
                          % (item["select"], row["req"]))
                if isinstance(item.get("owner"), str) and not any(r.startswith("planned:") for r in reasons):
                    issue("planned_evidence", "select.json did not select %s through a planned feature" % row["req"])
    if "topic" in row and row["topic"] not in TOPICS:
        issue("bad_enum", "topic %r is not one of %s" % (row["topic"], "|".join(TOPICS)))

    if row.get("status") in NEEDS_EVIDENCE:
        evidence = row.get("evidence")
        if not isinstance(evidence, list) or not evidence or not all(valid_evidence(e) for e in evidence):
            issue("missing_evidence", "status %s needs evidence: a list of {file, line} or {url}" % row["status"])

    flagged_future = False
    open_row = row.get("status") != "n_a"  # a requirement that does not apply has nothing to wait for: it stays done
    if requirement is not None:
        own_date = _kb.single_effective_date(requirement)
        if own_date is not None and own_date > today and row.get("bucket") != "roadmap" and open_row:
            flagged_future = True
            issue("future_not_roadmap", "the requirement applies from %s, after %s: bucket must be roadmap"
                  % (own_date.isoformat(), today.isoformat()))
        if row_date is not None and row_date not in _kb.requirement_dates(requirement):
            issue("effective_from_unknown", "effective_from %s is not a date of the requirement (%s)" % (
                row_date.isoformat(), ", ".join(sorted(d.isoformat() for d in _kb.requirement_dates(requirement)))
                or "none"))
        if row.get("effective_from") is None:
            row_date = _kb.latest_requirement_date(requirement)
    if (row_date is not None and row_date > today and row.get("bucket") != "roadmap" and not flagged_future
            and open_row):
        issue("future_not_roadmap", "applies from %s, which is after %s: put it in the roadmap bucket"
              % (row_date.isoformat(), today.isoformat()))
    return issues


def verify_sources(path):
    data = _kb.load_json(path)
    if not isinstance(data, list):
        raise _kb.KbError("%s must hold a list" % path)
    issues = []
    for index, entry in enumerate(data):
        if not isinstance(entry, dict):
            issues.append({"row": None, "source": index, "rule": "bad_enum", "message": "entry is not an object"})
            continue
        kind = entry.get("kind")
        url = entry.get("url")
        if kind not in SOURCE_KINDS:
            issues.append({"row": None, "source": index, "rule": "bad_enum",
                           "message": "kind %r is not one of %s" % (kind, "|".join(SOURCE_KINDS))})
        elif kind == "official" and not _kb.is_allowlisted(url):
            issues.append({"row": None, "source": index, "rule": "source_not_allowlisted", "url": url,
                           "message": "official source %s is not on the allowlist" % (url,)})
        elif kind == "platform" and not _kb.is_platform_url(url):
            issues.append({"row": None, "source": index, "rule": "source_not_allowlisted", "url": url,
                           "message": "platform source %s is not on the platform domains" % (url,)})
    return issues


def cmd_verify(args):
    report = load_report(args.report)
    today = _kb.today_arg(args.today)
    requirements = _kb.load_requirements(args.kb)
    elements = _kb.load_elements(args.kb)
    sectoral_ids = confirmed_sectoral_ids(args.answers, args.kb) if args.answers else None
    select_why = None
    if args.select:
        applicable = load_select(args.select)["applicable"]
        select_why = {i.get("id"): list(i.get("why") or []) for i in applicable if isinstance(i, dict)}
    issues = verify_top(report)
    for index, row in enumerate(report["rows"]):
        if not isinstance(row, dict):
            issues.append({"row": index, "req": None, "rule": "bad_type", "message": "row is not an object"})
            continue
        issues.extend(verify_row(index, row, requirements, elements, today, sectoral_ids,
                                 mode=report.get("mode"), select_why=select_why))
    if select_why is not None:
        covered = {row["req"] for row in report["rows"] if isinstance(row, dict) and isinstance(row.get("req"), str)}
        for req_id in select_why:
            if req_id not in covered:
                issues.append({"row": None, "req": req_id, "rule": "uncovered_req",
                               "message": "select.json lists %s as applicable but no row covers it "
                                          "(give it a row, n_a with the reason if it does not apply)" % req_id})
    if args.sources:
        issues.extend(verify_sources(args.sources))
    _kb.emit(issues)
    return 1 if issues else 0


# --------------------------------------------------------------------------
# render
# --------------------------------------------------------------------------

DIRECTIONS = {
    "A": ("Субъекты и юрисдикция", "Subjects and jurisdiction"),
    "B": ("Персональные данные", "Personal data"),
    "C": ("Cookies, аналитика, SDK", "Cookies, analytics, SDKs"),
    "D": ("Регистрация и аутентификация", "Registration and authentication"),
    "E": ("Пользовательский контент и платформы", "User content and platforms"),
    "F": ("Торговля, платежи, подписки", "Commerce, payments, subscriptions"),
    "G": ("Реклама, рассылки, push", "Advertising, mailings, push"),
    "H": ("Информация для потребителей и язык", "Consumer information and language"),
    "I": ("Дети и особые аудитории", "Children and special audiences"),
    "J": ("Информационная безопасность", "Information security"),
    "K": ("Отраслевые требования", "Sector-specific requirements"),
    "L": ("Магазины приложений и предустановка", "App stores and preinstallation"),
    "M": ("Права владельца на контент и ПО", "Owner's rights to content and software"),
    "N": ("Новые технологии", "New technologies"),
    "O": ("Боты и мини-приложения в мессенджерах", "Bots and mini apps in messengers"),
}
OTHER = "?"

TEXT = {
    "ru": {
        "title": "Отчёт о юридической настройке", "product": "Продукт", "mode": "Режим", "date": "Дата",
        "base": "База требований", "summary": "Сводка по направлениям", "direction": "Направление",
        "other": "Прочее", "none": "Нет.", "registries": "Реестры", "not_checked": "Что не проверялось",
        "checklist": "Запрос документов",
        "changed_title": "Изменилось с прошлого прогона",
        "no_baseline": "Сравнивать не с чем: в прошлом отчёте нет отметки базы.",
        "pack_labels": {"base": "База", "new": "Новые требования",
                        "now_applicable": "Раньше не относились к продукту, теперь выбраны по новой причине",
                        "changed": "Изменились по существу",
                        "removed_from_base": "Убраны из базы", "no_longer_selected": "Больше не относятся к продукту",
                        "took_effect": "Вступили в силу полностью или частично"},
        "do_first": "Сначала сделайте", "not_applicable": "Не относится к продукту", "n_a_summary": "Требований: %d",
        "disclaimer": "Не юридическая консультация.",
        "buckets": {"done": "Сделано", "owner": "Сделать вам", "disputed": "Спорно", "roadmap": "Дорожная карта", "plan": "План"},
        "columns": ("Требование", "Статус", "Уровень", "Норма", "Уверенность", "Источник", "Доказательства"),
        "from": "С даты",
        "reg_columns": ("Реестр", "Статус", "Адрес", "Примечание"),
        "status": {"present": "есть", "missing": "нет", "partial": "частично", "not_visible": "не видно",
                   "n_a": "неприменимо"},
        "level": {"mandatory": "обязательно", "conditional": "при условии", "recommended": "рекомендуется",
                  "interpretation": "трактовка"},
        "source": {"base": "база", "official_runtime": "официальный источник", "market": "практика рынка",
                   "platform": "правила платформы"},
        "confidence": {"high": "высокая", "medium": "средняя", "low": "низкая"},
        "suggestions": "Что можно улучшить или добавить", "nothing_critical": "Критичного нет.",
        "effort": {"small": "мелочь", "work": "работа"}, "auto": "скилл сделает сам на повторном прогоне",
        "plan_diff": "План и факт", "planned_not_found": "Запланировано, в коде не найдено",
        "found_not_planned": "Найдено в коде, в плане не было",
        "plan_title": "План юридической части", "planned": "Что запланировано",
        "not_covered": "Не покрыто каталогом функций", "said": "со слов владельца",
        "topics": {"pages": "Страницы и документы", "consent": "Согласия",
                   "gating": "Что грузить только после согласия",
                   "payments": "Оплата, подписки, автосписания, чеки", "requisites": "Реквизиты",
                   "other": "Прочие требования"},
        "later": "Нормы, которые вступят позже", "owner_disputed": "Сделать вам и спорно",
        "basis": {"norm": "норма", "practice": "практика", "interpretation": "трактовка",
                  "inference": "вывод", "platform": "правило платформы"},
    },
    "en": {
        "title": "Legal setup report", "product": "Product", "mode": "Mode", "date": "Date",
        "base": "Requirements base", "summary": "Summary by direction", "direction": "Direction",
        "other": "Other", "none": "None.", "registries": "Registries", "not_checked": "Not checked",
        "checklist": "Documents to provide",
        "changed_title": "Changed since the last run",
        "no_baseline": "Nothing to compare: the previous report has no base stamp.",
        "pack_labels": {"base": "Base", "new": "New requirements",
                        "now_applicable": "Did not apply before, now selected for a new reason",
                        "changed": "Changed in substance",
                        "removed_from_base": "Removed from the base", "no_longer_selected": "No longer apply to the product",
                        "took_effect": "Took effect in full or in part"},
        "do_first": "Do first", "not_applicable": "Not applicable to the product", "n_a_summary": "Requirements: %d",
        "disclaimer": "Not legal advice.",
        "buckets": {"done": "Done", "owner": "To do (owner)", "disputed": "Disputed", "roadmap": "Roadmap", "plan": "Plan"},
        "columns": ("Requirement", "Status", "Level", "Norm", "Confidence", "Source", "Evidence"),
        "from": "From",
        "reg_columns": ("Registry", "Status", "Address", "Note"),
        "status": {"present": "present", "missing": "missing", "partial": "partial", "not_visible": "not visible",
                   "n_a": "not applicable"},
        "level": {"mandatory": "mandatory", "conditional": "conditional", "recommended": "recommended",
                  "interpretation": "interpretation"},
        "source": {"base": "knowledge base", "official_runtime": "official source", "market": "market practice",
                   "platform": "platform rules"},
        "confidence": {"high": "high", "medium": "medium", "low": "low"},
        "suggestions": "What can be improved or added", "nothing_critical": "Nothing critical.",
        "effort": {"small": "small", "work": "work"}, "auto": "the skill can do it on a rerun",
        "plan_diff": "Plan vs fact", "planned_not_found": "Planned, not found in the code",
        "found_not_planned": "Found in the code, not in the plan",
        "plan_title": "Legal plan", "planned": "What is planned",
        "not_covered": "Not covered by the feature catalog", "said": "in the owner's words",
        "topics": {"pages": "Pages and documents", "consent": "Consents",
                   "gating": "Load only after consent",
                   "payments": "Payments, subscriptions, auto-renewal, receipts", "requisites": "Requisites",
                   "other": "Other requirements"},
        "later": "Norms that take effect later", "owner_disputed": "To do (owner) and disputed",
        "basis": {"norm": "norm", "practice": "practice", "interpretation": "interpretation",
                  "inference": "inference", "platform": "platform rule"},
    },
}


def cell(value):
    return str(value if value is not None else "").replace("|", "\\|").replace("\n", " ").strip() or "—"


def table(columns, rows):
    lines = ["| " + " | ".join(columns) + " |", "|" + "---|" * len(columns)]
    lines.extend("| " + " | ".join(cell(c) for c in row) + " |" for row in rows)
    return lines


def as_text(value):
    """Any report value as display text: render must survive a hand-edited or wrongly typed report."""
    return value if isinstance(value, str) else ("" if value is None else str(value))


def as_list(value):
    return value if isinstance(value, list) else []


def label(mapping, value):
    return mapping.get(value, value) if isinstance(value, str) else as_text(value)


def evidence_text(row):
    parts = []
    for item in as_list(row.get("evidence")):
        if isinstance(item, dict):
            if item.get("file"):
                text = "%s:%s" % (item["file"], item["line"]) if item.get("line") else as_text(item["file"])
            elif item.get("url"):
                text = as_text(item["url"])
            else:
                continue
            note = item.get("note")
            parts.append("%s (%s)" % (text, note) if isinstance(note, str) and note else text)
    return "; ".join(parts)


def direction_of(row, requirements):
    req = row.get("req")
    requirement = requirements.get(req) if isinstance(req, str) else None
    letter = requirement.get("dir") if requirement else None
    return letter if letter in DIRECTIONS else OTHER


def direction_title(letter, lang, text):
    if letter == OTHER:
        return text["other"]
    return "%s. %s" % (letter, DIRECTIONS[letter][0 if lang == "ru" else 1])


PRIORITY_LEVELS = ("mandatory", "conditional", "recommended", "interpretation")
PRIORITY_STATUSES = {"missing": 0, "partial": 1}


def priority_rows(rows, requirements, limit=5):
    """The rows of «Сначала сделайте»: missing, partial or owner-bucket rows (never roadmap, disputed or n_a),
    ordered by level, then status, then direction, then their place in the report."""
    picked = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            continue
        status, bucket, level = (row.get(k) if isinstance(row.get(k), str) else None
                                 for k in ("status", "bucket", "level"))
        if status == "n_a" or bucket in ("roadmap", "disputed"):
            continue
        if status not in PRIORITY_STATUSES and bucket != "owner":
            continue
        level_rank = PRIORITY_LEVELS.index(level) if level in PRIORITY_LEVELS else 4
        status_rank = PRIORITY_STATUSES.get(status, 2)
        letter = direction_of(row, requirements)
        picked.append(((level_rank, status_rank, letter == OTHER, letter, index), row))
    picked.sort(key=lambda pair: pair[0])
    return [row for _, row in picked[:limit]]


def row_title(row):
    title = re.sub(r"\s*[\r\n]\s*", " ", as_text(row.get("title"))) or "—"  # a line break would end the list item
    if isinstance(row.get("req"), str) and row["req"]:
        title += " (`%s`)" % row["req"]
    return title


def is_folded(row):
    """An n_a row goes to «Не относится к продукту», except a disputed one (text addressed to AI agents)."""
    return row.get("status") == "n_a" and row.get("bucket") != "disputed"


def render(report, requirements, base, lang):
    text = TEXT[lang]
    all_rows = [r for r in report["rows"] if isinstance(r, dict)]
    rows = [r for r in all_rows if not is_folded(r)]
    not_applicable = [r for r in all_rows if is_folded(r)]
    product = report.get("product") if isinstance(report.get("product"), dict) else {}
    kinds = ", ".join(as_text(k) for k in as_list(product.get("kinds")))
    urls = " ".join(as_text(u) for u in as_list(product.get("urls")))
    order = sorted({direction_of(r, requirements) for r in rows}, key=lambda d: (d == OTHER, d))
    buckets = ("done", "owner", "disputed", "roadmap") + (("plan",) if report.get("mode") == "plan" else ())
    out = ["# %s: %s" % (text["title"], as_text(product.get("name")) or "—"), ""]
    details = [(text["product"], ", ".join(filter(None, [kinds, urls])) or "—"),
               (text["mode"], as_text(report.get("mode")) or "—"),
               (text["date"], as_text(report.get("generated")) or "—")]
    out.extend("- %s: %s" % pair for pair in details)
    out.append("")
    if base:
        out.extend(["%s: %s" % (text["base"], base), ""])

    out.extend(["## " + text["do_first"], ""])
    first = priority_rows(rows, requirements)
    for number, r in enumerate(first, 1):
        norm = as_text(r.get("norm")).strip()
        out.append("%d. %s — %s%s" % (number, row_title(r), label(text["level"], r.get("level")) or "—",
                                      "; " + norm if norm else ""))
    if not first:
        out.append(text["none"])
    out.append("")

    out.extend(["## " + text["summary"], ""])
    head = [text["direction"]] + [text["buckets"][b] for b in buckets]
    counts = []
    for letter in order:
        in_dir = [r for r in rows if direction_of(r, requirements) == letter]
        counts.append([direction_title(letter, lang, text)] + [sum(1 for r in in_dir if r.get("bucket") == b)
                                                               for b in buckets])
    out.extend(table(head, counts) if counts else [text["none"]])
    out.append("")

    for bucket in buckets:
        out.extend(["## " + text["buckets"][bucket], ""])
        in_bucket = [r for r in rows if r.get("bucket") == bucket]
        if not in_bucket:
            out.extend([text["none"], ""])
            continue
        columns = text["columns"] + ((text["from"],) if bucket == "roadmap" else ())
        for letter in order:
            group = [r for r in in_bucket if direction_of(r, requirements) == letter]
            if not group:
                continue
            out.extend(["### " + direction_title(letter, lang, text), ""])
            body = []
            for r in group:
                line = [row_title(r), label(text["status"], r.get("status")), label(text["level"], r.get("level")),
                        r.get("norm"), label(text["confidence"], r.get("confidence")),
                        label(text["source"], r.get("source")), evidence_text(r)]
                if bucket == "roadmap":
                    line.append(r.get("effective_from"))
                body.append(line)
            out.extend(table(columns, body))
            out.append("")

    out.extend(["## " + text["registries"], ""])
    registries = [r for r in as_list(report.get("registries")) if isinstance(r, dict)]
    if registries:
        reg_rows = [(r.get("name"), r.get("status"), r.get("url"), r.get("note")) for r in registries]
        out.extend(table(text["reg_columns"], reg_rows))
    else:
        out.append(text["none"])
    out.extend(extra_sections(report, text))
    checklist = [as_text(item) for item in as_list(report.get("owner_checklist"))]
    if checklist:
        out.extend(["", "## " + text["checklist"], ""])
        out.extend("- " + item for item in checklist)
    out.extend(["", "## " + text["not_checked"], ""])
    unchecked = [as_text(item) for item in as_list(report.get("not_checked"))]
    out.extend(["- " + item for item in unchecked] if unchecked else [text["none"]])
    if not_applicable:
        out.extend(["", "## " + text["not_applicable"], "",
                    "<details><summary>%s</summary>" % (text["n_a_summary"] % len(not_applicable)), ""])
        for r in not_applicable:
            evidence = evidence_text(r)
            out.append("- %s%s" % (row_title(r), ": " + evidence if evidence else ""))
        out.extend(["", "</details>"])
    out.extend(["", text["disclaimer"], ""])
    return "\n".join(out)


def extra_sections(report, text):
    """'What can be improved' (when the report carries suggestions) and 'Plan vs fact' (plan_diff)."""
    out = []
    if isinstance(report.get("suggestions"), list):
        out.extend(["", "## " + text["suggestions"], ""])
        items = [x for x in report["suggestions"] if isinstance(x, dict)]
        if not items:
            out.append(text["nothing_critical"])
        for x in items:
            parts = [label(text["level"], x.get("level")), label(text["effort"], x.get("effort"))]
            if x.get("auto") is True:
                parts.append(text["auto"])
            req = " (`%s`)" % x["req"] if isinstance(x.get("req"), str) else ""
            out.append("- %s%s — %s" % (as_text(x.get("text")), req, "; ".join(p for p in parts if p)))
    diff = report.get("plan_diff")
    if isinstance(diff, dict):
        out.extend(["", "## " + text["plan_diff"], ""])
        for key in ("planned_not_found", "found_not_planned"):
            ids = [as_text(i) for i in as_list(diff.get(key))]
            out.append("- %s: %s" % (text[key], ", ".join("`%s`" % i for i in ids) if ids else "—"))
    pack_diff = report.get("pack_diff")
    if isinstance(pack_diff, dict):
        labels = text["pack_labels"]
        out.extend(["", "## " + text["changed_title"], ""])
        if pack_diff.get("no_baseline") is True:
            out.append(text["no_baseline"])
        else:
            out.append("- %s: %s → %s" % (labels["base"], as_text(pack_diff.get("base_from")) or "—",
                                          as_text(pack_diff.get("base_to")) or "—"))
            for key in PACK_DIFF_KEYS:
                if key in ("took_effect", "now_applicable") and key not in pack_diff:
                    continue  # not compared (an older report or an unknown previous date): claim nothing
                ids = [as_text(i) for i in as_list(pack_diff.get(key)) if i is not None]
                out.append("- %s: %s" % (labels[key], ", ".join("`%s`" % i for i in ids) if ids else "—"))
    return out


def plan_item(row, text):
    basis = row.get("basis")
    if row.get("level") not in OBLIGATION_LEVELS and basis not in ("practice", "platform"):
        basis = "interpretation"  # a soft row is never shown as a norm
    parts = [label(text["level"], row.get("level")), label(text["basis"], basis)]
    if row.get("bucket") == "roadmap" and row.get("effective_from"):
        parts.append("%s %s" % (text["from"], row["effective_from"]))
    return "- %s — %s" % (row_title(row), "; ".join(p for p in parts if p))


def render_plan(report, requirements, base, lang):
    """.legal/plan.md: the development checklist of mode plan, grouped by topic."""
    text = TEXT[lang]
    rows = [r for r in report["rows"] if isinstance(r, dict)]
    product = report.get("product") if isinstance(report.get("product"), dict) else {}
    out = ["# %s: %s" % (text["plan_title"], as_text(product.get("name")) or "—"), ""]
    out.extend(["- %s: %s" % (text["date"], as_text(report.get("generated")) or "—")])
    if base:
        out.append("- %s: %s" % (text["base"], base))
    out.extend(["", text["disclaimer"], ""])
    out.extend(["## " + text["planned"], ""])
    planned = [x for x in as_list(report.get("planned")) if isinstance(x, dict)]
    out.extend("- `%s` — %s: «%s»" % (as_text(x.get("id")), text["said"], as_text(x.get("quote"))) for x in planned)
    if not planned:
        out.append(text["none"])
    covered = [as_text(x) for x in as_list(report.get("not_covered"))]
    if covered:
        out.extend(["", "%s:" % text["not_covered"]])
        out.extend("- " + x for x in covered)
    current = [r for r in rows if r.get("bucket") == "plan"]
    for topic in TOPICS:
        out.extend(["", "## " + text["topics"][topic], ""])
        group = [r for r in current if (r.get("topic") if r.get("topic") in TOPICS else "other") == topic]
        out.extend(plan_item(r, text) for r in group)
        if not group:
            out.append(text["none"])
    for heading, buckets in ((text["later"], ("roadmap",)), (text["owner_disputed"], ("owner", "disputed"))):
        out.extend(["", "## " + heading, ""])
        group = [r for r in rows if r.get("bucket") in buckets]
        out.extend(plan_item(r, text) for r in group)
        if not group:
            out.append(text["none"])
    if "suggestions" not in report:
        report = dict(report, suggestions=[])
    out.extend(extra_sections({"suggestions": report["suggestions"]}, text))
    out.extend(["", text["disclaimer"], ""])
    return "\n".join(out)


# --------------------------------------------------------------------------
# calendar
# --------------------------------------------------------------------------

ICS_LIMIT = 75  # octets per physical line, CRLF excluded


def calendar_events(report, requirements):
    """Sorted unique (date_iso, req, row) of the roadmap rows: the row's effective_from, or with none the
    requirement's dates after the report's "generated" date. req is "" for a row without a requirement id."""
    generated = _kb.parse_date(report.get("generated"))
    seen = {}
    for row in report.get("rows") or []:
        if not isinstance(row, dict) or row.get("bucket") != "roadmap":
            continue
        req = row.get("req") if isinstance(row.get("req"), str) else ""
        own = _kb.parse_date(row.get("effective_from"))
        if own is not None:
            dates = {own}
        else:
            requirement = requirements.get(req) if req else None
            dates = {d for d in _kb.requirement_dates(requirement) if d > generated} if (
                isinstance(requirement, dict) and generated is not None) else set()
        for day in dates:
            key = (day.isoformat(), req, "" if req else as_text(row.get("title")))
            seen.setdefault(key, row)
    return [(key[0], key[1], seen[key]) for key in sorted(seen)]


def ics_escape(value):
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    return value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def ics_fold(line):
    """Fold a content line at 75 octets, never inside a multibyte character."""
    out, chunk, size, limit = [], "", 0, ICS_LIMIT
    for char in line:
        width = len(char.encode("utf-8"))
        if size + width > limit:
            out.append(chunk)
            chunk, size, limit = "", 0, ICS_LIMIT - 1  # a continuation starts with one space
        chunk += char
        size += width
    out.append(chunk)
    return "\r\n ".join(out)


def ics(events, stamp):
    """iCalendar text of calendar_events() output; stamp is the report's generated date (YYYY-MM-DD)."""
    stamp_date = _kb.parse_date(stamp) or date.today()
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//legal-kit//calendar//RU", "CALSCALE:GREGORIAN"]
    for day_iso, req, row in events:
        day = _kb.parse_date(day_iso)
        title = as_text(row.get("title")) or req or "—"
        if req:
            uid = "%s-%s" % (req, day.strftime("%Y%m%d"))
        else:
            uid = "row-%s-%s" % (hashlib.sha256(title.encode("utf-8")).hexdigest()[:12], day.strftime("%Y%m%d"))
        sources = [u for u in as_list(row.get("sources")) if isinstance(u, str) and u]
        description = " ".join(p for p in (as_text(row.get("norm")).strip(), "(%s)" % req if req else "",
                                           sources[0] if sources else "") if p)
        lines.extend(["BEGIN:VEVENT", "UID:%s@legal-kit" % uid,
                      "DTSTAMP:%sT000000Z" % stamp_date.strftime("%Y%m%d"),
                      "DTSTART;VALUE=DATE:%s" % day.strftime("%Y%m%d"),
                      "DTEND;VALUE=DATE:%s" % (day + timedelta(days=1)).strftime("%Y%m%d"),
                      "SUMMARY:" + ics_escape(title)])
        if description:
            lines.append("DESCRIPTION:" + ics_escape(description))
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "".join(ics_fold(line) + "\r\n" for line in lines)


def cmd_calendar(args):
    report = load_report(args.report)
    events = calendar_events(report, _kb.load_requirements(args.kb))
    if events:
        out = getattr(sys.stdout, "buffer", None)
        text = ics(events, report.get("generated"))
        if out is not None:
            sys.stdout.flush()
            out.write(text.encode("utf-8"))
            out.flush()
        else:
            sys.stdout.write(text)
    return 0


# --------------------------------------------------------------------------
# stamp and changes
# --------------------------------------------------------------------------

PACK_DIFF_KEYS = ("new", "now_applicable", "changed", "took_effect", "removed_from_base", "no_longer_selected")


def selection_reasons(applicable):
    """{requirement id: its reasons} of the applicable list of select.json."""
    return {item["id"]: [why for why in as_list(item.get("why")) if isinstance(why, str)]
            for item in applicable if isinstance(item, dict) and isinstance(item.get("id"), str)}


def stamp(report, requirements, base, applicable=None):
    """{"base_date", "hashes"}: the hash of every pack requirement the report's rows name; with the applicable list
    of the run's select.json also "ruled_out": why the requirements whose rows are all n_a had been selected."""
    hashes = {}
    for row in report.get("rows") or []:
        req = row.get("req") if isinstance(row, dict) else None
        if isinstance(req, str) and isinstance(requirements.get(req), dict):
            hashes[req] = _kb.requirement_hash(requirements[req])
    result = {"base_date": base, "hashes": dict(sorted(hashes.items()))}
    if applicable is not None:
        reasons = selection_reasons(applicable)
        result["ruled_out"] = {req: reasons.get(req, []) for req in sorted(ruled_out(report)) if req in hashes}
    return result


def ruled_out(report):
    """Requirement ids whose every row in the report is n_a: that run already found they do not apply."""
    statuses = {}
    for row in as_list(report.get("rows")):
        if isinstance(row, dict) and isinstance(row.get("req"), str):
            statuses.setdefault(row["req"], []).append(row.get("status"))
    return {req for req, found in statuses.items() if all(status == "n_a" for status in found)}


def pack_changes(old, requirements, base, applicable, today):
    """What changed between the previous report (its pack stamp, rows and date) and the current pack, selection
    and run date. A requirement the previous run already ruled out is not "no longer selected"."""
    pack = old.get("pack")
    hashes = pack.get("hashes") if isinstance(pack, dict) else None
    if not isinstance(hashes, dict):
        return {"no_baseline": True}
    reasons = selection_reasons(applicable)
    current = set(reasons)
    in_pack = [req for req in hashes if req in requirements]
    ruled_out_before = ruled_out(old)
    before = _kb.parse_date(old.get("generated"))
    result = {
        "base_from": pack.get("base_date"),
        "base_to": base,
        "new": sorted(current - set(hashes)),
        "changed": sorted(req for req in in_pack if req in current
                          and hashes[req] != _kb.requirement_hash(requirements[req])),
        "removed_from_base": sorted(req for req in hashes if req not in requirements),
        "no_longer_selected": sorted(req for req in in_pack if req not in current and req not in ruled_out_before),
    }
    if before is not None:
        result["took_effect"] = sorted(req for req in in_pack if req in current and any(
            before < day <= today for day in _kb.requirement_dates(requirements[req])))
    if isinstance(pack.get("ruled_out"), dict):
        result["now_applicable"] = sorted(req for req, known in pack["ruled_out"].items() if req in current
                                          and isinstance(known, list) and any(w not in known for w in reasons[req]))
    return result


def cmd_stamp(args):
    report = load_report(args.report)
    applicable = load_select(args.select)["applicable"] if args.select else None
    _kb.emit(stamp(report, _kb.load_requirements(args.kb), _kb.base_date(args.kb), applicable))
    return 0


def cmd_changes(args):
    old = _kb.load_json(args.old)
    if not isinstance(old, dict):
        raise _kb.KbError("%s must hold the previous report object" % args.old)
    data = load_select(args.select)
    inputs = data.get("inputs") if isinstance(data.get("inputs"), dict) else {}
    today = _kb.parse_date(inputs.get("today")) or date.today()
    _kb.emit(pack_changes(old, _kb.load_requirements(args.kb), _kb.base_date(args.kb), data["applicable"],
                          today))
    return 0


def cmd_render(args):
    report = load_report(args.report)
    lang = args.lang or report.get("lang") or "ru"
    if not isinstance(lang, str) or lang not in TEXT:
        raise _kb.KbError("lang must be ru or en, got %r" % (lang,))
    requirements = _kb.load_requirements(args.kb)
    draw = render_plan if args.plan else render
    sys.stdout.write(draw(report, requirements, _kb.base_date(args.kb), lang))
    return 0


def build_parser():
    parser = argparse.ArgumentParser(prog="report.py", description="Verify and render .legal/report.json.")
    sub = parser.add_subparsers(dest="command", required=True)
    verify = sub.add_parser("verify", help="check a report against the knowledge base; prints a JSON list of issues")
    verify.add_argument("report")
    verify.add_argument("--kb", default=_kb.DEFAULT_KB, help="jurisdiction pack directory (default: bundled ru)")
    verify.add_argument("--sources", help=".legal/sources.json")
    verify.add_argument("--answers", help=".legal/answers.json: turns on the check that sector requirements "
                                          "rest on a sector the owner confirmed")
    verify.add_argument("--select", help=".legal/evidence/select.json: every applicable id needs a row; "
                                         "the reasons cited by planned rows must be select.py's")
    verify.add_argument("--today", help="YYYY-MM-DD (default: today)")
    verify.set_defaults(run=cmd_verify)
    render_parser = sub.add_parser("render", help="render a report as Markdown")
    render_parser.add_argument("report")
    render_parser.add_argument("--kb", default=_kb.DEFAULT_KB, help="jurisdiction pack directory (default: bundled ru)")
    render_parser.add_argument("--lang", choices=sorted(TEXT), help="default: the report's \"lang\", else ru")
    render_parser.add_argument("--plan", action="store_true", help="render the development checklist (.legal/plan.md)")
    render_parser.set_defaults(run=cmd_render)
    calendar_parser = sub.add_parser("calendar", help="print the future norm dates of the roadmap as iCalendar")
    calendar_parser.add_argument("report")
    calendar_parser.add_argument("--kb", default=_kb.DEFAULT_KB, help="jurisdiction pack directory (default: bundled ru)")
    calendar_parser.set_defaults(run=cmd_calendar)
    stamp_parser = sub.add_parser("stamp", help="print the base date and the hashes of the rows' requirements "
                                                "(the report's \"pack\")")
    stamp_parser.add_argument("report")
    stamp_parser.add_argument("--kb", default=_kb.DEFAULT_KB, help="jurisdiction pack directory (default: bundled ru)")
    stamp_parser.add_argument("--select", help=".legal/evidence/select.json of this run: also keeps why the "
                                               "requirements rated n_a had been selected")
    stamp_parser.set_defaults(run=cmd_stamp)
    changes_parser = sub.add_parser("changes", help="compare the previous report's \"pack\" with the pack and "
                                                    "select.json (the report's \"pack_diff\")")
    changes_parser.add_argument("old", help="the previous .legal/report.json")
    changes_parser.add_argument("--kb", default=_kb.DEFAULT_KB, help="jurisdiction pack directory (default: bundled ru)")
    changes_parser.add_argument("--select", required=True, help=".legal/evidence/select.json of this run")
    changes_parser.set_defaults(run=cmd_changes)
    return parser


def main(argv=None):
    args, code = _kb.parse_args(build_parser(), sys.argv[1:] if argv is None else argv)
    if args is None:
        return code
    try:
        return args.run(args)
    except _kb.KbError as exc:
        return _kb.fail(str(exc))


if __name__ == "__main__":
    _kb.setup_stdio()
    sys.exit(main())
