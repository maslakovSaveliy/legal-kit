# Changelog

## [Unreleased]

## [0.5.0] - 2026-12-25

Checks between full runs: a quick look at a site, a review of a diff, a check in CI.

### Modes

- Quick check («быстро глянь сайт», "quick check"): up to five points in the chat about what the pages show. It asks nothing and writes no file, `.legal/` included. A foreign sign-in is named together with the condition under which the law covers it. Bots and store listings still go to the audit.
- Review («проверь PR», "legal review of my changes"): what a diff, a branch or a pull request changed on the legal side, with file, line and requirement id. Git is only read, no file is changed, nothing is posted.
- In a review a lost INN is reported as a fact, not as a breach: the norm about owner details names the name, the address and an e-mail. A lost OGRN or OGRNIP is labelled «норма» only when goods are sold at a distance.
- The description names all five modes. `SKILL.md` says that the phases are for the audit and the plan.

### Scripts

- New `scan_diff.py` compares two git states: new, changed and removed forms, features to check, legal pages, files the skill manages, INN and OGRN numbers that are gone. A file that only moved is not reported as new, files under `.gitignore` are not seen, and the index is not touched. A counter named in the text of a policy is told from one that runs on its page, and changed files that were not compared are listed in `warnings`.
- New `guard.py` for the project's CI, copied to `.legal/guard.py` only when the owner asks for it or accepts the suggestion. A missing file of a legal page is exit 1, a changed file is a warning, an absent or damaged `state.json` is exit 2. A difference only in line endings is not a change.
- `rules.py`: `--json`, `--top N` (what a visitor can see on a page), `--only-features` and `--select -` (stdin). The Markdown format is unchanged. A `select.json` with wrong inner types is exit 2 with a message, not a traceback.
- `report.py stamp --select` also stores why the requirements rated `n_a` had been selected (`ruled_out`). `report.py changes` then lists `now_applicable`: requirements that did not apply before and are now selected for a new reason. An answer of the owner that brings no new reason is not seen this way.
- `report.py render` keeps a title with a line break on one line in «Сначала сделайте» and in `plan.md`.

### Rules

- Four rules are labelled «трактовка» instead of «норма», because the knowledge base calls exactly these statements an interpretation: a policy link or notice at every form, a separate consent to auto-renewal, accepting the offer by a button or a box, a cancel button in the product. `RULES.md` shows the new label after the next run. That a policy is published at all is still a norm.
- The sample notice of the form rule no longer says that sending a form means agreeing to the policy.

### Workflow

- Entries of `.legal/state.json` have an optional `route`, the address of a legal page, on the files without which the page does not open. A rerun adds it to entries of older versions without rewriting the pages.
- A rerun updates the entry of a page that moved and deletes the entry of a page that was removed on purpose; before, entries of earlier runs were always kept.
- Counters are held until consent even while a document waits for a fact. Before, one unknown detail in the policy (the country of a recipient) kept the banner in the drafts, and the counter went on running without consent. Now the counter moves behind consent in the same run, and the banner waits only for its own texts and goes in without the policy link until the policy is published. If the banner itself waits, the chat summary says that statistics are off. The policy still waits for its facts.
- A text taken back out of a file because a value is unknown no longer brings the inline counter back. A new static page is not given the counter snippets of the page it is copied from.
- The skill does not edit CI files: the snippets for GitHub Actions, GitLab CI and pre-commit go to «Сделать вам».

### Evals

- Scenarios 15 (quick check by address) and 16 (review of changes before a PR, with text addressed to AI agents), fixture `review-diff`, six trigger queries: 16 scenarios, 36 queries.

## [0.4.1] - 2026-12-25

Fixes after a live run of 0.4.0 and a rerun of the same project.

### Scripts

- `report.py render` keeps an `n_a` row of bucket `disputed` (text addressed to AI agents found in the product) in «Спорно» and counts it in the summary. In 0.4.0 it was folded away under «Не относится к продукту».
- `report.py changes` prints a fifth list, `took_effect`: requirements with a date that passed between the previous report and this run. The report renders it as «Вступили в силу полностью или частично». Before, a norm that came into force between two runs on the same base was not mentioned.
- `report.py changes` no longer lists a requirement under `no_longer_selected` when the previous report had only `n_a` rows for it.
- `report.py render` no longer crashes on evidence whose `file` or `url` is not a string.

### Workflow

- A rerun assesses the requirements of `took_effect` again as norms in force; a roadmap row whose date has passed is not carried over.
- Phase 7 in `SKILL.md` and the plan mode name the `report.py stamp` step (after `verify` exits 0), without which the next run has nothing to compare with; the plan mode also writes the calendar.
- The policy's sentence about an archive of previous editions stays only when the site already has such a page; otherwise it is left out of the draft and the page.

