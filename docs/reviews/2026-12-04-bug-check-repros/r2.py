import json, os, sys, threading, time, tempfile
from pathlib import Path
sys.path.insert(0, "/tmp/w")
from antsible.config.loader import load_config
from antsible import inventory_store as S

def cfg(sources_yaml):
    root = Path(tempfile.mkdtemp()) / "antsible.d"
    org = root / "orgs" / "default"
    (org / "inventories" / "web" / "hosts").mkdir(parents=True)
    (org / "org.yml").write_text("name: Default\nmembers: [everyone]\ngrants:\n  - to: everyone\n    can: view\n    on: all\n")
    (org / "inventories" / "web" / "inventory.yml").write_text("name: Web\n" + sources_yaml)
    c = load_config(root)
    assert not c.problems, c.problems
    return c.organizations["default"]

LIST = {"_meta": {"hostvars": {"h1": {}}}, "all": {"children": ["ungrouped"]}, "ungrouped": {"hosts": ["h1"]}}

class Runner:
    def __init__(self, run_dir, delay=None):
        self.run_dir = run_dir; self.delay = delay or {}
    def list_inventory(self, organization, slug, export, seconds=0, source="", report=None):
        time.sleep(self.delay.get(source, 0))
        return json.loads(json.dumps(LIST))

print("== T1: an OSError while keeping the saved copy")
org = cfg("sources:\n  - name: A\n    files: hosts\n  - name: B\n    files: other\n  - name: C\n    files: third\n")
state = Path(tempfile.mkdtemp()); runs = Path(tempfile.mkdtemp())
store = S.InventoryStore(state, Runner(runs))
# the saved folder cannot be made (stands for a full disk, or a state folder gone read-only)
(state / "orgs" / "default" / "inventories").mkdir(parents=True)
(state / "orgs" / "default" / "inventories" / "saved").write_text("in the way")
errors = []
threading.excepthook = lambda a: errors.append(repr(a.exc_value))
print("started:", store.sync(org, "web", "", "tester"))
time.sleep(1.5)
print("thread died with:", errors)
print("busy forever:", sorted(store._busy))
print("states:", [(s["name"], s["state"]) for s in store.saved("default", org.inventories["web"])["sources"]])
print("sync again:", store.sync(org, "web", "", "tester"), "(B and C can never be read again)")
from antsible.runs import RunStore
try:
    listed = RunStore(runs).list_runs()
    print("runs:", [(r["id"][-20:], r["outcome"]) for r in listed])
except Exception as e:
    print("RunStore:", type(e), e)
print("open fds on events files:", [os.readlink(f"/proc/self/fd/{fd}") for fd in os.listdir("/proc/self/fd") if os.path.exists(f"/proc/self/fd/{fd}") and "events" in os.readlink(f"/proc/self/fd/{fd}")])

print("== T2: a source added while another is being read (stale Organization)")
org1 = cfg("sources:\n  - name: A\n    files: hosts\n")
state = Path(tempfile.mkdtemp()); runs = Path(tempfile.mkdtemp())
store = S.InventoryStore(state, Runner(runs, {"A": 1.0}))
store.sync(org1, "web", "A", "schedule")
time.sleep(0.2)
org2 = cfg("sources:\n  - name: A\n    files: hosts\n  - name: B\n    files: other\n")
store.sync(org2, "web", "B", "person")
time.sleep(0.5)
print("after B's read:", [(s["name"], s["state"], s["host_count"]) for s in store.saved("default", org2.inventories["web"])["sources"]])
time.sleep(3)
print("after A's read ends:", [(s["name"], s["state"], s["host_count"]) for s in store.saved("default", org2.inventories["web"])["sources"]])

print("== T3: a source's definition changes, its saved listing stays")
org1 = cfg("sources:\n  - name: Hosts\n    files: hosts\n")
state = Path(tempfile.mkdtemp()); runs = Path(tempfile.mkdtemp())
store = S.InventoryStore(state, Runner(runs))
store.ready_for_use(org1, ["web"])
org2 = cfg("sources:\n  - name: Hosts\n    files: elsewhere/staging.yml\n")
calls = []
store._runner.list_inventory = lambda *a, **k: calls.append(k) or json.loads(json.dumps(LIST))
store.ready_for_use(org2, ["web"])
print("reads for the changed source before a run:", len(calls))
v = store.saved("default", org2.inventories["web"])
print("state shown:", v["state"], [h["name"] for h in v["hosts"]])

print("== T4: corrupt state file")
f = store._file("default", "web"); f.write_text('{"sources": []}')
try:
    store.saved("default", org2.inventories["web"]); print("ok")
except Exception as e:
    print("saved() raises", type(e).__name__, e)
