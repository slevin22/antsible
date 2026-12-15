// The Launch form's values: the fields a template lets people change, reading them back, and
// the text forms of variables (YAML) and lists.

// =============================================================================
// Imports
// =============================================================================

import { element, helpLink } from "./dom.js";
import { pickMany }          from "./pickmany.js";
import { toYaml }            from "./yamlout.js";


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
  vars     : { label: "Variables",        help: "YAML, one per line, as name: value. Lists and nested values may be written as in a playbook." },
  inventories: { label: "Inventories",    help: "The hosts it runs on; several are merged, as Ansible does." },
  credentials: { label: "Credentials",    help: "What the run may use to sign in, unlock or call out." },
};

// What may be chosen for a list asked at launch (inventories, credentials), set by the page
// once it has read them: [value, label] pairs.
const CHOICES = {};
export function setChoices(name, pairs) {
  CHOICES[name] = pairs;
}

// Whether the template needs a limit (require_limit): its field then says so and may not be
// left empty. Set by the page for the template it shows.
let limitRequired = false;
export function setLimitRequired(on) {
  limitRequired = Boolean(on);
}

// How the Variables box checks what is typed, set by the page for the template it shows: the
// text to a promise of { problem, line } from the server, which reads YAML as a launch does,
// or of null when it could not say. Checked after a pause in typing, not on every key.
let checkVariables = null;
const CHECK_PAUSE_MS = 400;
export function setVariablesCheck(check) {
  checkVariables = check;
}


// =============================================================================
// Helpers
// =============================================================================

export function words(list) {
  return list.split(",").map((item) => item.trim()).filter(Boolean);
}

// Names that look like they hold a secret, as the log's redactor reads them (redaction.py).
const SECRET_NAME = /password|passwd|passphrase|(?:^|_)(?:pass|pwd|secrets?|tokens?|credentials?|psk|cookies?|authorization|apikey)(?:_|$)|(?:api|private|access|secret|auth|encryption|signing|master)_key(?:_|$)/;
const SAFE_NAME   = /^(?:update_password|no_log|password_lock|token_type)$|_(?:file|path|dir|name|policy|length|expires?|expiry|age|type)$/;

// The top-level names in a Variables text: each line that starts at the margin with
// "name:". Lines of a nested value are indented, and comments and list items are not names.
const TOP_NAME = /^(["']?)([^\s#:"'-][^:"']*)\1\s*:(?:\s|$)/;

// The variable names in a Variables text that look secret: typed here they are masked in the
// log, but kept as typed with the run (What was asked) and reused by Run again.
export function secretLookingNames(text) {
  const names = text.split("\n").map((line) => TOP_NAME.exec(line)?.[2].trim()).filter(Boolean);
  return names.filter((name) => {
    const snake = name.replace(/(?<=[a-z0-9])(?=[A-Z])/g, "_").toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "");
    return SECRET_NAME.test(snake) && !SAFE_NAME.test(snake);
  });
}

// Variables as the YAML the field shows. Each is written on its own so an empty one ("", [] or
// {}) is spelled out rather than left out, as toYaml would.
export function showVariables(variables) {
  return Object.entries(variables).map(([name, value]) => {
    const empty = value === null || value === "" || (typeof value === "object" && !Object.keys(value).length);
    return empty ? `${name}: ${value === null ? "null" : JSON.stringify(value)}` : toYaml({ [name]: value });
  }).join("\n");
}

// The launch values a run was given, by the form's names.
export function askedValues(asked) {
  return { limit: asked.limit, tags: asked.tags, skip_tags: asked.skip_tags, check: asked.check,
           diff: asked.diff, verbosity: asked.verbosity, vars: asked.variables,
           ...(asked.inventories ? { inventories: asked.inventories } : {}),
           ...(asked.credentials ? { credentials: asked.credentials } : {}) };
}


// =============================================================================
// Core logic
// =============================================================================

