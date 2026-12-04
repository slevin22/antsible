import json, sys, subprocess, tempfile, time, threading
from pathlib import Path
sys.path.insert(0, "/tmp/w")
from antsible.running.listings import unparsed_of
from antsible import inventory_store as S

print("== unparsed_of on what Ansible really says for a long path")
bad = Path("/run/antsible/private/default/inventory-1a2b3c4d/etc/antsible/antsible.d/orgs/default/inventories/web/cloud"); bad.mkdir(parents=True)
(bad / "aws_ec2.yml").write_text("plugin: nothere.nope.x\n")
done = subprocess.run(["ansible-inventory", "--list", "-i", str(bad / "aws_ec2.yml")], capture_output=True, text=True, env={"PATH": "/usr/local/bin:/usr/bin:/bin", "ANSIBLE_NOCOLOR": "1", "HOME": "/tmp"})
print("rc", done.returncode, "hosts:", json.loads(done.stdout).get("_meta"))
print(unparsed_of(done.stderr.strip().splitlines()))

print("== several sources: merged() against ansible-inventory with both")
a = Path(tempfile.mkdtemp()) / "a"; b = Path(tempfile.mkdtemp()) / "b"
(a / "group_vars").mkdir(parents=True); b.mkdir(parents=True)
(a / "hosts.yml").write_text("all:\n  children:\n    web:\n      hosts:\n        h1: {}\n")
(a / "group_vars" / "all.yml").write_text("x: from_A_group_vars_all\n")
(b / "hosts.yml").write_text("all:\n  children:\n    web:\n      hosts:\n        h1: {}\n      vars:\n        x: from_B_web_inline\n        ansible_group_priority: '5'\n    zzz:\n      hosts:\n        h1: {}\n      vars:\n        p: from_zzz\n    aaa:\n      hosts:\n        h1: {}\n      vars:\n        p: from_aaa\n        ansible_group_priority: '9'\n")
def lst(paths, export):
    cmd = ["ansible-inventory", "--list", *(["--export"] if export else []), *[i for p in paths for i in ("-i", str(p))]]
    return json.loads(subprocess.run(cmd, capture_output=True, text=True).stdout)
real = lst([a, b], False)["_meta"]["hostvars"]["h1"]
m = S.merged([("A", S.listing_of(lst([a], False), lst([a], True))), ("B", S.listing_of(lst([b], False), lst([b], True)))])
mine = m["hosts"][0]["vars"]
print("ansible:", {k: real.get(k) for k in ("x", "p")})
print("merged():", {k: mine.get(k) for k in ("x", "p")})
