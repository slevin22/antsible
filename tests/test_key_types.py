"""Key types, as AWX's credential types: fields, and how a run is given them."""

# =============================================================================
# Imports
# =============================================================================

import json

from pathlib import Path

import pytest

from ansible_log_viewer.config.loader import load_config
from ansible_log_viewer.config.model  import Config
from ansible_log_viewer.handoff        import HandoffFailed, hand_over, take_back
from ansible_log_viewer.vault.master   import create_key_file, load_master_key
from ansible_log_viewer.vault.store    import Vault

from test_config import write


# =============================================================================
# Constants
# =============================================================================

CLOUD = """\
name: Example cloud
fields:
  endpoint: { label: Endpoint, secret: false, required: true }
  token:    { label: Token, required: true }
  region:   { label: Region, secret: false, default: eu-west }
inject:
  files:
    config: |
      endpoint = {{ fields.endpoint }}
      token = {{ fields.token }}
  env:
    CLOUD_CONFIG: "{{ files.config }}"
    CLOUD_REGION: "{{ fields.region }}"
  vars:
    cloud_token: "{{ fields.token }}"
    cloud_endpoint: "{{ fields.endpoint }}"
"""

KEYS = """\
keys:
  prod-cloud: { kind: cloud }
  copy-cloud: { kind: cloud, links: { token: prod-cloud } }
"""


# =============================================================================
# Helpers
# =============================================================================

def load(tmp_path: Path, kind: str = CLOUD, keys: str = KEYS) -> Config:
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", "name: Web\n")
    write(root, "orgs/web/key-types/cloud.yml", kind)
    write(root, "orgs/web/keys.yml", keys)
    return load_config(root)


# =============================================================================
# Tests
# =============================================================================

def test_a_key_type_loads_and_its_keys_follow_it(tmp_path: Path) -> None:
    config = load(tmp_path)
    assert config.problems == []
    key = config.organizations["web"].keys["prod-cloud"]
    assert key.needs == ("endpoint", "token")
    assert key.may_have == ("region",)


@pytest.mark.parametrize(("kind", "keys", "message"), [
    (CLOUD, "keys:\n  a: { kind: clowd }\n", "no key type “clowd”"),
    (CLOUD, "keys:\n  a: { kind: cloud, links: { password: b } }\n  b: { kind: password }\n",
     "has no field “password”"),
    (CLOUD.replace("CLOUD_REGION", "PATH"), KEYS, "may not set it"),
    (CLOUD.replace("fields.region", "fields.zone"), KEYS, "no field “zone”"),
    (CLOUD.replace("{{ files.config }}", "{{ secrets.x }}"), KEYS, "“secrets” is not known"),
    (CLOUD.replace("{{ fields.token }}\n", "{{ fields.token \n"), KEYS, "cannot be read"),
])
def test_bad_key_types_are_reported(tmp_path: Path, kind: str, keys: str, message: str) -> None:
    found = [problem.message for problem in load(tmp_path, kind, keys).problems]
    assert any(message in text for text in found), found


def test_a_run_gets_the_files_environment_and_variables_the_type_says(tmp_path: Path) -> None:
    keys = load(tmp_path).organizations["web"].keys
    create_key_file(tmp_path / "master.key")
    vault = Vault(tmp_path / "state", load_master_key(tmp_path / "master.key")).of("web")
    vault.put("prod-cloud", "cloud", {"endpoint": "https://old.example", "token": "s3cret"},
              "pam:sam")
    vault.put("copy-cloud", "cloud", {"endpoint": "https://api.example"}, "pam:sam")
    folder = tmp_path / "private"
    folder.mkdir()
    handoff = hand_over(folder, vault, [keys["copy-cloud"]], {}, {}, keys)
    try:
        config = Path(handoff.env["CLOUD_CONFIG"])
        assert config.read_text() == "endpoint = https://api.example\ntoken = s3cret\n"
        assert config.stat().st_mode & 0o077 == 0
        assert handoff.env["CLOUD_REGION"] == "eu-west"
        extra = json.loads((folder / "vars.json").read_text())
        assert extra["cloud_token"] == "s3cret"
        assert extra["cloud_endpoint"] == "https://api.example"
        assert handoff.secret_variables == {"cloud_token"}
    finally:
        take_back(handoff)
    assert not config.exists() or config.read_bytes().strip(b"\0") == b""


def test_a_missing_field_stops_the_run(tmp_path: Path) -> None:
    keys = load(tmp_path).organizations["web"].keys
    create_key_file(tmp_path / "master.key")
    vault = Vault(tmp_path / "state", load_master_key(tmp_path / "master.key")).of("web")
    vault.put("prod-cloud", "cloud", {"token": "s3cret"}, "pam:sam")
    folder = tmp_path / "private"
    folder.mkdir()
    with pytest.raises(HandoffFailed, match="endpoint"):
        hand_over(folder, vault, [keys["prod-cloud"]], {}, {}, keys)
