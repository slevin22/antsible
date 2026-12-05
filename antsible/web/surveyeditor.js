// Building a survey in the GUI: one card per question, in order, with the fields its type uses.
// Shared by the template form and the workflow builder; each writes the questions to its file.

// =============================================================================
// Imports
// =============================================================================

import { element, fillOptions } from "./dom.js";
import { input, labelled, numberField, numberIn } from "./forms.js";
import { pickMany } from "./pickmany.js";


// =============================================================================
// Constants
// =============================================================================

export const TYPES = [["text", "Text"], ["long text", "Long text"], ["password", "Password"],
                      ["list", "List"], ["choice", "Choice"], ["multiple choice", "Multiple choice"],
                      ["whole number", "Whole number"], ["decimal", "Decimal"], ["yes or no", "Yes or no"]];
const VARIABLE = /^[A-Za-z_][A-Za-z0-9_]{0,63}$/;
const CHOOSING = new Set(["choice", "multiple choice"]);
const NUMBERS  = new Set(["whole number", "decimal"]);
const TEXTS    = new Set(["text", "long text", "password"]);


// =============================================================================
// Helpers
// =============================================================================

// A whole number answer or limit has no bound in the config; this is how far a number box goes.
const SAFE = Number.MAX_SAFE_INTEGER;

const number = (text) => (text.trim() === "" || Number.isNaN(Number(text)) ? null : Number(text));

// What is wrong with a box is kept in ``owner.invalid`` (a question or preset, by the box's
// name) while the draft holds nothing for it, so the problem check can refuse the save with a
// sentence; cards are built afresh with the draft's values, so it starts empty each time.
function mark(owner, key, name, problem) {
  owner.invalid ??= {};
  if (problem) owner.invalid[key] = `${name}: ${problem}`;
  else delete owner.invalid[key];
}

// A box for a whole number of any size, for an answer or a limit: ``change(value)`` is told the
// number, or null when empty or wrong.
export function wholeBox(owner, key, name, value, change, placeholder = "None") {
  const field = numberField(value ?? "", { min: -SAFE, max: SAFE, placeholder, empty: null, label: name, change });
  field.input.addEventListener("input", () => {
    mark(owner, key, name, field.input.validity.badInput ? "A whole number" : numberIn(field.input.value, { min: -SAFE, max: SAFE }).problem);
  });
  return field;
}

// The same for a decimal number, in a plain box (a number box would only take whole ones).
export function decimalBox(owner, key, name, value, change, placeholder = "None") {
  const box = input(value ?? "", placeholder, { label: name });
  box.inputMode = "decimal";
  box.addEventListener("input", () => {
    const found = number(box.value);
    mark(owner, key, name, box.value.trim() !== "" && found === null ? "A number" : "");
    change(found);
  });
  return box;
}

// One question as its entry in the file: only what differs from the defaults. Options worked
// out at launch keep their source as written.
export function questionYaml(question) {
  const out = { label: question.label !== question.name ? question.label : "", help: question.help,
                type: question.type, options: question.source ?? question.options ?? undefined,
                default: question.default ?? undefined,
                required: question.required || undefined, required_when: question.required_when,
                min: question.min ?? undefined, max: question.max ?? undefined,
                pattern: question.pattern };
  return Object.fromEntries(Object.entries(out).filter(([, value]) => value !== undefined && value !== ""
    && !(value && typeof value === "object" && !Array.isArray(value) && !Object.keys(value).length)));
}

// Why the questions could not be saved, or "".
export function surveyProblem(questions) {
  const seen = new Set();
  for (const question of questions) {
    if (!VARIABLE.test(question.name)) return `“${question.name || "(empty)"}” is not a variable name: letters, digits and _, not starting with a digit.`;
    if (seen.has(question.name)) return `Two questions set “${question.name}”.`;
    seen.add(question.name);
    const wrong = Object.values(question.invalid ?? {})[0];
    if (wrong) return `“${question.label || question.name}”: ${wrong}`;
    if (question.min !== null && question.min !== undefined && question.max !== null && question.max !== undefined && question.min > question.max) {
      return `“${question.label || question.name}”: Smallest is larger than Largest.`;
    }
    if (CHOOSING.has(question.type) && !question.source && !question.options?.length) return `“${question.label || question.name}” needs options to choose from.`;
  }
  return "";
}


// =============================================================================
// Core logic
// =============================================================================

