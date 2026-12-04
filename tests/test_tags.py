"""A playbook's tags, read without an inventory, agree with what Ansible itself lists."""

# =============================================================================
# Imports
# =============================================================================

import shutil
import subprocess

from pathlib import Path

import pytest

from antsible.running.commands import parse_listing
from antsible.tags             import playbook_tags

from test_config import write


# =============================================================================
# Constants
# =============================================================================

PLAYBOOK = """\
- hosts: all
  gather_facts: false
  connection: local
  tags: [play]
  roles:
    - { role: web, tags: [webrole] }
  pre_tasks:
    - debug: msg=pre
      tags: pre
  tasks:
    - block:
        - debug: msg=inner
          tags: [inner, shared]
      tags: outer
    - import_tasks: more.yml
    - debug: msg=plain
      tags: "comma, list"
  handlers:
    - name: restart
      debug: msg=restart
      tags: handler
- import_playbook: second.yml
"""


# =============================================================================
# Tests
# =============================================================================

def make(tmp_path: Path) -> Path:
    write(tmp_path, "site.yml", PLAYBOOK)
    write(tmp_path, "second.yml", "- hosts: all\n  gather_facts: false\n  tasks:\n"
                                  "    - debug: msg=2\n      tags: second\n")
    write(tmp_path, "more.yml", "- debug: msg=more\n  tags: more\n")
    write(tmp_path, "roles/web/tasks/main.yml", "- debug: msg=role\n  tags: roletask\n")
    return tmp_path


def test_tags_are_found_in_plays_blocks_roles_and_imports(tmp_path: Path) -> None:
    found = playbook_tags(make(tmp_path), "site.yml")
    assert found["complete"]
    assert {"play", "webrole", "roletask", "pre", "outer", "inner", "shared", "more", "comma",
            "list", "handler", "second"} <= set(found["tags"])


def test_what_cannot_be_followed_is_said(tmp_path: Path) -> None:
    write(tmp_path, "site.yml", "- hosts: all\n  tasks:\n    - include_tasks: '{{ which }}.yml'\n"
                                "      tags: t\n    - import_tasks: ../outside.yml\n")
    found = playbook_tags(tmp_path, "site.yml")
    assert found["tags"] == ["t"] and not found["complete"]


@pytest.mark.skipif(shutil.which("ansible-playbook") is None, reason="Ansible is not installed")
def test_the_tags_agree_with_ansibles_own_listing(tmp_path: Path) -> None:
    root = make(tmp_path)
    done = subprocess.run([shutil.which("ansible-playbook") or "", "--list-tags",
                           "-i", "localhost,", "site.yml"], cwd=root, capture_output=True,
                          text=True, check=True,
                          env={"HOME": str(tmp_path), "PATH": "/usr/bin:/usr/local/bin"})
    _, ansible_tags = parse_listing(done.stdout)
    ours = set(playbook_tags(root, "site.yml")["tags"])
    assert ours >= set(ansible_tags) - {"never"}
