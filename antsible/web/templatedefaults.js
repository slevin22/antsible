// Server settings, Template defaults: a value for each template setting a template's file may
// leave out (forks, check, ...). A template's own value wins; one that leaves the setting out
// follows the server's default here, and Antsible's own when this is empty too. Saved in
// instance.yml, like the rest of the instance's settings.

// =============================================================================
// Imports
// =============================================================================

import { element, setText }                            from "./dom.js";
import { choice, labelled, numberField, numberIn, radios } from "./forms.js";
import { plural }                                       from "./format.js";
import { saveInstanceChange }                           from "./instanceform.js";
import { fetchJson }                                    from "./session.js";


// =============================================================================
// Constants
// =============================================================================

// The settings, in the order the template form shows them, with their limits as the server
// takes them (config/kinds.py TEMPLATE_DEFAULTS).
export const FIELDS = [
  { id: "forks", label: "Forks", kind: "number", min: 1, max: 500, unit: "hosts at once" },
  { id: "strategy", label: "Strategy", kind: "choice",
    options: [["linear", "Linear: each task on every host, then the next"], ["free", "Free: each host at its own pace"],
              ["host_pinned", "Host pinned: free, on at most Forks hosts at once"]] },
  { id: "time_limit", label: "Time limit", kind: "number", min: 1, max: 10080, unit: "minutes" },
  { id: "verbosity", label: "Verbosity", kind: "choice", options: [0, 1, 2, 3, 4].map((level) => [level, level ? "-" + "v".repeat(level) : "Normal"]) },
  { id: "check", label: "Run mode: check", kind: "flag", help: "Says what would change, and changes nothing" },
  { id: "diff", label: "Diff", kind: "flag", help: "Shows changes to files" },
  { id: "become", label: "Become", kind: "flag", help: "Runs tasks with sudo or similar" },
];


// =============================================================================
// Helpers
// =============================================================================

// A value as people read it: Antsible's own default for nothing set.
export function shown(field, value) {
  if (value === undefined || value === null || value === "") {
    return { forks: "5", strategy: "Linear", time_limit: "No limit", verbosity: "Normal" }[field.id] ?? "Off";
  }
  if (field.kind === "flag") return value ? "On" : "Off";
  if (field.id === "verbosity") return value ? "-" + "v".repeat(value) : "Normal";
  if (field.id === "time_limit") return `${value} minutes`;
  return String(value);
}

// How many templates follow a setting and how many set their own, in a sentence.
export function followText(total, own) {
  if (!total) return "No templates yet.";
  return `${plural(total - own, "template")} ${total - own === 1 ? "follows" : "follow"} it; ${own} ${own === 1 ? "sets its" : "set their"} own.`;
}

// The control for one setting; ``set(value)`` is told the value chosen, or undefined for none
// (Antsible's own default).
function control(field, value, builtin, set) {
  if (field.kind === "number") {
    const box = numberField(value ?? "", { min: field.min, max: field.max, unit: field.unit, placeholder: shown(field, builtin),
                                           label: field.label, change: set });
    box.input.dataset.field = field.id;
    return box;
  }
  if (field.kind === "flag") {
    return radios([["", `Antsible's own (${shown(field, builtin)})`], ["true", "On"], ["false", "Off"]],
                  value === undefined ? "" : String(value), (chosen) => set(chosen === "" ? undefined : chosen === "true"), field.label);
  }
  const box = choice([["", `Antsible's own (${shown(field, builtin)})`], ...field.options.map(([key, text]) => [String(key), text])],
                     value === undefined ? "" : String(value), field.label);
  box.addEventListener("change", () => {
    set(box.value === "" ? undefined : field.id === "verbosity" ? Number(box.value) : box.value);
  });
  return box;
}


// =============================================================================
// Core logic
// =============================================================================

// Draw the template defaults into ``node``.
export async function drawTemplateDefaults(node) {
  setText(node, "Reading…");
  let found, orgs;
  try {
    [found, orgs] = await Promise.all([fetchJson("api/settings/template-defaults"), fetchJson("api/orgs")]);
  } catch (error) {
    setText(node, `The template defaults could not be read: ${error.message}`);
    return;
  }
  const chosen = { ...found.defaults };
  const rows   = element("div", "builder-head template-defaults");
  for (const field of FIELDS) {
    const set  = (value) => { if (value === undefined) delete chosen[field.id]; else chosen[field.id] = value; };
    const help = [field.help, followText(found.templates, found.own[field.id] ?? 0)].filter(Boolean).join(". ");
    rows.append(labelled(field.label, control(field, chosen[field.id], found.builtin[field.id], set), help));
  }
  const note   = element("p", "small failed");
  note.hidden  = true;
  const said   = element("p", "small");
  said.setAttribute("role", "status");
  const save   = element("button", "button-primary", "Save");
  save.type    = "button";
  const review = element("div", "builder");
  review.hidden = true;
  save.addEventListener("click", async () => {
    // A number box holding something the server would refuse stops the save, named.
    for (const field of FIELDS.filter((item) => item.kind === "number")) {
      const box = node.querySelector(`[data-field="${field.id}"]`);
      const problem = box.validity.badInput ? "A whole number" : numberIn(box.value, field).problem;
      if (problem) {
        note.hidden = false;
        setText(note, `${field.label}: ${problem}`);
        box.focus();
        return;
      }
    }
    note.hidden = true;
    save.disabled = true;
    setText(said, "Saving…");
    await saveInstanceChange(review, orgs, (draft) => { draft.template_defaults = { ...chosen }; }, (saved) => {
      review.hidden = true;
      drawTemplateDefaults(node).then(() => {
        if (saved) setText(node.querySelector("[role=status]"), "Saved in instance.yml. Templates that follow a default use it from their next launch.");
      });
    });
    if (review.childElementCount) review.hidden = false;
  });
  const actions = element("div", "form-actions");
  actions.append(save);
  node.replaceChildren(
    element("p", "small muted", "Values for templates that leave a setting out of their file. A template's own value always wins; one left empty here follows Antsible's own default. A template's form shows these as its empty fields' placeholders."),
    rows, note, said, actions, review);
}
