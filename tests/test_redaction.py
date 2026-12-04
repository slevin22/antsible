"""Secret masking."""

# =============================================================================
# Imports
# =============================================================================

import base64
import html
import json
import unicodedata
import urllib.parse

from pathlib import Path

import pytest

from antsible.events    import EventReader, EventWriter
from antsible.redaction import MASK, Redactor


# =============================================================================
# Tests: keys
# =============================================================================

@pytest.mark.parametrize("key", [
    "password", "db_password", "apiKey", "api-key", "API_TOKEN", "ansible_become_pass",
    "secret_id", "clientSecret", "Authorization", "private_key", "cookies",
])
def test_values_under_secret_keys_are_masked(key: str) -> None:
    assert Redactor().redact({key: "xyz"}) == {key: MASK}


@pytest.mark.parametrize("key", [
    "name", "update_password", "password_file", "token_type", "compass", "author",
    "public_key", "bypass", "keyboard", "passive_mode",
])
def test_ordinary_keys_are_shown(key: str) -> None:
    assert Redactor().redact({key: "visible"}) == {key: "visible"}


def test_key_lists_can_be_extended_and_narrowed() -> None:
    redactor = Redactor(extra_keys=["door_code"], safe_keys=["token"])
    assert redactor.redact({"door_code": "1", "token": "shown"}) == {"door_code": MASK,
                                                                      "token": "shown"}


def test_whole_structures_under_secret_keys_are_masked() -> None:
    assert Redactor().redact({"credentials": {"user": "a", "pw": "b"}}) == {"credentials": MASK}


# =============================================================================
# Tests: known values
# =============================================================================

def test_a_learned_value_is_masked_in_every_common_encoding() -> None:
    secret   = 'p@ss "word"\\1'
    redactor = Redactor()
    redactor.learn(secret)
    encoded  = base64.b64encode(secret.encode()).decode()
    for text in (secret, encoded, json.dumps(secret), repr(secret)):
        assert MASK in redactor.text(f"before {text} after")
        assert "word" not in redactor.text(text)


def test_a_secret_is_masked_where_it_repeats_outside_its_key() -> None:
    result = Redactor().redact({"password": "longsecret1", "cmd": "login -u me longsecret1"})
    assert "longsecret1" not in json.dumps(result)


def test_learned_lines_of_a_multiline_secret_are_masked_separately() -> None:
    redactor = Redactor()
    redactor.learn("first-line-of-secret\nsecond-line-of-secret")
    assert redactor.redact({"stdout_lines": ["x", "second-line-of-secret"]}) == {
        "stdout_lines": ["x", MASK]}


@pytest.mark.parametrize("value", ["abc", "", True, None, 8080, "present", "{{ lookup }}"])
def test_values_too_common_to_mask_are_not_learned(value: object) -> None:
    redactor = Redactor()
    redactor.learn(value)
    assert redactor.text("abc True None 8080 present {{ lookup }}") == \
        "abc True None 8080 present {{ lookup }}"


# =============================================================================
# Tests: patterns
# =============================================================================

@pytest.mark.parametrize(("text", "secret"), [
    ("curl -H 'Authorization: Bearer abcdef123456'",  "abcdef123456"),
    ("git clone https://me:hunter22@example.test/x",  "hunter22"),
    ("mysql --password hunter22 -u root",             "hunter22"),
    ("DB_PASSWORD=hunter22 ./run",                    "hunter22"),
    ('{"password": "two words"}',                     "two words"),
    ('{\\"api_key\\": \\"hunter22\\"}',               "hunter22"),
    ("AKIAABCDEFGHIJKLMNOP",                          "AKIAABCDEFGHIJKLMNOP"),
    ("ghp_" + "a" * 36,                               "a" * 36),
    ("eyJhbGciOiJI.eyJzdWIiOiIx.c2lnbmF0dXJl",        "c2lnbmF0dXJl"),
    ("root:$6$salt$abcdefghijkl:19000",               "abcdefghijkl"),
    ("-----BEGIN PRIVATE KEY-----\nMIIB\n",           "MIIB"),
])
def test_text_shaped_like_a_credential_is_masked(text: str, secret: str) -> None:
    assert secret not in Redactor().text(text)


def test_a_private_key_split_across_lines_is_masked() -> None:
    lines  = ["-----BEGIN OPENSSH PRIVATE KEY-----", "b3Blb", "-----END OPENSSH PRIVATE KEY-----"]
    result = Redactor().redact({"stdout_lines": ["before", *lines, "after"]})
    assert result == {"stdout_lines": ["before", MASK, "after"]}