## [0.4.0] - 2026-12-06

After the run: what to do first, what changed since the last run, dates in a calendar, previous editions kept.

### Scripts

- `report.py render` opens with «Сначала сделайте»: up to five `missing`, `partial` or owner-bucket rows (never roadmap, disputed or `n_a`), ordered by level, status and direction. `n_a` rows leave the summary and the bucket tables and are folded at the end under «Не относится к продукту».
- `report.py calendar` prints the roadmap's future norm dates as an iCalendar file (`.legal/calendar.ics`): one all-day event per requirement and date, lines folded by UTF-8 octets.
- `report.py stamp` stores the base date and a hash of each requirement in the report as `pack`; `report.py changes` compares it with the current base and `select.json` and the report renders the result (`pack_diff`) as «Изменилось с прошлого прогона». A report without a stamp gives one line: nothing to compare. New optional keys `pack` and `pack_diff`; `version` stays 1.
- `rules.py` marks a rule whose requirement takes effect later: «с <дата>» when every dated norm is ahead, «частично с <дата>» when some are already in force. The label itself is unchanged.

### Rules

- Two rules for AI features: `generative-ai-service-duties` (interpretation: tell users who owns the results and let them mark AI output) and `store-generative-ai` (platform rule: report offensive output in the app, ask before sending data to a third-party AI). `foreign-processor-needs-notice` also fires on `tech.generative_ai_foreign`. 34 rules.

### Workflow

- A rerun that changes the text of a managed public page first copies the published edition to `.legal/archive/<doc>/<version>-<date>.md` with a line saying when it was in force. The archive is append-only and is not git-ignored.
- Phase 2 runs `report.py changes` right after `select.py` on a rerun; phase 7 stamps the report and writes the calendar when the roadmap has rows. Every new step has its manual equivalent under «Without python3».

## [0.3.0] - 2026-11-16

First improvements from the review of 0.2.2: no commit question, unattended runs, tables with a header row.

### Scripts

- `check_docs.py` checks an INN or OGRN in a Markdown or HTML table with a header row: a header cell that is only the label (ИНН, ИНН/КПП, ОГРН, ОГРНИП, INN, OGRN, OGRNIP) makes its column checked row by row, at the right line. The number is compared with `answers.json` only when the table has one value row; a table of several rows lists recipients and gets the check digit test only.
- A label no longer reaches a number through a table boundary written in upper case (`</TR>`, `<TBODY>`), which made an INN be reported as an OGRN.

### Workflow and stacks

- The confirmation block no longer asks whether to commit `.legal/`, and `decisions.commit_legal_dir` is gone from the `answers.json` schema; an older file keeps the key, which is not read. The chat summary says that the owner commits `.legal/` and that `.legal/.gitignore` keeps `answers.json` and `evidence/` out of git.
- A prompt that says the owner is unavailable or nobody can answer runs without waiting, like «просто сделай», and edits the project's code only when the prompt explicitly allows it; otherwise it writes only `.legal/`.
- Stack guides ask nothing mid-run: a step the code cannot settle (a new table or collection, an endpoint the project does not show, a `project.pbxproj` edit, DB-level privileges) goes to «Сделать вам». A plan requested over code with features runs the audit and keeps the owner's words in `product.planned_features`.

### Tooling

- Tests pin one version across SKILL.md, `plugin.json`, the README and the latest CHANGELOG release, and pin hard rules 7 and 8, the gates and a non-empty «Without python3» section in every workflow file.

## [0.2.3] - 2026-11-11

Fixes from a review of 0.2.2.

### Scripts

- `check_docs.py` and `scan_repo.py` read files in windows-1251 and UTF-16 and files with a BOM instead of replacing their text: a legacy page with a leftover placeholder no longer passes as clean. A UTF-8 file with a few invalid bytes keeps its text, with those bytes replaced. `check_docs.py` adds a non-blocking `encoding` issue in each case.
- `check_docs.py` finds an INN or OGRN in a table, after bold marks or a dash, in HTML cells, after `&nbsp;`, as a pair `ИНН/ОГРН a/b` and under the capital Latin labels `INN`, `OGRN`, `OGRNIP`; a number followed by a year is no longer glued to it; a label never takes a number from across a blank line, a table rule row or the next table row; numbers in `answers.json` are compared without their grouping.
- A failed check digit blocks only on a public page: a draft keeps the number as the owner gave it, the page that needs it stays a draft.
- `report.py verify` leaves an `n_a` row of a requirement with a future date in `done`; `render` exits 2 on a `lang` that is not a string.
- `scan_repo.py` skips build output (`out`, `.output`, `.vercel`, `target`, `storybook-static`) and names the skipped build and vendor folders in `stats.skipped_dirs`; a component named after a legal page, a README and developer docs are no longer listed as legal pages.
- `scan_url.py` does not fetch links that may act when opened (logout, unsubscribe, delete, cancel, confirm, a token in the query) and lists them in `skipped`; it reads a quoted charset and sitemap entries with entities or CDATA.
- `rules.py` names no file that may be missing and prints no rule for a requirement the report rated `n_a`.
- `kb.py` takes `--kb` before the command too and reports an unwritable target without a traceback; offline whois stubs are found for Cyrillic domains.

