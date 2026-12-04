import sys, tempfile, re
from pathlib import Path
sys.path.insert(0, "/tmp/w")
from antsible.config.loader import load_config
from antsible.inventories import InventoryPaths
from antsible.projects import ProjectFiles
from antsible.secret_managers import REFERENCE, NAME
root = Path(tempfile.mkdtemp()) / "antsible.d"
org = root / "orgs" / "default"
(org / "inventories" / "web" / "hosts").mkdir(parents=True)
(org / "inventories" / "odd").mkdir(parents=True)
(org / "org.yml").write_text("name: Default\nmembers: [everyone]\n")
(org / "inventories" / "web" / "inventory.yml").write_text("name: Web\nsources: []\n")
(org / "inventories" / "odd" / "inventory.yml").write_text("name: Odd\nsources:\n  - name: Self\n    files: inventory.yml/\n")
c = load_config(root)
print("problems:", [p.message for p in c.problems])
o = c.organizations["default"]
print("sources:", o.inventories["web"].sources, "kind:", o.inventories["web"].kind)
paths = InventoryPaths(root, ProjectFiles(Path(tempfile.mkdtemp())))
print("--inventory paths for a run:", paths.paths(o, ["web"], Path(tempfile.mkdtemp()), {}))
print("odd:", paths.paths(o, ["odd"], Path(tempfile.mkdtemp()), {}))
print("reference with a trailing newline accepted:", bool(REFERENCE.match("op://Vault/Item/field\n")), bool(NAME.match("Item\n")))
