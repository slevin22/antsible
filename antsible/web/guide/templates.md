# Templates and launching

A template runs one playbook on one or more inventories, with credentials, defaults and questions.

## Making one

**New…, Template** on the Launch page opens a five-step form:

1. **What it runs:** name, project, group, playbook (chosen from those the project's sync
   found) and where the hosts come from: named [inventories](inventories.md) (several are
   combined) or an inventory file.
2. **Defaults:** limit, tags, skipped tags, forks, strategy (**Free** lets each host go at its own
   pace), verbosity, check mode, diff, become, and
   extra variables. **+ Add to survey** beside a value lets people change it at launch, with
   the default filled in.
3. **Credentials:** the [credentials](credentials.md) it uses. Search for one by name and choose it; × takes it off.
4. **Survey:** first the launch values added from the Defaults step, then questions asked at
   launch; each answer becomes a variable.
5. **Presets:** named sets of answers and launch values, chosen with one click.

Someone who may edit a template also gets an **Extra variables** box when launching it, even
where the template does not let others change variables: they could open them in its file
anyway. Ansible's own connection variables (`ansible_…`) stay refused unless the template
allows them.

Variables at launch are YAML, `name: value` a line, with lists and nested values as in a
playbook. The box checks them as you type, as a launch would, and says under itself what is
wrong and on which line: YAML that does not read, a name that is not a plain variable name, or
an `ansible_…` variable the template does not allow.

### Settings left empty follow the server

Forks, strategy, time limit, verbosity, check mode, diff and become may be left empty. An empty
one is not written to the template's file, and follows the server's default for it (**Server
settings, Template defaults**), or Antsible's own when the server sets none: forks 5, the
strategy Ansible uses (linear), no time limit, normal verbosity, and the rest off. The empty field
says which, as in "Server default: 10"; choosing its first option, or emptying a number box, puts
a setting back to following the default. A value the template sets itself always wins, even one
that says the same as the default.

Changing a server default changes every template that follows it from its next launch, schedule,
workflow step or preset. The Launch page marks a value that comes from it, as in "Forks 10
(server default)".

*Review the change* shows the template's file before saving it; *Start from an example* opens the
code editor at once with a complete example template, with whatever the form holds filled in.

## Surveys

| Type | Asks for |
|---|---|
| text, long text | words |
| password | a secret: never stored with the run, masked in the log |
| list | several values |
| choice, multiple choice | one or more of a list of options |
| whole number, decimal | a number, with optional limits |
| yes or no | a tick box; the playbook gets a real `true` or `false` (no default means `false`), so `when: should_fail` and `| bool` need no conversion. Never required, no limits; API, schedule and preset answers must be `true` or `false`, not text |

Options may be written out as a list, or worked out at launch from a source named in
`options:`:

| Source | Its settings | Gives |
|---|---|---|
| `inventory: hosts` (or `groups`) | `of` (a group), `matching` (a pattern such as `web*`) | hosts or groups of the template's inventory |
| `git: tags` (or `branches`) | `repository`, `newest_first`, `limit` | the repository's branches or tags |
| `file: versions.yml` | `repository`, `key` (such as `sites.names`) | a list in a file of the project |
| `url: "https://cmdb.example.com/sites"` | `key`, `token` | a list from a web address: JSON, or one option per line |
| `command: scripts/sites.sh` | `args` (a list), `key` | what a script in the template's repository prints |

```yaml
survey:
  environment:
    label: Which environment?
    type: choice
    options:
      - staging
      - production
  web_host:
    label: Which host?
    type: choice
    options:
      inventory: hosts
      of: web
  site:
    label: Site
    type: choice
    options:
      command: scripts/sites.sh
      args:
        - eu
```

