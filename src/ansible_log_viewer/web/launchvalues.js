// The Launch form's values: the fields a template lets people change, reading them back, and
// the text forms of variables and lists.

// =============================================================================
// Imports
// =============================================================================

import { element } from "./dom.js";


// =============================================================================
// Constants
// =============================================================================

export const FIELDS = {
  limit    : { label: "Limit",            help: "Hosts or groups, separated by commas. Empty runs on every host the playbook targets." },
  tags     : { label: "Only tags",        help: "Run only tasks with these tags, separated by commas." },
  skip_tags: { label: "Skip tags",        help: "Leave out tasks with these tags." },
  check    : { label: "Check run",        help: "Report what would change without changing anything." },
  diff     : { label: "Show changes",     help: "Show what changes in files and templates." },
  verbosity: { label: "Detail",           help: "How much Ansible says: 0 is normal, 4 is everything." },
  vars     : { label: "Variables",        help: "One per line, as name = value. Values are text unless they look like numbers, true or false." },
};


// =============================================================================
// Helpers
// =============================================================================

export function words(list) {
  return list.split(",").map((item) => item.trim()).filter(Boolean);
}

// "name = value" lines into variables. Numbers, true and false keep their type.
export function parseVariables(text) {
  const variables = {};
  for (const [index, line] of text.split("\n").entries()) {
    if (!line.trim()) continue;
    const at = line.indexOf("=");
    if (at < 1) throw new Error(`Line ${index + 1} needs “name = value”.`);
    const name  = line.slice(0, at).trim();
    const value = line.slice(at + 1).trim();
    variables[name] = value === "true" ? true : value === "false" ? false
                    : /^-?\d+(\.\d+)?$/.test(value) ? Number(value) : value;
  }
  return variables;
}

export function showVariables(variables) {
  return Object.entries(variables).map(([name, value]) => `${name} = ${value}`).join("\n");
}

// The launch values a run was given, by the form's names.
export function askedValues(asked) {
  return { limit: asked.limit, tags: asked.tags, skip_tags: asked.skip_tags, check: asked.check,
           diff: asked.diff, verbosity: asked.verbosity, vars: asked.variables };
}


// =============================================================================
// Core logic
// =============================================================================

// One launch value's field, labelled, with its help.
export function field(name, value) {
  const about = FIELDS[name];
  const label = element("label", name === "check" || name === "diff" ? "form-field bool" : "form-field");
  let input;
  if (name === "check" || name === "diff") {
    input = element("input");
    input.type    = "checkbox";
    input.checked = value;
  } else if (name === "verbosity") {
    input = element("select", "field");
    input.append(...[0, 1, 2, 3, 4].map((level) => {
      const option = element("option", "", String(level));
      option.value = String(level);
      return option;
    }));
    input.value = String(value);
  } else if (name === "vars") {
    input = element("textarea", "field");
    input.rows  = 4;
    input.value = showVariables(value);
  } else {
    input = element("input", "field");
    input.value = Array.isArray(value) ? value.join(", ") : value;
  }
  input.name = name;
  input.spellcheck = false;
  label.append(element("span", "name", about.label), input, element("span", "help", about.help));
  return label;
}

// Put a value's field in place of the one the form shows.
export function replaceField(container, name, value) {
  container.querySelector(`[name="${name}"]`)?.closest(".form-field").replaceWith(field(name, value));
}

// The values the form holds for the names the template asks. Throws on unreadable variables.
export function readValues(form, ask) {
  const values = {};
  for (const name of ask) {
    const input = form.querySelector(`[name="${name}"]`);
    if (!input) continue;
    if (name === "check" || name === "diff") values[name] = input.checked;
    else if (name === "verbosity")         values[name] = Number(input.value);
    else if (name === "vars")              values[name] = parseVariables(input.value);
    else if (name === "limit")             values[name] = input.value.trim();
    else                                   values[name] = words(input.value);
  }
  return values;
}
