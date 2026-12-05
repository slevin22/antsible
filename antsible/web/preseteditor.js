// Building presets in the GUI: named sets of survey answers (and, for a template, the launch
// values it lets people change) that fill the launch form in one click. Shared by the template
// form and the workflow builder; each writes the presets to its file.

// =============================================================================
// Imports
// =============================================================================

import { element }                     from "./dom.js";
import { folderName, input, labelled, radios } from "./forms.js";
import { pickMany }                    from "./pickmany.js";
import { decimalBox, wholeBox }        from "./surveyeditor.js";


// =============================================================================
// Constants
// =============================================================================

const SLUG   = /^[a-z0-9][a-z0-9_-]{0,62}$/;
const VALUES = { limit: "Limit", tags: "Tags", skip_tags: "Skipped tags", check: "Check mode",
                 diff: "Diff", verbosity: "Verbosity" };


// =============================================================================
// Helpers
// =============================================================================

// A tag, as the server accepts one (config/kinds.py TAG).
const TAG = /^[A-Za-z0-9_.:-]{1,64}$/;
export const tagFits = (text) => TAG.test(text) || "Letters, digits and _ . : - only, up to 64";

// A file-safe name from a label: "Night, EU" → "night-eu".
export function slugOf(label) {
  return label.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 63) || "preset";
}

// One preset as its entry in the file.
export function presetYaml(preset) {
  const answers = Object.fromEntries(Object.entries(preset.answers ?? {}).filter(([, value]) => value !== "" && value !== null && value !== undefined));
  return { label: preset.label, ...(preset.values ?? {}), answers: Object.keys(answers).length ? answers : undefined };
}

// A yes or no answer from its select's key ("", "true", "false"): the answer is a real boolean,
// and "" (use the default) removes it.
export function setYesNo(answers, name, key) {
  if (key === "true" || key === "false") answers[name] = key === "true";
  else delete answers[name];
}

// Why the presets could not be saved, or "".
export function presetsProblem(presets) {
  const seen = new Set();
  for (const preset of presets) {
    if (!preset.label.trim()) return "Give each preset a label.";
    if (!SLUG.test(preset.slug)) return `“${preset.label}” needs a name of lowercase letters, digits, dashes and underscores.`;
    if (seen.has(preset.slug)) return `Two presets are named “${preset.slug}”.`;
    seen.add(preset.slug);
    const wrong = Object.values(preset.invalid ?? {})[0];
    if (wrong) return `“${preset.label}”: ${wrong}`;
  }
  return "";
}


// =============================================================================
// Core logic
// =============================================================================

