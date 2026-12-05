// What a launch will do, laid out for the confirmation before it runs: the hosts, the values,
// the survey answers (passwords only said to be given), the preset, and a workflow's steps.

// =============================================================================
// Imports
// =============================================================================

import { confirmAction }        from "./confirm.js";
import { element, addFact }     from "./dom.js";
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


// A survey answer as the confirmation shows it.
export function answerText(question, value) {
  if (question.type === "password") return "Given (not shown, never kept)";
  if (question.type === "yes or no") return value ? "yes" : "no";
  return Array.isArray(value) ? value.join(", ") : String(value);
}


// The warning for survey questions no step reads.
export function unusedText(names) {
  return names.length === 1
    ? `“${names[0]}” is not used by any step, so its answer goes nowhere.`
    : `${names.map((name) => `“${name}”`).join(", ")} are not used by any step, so their answers go nowhere.`;
}


// Whether a launch value differs from the template's default (empty and missing alike).
export function changedFrom(fallback, value, name) {
  const plain = (item) => {
    if (item === undefined || item === null || item === "") return name === "check" || name === "diff" ? false : "";
    if (Array.isArray(item)) return JSON.stringify([...item]);
    if (typeof item === "object") return JSON.stringify(Object.entries(item).sort());
    return String(item);
  };
  if (name === "verbosity") return Number(fallback ?? 0) !== Number(value ?? 0);
  if (name === "vars") return plain(fallback ?? {}) !== plain(value ?? {});
  return String(plain(fallback)) !== String(plain(value));
}


// =============================================================================
// Core logic
// =============================================================================

// ``context``: workflow (bool), selected ({hosts, ok}), selectionError, answers, preset.
export function launchSummary(item, values, context) {
  const holder = element("div", "launch-summary");
  const facts  = element("dl", "facts");
  const add = (term, value) => addFact(facts, term, value);
  if (item.problem) add("Problem", element("span", "failed", `${item.problem} The server will refuse to run it.`));
  if (!context.workflow) {
    const { selected } = context;
    if (selected.ok) {
      add(`Hosts (${selected.hosts.length})`, selected.hosts.length ? hostChips(element("div", "host-chips"), selected.hosts)
        : "None: the limit matches no host");
    } else {
      add("Hosts", context.selectionError || "They could not be listed; Ansible will decide when it runs.");
    }
    // A value that differs from the template's default is marked, so a change is not missed.
    for (const name of item.ask) {
      const shown = valueText(name, values[name]);
      if (!changedFrom(item.defaults?.[name], values[name], name)) {
        add(FIELDS[name].label, shown);
        continue;
      }
      const marked = element("span", "changed-value");
      marked.append(typeof shown === "string" ? element("strong", "", shown) : shown,
                    element("span", "tag changed", "changed"));
      marked.title = `The template's own is ${valueText(name, item.defaults?.[name]) || "nothing"}`;
      add(FIELDS[name].label, marked);
    }
  } else {
    const steps = element("ol", "launch-steps");
    steps.append(...item.steps.map((step) => element("li", "", stepText(step))));
    add("Steps", steps);
  }
  for (const question of item.survey ?? []) {
    if (!(question.name in context.answers)) continue;
    const value = context.answers[question.name];
    add(question.label, answerText(question, value));
  }
  add("Preset", item.presets.find((entry) => entry.slug === context.preset)?.label);
  holder.append(facts);
  return holder;
}

export function confirmLaunch(item, values, context) {
  return confirmAction(`Run ${item.name}?`, launchSummary(item, values, context), "Run", "Go back", false);
}
