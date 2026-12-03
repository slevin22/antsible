# Templates and launching

A template runs one playbook on one or more inventories, with keys, defaults and questions.

## Making one

**New…, Template** on the Launch page opens a five-step form:

1. **What it runs:** name, project, group, playbook (chosen from those the project's sync
   found) and where the hosts come from: named [inventories](inventories.md) (several are
   combined) or an inventory file.
2. **Defaults:** limit, tags, skipped tags, forks, verbosity, check mode, diff, become, and
   extra variables.
3. **Keys and launch:** the [keys](keys.md) it uses, and what people may change when they launch.
4. **Survey:** questions asked at launch; each answer becomes a variable.
5. **Presets:** named sets of answers and launch values, chosen with one click.

*Review and save* shows the template's file before saving it; *Start from an example* opens an
example file instead.

## Surveys

| Type | Asks for |
|---|---|
| text, long text | words |
| password | a secret: never stored with the run, masked in the log |
| list | several values |
| choice, multiple choice | one or more of a list of options |
| whole number, decimal | a number, with optional limits |

Options may be written out, or worked out at launch: `{ inventory: hosts, of: web }`,
`{ git: tags, newest_first: true }`, or `{ file: versions.yml, key: releases }`. A question can
depend on an earlier answer (`{{ answers.environment }}`).

## Launching

Choose a template, fill in what it asks, and press **Run**. The **selection check** shows which
hosts the run would touch, and the tags the playbook has (click a tag to run only it; click
again to skip it). Before anything starts, a confirmation lists the hosts and the values you gave.

> Answers and launch values are never treated as templates by Ansible: `{{ ... }}` in an answer
> stays text. And no `ansible_` variable (which can change how Ansible connects) may be set at
> launch unless the template allows it by name in `allow_vars`.

## Presets

**Save as preset** on the Launch page turns what the form holds now into a preset (never
passwords). Presets live in the template's file, or one per file in `presets.d/`.

## Time limit

`time_limit: 30` (minutes; **Time limit** in the form) stops a run that takes longer, as **Cancel**
would, and marks it *timed out*. Its SSH keys stay loaded in the run's agent only that long, and
five minutes more. Without one, a run may take as long as it needs, and its keys stay loaded for
up to 12 hours.

## Telling people

```yaml
notify:
  when: failure      # or fixed (works again after failing), or always
  to: [team:web-ops, ops@example.com]
```

When a run ends as the rule asks, Antsible emails its result, the hosts in trouble and a link to
the run, never secrets or log text. Workflows take the same `notify`. Each person may also choose
**Email me** on the Launch page (local accounts, at their account's address); Profile lists
those choices.
