import sys, tempfile, time, threading, subprocess
from pathlib import Path
sys.path.insert(0, "/tmp/w")
from antsible.config.loader import load_config
from antsible import environments as E
from antsible.library import Library, INSTALLED

root = Path(tempfile.mkdtemp()) / "antsible.d"
org = root / "orgs" / "default"
(org / "environments").mkdir(parents=True)
(org / "projects" / "site").mkdir(parents=True)
(org / "org.yml").write_text("name: Default\nmembers: [everyone]\n")
(org / "library.yml").write_text("collections:\n  ansible.posix:\n    version: 1.6.2\n")
(org / "environments" / "tools.yml").write_text("name: Tools\ncollections:\n  - ansible.posix\n")
(org / "projects" / "site" / "project.yml").write_text("name: Site\nenvironment: tools\nrepositories:\n  main:\n    path: /tmp\n")
config = load_config(root)
print("problems:", [p.message for p in config.problems])
state = Path(tempfile.mkdtemp())
library = Library(state)
env = E.Environments(state, library)
E.podman = lambda: "/usr/bin/podman"
env.image_exists = lambda image: False
built = []
env._run_build = lambda *a, **k: (built.append(a[1].slug), (True, "Built."))[1]
installed = {"state": "installing"}
class St:  # the library's answer while the install is going, then after
    @property
    def state(self): return installed["state"]
library.status = lambda *a, **k: St()

print("== collection ticked while its install is still going")
env.prepare(config); time.sleep(1)
print("built:", built, "| tools:", env.status("default", "tools").state, "-", env.status("default", "tools").message)
installed["state"] = INSTALLED
env.prepare(config); time.sleep(1)       # what Library.installed calls when the install ends
print("after the install ended, built:", built, "| tools:", env.status("default", "tools").state)
organization = config.organizations["default"]
try:
    env.image_for(organization, config.instance, organization.projects["site"])
except Exception as e:
    print("a run is told:", e)

print("== an exception while preparing")
def boom(image): raise subprocess.TimeoutExpired("podman image exists", 60)
env.image_exists = boom
errors = []
threading.excepthook = lambda a: errors.append(repr(a.exc_value))
env.prepare(config); time.sleep(1)
print("thread died:", errors, "| _preparing:", env._preparing)
env.image_exists = lambda image: False
before = list(built)
env.prepare(config); time.sleep(1)
print("prepare after that builds:", [b for b in built[len(before):]], "(nothing: it never runs again)")