// Draw ``questions`` (changed in place) into ``container``.
export function drawSurveyEditor(container, questions) {
  const list = element("div", "survey-cards");
  const add  = element("button", "button", "Add a question");
  add.type   = "button";
  container.replaceChildren(list, add);

  function card(question, index) {
    const box  = element("div", "survey-card");
    question.invalid = {};
    const name = input(question.name, "variable_name");
    name.addEventListener("input", () => { question.name = name.value.trim(); });
    const label = input(question.label, "What the person is asked");
    label.addEventListener("input", () => { question.label = label.value; });
    const type = element("select", "field");
    fillOptions(type, TYPES);
    type.value = question.type;
    type.addEventListener("change", () => {
      question.type = type.value;
      if (question.type === "yes or no") {
        // Its box is always ticked or not: it cannot be required, has no limits, and its default is yes or no.
        question.required = false;
        question.required_when = {};
        question.min = question.max = null;
        question.pattern = "";
        question.options = question.source = null;
        if (typeof question.default !== "boolean") question.default = null;
      } else if (typeof question.default === "boolean") question.default = null;
      draw();
    });
    const help = input(question.help, "A hint shown under the field");
    help.addEventListener("input", () => { question.help = help.value; });
    const fields = [labelled("Variable", name, "The answer's name in the playbook", { required: true }), labelled("Question", label),
                    labelled("Type", type), labelled("Help", help)];

    if (CHOOSING.has(question.type)) {
      if (question.source) {
        fields.push(labelled("Options", element("span", "small muted",
          `Worked out at launch from ${["inventory", "git", "file"].find((kind) => kind in question.source) ?? "elsewhere"}`), "Change this in the file as text"));
      } else {
        const options = element("textarea", "field");
        options.rows  = 3;
        options.value = (question.options ?? []).join("\n");
        options.spellcheck = false;
        options.addEventListener("input", () => {
          question.options = options.value.split("\n").map((item) => item.trim()).filter(Boolean);
        });
        fields.push(labelled("Options", options, "One per line", { required: true }));
      }
    }
    if (NUMBERS.has(question.type)) {
      const bound = (key, name) => (question.type === "decimal" ? decimalBox : wholeBox)(question, key, name, question[key], (value) => { question[key] = value; });
      fields.push(labelled("Smallest", bound("min", "Smallest")), labelled("Largest", bound("max", "Largest")));
    }
    if (TEXTS.has(question.type) && question.type !== "password") {
      const pattern = input(question.pattern, "Any text");
      pattern.addEventListener("input", () => { question.pattern = pattern.value; });
      fields.push(labelled("Must match", pattern, "A regular expression"));
    }
    if (question.type !== "password") {
      const given = question.default;
      let fallback;
      if (question.type === "yes or no") {
        fallback = element("select", "field");
        fillOptions(fallback, [["no", "No (not ticked)"], ["yes", "Yes (ticked)"]]);
        fallback.value = given === true ? "yes" : "no";
        fallback.setAttribute("aria-label", "Default");
        fallback.addEventListener("change", () => { question.default = fallback.value === "yes" ? true : null; });
      } else if (question.type === "multiple choice" || question.type === "list") {
        // Several answers: chips; a multiple choice's come from its options, a list's are typed.
        fallback = pickMany({
          options: question.type === "multiple choice" ? question.options ?? [] : [], chosen: Array.isArray(given) ? given : given ? [given] : [],
          change: (list) => { question.default = list.length ? list : null; },
          placeholder: "Nothing", label: "Add a default answer", free: () => true,
        });
      } else if (question.type === "whole number") {
        fallback = wholeBox(question, "default", "Default", given, (value) => { question.default = value; }, "Nothing");
      } else if (question.type === "decimal") {
        fallback = decimalBox(question, "default", "Default", given, (value) => { question.default = value; }, "Nothing");
      } else {
        fallback = input(Array.isArray(given) ? given.join(", ") : given ?? "", "Nothing");
        fallback.addEventListener("input", () => { question.default = fallback.value.trim() ? fallback.value : null; });
      }
      fields.push(labelled("Default", fallback, question.type === "list" || question.type === "multiple choice" ? "Type an answer and press Enter" : ""));
    }
    const required = element("input");
    required.type = "checkbox";
    required.disabled = question.type === "yes or no";
    required.checked = Boolean(question.required);
    required.addEventListener("change", () => { question.required = required.checked; });
    const requiredLabel = element("label", "form-field bool");
    requiredLabel.append(required, element("span", "name", "Required"), element("span", "help", ""));
    if (question.type !== "yes or no") fields.push(requiredLabel);

    const moves = element("div", "survey-moves");
    const up = element("button", "button", "Up");
    const down = element("button", "button", "Down");
    const remove = element("button", "button", "Remove");
    for (const button of [up, down, remove]) button.type = "button";
    up.disabled = index === 0;
    down.disabled = index === questions.length - 1;
    up.addEventListener("click", () => { questions.splice(index - 1, 0, ...questions.splice(index, 1)); draw(); });
    down.addEventListener("click", () => { questions.splice(index + 1, 0, ...questions.splice(index, 1)); draw(); });
    remove.addEventListener("click", () => { questions.splice(index, 1); draw(); });
    moves.append(up, down, remove);
    const grid = element("div", "survey-fields");
    grid.append(...fields);
    box.append(grid, moves);
    return box;
  }

  function draw() {
    list.replaceChildren(...(questions.length ? questions.map(card)
      : [element("p", "small muted", "No questions: it launches with its own values.")]));
  }

  add.addEventListener("click", () => {
    let count = questions.length + 1;
    while (questions.some((question) => question.name === `answer_${count}`)) count += 1;
    questions.push({ name: `answer_${count}`, label: "", help: "", type: "text", default: null,
                     required: false, required_when: {}, min: null, max: null, pattern: "", options: null, source: null });
    draw();
  });
  draw();
}
