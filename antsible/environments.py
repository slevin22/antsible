"""Execution environments: each organization's container images for its runs.

An environment (``environments/<name>.yml``, or the built-in ``default``) names an ansible-core
release, an image to start from, collections from the organization's library, and Python and
system packages. Antsible builds it with Podman, in the background, into an image named by a
hash of all of that, so an unchanged environment is never built again and a changed one always
is. Collections come from the library's installed copies (their exact versions), and the Python
packages a collection declares it needs are added for it.

A run starts only in its project's environment's image. Until that is built, the run is refused
with a message and the build is started, rather than run outside a container.
"""

# =============================================================================
# Imports
# =============================================================================

import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.parse
import urllib.request

from dataclasses import asdict, dataclass, field
from pathlib     import Path
from typing      import Any

import yaml

from antsible.atomic             import write_private
from antsible.config.model       import (DEFAULT_ENVIRONMENT, Config, Environment, Instance,
                                         Organization, Project)
from antsible.library            import INSTALLED, Library
from antsible.running.containers import (EnvironmentNotReady, network_options, podman,
                                         podman_environment)
from antsible.processes          import run_bounded


# =============================================================================
# Constants
# =============================================================================

ORGS_FOLDER    = "orgs"
FOLDER         = "environments"
STATUS_FILE    = "status.json"
LOG_FILE       = "build.log"
BUILD_TIMEOUT  = 1800
CHECK_TIMEOUT  = 300
LOG_LIMIT      = 200_000
EXISTS_CACHE_S = 30
# Changes to how images are built change every image's name, so all are built again: 2 made the
# collections in an image readable by runs (they were root's alone).
RECIPE_VERSION = 2
IMAGE_PREFIX   = "localhost/antsible-env"
YOU            = "you (this environment)"
MAX_REQUIREMENTS = 256 * 1024
COLLECTION_NAME  = re.compile(r"^[a-z0-9][a-z0-9_]{0,63}\.[a-z0-9][a-z0-9_]{0,63}$")
REQUESTED      = re.compile(r"^The user requested (?P<package>[A-Za-z0-9._-]+)(?P<spec>.*)$")
DEPENDS        = re.compile(r"^(?P<by>\S+ \S+) depends on (?P<package>[A-Za-z0-9._-]+)"
                            r"(?P<spec>.*)$")
CONFLICT       = re.compile(r"^(?P<by>\S+) (?P<by_version>\S+) (?:has requirement|requires) "
                            r"(?P<package>[A-Za-z0-9._-]+)(?P<needs>[^,]*(?:,[^,]*?)*?)"
                            r"(?:, but you have (?:\S+ (?P<have>\S+?))?|, which is not installed)"
                            r"\.?$")

NEVER    = "not built"
BUILDING = "building"
BUILT    = "built"
# What a build that waited for collections to be installed says (a later install ends it).
LOGGER   = logging.getLogger(__name__)
MISSING_MESSAGE = "Install these on the Environments page, Collections, first:"
FAILED   = "failed"
# What Podman says when this system will not give the antsible user's containers user IDs of
# their own, and what to do about it, said in place of the bare error.
NAMESPACE_WORDS = ("newuidmap", "newgidmap", "uid_map", "gid_map", "cannot set up namespace")
NAMESPACE_HELP  = ("Podman could not give its containers user IDs of their own (it said: {said}). "
                   "This system does not let the antsible user make user namespaces. In a Proxmox "
                   "or other LXC container, turn on Nesting and keyctl in the container's Features "
                   "on its host, then restart it; check that /etc/subuid and /etc/subgid name "
                   "antsible. Test with: sudo -u antsible podman unshare cat /proc/self/uid_map. "
                   "See the Guide, Installing.")

