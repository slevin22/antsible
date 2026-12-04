"""Remove secrets from event data before it is written anywhere.

Three independent layers are applied, because each one misses cases the others catch:

1. Keys:     a value stored under a secret-looking key is masked.
2. Values:   strings known to be secret (vault contents, passwords) are masked wherever
             they appear, including the forms a playbook produces without meaning to: base64
             (also inside a longer encoded file, as slurp returns), URL, JSON, HTML, shell and
             hex encodings, and other letter cases for longer secrets. A playbook that hides a
             secret on purpose (encoded twice, reversed, split up) is not stopped: whoever may
             write playbooks can read the secrets their runs are given.
3. Patterns: text shaped like a credential (private keys, bearer tokens, URLs with a
             password, ``--password x``) is masked even when the value is unknown.
"""

# =============================================================================
# Imports
# =============================================================================

import base64
import html
import json
import re
import shlex
import unicodedata
import urllib.parse

from collections.abc import Iterable
from typing          import Any


# =============================================================================
# Constants
# =============================================================================

MASK                = "********"
MIN_KNOWN_LENGTH    = 4
MIN_LEARNED_LENGTH  = 8
MIN_NUMBER_LENGTH   = 6
MIN_LINE_LENGTH     = 8
# Secrets this long also match in other letter cases (a shorter one would hide ordinary words).
MIN_CASELESS_LENGTH = 8
# A base64 fragment shorter than this is too likely to turn up by chance.
MIN_BASE64_FRAGMENT = 8

# A whole Jinja expression: text the playbook wrote to be filled in, not a secret as it stands.
TEMPLATE_TEXT = re.compile(r"\{\{.*?\}\}|\{%.*?%\}", re.DOTALL)
ANSI_CODE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
BASE64_CHAR = "[A-Za-z0-9+/]"

# Strings too common to mask globally; doing so would make a log unreadable.
COMMON_WORDS = frozenset({
    "true", "false", "none", "null", "always", "never", "present", "absent",
    "default", "enabled", "disabled", "localhost", "on_create",
})

# Ansible replaces module no_log arguments with this; it is not itself a secret.
ANSIBLE_PLACEHOLDER = "VALUE_SPECIFIED_IN_NO_LOG_PARAMETER"

SENSITIVE_KEY = re.compile(
    r"password|passwd|passphrase"
    r"|(?:^|_)(?:pass|pwd|secrets?|tokens?|credentials?|psk|cookies?|authorization|apikey)(?:_|$)"
    r"|(?:api|private|access|secret|auth|encryption|signing|master)_key(?:_|$)"
)

# Settings that mention a secret without holding one.
SAFE_KEY = re.compile(
    r"^(?:update_password|no_log|password_lock|token_type)$"
    r"|_(?:file|path|dir|name|policy|length|expires?|expiry|expire_\w+|age|type)$"
)

CREDENTIAL_TERM = (
    r"(?:password|passwd|passphrase|secret|token|credential"
    r"|api[_-]?key|access[_-]?key|private[_-]?key|become[_-]?pass)"
)

# Each pattern's replacement keeps surrounding context so the log stays readable.
TEXT_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----.*?"
                r"(?:-----END [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----|\Z)", re.S), MASK),
    (re.compile(r"\$ANSIBLE_VAULT;[^\n]*(?:\s+[0-9a-f]{20,})*"),                  MASK),
    (re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}"),                rf"\1 {MASK}"),
    (re.compile(r"(://[^\s/:@]*:)[^\s/@]+(@)"),                                   rf"\1{MASK}\2"),
    (re.compile(r"(?i)(--[\w-]*" + CREDENTIAL_TERM + r"[\w-]*\s+)(?!-)\S+"),          rf"\1{MASK}"),
    (re.compile(r"(?i)([\w.-]*" + CREDENTIAL_TERM + r"[\w.-]*\\?[\"']?\s*[=:]\s*)"
                r"(\\?\"[^\"\\\n]*\\?\"|\\?'[^'\\\n]*\\?'|[^\s,;\"'&}\]]+)"),      rf"\1{MASK}"),
    (re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),                                MASK),
    (re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_\w{30,}"
                r"|glpat-[\w-]{16,}|xox[abprs]-[\w-]{10,}|sk-[\w-]{20,})"),       MASK),
    (re.compile(r"\beyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]*"),                            MASK),
    (re.compile(r"\$(?:1|5|6|2[aby]|y|apr1|argon2\w*)\$[^\s:\"']{8,}"),           MASK),
)


# =============================================================================
# Helpers
# =============================================================================