def test_custom_patterns_are_masked() -> None:
    assert Redactor(extra_patterns=[r"EMP-\d+"]).text("badge EMP-1234") == f"badge {MASK}"


def test_ordinary_text_is_unchanged() -> None:
    text = "web1 ok: installed nginx 1.2 from http://mirror.test:80/a@b in 3s"
    assert Redactor().text(text) == text


# =============================================================================
# Tests: writing
# =============================================================================

def test_a_host_name_that_is_wholly_a_secret_is_hidden(tmp_path) -> None:
    redactor = Redactor()
    redactor.learn("database1")
    EventWriter(tmp_path / "run", redactor).write("host_start", uuid="u", host="database1",
                                                  text="on database1")
    (event,) = EventReader(tmp_path / "run").read_new()
    assert (event["host"], event["text"]) == (MASK, f"on {MASK}")


def test_content_is_withheld_when_masking_fails(tmp_path, monkeypatch) -> None:
    redactor = Redactor()

    def broken(value: object) -> None:
        raise ValueError("secret detail")

    monkeypatch.setattr(redactor, "redact", broken)
    EventWriter(tmp_path / "run", redactor).write("host_result", uuid="u", host="h", status="ok",
                                                  result={"stdout": "secret"})
    text = (tmp_path / "run" / "events.jsonl").read_text()
    assert "secret" not in text
    assert "withheld" in text


def test_a_host_name_is_hidden_only_when_the_whole_name_is_a_secret(tmp_path: Path) -> None:
    from antsible.events import EventWriter
    redactor = Redactor()
    redactor.learn("prod")
    redactor.learn("s3cret-host")
    writer = EventWriter(tmp_path / "run", redactor)
    writer.write("host_result", host="web-prod-01", hosts=["web-prod-01", "s3cret-host"],
                 totals={"s3cret-host": {"ok": 1}, "db1": {"ok": 2}},
                 result={"msg": "password prod rejected on web-prod-01"})
    event = json.loads((tmp_path / "run" / "events.jsonl").read_text().splitlines()[-1])
    assert event["host"] == "web-prod-01"
    assert event["hosts"] == ["web-prod-01", "********"]
    assert set(event["totals"]) == {"********", "db1"}
    assert event["result"]["msg"] == "password ******** rejected on web-********-01"


# =============================================================================
# Forms a playbook produces without meaning to
# =============================================================================

SECRET = "Tr0ub4dor/&3xplains"


@pytest.mark.parametrize("prefix", ["", "a", "ab", "user=admin\npassword="])
def test_a_secret_inside_a_base64_file_is_masked_with_the_whole_run(prefix: str) -> None:
    redactor = Redactor()
    redactor.learn(SECRET)
    blob   = base64.b64encode(f"{prefix}{SECRET}\nmore: settings\n".encode()).decode()
    masked = redactor.text(f"content: {blob} end")
    assert masked == f"content: {MASK} end"


@pytest.mark.parametrize("form", [
    urllib.parse.quote(SECRET, safe="").lower(),
    urllib.parse.quote(SECRET, safe="/"),
    json.dumps(SECRET).replace("/", "\\/")[1:-1],
    html.escape(SECRET),
    SECRET.encode().hex(),
    SECRET.encode().hex().upper(),
    SECRET.upper(),
    SECRET[:5] + "\x1b[31m" + SECRET[5:],
])
def test_a_secret_is_masked_in_the_forms_output_gives_it(form: str) -> None:
    redactor = Redactor()
    redactor.learn(SECRET)
    masked = redactor.text(f"before {form} after")
    assert SECRET.lower() not in masked.lower() and "Tr0ub" not in masked
    assert masked.startswith("before ") and masked.endswith(" after")


def test_a_decomposed_unicode_secret_is_masked() -> None:
    redactor = Redactor()
    redactor.learn("pässwörd-geheim")
    assert "geheim" not in redactor.text(unicodedata.normalize("NFD", "x pässwörd-geheim y"))


def test_every_line_of_a_multi_line_secret_is_masked_even_short_ones() -> None:
    redactor = Redactor()
    redactor.learn("first-line-of-the-key-material\nshort9ab\n")
    assert "short9ab" not in redactor.text("tail: short9ab")


def test_a_literal_secret_holding_braces_is_learned() -> None:
    redactor = Redactor()
    redactor.learn("pa{{ss}}word-1", literal=True)
    assert redactor.text("it said pa{{ss}}word-1") == f"it said {MASK}"


def test_a_secret_with_unclosed_braces_is_learned_without_saying_so() -> None:
    redactor = Redactor()
    redactor.learn("pa{{ssword-1")
    assert redactor.text("it said pa{{ssword-1") == f"it said {MASK}"
