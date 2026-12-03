// What a launch will do, laid out for the confirmation before it runs: the hosts, the values,
// the survey answers (passwords only said to be given), the preset, and a workflow's steps.

// =============================================================================
// Imports
// =============================================================================

import { confirmAction }        from "./confirm.js";
import { element }              from "./dom.js";
import { hostChips }            from "./launchcheck.js";
import { FIELDS }               from "./launchvalues.js";


// =============================================================================
// Helpers
// =============================================================================

function stepText(step) {
  if (step.action === "sync") return `${step.name}: sync the project`;
  if (step.action === "switch") return `${step.name}: choose by ${step.target}`;
  return `${step.name}: run ${step.target}`;
}

function valueText(name, value) {
  if (name === "vars") {
    const lines = Object.entries(value ?? {}).map(([key, item]) => `${key} = ${typeof item === "object" ? JSON.stringify(item) : item}`);
    return lines.length ? element("pre", "mono small", lines.join("\n")) : "";
  }
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (Array.isArray(value)) return value.join(", ");
  if (name === "limit") return value || "Every host the playbook targets";
  return String(value);
}


// =============================================================================
// Core logic
// =============================================================================

// ``context``: workflow (bool), selected ({hosts, ok}), selectionError, answers, preset.
export function launchSummary(item, values, context) {
  const holder = element("div", "launch-summary");
  const facts  = element("dl", "facts");
  const add = (term, value) => {
    if (value === undefined || value === null || value === "") return;
    const cell = element("dd");
    cell.append(value);
    facts.append(element("dt", "", term), cell);
  };
  if (!context.workflow) {
    const { selected } = context;
    if (selected.ok) {
      add(`Hosts (${selected.hosts.length})`, selected.hosts.length ? hostChips(element("div", "host-chips"), selected.hosts)
        : "None: the limit matches no host");
    } else {
      add("Hosts", context.selectionError || "They could not be listed; Ansible will decide when it runs.");
    }
    for (const name of item.ask) add(FIELDS[name].label, valueText(name, values[name]));
  } else {
    const steps = element("ol", "launch-steps");
    steps.append(...item.steps.map((step) => element("li", "", stepText(step))));
    add("Steps", steps);
  }
  for (const question of item.survey ?? []) {
    if (!(question.name in context.answers)) continue;
    const value = context.answers[question.name];
    add(question.label, question.type === "password" ? "Given (not shown, never kept)"
      : Array.isArray(value) ? value.join(", ") : String(value));
  }
  add("Preset", item.presets.find((entry) => entry.slug === context.preset)?.label);
  holder.append(facts);
  return holder;
}

export function confirmLaunch(item, values, context) {
  return confirmAction(`Run ${item.name}?`, launchSummary(item, values, context), "Run", "Go back", false);
}
