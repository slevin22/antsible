// The settings page, drawn from the server's description of each setting.

// =============================================================================
// Imports
// =============================================================================

import { element }         from "./dom.js";
import { activeDirectory } from "./presets.js";
import { goToLogin, send } from "./session.js";


// =============================================================================
// Constants
// =============================================================================

const TESTABLE = new Set(["ldap", "oidc"]);

const form    = document.getElementById("form");
const outcome = document.getElementById("outcome");
let schema    = [];


// =============================================================================
// Drawing
// =============================================================================

function control(field, value) {
  if (field.choices.length) {
    const select = element("select");
    select.append(...field.choices.map((choice) => element("option", "", choice)));
    select.value = value;
    return select;
  }
  if (field.kind === "list") {
    const area = element("textarea");
    area.rows  = 3;
    area.value = value.join("\n");
    return area;
  }

  const input = element("input");
  if (field.kind === "bool") {
    input.type    = "checkbox";
    input.checked = value;
  } else if (field.kind === "int") {
    input.type  = "number";
    [input.min, input.max] = field.limits;
    input.value = value;
  } else if (field.kind === "secret") {
    input.type         = "password";
    input.autocomplete = "new-password";
    input.placeholder  = value ? "Stored. Leave empty to keep it." : "Not set";
  } else {
    input.type  = "text";
    input.value = value;
  }
  return input;
}

function fieldNode(section, field, value) {
  const node  = element("label", `field ${field.kind}`);
  const input = control(field, value);
  input.name  = `${section}.${field.id}`;
  node.append(element("span", "field-label", field.label), input);
  if (field.help) node.append(element("span", "notice", field.help));
  return node;
}

function sectionNode(section, values) {
  const node = element("fieldset");
  node.append(element("legend", "", section.title),
              ...(section.id === "ldap" ? [activeDirectoryNode()] : []),
              ...section.fields.map((field) => fieldNode(section.id, field, values[field.id])));
  if (TESTABLE.has(section.id)) {
    const button = element("button", "", "Test saved connection");
    button.type  = "button";
    button.addEventListener("click", () => test(section.id));
    node.append(button);
  }
  return node;
}


// =============================================================================
// Active Directory
// =============================================================================

function question(label, placeholder) {
  const node  = element("label", "field");
  const input = element("input");
  input.placeholder = placeholder;
  node.append(element("span", "", label), input);
  return { node, read: () => input.value.trim() };
}

function fillSection(section, values) {
  for (const [name, value] of Object.entries(values)) {
    const input = form.elements[`${section}.${name}`];
    if (input.type === "checkbox") input.checked = value;
    else                           input.value   = value;
  }
}

function activeDirectoryNode() {
  const domain     = question("Domain",                           "example.com");
  const controller = question("Domain controller",                "dc1.example.com");
  const account    = question("Search account (any domain user)", "antsible-search");
  const button     = element("button", "", "Fill in");
  button.type      = "button";
  button.addEventListener("click", () => {
    try {
      fillSection("ldap", activeDirectory({
        domain: domain.read(), controller: controller.read(), account: account.read() }));
      report("ok", ["Filled in below. Enter the search account's password, then Save and test."]);
    } catch (error) {
      report("failed", [error.message]);
    }
  });

  const node = element("details", "preset");
  node.append(element("summary", "", "Set up for Active Directory"),
              domain.node, controller.node, account.node, button);
  return node;
}


// =============================================================================
// Reading and saving
// =============================================================================

function readField(section, field) {
  const input = form.elements[`${section}.${field.id}`];
  if (field.kind === "bool")   return input.checked;
  if (field.kind === "int")    return Number(input.value);
  if (field.kind === "list")   return input.value.split("\n").map((line) => line.trim()).filter(Boolean);
  if (field.kind === "secret") return input.value || null;
  return input.value.trim();
}

function readForm() {
  return Object.fromEntries(schema.map((section) => [section.id, Object.fromEntries(
    section.fields.map((field) => [field.id, readField(section.id, field)]))]));
}

function report(className, lines) {
  outcome.replaceChildren(...lines.map((line) => element("p", className, line)));
  outcome.scrollIntoView({ block: "nearest" });
}

async function load() {
  const response = await fetch("api/settings");
  if (response.status === 401) {
    goToLogin();
    return;
  }
  const { values, schema: sections } = await response.json();
  schema = sections;
  form.replaceChildren(...sections.map((section) => sectionNode(section, values[section.id])));
}

async function save() {
  const result = await send("api/settings", readForm());
  if (!result.ok) {
    report("failed", result.body.problems ?? [result.body.error]);
    return;
  }
  await load();
  report("ok", ["Saved.", ...(result.body.restart ? ["Restart the server to use the new certificate."] : [])]);
}

async function test(method) {
  report("notice", ["Testing…"]);
  const result = await send("api/settings/test", { method });
  report(result.ok ? "ok" : "failed", [result.body.message ?? result.body.error]);
}


// =============================================================================
// Entry Point
// =============================================================================

form.addEventListener("submit", (event) => {
  event.preventDefault();
  save();
});
load();
