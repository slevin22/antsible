set -e
cp -r /work /tmp/w && cd /tmp/w
ansible --version | head -1
mkdir -p /tmp/inv/hosts/group_vars /tmp/play
cat > /tmp/inv/hosts/hosts.yml <<Y
all:
  children:
    web:
      hosts:
        h1:
          ansible_connection: local
      vars:
        x: from_web_inline
        y: !unsafe "{{ raw }}"
    emptygroup: {}
Y
cat > /tmp/inv/hosts/group_vars/all.yml <<Y
x: from_group_vars_all
Y
cat > /tmp/play/p.yml <<Y
- hosts: all
  gather_facts: false
  tasks:
    - debug: var=x
    - debug: var=y
Y
ansible-inventory -i /tmp/inv/hosts --list --export > /tmp/exported.json
cat /tmp/exported.json
python - <<P
import json
from antsible.inventories import saved_as_yaml
open('/tmp/saved.yml','w').write(saved_as_yaml(json.load(open('/tmp/exported.json'))))
print(open('/tmp/saved.yml').read())
P
echo "--- real"; ansible-playbook -i /tmp/inv/hosts /tmp/play/p.yml 2>&1 | grep -A2 '"x"\|"y"' 
echo "--- saved"; ansible-playbook -i /tmp/saved.yml /tmp/play/p.yml 2>&1 | grep -A2 '"x"\|"y"\|WARN\|ERR'
echo "--- unparsed warning, long path"
mkdir -p /tmp/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa/bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
printf 'plugin: nothere.nope.x\n' > /tmp/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa/bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb/bad.yml
ANSIBLE_NOCOLOR=1 ansible-inventory -i /tmp/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa/bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb/bad.yml --list 2>/tmp/err >/tmp/out; echo rc=$?; cat -A /tmp/err | head -40
echo "--- dir with bad"
ANSIBLE_NOCOLOR=1 ansible-inventory -i /tmp/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa/bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb --list 2>/tmp/err >/tmp/out; echo rc=$?; cat -A /tmp/err | head -40