// One launch value's field, labelled, with its help.
export function field(name, value) {
  const about = FIELDS[name];
  const label = element("label", name === "check" || name === "diff" ? "form-field bool" : "form-field");
  let input;
  if (name === "inventories" || name === "credentials") {
    // Chosen from the organization's, by search; the list goes with the form as JSON in a
    // hidden box, so it is read like any other field.
    const kept = element("input");
    kept.type  = "hidden";
    kept.name  = name;
    kept.value = JSON.stringify(value ?? []);
    const pairs = CHOICES[name] ?? (value ?? []).map((item) => [item, item]);
    const picker = pickMany({
      options: pairs.map(([key]) => key), chosen: value ?? [], labels: Object.fromEntries(pairs),
      change: (list) => { kept.value = JSON.stringify(list); },
      placeholder: `Search the ${name}`, label: about.label, none: `There are no ${name} here.`,
      unknown: "Not one you may use here",
    });
    // A div, not a label: a label holding the chips' buttons would send their clicks to the box.
    const holder = element("div", "form-field");
    holder.append(element("span", "name", about.label), picker, kept, element("span", "help", about.help));
    return holder;
  }
  if (name === "check" || name === "diff") {
    // Box first, as every check box field has it (forms.js checkField), so the boxes line up
    // whatever their labels' lengths.
    input = element("input");
    input.type    = "checkbox";
    input.checked = value;
    input.name    = name;
    label.append(input, element("span", "name", about.label), element("span", "help", about.help));
    return label;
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
    const warning = element("span", "help warn-text");
    warning.hidden = true;
    const check = () => {
      const found = secretLookingNames(input.value);
      warning.hidden = !found.length;
      warning.replaceChildren(found.length ? `${found.join(", ")} look${found.length === 1 ? "s" : ""} like a secret. `
        + "Typed here, it is hidden in the log but kept as typed with the run and reused by Run again. "
        + "Ask for it with a survey password question, or keep it in a credential. " : "");
      if (found.length) warning.append(helpLink("templates/surveys", "Survey password questions, in the Guide"));
    };
    // What the server says is wrong with the text, kept until a later check says otherwise.
    const problem = element("span", "help failed");
    problem.id     = "vars-problem";
    problem.hidden = true;
    problem.setAttribute("aria-live", "polite");
    input.setAttribute("aria-describedby", problem.id);
    const show = (text) => {
      problem.hidden = !text;
      problem.textContent = text;
      input.classList.toggle("field-problem", Boolean(text));
      if (text) input.setAttribute("aria-invalid", "true");
      else      input.removeAttribute("aria-invalid");
    };
    let timer = 0;
    let latest = 0;
    const checkSoon = () => {
      clearTimeout(timer);
      const ask = checkVariables;
      if (!ask) return;
      timer = setTimeout(async () => {
        const mine = ++latest;
        const text = input.value;
        const found = await ask(text);
        // An answer for older text, or none at all, changes nothing.
        if (!found || mine !== latest || text !== input.value) return;
        show(found.problem ?? "");
      }, CHECK_PAUSE_MS);
    };
    input.addEventListener("input", () => { check(); checkSoon(); });
    label.append(element("span", "name", about.label), input, problem, element("span", "help", about.help), warning);
    input.name = name;
    input.spellcheck = false;
    check();
    return label;
  } else {
    input = element("input", "field");
    // An answer is kept exactly as typed: its spaces may be meant.
    input.dataset.keepSpaces = "";
    input.value = Array.isArray(value) ? value.join(", ") : value;
  }
  input.name = name;
  input.spellcheck = false;
  const required = name === "limit" && limitRequired;
  if (required) {
    input.required = true;
    input.setAttribute("aria-required", "true");
  }
  label.append(element("span", "name", required ? `${about.label} (required)` : about.label), input,
               element("span", "help", required ? "Hosts or groups, separated by commas. This template does not run without one." : about.help));
  return label;
}

// Put a value's field in place of the one the form shows.
export function replaceField(container, name, value) {
  container.querySelector(`[name="${name}"]`)?.closest(".form-field").replaceWith(field(name, value));
}

// The values the form holds for the names the template asks. Variables go as the YAML typed;
// the server reads them, and says which line it could not.
export function readValues(form, ask) {
  const values = {};
  for (const name of ask) {
    const input = form.querySelector(`[name="${name}"]`);
    if (!input) continue;
    if (name === "check" || name === "diff") values[name] = input.checked;
    else if (name === "verbosity")         values[name] = Number(input.value);
    else if (name === "vars")              values[name] = input.value;
    else if (name === "inventories" || name === "credentials") values[name] = JSON.parse(input.value || "[]");
    else if (name === "limit")             values[name] = input.value.trim();
    else                                   values[name] = words(input.value);
  }
  return values;
}