# apt runs as root throughout rather than dropping to _apt and nogroup: in rootless Podman with
# a short range of IDs (an LXC, say) nogroup (65534) does not exist, and the switch fails.
CONTAINERFILE = """\
# Written by Antsible for the {name} environment; built again whenever it changes.
FROM {base}
RUN if command -v apt-get >/dev/null; then \\
      apt-get -o APT::Sandbox::User=root update \\
      && apt-get -o APT::Sandbox::User=root install -y --no-install-recommends \\
         openssh-client {system} \\
      && rm -rf /var/lib/apt/lists/*; \\
    elif command -v dnf >/dev/null; then \\
      dnf install -y openssh-clients {system} && dnf clean all; \\
    fi
COPY requirements.txt /antsible/requirements.txt
RUN python3 -m pip install --no-cache-dir --disable-pip-version-check \\
      -r /antsible/requirements.txt
COPY collections /usr/share/ansible/collections/ansible_collections
LABEL org.antsible.environment="{name}" org.antsible.recipe="{digest}"
"""


# =============================================================================
# Types
# =============================================================================

@dataclass(frozen=True)
class BuildStatus:
    """How an environment's latest build went."""

    state  : str
    image  : str = ""
    at     : str = ""
    message: str = ""
    recipe : dict[str, Any] = field(default_factory=dict)
    # The image of the last build that worked, kept through later failures and changes, so runs
    # go on in it until the environment is built again by hand.
    built  : str = ""


# =============================================================================
# Helpers
# =============================================================================

def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def environment_of(organization: Organization, instance: Instance, slug: str) -> Environment:
    """An organization's environment by name; ``default`` is built in when it has none."""
    found = organization.environments.get(slug)
    if found is not None:
        return found
    return Environment(slug=DEFAULT_ENVIRONMENT, name="Default",
                       description="Built in: ansible-core and nothing else.",
                       ansible=instance.default_ansible, base=instance.default_base)


def readable_by_all(tree: Path) -> None:
    """Let everyone read (and enter) what is under ``tree``, keeping what may run runnable. The
    library keeps its collections private (0700); copied into an image like that, they belong
    to root and only root could read them, while runs run as the antsible user."""
    for path in [tree, *tree.rglob("*")]:
        if path.is_symlink():
            continue
        mode = path.stat().st_mode & 0o777
        wanted = 0o755 if path.is_dir() or mode & 0o100 else 0o644
        os.chmod(path, mode | wanted)


def collection_requirements(collection: Path) -> list[str]:
    """The Python requirements a collection declares, from its meta/execution-environment.yml
    (a list, or a requirements file inside the collection)."""
    meta = collection / "meta" / "execution-environment.yml"
    try:
        found = yaml.safe_load(meta.read_text(encoding="utf-8")) if meta.is_file() else None
    except (OSError, yaml.YAMLError):
        return []
    python = ((found or {}).get("dependencies") or {}).get("python") if isinstance(found, dict) \
        else None
    if isinstance(python, list):
        lines = [str(item) for item in python]
    elif isinstance(python, str):
        path = (collection / python).resolve()
        if not path.is_relative_to(collection.resolve()) or not path.is_file():
            return []
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    else:
        return []
    return [line.split("#", 1)[0].strip() for line in lines
            if line.split("#", 1)[0].strip() and not line.strip().startswith("-")][:200]


def conflicts_of(lines: list[str]) -> list[dict[str, str]]:
    """pip check's lines as conflicts: which package needs what, and what is there instead.
    ("boto3 1.35.0 has requirement botocore<1.36.0,>=1.35.0, but you have botocore 1.29.0.")"""
    found = []
    for line in lines:
        match = CONFLICT.match(line.strip())
        if match:
            found.append({"by": match["by"], "by_version": match["by_version"],
                          "package": match["package"], "needs": match["needs"],
                          "have": match["have"] or ""})
        elif line.strip():
            found.append({"by": "", "by_version": "", "package": "", "needs": "",
                          "have": "", "said": line.strip()[:300]})
    return found


