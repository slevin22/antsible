cp -r /work /tmp/w && cd /tmp/w
ansible --version | head -1
python /s/r3.py
echo "== hosts editor layout: inventory group_vars/web.yml against the playbook's group_vars/all.yml"
mkdir -p /tmp/inv/hosts/group_vars /tmp/play/group_vars
printf 'all:\n  children:\n    web:\n      hosts:\n        h1:\n          ansible_connection: local\n' > /tmp/inv/hosts/hosts.yml
printf 'http_port: 8443\n' > /tmp/inv/hosts/group_vars/web.yml
printf 'http_port: 80\n' > /tmp/play/group_vars/all.yml
printf -- '- hosts: all\n  gather_facts: false\n  tasks:\n    - debug: var=http_port\n' > /tmp/play/p.yml
ansible-inventory -i /tmp/inv/hosts --list --export > /tmp/exported.json
python -c "
import json
from antsible.inventories import saved_as_yaml
open('/tmp/saved.yml','w').write(saved_as_yaml(json.load(open('/tmp/exported.json'))))"
echo "as Ansible reads the inventory:"; ansible-playbook -i /tmp/inv/hosts /tmp/play/p.yml 2>/dev/null | grep http_port
echo "as a run gets it (saved listing):"; ansible-playbook -i /tmp/saved.yml /tmp/play/p.yml 2>/dev/null | grep http_port
echo "== limit on ansible-inventory"
ansible-inventory -i /tmp/inv/hosts --list --export --limit web --output /tmp/l.json; echo rc=$?; head -c 200 /tmp/l.json
echo; echo "== ansible_ssh_common_args as a host variable against ANSIBLE_SSH_COMMON_ARGS"
which ssh || echo "no ssh here"
printf 'all:\n  hosts:\n    plain:\n      ansible_host: 127.0.0.1\n      ansible_port: 1\n    jump:\n      ansible_host: 127.0.0.1\n      ansible_port: 1\n      ansible_ssh_common_args: "-o ProxyJump=bastion"\n' > /tmp/h.yml
ANSIBLE_SSH_COMMON_ARGS="-o UserKnownHostsFile=/var/lib/antsible/orgs/default/ssh/known_hosts -o StrictHostKeyChecking=accept-new" ansible -i /tmp/h.yml all -m ping -vvvv 2>&1 | grep -E "SSH: EXEC|EXEC ssh" | sed -E 's/-o Control[^ ]+ //g' | cut -c1-600