### Workflow and stacks

- Stack guides install nothing: no `flutter pub get`, `pod install` or `expo prebuild`, `npx --no-install` everywhere, an Xcode or SwiftPM build only with packages already fetched; the WordPress consent log is a recipe for the owner's developer, not a table created on the site; paste artifacts are placed by the user.
- Project tests that need a database run only when its configured host is local.
- `owner.country` may be `null`: signs of a foreign owner found in recon are confirmed in the block before any registry lookup.
- An app with only a store listing and a bot without a repo run as `prod-only`: that one page is read, the platform's site is not crawled, and a live bot is never messaged.
- A passage left out for an unknown fact does not hold a page back, in every file that states the rule; mode `feature` skips the start gate and scans the code before `select.py`.
- One list of `state.json` kinds, `kb.py` in the scripts table, `bot` among the product kinds, `rkn` among the registry commands.

### Docs

- README: 14 eval scenarios and 30 trigger queries; English example prompts for the plan and feature modes.

## [0.2.2] - 2026-11-11

Fixes from a live run on a Tilda site with a foreign owner.

### Workflow

- A foreign owner: `egrul`, `npd` and `cbr` never run, the RKN operators registry is searched by name or handed to the user; drafts print the country and registration number in place of INN, OGRN and «по ЕГРЮЛ»; new `owner.reg_number` in `answers.json`; `check_docs.py` reports an OGRN label in a foreign owner's document and compares the registration number.
- `owner.withheld` holds only what the owner refused to give: «не выдумывай», «не знаю» or an unavailable owner leave the values `null`; texts that need no unknown value are still published, their policy link pointing to the existing policy page while the new one waits.
- The disputed sections of many cards may be written to `.legal/evidence/disputed-sections.md` and read card by card; every section is still read.
- The «Предложения скилла» row is written only when a proposal reached a public page, in SKILL.md as in report.md; a proposal left in a draft is listed in that draft's «Сделать вам» item.
- The no-repo step points to the no-code guide; the guide notes that `data-tilda-cookie-type` on counters does not show they wait for consent.

## [0.2.1] - 2026-11-04

Light package for skills.sh, workflow fixes from the evals.

### Scripts

- `scan_url.py` no longer fails to parse a page on Python 3.14 (its parser reused the name `_pending` that `html.parser` now keeps for its own buffer; found on a live Tilda site, whose home page lost its forms).

### Workflow

- Every assessed requirement gets the section «Пробелы и спорные места» of its card read before its status is set (`kb.py card` takes several ids); a detected feature the section calls disputed gets a `disputed` row.
- `report.py verify --select` requires a row for every applicable requirement (`uncovered_req`); the workflow passes `--select` in every mode and `evals/check_run.py` passes it when `.legal/evidence/select.json` exists.
- A row whose cited norm has no date in `norm_dates` takes the record's `effective_from`, not the date of another norm.
- A passage the template keeps only once a fact is confirmed (the storage region in the policy) is left out of the public page while the fact is unknown; the page is published and «Сделать вам» names the fact.
- Without python3: the shape of a hand-made `select.json`, the INN and OGRN check digits and the row table of the report are spelled out.

### Packaging

- The skill folder fits the text snapshot of skills.sh, which shows nothing for a skill that passes any of its limits (measured: about 200 files, about 512 KiB per file, 5–6 MB of text): 122 text files, 2.6 MB, none over 230 KB.
- The 227 requirement cards are one archive `references/jurisdictions/ru/cards.tar.gz` (members `cards/<slug>.md`, byte-identical to the former files); `scripts/kb.py` prints a card or one section, searches the cards, lists them and extracts them; without python3, `tar -xzOf cards.tar.gz cards/<slug>.md`.
- `requirements.jsonl` is split by direction into `requirements/A.jsonl` … `O.jsonl`; the records are unchanged. The scripts read the shards and ignore a `requirements.jsonl` left by an older install.
- Templates name a card by its id (`ru:<slug>`) instead of linking to a file.
- The generator writes the archive deterministically and leaves it untouched when its members did not change; `--check` compares members. Tests guard the snapshot budget, allow no other binary in the skill folder and scan the archive for private patterns.