def clashes_of(said: str) -> list[dict[str, Any]]:
    """pip's "The conflict is caused by" block, by package: who asks for what."""
    found: dict[str, list[dict[str, str]]] = {}
    inside = False
    for line in said.splitlines():
        text = line.strip()
        if text.startswith("The conflict is caused by"):
            inside = True
            continue
        if inside and not text:
            break
        if not inside:
            continue
        asked = REQUESTED.match(text) or DEPENDS.match(text)
        if asked:
            spec = asked["spec"].replace(" and ", ",").replace(" ", "")
            found.setdefault(asked["package"].lower(), []).append(
                {"by": asked.groupdict().get("by") or YOU, "spec": spec})
    return [{"package": package, "by": asks} for package, asks in found.items()]


def suggest_version(package: str, specs: list[str]) -> str:
    """The newest version of a package on PyPI that satisfies every one of ``specs``, or
    nothing when there is none (or it cannot be found out)."""
    try:
        from packaging.specifiers import SpecifierSet
        from packaging.version    import InvalidVersion, Version
    except ImportError:
        return ""
    try:
        wanted = SpecifierSet(",".join(spec.lstrip("=") if spec.startswith("===") else spec
                                       for spec in specs if spec))
    except ValueError:
        return ""
    address = f"https://pypi.org/pypi/{urllib.parse.quote(package)}/json"
    try:
        # The address is fixed but for the package name, quoted.
        with urllib.request.urlopen(address, timeout=10) as reply:
            releases = json.loads(reply.read(8 * 1024 * 1024)).get("releases", {})
    except (OSError, ValueError):
        return ""
    versions = []
    for text in releases:
        try:
            version = Version(text)
        except InvalidVersion:
            continue
        if not version.is_prerelease and version in wanted:
            versions.append(version)
    return str(max(versions)) if versions else ""


def project_requirements(root: Path) -> dict[str, list[str]]:
    """What a repository says it needs: Python packages from requirements.txt, and collections
    from requirements.yml (or collections/requirements.yml)."""
    found: dict[str, list[str]] = {"python": [], "collections": []}
    text = root / "requirements.txt"
    if text.is_file() and text.stat().st_size < MAX_REQUIREMENTS:
        lines = text.read_text(encoding="utf-8", errors="replace").splitlines()
        found["python"] = [line.split("#", 1)[0].strip() for line in lines
                           if line.split("#", 1)[0].strip() and not line.strip().startswith("-")]
    for place in (root / "requirements.yml", root / "collections" / "requirements.yml"):
        if not place.is_file() or place.stat().st_size >= MAX_REQUIREMENTS:
            continue
        try:
            listed = yaml.safe_load(place.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError):
            continue
        entries = listed.get("collections", []) if isinstance(listed, dict) else []
        for entry in entries if isinstance(entries, list) else []:
            name = entry.get("name") if isinstance(entry, dict) else entry
            if isinstance(name, str) and COLLECTION_NAME.match(name):
                found["collections"].append(name)
    return {kind: sorted(set(items))[:200] for kind, items in found.items()}


# =============================================================================
# Core Logic
# =============================================================================