def normalize_key(key: str) -> str:
    """Return a snake_case form so ``apiKey``, ``api-key`` and ``API_KEY`` compare equal."""
    snake = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", key)
    return re.sub(r"[^a-z0-9]+", "_", snake.lower()).strip("_")


def base64_forms(secret: str) -> set[str]:
    """The secret's base64 at each of the three alignments it can have inside a longer
    encoded text (a file holding it, as slurp returns): only the characters that depend on the
    secret alone, so the match does not depend on what is around it."""
    raw, found = secret.encode("utf-8", "surrogateescape"), set()
    for offset in range(3):
        encoded = base64.b64encode(b"\0" * offset + raw).decode("ascii")
        ends    = (offset + len(raw)) // 3 * 4
        stable  = encoded[4 if offset else 0:ends]
        if len(stable) >= MIN_BASE64_FRAGMENT:
            found.add(stable)
    whole = base64.b64encode(raw).decode("ascii")
    if len(whole.rstrip("=")) >= MIN_BASE64_FRAGMENT:
        found.add(whole.rstrip("="))
    return found


def encoded_forms(secret: str) -> set[str]:
    """Return the representations in which a secret commonly turns up in output."""
    quoted = urllib.parse.quote(secret, safe="")
    json_form = json.dumps(secret)[1:-1]
    forms = {
        secret,
        unicodedata.normalize("NFC", secret),
        unicodedata.normalize("NFD", secret),
        quoted,
        re.sub(r"%[0-9A-F]{2}", lambda escape: escape.group(0).lower(), quoted),
        urllib.parse.quote(secret, safe="/"),
        urllib.parse.quote_plus(secret),
        json_form,
        json_form.replace("/", "\\/"),
        json.dumps(secret, ensure_ascii=False)[1:-1],
        repr(secret)[1:-1],
        html.escape(secret),
        shlex.quote(secret),
    }
    hexed = secret.encode("utf-8", "surrogateescape").hex()
    forms |= {hexed, hexed.upper()} | base64_forms(secret)
    return {form for form in forms if form}


def leaf_values(value: Any) -> Iterable[Any]:
    """Yield every scalar inside nested dicts and lists."""
    if isinstance(value, dict):
        for child in value.values():
            yield from leaf_values(child)
    elif isinstance(value, (list, tuple, set)):
        for child in value:
            yield from leaf_values(child)
    else:
        yield value


# =============================================================================
# Core Logic
# =============================================================================

