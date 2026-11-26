import pytest
from aodev_core.memory_redaction import MemoryRedactor, redact_memory_text

_OPENAI_KEY = "sk-proj-" + "x" * 24
_GITHUB_TOKEN = "ghp_" + "y" * 36
_JWT = "eyJ" + "a" * 8 + ".eyJ" + "b" * 8 + "." + "c" * 20
_KEY_BLOCK = "-----BEGIN RSA PRIVATE KEY-----\nfixture\n-----END RSA PRIVATE KEY-----"


@pytest.mark.parametrize(
    ("text", "expected", "kind"),
    [
        (f"API key {_OPENAI_KEY}.", "API key [REDACTED:api-key].", "api-key"),
        ("AWS AKIAABCDEFGHIJKLMNOP", "AWS [REDACTED:api-key]", "api-key"),
        (f"token {_GITHUB_TOKEN}", "token [REDACTED:token]", "token"),
        (f"Bearer {_JWT}", "Bearer [REDACTED:token]", "token"),
        (f"before\n{_KEY_BLOCK}\nafter", "before\n[REDACTED:private-key]\nafter", "private-key"),
        (
            "use postgres://demo:sample%40value@db.invalid/test",
            "use postgres://demo:[REDACTED:url-credential]@db.invalid/test",
            "url-credential",
        ),
        (
            "Server=db;User Id=demo;Pwd={fixture;value};Database=test",
            "Server=db;User Id=demo;Pwd={[REDACTED:password]};Database=test",
            "password",
        ),
        ('"password": "sample\\"value"', '"password": "[REDACTED:password]"', "password"),
        ("passwd='fixture value'", "passwd='[REDACTED:password]'", "password"),
        ("set PASSWORD = fixture[7]", "set PASSWORD = [REDACTED:password]", "password"),
    ],
)
def test_bundled_rules_preserve_surrounding_text(text: str, expected: str, kind: str) -> None:
    assert redact_memory_text(text) == (expected, (kind,))
    assert redact_memory_text(expected) == (expected, ())


@pytest.mark.parametrize(
    "text",
    [
        "API references sk-short and sk-proj-placeholder",
        "ghp_short and eyJabcdef.eyJabcdef.short",
        "-----BEGIN PUBLIC KEY-----\nfixture\n-----END PUBLIC KEY-----",
        "https://example.invalid:443/path and postgres://demo@db.invalid",
        "reset password; previous-password=synthetic; Password=; pwd is a command",
        "already: [REDACTED:token]",
    ],
)
def test_bundled_rules_keep_nearby_nonmatches(text: str) -> None:
    assert redact_memory_text(text) == (text, ())


def test_overlapping_matches_report_every_kind_once() -> None:
    text = f"password={_OPENAI_KEY} {_OPENAI_KEY} https://demo:{_GITHUB_TOKEN}@example.invalid"
    assert redact_memory_text(text) == (
        "password=[REDACTED:api-key] [REDACTED:api-key] "
        "https://demo:[REDACTED:url-credential]@example.invalid",
        ("api-key", "password", "token", "url-credential"),
    )


def test_long_malformed_key_blocks_do_not_consume_later_complete_block() -> None:
    malformed = ("-----BEGIN OPENSSH PRIVATE KEY-----\n" + "x" * 128 + "\n") * 2000
    assert redact_memory_text(malformed + _KEY_BLOCK) == (
        malformed + "[REDACTED:private-key]",
        ("private-key",),
    )


_EXTRA_RULE = """
version = 1
[[rules]]
kind = "custom"
pattern = '(?P<value>(?<=custom )[a-z]+|REDACTED)'
capture = "value"
"""


def test_catalog_rules_can_be_extended() -> None:
    detector = MemoryRedactor.from_toml(_EXTRA_RULE)
    assert detector.redact("custom fixture [REDACTED:api-key]") == (
        "custom [REDACTED:custom] [REDACTED:api-key]",
        ("custom",),
    )


@pytest.mark.parametrize(
    "catalog",
    [
        "version = [",
        "version = 1\nrules = []",
        _EXTRA_RULE.replace("version = 1", "version = true"),
        _EXTRA_RULE.replace('"custom"', '"Unsafe,Kind"'),
        _EXTRA_RULE.replace("(?P<value>", "(("),
        _EXTRA_RULE.replace('capture = "value"', 'capture = "missing"'),
    ],
)
def test_invalid_catalog_reports_a_safe_error(catalog: str) -> None:
    with pytest.raises(ValueError, match="^invalid memory redaction catalog$"):
        MemoryRedactor.from_toml(catalog)
