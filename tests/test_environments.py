"""Execution environments: what an image is made of, that an unchanged one keeps its name, that
a run waits for its image rather than run outside a container, and reading pip's conflicts."""

# =============================================================================
# Imports
# =============================================================================

from pathlib import Path
from typing  import Any

import pytest

from antsible                    import environments as environments_module
from antsible.config.loader      import load_config
from antsible.environments       import (BUILT, FAILED, BuildStatus, Environments, clashes_of,
                                         readable_by_all,
                                         collection_requirements, conflicts_of,
                                         environment_of)
from antsible.library            import Library
from antsible.running.containers import EnvironmentNotReady, Sandbox, wrap

from test_config import write


# =============================================================================
# Helpers
# =============================================================================

def organization(tmp_path: Path, environment: str = "", project: str = "") -> tuple[Any, Any]:
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", "name: Web\n")
    write(root, "orgs/web/library.yml", "collections:\n  community.general: { version: 9.5.0 }\n")
    write(root, "orgs/web/projects/site/project.yml",
          f"name: Site\nrepository: {{ path: {tmp_path} }}\n{project}")
    if environment:
        write(root, "orgs/web/environments/tools.yml", environment)
    config = load_config(root)
    assert config.problems == [], config.problems
    return config.organizations["web"], config.instance


# =============================================================================
# Tests
# =============================================================================

def test_a_recipe_names_everything_and_an_unchanged_one_keeps_its_image(tmp_path: Path) -> None:
    found, instance = organization(tmp_path, "name: Tools\nansible: '2.20'\n"
                                   "collections: [community.general]\npython: { boto3: 1.35.0 }\n"
                                   "system: [rsync]\n", "environment: tools\n")
    library = Library(tmp_path / "state")
    collection = (library.folder_of("web") / "community.general" / "9.5.0" / "collections" /
                  "ansible_collections" / "community" / "general")
    write(collection, "meta/execution-environment.yml",
          "dependencies:\n  python: requirements.txt\n")
    write(collection, "requirements.txt", "jmespath  # for json_query\n\nnetaddr>=0.8\n")
    environments = Environments(tmp_path / "state", library)
    tools  = environment_of(found, instance, "tools")
    recipe = environments.recipe(found, tools)
    assert recipe["collections"] == {"community.general": "9.5.0"}
    assert recipe["needed_by_collections"] == {"jmespath": ["community.general"],
                                               "netaddr>=0.8": ["community.general"]}
    assert environments.requirements(recipe) == ["ansible-core>=2.20,<2.21", "boto3==1.35.0",
                                                 "jmespath", "netaddr>=0.8"]
    first = environments.image("web", tools, recipe)
    assert first.startswith("localhost/antsible-env-web-tools:")
    assert environments.image("web", tools, environments.recipe(found, tools)) == first
    changed = environments.recipe(found, environment_of(found, instance, "default"))
    assert environments.image("web", tools, changed) != first


def test_the_default_environment_is_built_in(tmp_path: Path) -> None:
    found, instance = organization(tmp_path)
    default = environment_of(found, instance, "default")
    assert default.name == "Default" and default.ansible == instance.default_ansible


def test_a_project_must_name_an_environment_that_exists(tmp_path: Path) -> None:
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", "name: Web\n")
    write(root, "orgs/web/projects/site/project.yml",
          f"name: Site\nrepository: {{ path: {tmp_path} }}\nenvironment: missing\n")
    problems = load_config(root).problems
    assert any("no environment “missing”" in problem.message for problem in problems)


