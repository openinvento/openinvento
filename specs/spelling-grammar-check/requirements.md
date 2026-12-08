# Requirements Document

## Introduction

This specification describes the automatic spelling and grammar check of the project texts with LanguageTool. It covers the documentation, the specifications and the frontend translations in `frontend/src/locales`. The check is a `pytest` test (`tests/test_spelling.py`) with its configuration in `tests/spelling.yaml`. It runs locally in a container and in the CI.

The check is a development tool. It has no API access and no error codes, because it is not part of the application. It does not change the behavior of the API or the frontend. Real errors it finds are fixed in the texts.

## Glossary

- **Check**: The test `tests/test_spelling.py` together with `tests/spelling.yaml`.
- **Server**: A local LanguageTool server in a container.
- **Source**: A file the Check reads, with the language it is checked in.
- **Finding**: A match that LanguageTool reports for a text.
- **Exception**: An entry in `words`, `ignore`, `disabled_rules` or `exclude` in `tests/spelling.yaml`.
- **Placeholder**: The letter `X` that replaces inline code and i18next variables before the check.

## Requirements

### Requirement 1: Sources and languages

**User Story:** As a maintainer, I want every text file to be checked in its own language, so that findings are relevant and translations are covered.

#### Acceptance Criteria

1. THE Check SHALL read its Sources from `sources` in `tests/spelling.yaml`, as glob patterns relative to the repository root with one language per entry.
2. THE Check SHALL check all Markdown Sources, including `specs/**/*.md`, as American English (`en-US`).
3. THE Check SHALL check `frontend/src/locales/en.json` as `en-US`, `de.json` as `de-DE`, `es.json` as `es` and `fr.json` as `fr`.
4. WHEN a value in a non-English language file equals the value in `en.json`, THE Check SHALL skip it as not yet translated.
5. THE Check SHALL skip files listed under `exclude`, such as the generated `frontend/THIRD_PARTY_LICENSES.md`.
6. WHERE a Source file does not exist, THE Check SHALL check the remaining Sources without failing.

### Requirement 2: Local server only

**User Story:** As a maintainer, I want no project text to leave the machine or the CI runner, so that unpublished specifications stay private.

#### Acceptance Criteria

1. THE Check SHALL send texts only to the Server configured in `OPENINVENTO_LT_URL` (default `http://localhost:8010`) and never to the public LanguageTool API.
2. THE Check SHALL accept the Server address as a host name, an IPv4 address or an IPv6 address in square brackets (for example `http://[::1]:8010`).
3. THE Check SHALL ignore the proxy variables of the environment when it calls the Server.
4. THE CI job and the local script SHALL use the image `docker.io/erikvl87/languagetool` with an exactly pinned tag and a Java heap of 1 GB (`Java_Xmx=1g`).

### Requirement 3: Findings fail the check

**User Story:** As a contributor, I want a clear report of every finding, so that I can fix the text or add a justified Exception.

#### Acceptance Criteria

1. WHEN a Finding is not allowed by an Exception, THE Check SHALL fail for the Source and report the file, the line or translation key, the language, the rule, the matched text, the message and up to three suggestions.
2. WHILE `OPENINVENTO_LT_REQUIRED` is `1`, IF the Server is not reachable within `OPENINVENTO_LT_TIMEOUT` seconds, THEN THE Check SHALL fail.
3. WHILE `OPENINVENTO_LT_REQUIRED` is not `1`, IF the Server is not reachable, THEN THE Check SHALL skip with a hint on how to start it.
4. THE Check SHALL bundle texts into few requests and assign each Finding to its text by offsets counted in UTF-16 units, as LanguageTool reports them.

### Requirement 4: Exceptions

**User Story:** As a maintainer, I want Exceptions to be narrow and justified, so that the Check does not hide real errors.

#### Acceptance Criteria

1. THE Check SHALL turn off every rule in `disabled_rules` for all texts, and each entry SHALL have a reason.
2. THE Check SHALL allow a term in `words` only for the spelling rules, not for grammar or style rules.
3. THE Check SHALL allow an `ignore` entry only for its own file, rule and matched text, and each entry SHALL have a reason.
4. THE Check SHALL fail IF `words` contains duplicates or is not sorted alphabetically (case-insensitive), IF an `ignore` or `exclude` entry has other fields than defined, or IF it refers to a file that does not exist.
5. THE configuration SHALL refer to no tool-specific directory and to no list of tasks.

### Requirement 5: Text extraction

**User Story:** As a contributor, I want markup, code and placeholders to be left out, so that only real prose is checked.

#### Acceptance Criteria

1. THE Check SHALL leave out front matter, fenced code blocks, HTML comments, HTML tags and link targets of Markdown Sources, and join the wrapped lines of a paragraph.
2. THE Check SHALL check headings, list items and table cells of Markdown Sources as texts of their own.
3. THE Check SHALL replace inline code and i18next variables (`{{name}}`, `$t(...)`) with the Placeholder and remove i18next tags (`<0>`, `</0>`).
4. THE Check SHALL not report the article rule (`EN_A_VS_AN`) directly before the Placeholder, because the article depends on the replaced code.

### Requirement 6: Running the check

**User Story:** As a contributor, I want to run the same check locally as in the CI, so that a pull request does not fail on texts.

#### Acceptance Criteria

1. THE repository SHALL provide `docker/test-spelling.sh`, which starts the Server and the Check in containers on a private network and removes both afterward, with either supported container engine.
2. THE CI workflow `.github/workflows/ci.yml` SHALL run the Check in the job `spelling-ci` with the Server as a service container and `OPENINVENTO_LT_REQUIRED=1`.
3. THE Check SHALL pin its Python dependencies exactly in `tests/requirements.txt`.
4. `CONTRIBUTING.md` SHALL describe how to run the Check and how to maintain the Exceptions.
5. Before every pull request that changes texts, THE contributor SHALL run the Check.
