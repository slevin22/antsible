"""Compare inventory_store.merged() with real ansible-inventory over several -i."""
import json, subprocess, sys, itertools
from pathlib import Path
sys.path.insert(0, "/tmp/w")
from antsible.inventory_store import listing_of, merged

root = Path("/tmp/inv"); 
def write(p, t):
    p = root / p; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(t)
# a: a folder with group_vars and host_vars
write("a/hosts.yml", "all:\n  vars: { zone: a, only_a: 1 }\n  children:\n    web:\n      vars: { port: 80, tier: a }\n      hosts:\n        web1: { own: a, shared: host-a }\n        web2: {}\n    prod:\n      children: { web: {} }\n      vars: { tier: prod-a, depth: parent }\n")
write("a/group_vars/web.yml", "from_dir: a\nport: 8080\n")
write("a/host_vars/web1.yml", "hv: a\n")
# b: later source: same groups, other vars; a host only here; ungrouped host
write("b/hosts.ini", "[web]\nweb1 shared=host-b hv=inline-b\nweb3\n\n[web:vars]\ntier=b\nnewvar=b\nfrom_dir=inline-b\n\n[db]\ndb1\n\n[all:vars]\nzone=b\n\n[prod:children]\ndb\n\n[prod:vars]\ndepth=parent-b\n")
write("b2/hosts.yml", "ungrouped:\n  hosts:\n    lone: { x: 1 }\nall:\n  children:\n    late:\n      vars: { tier: late, ansible_group_priority: 10 }\n      hosts: { web2: {} }\n")
def ai(paths, export):
    cmd = ["ansible-inventory", "--list", *(["--export"] if export else []), *itertools.chain(*(("-i", str(root / p)) for p in paths))]
    return json.loads(subprocess.run(cmd, capture_output=True, text=True, check=True, env={"PATH": "/usr/local/bin:/usr/bin:/bin", "ANSIBLE_NOCOLOR": "1", "HOME": "/tmp"}).stdout)
bad = 0
for order in (["a", "b"], ["b", "a"], ["a", "b", "b2"], ["b2", "a", "b"], ["a/hosts.yml", "b"]):
    mine = merged([(p, listing_of(ai([p], False), ai([p], True))) for p in order])
    real_eff, real_exp = ai(order, False), ai(order, True)
    real_hosts = real_eff["_meta"]["hostvars"]
    mine_hosts = {h["name"]: h for h in mine["hosts"]}
    names_real = set(real_hosts) | {h for g, v in real_exp.items() if g != "_meta" for h in v.get("hosts", [])}
    if set(mine_hosts) != names_real:
        bad += 1; print(order, "HOSTS differ", sorted(set(mine_hosts) ^ names_real))
    for host in sorted(names_real & set(mine_hosts)):
        r = real_hosts.get(host, {}); m = mine_hosts[host]["vars"]
        if r != m:
            bad += 1; print(order, host, "VARS real", r, "mine", m)
    # groups membership
    for g, v in real_exp.items():
        if g == "_meta": continue
        mg = mine["groups"].get(g)
        if mg is None or sorted(mg["hosts"]) != sorted(v.get("hosts", [])) or sorted(mg["children"]) != sorted(v.get("children", [])):
            bad += 1; print(order, "GROUP", g, "real", v.get("hosts"), v.get("children"), "mine", mg and (mg["hosts"], mg["children"]))
print("differences:", bad)
