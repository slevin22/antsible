// Example files for things made new in the GUI: the bare basics, ready to save, then every other
// setting commented out with a word on what it does, so the file itself teaches the format.
// ``facts`` fill in what the form already knows (a name, a playbook); the rest is example.

// =============================================================================
// Helpers
// =============================================================================

// A YAML scalar written safely, quoted when plain text would be read differently.
function scalar(value) {
  const text = String(value ?? "");
  return /^[A-Za-z0-9][A-Za-z0-9 _./@+-]*$/.test(text) && !/^(true|false|yes|no|on|off|null|~)$/i.test(text) && !/:\s|\s#/.test(text)
    ? text : JSON.stringify(text);
}


// =============================================================================
// Examples
// =============================================================================

export const EXAMPLES = {
  template: (facts = {}) => `# A launch template: one playbook, run on one inventory.
name: ${scalar(facts.name || "Deploy web")}
playbook: ${scalar(facts.playbook || "site.yml")}
inventory: ${scalar(facts.inventory || "inventory/production.ini")}

# description: What it does, in a sentence.
# repository: app            # Which repository, when the project has several.
#
# Defaults for each launch:
# limit: web1,web2           # Hosts or groups; empty means every host.
# tags: [deploy]
# skip_tags: [slow]
# check: true                # Say what would change, change nothing.
# diff: true
# verbosity: 1               # 0 to 4, like -v to -vvvv.
# forks: 10                  # Hosts worked on at once.
# become: true               # Run tasks with sudo or similar.
# credentials: [deploy-ssh]         # Credentials from the Credentials page.
# vars:
#   http_port: 8080
#
# What people may change when they launch it:
# ask: [limit, tags, check]
# allow_vars: [app_version]  # With ask: [vars], which variables may be set.
#
# Questions asked at launch; each answer becomes a variable:
# survey:
#   environment:
#     label: Which environment?
#     type: choice           # text, long text, password, list, choice,
#     options: [staging, production]   # multiple choice, whole number, decimal
#     default: staging
#     required: true
#   web_host:
#     label: Which host?
#     type: choice
#     options: { inventory: hosts, of: web }   # Worked out at launch.
#   release:
#     label: Release
#     type: choice
#     options: { git: tags, newest_first: true, limit: 20 }
#
# Named sets of answers and launch values, one click on Launch:
# presets:
#   staging:
#     label: Staging, check only
#     check: true
#     answers: { environment: staging }
`,

  workflow: (facts = {}) => `# A workflow: steps that run templates, sync the project or choose a branch.
name: ${scalar(facts.name || "Release the website")}
steps:
  deploy:
    run: deploy-web          # A template in this project, or project/template.

# description: What it does, in a sentence.
#
# More steps. "after" says what a step waits for, and on which outcome:
#   sync:
#     sync: project          # Fetch the project's repositories first.
#   check:
#     run: check-web
#     after: { deploy: succeeded }     # succeeded, failed or finished.
#     when: "{{ answers.environment == 'production' }}"   # Skipped when false.
#   pick:
#     switch: "{{ answers.size }}"     # Choose a branch by value.
#     cases: [canary, everything]
#     after: check
#   canary:
#     run: deploy-web
#     after: { pick: canary }
#     limit: web1
#     answers: { release: v1.3 }
#   notify:
#     run: notify
#     after: [canary, check]
#     join: any              # Start when any input is done (default: all).
#
# survey: and presets: work as in a template.
`,

  project: (facts = {}) => `# A project: where playbooks come from.
name: ${scalar(facts.name || "Website")}
repository:
  git: ${scalar(facts.address || "https://git.example.com/web/website.git")}

# description: What it holds, in a sentence.
# owner: team:web-ops        # A team or a person who looks after it.
#
# A branch, or a folder on the server instead of Git:
#   branch: main
#   path: /srv/ansible/website
#
# Several repositories, each with a name, instead of "repository":
# repositories:
#   app:   { git: https://git.example.com/web/app.git, branch: main }
#   roles: { path: /srv/ansible/roles }
#
# Collections from the organization's library that runs may use:
# collections: [community.general]
`,

  schedule: (facts = {}) => `# A schedule: runs a template or workflow at set times.
name: ${scalar(facts.name || "Nightly patch")}
run: ${scalar(facts.target || "patch-fleet")}       # Or "workflow: release" for a workflow.
every: weekday at 02:00

# description: What it does, in a sentence.
# every: monday and thursday at 18:30   # Others: day at 02:00 · hour at :15 ·
#                                       # first monday of the month at 09:00 · 15 minutes
# cron: 0 2 * * 1-5                     # Or five cron fields instead of "every".
# timezone: Europe/London               # Default UTC.
# if_running: skip                      # skip, queue or run anyway.
# paused: true                          # Kept, but does not run.
#
# Launch values and survey answers it runs with:
# limit: web1,web2
# check: true
# answers:
#   environment: staging
`,

  credential: (facts = {}) => `# A credential: what kind of secret it is and where the secret lives. Never the secret.
kind: ${scalar(facts.kind || "ssh")}               # ssh, password, become, vault or token.

# description: What it opens, in a sentence.
#
# Where the secret lives (default: Antsible's vault, set on the Credentials page):
# stored: op://Vault/Item/field         # 1Password
# stored: file:/etc/antsible/deploy.key # A file on the server
# stored: env:DEPLOY_KEY                # An environment variable on the server
#
# Fields always read from another credential, so one change updates both:
# links:
#   username: admin-password            # The same field of that credential.
#   passphrase: admin-password.password # Or a named field of it.
`,

  organization: (facts = {}) => `# An organization: its people, teams and what each may do.
name: ${scalar(facts.name || "Operations")}
members: []

# description: What it looks after, in a sentence.
#
# Who may sign in to it: pam:name, ldap:name, ldap:@group, oidc:email, or everyone.
# members: [pam:sam, ldap:@ops]
#
# teams:
#   web-ops: [pam:sam, pam:pat]
#
# What each may do. Levels: view, use, run, edit, admin (each includes those before).
# Things: all, projects, templates, workflows, schedules, credentials, project:Name, credential:name…
# grants:
#   - to: team:web-ops
#     can: run
#     on: project:Website
#   - to: everyone
#     can: view
#     on: projects
`,

  environment: (facts = {}) => `# An environment: what a project's runs have installed. Antsible builds it into a
# container image; any change here builds it again. Projects choose one with "environment:".
name: ${scalar(facts.name || "Web tools")}
description: Collections and packages for the web servers
# The ansible-core release.
ansible: "2.21"
# The image it starts from (Debian-based images take system packages).
# base: docker.io/library/python:3.12-slim
# Collections from the library; their own Python needs are added for them.
collections: []
#  - community.general
# Python packages, each at a version or "latest".
python: {}
#  boto3: 1.35.0
#  requests: latest
# System packages.
# system: [rsync]
`,
  library: () => `# The organization's collections from Galaxy. Projects tick the ones they use.
collections:
  community.general: { version: 9.5.0 }

#  ansible.posix: { version: 1.6.2 }
#  community.docker: { version: 4.1.0 }
`,
};