A question can depend on an earlier answer (`{{ answers.environment }}`); in a web address the
answer is escaped, and it may fill in only the path and query, never the host, since a token
credential may be sent there. Addresses go through Antsible's checked fetcher: public hosts, or ones
the organization allows in org.yml (`outbound: hosts`), with a size cap and a time limit. `token`
must be one of the template's own token credentials, sent as the bearer. A script runs as a run
would (in the project's environment, in a container when Podman is there), with a 15-second limit
and none of the template's secrets. Options are kept for 30 seconds; **Retry** asks again at once.

## Launching

Choose a template, fill in what it asks, and press **Run**. **Run selection check** asks Ansible
which hosts the run would touch, and the tags the playbook has (click a tag to run only it; click
again to skip it). It reads the inventory, so it runs only when asked, for up to two minutes;
changing a value afterwards says the answer is out of date. If Ansible does not answer in time, it
says what Ansible said last. Before anything starts, a confirmation lists the values you gave and
the hosts, when a check was run with those values.

In the table view, tick rows to act on several at once: **Run** (templates that ask for nothing
and have no survey, each with its own values), **Clone**, **Move to group…** (things of one
project), **Change a setting…** (give the ticked templates a credential, inventory, tag, skipped
tag or launch question, or take one away; or set or clear their forks, verbosity, check, diff,
become, time limit, strategy or inventory file; a workflow has none of its own, so it changes
the templates its steps run) and **Delete**. Each asks once, and anything you may not change is left
out and said so. Change a setting… shows each change before saving it, and touches only that
setting in each file.

> Answers typed at launch are never treated as templates, by Antsible or Ansible: `{{ ... }}` in
> an answer stays text. And no `ansible_` variable (which can change how Ansible connects) may be set at
> launch unless the template allows it by name in `allow_vars`.

## Filling in with {{ }}

A template's **limit** and **tags** may read the survey and the time, filled in by Antsible at
launch, so one template serves every region or every day:

```yaml
limit: "{{ survey.region }}_web"
```

| Name | Is |
|---|---|
| `survey.name` | the answer to that question (never passwords) |
| `now.date`, `now.time`, `now.weekday`, `now.iso` | the server's time at launch |
| `template.name`, `project.name`, `who` | what runs, and who started it |

Fields that take `{{ }}` show what it becomes underneath as you type, and a **{ }** button lists
the names you can use there. A name that does not exist (a typo) is refused rather than left
empty, and a limit that fills in to nothing is refused rather than reaching every host. What
`{{ }}` gives is checked again as a typed value would be. It can only read, never run anything,
and it cannot build anything huge: at most 10,000 characters of text or 1,000 items of a list.


## The playbook's readme

On Launch, a template's playbook readme opens in a panel to the right of the template, so it
can be read while the form is filled in (see [Projects, Readmes](projects.md#readmes)).
**Edit readme** changes it where it may be changed, and **Fullscreen** fills the window (Escape
goes back). Its fold button folds it to a strip, as on any panel. When the window is too narrow
for the template's form, the readme folds to a strip by itself, and the strip opens it as a
pop-up over the page (**Close**, Escape or a click outside puts it back). On a phone it is a tab.

## Editing the playbook

**Edit playbook** on the Launch page opens the playbook a template runs in the editor, checked
as you type (YAML that reads, and a list of plays). It saves only where the project's files are a
folder on the server; a project from Git keeps a copy that the next sync replaces, so the page
says to change the playbook in its repository instead. Saving needs permission to edit the
project, and is refused if the file changed since it was opened.

Under the editor, **Roles it loads** lists the roles the playbook pulls in (from `roles:`,
`include_role`, `import_role`, and the roles those depend on), each with how many of the project's
playbooks use it, so a change to a shared role is not a surprise. Open a role to see its files,
and a file to change it in the same editor, with the same check that it has not changed since it
was opened; a project from Git shows it read only. A role from a collection, or one named by a
variable, is listed as *not in this project*. Only a role's own text files are offered (at most
256 KiB each, never through a link out of the repository), and a saved file is never left
runnable. The playbook's page in Projects lists them too.

**Save as preset** on the Launch page turns what the form holds now into a preset (never
passwords). Presets live in the template's file, or one per file in `presets.d/`.

## Time limit

`time_limit: 30` (minutes; **Time limit** in the form) stops a run that takes longer, as **Cancel**
would, and marks it *timed out*. Its SSH keys stay loaded in the run's agent only that long, and
five minutes more. Without one, a run may take as long as it needs, and its credentials stay loaded
for up to 12 hours. Left empty, a template takes the server's default time limit (Server settings,
Template defaults), if there is one; `time_limit: none` (**No limit** in the form) keeps it
without a limit even then.

## Telling people

```yaml
notify:
  when: failure      # or fixed (works again after failing), or always
  to:
    - team:web-ops
    - ops@example.com
```

When a run ends as the rule asks, Antsible emails its result, the hosts in trouble and a link to
the run, never secrets or log text. Workflows take the same `notify`. Each person may also choose
**Email me** on the Launch page (local accounts, at their account's address); Profile lists
those choices.

## Launching by webhook

A template or workflow can be launched by a push to a repository, or anything that can send a
signed request:

```yaml
webhook:
  provider: github
  branch: main
```

(**Launch by webhook** on the Defaults step, or in a workflow's builder.) Once saved, its
editors choose **Address** beside *Webhook* on the Launch page and make an address and a
secret, shown once; making new ones stops the old. The address and secret are kept by Antsible,
the secret in the organization's vault, never in a file.

A call launches only when it is signed right (GitHub, Gitea and Forgejo sign with the secret;
GitLab sends it as its token; anything else signs with `X-Antsible-Signature: sha256=<HMAC>`),
is about the branch (for a push), and comes more than a few seconds after the last launch. It
launches with the template's defaults, so a survey whose questions need answers cannot be
launched this way. Launches and refusals are in the activity log, as `webhook:github` and so on.
