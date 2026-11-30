import time
import pytest

from workbench.security import is_secret_path, redact


@pytest.mark.parametrize("raw,leaked", [
    ("password=hunter2", "hunter2"), ("Authorization: Bearer abc.def.ghi", "abc.def.ghi"),
    ("ANTHROPIC_API_KEY=sk-ant-xyz123", "sk-ant-xyz123"), ("AKIAABCDEFGHIJKLMNOP", "AKIAABCDEFGHIJKLMNOP"),
    ("jdbc:postgresql://u:secretpw@db:5432/x", "secretpw"),
    ("-----BEGIN PRIVATE KEY-----\nMIIE\n-----END PRIVATE KEY-----", "MIIE"),
    ("token=abc123", "abc123"),
])
def test_redacts_common_secrets(raw, leaked):
    assert leaked not in redact(raw) and "[redacted]" in redact(raw)


def test_redact_leaves_plain_text():
    assert redact("ran 3 tests, all passed") == "ran 3 tests, all passed"


@pytest.mark.parametrize("p,secret", [(".env", True), ("conf/.env.local", True), ("a/b.pem", True),
    ("id_rsa.pub", True), ("k/server.key", True), ("k\\server.key", True), ("x.pfx", True), ("src/env.ts", False), ("README.md", False)])
def test_is_secret_path(p, secret):
    assert is_secret_path(p) is secret


@pytest.mark.parametrize("raw,leaked", [
    ('{"password": "hunter2"}', "hunter2"), ('password: "hunter2"', "hunter2"),
    ('"api_key":"abc123xyz"', "abc123xyz"), ("password='hunter2'", "hunter2"),
])
def test_redacts_quoted_values(raw, leaked):
    assert leaked not in redact(raw) and "[redacted]" in redact(raw)


def test_is_secret_path_after_backslash():
    assert is_secret_path(r"a\.env") and is_secret_path(r"a\id_rsa")


@pytest.mark.parametrize("s", ["a." * 50000, "token." * 20000, "a-" * 50000])
def test_redact_is_linear_on_long_input(s):
    t = time.time()
    redact(s)
    assert time.time() - t < 1


@pytest.mark.parametrize("p", [".env*", "**/.env*", ".e*", "*.p?m", "[.]env", "src/.{env,txt}", "*.{pem,txt}",
                               "keys/*.KEY", "id_*"])
def test_glob_forms_are_secret(p):
    assert is_secret_path(p)


@pytest.mark.parametrize("p", ["*", "**/*", "*.*", "*.py", "src/**/*.ts", "*.{js,ts}", "README*"])
def test_plain_globs_are_not_secret(p):
    assert not is_secret_path(p)


def test_redact_keeps_words_that_merely_contain_sk_dash():
    assert redact("a-ask-a-question: cancelled") == "a-ask-a-question: cancelled"
    assert "[redacted]" in redact("key sk-abcdefgh1234")
