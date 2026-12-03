"""Reading an existing repository's layout: where its playbooks, roles, collections and
inventories are, the mapping that uses it as it is, and the moves into Antsible's layout."""

from pathlib import Path

from ansible_log_viewer.layouts import adapt_commands, scan

from test_config import write

PLAY = "- hosts: all\n  tasks: []\n"


def test_a_common_layout_is_recognized(tmp_path: Path) -> None:
    write(tmp_path, "ansible/site.yml", PLAY)
    write(tmp_path, "ansible/web.yml", PLAY)
    write(tmp_path, "ansible/group_vars/all.yml", "x: 1\n")
    write(tmp_path, "ansible/roles/nginx/tasks/main.yml", "- debug: {}\n")
    write(tmp_path, "ansible/collections/requirements.yml", "collections: []\n")
    write(tmp_path, "inventories/production/hosts", "web1\n")
    write(tmp_path, "ansible.cfg", "[defaults]\ninventory = inventories/production/hosts\n"
                                   "roles_path = ansible/roles\n")
    found = scan(tmp_path)
    assert found["playbooks"] == [{"folder": "ansible", "files": ["site.yml", "web.yml"]}]
    assert found["roles"] == ["ansible/roles"]
    assert found["collections"] == ["ansible/collections"]
    assert found["inventories"] == ["inventories/production/hosts"]
    assert not found["fits"]
    assert found["layout"] == {"playbooks": ["ansible"], "roles": ["ansible/roles"],
                               "collections": ["ansible/collections"]}
    assert {"from": "ansible/site.yml", "to": "playbooks/site.yml"} in found["moves"]
    assert {"from": "ansible/roles", "to": "roles"} in found["moves"]
    # Variables beside the playbooks go with them; Ansible reads them from there.
    assert {"from": "ansible/group_vars", "to": "playbooks/group_vars"} in found["moves"]
    commands = adapt_commands(found["moves"], "antsible-layout")
    assert commands.startswith("git switch -c antsible-layout\n")
    assert "git mv ansible/roles roles" in commands


def test_a_repository_in_antsibles_layout_fits(tmp_path: Path) -> None:
    write(tmp_path, "site.yml", PLAY)
    write(tmp_path, "roles/web/tasks/main.yml", "- debug: {}\n")
    found = scan(tmp_path)
    assert found["fits"] and found["moves"] == []


def test_links_out_of_the_repository_are_not_followed(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    write(outside, "secret.yml", PLAY)
    repo = tmp_path / "repo"
    write(repo, "site.yml", PLAY)
    (repo / "elsewhere").symlink_to(outside)
    assert all(item["folder"] != "elsewhere" for item in scan(repo)["playbooks"])


def test_a_mapped_folder_is_searched_for_playbooks(tmp_path: Path) -> None:
    from ansible_log_viewer.config.loader import load_config
    from ansible_log_viewer.projects       import ProjectFiles
    repo = tmp_path / "repo"
    write(repo, "ansible/site.yml", PLAY)
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", "name: Web\n")
    write(root, "orgs/web/projects/site/project.yml",
          f"name: Site\nrepository: {{ path: {repo}, layout: {{ playbooks: [ansible] }} }}\n")
    config = load_config(root)
    assert config.problems == []
    project = config.organizations["web"].projects["site"]
    found = ProjectFiles(tmp_path / "state").playbooks("web", project)
    assert [book.path for book in found] == ["ansible/site.yml"]
