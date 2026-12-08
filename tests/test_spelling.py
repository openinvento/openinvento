"""Spelling and grammar check of the project texts with LanguageTool.

The files listed under `sources` in tests/spelling.yaml are checked: Markdown documents
(documentation and specs) as running text and the frontend language files by their values.
Each source has its own language (de-DE, en-GB, en-US, es, fr). In the language files, values
that equal the English value (not translated) are skipped.

LanguageTool runs as a local server (container), so no text goes to third parties:

    docker run -d --name openinvento-lt -p 8010:8010 \\
      docker.io/erikvl87/languagetool:6.8-dockerupdate-1

or completely (server, test and cleanup) with `docker/test-spelling.sh`.

Environment variables:
    OPENINVENTO_LT_URL       Server address (default http://localhost:8010). IPv6 in
                             brackets, e.g. http://[::1]:8010.
    OPENINVENTO_LT_REQUIRED  "1": the test fails if the server is missing (CI). Otherwise
                             it is skipped locally with a hint.
    OPENINVENTO_LT_TIMEOUT   Seconds to wait for the server to start (default 5).

Exceptions (technical terms, deliberate spellings) are listed in tests/spelling.yaml.
"""
import bisect
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG = yaml.safe_load((Path(__file__).parent / "spelling.yaml").read_text(encoding="utf-8"))
LT_URL = os.environ.get("OPENINVENTO_LT_URL", "http://localhost:8010").rstrip("/")
REFERENCE_LOCALE = ROOT / "frontend" / "src" / "locales" / "en.json"
BATCH = 60  # texts per request
SEP = "\n\n\n"  # separator between the texts of one request (own paragraphs)
SPELLING_RULE = re.compile(r"^(MORFOLOGIK_RULE_.*|.*SPELLER_RULE|.*_SPELLING_RULE|HUNSPELL.*)$")

def make_opener():
    """HTTP opener that ignores the proxy variables of the CI for the local server."""
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


OPENER = make_opener()


def endpoint(base, path):
    """Join server address and path. IPv6 addresses stay in brackets."""
    return base.rstrip("/") + path


def utf16_len(s):
    """Length in UTF-16 units, the way LanguageTool (Java) counts offsets."""
    return len(s.encode("utf-16-le")) // 2


# --- Sources ---------------------------------------------------------------


def source_files():
    """{relative path: language} of all existing, non-excluded sources."""
    excluded = {e["file"] for e in CONFIG.get("exclude") or []}
    files = {}
    for source in CONFIG["sources"]:
        for pattern in source["globs"]:
            for path in sorted(ROOT.glob(pattern)):
                rel = path.relative_to(ROOT).as_posix()
                if path.is_file() and rel not in excluded:
                    files.setdefault(rel, source["lang"])
    return dict(sorted(files.items()))


FILES = source_files()

INLINE_STEPS = [
    (re.compile(r"<!--.*?-->"), ""),
    (re.compile(r"`+[^`]*`+"), "X"),
    (re.compile(r"!\[([^\]]*)\]\([^)]*\)"), r"\1"),
    (re.compile(r"\[([^\]]+)\]\([^)]*\)"), r"\1"),
    (re.compile(r"\[([^\]]+)\]\[[^\]]*\]"), r"\1"),
    (re.compile(r"<https?://[^>]+>"), ""),
    (re.compile(r"https?://\S+"), "Link"),
    (re.compile(r"</?[A-Za-z][^>]*>"), ""),
    (re.compile(r"(\*\*|__|~~)"), ""),
    (re.compile(r"(?<![\w*])\*(?=\S)(.+?)(?<=\S)\*(?![\w*])"), r"\1"),
    (re.compile(r"(?<!\w)_(?=\S)(.+?)(?<=\S)_(?!\w)"), r"\1"),
]
FENCE = re.compile(r"^\s*(```|~~~)")
LIST_MARKER = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
HEADING = re.compile(r"^\s{0,3}#{1,6}\s+")
RULER = re.compile(r"^\s{0,3}([-*_])(\s*\1){2,}\s*$")
TABLE_SEPARATOR = re.compile(r"^\|?[\s:|-]+\|?$")
REFERENCE_DEFINITION = re.compile(r"^\s{0,3}\[[^\]]+\]:\s")
LEADING_NUMBER = re.compile(r"^(\[[ xX-]\]\s+)?(\d+(\.\d+)*[.)]?\s+)?")


def clean_inline(text):
    for pattern, replacement in INLINE_STEPS:
        text = pattern.sub(replacement, text)
    return " ".join(text.split())