class Environments:
    """Builds organizations' environments and finds the image a run uses."""

    def __init__(self, state_dir: Path, library: Library) -> None:
        self._root      = state_dir / ORGS_FOLDER
        self.library    = library
        self._lock      = threading.Lock()
        self._busy      : set[tuple[str, str]] = set()
        self._exists    : dict[str, float] = {}
        # The config waiting to be prepared for, and whether a preparing thread is going.
        self._wanted    : Config | None = None
        self._preparing = False

    # -- recipes --------------------------------------------------------------

    def recipe(self, organization: Organization, environment: Environment) -> dict[str, Any]:
        """Everything an environment's image is made of, with each collection's exact version
        and the Python packages collections need, said by which: for Default, those of the
        collections inventories list too."""
        collections = {name: organization.library.get(name, "") for name in
                       environment.collections}
        # Inventory reads run in Default with their inventories' collections beside it, so
        # Default also has the Python packages those collections need (their code is not built
        # in; the reads and runs that use them get it).
        inventories = sorted({name for inventory in organization.inventories.values()
                              for name in inventory.collections} - set(collections)) \
            if environment.slug == DEFAULT_ENVIRONMENT else []
        needed: dict[str, list[str]] = {}
        for name in [*collections, *inventories]:
            version = organization.library.get(name, "")
            for line in collection_requirements(self._collection_copy(organization.slug, name,
                                                                      version)):
                needed.setdefault(line, []).append(name)
        return {"version": RECIPE_VERSION, "base": environment.base,
                "ansible": environment.ansible, "collections": collections,
                "python": dict(sorted(environment.python.items())),
                "needed_by_collections": dict(sorted(needed.items())),
                "system": sorted(environment.system)}

    @staticmethod
    def digest(recipe: dict[str, Any]) -> str:
        return hashlib.sha256(json.dumps(recipe, sort_keys=True).encode()).hexdigest()

    def image(self, organization: str, environment: Environment, recipe: dict[str, Any]) -> str:
        """The image's name: the organization, the environment and its recipe's hash."""
        return f"{IMAGE_PREFIX}-{organization}-{environment.slug}:{self.digest(recipe)[:16]}"

    @staticmethod
    def requirements(recipe: dict[str, Any]) -> list[str]:
        """The pip requirements: ansible-core at its release, the environment's packages, then
        what its collections need."""
        major, minor = recipe["ansible"].split(".")
        lines = [f"ansible-core>={major}.{minor},<{major}.{int(minor) + 1}"]
        lines += [name if version == "latest" else f"{name}=={version}"
                  for name, version in recipe["python"].items()]
        lines += list(recipe["needed_by_collections"])
        return lines

    def _collection_copy(self, organization: str, name: str, version: str) -> Path:
        namespace, _, collection = name.partition(".")
        return (self.library.folder_of(organization) / name / version / "collections"
                / "ansible_collections" / namespace / collection)

    # -- status ---------------------------------------------------------------

    def _folder(self, organization: str, slug: str) -> Path:
        return self._root / organization / FOLDER / slug

    def status(self, organization: str, slug: str) -> BuildStatus:
        """How an environment's latest build went."""
        if (organization, slug) in self._busy:
            return BuildStatus(BUILDING, built=self._saved(organization, slug).built)
        return self._saved(organization, slug)

    def _saved(self, organization: str, slug: str) -> BuildStatus:
        """The latest build as recorded, whether or not one is going on now."""
        try:
            saved = json.loads((self._folder(organization, slug) / STATUS_FILE).read_text())
            return BuildStatus(**saved)
        except (OSError, ValueError, TypeError):
            return BuildStatus(NEVER)

    def log(self, organization: str, slug: str) -> str:
        """The latest build's log, its end when long."""
        try:
            text = (self._folder(organization, slug) / LOG_FILE).read_text(errors="replace")
        except OSError:
            return ""
        return text[-LOG_LIMIT:]

    def image_exists(self, image: str) -> bool:
        """Whether Podman holds this image (remembered briefly)."""
        program = podman()
        if program is None:
            return False
        if time.monotonic() - self._exists.get(image, -EXISTS_CACHE_S) < EXISTS_CACHE_S:
            return True
        # A list, never a shell; the name is Antsible's own.
        found = run_bounded([program, "image", "exists", image], env=podman_environment(),
                               capture_output=True, timeout=60, check=False).returncode == 0
        if found:
            self._exists[image] = time.monotonic()
        return found

    # -- building -------------------------------------------------------------

    def build(self, organization: Organization, environment: Environment) -> bool:
        """Start building an environment in the background. False when it is already being
        built."""
        key = (organization.slug, environment.slug)
        with self._lock:
            if key in self._busy:
                return False
            self._busy.add(key)
        recipe = self.recipe(organization, environment)
        threading.Thread(target=self._build, args=(organization.slug, environment, recipe),
                         daemon=True, name=f"build-{environment.slug}").start()
        return True

    def _missing(self, organization: str, recipe: dict[str, Any]) -> list[str]:
        """The recipe's collections that are not installed in the library yet."""
        return [name for name, version in recipe["collections"].items()
                if not version or self.library.status(organization, name, version).state
                != INSTALLED]

    def attempted(self, status: BuildStatus, organization: str, recipe: dict[str, Any]) -> bool:
        """Whether this environment has ever been built, or a build of it tried: anything
        recorded but a build that only waited for collections since installed. Only an
        environment never attempted is built without being asked; a failed or out-of-date one
        waits for Build on the Environments page (and Home says so)."""
        if status.state in (NEVER, BUILDING):
            return status.state == BUILDING or bool(status.built)
        waiting = status.state == FAILED and status.message.startswith(MISSING_MESSAGE)
        return not (waiting and not status.built and not self._missing(organization, recipe))

    def _build(self, organization: str, environment: Environment, recipe: dict[str, Any]) -> None:
        folder = self._folder(organization, environment.slug)
        image  = self.image(organization, environment, recipe)
        earlier = self._saved(organization, environment.slug)
        before  = earlier.built or (earlier.image if earlier.state == BUILT else "")
        try:
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            missing = self._missing(organization, recipe)
            if missing:
                self._keep(folder, BuildStatus(FAILED, image, _now(), f"{MISSING_MESSAGE} "
                           f"{', '.join(missing)}.", recipe, before))
                return
            ok, said = self._run_build(organization, environment, recipe, image, folder)
            self._keep(folder, BuildStatus(BUILT if ok else FAILED, image, _now(), said, recipe,
                                           image if ok else before))
        finally:
            with self._lock:
                self._busy.discard((organization, environment.slug))

    def _run_build(self, organization: str, environment: Environment, recipe: dict[str, Any],
                   image: str, folder: Path) -> tuple[bool, str]:
        program = podman()
        if program is None:
            return False, "Podman is not installed on this server."
        context = folder / "context"
        shutil.rmtree(context, ignore_errors=True)
        (context / "collections").mkdir(parents=True)
        for name, version in recipe["collections"].items():
            namespace, _, collection = name.partition(".")
            shutil.copytree(self._collection_copy(organization, name, version),
                            context / "collections" / namespace / collection, symlinks=False)
        readable_by_all(context / "collections")
        (context / "requirements.txt").write_text("\n".join(self.requirements(recipe)) + "\n")
        (context / "Containerfile").write_text(CONTAINERFILE.format(
            name=environment.name.replace('"', "'"), base=recipe["base"],
            system=" ".join(recipe["system"]), digest=self.digest(recipe)))
        log = folder / LOG_FILE
        with log.open("w", encoding="utf-8") as sink:
            try:
                # A list, never a shell; every part was checked by the config schema.
                done = run_bounded([program, "build", "--pull=missing", "--layers",
                                       *network_options(),
                                       "--tag", image, "--file", str(context / "Containerfile"),
                                       str(context)], env=podman_environment(), stdout=sink,
                                      stderr=subprocess.STDOUT, timeout=BUILD_TIMEOUT,
                                      check=False)
            except subprocess.TimeoutExpired:
                return False, "The build took longer than half an hour and was stopped."
        shutil.rmtree(context, ignore_errors=True)
        if done.returncode != 0:
            lines = [line for line in log.read_text(errors="replace").splitlines() if line.strip()]
            said  = next((line for line in lines
                          if any(word in line for word in NAMESPACE_WORDS)), "")
            if said:
                return False, NAMESPACE_HELP.format(said=said.strip()[:200])
            return False, (lines[-1] if lines else "The build failed.")[:500]
        self._exists[image] = time.monotonic()
        return True, "Built."

    @staticmethod
    def _keep(folder: Path, status: BuildStatus) -> None:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        write_private(folder / STATUS_FILE, json.dumps(asdict(status)))

    # -- preparing ------------------------------------------------------------

    def prepare(self, config: Config) -> None:
        """Build, in the background and one at a time, every environment the organizations'
        runs will use that is not built yet: each one's Default, and those its projects name.
        So a new install, organization or project is ready before its first run or inventory
        read rather than starting a build then. Only environments never built or tried are
        built: one whose build failed, or that changed since it was built, waits for Build on the
        Environments page, and Home lists it under what needs looking at."""
        if podman() is None:
            return
        with self._lock:
            self._wanted = config
            if self._preparing:
                return
            self._preparing = True
        threading.Thread(target=self._prepare_latest, daemon=True,
                         name="prepare-environments").start()

    def _prepare_latest(self) -> None:
        while True:
            with self._lock:
                config, self._wanted = self._wanted, None
                if config is None:
                    self._preparing = False
                    return
            try:
                self._prepare(config)
            except Exception:  # One failure never ends preparing for good.
                LOGGER.exception("Preparing the environments stopped")

    def _prepare(self, config: Config) -> None:
        for organization in config.organizations.values():
            used = {DEFAULT_ENVIRONMENT, *(project.environment
                                           for project in organization.projects.values())}
            for slug in sorted(used):
                environment = environment_of(organization, config.instance, slug)
                recipe = self.recipe(organization, environment)
                image  = self.image(organization.slug, environment, recipe)
                status = self.status(organization.slug, environment.slug)
                # Collections still installing: nothing to build yet, and nothing recorded as
                # failed; the end of the install prepares again.
                if self.attempted(status, organization.slug, recipe) \
                        or self._missing(organization.slug, recipe) or self.image_exists(image):
                    continue
                key = (organization.slug, environment.slug)
                with self._lock:
                    if key in self._busy:
                        continue
                    self._busy.add(key)
                self._build(organization.slug, environment, recipe)

    # -- runs -----------------------------------------------------------------

    def image_for(self, organization: Organization | None, instance: Instance,
                  project: Project | None) -> str | None:
        """The image a project's commands run in; None to run them as processes (no Podman).
        Raises EnvironmentNotReady, and starts the build, when it is not built yet."""
        if podman() is None or organization is None:
            return None
        slug = project.environment if project is not None else DEFAULT_ENVIRONMENT
        environment = environment_of(organization, instance, slug)
        recipe = self.recipe(organization, environment)
        image  = self.image(organization.slug, environment, recipe)
        if self.image_exists(image):
            return image
        status = self.status(organization.slug, environment.slug)
        # Changed since its last good build, or its rebuild failed: runs go on in the image that
        # worked until someone builds it again on the Environments page.
        if status.built and status.built != image and self.image_exists(status.built):
            return status.built
        if status.state == BUILDING:
            raise EnvironmentNotReady(f"The {environment.name} environment is being built; try "
                                      f"again when the Environments page says it is ready.")
        if not self.attempted(status, organization.slug, recipe):
            self.build(organization, environment)
            raise EnvironmentNotReady(f"The {environment.name} environment is not built yet, so "
                                      f"its build has started; try again when the Environments "
                                      f"page says it is ready.")
        if status.state == FAILED and status.image == image:
            raise EnvironmentNotReady(f"The {environment.name} environment could not be built: "
                                      f"{status.message} Build it again on the Environments page.")
        raise EnvironmentNotReady(f"The {environment.name} environment has changed since it was "
                                  f"built; build it on the Environments page.")

    # -- testing --------------------------------------------------------------

    def check(self, image: str) -> dict[str, Any]:
        """What an environment's image holds and whether its Python packages agree: its
        ansible-core, collections and packages, and pip's conflicts, each as said by the image
        itself."""
        program = podman()
        if program is None:
            return {"error": "Podman is not installed on this server."}
        script = ("import json, subprocess, sys\n"
                  "run = lambda *a: subprocess.run(a, capture_output=True, text=True)\n"
                  "version = run('ansible', '--version').stdout.splitlines()[:1]\n"
                  "found = run('ansible-galaxy', 'collection', 'list', '--format', 'json')\n"
                  "packages = run(sys.executable, '-m', 'pip', 'list', '--format', 'json')\n"
                  "check = run(sys.executable, '-m', 'pip', 'check')\n"
                  "print(json.dumps({'ansible': version[0] if version else '',\n"
                  "  'collections': found.stdout, 'packages': packages.stdout,\n"
                  "  'conflicts': check.stdout.splitlines() if check.returncode else []}))\n")
        try:
            # A list, never a shell; the image is Antsible's own, run with no network.
            done = run_bounded([program, "run", "--rm", "--network", "none", image,
                                   "python3", "-c", script], env=podman_environment(),
                                  capture_output=True, text=True, timeout=CHECK_TIMEOUT,
                                  check=False)
            found = json.loads(done.stdout.strip().splitlines()[-1])
        except subprocess.TimeoutExpired:
            return {"error": "The image could not be checked: it took too long."}
        except (ValueError, IndexError):
            # Podman's own last words say why (a container that could not start, say).
            said = next((line.strip() for line in reversed(done.stderr.splitlines())
                         if line.strip()), "")
            return {"error": "The image could not be checked" + (f": {said[:300]}" if said
                                                                   else ".")}
        collections: dict[str, str] = {}
        try:
            for listing in json.loads(found["collections"] or "{}").values():
                collections.update({name: info.get("version", "")
                                    for name, info in listing.items()})
        except (ValueError, AttributeError):
            pass
        try:
            packages = {item["name"]: item["version"] for item in json.loads(found["packages"])}
        except (ValueError, KeyError, TypeError):
            packages = {}
        return {"ansible": found.get("ansible", ""), "collections": collections,
                "packages": packages, "conflicts": conflicts_of(found.get("conflicts", []))}

    def resolve(self, organization: Organization, environment: Environment) -> dict[str, Any]:
        """Work out every Python package the environment would get, without building it (pip
        install --dry-run in its base image), and the conflicts that would stop it, each with
        the requirements that clash and, where one exists, a version satisfying them all."""
        program = podman()
        if program is None:
            return {"error": "Podman is not installed on this server."}
        recipe = self.recipe(organization, environment)
        lines  = self.requirements(recipe)
        # The report goes to a file, so pip's explanation of a conflict (which --quiet would
        # hide) can go to stderr and the report alone to stdout.
        script = ("import pathlib, subprocess, sys\n"
                  "pathlib.Path('/tmp/requirements.txt').write_text(sys.argv[1])\n"
                  "done = subprocess.run([sys.executable, '-m', 'pip', 'install', '--dry-run', "
                  "'--disable-pip-version-check', '--report', '/tmp/report.json', '-r', "
                  "'/tmp/requirements.txt'], capture_output=True, text=True)\n"
                  "print(done.stderr + done.stdout, file=sys.stderr)\n"
                  "if done.returncode == 0: print(pathlib.Path('/tmp/report.json').read_text())\n"
                  "sys.exit(done.returncode)\n")
        try:
            # A list, never a shell; the base image and requirements were checked by the schema.
            done = run_bounded([program, "run", "--rm", "--pull=missing",
                                   *network_options(), recipe["base"],
                                   "python3", "-c", script, "\n".join(lines)],
                                  env=podman_environment(), capture_output=True, text=True,
                                  timeout=CHECK_TIMEOUT, check=False)
        except subprocess.TimeoutExpired:
            return {"error": "Working out the packages took too long."}
        if done.returncode == 0:
            try:
                report = json.loads(done.stdout.strip() or "{}")
            except ValueError:
                report = {}
            chosen = {item["metadata"]["name"]: item["metadata"]["version"]
                      for item in report.get("install", []) if "metadata" in item}
            return {"packages": chosen, "conflicts": [],
                    "needed_by": recipe["needed_by_collections"]}
        clashes = clashes_of(done.stderr)
        if not clashes:
            said = [line for line in done.stderr.strip().splitlines() if line.strip()]
            return {"error": "The packages could not be worked out: "
                             + (said[-1] if said else f"pip stopped with code {done.returncode}.")}
        for clash in clashes:
            # A pin replaces the environment's own request, so it need satisfy only the others.
            others = [item["spec"] for item in clash["by"] if item["by"] != YOU]
            clash["suggestion"] = suggest_version(clash["package"], others) if others else ""
        return {"packages": {}, "conflicts": clashes,
                "said": done.stderr.strip().splitlines()[-12:],
                "needed_by": recipe["needed_by_collections"]}
