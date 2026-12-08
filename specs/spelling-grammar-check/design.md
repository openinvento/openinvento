# Design Document

## Overview

The Check is one `pytest` module with a YAML configuration and a local LanguageTool server. It checks Markdown files and i18next language files.

## Architecture

| File | Task |
| --- | --- |
| `tests/test_spelling.py` | Collects the texts, bundles them, queries the Server and evaluates the Findings. |
| `tests/spelling.yaml` | Sources, `exclude`, `disabled_rules`, `words`, `ignore`. |
| `tests/requirements.txt` | `pytest` and `pyyaml`, pinned exactly. |
| `docker/spelling-test.Containerfile` | Python 3.14 image with the pinned dependencies. The repository is mounted read-only at run time. |
| `docker/test-spelling.sh` | Creates a private network, starts the Server, runs the Check and cleans up. |
| `.github/workflows/ci.yml` (job `spelling-ci`) | Runs the Check with the Server as a service container. |

## Components and Interfaces

### Sources (Requirement 1)

`source_files()` expands the globs from `sources` and returns `{path: language}`. The first matching entry wins. Missing files are skipped. `file_texts(path)` returns `(location, text)` pairs: line numbers for Markdown, translation keys for JSON. For JSON files other than `en.json`, values equal to the English value are skipped.

### Server access (Requirement 2)

`make_opener()` builds a `urllib` opener with an empty `ProxyHandler`, so proxy variables do not apply. `endpoint(base, path)` appends the API path to the configured address and keeps IPv6 brackets. In the CI, the service publishes port 8010 and the Check uses `http://localhost:8010`, which resolves to IPv4 and IPv6.

### Bundling and offsets (Requirement 3)

Up to 60 texts per language are joined with blank lines into one request. Single line breaks become paragraph breaks. LanguageTool reports offsets in UTF-16 units. `utf16_len()` and `bisect` assign each Finding to its text. Each Finding stores the rule, the matched text, the message, three suggestions and the six UTF-16 units after the match.

### Exceptions (Requirement 4)

`is_allowed(path, finding)` allows a Finding when the article rule hits the Placeholder, when a spelling rule (`MORFOLOGIK_RULE_*`, `*SPELLER_RULE`, `*_SPELLING_RULE`) reports a term from `words`, or when `(path, rule, match)` is in `ignore`. Rules that compare texts across bundle boundaries are turned off in `disabled_rules`, because their results depend on the bundling.

### Text extraction (Requirement 5)

`markdown_blocks()` walks the lines and tracks fenced code and multi-line comments. `clean_inline()` removes links, emphasis and tags and replaces inline code with `X`. `clean_i18n()` does the same for i18next variables and tags.

### Running the check (Requirement 6)

`docker/test-spelling.sh` uses the container engine given in `CONTAINER_ENGINE`. Without it, the script uses the first supported engine that it finds and stops with a message when there is none.

## Error Handling

Without a Server, the fixture skips locally and fails when `OPENINVENTO_LT_REQUIRED=1`. A Server that runs out of memory stops answering, which shows up as an unreachable Server. The heap setting of 1 GB prevents this.

## Testing Strategy

Tests without a Server cover the configuration (languages, exclusions, Exceptions, no tool-specific paths), the text extraction, the offsets, the proxy bypass and the IPv6 address. The per-file test `test_spelling_and_grammar` needs the Server and runs in `docker/test-spelling.sh` and in the CI.
