// A template's survey on the Launch page: one field per question, options worked out on the
// server for questions that have a source (again when an answer they depend on changes), and
// reading the answers back.

// =============================================================================
// Imports
// =============================================================================

import { matcher }          from "./search.js";
import { element, setText } from "./dom.js";
import { requiredMark }     from "./forms.js";
import { send }             from "./session.js";
import { plural }           from "./format.js";


// =============================================================================
// Constants
// =============================================================================

// Longer option lists get a filter box.
const FILTER_FROM = 12;


// =============================================================================
// Helpers
// =============================================================================

function emptyAnswer(value) {
  return value === undefined || value === null || value === "" || (Array.isArray(value) && !value.length);
}

function helpText(question) {
  const parts = [question.help];
  if (question.type === "list") parts.push("One per line.");
  if (question.required) parts.push("Needs an answer.");
  const when = Object.entries(question.required_when ?? {});
  if (when.length) parts.push(`Needs an answer when ${when.map(([name, value]) => `${name} is ${value}`).join(" or ")}.`);
  if (question.min !== null || question.max !== null) {
    const unit = question.type === "multiple choice" ? " choices"
               : question.type === "list" ? " items"
               : ["text", "long text", "password"].includes(question.type) ? " characters" : "";
    parts.push([question.min !== null ? `at least ${question.min}${unit}` : "",
                question.max !== null ? `at most ${question.max}${unit}` : ""]
      .filter(Boolean).join(", ").replace(/^./, (letter) => letter.toUpperCase()) + ".");
  }
  return parts.filter(Boolean).join(" ");
}

// A yes or no question is one checkbox: unticked is no, which is also what no default means.
function tickBox(question, value) {
  const label = element("label", "choice");
  const box   = element("input");
  box.type    = "checkbox";
  box.checked = value === true;
  box.dataset.answer = question.name;
  label.append(box, element("span", "", "Yes"));
  return label;
}

function checkboxList(question, options, chosen) {
  const list = element("div", "choice-list");
  list.dataset.answer = question.name;
  for (const option of options) {
    const label = element("label", "choice");
    const box   = element("input");
    box.type    = "checkbox";
    box.value   = option;
    box.checked = chosen.includes(option);
    label.append(box, element("span", "", option));
    list.append(label);
  }
  return list;
}

function select(question, options, chosen) {
  const input = element("select", "field");
  input.dataset.answer = question.name;
  const blank = element("option", "", question.required ? "Choose…" : "None");
  blank.value = "";
  input.append(blank, ...options.map((option) => {
    const item = element("option", "", option);
    item.value = option;
    return item;
  }));
  input.value = options.includes(chosen) ? chosen : "";
  return input;
}

// A filter box above a long list, hiding options that do not match.
function withFilter(control, count) {
  if (count < FILTER_FROM) return control;
  const box    = element("div", "filtered");
  const filter = element("input", "field filter");
  filter.type  = "search";
  filter.placeholder = `Filter ${count} options`;
  filter.setAttribute("aria-label", "Filter options");
  filter.addEventListener("input", (event) => {
    event.stopPropagation();
    const test  = matcher(filter.value);
    const items = control.matches("select") ? control.options : control.querySelectorAll(".choice");
    for (const item of items) {
      if (item.value === "") continue;
      item.hidden = !test(item.textContent);
    }
  });
  box.append(filter, control);
  return box;
}


// =============================================================================
// Drawing
// =============================================================================

function inputFor(question, value, options) {
  const { type } = question;
  if (type === "multiple choice") return withFilter(checkboxList(question, options ?? [], value ?? []), (options ?? []).length);
  if (type === "yes or no")       return tickBox(question, value);
  if (type === "choice")          return withFilter(select(question, options ?? [], value ?? ""), (options ?? []).length);
  let input;
  if (type === "long text" || type === "list") {
    input = element("textarea", "field");
    input.rows = 4;
    if (type === "list") value = Array.isArray(value) ? value.join("\n") : value;
  } else {
    input = element("input", "field");
    // An answer is kept exactly as typed: its spaces may be meant.
    input.dataset.keepSpaces = "";
    input.type = type === "password" ? "password" : type.endsWith("number") || type === "decimal" ? "number" : "text";
    if (type === "password") input.autocomplete = "new-password";
    if (type === "whole number") input.step = "1";
    if (type === "decimal")      input.step = "any";
    if (input.type === "number") {
      if (question.min !== null) input.min = String(question.min);
      if (question.max !== null) input.max = String(question.max);
    }
  }
  input.value = value ?? "";
  input.dataset.answer = question.name;
  input.spellcheck = false;
  return input;
}