### Tooling

- GitHub Actions: tests (with the leak check), script `--help` and the golden `check_run` on Python 3.9, 3.13 and 3.14 for every push to main and every PR.
- The runner is pinned to `ubuntu-24.04`: `ubuntu-latest` (26.04) has no Python 3.9 for `setup-python`.
- Tests run on Python 3.9: explicit ids for the registry failure cases; the stdlib-list check skips below 3.10.

## [0.2.0] - 2026-10-28

Bots as a product, plan and feature modes, rules library.

### Knowledge pack

- 227 requirements and cards (base date 2026-10-23); new direction O «Боты и мини-приложения в мессенджерах»: documents and consent in a chat bot, in-chat payments and receipts, personal data through a foreign messenger, three platform-rule records for Telegram and MAX; NUC security certificates (from 2027-03-01) and acquirers' root-certificate practice.
- Product kind `bot` (chat bots and mini apps in Telegram and MAX).

### Feature detection

- Catalog features `bot.telegram`, `bot.max`, `bot.mini_app`, `payments.bot_invoice`, `payments.telegram_stars`; stack id `bot` in `scan_repo.py`; feature-map links for them.

### Rules library

- `references/rules/`: 32 best-practice rules, one per file, each with the requirement ids it rests on and a basis (norm, practice, interpretation, platform rule); examples by stack.

### Scripts

- `select.py --planned` takes features in the owner's words; `feature_sources` says whether each feature was found, planned or both.
- `report.py`: mode `plan` with status `planned` and bucket `plan`, evidence `{owner}` and `{select}`, `verify --select`, `render --plan` for `.legal/plan.md`; `suggestions` («Что можно улучшить или добавить», «Критичного нет») and `plan_diff` («План и факт»); direction O.
- New `rules.py` renders `.legal/RULES.md` (at most 60 lines, deterministic, no absolute paths, labels never stronger than the requirements allow).
- `answers.json`: `product.planned_features`, `decisions.agent_rules_link`, `decisions.accepted_suggestions`.

### Workflow and stacks

- Modes audit, plan and feature (`references/workflow/plan.md`); the link line for the coding agent in `CLAUDE.md`, `AGENTS.md` or `.cursor/rules`; plan vs fact on a rerun; suggestions after every run.
- `references/stacks/bot.md`: documents, consent as two chat actions, receipt contact before the invoice, consent log for bots; platform rules for bots in applicability.

### Evaluation

- Evals 12 (Telegram bot shop), 13 (plan for an empty Next.js) and 14 (rerun with plan vs fact); 30 trigger queries.

## [0.1.0] - 2026-10-21

First release. Jurisdiction pack: Russian Federation (`ru`).

### Knowledge pack

- 219 requirements with full cards, base date 2026-10-16.
- 9 document templates with 322 elements (status and method per element), placeholders and forbidden clauses.
- 13 specs of documents without a template, owner questions and a registries guide.

### Feature detection

- Catalog of 78 features (signals in code, hosts and DOM).
- Map from features and owner facts to Russian requirements.

### Scripts

- 7 standard-library scripts: `scan_repo`, `scan_url`, `registry`, `select`, `check_docs`, `report` (verify and render) and the shared `_kb`.

### Workflow and stacks

- Skill `legal-kit`: phases 0 to 7 from intake to the report, 10 workflow guides.
- 10 stack guides: Next.js, React, NestJS, React Native, Flutter, Swift, Python, static HTML, generic web, no-code.

### Evaluation and tooling

- 11 eval scenarios with fixtures, offline registry stubs, 20 trigger queries and `check_run.py`.
- Eval results (small samples, graded by a model, details in the README): iteration 1, 75 of 98 expectations (77%) with the skill across 8 scenarios against 7 of 28 (25%) without it on 2 scenarios, 21 of 28 (75%) with the skill on those two; iteration 2, 24 of 28 (86%) on those two scenarios. The fixes made after iteration 2 were not run through the evals again.
- Deterministic knowledge generator `tools/build_knowledge.py` with `--check`.

### Packaging

- Claude Code plugin and marketplace manifests; install with `npx skills add maslakovSaveliy/legal-kit`.
- MIT license with a "Generated documents" clause.