def markdown_blocks(source):
    """[(line, text)] of the paragraphs, list items, headings and table cells.

    Front matter, code blocks, comments and link targets are dropped. Wrapped lines
    of a paragraph are joined into one text.
    """
    lines = source.splitlines()
    start_at = 0
    if lines and lines[0].strip() == "---":
        for j in range(1, len(lines)):
            if lines[j].strip() == "---":
                start_at = j + 1
                break
    blocks, current, first = [], [], 0

    def add(line_no, text):
        text = clean_inline(text)
        text = LEADING_NUMBER.sub("", text, count=1)
        if re.search(r"[^\W\d_]{2}", text):
            blocks.append((line_no, text))

    def flush():
        nonlocal current
        if current:
            add(first, " ".join(current))
            current = []

    in_code = in_comment = False
    for n in range(start_at, len(lines)):
        line = lines[n]
        if in_comment:
            in_comment = "-->" not in line
            continue
        if FENCE.match(line):
            flush()
            in_code = not in_code
            continue
        if in_code:
            continue
        if "<!--" in line and "-->" not in line.split("<!--", 1)[1]:
            flush()
            in_comment = True
            continue
        stripped = line.strip()
        if stripped.startswith(">"):
            stripped = stripped.lstrip("> ").strip()
        if not stripped or RULER.match(stripped) or REFERENCE_DEFINITION.match(stripped):
            flush()
        elif stripped.startswith("|"):
            flush()
            if not TABLE_SEPARATOR.match(stripped):
                for cell in stripped.strip("|").split("|"):
                    add(n + 1, cell)
        elif HEADING.match(stripped):
            flush()
            add(n + 1, HEADING.sub("", stripped))
        elif LIST_MARKER.match(line):
            flush()
            current, first = [LIST_MARKER.sub("", line, count=1).strip()], n + 1
        else:
            if not current:
                first = n + 1
            current.append(stripped)
    flush()
    return blocks


def flatten(data, prefix=""):
    """{key path: text} of all text values of a JSON structure."""
    if isinstance(data, dict):
        items = data.items()
    elif isinstance(data, list):
        items = enumerate(data)
    elif isinstance(data, str):
        return {prefix: data}
    else:
        return {}
    result = {}
    for key, value in items:
        result.update(flatten(value, f"{prefix}.{key}" if prefix else str(key)))
    return result


def clean_i18n(text):
    """Remove i18next placeholders and tags, otherwise LanguageTool reports them as errors."""
    text = re.sub(r"\{\{[^}]*\}\}", "X", text)
    text = re.sub(r"\$t\([^)]*\)", "X", text)
    return re.sub(r"</?\d+>", "", text)


def json_texts(source, reference=None):
    """[(key path, text)]. Values equal to the reference value are dropped."""
    result = []
    for key, value in flatten(json.loads(source)).items():
        if reference is not None and reference.get(key) == value:
            continue
        text = clean_i18n(value)
        if re.search(r"[^\W\d_]{2}", text):
            result.append((key, text))
    return result


def file_texts(rel):
    """[(location, text)] of a source file."""
    source = (ROOT / rel).read_text(encoding="utf-8")
    if rel.endswith(".json"):
        reference = None
        if (ROOT / rel).resolve() != REFERENCE_LOCALE.resolve() and REFERENCE_LOCALE.exists():
            reference = flatten(json.loads(REFERENCE_LOCALE.read_text(encoding="utf-8")))
        return json_texts(source, reference)
    return [(f"line {line}", text) for line, text in markdown_blocks(source)]


# --- LanguageTool ----------------------------------------------------------


