"""Hosts worked out in the server agree with Ansible's own --list-hosts. (Ansible's order is not
stable from one run or version to the next, so the sets of hosts are compared.)"""

# =============================================================================
# Imports
# =============================================================================

import shutil
import subprocess

from pathlib import Path

import pytest

from antsible.running.commands import parse_listing
from antsible.selection        import Fallback, hosts_for, inventory_from_listings, select

from test_config import write


# =============================================================================
# Constants
# =============================================================================

LISTING = """\
all:
  children:
    ungrouped: {}
    web: {}
    db: {}
    prod: {}
ungrouped:
  hosts:
    lone: {}
web:
  hosts:
    web01: {}
    web02: {}
    web10: {}
  children:
    edge: {}
db:
  hosts:
    db01: {}
    web02: {}
edge:
  hosts:
    edge1: {}
    web01: {}
prod:
  hosts:
    db01: {}
    web10: {}
  children:
    edge: {}
"""
PATTERNS = ["all", "*", "web", "db", "web:db", "web,db", "web:&prod", "web:!prod", "!web", "&db",
            "web*", "*01", "web0?", "edge", "prod:!edge", "lone", "ungrouped", "web01:db01",
            "web:db:!web02", "all:!db", "pro?", "edge:&web"]
LIMITS   = ["", "web:!edge", "prod"]


# =============================================================================
# Helpers
# =============================================================================

def make(tmp_path: Path) -> list[str]:
    folder = tmp_path / "saved"
    write(folder, "hosts.yml", LISTING)
    return [str(folder)]


def ansible_hosts(tmp_path: Path, paths: list[str], pattern: str, limit: str) -> list[str]:
    play = tmp_path / "p.yml"
    play.write_text(f"- hosts: '{pattern}'\n  gather_facts: false\n  tasks: []\n")
    command = [shutil.which("ansible-playbook") or "", "--list-hosts",
               *(item for path in paths for item in ("-i", path)),
               *(["--limit", limit] if limit else []), str(play)]
    done = subprocess.run(command, capture_output=True, text=True, check=False,
                          env={"HOME": str(tmp_path), "PATH": "/usr/bin:/usr/local/bin",
                               "ANSIBLE_NOCOLOR": "1", "ANSIBLE_LOCAL_TEMP": str(tmp_path / "t")})
    if done.returncode != 0:
        return ["<error>"]
    return parse_listing(done.stdout)[0]


# =============================================================================
# Tests
# =============================================================================

@pytest.mark.skipif(shutil.which("ansible-playbook") is None, reason="Ansible is not installed")
@pytest.mark.parametrize("limit", LIMITS)
def test_hosts_agree_with_ansible_for_ordinary_patterns(tmp_path: Path, limit: str) -> None:
    paths = make(tmp_path)
    found = inventory_from_listings(paths)
    for pattern in PATTERNS:
        wanted = ansible_hosts(tmp_path, paths, pattern, limit)
        try:
            ours = select(found, [pattern], limit)
        except Fallback:
            # Nothing selected: Ansible's to say.
            assert wanted in ([], ["<error>"]), (pattern, limit, wanted)
            continue
        assert sorted(ours) == sorted(wanted), (pattern, limit, ours, wanted)


def test_what_this_does_not_evaluate_falls_back(tmp_path: Path) -> None:
    found = inventory_from_listings(make(tmp_path))
    for pattern in ["web[01:02]", "~web0.*", "@/etc/hosts", "{{ which }}", "-x"]:
        with pytest.raises(Fallback):
            hosts_for(found, pattern)
    # Plays join in first-seen order; a pattern matching nothing falls back.
    assert set(select(found, ["db", "web:&prod"])) == {"db01", "web02", "web10", "web01", "edge1"}
    with pytest.raises(Fallback):
        select(found, ["nothing-like-this"])


def test_a_preview_is_worked_out_in_the_server_and_falls_back_to_ansible(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace
    from antsible.running.listings import Listings
    saved = make(tmp_path)
    repo = tmp_path / "repo"
    write(repo, "site.yml", "- hosts: web\n  tags: [deploy]\n  tasks:\n    - debug: msg=x\n"
                            "      tags: more\n")
    write(repo, "ranged.yml", "- hosts: 'web[01:02]'\n  tasks: []\n")
    private = tmp_path / "private"
    private.mkdir()
    prep = SimpleNamespace(
        files=SimpleNamespace(roots=lambda *_: {"main": repo}),
        private_base=lambda _org: private,
        inventories=lambda *_args, **_kw: saved)
    listings = Listings(prep, tmp_path / "runs")  # type: ignore[arg-type]

    def launch(playbook: str, limit: str = "", tags: tuple[str, ...] = ()) -> SimpleNamespace:
        return SimpleNamespace(organization="web", project=None, limit=limit, tags=tags,
                               skip_tags=(), template=SimpleNamespace(
                                   inventories=("everything",), repository="main",
                                   playbook=playbook))
    answered = listings.preview(launch("site.yml", "db01,web01"))
    assert answered["worked_out"] == "server" and answered["error"] == ""
    assert sorted(answered["hosts"]) == ["web01"] and answered["tags"] == ["deploy", "more"]
    # A range, chosen tags: Ansible itself is asked.
    monkeypatch.setattr(listings, "_ask_ansible", lambda *_a, **_k: "asked Ansible")
    assert listings.preview(launch("ranged.yml"))["error"] == "asked Ansible"
    assert listings.preview(launch("site.yml", tags=("deploy",)))["error"] == "asked Ansible"
