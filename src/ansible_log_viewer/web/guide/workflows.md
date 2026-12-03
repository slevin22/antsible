# Workflows

A workflow runs steps in an order: each waits for the steps before it, and may run only on some
outcomes.

![How a workflow's steps wait on each other](workflow.svg)

## Steps

| A step | Does |
|---|---|
| `run: deploy-web` | runs a template (`project/template` for another project's) |
| `sync: project` | syncs the workflow's project |
| `switch: "{{ answers.size }}"` with `cases:` | chooses a branch by value |

`after:` says what a step waits for: `after: check` (succeeded), or
`after: { check: failed }`, or several. With several, `join: all` (the default) waits for every
one, `join: any` for the first. `when:` skips a step when its condition is false.

## The builder

**New…, Workflow** and **Edit workflow** open the builder: steps drawn as a graph, with their
settings beside it. Drag from a step's port to another to connect them; select a connection
and press Delete to remove it. Drag steps to place them (positions are saved), add notes, and
use **Tidy up** to lay the graph out again. The survey and presets are in folds below.

## Watching one run

A workflow run's page shows the graph with each step's state, and follows the step that is
running; its runs open as ordinary run pages, each linking back to the workflow run.