def test_a_run_waits_for_its_image_and_starts_its_build(tmp_path: Path,
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    found, instance = organization(tmp_path)
    environments = Environments(tmp_path / "state", Library(tmp_path / "state"))
    monkeypatch.setattr(environments_module, "podman", lambda: "/usr/bin/podman")
    started: list[str] = []
    monkeypatch.setattr(environments, "image_exists", lambda _image: False)
    monkeypatch.setattr(environments, "build",
                        lambda _organization, environment: started.append(environment.slug))
    project = found.projects["site"]
    with pytest.raises(EnvironmentNotReady, match="build has started"):
        environments.image_for(found, instance, project)
    assert started == ["default"]
    monkeypatch.setattr(environments, "image_exists", lambda _image: True)
    assert environments.image_for(found, instance, project).startswith("localhost/antsible-env-")
    monkeypatch.setattr(environments_module, "podman", lambda: None)
    assert environments.image_for(found, instance, project) is None


def test_environments_runs_will_use_are_built_ahead_once(tmp_path: Path,
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    organization(tmp_path, "name: Tools\nansible: '2.21'\n", "environment: tools\n")
    config = load_config(tmp_path / "antsible.d")
    environments = Environments(tmp_path / "state", Library(tmp_path / "state"))
    monkeypatch.setattr(environments_module, "podman", lambda: "/usr/bin/podman")
    built: list[str] = []
    monkeypatch.setattr(environments, "image_exists", lambda image: "-tools:" in image)
    monkeypatch.setattr(environments, "_build",
                        lambda _organization, environment, _recipe: built.append(environment.slug))
    environments._prepare(config)
    # Tools is there already; Default, which inventory reads use, is built.
    assert built == ["default"]
    # A build tried before, whether it failed, worked, or worked for an earlier recipe, is not
    # tried again without being asked: only an environment never attempted is built.
    web     = config.organizations["web"]
    default = environment_of(web, config.instance, "default")
    image   = environments.image("web", default, environments.recipe(web, default))
    folder  = tmp_path / "state" / "orgs" / "web" / "environments" / "default"
    environments._busy.clear()
    old     = "localhost/antsible-env-web-default:old"
    for status in (BuildStatus(FAILED, image, "2000-01-01T00:00:00Z", "no namespace"),
                   BuildStatus(BUILT, old, "2000-01-01T00:00:00Z", "Built.", built=old)):
        environments._keep(folder, status)
        built.clear()
        environments._prepare(config)
        environments._busy.clear()
        assert built == []
    monkeypatch.setattr(environments_module, "podman", lambda: None)
    built.clear()
    environments.prepare(config)
    assert built == []


def test_default_has_what_inventories_collections_need(tmp_path: Path) -> None:
    root = tmp_path / "antsible.d"
    write(root, "orgs/web/org.yml", "name: Web\n")
    write(root, "orgs/web/library.yml", "collections:\n  community.proxmox: { version: 1.3.0 }\n")
    write(root, "orgs/web/environments/tools.yml", "name: Tools\n")
    write(root, "orgs/web/inventories/lab/inventory.yml",
          "name: Lab\ncollections: [community.proxmox]\n")
    library = Library(tmp_path / "state")
    environments = Environments(tmp_path / "state", library)
    found = load_config(root).organizations["web"]
    instance = load_config(root).instance
    default = environment_of(found, instance, "default")
    before = environments.recipe(found, default)
    # Installed, the collection says what Python packages it needs.
    meta = (library.folder_of("web") / "community.proxmox" / "1.3.0" / "collections"
            / "ansible_collections" / "community" / "proxmox" / "meta")
    write(meta, "execution-environment.yml",
          "dependencies:\n  python:\n    - proxmoxer\n    - requests\n")
    after = environments.recipe(found, default)
    assert after["needed_by_collections"] == {"proxmoxer": ["community.proxmox"],
                                              "requests": ["community.proxmox"]}
    # Not built in: the reads and runs that use it get the collection itself.
    assert after["collections"] == {}
    assert environments.image("web", default, after) != environments.image("web", default, before)
    tools = environment_of(found, instance, "tools")
    assert environments.recipe(found, tools)["needed_by_collections"] == {}


def test_a_container_sees_only_what_is_mounted_at_the_same_paths(tmp_path: Path) -> None:
    private, project = tmp_path / "private", tmp_path / "project"
    private.mkdir()
    project.mkdir()
    command = wrap(["/usr/bin/ansible-playbook", "site.yml"],
                   {"PATH": "/host/bin", "HOME": str(private), "ANSIBLE_CONFIG": "x"}, project,
                   Sandbox("localhost/antsible-env-web-default:abc", reads=(project,),
                           writes=(private, tmp_path / "missing")))
    assert f"{private}:{private}:rw" in command and f"{project}:{project}:ro" in command
    assert not any("missing" in part for part in command)
    assert "--cap-drop" in command and "no-new-privileges" in command
    assert "PATH=/host/bin" not in command and f"HOME={private}" in command
    assert command[-3:] == ["localhost/antsible-env-web-default:abc", "ansible-playbook",
                            "site.yml"]


def test_a_containers_variables_are_never_on_its_command_line(tmp_path: Path) -> None:
    from antsible.running.containers import podman_environment
    env = {"PATH": "/host/bin", "HOME": str(tmp_path), "AWS_SECRET_ACCESS_KEY": "s3cr3t-value",
           "XDG_RUNTIME_DIR": "/run/user/1000"}
    command = wrap(["/usr/bin/ansible-playbook", "site.yml"], env, tmp_path, Sandbox("image"))
    # Named only; the value goes through podman's own environment, out of every process list.
    assert "AWS_SECRET_ACCESS_KEY" in command and not any("s3cr3t" in part for part in command)
    given = podman_environment(env)
    assert given["AWS_SECRET_ACCESS_KEY"] == "s3cr3t-value"
    # Podman's own variables stay podman's: the container's go by value on its command line.
    assert f"HOME={tmp_path}" in command and given.get("HOME") != str(tmp_path)
    assert "XDG_RUNTIME_DIR=/run/user/1000" in command and "PATH" not in given.keys() - {"PATH"}


def test_pip_conflicts_are_read_both_before_and_after_building() -> None:
    assert conflicts_of(["boto3 1.35.0 has requirement botocore<1.36.0,>=1.35.0, but you have "
                         "botocore 1.29.0."]) == [{"by": "boto3", "by_version": "1.35.0",
                                                    "package": "botocore",
                                                    "needs": "<1.36.0,>=1.35.0",
                                                    "have": "1.29.0"}]
    said = ("ERROR: Cannot install botocore==1.29.0 and boto3==1.35.0 because these package "
            "versions have conflicting dependencies.\n\nThe conflict is caused by:\n"
            "    The user requested botocore==1.29.0\n"
            "    boto3 1.35.0 depends on botocore<1.36.0 and >=1.35.0\n\nTo fix this you could")
    assert clashes_of(said) == [{"package": "botocore", "by": [
        {"by": "you (this environment)", "spec": "==1.29.0"},
        {"by": "boto3 1.35.0", "spec": "<1.36.0,>=1.35.0"}]}]


def test_collection_requirements_stay_inside_the_collection(tmp_path: Path) -> None:
    write(tmp_path, "meta/execution-environment.yml",
          "dependencies:\n  python: ../../outside.txt\n")
    write(tmp_path.parent, "outside.txt", "evil\n")
    assert collection_requirements(tmp_path) == []
    write(tmp_path, "meta/execution-environment.yml", "dependencies:\n  python: [requests]\n")
    assert collection_requirements(tmp_path) == ["requests"]


def test_a_repository_says_what_it_needs(tmp_path: Path) -> None:
    from antsible.environments import project_requirements
    write(tmp_path, "requirements.txt", "boto3==1.35.0  # cloud\n-r other.txt\n\nnetaddr\n")
    write(tmp_path, "collections/requirements.yml",
          "collections:\n  - name: amazon.aws\n    version: 9.0.0\n  - community.general\n"
          "  - name: ../evil\n")
    assert project_requirements(tmp_path) == {"python": ["boto3==1.35.0", "netaddr"],
                                              "collections": ["amazon.aws", "community.general"]}


def test_collections_built_into_an_image_are_readable_by_runs(tmp_path: Path) -> None:
    import os
    copied = tmp_path / "collections" / "community" / "general"
    (copied / "plugins" / "modules").mkdir(parents=True)
    module = copied / "plugins" / "modules" / "timezone.py"
    module.write_text("# a module\n")
    script = copied / "tool.sh"
    script.write_text("#!/bin/sh\n")
    for path, mode in ((module, 0o600), (script, 0o700)):
        os.chmod(path, mode)
    for folder in (copied / "plugins" / "modules", copied / "plugins", copied):
        os.chmod(folder, 0o700)
    readable_by_all(tmp_path / "collections")
    assert module.stat().st_mode & 0o777 == 0o644
    assert script.stat().st_mode & 0o777 == 0o755
    assert (copied / "plugins").stat().st_mode & 0o777 == 0o755


def test_a_collection_still_installing_is_not_a_failed_build_and_preparing_survives_errors(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import subprocess
    import time
    from antsible.config.loader import load_config
    from antsible.library       import INSTALLED, Library
    import antsible.environments as module
    root = tmp_path / "antsible.d"
    org  = root / "orgs" / "default"
    (org / "environments").mkdir(parents=True)
    (org / "projects" / "site").mkdir(parents=True)
    (org / "org.yml").write_text("name: Default\nmembers: [everyone]\n")
    (org / "library.yml").write_text("collections:\n  ansible.posix:\n    version: 1.6.2\n")
    (org / "environments" / "tools.yml").write_text(
        "name: Tools\ncollections:\n  - ansible.posix\n")
    (org / "projects" / "site" / "project.yml").write_text(
        "name: Site\nenvironment: tools\nrepositories:\n  main:\n    path: /tmp\n")
    config = load_config(root)
    assert config.problems == []
    library = Library(tmp_path / "state")
    found = module.Environments(tmp_path / "state", library)
    monkeypatch.setattr(module, "podman", lambda: "/usr/bin/podman")
    monkeypatch.setattr(found, "image_exists", lambda _image: False)
    built: list[str] = []
    monkeypatch.setattr(found, "_run_build",
                        lambda *args, **_: (built.append(args[1].slug), (True, "Built."))[1])
    installed = {"state": "installing"}
    monkeypatch.setattr(library, "status", lambda *_a, **_k: type(
        "Status", (), {"state": property(lambda _self: installed["state"])})())

    def settled() -> None:
        for _ in range(100):
            if not found._preparing:
                return
            time.sleep(0.02)

    found.prepare(config)
    settled()
    # Nothing is built, and nothing is recorded as failed, while the collection installs...
    assert "tools" not in built and found.status("default", "tools").state != "failed"
    # ...and once it is installed, preparing again builds it, and a run is not refused.
    installed["state"] = INSTALLED
    found.prepare(config)
    settled()
    assert "tools" in built
    # An error while preparing never ends preparing for good.
    def boom(_image: str) -> bool:
        raise subprocess.TimeoutExpired("podman image exists", 60)
    monkeypatch.setattr(found, "image_exists", boom)
    found.prepare(config)
    settled()
    assert not found._preparing


def test_a_changed_or_failed_environment_keeps_runs_on_its_last_good_image(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    found, instance = organization(tmp_path)
    environments = Environments(tmp_path / "state", Library(tmp_path / "state"))
    monkeypatch.setattr(environments_module, "podman", lambda: "/usr/bin/podman")
    started: list[str] = []
    monkeypatch.setattr(environments, "build",
                        lambda _o, environment: started.append(environment.slug))
    project = found.projects["site"]
    default = environment_of(found, instance, "default")
    image   = environments.image("web", default, environments.recipe(found, default))
    folder  = tmp_path / "state" / "orgs" / "web" / "environments" / "default"
    old     = "localhost/antsible-env-web-default:old"
    # Its rebuild failed: runs go on in the image that worked, and nothing is built.
    environments._keep(folder, BuildStatus(FAILED, image, "2000-01-01T00:00:00Z", "boom",
                                           built=old))
    monkeypatch.setattr(environments, "image_exists", lambda found_image: found_image == old)
    assert environments.image_for(found, instance, project) == old
    # Failed with nothing built before: refused with the reason, and not built again by itself.
    environments._keep(folder, BuildStatus(FAILED, image, "2000-01-01T00:00:00Z", "boom"))
    with pytest.raises(EnvironmentNotReady, match="could not be built: boom"):
        environments.image_for(found, instance, project)
    assert started == []


def test_a_build_without_user_namespaces_says_what_to_do() -> None:
    said = ('running `/usr/bin/newuidmap 195276 0 987 1 1 40000 25534`: newuidmap: open of uid_map '
            'failed: Function not implemented')
    help_text = environments_module.NAMESPACE_HELP.format(said=said)
    assert "Nesting and keyctl" in help_text and "podman unshare" in help_text
    assert any(word in said for word in environments_module.NAMESPACE_WORDS)