class Redactor:
    """Masks secrets in arbitrary JSON-like data and remembers secrets it is told about."""

    def __init__(
        self,
        extra_keys    : Iterable[str] = (),
        extra_patterns: Iterable[str] = (),
        safe_keys     : Iterable[str] = (),
    ) -> None:
        self._extra_keys     = {normalize_key(key) for key in extra_keys}
        self._safe_keys      = {normalize_key(key) for key in safe_keys}
        self._extra_patterns = [re.compile(pattern) for pattern in extra_patterns]
        self._known          : set[str] = set()
        # Of those, the base64 forms (masked with the encoded text around them) and the plain
        # forms long enough to match in any letter case.
        self._base64         : set[str] = set()
        self._caseless       : set[str] = set()
        self._known_regex    : re.Pattern[str] | None = None

    # -- learning -------------------------------------------------------------

    def learn(self, value: Any, minimum: int = MIN_KNOWN_LENGTH, literal: bool = False) -> None:
        """Mask this value, and every scalar inside it, wherever it appears from now on.

        Text that holds a whole ``{{ ... }}`` is by default taken for a template the playbook
        wrote (``ansible_password: "{{ vault_pw }}"``), not for a secret, and is not learned:
        masking it would hide the playbook's own text. ``literal`` says the value is a secret
        as it stands (one Antsible handed over), so it is learned even then."""
        for leaf in leaf_values(value):
            self._learn_scalar(leaf, minimum, literal)

    def learn_sensitive_keys(self, variables: dict[str, Any]) -> None:
        """Learn values stored under secret-looking names in a variable mapping."""
        for key, value in variables.items():
            if self.is_sensitive_key(str(key)):
                self.learn(value, MIN_LEARNED_LENGTH)
            elif isinstance(value, dict):
                self.learn_sensitive_keys(value)

    def _learn_scalar(self, leaf: Any, minimum: int, literal: bool = False) -> None:
        if isinstance(leaf, bool) or leaf is None:
            return

        text = str(leaf).strip()
        if isinstance(leaf, (int, float)):
            minimum = max(minimum, MIN_NUMBER_LENGTH)

        if len(text) < minimum or text.lower() in COMMON_WORDS:
            return
        if text == MASK or text == ANSIBLE_PLACEHOLDER:
            return
        if not literal and TEMPLATE_TEXT.search(text):
            return

        candidates = {text}
        if "\n" in text:
            lines       = (line.strip() for line in text.splitlines())
            candidates |= {line for line in lines if len(line) >= MIN_LINE_LENGTH}

        new = set().union(*(encoded_forms(item) for item in candidates)) - self._known
        if new:
            self._known       |= new
            self._base64      |= set().union(*(base64_forms(item) for item in candidates))
            self._caseless    |= {item for item in candidates if len(item) >= MIN_CASELESS_LENGTH}
            self._known_regex  = None

    # -- masking --------------------------------------------------------------

    def holds_known(self, text: str) -> bool:
        """Whether a text holds a secret it was told about, in any form it masks (not merely
        something shaped like a credential)."""
        regex = self._compiled_known()
        return regex is not None and regex.search(ANSI_CODE.sub("", text)) is not None

    def is_secret(self, text: str) -> bool:
        """Whether this whole text is a secret it was told about (not merely contains one)."""
        return text.strip() in self._known

    def host_name(self, name: Any) -> Any:
        """A host name as the log shows it: in full, since host names are public (they are in
        the inventory), unless the whole name is a secret."""
        return MASK if isinstance(name, str) and self.is_secret(name) else name

    def is_sensitive_key(self, key: str) -> bool:
        """Return whether a value under this key should always be masked."""
        name = normalize_key(key)
        if name in self._safe_keys:
            return False
        if name in self._extra_keys:
            return True
        return bool(SENSITIVE_KEY.search(name)) and not SAFE_KEY.search(name)

    def text(self, text: str) -> str:
        """Return text with known secrets and credential patterns masked. Terminal colour
        codes are taken out first: inside a secret they would hide it from matching."""
        text  = ANSI_CODE.sub("", text)
        regex = self._compiled_known()
        if regex is not None:
            text = regex.sub(MASK, text)
        for pattern, replacement in TEXT_PATTERNS:
            text = pattern.sub(replacement, text)
        for pattern in self._extra_patterns:
            text = pattern.sub(MASK, text)
        return text

    def redact(self, value: Any) -> Any:
        """Return a masked, JSON-serializable copy of a value.

        Values under sensitive keys are learned first, so the same secret is also masked
        where it appears elsewhere in the same structure.
        """
        if isinstance(value, dict):
            self.learn_sensitive_keys(value)
        elif isinstance(value, (list, tuple)):
            for child in value:
                if isinstance(child, dict):
                    self.learn_sensitive_keys(child)
        return self._mask(value)

    def _mask(self, value: Any) -> Any:
        if value is None or isinstance(value, (bool, int, float)):
            return self._mask_number(value)
        if isinstance(value, dict):
            return {self.text(str(key)): self._mask_entry(str(key), child)
                    for key, child in value.items()}
        if isinstance(value, (list, tuple, set)):
            return self._mask_list(list(value))
        return self.text(str(value))

    def _mask_number(self, value: Any) -> Any:
        if value is None or isinstance(value, bool) or not self._known:
            return value
        return MASK if str(value) in self._known else value

    def _mask_entry(self, key: str, value: Any) -> Any:
        if not self.is_sensitive_key(key):
            return self._mask(value)
        if value is None or isinstance(value, bool) or value in ("", [], {}):
            return value
        return MASK

    def _mask_list(self, items: list[Any]) -> list[Any]:
        # Secrets such as private keys span lines, and stdout_lines holds one line per item,
        # so a list of strings is masked as one block of text.
        if items and all(isinstance(item, str) for item in items):
            joined = "\n".join(items)
            masked = self.text(joined)
            return items if masked == joined else masked.split("\n")
        return [self._mask(item) for item in items]

    def _compiled_known(self) -> re.Pattern[str] | None:
        if self._known_regex is None and self._known:
            longest_first     = sorted(self._known, key=len, reverse=True)
            self._known_regex = re.compile("|".join(map(self._alternative, longest_first)))
        return self._known_regex

    def _alternative(self, form: str) -> str:
        escaped = re.escape(form)
        if form in self._base64:
            # The whole encoded run is masked, never a secret's middle with its edges showing.
            return f"{BASE64_CHAR}*{escaped}{BASE64_CHAR}*={{0,2}}"
        if form in self._caseless:
            return f"(?i:{escaped})"
        return escaped