function fieldFor(question, value, options, state) {
  const field = element("div", "form-field question");
  field.dataset.question = question.name;
  const name  = element("label", "name", question.label);
  if (question.required) name.append(requiredMark());
  const holder = element("div", "answer-holder");
  holder.append(inputFor(question, value, options));
  const note = element("span", "help", helpText(question));
  field.append(name, holder, note);
  if (state) field.append(state);
  const input = holder.querySelector("[data-answer]");
  if (input.matches("input, select, textarea")) {
    input.id     = `answer-${question.name}`;
    name.htmlFor = input.id;
    if (question.required) input.setAttribute("aria-required", "true");
  }
  return field;
}


// =============================================================================
// Core logic
// =============================================================================

// Draw a survey into ``container``, with ``answers`` filled in, and keep worked-out options
// current. Returns an object to read answers from and to fill presets into.
export function drawSurvey(container, place, survey, answers) {
  const worked  = new Map();
  const asking  = new Map();
  let current   = { ...Object.fromEntries(survey.map((question) => [question.name, question.default])), ...answers };

  // Every answer as the form shows it, empty ones included. A question still waiting for its
  // options keeps the answer it had, so a preset or default survives until they arrive.
  function read() {
    const found = { ...current };
    for (const question of survey) {
      const node = container.querySelector(`[data-answer="${question.name}"]`);
      if (!node || (question.worked_out && !worked.get(question.name)?.options.length)) continue;
      if (question.type === "yes or no") {
        found[question.name] = node.checked;
      } else if (question.type === "multiple choice") {
        found[question.name] = [...node.querySelectorAll("input:checked")].map((box) => box.value);
      } else if (question.type === "list") {
        found[question.name] = node.value.split("\n").map((line) => line.trim()).filter(Boolean);
      } else if (question.type === "whole number" || question.type === "decimal") {
        found[question.name] = node.value === "" ? null : Number(node.value);
      } else {
        found[question.name] = node.value;
      }
    }
    return found;
  }

  function draw() {
    container.replaceChildren(...survey.map((question) => {
      let state = null;
      if (question.worked_out) {
        const result = worked.get(question.name);
        state = element("span", "small muted option-state");
        if (!result) setText(state, "Working out the options…");
        else if (result.error) {
          state.className = "small failed option-state";
          const retry = element("button", "chip", "Retry");
          retry.type = "button";
          retry.title = "Ask the source again now";
          retry.addEventListener("click", () => workOut(question, true));
          state.append(element("span", "", result.error), retry);
        } else setText(state, `${plural(result.options.length, "option")}`);
      }
      const options = question.worked_out ? worked.get(question.name)?.options : question.options;
      return fieldFor(question, current[question.name], options, state);
    }));
  }

  async function workOut(question, fresh = false) {
    const used = Object.fromEntries(question.depends_on.map((name) => [name, current[name] ?? ""]));
    const key  = JSON.stringify(used);
    asking.set(question.name, key);
    current = read();
    worked.delete(question.name);
    draw();
    const reply = await send("api/survey/options", { ...place, question: question.name, answers: used, ...(fresh ? { fresh } : {}) });
    if (asking.get(question.name) !== key) return;
    current = read();
    worked.set(question.name, reply.ok ? reply.body : { options: [], error: reply.body.error ?? "Could not be worked out." });
    draw();
  }

  function refreshDependents(changed) {
    for (const question of survey) {
      if (question.worked_out && question.depends_on.includes(changed)) workOut(question);
    }
  }

  container.addEventListener("change", (event) => {
    const holder = event.target.closest("[data-question]");
    if (!holder) return;
    current = read();
    refreshDependents(holder.dataset.question);
  });

  draw();
  for (const question of survey) if (question.worked_out) workOut(question);

  return {
    answers: () => Object.fromEntries(Object.entries(read()).filter(([, value]) => !emptyAnswer(value))),
    fill(preset) {
      current = { ...read(), ...preset };
      draw();
      for (const name of Object.keys(preset)) refreshDependents(name);
    },
  };
}
