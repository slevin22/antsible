# Workflows

A workflow runs steps in an order: each waits for the steps before it, and may run only on some
outcomes.

![How a workflow's steps wait on each other](workflow.svg)

## Steps

| A step | Does |
|---|---|
| `run: deploy-web` | runs a template (`project/template` for another project's) |
| `sync: project` | syncs the workflow's project |
| `switch: "{{ workflow.size }}"` with `cases:` | chooses a branch by value |

`after:` says what a step waits for: `after: check` (when it succeeded), a list of steps, or
steps each with the outcome wanted. With several, `join: all` (the default) waits for every
one, `join: any` for the first. `when:` skips a step when its condition is false.

```yaml
steps:
  check:
    run: check-web
  deploy:
    run: deploy-web
    after: check            # once check succeeded
  rollback:
    run: rollback-web
    after:
      deploy: failed        # succeeded, failed or finished
  tell:
    run: notify
    after:                  # several: every one, or with join: any the first
      - deploy
      - rollback
    join: any
```

A run step sets whatever a person could set launching its template: a `preset:` (its values
and answers come first, the step's own go over them), each launch value the template lets
change (limit, tags, skipped tags, check mode, diff, verbosity, extra variables) and its survey's
answers. Any of them may read the workflow's answers: `answers: { release: "{{
workflow.release }}" }` passes the answer on as it is (a list stays a list). A password answer
can only be passed on this way, from one of the workflow's own password questions; it is never
written in the file. The template's own `{{ survey.* }}` limit is then filled in from the
step's answers, as at launch.

A workflow's survey answer reaches a step only where the step maps it, such as `vars: {
should_fail: "{{ workflow.should_fail }}" }`, and the template must let that variable be set at
launch (**Template › Defaults › variables that may be set at launch**). An answer no step maps
goes nowhere; the builder marks such questions "unused" in the Survey fold.

### A workflow as a step

A step can run another workflow, from this project or, written `project/workflow`, another:

```yaml
release-web:
  workflow: deploy-web
  answers: { release: "{{ workflow.release }}" }
  after: build
```

It starts a run of that workflow as the person who launched this one, with its answers
(`{{ workflow.name }}` passes this workflow's, a password only that way), and ends as that run
ends: succeeded, failed or cancelled. Values the steps before it handed on reach its run steps
too, and what its own steps hand on comes back to the steps after it. Cancelling this run
cancels that one. Its run's page says which run started it, and the step links to it.
Workflows never run each other in a loop, and run each other at most five deep; in the builder
it is **Run a workflow**.

### Handing values on with `set_stats`

What a step's playbook gives with `ansible.builtin.set_stats` (for the whole run, the default
`per_host: false`) is handed on to every run step after it, however far down, as extra
variables. They are laid over the template's own variables and under the step's. They reach
only a template that lets variables be set at launch (its **Defaults** step): a playbook's
output never changes a template whose author did not open it, and the step's row says what it
was not given and why. When two earlier steps give the same name, the one that ended last wins.

```yaml
- ansible.builtin.set_stats:
    data:
      release: "{{ version }}"
```

Some values are never handed on, and the step's row names them under "Not handed on":
- a value the run's log masked as a secret (pass secrets with credentials instead);
- Ansible's and Antsible's own variables (names starting `ansible_` or `antsible_`), which could
  change how the next step connects;
- anything past 64 KB for one step.

## The builder

**New…, Workflow** and **Edit workflow** open the builder: steps drawn as a graph, with their
settings beside it. Drag from a step's port to another to connect them; select a connection
and press Delete to remove it. Drag steps to place them (positions are saved), add notes, and
use **Tidy up** to lay the graph out again. **Add a step** adds one that waits for the chosen
step; **Add a step before** adds one above it that takes over what the chosen step waited for,
and the chosen step then waits for it. The survey and presets are in folds below.

Removing a step that others wait for asks first, naming each of them and what it will lose
(a step that waited only for the removed one starts at once). The dialog can instead make them
wait for what the removed step waited for.

## Watching one run

A workflow run's page shows the graph with each step's state, and follows the step that is
running; its runs open as ordinary run pages, each linking back to the workflow run. In the table
of workflow runs, tick rows to **Cancel** those still running or **Delete** finished ones, with
one confirmation for all. The headline counts every step that is over (succeeded, failed,
skipped, not needed or cancelled) as done. A step's row also lists the variables its playbook
handed on to the steps after it with `set_stats` ("Handed on: release = 1.0"), and the names
held back because they looked secret or were not allowed ("Not handed on").

### Resuming a run

A run that failed, was cancelled or was interrupted, or one where a step failed even though a
later step handled it, has **Resume**. It starts a new run of the same workflow with the same
answers and preset, and keeps the steps that went well: their runs and the values they handed
on. The rest run again. A step is kept only when it still does what it did then, every step it
waits for is kept too and it would still start after them, so a rescue step that ran because
another failed is not kept: it runs again only if that step fails again. An approval is never
kept: it is asked again, so nobody passes it on an answer given to someone else's run. Only
whoever started the run, or someone who may edit the workflow, may resume it. The run's
passwords were never kept, so Resume asks for them. The new run says which run it resumed.

## Approvals

A step can wait for someone to approve the run before it goes on:

```yaml
go-ahead:
  approve:
    - team:release-leads
    - pam:sam
  message: Deploy to production now?
  wait: 120          # minutes; leave it out to wait for ever
  when_late: deny    # or wait
  after: check
```

The **Approvals** page lists the approvals waiting in the organization's running workflows,
each with when its run started (to tell two runs of one workflow apart). A waiting approval
can also be answered on the workflow run's own page, beside the step.
Those named may **Approve** or **Deny**, with a reason kept in the activity log; a denied
approval fails its step, so the steps after it do not run. Tick several approvals to **Approve**
or **Deny** them together with one reason. Nobody approves a run they started,
unless they are an administrator (logged as *approved own run*) or the organization sets
`self_approval: true` in its `org.yml`. In the builder it is **Wait for approval**.

## Emails and webhooks

```yaml
tell:
  email:
    to:
      - team:web-ops
      - ops@example.com
    subject: "Release {{ workflow.release }} is out"
    text: "The check said {{ steps.check.state }}."
  after: deploy
hook:
  webhook:
    url: https://hooks.example.com/release
    credential: hook-token
    body:
      release: "{{ workflow.release }}"
  after: deploy
```

An **email** step writes to people, groups or teams (their accounts' addresses) and to addresses the
organization allows in `org.yml` (`outbound: email`, such as `"@example.com"`). A **webhook** step
sends a request through Antsible's checked fetcher: https only, no internal address unless `org.yml`
allows that host (`outbound: hosts`), no redirects; `credential` names a token credential sent as
the bearer authorization. `{{ }}` reads the workflow's answers (never its passwords) and its steps'
states; in the address it may fill in the path and query, never the host. In the builder:
**Send an email** and **Call a webhook**.
