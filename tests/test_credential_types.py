"""Credential types, as AWX's credential types: fields, and how a run is given them."""

# =============================================================================
# Imports
# =============================================================================

import os

from pathlib import Path

import pytest
import yaml

from antsible.config.loader import load_config
from antsible.config.model  import Config
from antsible.handoff       import HandoffFailed, hand_over, take_back
from antsible.vault.master  import create_key_file, load_master_key
from antsible.vault.store   import Vault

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

CREDENTIALS = """\
credentials:
  prod-cloud: { kind: cloud }
  copy-cloud: { kind: cloud, links: { token: prod-cloud } }
"""


class UnsafeLoader(yaml.SafeLoader):
    """Reads Ansible's !unsafe tag as plain text."""


UnsafeLoader.add_constructor("!unsafe", lambda loader, node: loader.construct_scalar(node))


# =============================================================================
# Helpers
# =============================================================================

def load(tmp_path: Path, kind: str = CLOUD, credentials: str = CREDENTIALS) -> Config:
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", "name: Web\n")
    write(root, "orgs/web/credential-types/cloud.yml", kind)
    write(root, "orgs/web/credentials.yml", credentials)
    return load_config(root)


# =============================================================================
# Tests
# =============================================================================

def test_a_credential_type_loads_and_its_credentials_follow_it(tmp_path: Path) -> None:
    config = load(tmp_path)
    assert config.problems == []
    credential = config.organizations["web"].credentials["prod-cloud"]
    assert credential.needs == ("endpoint", "token")
    assert credential.may_have == ("region",)


@pytest.mark.parametrize(("kind", "credentials", "message"), [
    (CLOUD, "credentials:\n  a: { kind: clowd }\n", "no credential type “clowd”"),
    (CLOUD, "credentials:\n  a: { kind: cloud, links: { password: b } }\n  b: { kind: password }\n",
     "has no field “password”"),
    (CLOUD.replace("CLOUD_REGION", "PATH"), CREDENTIALS, "may not set it"),
    # Variables that make a shell, the C library or a tool run code, or trust other certificates.
    (CLOUD.replace("CLOUD_REGION", "BASH_ENV"), CREDENTIALS, "may not set it"),
    (CLOUD.replace("CLOUD_REGION", "GCONV_PATH"), CREDENTIALS, "may not set it"),
    (CLOUD.replace("CLOUD_REGION", "GIT_SSH_COMMAND"), CREDENTIALS, "may not set it"),
    (CLOUD.replace("CLOUD_REGION", "SSL_CERT_FILE"), CREDENTIALS, "may not set it"),
    (CLOUD.replace("fields.region", "fields.zone"), CREDENTIALS, "no field “zone”"),
    (CLOUD.replace("{{ files.config }}", "{{ secrets.x }}"), CREDENTIALS, "“secrets” is not known"),
    (CLOUD.replace("{{ fields.token }}\n", "{{ fields.token \n"), CREDENTIALS, "cannot be read"),
])
def test_bad_credential_types_are_reported(tmp_path: Path, kind: str, credentials: str,
                                           message: str) -> None:
    found = [problem.message for problem in load(tmp_path, kind, credentials).problems]
    assert any(message in text for text in found), found


def test_a_run_gets_the_files_environment_and_variables_the_type_says(tmp_path: Path) -> None:
    credentials = load(tmp_path).organizations["web"].credentials
    create_key_file(tmp_path / "master.key")
    vault = Vault(tmp_path / "state", load_master_key(tmp_path / "master.key")).of("web")
    vault.put("prod-cloud", "cloud", {"endpoint": "https://old.example", "token": "s3cret"},
              "pam:sam")
    vault.put("copy-cloud", "cloud", {"endpoint": "https://api.example"}, "pam:sam")
    folder = tmp_path / "private"
    folder.mkdir()
    handoff = hand_over(folder, vault, [credentials["copy-cloud"]], {}, {}, credentials)
    try:
        config = Path(handoff.env["CLOUD_CONFIG"])
        assert config.read_text() == "endpoint = https://api.example\ntoken = s3cret\n"
        assert config.stat().st_mode & 0o077 == 0
        assert handoff.env["CLOUD_REGION"] == "eu-west"
        extra = yaml.load((folder / "vars.yml").read_text(), Loader=UnsafeLoader)
        assert extra["cloud_token"] == "s3cret"
        assert extra["cloud_endpoint"] == "https://api.example"
        assert handoff.secret_variables == {"cloud_token"}
    finally:
        take_back(handoff)
    assert not config.exists() or config.read_bytes().strip(b"\0") == b""


def test_a_missing_field_stops_the_run(tmp_path: Path) -> None:
    credentials = load(tmp_path).organizations["web"].credentials
    create_key_file(tmp_path / "master.key")
    vault = Vault(tmp_path / "state", load_master_key(tmp_path / "master.key")).of("web")
    vault.put("prod-cloud", "cloud", {"token": "s3cret"}, "pam:sam")
    folder = tmp_path / "private"
    folder.mkdir()
    with pytest.raises(HandoffFailed, match="endpoint"):
        hand_over(folder, vault, [credentials["prod-cloud"]], {}, {}, credentials)


def test_launch_values_are_never_templated(tmp_path: Path) -> None:
    import shutil
    import subprocess

    from antsible.handoff import unsafe_yaml

    program = shutil.which("ansible-playbook")
    if program is None:
        pytest.skip("ansible-playbook is not installed")
    extra = tmp_path / "vars.yml"
    extra.write_text(unsafe_yaml({"answer": "{{ 6 * 7 }}", "nested": {"x": "{{ 1 + 1 }}"}}))
    playbook = tmp_path / "play.yml"
    playbook.write_text("- hosts: localhost\n  gather_facts: false\n  tasks:\n"
                        "    - ansible.builtin.copy:\n"
                        "        content: \"{{ answer }} {{ nested.x }}\"\n"
                        "        dest: \"{{ lookup('env', 'OUT') }}\"\n")
    out = tmp_path / "out.txt"
    env = {**os.environ, "OUT": str(out), "HOME": str(tmp_path),
           "ANSIBLE_LOCAL_TEMP": str(tmp_path / "tmp"), "ANSIBLE_LOCALHOST_WARNING": "False"}
    done = subprocess.run([program, "-i", "localhost,", "-c", "local", "-e", f"@{extra}",
                           str(playbook)], env=env, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stdout + done.stderr
    assert out.read_text() == "{{ 6 * 7 }} {{ 1 + 1 }}"
