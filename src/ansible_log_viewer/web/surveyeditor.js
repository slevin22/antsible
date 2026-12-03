// Building a survey in the GUI: one card per question, in order, with the fields its type uses.
// Shared by the template form and the workflow builder; each writes the questions to its file.

// =============================================================================
// Imports
// =============================================================================

import { element } from "./dom.js";


// =============================================================================
// Constants
// =============================================================================

export const TYPES = [["text", "Text"], ["long text", "Long text"], ["password", "Password"],
                      ["list", "List"], ["choice", "Choice"], ["multiple choice", "Multiple choice"],
                      ["whole number", "Whole number"], ["decimal", "Decimal"]];
const VARIABLE = /^[A-Za-z_][A-Za-z0-9_]{0,63}$/;
const CHOOSING = new Set(["choice", "multiple choice"]);
const NUMBERS  = new Set(["whole number", "decimal"]);
const TEXTS    = new Set(["text", "long text", "password"]);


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

const number = (text) => (text.trim() === "" || Number.isNaN(Number(text)) ? null : Number(text));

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
    const name = input(question.name, "variable_name");
    name.addEventListener("input", () => { question.name = name.value.trim(); });
    const label = input(question.label, "What the person is asked");
    label.addEventListener("input", () => { question.label = label.value; });
    const type = element("select", "field");
    type.append(...TYPES.map(([value, text]) => { const option = element("option", "", text); option.value = value; return option; }));
    type.value = question.type;
    type.addEventListener("change", () => { question.type = type.value; draw(); });
    const help = input(question.help, "A hint shown under the field");
    help.addEventListener("input", () => { question.help = help.value; });
    const fields = [labelled("Variable", name, "The answer's name in the playbook"), labelled("Question", label),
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
        fields.push(labelled("Options", options, "One per line"));
      }
    }
    if (NUMBERS.has(question.type)) {
      const low  = input(question.min ?? "", "None");
      const high = input(question.max ?? "", "None");
      low.inputMode  = "decimal";
      high.inputMode = "decimal";
      low.addEventListener("input", () => { question.min = number(low.value); });
      high.addEventListener("input", () => { question.max = number(high.value); });
      fields.push(labelled("Smallest", low), labelled("Largest", high));
    }
    if (TEXTS.has(question.type) && question.type !== "password") {
      const pattern = input(question.pattern, "Any text");
      pattern.addEventListener("input", () => { question.pattern = pattern.value; });
      fields.push(labelled("Must match", pattern, "A regular expression"));
    }
    if (question.type !== "password") {
      const given = question.default;
      const fallback = input(Array.isArray(given) ? given.join(", ") : given ?? "", "Nothing");
      fallback.addEventListener("input", () => {
        const text = fallback.value.trim();
        if (!text) question.default = null;
        else if (question.type === "multiple choice" || question.type === "list") question.default = text.split(",").map((item) => item.trim()).filter(Boolean);
        else if (NUMBERS.has(question.type)) question.default = number(text);
        else question.default = fallback.value;
      });
      fields.push(labelled("Default", fallback, question.type === "list" || question.type === "multiple choice" ? "Separated by commas" : ""));
    }
    const required = element("input");
    required.type = "checkbox";
    required.checked = Boolean(question.required);
    required.addEventListener("change", () => { question.required = required.checked; });
    const requiredLabel = element("label", "form-field bool");
    requiredLabel.append(required, element("span", "name", "Required"), element("span", "help", ""));
    fields.push(requiredLabel);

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