@pytest.fixture(scope="session")
def languagetool():
    """Check function against the LanguageTool server, with a cache across all files."""
    deadline = time.monotonic() + float(os.environ.get("OPENINVENTO_LT_TIMEOUT", "5"))
    while True:
        try:
            with OPENER.open(endpoint(LT_URL, "/v2/languages"), timeout=5) as resp:
                if resp.status == 200:
                    break
        except (urllib.error.URLError, OSError) as exc:
            if time.monotonic() >= deadline:
                msg = f"LanguageTool at {LT_URL} is not reachable ({exc})"
                if os.environ.get("OPENINVENTO_LT_REQUIRED") == "1":
                    pytest.fail(msg)
                pytest.skip(msg + ". See the header of tests/test_spelling.py for how to start it")
            time.sleep(2)

    disabled = ",".join(r["rule"] for r in CONFIG.get("disabled_rules") or [])
    cache = {}

    def request(lang, text):
        body = {"text": text, "language": lang}
        if disabled:
            body["disabledRules"] = disabled
        data = urllib.parse.urlencode(body).encode("utf-8")
        with OPENER.open(endpoint(LT_URL, "/v2/check"), data, timeout=300) as resp:
            return json.load(resp)["matches"]

    def prefetch(items):
        """Check all not yet checked (language, text) pairs in bundles.

        One call per language and block instead of per text: the texts are joined as
        separate paragraphs and the findings are distributed back via the offsets.
        """
        todo = {}
        for lang, text in items:
            if (lang, text) not in cache:
                todo.setdefault(lang, []).append(text)
                cache[(lang, text)] = []
        for lang, batch in todo.items():
            for start in range(0, len(batch), BATCH):
                chunk = batch[start:start + BATCH]
                # Line breaks as paragraphs: list lines without a final period would
                # otherwise be one sentence, and LanguageTool reports wrong capitalization.
                parts = [t.replace("\n", "\n\n") for t in chunk]
                offsets, pos = [], 0
                for part in parts:
                    offsets.append(pos)
                    pos += utf16_len(part) + utf16_len(SEP)
                joined = SEP.join(parts)
                units = joined.encode("utf-16-le")
                for m in request(lang, joined):
                    i = bisect.bisect_right(offsets, m["offset"]) - 1
                    s = m["offset"] * 2
                    e = s + m["length"] * 2
                    cache[(lang, chunk[i])].append({
                        "rule": m["rule"]["id"],
                        "match": units[s:e].decode("utf-16-le"),
                        "after": units[e:e + 6].decode("utf-16-le", errors="ignore"),
                        "message": m["message"],
                        "replacements": [x["value"] for x in m.get("replacements", [])[:3]],
                    })

    def check(lang, text):
        prefetch([(lang, text)])
        return cache[(lang, text)]

    check.prefetch = prefetch
    return check


WORDS = set(CONFIG.get("words") or [])
IGNORE = {(i["file"], i["rule"], i["match"]) for i in CONFIG.get("ignore") or []}


def is_allowed(rel, match):
    # Inline code is replaced by the placeholder X. "a"/"an" before it depends on the
    # code, not on the placeholder, so the article rule cannot judge it.
    if match["rule"] == "EN_A_VS_AN" and re.match(r"\s*X\b", match.get("after", "")):
        return True
    if SPELLING_RULE.match(match["rule"]) and match["match"] in WORDS:
        return True
    return (rel, match["rule"], match["match"]) in IGNORE


@pytest.mark.parametrize("rel", sorted(FILES))
def test_spelling_and_grammar(rel, languagetool):
    lang = FILES[rel]
    problems = []
    entries = file_texts(rel)
    languagetool.prefetch([(lang, text) for _, text in entries])
    for where, text in entries:
        for m in languagetool(lang, text):
            if not is_allowed(rel, m):
                problems.append(
                    f"{rel} {where} [{lang}] {m['rule']}: \"{m['match']}\" - {m['message']}"
                    + (f" Suggestion: {', '.join(m['replacements'])}" if m["replacements"] else "")
                )
    assert not problems, (
        f"{len(problems)} finding(s) in {rel}. Fix the text or add an exception in "
        "tests/spelling.yaml:\n" + "\n".join(problems)
    )


# --- Checks without a server -------------------------------------------------


def test_sources_present():
    """The core documents and all four language files are really checked."""
    for rel in ("README.md", "frontend/src/locales/en.json", "frontend/src/locales/de.json"):
        assert rel in FILES, f"{rel} is not checked, review sources in tests/spelling.yaml"
    assert FILES["frontend/src/locales/es.json"] == "es"
    assert FILES["frontend/src/locales/fr.json"] == "fr"


def test_exceptions_valid():
    """The exception list is unique and refers only to existing files."""
    words = CONFIG.get("words") or []
    assert len(words) == len(set(words)), "duplicate entries in words"
    assert words == sorted(words, key=str.casefold), "please sort words alphabetically"

    def exists(rel):
        return (ROOT / rel).is_file()

    for entry in CONFIG.get("ignore") or []:
        assert set(entry) == {"file", "rule", "match", "reason"}, entry
        assert exists(entry["file"]), f"unknown file in ignore: {entry['file']}"
        assert entry["reason"].strip(), entry
    for entry in CONFIG.get("exclude") or []:
        assert set(entry) == {"file", "reason"} and entry["reason"].strip(), entry
        assert exists(entry["file"]), f"unknown file in exclude: {entry['file']}"
    for entry in CONFIG.get("disabled_rules") or []:
        assert set(entry) == {"rule", "reason"} and entry["reason"].strip(), entry