// Draw ``presets`` (changed in place) into ``container``. ``questions`` are the survey's (their
// answers are offered, but not passwords); ``ask`` the launch values a preset may set.
export function drawPresetEditor(container, presets, questions, ask = []) {
  const list = element("div", "survey-cards");
  const add  = element("button", "button", "Add a preset");
  add.type   = "button";
  container.replaceChildren(list, add);

  function card(preset, index) {
    const box   = element("div", "survey-card");
    const grid  = element("div", "survey-fields");
    preset.invalid = {};
    const label = input(preset.label, "Nightly, EU hosts");
    const slug  = folderName(input(preset.slug, "nightly-eu"));
    let typedSlug = Boolean(preset.slug) && preset.slug !== slugOf(preset.label);
    label.addEventListener("input", () => {
      preset.label = label.value;
      if (!typedSlug) {
        preset.slug = slugOf(label.value);
        slug.value = preset.slug;
      }
    });
    slug.addEventListener("input", () => { preset.slug = slug.value.trim(); typedSlug = true; });
    grid.append(labelled("Label", label, "", { required: true }),
                labelled("Name", slug, "Lowercase letters, digits, dashes and underscores", { required: true }));
    preset.values ??= {};
    for (const name of ask.filter((item) => item in VALUES)) {
      const value = preset.values[name];
      let control;
      if (name === "check" || name === "diff") {
        control = radios([["", "The template's"], ["true", "On"], ["false", "Off"]], value === undefined ? "" : String(value), (key) => {
          if (key) preset.values[name] = key === "true";
          else delete preset.values[name];
        }, VALUES[name]);
      } else if (name === "verbosity") {
        control = element("select", "field");
        for (const [key, text] of [["", "The template's"], ["0", "Normal"], ["1", "-v"], ["2", "-vv"], ["3", "-vvv"], ["4", "-vvvv"]]) {
          const option = element("option", "", text);
          option.value = key;
          control.append(option);
        }
        control.value = value === undefined ? "" : String(value);
        control.addEventListener("change", () => {
          if (control.value) preset.values[name] = Number(control.value);
          else delete preset.values[name];
        });
      } else if (name === "tags" || name === "skip_tags") {
        // Chips; the template's own tags are not known here, so none are offered.
        control = pickMany({
          options: [], chosen: Array.isArray(value) ? value : [], placeholder: "The template's", label: `Add to ${VALUES[name].toLowerCase()}`,
          free: tagFits, change: (list) => { if (list.length) preset.values[name] = list; else delete preset.values[name]; },
        });
      } else {
        // The limit stays plain text: Ansible's own pattern syntax.
        control = input(value ?? "", "The template's");
        control.addEventListener("input", () => {
          const text = control.value.trim();
          if (!text) delete preset.values[name];
          else preset.values[name] = text;
        });
      }
      grid.append(labelled(VALUES[name], control));
    }
    preset.answers ??= {};
    for (const question of questions.filter((item) => item.type !== "password")) {
      const given = preset.answers[question.name];
      const multiple = question.type === "list" || question.type === "multiple choice";
      let answer;
      if (multiple) {
        answer = pickMany({
          options: question.type === "multiple choice" ? question.options ?? [] : [], chosen: Array.isArray(given) ? given : given ? [given] : [],
          placeholder: "Its default", label: question.label || question.name, free: () => true,
          change: (list) => { if (list.length) preset.answers[question.name] = list; else delete preset.answers[question.name]; },
        });
      } else if (question.type === "whole number" || question.type === "decimal") {
        const field = question.label || question.name;
        const set = (value) => { if (value === null) delete preset.answers[question.name]; else preset.answers[question.name] = value; };
        answer = (question.type === "decimal" ? decimalBox : wholeBox)(preset, question.name, field, given, set, "Its default");
      } else if (question.type === "yes or no") {
        answer = element("select", "field");
        answer.setAttribute("aria-label", question.label || question.name);
        for (const [key, text] of [["", "Use the default"], ["true", "Yes"], ["false", "No"]]) {
          const option = element("option", "", text);
          option.value = key;
          answer.append(option);
        }
        answer.value = typeof given === "boolean" ? String(given) : "";
        answer.addEventListener("change", () => setYesNo(preset.answers, question.name, answer.value));
      } else {
        answer = input(given ?? "", "Its default");
        answer.addEventListener("input", () => {
          if (!answer.value.trim()) delete preset.answers[question.name];
          else preset.answers[question.name] = answer.value;
        });
      }
      grid.append(labelled(question.label || question.name, answer, question.options ? question.options.join(", ") : ""));
    }
    const moves  = element("div", "survey-moves");
    const remove = element("button", "button", "Remove");
    remove.type  = "button";
    remove.addEventListener("click", () => { presets.splice(index, 1); draw(); });
    moves.append(remove);
    box.append(grid, moves);
    return box;
  }

  function draw() {
    list.replaceChildren(...(presets.length ? presets.map(card)
      : [element("p", "small muted", "No presets yet.")]));
  }

  add.addEventListener("click", () => {
    presets.push({ slug: "", label: "", answers: {}, values: {} });
    draw();
  });
  draw();
}
