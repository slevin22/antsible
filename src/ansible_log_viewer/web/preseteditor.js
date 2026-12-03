// Building presets in the GUI: named sets of survey answers (and, for a template, the launch
// values it lets people change) that fill the launch form in one click. Shared by the template
// form and the workflow builder; each writes the presets to its file.

// =============================================================================
// Imports
// =============================================================================

import { element } from "./dom.js";


// =============================================================================
// Constants
// =============================================================================

const SLUG   = /^[a-z0-9][a-z0-9-]{0,62}$/;
const VALUES = { limit: "Limit", tags: "Tags", skip_tags: "Skipped tags", check: "Check mode",
                 diff: "Diff", verbosity: "Verbosity" };


// =============================================================================
// Helpers
// =============================================================================

function labelled(text, control, help = "") {
  const label = element("label", "form-field");
  label.append(element("span", "name", text), control, element("span", "help", help));
  return label;
}

function input(value, placeholder = "") {
  const box = element("input", "field");
  box.value = value ?? "";
  box.placeholder = placeholder;
  box.spellcheck = false;
  return box;
}

const words = (text) => text.split(/[,\s]+/).map((item) => item.trim()).filter(Boolean);

// A file-safe name from a label: "Night, EU" → "night-eu".
export function slugOf(label) {
  return label.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 63) || "preset";
}

// One preset as its entry in the file.
export function presetYaml(preset) {
  const answers = Object.fromEntries(Object.entries(preset.answers ?? {}).filter(([, value]) => value !== "" && value !== null && value !== undefined));
  return { label: preset.label, ...(preset.values ?? {}), answers: Object.keys(answers).length ? answers : undefined };
}

// Why the presets could not be saved, or "".
export function presetsProblem(presets) {
  const seen = new Set();
  for (const preset of presets) {
    if (!preset.label.trim()) return "Give each preset a label.";
    if (!SLUG.test(preset.slug)) return `“${preset.label}” needs a name of lowercase letters, digits and dashes.`;
    if (seen.has(preset.slug)) return `Two presets are named “${preset.slug}”.`;
    seen.add(preset.slug);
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
    const label = input(preset.label, "Nightly, EU hosts");
    const slug  = input(preset.slug, "nightly-eu");
    let typedSlug = Boolean(preset.slug) && preset.slug !== slugOf(preset.label);
    label.addEventListener("input", () => {
      preset.label = label.value;
      if (!typedSlug) {
        preset.slug = slugOf(label.value);
        slug.value = preset.slug;
      }
    });
    slug.addEventListener("input", () => { preset.slug = slug.value.trim(); typedSlug = true; });
    grid.append(labelled("Label", label), labelled("Name", slug, "Lowercase letters, digits and dashes"));
    preset.values ??= {};
    for (const name of ask.filter((item) => item in VALUES)) {
      const value = preset.values[name];
      let control;
      if (name === "check" || name === "diff") {
        control = element("select", "field");
        for (const [key, text] of [["", "The template's"], ["true", "On"], ["false", "Off"]]) {
          const option = element("option", "", text);
          option.value = key;
          control.append(option);
        }
        control.value = value === undefined ? "" : String(value);
        control.addEventListener("change", () => {
          if (control.value) preset.values[name] = control.value === "true";
          else delete preset.values[name];
        });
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
      } else {
        control = input(Array.isArray(value) ? value.join(", ") : value ?? "", "The template's");
        control.addEventListener("input", () => {
          const text = control.value.trim();
          if (!text) delete preset.values[name];
          else preset.values[name] = name === "limit" ? text : words(text);
        });
      }
      grid.append(labelled(VALUES[name], control));
    }
    preset.answers ??= {};
    for (const question of questions.filter((item) => item.type !== "password")) {
      const given = preset.answers[question.name];
      const answer = input(Array.isArray(given) ? given.join(", ") : given ?? "", "Its default");
      answer.addEventListener("input", () => {
        const text = answer.value.trim();
        if (!text) delete preset.answers[question.name];
        else if (question.type === "list" || question.type === "multiple choice") preset.answers[question.name] = text.split(",").map((item) => item.trim()).filter(Boolean);
        else if (question.type === "whole number" || question.type === "decimal") preset.answers[question.name] = Number.isNaN(Number(text)) ? text : Number(text);
        else preset.answers[question.name] = answer.value;
      });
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