def test_markdown_blocks():
    source = (
        "---\ntitle: x\n---\n# Title\n\nFirst sentence runs\nover two lines.\n\n"
        "```\ncode block\n```\n- Item with `code` and [link](https://example.org)\n"
        "  continuation.\n- [ ] 1.2 Task\n\n| A | B |\n| --- | --- |\n| one | two |\n"
        "<!-- Comment\nover lines -->\nEnd with **bold**.\n"
    )
    assert markdown_blocks(source) == [
        (4, "Title"),
        (6, "First sentence runs over two lines."),
        (12, "Item with X and link continuation."),
        (14, "Task"),
        (18, "one"),
        (18, "two"),
        (21, "End with bold."),
    ]


def test_json_texts_skips_untranslated():
    reference = flatten({"a": "Save", "b": "Cancel", "c": {"d": ["One"]}})
    source = json.dumps({"a": "Save", "b": "Abbrechen {{name}}", "c": {"d": ["Eins <0>x</0>"]}})
    assert json_texts(source, reference) == [("b", "Abbrechen X"), ("c.d.0", "Eins x")]


def test_endpoint_with_ipv6():
    for base, host in (("http://[::1]:8010", "::1"), ("http://[2001:db8::1]:8010/", "2001:db8::1")):
        url = endpoint(base, "/v2/check")
        parts = urllib.parse.urlsplit(url)
        assert parts.hostname == host
        assert parts.port == 8010
        assert parts.path == "/v2/check"
    assert endpoint("http://localhost:8010/", "/v2/languages") == "http://localhost:8010/v2/languages"


def test_article_before_placeholder_is_allowed():
    """Inline code becomes the placeholder X, so "a/an" before it says nothing about the text."""
    placeholder = {"rule": "EN_A_VS_AN", "match": "a", "after": " X model"}
    real_word = {"rule": "EN_A_VS_AN", "match": "a", "after": " apple"}
    assert is_allowed("README.md", placeholder)
    assert not is_allowed("README.md", real_word)


def test_markdown_sources_use_american_english():
    """Spec spelling-grammar-check 1.2: all Markdown sources, specs included, are en-US."""
    languages = {
        pattern: source["lang"]
        for source in CONFIG["sources"]
        for pattern in source["globs"]
        if pattern.endswith(".md")
    }
    assert "specs/**/*.md" in languages
    wrong = {pattern: lang for pattern, lang in languages.items() if lang != "en-US"}
    assert not wrong, f"Markdown sources must be checked as en-US: {wrong}"


def test_generated_files_are_excluded():
    """Spec spelling-grammar-check 1.5: generated license lists are not checked."""
    assert "frontend/THIRD_PARTY_LICENSES.md" not in FILES


def test_words_apply_only_to_spelling_rules():
    """Spec spelling-grammar-check 4.2: a word in words does not hide a grammar finding."""
    word = min(WORDS)
    assert is_allowed("README.md", {"rule": "MORFOLOGIK_RULE_EN_US", "match": word})
    assert is_allowed("frontend/src/locales/de.json", {"rule": "GERMAN_SPELLER_RULE", "match": word})
    assert not is_allowed("README.md", {"rule": "EN_A_VS_AN", "match": word})


def test_ignore_applies_only_to_its_file():
    """Spec spelling-grammar-check 4.3: an ignore entry allows one finding in one file."""
    entry = (CONFIG.get("ignore") or [])[0]
    finding = {"rule": entry["rule"], "match": entry["match"]}
    assert is_allowed(entry["file"], finding)
    assert not is_allowed("README.md", finding)


def test_offsets_count_utf16_units():
    """Spec spelling-grammar-check 3.4: offsets are counted like Java (UTF-16)."""
    assert utf16_len("abc") == 3
    assert utf16_len("äöü") == 3
    assert utf16_len("😀") == 2


def test_requests_bypass_proxies(monkeypatch):
    """Spec spelling-grammar-check 2.3: the local server is never reached through a proxy."""
    monkeypatch.setenv("http_proxy", "http://proxy.example:3128")
    monkeypatch.setenv("HTTP_PROXY", "http://proxy.example:3128")
    opener = make_opener()
    assert not [h for h in opener.handlers if getattr(h, "proxies", None)]


def test_config_is_tool_neutral():
    """Specs live in `specs/`: the configuration refers to no tool-specific directory."""
    text = (ROOT / "tests" / "spelling.yaml").read_text(encoding="utf-8")
    assert ".kiro" not in text
    assert "tasks.md" not in text
